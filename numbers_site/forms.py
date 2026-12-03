"""Form payload -> portal entry. Matches public/js/transform.js. Answers are matched by question TITLE (question ids
differ between zones)."""
from __future__ import annotations

import copy
import re

from .config import SHARED
from .util import iso_utc, local_date, new_id
import json

_cfg = json.loads((SHARED / "metrics.json").read_text())
METRICS: list[dict] = _cfg["metrics"]
FORM_QUESTIONS: dict = _cfg["formQuestions"]
_AB = re.compile(r"^(\d+)\s*/\s*(\d+)$")


def norm(s) -> str:
    return " ".join(str(s if s is not None else "").split()).lower()


def split_ab(v) -> tuple[str, str]:
    s = str(v if v is not None else "").strip()
    m = _AB.match(s)
    return (m.group(1), m.group(2)) if m else (s, "")


def parse(payload: dict) -> dict:
    by_title: dict[str, object] = {}
    answers = (payload or {}).get("answers") or {}
    for a in answers.values():
        if isinstance(a, dict):
            by_title[norm(a.get("title"))] = a.get("value")
    metrics = {}
    for m in METRICS:
        wa, wg = split_ab(by_title.get(norm(m["formTitle"])))
        metrics[m["key"]] = {"wa": wa, "wg": wg, "ma": "", "mg": ""}

    def text(key):
        v = by_title.get(norm(FORM_QUESTIONS[key]))
        return str(v if v is not None else "").strip()

    return {"zoneName": text("zone"), "area": text("area"), "metrics": metrics}


def payload_to_entry(payload: dict, structure: dict, submitted_at, tz: str) -> dict:
    p = parse(payload)
    zone = next((z for z in structure["zones"] if norm(z["name"]) == norm(p["zoneName"])), None)
    area_def = next((a for a in zone["areas"] if norm(a["name"]) == norm(p["area"])), None) if zone else None
    when = submitted_at or payload.get("submitted_at")
    ward = area_def["wards"][0] if area_def and len(area_def["wards"]) == 1 else ""
    area = area_def["name"] if area_def else p["area"]
    date = local_date(when, tz)
    rid = payload.get("response_id") or ""
    return {
        "id": rid or new_id(), "responseId": rid, "source": "form", "status": "pending",
        "zoneId": zone["id"] if zone else "", "zoneName": p["zoneName"], "area": area, "ward": ward, "date": date,
        "metrics": p["metrics"], "notes": "", "rawSubmittedAt": iso_utc(when),
        "original": {"area": area, "ward": ward, "date": date, "metrics": copy.deepcopy(p["metrics"])},
    }
