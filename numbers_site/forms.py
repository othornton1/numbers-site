"""Form payload -> portal entry. Matches public/js/transform.js. Answers are matched by question TITLE (question ids
differ between zones)."""
from __future__ import annotations

import copy
import json
import re

from .config import SHARED
from .mapping import DEFAULT as DEFAULT_MAPPING, FormMapping, Question
from .util import iso_utc, local_date, new_id, norm

_cfg = json.loads((SHARED / "metrics.json").read_text())
METRICS: list[dict] = _cfg["metrics"]
FORM_QUESTIONS: dict = _cfg["formQuestions"]
_AB = re.compile(r"^(\d+)\s*/\s*(\d+)$")


def split_ab(v) -> tuple[str, str]:
    s = str(v if v is not None else "").strip()
    m = _AB.match(s)
    return (m.group(1), m.group(2)) if m else (s, "")


def _pick(answers: dict, q: Question):
    """The answer for a question. If several answers match (e.g. one area question per zone), the last non-empty one wins."""
    found = None
    for qid, a in answers.items():
        if isinstance(a, dict) and q.matches(qid, a.get("title")):
            v = a.get("value")
            if found is None or str(v if v is not None else "").strip() != "":
                found = v
    return found


def _text(v) -> str:
    return str(v if v is not None else "").strip()


def parse(payload: dict, mapping: FormMapping = DEFAULT_MAPPING) -> dict:
    answers = (payload or {}).get("answers") or {}
    metrics = {}
    for m in METRICS:
        wa, wg = split_ab(_pick(answers, mapping.metrics[m["key"]]))
        metrics[m["key"]] = {"wa": wa, "wg": wg, "ma": "", "mg": ""}
    q = mapping.questions
    return {"zoneName": _text(_pick(answers, q["zone"])), "area": _text(_pick(answers, q["area"])),
            "ward": _text(_pick(answers, q["ward"])), "metrics": metrics}


def _index(structure: dict) -> dict:
    """Lookup tables over the structure (built once, kept on it). Names are compared case/space-insensitively; ids work too."""
    ix = structure.get("_idx")
    if ix:
        return ix
    zones, areas, wards, ward_areas, stake_of = {}, {}, {}, {}, {}
    for z in structure["zones"]:
        for k in (z["name"], z["id"]):
            zones.setdefault(norm(k), z)
        for a in z["areas"]:
            for k in (a["name"], a.get("id")):
                if k: areas.setdefault(norm(k), (z, a))
            for w in a["wards"]:
                wards.setdefault(norm(w), w); ward_areas.setdefault(norm(w), []).append((z, a))
    for k in structure.get("stakes", []):
        for w in k["wards"]:
            wards.setdefault(norm(w), w); stake_of.setdefault(norm(w), k["name"])
    for i, name in (structure.get("wardIds") or {}).items():
        wards.setdefault(norm(i), name); wards.setdefault(norm(name), name)
    ix = structure["_idx"] = {"zones": zones, "areas": areas, "wards": wards, "wardAreas": ward_areas, "stakeOf": stake_of}
    return ix


def locate(structure: dict, parsed: dict) -> dict:
    """Where an entry belongs, from what the form says. The ward and the area do the work; the zone follows from the area.
      area named and known            -> that area (and its zone)
      only the ward given             -> the one area that covers it; if several cover it, the zone only when they all share one
      neither works                   -> the zone answer, if the form still asks for one
    Returns zone, areaDef (either may be None), the ward name, and `problems` (codes for /api/debug/unmatched)."""
    ix, problems = _index(structure), []
    ward_txt, area_txt = parsed["ward"], parsed["area"]
    ward = ix["wards"].get(norm(ward_txt)) if norm(ward_txt) else None
    zone = area_def = None
    hit = ix["areas"].get(norm(area_txt)) if norm(area_txt) else None
    if hit:
        zone, area_def = hit
        if ward and not any(norm(w) == norm(ward) for w in area_def["wards"]):
            problems.append("ward_not_in_area")
    else:
        if norm(area_txt):
            problems.append("unknown_area")
        if ward:
            cands = ix["wardAreas"].get(norm(ward), [])
            if len(cands) == 1:
                zone, area_def = cands[0]
            elif len(cands) > 1:
                problems.append("ambiguous_ward")
                if len({z["id"] for z, _ in cands}) == 1:
                    zone = cands[0][0]
    if norm(ward_txt) and not ward:
        problems.append("unknown_ward")
    if not zone and norm(parsed["zoneName"]):
        zone = ix["zones"].get(norm(parsed["zoneName"]))
    if not zone:
        problems.append("no_zone")
    if not ward and not norm(ward_txt) and area_def and len(area_def["wards"]) == 1:
        ward = area_def["wards"][0]
    return {"zone": zone, "areaDef": area_def, "ward": ward if ward else ward_txt, "problems": problems}


def payload_to_entry(payload: dict, structure: dict, submitted_at, tz: str, mapping: FormMapping = DEFAULT_MAPPING) -> dict:
    p = parse(payload, mapping)
    loc = locate(structure, p)
    zone, area_def, ward = loc["zone"], loc["areaDef"], loc["ward"]
    when = submitted_at or payload.get("submitted_at")
    area = area_def["name"] if area_def else p["area"]
    date = local_date(when, tz)
    rid = payload.get("response_id") or ""
    return {
        "id": rid or new_id(), "responseId": rid, "source": "form", "status": "pending",
        "zoneId": zone["id"] if zone else "", "zoneName": zone["name"] if zone else p["zoneName"],
        "stake": _index(structure)["stakeOf"].get(norm(ward), ""),
        "area": area, "ward": ward, "date": date,
        "metrics": p["metrics"], "notes": "", "rawSubmittedAt": iso_utc(when),
        "original": {"area": area, "ward": ward, "date": date, "metrics": copy.deepcopy(p["metrics"])},
    }
