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
