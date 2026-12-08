import json

import pytest

from numbers_site import forms, mapping as M
from numbers_site.mapping import MappingError, parse_mapping, default_mapping
from numbers_site.util import add_days, today_local, week_start
from .helpers import client, login, settings

TZ = "America/Los_Angeles"
WEEK = week_start(today_local(TZ)); Q = f"from={WEEK}&to={add_days(WEEK, 6)}"


def payload(**answers):
    return {"answers": {k: {"title": t, "value": v} for k, (t, v) in answers.items()}, "response_id": "r1", "submitted_at": "2026-11-27T04:00:00Z"}


def test_defaults_and_overrides_by_title_and_id():
    d = default_mapping()
    p = payload(a=("Pick your Ward / Branch", "W"), b=("pick  your current   teaching area ", "A"), c=("NPBT Weekly", "2/5"), d=("NPBT Monthly", "7/20"), e=("Which stake?", "S"))
    p["email"] = " Me@Example.invalid "
    r = forms.parse(p, d); assert (r["ward"], r["area"], r["stake"], r["email"]) == ("W", "A", "S", "Me@Example.invalid")
    assert r["metrics"]["NPBT"] == {"wa": "2", "wg": "5", "ma": "7", "mg": "20"}
    m = parse_mapping({"questions": {"ward": {"title": "Which ward?"}, "area": {"id": 77}}, "metrics": {"NPBT": {"weekly": "New folks", "monthly": { "titles": ["Folks, monthly"] }}}}, d)
    p2 = payload(a=("Which ward?", "W2"), c=("New folks", "9/9"), d=("Folks, monthly", "10/11"))
    p2["answers"]["77"] = {"title": "whatever the title is", "value": "A2"}
    r2 = forms.parse(p2, m); assert (r2["ward"], r2["area"], r2["metrics"]["NPBT"]) == ("W2", "A2", {"wa": "9", "wg": "9", "ma": "10", "mg": "11"})
    m3 = parse_mapping({"metrics": {"NPBT": "Only weekly"}}, d)                                   # a plain title means the weekly question
    assert forms.parse(payload(a=("Only weekly", "1/2"), b=("NPBT Monthly", "3/4")), m3)["metrics"]["NPBT"] == {"wa": "1", "wg": "2", "ma": "3", "mg": "4"}


def test_when_several_questions_match_the_last_non_empty_answer_wins():
    p = {"answers": {"1": {"title": "Pick your current Teaching Area", "value": ""}, "2": {"title": "Pick your current Teaching Area", "value": "Real"},
                     "3": {"title": "Pick your current Teaching Area", "value": ""}}}
    assert forms.parse(p)["area"] == "Real"


def test_mapping_errors_are_clear_and_old_settings_only_warn():
    d = default_mapping()
    for raw, text in [({"bogus": 1}, "unknown top-level"), ({"questions": {"planet": {"title": "x"}}}, "unknown role"),
                      ({"metrics": {"XYZ": {"title": "x"}}}, "unknown metric"), ({"questions": {"ward": {"titel": "x"}}}, "unknown key"),
                      ({"questions": {"ward": {}, "area": {}}}, "ward or an area")]:
        with pytest.raises(MappingError, match=text): parse_mapping(raw, d)
    with pytest.raises(MappingError, match="unknown key"): parse_mapping({"metrics": {"NPBT": {"weekly": "a", "daily": "b"}}}, d)
    m = parse_mapping({"report_by": "stake", "zone_stakes": {"Z": ["S"]}}, d)
    assert len(m.warnings) == 2 and all("ignored" in w for w in m.warnings)


def test_toml_file(tmp_path):
    f = tmp_path / "map.toml"
    f.write_text('[questions]\nward = "My ward question"\narea = { title = "My area", id = 5 }\n')
    m = M.load_mapping(settings(form_mapping_file=str(f)))
    assert m.questions["ward"].describe() == {"titles": ["my ward question"], "ids": []} and m.questions["area"].describe()["ids"] == ["5"]
    f.write_text("this is = not valid [toml")
    with pytest.raises(MappingError, match="not valid TOML"): M.load_mapping(settings(form_mapping_file=str(f)))
    with pytest.raises(MappingError, match="not found"): M.load_mapping(settings(form_mapping_file=str(tmp_path / "nope.toml")))


STRUCTURE = {"zones": [{"id": "10", "name": "Zone A", "areas": [{"id": "30", "name": "Area 1", "wards": ["W1", "W2"]}, {"id": "31", "name": "Area 2", "wards": ["W2", "W3"]}]},
                       {"id": "11", "name": "Zone B", "areas": [{"id": "33", "name": "Area 4", "wards": ["W3", "W4"]}]}],
             "stakes": [{"id": "100", "name": "Stake X", "unitNumber": "", "wards": ["W1", "W2", "W3", "W4"]}], "wardIds": {"101": "W1"}}


def where(ward="", area="", zone=""):
    r = forms.locate(STRUCTURE, {"ward": ward, "area": area, "zoneName": zone})
    return (r["zone"] or {}).get("id"), (r["areaDef"] or {}).get("name"), r["ward"], r["problems"]


