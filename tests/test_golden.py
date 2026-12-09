"""The Python rules must reproduce, exactly, what the browser JavaScript produces (tests/golden/golden.json)."""
import pytest

from numbers_site import forms, util, validation


def test_util(golden):
    for c in golden["util"]["weekStart"]:
        assert util.week_start(c["date"], c["startsOn"]) == c["out"], c
    for c in golden["util"]["addDays"]:
        assert util.add_days(c["date"], c["n"]) == c["out"], c
    for c in golden["util"]["isDate"]:
        assert util.is_date(c["in"]) == c["out"], c
    for c in golden["util"]["monthKey"]:
        assert util.month_key(c["in"]) == c["out"], c


def test_transform(golden):
    for c in golden["transform"]:
        got = forms.parse(c["payload"])                      # Python also reads stake/ward; the browser reference only zone/area/metrics
        assert {k: got[k] for k in c["parse"]} == c["parse"], c["payload"].get("response_id")
        entry = forms.payload_to_entry(c["payload"], golden["structure"], c["submittedAt"], golden["timeZone"])
        assert {k: entry[k] for k in c["entry"]} == c["entry"], c["payload"].get("response_id")
        assert set(entry) - set(c["entry"]) == {"stake", "areaId", "wardId", "submissionId"}


def test_metrics_file_matches_golden(golden):
    assert forms.METRICS == golden["metrics"] and forms.FORM_QUESTIONS == golden["formQuestions"]


def test_validation_and_breakdown(golden):
    shared_history = golden["history"]
    n_issues = 0
    for c in golden["validation"]:
        ctx = dict(c["ctx"]); ctx["history"] = ctx["history"] if ctx["history"] is not None else shared_history
        ctx["structure"] = golden["structure"]
        got = validation.validate(c["entry"], ctx)
        assert got == c["issues"], f"{c['name']}: {got} != {c['issues']}"
        n_issues += len(got)
        for key, exp in c["breakdown"].items():
            assert validation.breakdown(c["entry"], ctx["history"], key) == exp, f"{c['name']} breakdown {key}"
    assert len(golden["validation"]) > 300 and n_issues > 1000      # the fixtures really exercise the rules
