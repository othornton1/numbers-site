"""Where each piece of information comes from in the Google Form.
Defaults live in shared/metrics.json; a TOML file (FORM_MAPPING_FILE, see data/form_mapping.example.toml) overrides them.
Questions are matched by title (case/extra spaces ignored) and/or by question id."""
from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field

from .config import SHARED, Settings
from .util import norm

ROLES = ("ward", "area", "stake", "zone")
DEFAULT_WARD_TITLE = "Pick your Ward / Branch"
LEGACY = {"report_by": "the form no longer needs a zone/stake toggle: the zone is worked out from the ward and area",
          "zone_stakes": "stakes and wards now come from the organisation database, so there is no stake-to-zone table to maintain"}


class MappingError(ValueError):
    pass


@dataclass(frozen=True)
class Question:
    titles: frozenset = frozenset()   # normalised titles
    ids: frozenset = frozenset()

    def matches(self, qid: str, title) -> bool:
        return str(qid) in self.ids or (bool(self.titles) and norm(title) in self.titles)

    def __bool__(self) -> bool:
        return bool(self.titles or self.ids)

    def describe(self) -> dict:
        return {"titles": sorted(self.titles), "ids": sorted(self.ids)}


def _as_list(v) -> list:
    return [] if v is None else v if isinstance(v, list) else [v]


def question_from(spec, where: str) -> Question:
    if isinstance(spec, str):
        spec = {"title": spec}
    if not isinstance(spec, dict):
        raise MappingError(f"{where}: expected e.g. {{ title = \"...\" }}")
    extra = set(spec) - {"title", "titles", "id", "ids"}
    if extra:
        raise MappingError(f"{where}: unknown key(s) {sorted(extra)} (use title / titles / id / ids)")
    titles = [norm(t) for t in _as_list(spec.get("title")) + _as_list(spec.get("titles")) if str(t).strip()]
    ids = [str(i).strip() for i in _as_list(spec.get("id")) + _as_list(spec.get("ids")) if str(i).strip()]
    return Question(frozenset(titles), frozenset(ids))


@dataclass
class FormMapping:
    questions: dict[str, Question] = field(default_factory=dict)
    metrics: dict[str, Question] = field(default_factory=dict)         # weekly "actual/goal" question per metric
    monthly: dict[str, Question] = field(default_factory=dict)         # monthly "actual/goal" question per metric
    source: str = "built-in defaults"
    warnings: list[str] = field(default_factory=list)

    def describe(self) -> dict:
        return {"source": self.source, "warnings": self.warnings,
                "questions": {k: v.describe() for k, v in self.questions.items()},
                "metrics": {k: {"weekly": v.describe(), "monthly": self.monthly[k].describe()} for k, v in self.metrics.items()}}


def default_mapping() -> FormMapping:
    cfg = json.loads((SHARED / "metrics.json").read_text())
    fq = cfg["formQuestions"]
    return FormMapping(
        questions={"ward": question_from(fq.get("ward") or DEFAULT_WARD_TITLE, "ward"), "area": question_from(fq["area"], "area"),
                   "stake": question_from(fq.get("stake", ""), "stake"), "zone": question_from(fq.get("zone", ""), "zone")},
        metrics={m["key"]: question_from(m["formTitleWeekly"], m["key"]) for m in cfg["metrics"]},
        monthly={m["key"]: question_from(m["formTitleMonthly"], m["key"]) for m in cfg["metrics"]})


def parse_mapping(raw: dict, base: FormMapping | None = None, source: str = "file") -> FormMapping:
    m = base or default_mapping()
    warnings = list(m.warnings)
    for key, why in LEGACY.items():
        if key in raw:
            warnings.append(f"[{key}] in the mapping file is ignored: {why}. You can delete it.")
    unknown = set(raw) - {"questions", "metrics"} - set(LEGACY)
    if unknown:
        raise MappingError(f"unknown top-level key(s) {sorted(unknown)}; allowed: [questions], [metrics]")
    questions = dict(m.questions)
    for k, spec in (raw.get("questions") or {}).items():
        if k not in ROLES:
            raise MappingError(f"[questions]: unknown role '{k}' (allowed: {', '.join(ROLES)})")
        questions[k] = question_from(spec, f"[questions].{k}")
    metrics, monthly = dict(m.metrics), dict(m.monthly)
    for k, spec in (raw.get("metrics") or {}).items():
        if k not in metrics:
            raise MappingError(f"[metrics]: unknown metric '{k}' (known: {', '.join(metrics)})")
        if isinstance(spec, dict) and (set(spec) & {"weekly", "monthly"}):          # NPBT = { weekly = "NPBT Weekly", monthly = "NPBT Monthly" }
            extra = set(spec) - {"weekly", "monthly"}
            if extra:
                raise MappingError(f"[metrics].{k}: unknown key(s) {sorted(extra)} (use weekly / monthly)")
            if "weekly" in spec: metrics[k] = question_from(spec["weekly"], f"[metrics].{k}.weekly")
            if "monthly" in spec: monthly[k] = question_from(spec["monthly"], f"[metrics].{k}.monthly")
        else:                                                                       # NPBT = "NPBT Weekly": just the weekly question
            metrics[k] = question_from(spec, f"[metrics].{k}")
    if not questions["ward"] and not questions["area"]:
        raise MappingError("[questions] needs at least a ward or an area question: that is how an entry finds its zone")
    return FormMapping(questions, metrics, monthly, source, warnings)


def load_mapping(s: Settings) -> FormMapping:
    m = default_mapping()
    path = s.form_mapping_path
    if path:
        try:
            m = parse_mapping(tomllib.loads(path.read_text(encoding="utf-8")), m, str(path))
        except FileNotFoundError:
            raise MappingError(f"FORM_MAPPING_FILE not found: {path}")
        except tomllib.TOMLDecodeError as e:
            raise MappingError(f"{path}: not valid TOML: {e}")
        except MappingError as e:
            raise MappingError(f"{path}: {e}")
    return m


DEFAULT = default_mapping()
