"""Where each piece of information comes from in the Google Form, and which stakes belong to which zones.
Defaults live in shared/metrics.json; a TOML file (FORM_MAPPING_FILE, see data/form_mapping.example.toml) overrides them.
Questions are matched by title (case/extra spaces ignored) and/or by question id."""
from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field

from .config import SHARED, Settings
from .util import norm

ROLES = ("zone", "stake", "area", "ward")
DEFAULT_STAKE_TITLE = "Pick your current Stake"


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
    report_by: str = "zone"                                   # "zone" | "stake"
    questions: dict[str, Question] = field(default_factory=dict)
    metrics: dict[str, Question] = field(default_factory=dict)
    zone_stakes: dict[str, list[str]] = field(default_factory=dict)
    source: str = "built-in defaults"

    def describe(self) -> dict:
        return {"reportBy": self.report_by, "source": self.source,
                "questions": {k: v.describe() for k, v in self.questions.items()},
                "metrics": {k: v.describe() for k, v in self.metrics.items()}, "zoneStakes": self.zone_stakes}


def default_mapping() -> FormMapping:
    cfg = json.loads((SHARED / "metrics.json").read_text())
    fq = cfg["formQuestions"]
    return FormMapping(
        report_by="zone",
        questions={"zone": question_from(fq["zone"], "zone"), "area": question_from(fq["area"], "area"),
                   "stake": question_from(DEFAULT_STAKE_TITLE, "stake"), "ward": Question()},
        metrics={m["key"]: question_from(m["formTitle"], m["key"]) for m in cfg["metrics"]})


def parse_mapping(raw: dict, base: FormMapping | None = None, source: str = "file") -> FormMapping:
    m = base or default_mapping()
    unknown = set(raw) - {"report_by", "questions", "metrics", "zone_stakes"}
    if unknown:
        raise MappingError(f"unknown top-level key(s) {sorted(unknown)}; allowed: report_by, [questions], [metrics], [zone_stakes]")
    report_by = str(raw.get("report_by", m.report_by)).strip().lower()
    if report_by not in ("zone", "stake"):
        raise MappingError('report_by must be "zone" or "stake"')
    questions = dict(m.questions)
    for k, spec in (raw.get("questions") or {}).items():
        if k not in ROLES:
            raise MappingError(f"[questions]: unknown role '{k}' (allowed: {', '.join(ROLES)})")
        questions[k] = question_from(spec, f"[questions].{k}")
    metrics = dict(m.metrics)
    for k, spec in (raw.get("metrics") or {}).items():
        if k not in metrics:
            raise MappingError(f"[metrics]: unknown metric '{k}' (known: {', '.join(metrics)})")
        metrics[k] = question_from(spec, f"[metrics].{k}")
    zs: dict[str, list[str]] = {}
    for zone, stakes in (raw.get("zone_stakes") or {}).items():
        if not isinstance(stakes, list) or not all(isinstance(x, (str, int)) for x in stakes):
            raise MappingError(f'[zone_stakes]."{zone}" must be a list of stake names or unit numbers')
        zs[str(zone)] = [str(x) for x in stakes]
    seen: dict[str, str] = {}
    for zone, stakes in zs.items():
        for st in stakes:
            if norm(st) in seen and seen[norm(st)] != zone:
                pass                      # a stake may span zones; stake-mode entries then go to the first zone listed
            seen.setdefault(norm(st), zone)
    out = FormMapping(report_by, questions, metrics, zs or m.zone_stakes, source)
    if out.report_by == "stake":
        if not out.questions["stake"]:
            raise MappingError('report_by = "stake" needs a [questions] stake entry')
        if not out.zone_stakes:
            raise MappingError('report_by = "stake" needs a [zone_stakes] table (which stakes belong to which zone)')
    elif not out.questions["zone"]:
        raise MappingError('report_by = "zone" needs a [questions] zone entry')
    return out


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
    if s.report_by:                                         # env override of the toggle
        m = parse_mapping({"report_by": s.report_by}, m, m.source + " + REPORT_BY")
    return m


DEFAULT = default_mapping()
