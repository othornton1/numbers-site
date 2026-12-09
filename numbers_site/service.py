"""Business logic: list/merge entries, save, delete, submit (server-side validation), unlock."""
from __future__ import annotations

import asyncio
import copy
import logging
import secrets
from datetime import datetime, timezone

from anyio import to_thread

from . import validation
from .config import Settings
from .errors import ServiceError
from .forms import METRICS, _index, locate, norm, parse, payload_to_entry
from .mapping import FormMapping
from .placement import KEYS as PLACE_KEYS, follow, placement_of
from .sources import Source
from .store import Store
from .structure import StructureProvider
from .util import add_days, is_date, today_local, week_start


log = logging.getLogger("numbers.service")


def _clip(v, n) -> str:
    return str(v if v is not None else "")[:n]


class Service:
    def __init__(self, s: Settings, source: Source, store: Store, structure: StructureProvider, mapping: FormMapping, directory=None):
        self.s, self.source, self.store, self.structure, self.mapping, self.directory = s, source, store, structure, mapping, directory
        self._ready, self._lock = False, asyncio.Lock()
        structure.before_swap = self.sweep

    async def ensure_ready(self) -> None:
        """Idempotent start-up (opens the DB pool, seeds fake history). Called by the app's lifespan and, because a host app
        that mounts us (e.g. NiceGUI) may not run our lifespan, lazily on the first request too."""
        if self._ready:
            return
        async with self._lock:
            if self._ready:
                return
            await self.source.open()
            await self._db(self.store.open)
            if self.s.data_source == "fake" and await self._db(self.store.count) == 0:
                await self.seed_fake_history()
            try:
                await self.sweep()
            except Exception:
                log.exception("recording placements at start-up failed (they are also recorded as entries are viewed)")
            self._ready = True

    async def shutdown(self) -> None:
        await self.source.close(); self.store.close(); self._ready = False

    async def _db(self, fn, *a, **kw):      # run blocking SQLite calls off the event loop
        return await to_thread.run_sync(lambda: fn(*a, **kw))

    # ---- helpers -----------------------------------------------------------------------------
    async def _base(self, row: dict) -> dict:
        return payload_to_entry(row["payload"], await self.structure.get(), row["submittedAt"], self.s.time_zone, self.mapping, submission_id=row["id"])

    def _finish(self, e: dict, ov: dict | None, led: dict | None, structure: dict):
        """Place an entry in the CURRENT structure by following the ids of its area and ward (see placement.py), whether it is pending
        or already submitted: a reorganisation moves the whole history. Returns (entry, placement-to-remember or None)."""
        saved = (ov or {}).get("entry") if (ov and ov.get("manual")) else (ov or {}).get("fields")      # what the zone leader saved, if anything
        if saved and ("areaId" in saved or "wardId" in saved):
            src = e                                                          # they chose the location themself and we recorded its ids
        elif led and saved:                                                  # saved without ids (older data): keep their names, borrow the ids
            src = {**e, **{k: led[k] for k in ("areaId", "wardId", "zoneId", "zoneName") if led.get(k)}}
        elif led:
            src = {**e, **{k: v for k, v in led.items() if v}}
        else:
            src = e
        if led:                                                               # a removed area/ward leaves the entry with its last known zone
            src = {**src, **{k: led[k] for k in ("zoneId", "zoneName", "stake") if not src.get(k) and led.get(k)}}
        placed = follow(src, structure)
        new = placement_of(placed)
        return {**e, **placed}, (new if (new != (led or {}) and any(new[k] for k in ("zoneId", "areaId", "wardId"))) else None)

    async def sweep(self, structure: dict | None = None) -> None:
        """Record where every recent submission sits in the organisation graph. Runs at start-up and, with the OLD structure, just before
        a changed structure is adopted, so entries submitted under an old name still find their ward/area afterwards."""
        structure = structure or await self.structure.get()
        rows = await self.source.recent(self.s.ledger_days, 50000)
        ents = {}
        for r in rows:
            e = payload_to_entry(r["payload"], structure, r["submittedAt"], self.s.time_zone, self.mapping, submission_id=r["id"])
            if e["areaId"] or e["wardId"]:
                ents[e["id"]] = e
        have = await self._db(self.store.placements, list(ents))
        fresh = {i: placement_of(e) for i, e in ents.items() if i not in have}
        await self._db(self.store.put_placements, fresh)
        if fresh:
            log.info("recorded the placement of %d submissions", len(fresh))

    def _with_ids(self, f: dict, structure: dict, current: dict | None = None) -> dict:
        """Remember the ids of the area/ward the user picked (looked up by name now) so later reorganisations keep following them."""
        ix = _index(structure)
        a = ix["areas"].get(norm(f["area"])) if norm(f["area"]) else None
        w = ix["wards"].get(norm(f["ward"])) if norm(f["ward"]) else None
        area_id, ward_id = (a[1].get("id", "") if a else ""), (ix["wardIdByKey"].get(norm(w), "") if w else "")
        if current:                                   # an unchanged name that the database no longer knows (a removed ward) keeps its id
            if not area_id and norm(f["area"]) == norm(current.get("area")): area_id = current.get("areaId", "")
            if not ward_id and norm(f["ward"]) == norm(current.get("ward")): ward_id = current.get("wardId", "")
        return {**f, "areaId": area_id, "wardId": ward_id}

    @staticmethod
    def clean_fields(inp: dict) -> dict:
        metrics = {}
        for m in METRICS:
            src = ((inp.get("metrics") or {}).get(m["key"]) or {})
            metrics[m["key"]] = {f: _clip(src.get(f), 12).strip() for f in ("wa", "wg", "ma", "mg")}
        return {"area": _clip(inp.get("area"), 120).strip(), "ward": _clip(inp.get("ward"), 120).strip(),
                "date": _clip(inp.get("date"), 10), "notes": _clip(inp.get("notes"), 500), "metrics": metrics}

    @staticmethod
    def merge(base: dict | None, ov: dict | None, id_: str | None = None) -> dict:
        if not ov:
            return base
        status = {"status": ov.get("status") or "pending", "submittedBy": ov.get("submittedBy"), "submittedAt": ov.get("submittedAt")}
        if ov.get("manual"):
            return {**ov["entry"], "id": id_ or ov["entry"].get("id"), **status}
        return {**base, **(ov.get("fields") or {}), **status, "edited": bool(ov.get("fields"))}

    @staticmethod
    def assert_zone(user: dict, zone_id: str) -> None:
        if zone_id not in user["zoneIds"]:
            raise ServiceError(403, "You are not a zone leader for this zone.")

    # ---- reads -------------------------------------------------------------------------------
    async def list(self, zone_id: str, frm: str, to: str) -> list[dict]:
        found: dict[str, dict] = {}
        waiting = lambda r: not (self.store.has_reports and r.get("status") == self.s.status_submitted)      # reported submissions come from their reports below
        for r in await self.source.by_date_range(frm, to):
            if waiting(r):
                e = await self._base(r); found[e["id"]] = e
        moved = [i for i in await self._db(self.store.moved_ids, frm, to) if i not in found]
        if moved:
            for r in await self.source.by_ids(moved):
                if waiting(r):
                    e = await self._base(r); found[e["id"]] = e
        manual = [(i, ov) for i, ov in await self._db(self.store.manual_between, frm, to) if not ov.get("deleted")]
        ovs = await self._db(self.store.get_many, list(found))
        led = await self._db(self.store.placements, list(found) + [i for i, _ in manual])
        structure, out, remember = await self.structure.get(), [], {}
        for id_, base in found.items():
            ov = ovs.get(id_)
            if ov and ov.get("deleted"):
                continue
            e, new = self._finish(self.merge(base, ov), ov, led.get(id_), structure)
            if new: remember[id_] = new
            if e["zoneId"] == zone_id and frm <= e["date"] <= to:
                out.append(e)
        for id_, ov in manual:
            e, new = self._finish(self.merge(None, ov, id_), ov, led.get(id_), structure)
            if new: remember[id_] = new
            if e["zoneId"] == zone_id:
                out.append(e)
        await self._db(self.store.put_placements, remember)
        if self.store.has_reports:
            for rep in await self._db(self.store.reports_between, frm, to):
                e, _ = self._finish(self._entry_from_report(rep), None, None, structure)
                if e["zoneId"] == zone_id and frm <= e["date"] <= to:
                    out.append(e)
        for e in out:
            await self._check_email(e)
        return out

    @staticmethod
    def _fmt(v: float) -> str:
        return str(int(v)) if float(v).is_integer() else repr(round(float(v), 6))

    def _entry_from_report(self, rep: dict) -> dict:
        """A reported entry, rebuilt from the report and its values. Its ids are looked up in the current structure (so history follows
        reorganisations); the stored names are what it falls back to if an area/ward has been removed."""
        names = {}
        for m in METRICS:
            names[m["formTitleWeekly"]] = (m["key"], "w"); names[m["formTitleMonthly"]] = (m["key"], "m")
        metrics = {m["key"]: {"wa": "", "wg": "", "ma": "", "mg": ""} for m in METRICS}
        for ind, kind, v in rep["values"]:
            if ind in names:
                key, per = names[ind]; metrics[key][per + ("a" if kind == "actual" else "g")] = self._fmt(v)
        sid = rep["form_submission_id"]
        loc = {"area": rep["area_name"], "ward": rep["ward_name"], "date": rep["date"], "metrics": copy.deepcopy(metrics)}
        return {"id": sid or f"r{rep['id']}", "submissionId": sid, "reportId": rep["id"], "source": "form" if sid else "manual", "responseId": "",
                "status": "submitted", "submittedBy": rep["by"] or None, "submittedAt": rep["at"] or None, "edited": False, "notes": "",
                "zoneId": rep["zone_id"], "zoneName": rep["zone_name"], "areaId": rep["area_id"], "area": rep["area_name"], "wardId": rep["ward_id"],
                "ward": rep["ward_name"], "stake": rep["stake_name"], "date": rep["date"], "formEmail": rep["email"] if sid else "", "metrics": metrics,
                "rawSubmittedAt": "", "original": loc}

    async def _check_email(self, e: dict) -> None:
        """Compare the address the form was submitted from with the area's email and its missionaries (see directory.py)."""
        if e.get("source") == "form" and self.directory is not None:
            e["formEmailCheck"] = await self.directory.check(e)

    async def get(self, id_: str) -> dict | None:
        if self.store.has_reports:
            rep = None
            if id_.startswith("r") and id_[1:].isdigit():
                rep = await self._db(self.store.report_by_id, id_[1:])
            elif id_.isdigit():
                rows = await self.source.by_ids([id_])
                if rows and rows[0].get("status") == self.s.status_submitted:
                    rep = (await self._db(self.store.reports_for_submissions, [id_])).get(id_)
            if rep:
                e, _ = self._finish(self._entry_from_report(rep), None, None, await self.structure.get())
                await self._check_email(e)
                return e
        ov = await self._db(self.store.get, id_)
        if ov and ov.get("deleted"):
            return None
        if ov and ov.get("manual"):
            e = self.merge(None, ov, id_)
        else:
            rows = await self.source.by_ids([id_])
            if not rows or (self.store.has_reports and rows[0].get("status") == self.s.status_submitted):
                return None
            e = self.merge(await self._base(rows[0]), ov)
        led = (await self._db(self.store.placements, [id_])).get(id_)
        e, new = self._finish(e, ov, led, await self.structure.get())
        if new:
            await self._db(self.store.put_placements, {id_: new})
        await self._check_email(e)
        return e

    # ---- writes ------------------------------------------------------------------------------
    async def create(self, user: dict, zone_id: str, inp: dict) -> dict:
        self.assert_zone(user, zone_id)
        id_ = "m-" + secrets.token_hex(6)
        structure = await self.structure.get()
        zname = next((z["name"] for z in structure["zones"] if z["id"] == zone_id), "")
        entry = {"id": id_, "zoneId": zone_id, "zoneName": zname, "source": "manual", "responseId": "", **self._with_ids(self.clean_fields(inp), structure)}
        await self._db(self.store.patch, id_, {"manual": True, "status": "pending", "entry": entry})
        await self._db(self.store.audit, user["email"], "create", id=id_)
        return await self.get(id_)

    async def _editable(self, user: dict, id_: str) -> dict:
        cur = await self.get(id_)
        if not cur:
            raise ServiceError(404, "Entry not found.")
        self.assert_zone(user, cur["zoneId"])
        if cur["status"] == "submitted":
            raise ServiceError(409, "Entry is submitted and locked.")
        return cur

    async def save(self, user: dict, id_: str, inp: dict) -> dict:
        cur = await self._editable(user, id_)
        f, ov = self._with_ids(self.clean_fields(inp), await self.structure.get(), cur), await self._db(self.store.get, id_)
        if ov and ov.get("manual"):
            await self._db(self.store.patch, id_, {"entry": {**ov["entry"], **f}})
        else:
            await self._db(self.store.patch, id_, {"fields": f})
        await self._db(self.store.audit, user["email"], "edit", id=id_)
        return await self.get(id_)

    async def remove(self, user: dict, id_: str) -> None:
        await self._editable(user, id_)
        ov = await self._db(self.store.get, id_)
        if ov and ov.get("manual"):
            await self._db(self.store.remove, id_)
        else:
            await self._db(self.store.patch, id_, {"deleted": True})
        await self._db(self.store.audit, user["email"], "delete", id=id_)

    async def _week(self, zone_id: str, ws: str):
        we = add_days(ws, 6)
        week = await self.list(zone_id, ws, we)
        hist = [e for e in await self.list(zone_id, add_days(ws, -91), add_days(ws, -1)) if e["status"] == "submitted"]
        return we, week, hist

    async def submit(self, user: dict, zone_id: str, ws: str, ids: list[str] | None) -> dict:
        self.assert_zone(user, zone_id)
        if not is_date(ws):
            raise ServiceError(400, "Bad week.")
        we, week, hist = await self._week(zone_id, ws)
        structure = await self.structure.get()
        pending = [e for e in week if e["status"] != "submitted" and (ids is None or e["id"] in ids)]
        details = []
        for e in pending:
            errs = [i for i in validation.validate(e, {"structure": structure, "zoneId": zone_id, "weekStart": ws, "weekEnd": we,
                                                       "siblings": week, "history": hist}) if i["level"] == "error"]
            if errs:
                more = f" (+{len(errs) - 1} more)" if len(errs) > 1 else ""
                details.append(f"{e['area'] or '—'} / {e['ward'] or '—'}: {errs[0]['msg']}{more}")
        if details:
            raise ServiceError(422, "Fix errors before submitting", details)
        now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        if self.store.has_reports:               # outside debug: each entry becomes a report (+ its values) and its submission is marked "submitted"
            items = [self._report_from(e, user, structure) for e in pending]
            await self._db(self.store.submit_reports, items, user["email"])
            for e in pending:
                if e.get("source") == "manual":                      # a manual entry has no submission: the report replaces it
                    await self._db(self.store.remove, e["id"])
        else:
            for e in pending:
                await self._db(self.store.patch, e["id"], {"status": "submitted", "submittedBy": user["email"], "submittedAt": now})
        await self._db(self.store.audit, user["email"], "submit", zoneId=zone_id, weekStart=ws, count=len(pending))
        return {"ok": True, "submitted": len(pending)}

    @staticmethod
    def _num(v) -> float | None:
        s = str(v if v is not None else "").strip()
        return float(s) if s else None

    def _report_from(self, e: dict, user: dict, structure: dict):
        """The report row and the value rows for one confirmed entry. Ids come from the current organisation graph."""
        ix = _index(structure)
        hit = ix["areaById"].get(str(e.get("areaId") or ""))
        wid = str(e.get("wardId") or "")
        if not hit or not wid or wid not in ix["wardNameById"]:
            raise ServiceError(422, f"{e.get('area') or '—'} / {e.get('ward') or '—'}: the area or ward is not in the organisation data, so it cannot be reported. Pick them again.")
        zone, area = hit
        stake = ix["stakes"].get(norm(ix["stakeOf"].get(norm(ix["wardNameById"][wid]), "")))
        try:
            toint = lambda v: int(v) if str(v or "").strip() else None
            report = {"form_submission_id": toint(e.get("submissionId")), "area_id": toint(area["id"]), "area_name": area["name"],
                      "district_id": toint(area.get("districtId")), "district_name": area.get("districtName") or None,
                      "zone_id": toint(zone["id"]), "zone_name": zone["name"], "ward_id": toint(wid), "ward_name": ix["wardNameById"][wid],
                      "stake_id": toint(stake["id"]) if stake else None, "stake_name": stake["name"] if stake else None, "date": e["date"],
                      "email": (e.get("formEmail") or user["email"] or None)}
        except ValueError:
            raise ServiceError(500, "The organisation ids are not numbers; reports need the organisation tables' bigint ids.")
        values = []
        for m in METRICS:
            v = e["metrics"][m["key"]]
            for fld, title, kind in (("wa", "formTitleWeekly", "actual"), ("wg", "formTitleWeekly", "goal"), ("ma", "formTitleMonthly", "actual"), ("mg", "formTitleMonthly", "goal")):
                x = self._num(v.get(fld))
                if x is not None:
                    values.append((m[title], kind, x))
        return report, values

    async def unlock(self, user: dict, zone_id: str, ws: str, reason: str) -> dict:
        self.assert_zone(user, zone_id)
        if not is_date(ws):
            raise ServiceError(400, "Bad week.")
        for e in await self.list(zone_id, ws, add_days(ws, 6)):
            if e["status"] != "submitted":
                continue
            if self.store.has_reports:           # take the report back: the submission is waiting again; a manual entry becomes a draft again
                rep = await self._db(self.store.delete_report, str(e["reportId"]), user["email"])
                if not rep["form_submission_id"]:
                    mid = "m-" + secrets.token_hex(6)
                    entry = {"id": mid, "zoneId": e["zoneId"], "zoneName": e["zoneName"], "source": "manual", "responseId": "",
                             **{k: e[k] for k in ("area", "ward", "areaId", "wardId", "date", "notes", "metrics")}}
                    await self._db(self.store.patch, mid, {"manual": True, "status": "pending", "entry": entry})
            else:
                await self._db(self.store.patch, e["id"], {"status": "pending", "submittedBy": None, "submittedAt": None})
        await self._db(self.store.audit, user["email"], "unlock", zoneId=zone_id, weekStart=ws, reason=_clip(reason, 300))
        return {"ok": True}

    # ---- fake mode / debugging ---------------------------------------------------------------
    async def seed_fake_history(self) -> None:
        """Pretend earlier weeks were already submitted so monthly calculations have history."""
        structure = await self.structure.get()
        cw = week_start(today_local(self.s.time_zone), self.s.week_starts_on)
        for z in structure["zones"]:
            hist: list[dict] = []
            for w in range(-5, 0):
                ws = add_days(cw, 7 * w)
                for e in await self.list(z["id"], ws, add_days(ws, 6)):
                    area = next((a for a in z["areas"] if a["name"] == e["area"]), None)
                    if not area:
                        continue
                    f = {"area": e["area"], "ward": e["ward"] or area["wards"][0], "date": e["date"], "notes": "", "metrics": copy.deepcopy(e["metrics"])}
                    f = self._with_ids(f, structure)
                    tmp = {**e, **f}
                    for m in METRICS:
                        b = validation.breakdown(tmp, hist, m["key"]); f["metrics"][m["key"]]["ma"] = str(b["ma"]);
                    await self._db(self.store.patch, e["id"], {"fields": f, "status": "submitted", "submittedBy": "fake.seed", "submittedAt": ws + "T20:00:00Z"})
                    hist.append({**tmp, **f, "status": "submitted"})

    async def unmatched(self, days: int = 60) -> dict:
        """Submissions the structure cannot place, grouped by what to fix. Each value is how many submissions had it."""
        structure = await self.structure.get()
        out = {"unknownWards": {}, "unknownAreas": {}, "wardNotInArea": {}, "ambiguousWardNoArea": {}, "noZone": {}}
        unplaced = []
        names = {"unknown_ward": "unknownWards", "unknown_area": "unknownAreas", "ward_not_in_area": "wardNotInArea", "ambiguous_ward": "ambiguousWardNoArea"}
        rows = await self.source.recent(days, 2000)
        led = await self._db(self.store.placements, [r["id"] for r in rows])
        for r in rows:
            p = parse(r["payload"], self.mapping)
            l = led.get(r["id"]) or {}
            if l.get("wardId") or (l.get("areaId") and not p["ward"]):
                continue                                  # placed by id (e.g. submitted under a name that was later renamed): nothing to fix
            loc = locate(structure, p)
            for code in loc["problems"]:
                if code == "no_zone":
                    key = f'ward "{p["ward"] or "(blank)"}", area "{p["area"] or "(blank)"}"'; out["noZone"][key] = out["noZone"].get(key, 0) + 1
                    if len(unplaced) < 100:      # nobody can see these in the portal until the name is fixed or aliased
                        unplaced.append({"submissionId": r["id"], "submittedAt": r["payload"].get("submitted_at", ""),
                                         "ward": p["ward"], "area": p["area"]})
                else:
                    key = {"unknown_ward": p["ward"], "unknown_area": p["area"], "ward_not_in_area": f'{p["area"]} / {p["ward"]}',
                           "ambiguous_ward": p["ward"]}[code] or "(blank)"
                    bucket = out[names[code]]; bucket[key] = bucket.get(key, 0) + 1
        return {"submissionsChecked": len(rows), **out, "unplaced": unplaced, "structureIssues": structure.get("issues", [])}

    async def form_report(self, days: int = 60) -> dict:
        """What the form actually contains: every question title/id seen in recent submissions, which part of the mapping
        uses it, and the values given for zone/stake/area/ward questions. Use it to write the mapping file."""
        seen: dict[str, dict] = {}
        values: dict[str, dict[str, int]] = {r: {} for r in ("ward", "area", "stake", "zone")}
        roles = {**{f"question:{k}": q for k, q in self.mapping.questions.items()}, **{f"metric:{k}:weekly": q for k, q in self.mapping.metrics.items()},
                 **{f"metric:{k}:monthly": q for k, q in self.mapping.monthly.items()}}
        rows = await self.source.recent(days, 2000)
        for r in rows:
            for qid, a in ((r["payload"].get("answers") or {}).items()):
                if not isinstance(a, dict):
                    continue
                e = seen.setdefault(norm(a.get("title")), {"title": str(a.get("title", "")).strip(), "ids": set(), "count": 0, "samples": []})
                e["ids"].add(str(qid)); e["count"] += 1
                v = str(a.get("value", "")).strip()
                if v and len(e["samples"]) < 4 and v not in e["samples"]:
                    e["samples"].append(v)
                for role, q in self.mapping.questions.items():
                    if role in values and q.matches(qid, a.get("title")) and v:
                        values[role][v] = values[role].get(v, 0) + 1
        out_q = []
        for e in sorted(seen.values(), key=lambda e: -e["count"]):
            used = [name for name, q in roles.items() if any(q.matches(i, e["title"]) for i in e["ids"])]
            out_q.append({"title": e["title"], "ids": sorted(e["ids"])[:6], "count": e["count"], "usedFor": used, "samples": e["samples"]})
        missing = [name for name, q in roles.items() if q and not any(name in o["usedFor"] for o in out_q)]
        unconfigured = [name for name, q in roles.items() if not q]
        return {"submissionsChecked": len(rows), "questions": out_q,
                "configuredButNotFoundInForm": missing, "notConfigured": unconfigured,
                "valuesSeen": {k: dict(sorted(v.items(), key=lambda kv: -kv[1])[:200]) for k, v in values.items() if v}}
