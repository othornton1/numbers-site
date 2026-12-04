"""Business logic: list/merge entries, save, delete, submit (server-side validation), unlock."""
from __future__ import annotations

import asyncio
import copy
import secrets
from datetime import datetime, timezone

from anyio import to_thread

from . import validation
from .config import Settings
from .errors import ServiceError
from .forms import METRICS, locate, parse, payload_to_entry
from .mapping import FormMapping
from .util import norm
from .sources import Source
from .store import Store
from .structure import StructureProvider
from .util import add_days, is_date, today_local, week_start


def _clip(v, n) -> str:
    return str(v if v is not None else "")[:n]


class Service:
    def __init__(self, s: Settings, source: Source, store: Store, structure: StructureProvider, mapping: FormMapping):
        self.s, self.source, self.store, self.structure, self.mapping = s, source, store, structure, mapping
        self._ready, self._lock = False, asyncio.Lock()

    async def ensure_ready(self) -> None:
        """Idempotent start-up (opens the DB pool, seeds fake history). Called by the app's lifespan and, because a host app
        that mounts us (e.g. NiceGUI) may not run our lifespan, lazily on the first request too."""
        if self._ready:
            return
        async with self._lock:
            if self._ready:
                return
            await self.source.open()
            if self.s.data_source == "fake" and await self._db(self.store.count) == 0:
                await self.seed_fake_history()
            self._ready = True

    async def shutdown(self) -> None:
        await self.source.close(); self.store.close(); self._ready = False

    async def _db(self, fn, *a, **kw):      # run blocking SQLite calls off the event loop
        return await to_thread.run_sync(lambda: fn(*a, **kw))

    # ---- helpers -----------------------------------------------------------------------------
    async def _base(self, row: dict) -> dict:
        return payload_to_entry(row["payload"], await self.structure.get(), row["submittedAt"], self.s.time_zone, self.mapping)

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
        for r in await self.source.by_date_range(frm, to):
            e = await self._base(r); found[e["id"]] = e
        moved = [i for i in await self._db(self.store.moved_ids, frm, to) if i not in found]
        if moved:
            for r in await self.source.by_response_ids(moved):
                e = await self._base(r); found[e["id"]] = e
        ovs = await self._db(self.store.get_many, list(found))
        out = []
        for id_, base in found.items():
            ov = ovs.get(id_)
            if ov and ov.get("deleted"):
                continue
            e = self.merge(base, ov)
            if e["zoneId"] == zone_id and frm <= e["date"] <= to:
                out.append(e)
        for id_, ov in await self._db(self.store.manual_in, zone_id, frm, to):
            if not ov.get("deleted"):
                out.append(self.merge(None, ov, id_))
        return out

    async def get(self, id_: str) -> dict | None:
        ov = await self._db(self.store.get, id_)
        if ov and ov.get("manual"):
            return None if ov.get("deleted") else self.merge(None, ov, id_)
        if ov and ov.get("deleted"):
            return None
        rows = await self.source.by_response_ids([id_])
        return self.merge(await self._base(rows[0]), ov) if rows else None

    # ---- writes ------------------------------------------------------------------------------
    async def create(self, user: dict, zone_id: str, inp: dict) -> dict:
        self.assert_zone(user, zone_id)
        id_ = "m-" + secrets.token_hex(6)
        entry = {"id": id_, "zoneId": zone_id, "source": "manual", "responseId": "", **self.clean_fields(inp)}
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
        await self._editable(user, id_)
        f, ov = self.clean_fields(inp), await self._db(self.store.get, id_)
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
        for e in pending:
            await self._db(self.store.patch, e["id"], {"status": "submitted", "submittedBy": user["email"], "submittedAt": now})
        await self._db(self.store.audit, user["email"], "submit", zoneId=zone_id, weekStart=ws, count=len(pending))
        return {"ok": True, "submitted": len(pending)}

    async def unlock(self, user: dict, zone_id: str, ws: str, reason: str) -> dict:
        self.assert_zone(user, zone_id)
        if not is_date(ws):
            raise ServiceError(400, "Bad week.")
        for e in await self.list(zone_id, ws, add_days(ws, 6)):
            if e["status"] == "submitted":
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
                    tmp = {**e, **f}
                    for m in METRICS:
                        b = validation.breakdown(tmp, hist, m["key"]); f["metrics"][m["key"]]["ma"] = str(b["ma"]); f["metrics"][m["key"]]["mg"] = str(b["mg"])
                    await self._db(self.store.patch, e["id"], {"fields": f, "status": "submitted", "submittedBy": "fake.seed", "submittedAt": ws + "T20:00:00Z"})
                    hist.append({**tmp, **f, "status": "submitted"})

    async def unmatched(self, days: int = 60) -> dict:
        """Submissions the structure cannot place, grouped by what to fix. Each value is how many submissions had it."""
        structure = await self.structure.get()
        out = {"unknownWards": {}, "unknownAreas": {}, "wardNotInArea": {}, "ambiguousWardNoArea": {}, "noZone": {}}
        names = {"unknown_ward": "unknownWards", "unknown_area": "unknownAreas", "ward_not_in_area": "wardNotInArea", "ambiguous_ward": "ambiguousWardNoArea"}
        rows = await self.source.recent(days, 2000)
        for r in rows:
            p = parse(r["payload"], self.mapping)
            loc = locate(structure, p)
            for code in loc["problems"]:
                if code == "no_zone":
                    key = f'ward "{p["ward"] or "(blank)"}", area "{p["area"] or "(blank)"}"'; out["noZone"][key] = out["noZone"].get(key, 0) + 1
                else:
                    key = {"unknown_ward": p["ward"], "unknown_area": p["area"], "ward_not_in_area": f'{p["area"]} / {p["ward"]}',
                           "ambiguous_ward": p["ward"]}[code] or "(blank)"
                    bucket = out[names[code]]; bucket[key] = bucket.get(key, 0) + 1
        return {"submissionsChecked": len(rows), **out, "structureIssues": structure.get("issues", [])}

    async def form_report(self, days: int = 60) -> dict:
        """What the form actually contains: every question title/id seen in recent submissions, which part of the mapping
        uses it, and the values given for zone/stake/area/ward questions. Use it to write the mapping file."""
        seen: dict[str, dict] = {}
        values: dict[str, dict[str, int]] = {r: {} for r in ("ward", "area", "zone")}
        roles = {**{f"question:{k}": q for k, q in self.mapping.questions.items()}, **{f"metric:{k}": q for k, q in self.mapping.metrics.items()}}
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
