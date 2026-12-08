"""Integration test against a THROWAWAY database. Skipped unless TEST_DATABASE_URL is set. It creates and drops its own
schema (numbers_test): never point it at the real database."""
import asyncio
import json
import os

import pytest

from numbers_site.errors import ServiceError
from numbers_site.main import create_app
from numbers_site.service import Service
from .helpers import settings

URL = os.environ.get("TEST_DATABASE_URL")


def _payload(form, rid, zone, area, when, npbt="2/4", ftype="weekly_numbers"):
    return {"email": "area@example.invalid",
            "answers": {"a1": {"title": "Pick your current Zone", "value": zone}, "q" + rid: {"title": "Pick your current Teaching Area", "value": area},
                        "a3": {"title": "NPBT Weekly", "value": npbt}, "a4": {"title": "On-date Weekly ", "value": "1/1"}},
            "form_id": form, "form_type": ftype, "response_id": rid, "submitted_at": when}


@pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
def test_postgres_source():
    import psycopg
    rows = [
        _payload("FORM_OK", "r1", "Demo Zone A", "Demo Area A1", "2026-11-27T04:03:52.438Z"),         # 20:03 Nov 26 Pacific
        _payload("FORM_OK", "r2", "Demo Zone A", "demo area a2", "2026-11-30T17:00:00Z"),             # next week
        _payload("OTHER_FORM", "r3", "Demo Zone A", "Demo Area A1", "2026-11-27T04:00:00Z"),          # wrong form id
        _payload("FORM_OK", "r4", "Demo Zone A", "Demo Area A1", "2026-11-27T04:00:00Z", "1/1", "other_type"),   # wrong form type
        _payload("FORM_OK", "r5", "Demo Zone A", "Demo Area A1", "2026-11-25T07:30:00Z"),             # Nov 24 evening Pacific
    ]
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("DROP SCHEMA IF EXISTS numbers_test CASCADE"); c.execute("CREATE SCHEMA numbers_test")
        c.execute("CREATE TABLE numbers_test.test_submissions (id serial primary key, payload jsonb not null, submitted_at timestamptz not null)")
        for p in rows:
            c.execute("INSERT INTO numbers_test.test_submissions (payload, submitted_at) VALUES (%s, %s)", (json.dumps(p), p["submitted_at"]))
    try:
        s = settings(data_source="postgres", database_url=URL, db_schema="numbers_test", db_table="test_submissions", weekly_form_id="FORM_OK",
                     weekly_form_type="weekly_numbers", structure_source="fake", debug=True)
        app = create_app(s)

        async def run():
            svc: Service = app.state.service
            await svc.ensure_ready()
            try:
                ids = lambda frm, to: asyncio.ensure_future(svc.list("demo-zone-a", frm, to))
                assert sorted(e["id"] for e in await svc.list("demo-zone-a", "2026-11-23", "2026-11-29")) == ["r1", "r5"]
                assert [e["id"] for e in await svc.list("demo-zone-a", "2026-11-30", "2026-12-06")] == ["r2"]
                e = (await svc.list("demo-zone-a", "2026-11-26", "2026-11-26"))[0]
                assert (e["date"], e["area"], e["metrics"]["NPBT"]["wa"], e["metrics"]["OD"]["wg"]) == ("2026-11-26", "Demo Area A1", "2", "1")
                assert (await svc.get("r2"))["area"] == "Demo Area A2"                     # case-insensitive area match
                assert await svc.get("r3") is None                                            # other forms are invisible
                st = await app.state.source.stats()
                assert st["matchingRows"] == 3 and st["totalRowsInTable"] == 5
                assert await app.state.source.ping()
                # the pool is read-only: a write through it must fail
                with pytest.raises(ServiceError):
                    await app.state.source._run(app.state.source.sql.SQL("DELETE FROM numbers_test.test_submissions"), None)
                with pytest.raises(ServiceError):
                    await app.state.source.by_date_range("not", "dates")
            finally:
                await svc.shutdown()
        asyncio.run(run())
        with psycopg.connect(URL) as c:
            assert c.execute("SELECT count(*) FROM numbers_test.test_submissions").fetchone()[0] == 5
    finally:
        with psycopg.connect(URL, autocommit=True) as c:
            c.execute("DROP SCHEMA IF EXISTS numbers_test CASCADE")


GRAPH_NODES = [(1, "Mission", "MISSION", None), (500000005, "Zone Five", "ZONE", None), (500000006, "Zone Six", "ZONE", None), (20, "District", "DISTRICT", None),
               (30, "Area One", "AREA", True), (31, "Area Two", "AREA", True), (32, "Area Empty", "AREA", False), (33, "Area Four", "AREA", True),
               (100, "Stake X", "UNIT", None), (101, "Ward One", "UNIT", None), (102, "Ward Two", "UNIT", None), (103, "Ward Three", "UNIT", None)]
