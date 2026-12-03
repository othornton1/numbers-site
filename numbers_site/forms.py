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
    return {"zoneName": _text(_pick(answers, q["zone"])), "stake": _text(_pick(answers, q["stake"])),
            "area": _text(_pick(answers, q["area"])), "ward": _text(_pick(answers, q["ward"])), "metrics": metrics}


def find_stake(structure: dict, text: str) -> dict | None:
    """A stake from the form answer: by name, or by unit number."""
    t = norm(text)
    return next((k for k in structure.get("stakes", []) if t and (norm(k["name"]) == t or norm(k.get("unitNumber", "")) == t)), None) if t else None


def zone_for(structure: dict, parsed: dict, mapping: FormMapping) -> dict | None:
    if mapping.report_by == "stake":
        stake = find_stake(structure, parsed["stake"])
        keys = [norm(parsed["stake"])] + ([norm(stake["name"]), norm(stake.get("unitNumber", ""))] if stake else [])
        zid = next((structure.get("stakeZones", {}).get(k) for k in keys if k and k in structure.get("stakeZones", {})), None)
        return next((z for z in structure["zones"] if z["id"] == zid), None)
    return next((z for z in structure["zones"] if norm(z["name"]) == norm(parsed["zoneName"])), None)


def payload_to_entry(payload: dict, structure: dict, submitted_at, tz: str, mapping: FormMapping = DEFAULT_MAPPING) -> dict:
    p = parse(payload, mapping)
    zone = zone_for(structure, p, mapping)
    area_def = next((a for a in zone["areas"] if norm(a["name"]) == norm(p["area"])), None) if zone else None
    when = submitted_at or payload.get("submitted_at")
    area = area_def["name"] if area_def else p["area"]
    ward = area_def["wards"][0] if area_def and len(area_def["wards"]) == 1 else ""
    if p["ward"]:                                                       # the form itself names the ward
        pool = area_def["wards"] if area_def else [w for k in structure.get("stakes", []) for w in k["wards"]]
        ward = next((w for w in pool if norm(w) == norm(p["ward"])), p["ward"])
    stake = find_stake(structure, p["stake"])
    date = local_date(when, tz)
    rid = payload.get("response_id") or ""
    return {
        "id": rid or new_id(), "responseId": rid, "source": "form", "status": "pending",
        "zoneId": zone["id"] if zone else "", "zoneName": p["zoneName"], "stake": stake["name"] if stake else p["stake"],
        "area": area, "ward": ward, "date": date,
        "metrics": p["metrics"], "notes": "", "rawSubmittedAt": iso_utc(when),
        "original": {"area": area, "ward": ward, "date": date, "metrics": copy.deepcopy(p["metrics"])},
    }
