"""Validation rules. A line-by-line port of public/js/validation.js: the browser uses the JS for instant feedback, the
server re-checks with this on submit. tests/golden/golden.json (generated from the JS) keeps the two identical."""
from __future__ import annotations

from .forms import METRICS
from .util import add_days, is_date, is_non_neg_int, month_key, week_start

NAME = {"wa": "weekly actual", "wg": "weekly goal", "ma": "monthly actual", "mg": "monthly goal"}
_FIELDS = ("wa", "wg", "ma", "mg")


def _s(v) -> str:
    return str(v if v is not None else "")


def _val(v) -> int:
    return int(_s(v).strip()) if is_non_neg_int(v) else 0


def _metric(key: str) -> dict:
    return next(m for m in METRICS if m["key"] == key)


def same_place(h: dict, e: dict) -> bool:
    """Is this history row the same team/ward as the entry? By id when both know their ids (survives renames; a ward that moved to
    another area starts a new series), otherwise by names. Matches samePlace in public/js/validation.js."""
    if h.get("wardId") and e.get("wardId") and h.get("areaId") and e.get("areaId"):
        return h["wardId"] == e["wardId"] and h["areaId"] == e["areaId"]
    return h.get("area") == e.get("area") and h.get("ward") == e.get("ward")


def breakdown(entry: dict, history: list[dict], key: str) -> dict:
    """Calculated monthly figure. Normal stats: this month's already-submitted weeks for the same ward + this week.
    Snapshot stats (OD): the value at the end of the period, i.e. this week's value, never a sum."""
    m = _metric(key)
    cell = entry["metrics"][key]
    this_wk = {"date": entry["date"], "wa": _val(cell.get("wa")), "wg": _val(cell.get("wg"))}
    parts: list[dict] = []
    if is_date(entry["date"]):
        mk, ws = month_key(entry["date"]), week_start(entry["date"])
        sel = [h for h in history if same_place(h, entry)
               and month_key(h["date"]) == mk and h["date"] < ws and h.get("id") != entry.get("id")]
        sel.sort(key=lambda h: h["date"])
        parts = [{"date": h["date"], "wa": _val((h["metrics"].get(key) or {}).get("wa")),
                  "wg": _val((h["metrics"].get(key) or {}).get("wg"))} for h in sel]
    if m.get("snapshot"):
        return {"snapshot": True, "parts": [], "thisWk": this_wk, "ma": this_wk["wa"], "mg": this_wk["wg"]}
    return {"snapshot": False, "parts": parts, "thisWk": this_wk,
            "ma": sum(p["wa"] for p in parts) + this_wk["wa"], "mg": sum(p["wg"] for p in parts) + this_wk["wg"]}


def validate(entry: dict, ctx: dict) -> list[dict]:
    out: list[dict] = []

    def add(level, field, msg):
        out.append({"level": level, "field": field, "msg": msg})

    structure, zone_id = ctx["structure"], ctx["zoneId"]
    week_start_, week_end = ctx["weekStart"], ctx["weekEnd"]
    siblings, history = ctx.get("siblings") or [], ctx.get("history") or []
    zone = next((z for z in structure["zones"] if z["id"] == zone_id), None)
    area, ward, date = _s(entry.get("area")), entry.get("ward"), entry.get("date")

    if not area.strip():
        add("error", "area", "Area is required.")
    area_def = next((a for a in zone["areas"] if a["name"] == entry.get("area")), None) if zone else None
    if area.strip() and not area_def:
        add("error", "area", f'"{area}" is not an area in this zone.')
    if not ward:
        add("error", "ward", "Ward is required.")
    elif area_def and ward not in area_def["wards"]:
        add("error", "ward", f"{ward} is not one of {area_def['name']}'s wards.")

    if not is_date(date):
        add("error", "date", "A valid date is required.")
    elif date < week_start_ or date > week_end:
        add("error", "date", f"Date is outside this week ({week_start_} to {week_end}).")

    if area and ward and any(s.get("id") != entry.get("id") and s.get("area") == area and s.get("ward") == ward for s in siblings):
        add("error", "ward", f"Duplicate entry for {area} / {ward} this week.")

    if entry.get("formEmailCheck") == "mismatch":
        add("warning", "email", f"Submitted from {_s(entry.get('formEmail'))}, which is not this area's email or a missionary assigned to it.")

    for m in METRICS:
        k, label, v = m["key"], m["label"], entry["metrics"][m["key"]]
        for f in _FIELDS:
            raw = _s(v.get(f)).strip()
            if raw == "":
                add("error", f"{k}.{f}", f"{label}: {NAME[f]} is blank (enter 0 if none).")
            elif not is_non_neg_int(raw):
                add("error", f"{k}.{f}", f'{label}: "{raw}" must be a whole number, 0 or more.')
        ok = {f: is_non_neg_int(v.get(f)) for f in _FIELDS}
        n = {f: int(_s(v.get(f)).strip()) if ok[f] else None for f in _FIELDS}
        wa, wg, ma, mg = n["wa"], n["wg"], n["ma"], n["mg"]
        snap = bool(m.get("snapshot"))
        if ok["wa"]:
            if wa > m["hardMax"]:
                add("error", f"{k}.wa", f"{label}: weekly actual {wa} is above the plausible maximum ({m['hardMax']}).")
            elif wa > m["softMax"]:
                add("warning", f"{k}.wa", f"{label}: weekly actual {wa} is unusually high (>{m['softMax']}). Confirm with the area.")
            if not snap and ok["ma"] and ma < wa:
                add("error", f"{k}.ma", f"{label}: monthly actual ({ma}) cannot be less than weekly actual ({wa}).")
            if ok["wg"] and wg == 0 and wa > 0:
                add("warning", f"{k}.wg", f"{label}: weekly goal is 0 but actual is {wa}.")
        if not snap and ok["wg"] and ok["mg"] and mg < wg:
            add("error", f"{k}.mg", f"{label}: monthly goal ({mg}) is less than weekly goal ({wg}).")
        if area and ward and is_date(date) and ok["wa"]:
            c = breakdown(entry, history, k)
            what = (f"should equal this week's value ({c['ma']}); {label} is a snapshot, not a total" if snap
                    else f"does not match calculated {c['ma']} (submitted weeks this month + this week)")
            if ok["ma"] and ma != c["ma"]:
                add("warning", f"{k}.ma", f"{label}: monthly actual {ma} {what}.")
            if ok["mg"] and mg != c["mg"]:
                goal = f"should equal this week's goal ({c['mg']})" if snap else f"does not match calculated {c['mg']}"
                add("warning", f"{k}.mg", f"{label}: monthly goal {mg} {goal}.")
    return out
