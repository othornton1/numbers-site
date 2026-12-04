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
    return {"answers": {"a1": {"title": "Pick your current Zone", "value": zone}, "q" + rid: {"title": "Pick your current Teaching Area", "value": area},
                        "a3": {"title": "New People Being Taught", "value": npbt}, "a4": {"title": "People with a Baptismal Date ", "value": "1/1"}},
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
def test_graph_and_org_directory_sql():
    """The structure from org_node/org_edge (int8 ids) and the zone leader / admin lookup against real tables
    (jsonb and text leadership columns, mixed-case emails, duplicate rows, leadership stored as text inside JSON)."""
    import psycopg
    from numbers_site.errors import ServiceError
    lead = lambda *ids, role=2: json.dumps([{"scope": "zone", "role_id": role, "scope_id": i, "role_name": "X"} for i in ids])
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("DROP SCHEMA IF EXISTS org_test CASCADE"); c.execute("CREATE SCHEMA org_test")
        c.execute("CREATE TABLE org_test.org_node (id int8 primary key, name text, type text, has_units boolean)")
        c.execute("CREATE TABLE org_test.org_edge (parent_id int8, child_id int8, position int)")
        for r in GRAPH_NODES: c.execute("INSERT INTO org_test.org_node VALUES (%s,%s,%s,%s)", r)
        for r in GRAPH_EDGES: c.execute("INSERT INTO org_test.org_edge VALUES (%s,%s,%s)", r)
        for table, typ in (("people_jsonb", "jsonb"), ("people_text", "text")):
            c.execute(f"CREATE TABLE org_test.{table} (email_address text, leadership {typ}, area_id int8)")
            rows = [("Mixed.Case@Example.Invalid", lead(500000005), 3), ("two.rows@example.invalid", lead(500000005), 4), ("two.rows@example.invalid", lead(500000006), 4),
                    ("admin@example.invalid", None, 900), ("assistant@example.invalid", lead(500000005, role=3), 3), ("nulls@example.invalid", None, None),
                    ("seven@example.invalid", lead(7), 3)]
            for r in rows:
                c.execute(f"INSERT INTO org_test.{table} VALUES (%s, %s, %s)", r)
        c.execute("INSERT INTO org_test.people_text VALUES ('junk@example.invalid', 'not json at all', 3)")
        c.execute("INSERT INTO org_test.people_text VALUES ('twice@example.invalid', %s, 3)", (json.dumps(lead(500000006)),))
    try:
        for table in ("people_jsonb", "people_text"):
            s = settings(data_source="postgres", database_url=URL, db_schema="numbers_test", db_table="x", weekly_form_id="F", debug=True,
                         auth_mode="cloudflare", cf_access_team_domain="acme.cloudflareaccess.com", cf_access_aud="a", admin_area_ids="900",
                         org_schema="org_test", org_missionaries_table=table, org_graph_schema="org_test")
            app = create_app(s)

            async def run():
                await app.state.service.ensure_ready()
                az = app.state.auth.authorizer
                try:
                    st = await app.state.structure.get()
                    assert app.state.structure.mode == "org"
                    assert [(z["id"], z["name"], [(a["name"], a["wards"]) for a in z["areas"]]) for z in st["zones"]] == [
                        ("500000005", "Zone Five", [("Area One", ["Ward One", "Ward Two"]), ("Area Two", ["Ward Two"])]),
                        ("500000006", "Zone Six", [("Area Four", ["Ward Two", "Ward Three"])])]
                    assert [(k["name"], k["wards"]) for k in st["stakes"]] == [("Stake X", ["Ward One", "Ward Two", "Ward Three"])] and st["issues"] == []
                    u = await az.resolve("mixed.case@example.invalid"); assert u["zoneIds"] == ["500000005"] and u["zoneNames"] == ["Zone Five"] and not u["master"]
                    u = await az.resolve("TWO.ROWS@example.invalid"); assert u["zoneIds"] == ["500000005", "500000006"]                  # duplicate rows are merged
                    u = await az.resolve("admin@example.invalid"); assert u["master"] and u["zoneIds"] == ["500000005", "500000006"]
                    u = await az.resolve("seven@example.invalid"); assert u["zoneIds"] == [] and u["unmatchedZones"] == ["zone #7"]
                    if table == "people_text":
                        u = await az.resolve("twice@example.invalid"); assert u["zoneIds"] == ["500000006"]
                    for who in ("assistant@example.invalid", "nulls@example.invalid", "junk@example.invalid", "nobody@example.invalid"):
                        with pytest.raises(ServiceError) as e: await az.resolve(who)
                        assert e.value.status == 403
                finally:
                    await app.state.service.shutdown()
            asyncio.run(run())
    finally:
        with psycopg.connect(URL, autocommit=True) as c:
            c.execute("DROP SCHEMA IF EXISTS org_test CASCADE")