GRAPH_EDGES = [(1, 500000005, 0), (1, 500000006, 1), (500000005, 20, 0), (20, 30, 0), (500000005, 31, 1), (500000005, 32, 2), (500000006, 33, 0),
               (100, 101, 0), (100, 102, 1), (100, 103, 2), (30, 101, 0), (30, 102, 1), (31, 102, 0), (33, 102, 0), (33, 103, 1)]


@pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
def test_graph_sql_and_gateway_zone_matching():
    """The structure from org_node/org_edge (int8 ids) read through real SQL, and a gateway token whose scope is a zone's node id."""
    import psycopg, jwt, time
    from fastapi.testclient import TestClient
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("DROP SCHEMA IF EXISTS org_test CASCADE"); c.execute("CREATE SCHEMA org_test")
        c.execute("CREATE TABLE org_test.org_node (id int8 primary key, name text, type text, has_units boolean)")
        c.execute("CREATE TABLE org_test.org_edge (parent_id int8, child_id int8, position int)")
        for r in GRAPH_NODES: c.execute("INSERT INTO org_test.org_node VALUES (%s,%s,%s,%s)", r)
        for r in GRAPH_EDGES: c.execute("INSERT INTO org_test.org_edge VALUES (%s,%s,%s)", r)
    try:
        s = settings(data_source="postgres", database_url=URL, db_schema="numbers_test", db_table="x", weekly_form_id="F", debug=True,
                     auth_mode="gateway", gateway_secret="g" * 40, secret_key="s" * 40, org_graph_schema="org_test")
        tok = lambda scope: jwt.encode({"sub": "42", "scope": scope, "exp": int(time.time()) + 60}, "g" * 40, algorithm="HS256")
        with TestClient(create_app(s), base_url="http://testserver", follow_redirects=False) as c:
            assert c.get("/api/auth/callback", params={"token": tok(500000005)}).headers["location"] == "/portal/"
            sess = c.get("/api/session").json()
            assert sess["zones"] == ["500000005"] and sess["zoneNames"] == ["Zone Five"] and sess["missionaryId"] == "42"
            z = c.get("/api/structure").json()
            assert [(z["id"], z["name"], [(a["name"], a["wards"]) for a in z["areas"]]) for z in z["zones"]] == [
                ("500000005", "Zone Five", [("Area One", ["Ward One", "Ward Two"]), ("Area Two", ["Ward Two"])])]
            assert c.get("/api/zones/500000006/entries?from=2026-01-01&to=2026-01-07").status_code == 403
        with TestClient(create_app(s), base_url="http://testserver", follow_redirects=False) as c:
            c.get("/api/auth/callback", params={"token": tok("500000006,7")})
            sess = c.get("/api/session").json(); assert sess["zones"] == ["500000006"] and sess["unmatchedZones"] == ["zone #7"]
    finally:
        with psycopg.connect(URL, autocommit=True) as c:
            c.execute("DROP SCHEMA IF EXISTS org_test CASCADE")


@pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
def test_directory_sql():
    """The area email (mission_units.email) and the missionaries of an area (missionaries.email_address) through real SQL."""
    import psycopg
    from numbers_site.directory import PgDirectory
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("DROP SCHEMA IF EXISTS org_dir CASCADE"); c.execute("CREATE SCHEMA org_dir")
        c.execute("CREATE TABLE org_dir.mission_units (id int8 primary key, name text, email text)")
        c.execute("CREATE TABLE org_dir.missionaries (id int8, email_address text, area_id int8)")
        c.execute("INSERT INTO org_dir.mission_units VALUES (500000030,'Area A','Area.A@missionary.org'),(500000031,'Area B',NULL),(500000032,'Area C','c1@x.org, c2@x.org')")
        c.execute("INSERT INTO org_dir.missionaries VALUES (1,'Elder.One@missionary.org',500000030),(2,'sister.two@missionary.org',500000030),(3,'elder.three@missionary.org',500000031),(4,NULL,500000030),(5,'x@y.org',NULL)")
        class Src:
            async def fetch(self, q, params=None):
                with psycopg.connect(URL) as conn:
                    return conn.execute(q, params).fetchall()
        d = PgDirectory(settings(org_schema="org_dir", data_source="fake"), Src())
        chk = lambda area, email: asyncio.run(d.check({"areaId": area, "formEmail": email}))
        assert chk("500000030", "area.a@MISSIONARY.org") == "area" and chk("500000030", "elder.one@missionary.org") == "missionary"
        assert chk("500000030", "nobody@missionary.org") == "mismatch" and chk("500000032", "C2@x.org") == "area"
        assert chk("500000031", "elder.three@missionary.org") == "missionary" and chk("500000031", "other@missionary.org") == "mismatch"   # only missionaries on file
        assert chk("999", "a@b.org") == "unknown" and chk("", "a@b.org") == "unknown" and chk("500000030", "") == "none"
        c.execute("DROP SCHEMA org_dir CASCADE")
