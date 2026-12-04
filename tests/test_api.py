import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from numbers_site import util, validation
from numbers_site.forms import METRICS
from numbers_site.main import create_app
from .helpers import client, login, settings

TZ = "America/Los_Angeles"
WEEK = util.week_start(util.today_local(TZ))
WEEK_END = util.add_days(WEEK, 6)
Q = f"from={WEEK}&to={WEEK_END}"


def entries(c, zone="demo-zone-a", q=Q):
    r = c.get(f"/api/zones/{zone}/entries?{q}")
    assert r.status_code == 200, r.text
    return r.json()


def test_config_session_and_static():
    with client() as c:
        cfg = c.get("/api/config").json()
        assert cfg["dataSource"] == "fake" and [m["key"] for m in cfg["metrics"]] == [m["key"] for m in METRICS]
        assert c.get("/api/session").status_code == 401
        assert c.get("/").status_code == 200 and c.get("/portal/").status_code == 200 and c.get("/login/").status_code == 200
        assert c.get("/api/nope").status_code == 404
        assert c.get("/.env").status_code == 404
        h = c.get("/api/health").headers
        assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY" and h["cache-control"] == "no-store"
        assert c.get("/api/ready").json() == {"ok": True}


def test_template_logins_and_zone_access():
    with client() as c:
        users = c.get("/api/auth/users").json()
        assert [u["email"] for u in users] == ["master@example.invalid", "demo-zone-a@example.invalid", "demo-zone-b@example.invalid"]
        assert c.post("/api/auth/login", json={"email": "nobody@example.invalid"}).status_code == 404
        login(c)
        assert c.get("/api/session").json()["zones"] == ["demo-zone-a"]
        assert c.get(f"/api/zones/demo-zone-b/entries?{Q}").status_code == 403
        assert c.get("/api/zones/demo-zone-a/entries?from=bad&to=bad").status_code == 400
        assert [z["id"] for z in c.get("/api/structure").json()["zones"]] == ["demo-zone-a"]
        login(c, "master@example.invalid")
        s = c.get("/api/session").json()
        assert s["master"] and s["zones"] == ["demo-zone-a", "demo-zone-b"]
        assert c.get(f"/api/zones/demo-zone-b/entries?{Q}").status_code == 200
        c.post("/api/auth/logout"); assert c.get("/api/session").status_code == 401


def test_session_cookie_is_signed():
    with client() as c:
        login(c)
        c.cookies.set("numbers_session", "forged.value.here", domain="testserver.local")
    with client() as c2:
        c2.cookies.set("numbers_session", "eyJlbWFpbCI6ICJtYXN0ZXJAZXhhbXBsZS5pbnZhbGlkIn0=.AAAA.BBBB")
        assert c2.get("/api/session").status_code == 401