def test_ward_and_area_decide_the_zone():
    assert where("w1") == ("10", "Area 1", "W1", [])                                        # one area covers it
    assert where("W2", "area 2") == ("10", "Area 2", "W2", [])                              # several cover it: the area picks
    assert where("W2") == ("10", None, "W2", ["ambiguous_ward"])                            # both areas are in zone A: zone known, area not
    assert where("W3") == (None, None, "W3", ["ambiguous_ward", "no_zone"])                 # zones A and B: cannot tell
    assert where("W3", "Area 4") == ("11", "Area 4", "W3", [])
    assert where("W3", zone="zone b") == ("11", None, "W3", ["ambiguous_ward"])             # the old zone question still breaks a tie
    assert where("W1", "Area 4") == ("11", "Area 4", "W1", ["ward_not_in_area"])            # the area wins; the portal flags the ward
    assert where("W1", "Nowhere") == ("10", "Area 1", "W1", ["unknown_area"])               # unknown area: the ward still places it
    assert where("Nope", "Area 2") == ("10", "Area 2", "Nope", ["unknown_ward"])
    assert where("", "Area 4") == ("11", "Area 4", "", [])                                  # two wards, none named: the zone leader picks
    assert where("101") == ("10", "Area 1", "W1", []) and where("", "31")[:2] == ("10", "Area 2")        # ids work too, for when the form sends them
    assert where() == (None, None, "", ["no_zone"])


def test_entry_gets_stake_from_the_ward():
    e = forms.payload_to_entry(payload(w=("Pick your Ward / Branch", "w1")), STRUCTURE, None, TZ)
    assert (e["zoneId"], e["zoneName"], e["area"], e["ward"], e["stake"]) == ("10", "Zone A", "Area 1", "W1", "Stake X")


def test_a_ward_that_was_not_asked_is_assumed_and_the_stake_narrows_several():
    two = {**{k: v for k, v in STRUCTURE.items() if k != "_idx"}, "stakes": [{"id": "1", "name": "S1", "unitNumber": "", "wards": ["W1", "W2"]}, {"id": "2", "name": "S2", "unitNumber": "", "wards": ["W3", "W4"]}]}
    one = lambda area, **a: forms.payload_to_entry(payload(a=("Pick your current Teaching Area", area), **a), two, None, TZ)["ward"]
    assert one("Area 2") == ""                                                         # two wards of different stakes, no stake answer: left for the zone leader
    assert one("Area 2", s=("Which stake?", "S1")) == "W2" and one("Area 2", s=("Which stake?", " s2 ")) == "W3"     # the stake picks one
    assert one("Area 1", s=("Which stake?", "S1")) == ""                               # both wards are in that stake: still ambiguous
    one_ward = {"zones": [{"id": "1", "name": "Z", "areas": [{"name": "Solo", "wards": ["Only"]}]}], "stakes": []}
    assert forms.payload_to_entry(payload(a=("Pick your current Teaching Area", "Solo")), one_ward, None, TZ)["ward"] == "Only"


def test_api_zone_follows_the_ward_and_area_with_no_zone_mapping():
    with client() as c:
        login(c, "master@example.invalid")
        a = c.get(f"/api/zones/demo-zone-a/entries?{Q}").json(); b = c.get(f"/api/zones/demo-zone-b/entries?{Q}").json()
        assert {e["area"] for e in b} == {"Demo Area B1"} and {e["ward"] for e in b} >= {"Demo Ward 9", "Demo Ward 8"}
        assert {"Demo Area A1", "Demo Area A2"} <= {e["area"] for e in a}
        assert all(e["stake"] for e in a if e["ward"] in {"Demo Ward 1", "Demo Ward 4"})


def test_debug_mapping_shows_zones_and_warnings(tmp_path):
    f = tmp_path / "map.toml"; f.write_text('report_by = "zone"\n[zone_stakes]\n"Demo Zone A" = ["Demo Stake 1"]\n')
    with client(form_mapping_file=str(f)) as c:
        login(c, "master@example.invalid")
        mp = c.get("/api/debug/mapping").json()
        assert len(mp["mapping"]["warnings"]) == 2 and {z["name"] for z in mp["zones"]} == {"Demo Zone A", "Demo Zone B"}
        assert {k["name"] for k in mp["stakes"]} == {"Demo Stake 1", "Demo Stake 2"}


def test_form_report_lists_questions_and_values(tmp_path):
    with client() as c:
        login(c, "master@example.invalid")
        r = c.get("/api/debug/form").json()
        titles = {q["title"]: q for q in r["questions"]}
        assert "metric:NPBT:weekly" in titles["NPBT Weekly"]["usedFor"] and "metric:NPBT:monthly" in titles["NPBT Monthly"]["usedFor"] and "question:ward" in titles["Pick your Ward / Branch"]["usedFor"]
        assert "Service Hours" in titles and titles["Service Hours"]["usedFor"] == []                   # present in the form, not used
        assert r["valuesSeen"]["ward"]["Demo Ward 2"] > 0 and r["valuesSeen"]["area"]["Demo Area A1"] > 0
    f = tmp_path / "map.toml"; f.write_text('[questions]\nward = { title = "Ward typo" }\n')
    with client(form_mapping_file=str(f)) as c:
        login(c, "master@example.invalid"); assert "question:ward" in c.get("/api/debug/form").json()["configuredButNotFoundInForm"]


def test_bad_mapping_stops_startup(tmp_path):
    from numbers_site.main import ConfigError, create_app
    f = tmp_path / "map.toml"; f.write_text('[questions]\nplanet = "x"\n')
    with pytest.raises(ConfigError, match="unknown role"): create_app(settings(form_mapping_file=str(f)))
