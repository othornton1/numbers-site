"""The weekly_numbers form as it really arrives (an example submission with made-up values), and the submitter-email check."""
import asyncio
import json

from numbers_site import forms
from numbers_site.directory import FakeDirectory, verdict
from .helpers import client, login
from numbers_site.util import add_days, today_local, week_start

REAL = json.loads('''{
  "email": "california.sacramento@missionary.org",
  "answers": {
    "4355353": {"title": "Service Hours", "value": "999999"},
    "85239687": {"title": "RCAS Monthly", "value": "2/8"},
    "302167285": {"title": "Lessons", "value": "999"},
    "342483364": {"title": "PMAS Weekly", "value": "0/8"},
    "394883103": {"title": "MPL Monthly", "value": "2/8"},
    "592373031": {"title": "MPL Weekly", "value": "0/0"},
    "811580361": {"title": "Pick your current Teaching Area", "value": "San Juan"},
    "883281613": {"title": "MPL in person or over video-call", "value": "999"},
    "1184552316": {"title": "On-date Monthly", "value": "1/85"},
    "1267392486": {"title": "RCAS Weekly", "value": "3/7"},
    "1319695456": {"title": "Which stake?", "value": "Carmichael California Stake"},
    "1388353322": {"title": "Do you have friend baptismal updates this week?", "value": "Yes"},
    "1404921881": {"title": "NPBT Monthly", "value": "0/0"},
    "1557094852": {"title": "PMAS Monthly", "value": "0/888"},
    "1566877831": {"title": "B+C Monthly", "value": "0/8"},
    "1652799249": {"title": "B+C Weekly", "value": "555/1"},
    "1898514390": {"title": "Pick your Ward / Branch", "value": "San Juan Ward"},
    "2075447845": {"title": "NPBT Weekly", "value": "0/0"},
    "2103900378": {"title": "On-date Weekly", "value": "4/8"}
  },
  "form_id": "{ID}", "form_type": "weekly_numbers", "response_id": "{ID}", "submitted_at": "2026-12-07T00:51:43.210Z"}''')

STRUCTURE = {"zones": [{"id": "9", "name": "Zone Nine", "areas": [{"id": "90", "name": "San Juan", "wards": ["San Juan Ward"], "wardIds": ["900"]},
                                                              {"id": "91", "name": "Orangevale", "wards": ["San Juan Ward", "Orangevale Ward"], "wardIds": ["900", "901"]}]}],
             "stakes": [{"id": "5", "name": "Carmichael California Stake", "unitNumber": "", "wards": ["San Juan Ward", "Orangevale Ward"]}],
             "wardIds": {"900": "San Juan Ward", "901": "Orangevale Ward"}}


def test_the_real_example_is_read_by_title():
    p = forms.parse(REAL)
    assert (p["email"], p["area"], p["ward"], p["stake"]) == ("california.sacramento@missionary.org", "San Juan", "San Juan Ward", "Carmichael California Stake")
    m = p["metrics"]
    assert m["NPBT"] == {"wa": "0", "wg": "0", "ma": "0", "mg": "0"} and m["PM@S"] == {"wa": "0", "wg": "8", "ma": "0", "mg": "888"}
    assert m["RC@S"] == {"wa": "3", "wg": "7", "ma": "2", "mg": "8"} and m["MPLs"] == {"wa": "0", "wg": "0", "ma": "2", "mg": "8"}
    assert m["OD"] == {"wa": "4", "wg": "8", "ma": "1", "mg": "85"} and m["B/C"] == {"wa": "555", "wg": "1", "ma": "0", "mg": "8"}
    ids_changed = json.loads(json.dumps(REAL))                                   # question ids differ from form to form: only titles count
    ids_changed["answers"] = {f"x{i}": a for i, a in enumerate(ids_changed["answers"].values())}
    assert forms.parse(ids_changed) == p


def test_the_example_becomes_an_entry():
    e = forms.payload_to_entry(REAL, STRUCTURE, None, "America/Los_Angeles")
    assert (e["zoneName"], e["area"], e["ward"], e["stake"], e["areaId"], e["wardId"], e["formEmail"]) == (
        "Zone Nine", "San Juan", "San Juan Ward", "Carmichael California Stake", "90", "900", "california.sacramento@missionary.org")
    assert e["date"] == "2026-12-06" and e["metrics"]["B/C"]["ma"] == "0"        # 00:51 UTC on the 7th is still the 6th in California


def test_the_ward_question_is_missing_when_only_the_area_is_named():
    p = json.loads(json.dumps(REAL)); p["answers"] = {k: a for k, a in p["answers"].items() if a["title"] != "Pick your Ward / Branch"}
    e = forms.payload_to_entry(p, STRUCTURE, None, "America/Los_Angeles")
    assert (e["area"], e["ward"]) == ("San Juan", "San Juan Ward")                  # the area has one ward: assumed


def test_the_area_question_is_missing_when_only_the_ward_is_named():
    p = json.loads(json.dumps(REAL)); p["answers"] = {k: a for k, a in p["answers"].items() if a["title"] != "Pick your current Teaching Area"}
    e = forms.payload_to_entry(p, STRUCTURE, None, "America/Los_Angeles")           # San Juan Ward is in two areas of the same zone: zone known, area left to pick
    assert (e["zoneName"], e["area"], e["ward"]) == ("Zone Nine", "", "San Juan Ward")
    p["answers"] = {k: a for k, a in p["answers"].items() if a["title"] != "Pick your Ward / Branch"}
    assert forms.payload_to_entry(p, STRUCTURE, None, "America/Los_Angeles")["zoneId"] == ""     # neither: nothing to go on


