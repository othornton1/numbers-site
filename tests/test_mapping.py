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
    p = payload(a=("Pick your current Zone", "Z"), b=("pick  your current   teaching area ", "A"), c=("New People Being Taught", "2/5"))
    r = forms.parse(p, d); assert (r["zoneName"], r["area"], r["metrics"]["NPBT"]["wa"], r["metrics"]["NPBT"]["wg"]) == ("Z", "A", "2", "5")
    m = parse_mapping({"questions": {"zone": {"title": "Which zone?"}, "area": {"id": 77}}, "metrics": {"NPBT": {"titles": ["x", "New folks"]}}}, d)
    p2 = payload(a=("Which zone?", "Z2"), **{"77": ("whatever the title is", "A2")}, c=("New folks", "9/9"))
    p2["answers"]["77"] = {"title": "whatever the title is", "value": "A2"}
    r2 = forms.parse(p2, m); assert (r2["zoneName"], r2["area"], r2["metrics"]["NPBT"]["wa"]) == ("Z2", "A2", "9")


def test_when_several_questions_match_the_last_non_empty_answer_wins():
    p = {"answers": {"1": {"title": "Pick your current Teaching Area", "value": ""}, "2": {"title": "Pick your current Teaching Area", "value": "Real"},
                     "3": {"title": "Pick your current Teaching Area", "value": ""}}}
    assert forms.parse(p)["area"] == "Real"


def test_mapping_errors_are_clear():
    d = default_mapping()
    for raw, text in [({"report_by": "ward"}, "zone"), ({"bogus": 1}, "unknown top-level"), ({"questions": {"planet": {"title": "x"}}}, "unknown role"),
                      ({"metrics": {"XYZ": {"title": "x"}}}, "unknown metric"), ({"questions": {"zone": {"titel": "x"}}}, "unknown key"),
                      ({"report_by": "stake"}, "zone_stakes"), ({"zone_stakes": {"Z": "not a list"}}, "list")]:
        with pytest.raises(MappingError, match=text): parse_mapping(raw, d)


def test_toml_file_and_env_toggle(tmp_path):
    f = tmp_path / "map.toml"
    f.write_text('report_by = "stake"\n[questions]\nstake = { title = "My Stake" }\n[zone_stakes]\n"Demo Zone A" = ["Demo Stake 1"]\n"Demo Zone B" = ["Demo Stake 2", 1002]\n')
    m = M.load_mapping(settings(form_mapping_file=str(f))); assert m.report_by == "stake" and m.zone_stakes["Demo Zone B"] == ["Demo Stake 2", "1002"]
    assert M.load_mapping(settings(form_mapping_file=str(f), report_by="zone")).report_by == "zone"
    f.write_text("this is = not valid [toml")
    with pytest.raises(MappingError, match="not valid TOML"): M.load_mapping(settings(form_mapping_file=str(f)))
    with pytest.raises(MappingError, match="not found"): M.load_mapping(settings(form_mapping_file=str(tmp_path / "nope.toml")))


STAKE_MODE = 'report_by = "stake"\n[zone_stakes]\n"Demo Zone A" = ["Demo Stake 1"]\n"Demo Zone B" = ["Demo Stake 2"]\n'


def test_stake_mode_assigns_entries_to_zones_by_stake(tmp_path):
    f = tmp_path / "map.toml"; f.write_text(STAKE_MODE)
    with client(form_mapping_file=str(f), structure_source="derived") as c:
        login(c, "master@example.invalid")
        a = c.get(f"/api/zones/demo-zone-a/entries?{Q}").json(); b = c.get(f"/api/zones/demo-zone-b/entries?{Q}").json()
        assert a and b and all(e["stake"] == "Demo Stake 1" for e in a)
        assert all(e["stake"] == "Demo Stake 2" for e in b)
        assert {e["area"] for e in b} >= {"Demo Area A4", "Demo Area A5", "Demo Area B1"}          # stake 2 areas land in zone B, whatever zone they said
        st = c.get("/api/structure").json()
        zb = next(z for z in st["zones"] if z["id"] == "demo-zone-b")
        areas = {x["name"]: x["wards"] for x in zb["areas"]}
        assert areas["Demo Area B1"] == ["Demo Ward 5", "Demo Ward 6", "Demo Ward 7", "Demo Ward 8", "Demo Ward 9"]    # wards come from the stake
        assert {k["name"] for k in st["stakes"]} == {"Demo Stake 1", "Demo Stake 2"}
        un = c.get("/api/debug/unmatched").json(); assert un["reportBy"] == "stake" and "Unknown Zone" not in un["unknownZones"]
        mp = c.get("/api/debug/mapping").json(); assert mp["mapping"]["reportBy"] == "stake" and mp["issues"] == []


def test_zone_mode_with_zone_stakes_fills_ward_lists(tmp_path):
    f = tmp_path / "map.toml"; f.write_text('[zone_stakes]\n"Demo Zone A" = ["Demo Stake 1"]\n')
    with client(form_mapping_file=str(f), structure_source="derived") as c:
        login(c, "master@example.invalid")
        zone = next(z for z in c.get("/api/structure").json()["zones"] if z["id"] == "demo-zone-a")
        assert {a["name"]: a["wards"] for a in zone["areas"]}["Demo Area A1"] == ["Demo Ward 1", "Demo Ward 2", "Demo Ward 3", "Demo Ward 4"]
        es = c.get(f"/api/zones/demo-zone-a/entries?{Q}").json()
        assert next(e for e in es if e["area"] == "Demo Area A1")["ward"] == ""            # several wards: the zone leader picks one


def test_mapping_problems_are_reported(tmp_path):
    f = tmp_path / "map.toml"; f.write_text('[zone_stakes]\n"Nowhere Zone" = ["Demo Stake 1", "No Such Stake"]\n"Demo Zone A" = ["Demo Stake 1"]\n')
    with client(form_mapping_file=str(f), structure_source="derived") as c:
        login(c, "master@example.invalid")
        issues = c.get("/api/debug/mapping").json()["issues"]
        assert any("No Such Stake" in i for i in issues) and any("more than one zone" in i for i in issues)


def test_form_report_lists_questions_and_values(tmp_path):
    with client() as c:
        login(c, "master@example.invalid")
        r = c.get("/api/debug/form").json()
        titles = {q["title"]: q for q in r["questions"]}
        assert "metric:NPBT" in titles["New People Being Taught"]["usedFor"] and "question:zone" in titles["Pick your current Zone"]["usedFor"]
        assert "Service Hours" in titles and titles["Service Hours"]["usedFor"] == []                   # present in the form, not used
        assert "question:ward" in r["notConfigured"] and r["valuesSeen"]["zone"]["Demo Zone A"] > 0
    f = tmp_path / "map.toml"; f.write_text('[questions]\nzone = { title = "Zone typo" }\n')
    with client(form_mapping_file=str(f)) as c:
        login(c, "master@example.invalid"); assert "question:zone" in c.get("/api/debug/form").json()["configuredButNotFoundInForm"]


def test_bad_mapping_stops_startup(tmp_path):
    from numbers_site.main import ConfigError, create_app
    f = tmp_path / "map.toml"; f.write_text('report_by = "stake"\n')
    with pytest.raises(ConfigError, match="zone_stakes"): create_app(settings(form_mapping_file=str(f)))
