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


@pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
def test_org_directory_sql():
    """zone leader / admin lookup against real tables (jsonb and text leadership columns, mixed-case emails, duplicate rows)."""
    import psycopg
    from numbers_site.errors import ServiceError
    lead = lambda *ids, role=2: json.dumps([{"scope": "zone", "role_id": role, "scope_id": i, "role_name": "X"} for i in ids])
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("DROP SCHEMA IF EXISTS org_test CASCADE"); c.execute("CREATE SCHEMA org_test")
        c.execute("CREATE TABLE org_test.units (id int primary key, name text)")
        c.execute("INSERT INTO org_test.units VALUES (5, 'demo zone a '), (6, 'Demo Zone B'), (7, 'Zone Nobody Reports')")
        for table, typ in (("people_jsonb", "jsonb"), ("people_text", "text")):
            c.execute(f"CREATE TABLE org_test.{table} (email_address text, leadership {typ}, area_id int)")
            rows = [("Mixed.Case@Example.Invalid", lead(5), 3), ("two.rows@example.invalid", lead(5), 4), ("two.rows@example.invalid", lead(6), 4),
                    ("admin@example.invalid", None, 900), ("assistant@example.invalid", lead(5, role=3), 3), ("nulls@example.invalid", None, None),
                    ("seven@example.invalid", lead(7), 3)]
            for r in rows:
                c.execute(f"INSERT INTO org_test.{table} VALUES (%s, %s, %s)", r)
        c.execute("INSERT INTO org_test.people_text VALUES ('junk@example.invalid', 'not json at all', 3)")
    try:
        for table in ("people_jsonb", "people_text"):
            s = settings(data_source="postgres", database_url=URL, db_schema="numbers_test", db_table="x", weekly_form_id="F", structure_source="fake", debug=True,
                         auth_mode="cloudflare", cf_access_team_domain="acme.cloudflareaccess.com", cf_access_aud="a", admin_area_ids="900",
                         org_schema="org_test", org_missionaries_table=table, org_units_table="units")
            app = create_app(s)

            async def run():
                await app.state.service.ensure_ready()
                az = app.state.auth.authorizer
                try:
                    u = await az.resolve("mixed.case@example.invalid"); assert u["zoneIds"] == ["demo-zone-a"] and not u["master"]       # case-insensitive, name matched loosely
                    u = await az.resolve("TWO.ROWS@example.invalid"); assert u["zoneIds"] == ["demo-zone-a", "demo-zone-b"]               # duplicate rows are merged
                    u = await az.resolve("admin@example.invalid"); assert u["master"] and u["zoneIds"] == ["demo-zone-a", "demo-zone-b"]
                    u = await az.resolve("seven@example.invalid"); assert u["zoneIds"] == [] and u["unmatchedZones"] == ["Zone Nobody Reports"]
                    for who in ("assistant@example.invalid", "nulls@example.invalid", "junk@example.invalid", "nobody@example.invalid"):
                        with pytest.raises(ServiceError) as e: await az.resolve(who)
                        assert e.value.status == 403
                finally:
                    await app.state.service.shutdown()
            asyncio.run(run())
    finally:
        with psycopg.connect(URL, autocommit=True) as c:
            c.execute("DROP SCHEMA IF EXISTS org_test CASCADE")


@pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
def test_stakes_and_wards_from_the_units_table():
    import psycopg
    from numbers_site.org import PgUnits
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("DROP SCHEMA IF EXISTS org_test CASCADE"); c.execute("CREATE SCHEMA org_test")
        c.execute("CREATE TABLE org_test.ecc (unit_number bigint primary key, parent_unit_number bigint, name text, unit_type text)")
        rows = [(100, None, "Beta Stake", "Stake"), (200, None, "Alpha Stake", "stake"), (101, 100, "Zeta Ward", "Ward"), (102, 100, "Beta Branch", "Branch"),
                (103, 100, "Alpha Ward", " Ward "), (201, 200, "Gamma Ward", "Ward"), (300, None, "A District", "District"), (301, 300, "District Branch", "Branch"),
                (999, 12345, "Orphan Ward", "Ward"), (104, 100, "Alpha Ward", "Ward")]
        for r in rows: c.execute("INSERT INTO org_test.ecc VALUES (%s,%s,%s,%s)", r)
    try:
        s = settings(data_source="postgres", database_url=URL, db_schema="numbers_test", db_table="x", weekly_form_id="F", structure_source="fake", debug=True,
                     org_schema="org_test", org_ecc_table="ecc")
        app = create_app(s)

        async def run():
            await app.state.service.ensure_ready()
            try:
                st = await app.state.structure.get()
                assert [(k["name"], k["unitNumber"], k["wards"]) for k in st["stakes"]] == [
                    ("Alpha Stake", "200", ["Gamma Ward"]), ("Beta Stake", "100", ["Alpha Ward", "Beta Branch", "Zeta Ward"])]
                assert next(k for k in st["stakes"] if k["id"] == "100")["id"] == "100"       # id = unit number
            finally:
                await app.state.service.shutdown()
        asyncio.run(run())
        s2 = settings(data_source="postgres", database_url=URL, db_schema="numbers_test", db_table="x", weekly_form_id="F", structure_source="fake", debug=True,
                      org_schema="org_test", org_ecc_table="ecc", stake_types="Stake,District", ward_types="Ward")
        app2 = create_app(s2)

        async def run2():
            await app2.state.service.ensure_ready()
            try:
                st = await app2.state.structure.get()
                assert {k["name"]: k["wards"] for k in st["stakes"]}["A District"] == []      # types are configurable (the branch is no longer a "ward type")
            finally:
                await app2.state.service.shutdown()
        asyncio.run(run2())
    finally:
        with psycopg.connect(URL, autocommit=True) as c: c.execute("DROP SCHEMA IF EXISTS org_test CASCADE")
