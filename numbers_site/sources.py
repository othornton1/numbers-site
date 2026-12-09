"""Where form submissions come from: read-only Postgres, or generated fake data. Both return rows shaped
{"payload": dict, "submittedAt": datetime} and share one interface."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Protocol

from .config import SHARED, Settings
from .errors import ServiceError
from .forms import METRICS
from .mapping import DEFAULT_WARD_TITLE
from .util import add_days, local_date, today_local, week_start

log = logging.getLogger("numbers_site.db")


class Source(Protocol):
    name: str
    async def open(self) -> None: ...
    async def close(self) -> None: ...
    async def ping(self) -> bool: ...
    async def by_date_range(self, frm: str, to: str) -> list[dict]: ...
    async def by_ids(self, ids: list[str]) -> list[dict]: ...
    async def recent(self, days: int = 60, limit: int = 500) -> list[dict]: ...
    async def stats(self) -> dict: ...


def conn_kwargs(s: Settings, read_only: bool) -> dict:
    """libpq options shared by the read-only source pool and the (writing) store pool."""
    kw: dict = {"options": ("-c default_transaction_read_only=on " if read_only else "") + "-c statement_timeout=15000",
                "application_name": "numbers-site" if read_only else "numbers-site-store", "connect_timeout": 8}
    if not (s.database_url if read_only else (s.database_write_url or s.database_url)):
        kw.update(host=s.pghost, dbname=s.pgdatabase)
        if s.pgport: kw["port"] = s.pgport
        if s.pguser: kw["user"] = s.pguser
        if s.pgpassword: kw["password"] = s.pgpassword
    mode = {"disable": "disable", "require": "verify-full", "no-verify": "require"}.get(s.db_ssl.lower())
    if mode: kw["sslmode"] = mode
    return kw


class PgSource:
    """SELECT-only access to the submissions table through a small async connection pool. The session is set
    read-only and has a statement timeout, so even a bug cannot modify the source data."""
    name = "postgres"

    def __init__(self, s: Settings):
        from psycopg import sql
        from psycopg_pool import AsyncConnectionPool
        self.s, self.sql = s, sql
        kw = conn_kwargs(s, True)
        self.pool = AsyncConnectionPool(conninfo=s.database_url, kwargs=kw, min_size=1, max_size=s.db_pool_size, open=False, timeout=10)
        self.table = sql.SQL("{}.{}").format(sql.Identifier(s.db_schema), sql.Identifier(s.db_table))
        self.payload = sql.SQL("{}::jsonb").format(sql.Identifier(s.db_payload_column))
        self.sub = sql.Identifier(s.db_submitted_column)
        self.idc, self.stc = sql.Identifier(s.db_id_column), sql.Identifier(s.db_status_column)
        self.where, self.args = [], []                      # which submissions are weekly numbers: by form_type, and by form_id if one is given
        if s.weekly_form_type:
            self.where.append(sql.SQL("{}->>'form_type' = %s").format(self.payload)); self.args.append(s.weekly_form_type)
        if s.weekly_form_id:
            self.where.append(sql.SQL("{}->>'form_id' = %s").format(self.payload)); self.args.append(s.weekly_form_id)

    async def open(self) -> None:
        await self.pool.open(wait=False)

    async def close(self) -> None:
        await self.pool.close()

    async def _run(self, query, params):
        from psycopg import Error
        from psycopg_pool import PoolTimeout
        log.debug("query with %d parameter(s)", len(params or []))
        try:
            async with self.pool.connection() as conn:
                cur = await conn.execute(query, params)
                return await cur.fetchall()
        except (Error, PoolTimeout) as e:
            log.error("database error: %s", e.__class__.__name__)
            raise ServiceError(503, "The submissions database is unavailable right now.") from e

    async def fetch(self, query, params=None):
        """Run a read-only query on the shared pool (used by the organisation directory)."""
        return await self._run(query, params)

    def _q(self, extra=None):
        parts = list(self.where) + ([extra] if extra is not None else [])
        return self.sql.SQL(" AND ").join(parts)

    @staticmethod
    def _row(r) -> dict:
        p = r[0]
        return {"payload": json.loads(p) if isinstance(p, str) else p, "submittedAt": r[1], "id": str(r[2]), "status": r[3]}

    async def ping(self) -> bool:
        try:
            await self._run(self.sql.SQL("SELECT 1"), None)
            return True
        except ServiceError:
            return False

    async def by_date_range(self, frm, to):
        q = self.sql.SQL("SELECT {p}, {s}, {i}, {st} FROM {t} WHERE {w} AND ({s} AT TIME ZONE %s)::date BETWEEN %s::date AND %s::date ORDER BY {s}").format(
            p=self.payload, s=self.sub, i=self.idc, st=self.stc, t=self.table, w=self._q())
        return [self._row(r) for r in await self._run(q, [*self.args, self.s.time_zone, frm, to])]

    async def by_ids(self, ids):
        ids = [i for i in ids if str(i).isdigit()]
        if not ids:
            return []
        q = self.sql.SQL("SELECT {p}, {s}, {i}, {st} FROM {t} WHERE {w} AND {i} = ANY(%s::bigint[])").format(
            p=self.payload, s=self.sub, i=self.idc, st=self.stc, t=self.table, w=self._q())
        return [self._row(r) for r in await self._run(q, [*self.args, [int(i) for i in ids]])]

    async def recent(self, days=60, limit=500):
        q = self.sql.SQL("SELECT {p}, {s}, {i}, {st} FROM {t} WHERE {w} AND {s} >= now() - (%s::int * interval '1 day') ORDER BY {s} DESC LIMIT %s").format(
            p=self.payload, s=self.sub, i=self.idc, st=self.stc, t=self.table, w=self._q())
        return [self._row(r) for r in await self._run(q, [*self.args, int(days), int(limit)])]

    async def stats(self):
        q = self.sql.SQL("SELECT count(*)::int, min({s}), max({s}) FROM {t} WHERE {w}").format(s=self.sub, t=self.table, w=self._q())
        n, first, last = (await self._run(q, self.args))[0]
        total = (await self._run(self.sql.SQL("SELECT count(*)::int FROM {t}").format(t=self.table), None))[0][0]
        return {"matchingRows": n, "firstSubmittedAt": first.isoformat() if first else None,
                "lastSubmittedAt": last.isoformat() if last else None, "totalRowsInTable": total}


def fake_slug(s: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in s.lower()).strip("-")


class FakeSource:
    """Generated submissions in the same raw shape as the real rows, so the whole import path is exercised."""
    name = "fake"

    def __init__(self, s: Settings):
        self.tz = s.time_zone
        self.rows: list[dict] = []
        demo = json.loads((SHARED / "demo_structure.json").read_text())
        seed = [7]

        def rnd():
            seed[0] = (seed[0] * 1664525 + 1013904223) % 4294967296
            return seed[0] / 4294967296

        def ri(lo, hi): return lo + int(rnd() * (hi - lo + 1))
        today = today_local(self.tz); cw = week_start(today, s.week_starts_on); n = [0]
        stake_of = {w: k["name"] for k in demo["stakes"] for w in k["wards"]}
        area_wards = {a["name"]: a["wards"] for z in demo["zones"] for a in z["areas"]}
        month_sum: dict = {}                        # (area, ward, metric, month) -> [weekly actuals so far, weekly goals so far]

        def monthly(area, ward, date, vals):
            """The month-to-date "actual/goal" the form asks for: earlier weeks of the month + this week (OD: the value now)."""
            out = {}
            for m in METRICS:
                wa, wg = (int(x) for x in vals[m["key"]].split("/"))
                acc = month_sum.setdefault((area, ward, m["key"], date[:7]), [0, 0])
                out[m["key"]] = f"{wa}/{wg}" if m.get("snapshot") else f"{acc[0] + wa}/{acc[1] + wg}"
                acc[0] += wa; acc[1] += wg
            return out

        def make(area, ward, date, vals, zone=None, email="area", month=None):
            """One submission, shaped like the real form: stake, then the area, and the ward only when the area has several."""
            a, q = {}, [0]
            def add(title, value): q[0] += 1; a[f"fq{q[0]}"] = {"title": title, "value": str(value)}
            add("Service Hours", ri(0, 6)); add("Lessons", ri(0, 20)); add("Do you have friend baptismal updates this week?", "No")
            if zone: add("Pick your current Zone", zone)
            add("Which stake?", stake_of.get(ward, ""))
            add("Pick your current Teaching Area", area)
            if len(area_wards.get(area, [0, 0])) > 1 or not ward:
                add(DEFAULT_WARD_TITLE, ward)
            mon = month or monthly(area, ward, date, vals)
            for m in METRICS:
                add(m["formTitleWeekly"], vals[m["key"]]); add(m["formTitleMonthly"], mon[m["key"]])
            n[0] += 1
            when = datetime.fromisoformat(f"{date}T18:00:00+00:00")
            who = {"area": f"area.{fake_slug(area)}@areas.example.invalid", "missionary": f"elder.{fake_slug(area)}@missionary.example.invalid"}.get(email, email)
            self.rows.append({"payload": {"email": who, "answers": a, "form_id": "FAKE_FORM", "form_type": "weekly_numbers",
                                          "response_id": f"fake-{n[0]}", "submitted_at": when.isoformat().replace("+00:00", "Z")}, "submittedAt": when,
                              "id": str(n[0]), "status": "received"})

        spec = {"NPBT": (6, 2, 8), "PM@S": (3, 0, 4), "RC@S": (2, 0, 3), "MPLs": (8, 3, 10), "OD": (1, 0, 2), "B/C": (1, 0, 2)}
        for w in range(-5, 1):
            date = add_days(cw, 7 * w + 3)
            if date > today: date = today               # current week: pretend they submitted today
            for z in demo["zones"]:
                for a in z["areas"]:
                    for i, ward in enumerate(a["wards"]):
                        make(a["name"], ward, date, {k: f"{ri(lo, hi)}/{g}" for k, (g, lo, hi) in spec.items()}, email="missionary" if (w + i) % 3 == 0 else "area")
        cur = add_days(cw, 3); cur = today if cur > today else cur
        odd = {"NPBT": "99/0", "PM@S": "1/2", "RC@S": "0/1", "MPLs": "3/8", "OD": "1/1", "B/C": "0/1"}
        ok = {"NPBT": "3/6", **{k: v for k, v in odd.items() if k != "NPBT"}}
        first = demo["zones"][0]["areas"][0]
        make(first["name"], first["wards"][0], cur, odd, email="someone.else@example.invalid")      # duplicate + absurd value + an email nobody knows
        make("Demo Area ZZ (not in structure)", "Demo Ward 3", cur, ok, email="")                   # unknown area, ward in two areas of one zone; no email
        make("", "Demo Ward Nowhere", cur, ok)                                                      # nothing matches: no zone

    async def open(self): ...
    async def close(self): ...
    async def ping(self): return True

    async def by_date_range(self, frm, to):
        return [r for r in self.rows if frm <= local_date(r["submittedAt"], self.tz) <= to]

    async def by_ids(self, ids):
        return [r for r in self.rows if r["id"] in ids]

    async def recent(self, days=60, limit=500):
        return self.rows[-limit:]

    async def stats(self):
        return {"matchingRows": len(self.rows), "firstSubmittedAt": self.rows[0]["submittedAt"].isoformat(),
                "lastSubmittedAt": self.rows[-1]["submittedAt"].isoformat(), "totalRowsInTable": len(self.rows)}


def make_source(s: Settings) -> Source:
    return PgSource(s) if s.data_source == "postgres" else FakeSource(s)