def test_csrf_origin_check():
    with client() as c:
        login(c)
        bad = c.post("/api/zones/demo-zone-a/weeks/" + WEEK + "/unlock", json={}, headers={"Origin": "http://evil.example"})
        assert bad.status_code == 403
        ok = c.post("/api/zones/demo-zone-a/weeks/" + WEEK + "/unlock", json={}, headers={"Origin": "http://testserver"})
        assert ok.status_code == 200
        assert c.post("/api/auth/logout", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    with client(allowed_origins="https://portal.example.org") as c:
        login(c)
        assert c.post("/api/auth/logout", headers={"Origin": "https://portal.example.org"}).status_code == 200


def test_edit_lock_submit_unlock_flow():
    with client() as c:
        login(c)
        es = entries(c); assert len(es) >= 6
        r = c.post(f"/api/zones/demo-zone-a/weeks/{WEEK}/submit", json={"ids": [e["id"] for e in es]})
        assert r.status_code == 422 and r.json()["details"]
        dup = [e for e in es if e["area"] == "Demo Area A1"]; assert len(dup) == 2
        assert c.delete(f"/api/entries/{dup[1]['id']}").status_code == 200
        for e in [x for x in es if x["area"].startswith("Demo Area ZZ")]:
            assert c.delete(f"/api/entries/{e['id']}").status_code == 200
        st = {z["id"]: z for z in c.get("/api/structure").json()["zones"]}["demo-zone-a"]
        hist = [e for e in c.get(f"/api/zones/demo-zone-a/entries?from={util.add_days(WEEK, -91)}&to={util.add_days(WEEK, -1)}").json() if e["status"] == "submitted"]
        assert hist, "fake mode seeds submitted history"
        for e in entries(c):
            if not e["ward"]:
                e["ward"] = next(a for a in st["areas"] if a["name"] == e["area"])["wards"][0]
            for m in METRICS:
                b = validation.breakdown(e, hist, m["key"]); e["metrics"][m["key"]]["ma"], e["metrics"][m["key"]]["mg"] = str(b["ma"]), str(b["mg"])
            assert c.put(f"/api/entries/{e['id']}", json=e).status_code == 200
        ids = [e["id"] for e in entries(c)]
        ok = c.post(f"/api/zones/demo-zone-a/weeks/{WEEK}/submit", json={"ids": ids})
        assert ok.status_code == 200 and ok.json()["submitted"] == len(ids), ok.text
        e0 = entries(c)[0]
        assert e0["status"] == "submitted" and e0["submittedBy"] == "demo-zone-a@example.invalid"
        assert c.put(f"/api/entries/{e0['id']}", json=e0).status_code == 409
        assert c.delete(f"/api/entries/{e0['id']}").status_code == 409
        assert c.post(f"/api/zones/demo-zone-a/weeks/{WEEK}/unlock", json={"reason": "test"}).status_code == 200
        assert all(e["status"] == "pending" for e in entries(c))
        assert c.get("/api/debug/audit").status_code == 403          # raw/audit data is admin-only
        login(c, "master@example.invalid")
        log = c.get("/api/debug/audit").json()
        assert [a["action"] for a in log if a["action"] in ("submit", "unlock")] == ["submit", "unlock"]


def test_manual_entry_and_moving_dates():
    with client() as c:
        login(c)
        body = {"area": "Demo Area A2", "ward": "Demo Ward 2", "date": WEEK, "notes": "n", "metrics": {m["key"]: {"wa": "1", "wg": "1", "ma": "1", "mg": "1"} for m in METRICS}}
        made = c.post("/api/zones/demo-zone-a/entries", json=body).json(); assert made["id"].startswith("m-") and made["source"] == "manual"
        day = lambda d: [e["id"] for e in entries(c, q=f"from={d}&to={d}")]
        assert made["id"] in day(WEEK)
        moved = {**made, "date": util.add_days(WEEK, 3)}
        assert c.put(f"/api/entries/{made['id']}", json=moved).status_code == 200
        assert made["id"] not in day(WEEK) and made["id"] in day(util.add_days(WEEK, 3))
        # a form entry moved to another date shows up there and is gone from the original day
        form = next(e for e in entries(c) if e["source"] == "form" and e["area"] == "Demo Area A3")
        old = form["date"]; new = util.add_days(WEEK, 4)
        assert c.put(f"/api/entries/{form['id']}", json={**form, "date": new}).status_code == 200
        assert form["id"] not in day(old) and form["id"] in day(new)
        assert next(e for e in entries(c, q=f"from={new}&to={new}") if e["id"] == form["id"])["original"]["date"] == old
        # users cannot touch another zone's entries
    with client() as c:
        login(c, "demo-zone-b@example.invalid")
        assert c.put(f"/api/entries/{form['id']}", json=form).status_code in (403, 404)


def test_input_is_validated_and_clipped():
    with client() as c:
        login(c)
        assert c.post("/api/zones/demo-zone-a/entries", content="not json", headers={"Content-Type": "application/json"}).status_code == 400
        made = c.post("/api/zones/demo-zone-a/entries", json={"area": "x" * 500, "metrics": {"NPBT": {"wa": "9" * 50}}}).json()
        assert len(made["area"]) == 120 and len(made["metrics"]["NPBT"]["wa"]) == 12


def test_works_when_mounted_under_a_prefix_like_nicegui_would_do():
    outer = FastAPI()
    outer.mount("/numbers", create_app(settings()))      # host app does not run our lifespan: we start lazily
    with TestClient(outer, base_url="http://testserver") as c:
        assert c.get("/numbers/api/config").json()["dataSource"] == "fake"
        assert c.post("/numbers/api/auth/login", json={"email": "master@example.invalid"}).status_code == 200
        assert c.get("/numbers/api/session").json()["master"] is True
        assert len(c.get(f"/numbers/api/zones/demo-zone-a/entries?{Q}").json()) >= 6
        assert c.get("/numbers/login/").status_code == 200


def test_unmatched_debug_endpoint():
    with client() as c:
        login(c, "master@example.invalid")
        u = c.get("/api/debug/unmatched").json()
        assert any("Demo Ward Nowhere" in k for k in u["noZone"]) and any("Demo Area ZZ" in k for k in u["unknownAreas"])
        assert u["unknownWards"] == {"Demo Ward Nowhere": 1} and list(u["ambiguousWardNoArea"]) == ["Demo Ward 3"]
        assert c.get("/api/debug/status").json()["dataSource"] == "fake"
    with client(debug_endpoints=False) as c:
        login(c); assert c.get("/api/debug/status").status_code == 404