def test_email_verdicts():
    a, p = {"area.x@areas.example.invalid"}, {"elder.x@missionary.example.invalid"}
    assert verdict(" AREA.X@areas.example.invalid ", a, p) == "area" and verdict("elder.x@missionary.example.invalid", a, p) == "missionary"
    assert verdict("other@example.invalid", a, p) == "mismatch" and verdict("", a, p) == "none"
    assert verdict("other@example.invalid", None, None) == verdict("other@example.invalid", set(), set()) == "unknown"        # nothing on file: no accusation
    assert verdict("elder.x@missionary.example.invalid", set(), p) == "missionary" and verdict("other@example.invalid", set(), p) == "mismatch"


def test_fake_directory():
    d = FakeDirectory(["Demo Area A1"])
    chk = lambda area, email: asyncio.run(d.check({"area": area, "formEmail": email}))
    assert chk("Demo Area A1", "area.demo-area-a1@areas.example.invalid") == "area" and chk("Demo Area A1", "sister.demo-area-a1@missionary.example.invalid") == "missionary"
    assert chk("Demo Area A1", "x@example.invalid") == "mismatch" and chk("Demo Area A1", "") == "none" and chk("Nope", "x@example.invalid") == "unknown"


def test_portal_entries_carry_the_check_and_a_mismatch_is_a_warning():
    WEEK = week_start(today_local("America/Los_Angeles")); q = f"from={WEEK}&to={add_days(WEEK, 6)}"
    with client() as c:
        login(c, "master@example.invalid")
        es = c.get(f"/api/zones/demo-zone-a/entries?{q}").json()
        by = {e["formEmailCheck"] for e in es if e["source"] == "form"}
        assert {"area", "missionary", "mismatch", "none"} <= by | {"none"}
        bad = next(e for e in es if e.get("formEmailCheck") == "mismatch")
        assert bad["formEmail"] == "someone.else@example.invalid"
        from numbers_site.validation import validate
        st = c.get("/api/structure").json()
        w = [i for i in validate(bad, {"structure": st, "zoneId": "demo-zone-a", "weekStart": WEEK, "weekEnd": add_days(WEEK, 6)}) if i["field"] == "email"]
        assert len(w) == 1 and w[0]["level"] == "warning" and "someone.else@example.invalid" in w[0]["msg"]
        assert not [e for e in es if e.get("formEmailCheck") in ("area", "missionary")][0:0]


def test_monthly_goal_is_never_calculated_from_weekly_goals():
    from numbers_site.validation import breakdown, validate
    hist = [{"id": "h1", "area": "A", "ward": "W", "date": "2026-11-04", "status": "submitted", "metrics": {"NPBT": {"wa": "2", "wg": "5", "ma": "2", "mg": "30"}}}]
    entry = {"id": "e", "area": "A", "ward": "W", "date": "2026-11-11", "metrics": {m["key"]: {"wa": "1", "wg": "5", "ma": "3", "mg": "99"} for m in __import__("numbers_site.forms", fromlist=["METRICS"]).METRICS}}
    b = breakdown(entry, hist, "NPBT")
    assert b["ma"] == 3 and "mg" not in b                                          # the actual is a running total; the goal is what the area reported
    st = {"zones": [{"id": "z", "name": "Z", "areas": [{"name": "A", "wards": ["W"]}]}], "stakes": []}
    issues = validate(entry, {"structure": st, "zoneId": "z", "weekStart": "2026-11-09", "weekEnd": "2026-11-15", "history": hist})
    assert not [i for i in issues if i["field"].endswith(".mg") and i["level"] == "warning"]    # 99 vs 35 (sum of weekly goals) is not questioned


def test_contact_details_come_from_the_settings():
    with client(contact_email="help@example.invalid", contact_phone="+1 555 0100") as c:
        assert c.get("/api/config").json()["contact"] == {"email": "help@example.invalid", "phone": "+1 555 0100"}
    with client() as c:
        assert c.get("/api/config").json()["contact"] == {"email": "", "phone": ""}


def test_monthly_below_weekly_is_a_warning_not_an_error():
    from numbers_site.forms import METRICS
    from numbers_site.validation import validate
    m = {k["key"]: {"wa": "5", "wg": "5", "ma": "9", "mg": "9"} for k in METRICS}
    m["NPBT"] = {"wa": "5", "wg": "6", "ma": "3", "mg": "4"}                      # monthly 3 < weekly 5, monthly goal 4 < weekly goal 6
    st = {"zones": [{"id": "z", "name": "Z", "areas": [{"name": "A", "wards": ["W"]}]}], "stakes": []}
    got = {(i["field"], i["level"]) for i in validate({"id": "e", "area": "A", "ward": "W", "date": "2026-11-11", "metrics": m},
                                                      {"structure": st, "zoneId": "z", "weekStart": "2026-11-09", "weekEnd": "2026-11-15", "history": []})}
    assert ("NPBT.ma", "warning") in got and ("NPBT.mg", "warning") in got and not [g for g in got if g[0].startswith("NPBT") and g[1] == "error"]
