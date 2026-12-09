"""Everything the app writes, in Postgres (the store used outside debug; SQLite is only for development, see store.py).
  reports / report_values   the zone leaders' confirmed numbers; creating one also marks its submission "submitted", in one transaction
  report_drafts             edits to a submission and manual entries, until they are reported
  submission_placements     which ward/area each submission belongs to (by id), so history follows reorganisations
  audit_log                 who did what
Same method names as Store (SQLite) so the service does not care which one it has. Blocking calls: the service runs them in a worker thread."""
from __future__ import annotations

import logging
import re
from contextlib import contextmanager

from .config import Settings
from .errors import ServiceError
from .sources import conn_kwargs

log = logging.getLogger("numbers.store")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
REPORT_COLS = ("form_submission_id", "area_id", "area_name", "district_id", "district_name", "zone_id", "zone_name",
               "ward_id", "ward_name", "stake_id", "stake_name", "date", "email")


def _index(rec: dict):
    if rec.get("manual"):
        e = rec.get("entry") or {}
        return "manual", e.get("zoneId"), e.get("date")
    return "form", None, (rec.get("fields") or {}).get("date")


def _s(v) -> str:
    return "" if v is None else str(v)


class PgStore:
    memory = False
    has_reports = True

    def __init__(self, s: Settings):
        from psycopg import sql
        from psycopg_pool import ConnectionPool
        self.s, self.sql = s, sql
        I = sql.Identifier
        t = lambda name: sql.SQL("{}.{}").format(I(s.app_schema), I(name))
        self.reports, self.values, self.drafts, self.plc, self.aud = (t(s.reports_table), t(s.report_values_table), t(s.drafts_table),
                                                                     t(s.placements_table), t(s.audit_table))
        self.subs = sql.SQL("{}.{}").format(I(s.db_schema), I(s.db_table))
        self.sid, self.sst = I(s.db_id_column), I(s.db_status_column)
        self.pool = ConnectionPool(conninfo=s.database_write_url or s.database_url, kwargs=conn_kwargs(s, False), min_size=1,
                                   max_size=s.db_pool_size, open=False, timeout=10)

    def open(self) -> None:
        self.pool.open(wait=False)

    def close(self) -> None:
        self.pool.close()

    @contextmanager
    def _c(self):
        """A connection in a transaction (commits on success, rolls back on any error). Database trouble becomes a 503."""
        from psycopg import Error, errors
        from psycopg_pool import PoolTimeout
        try:
            with self.pool.connection() as conn:
                yield conn
        except errors.UniqueViolation as e:
            raise ServiceError(409, "That has already been reported.") from e
        except errors.ForeignKeyViolation as e:
            log.error("foreign key violation: %s", e.diag.constraint_name)
            raise ServiceError(422, "The report refers to an area, ward or zone that is not in the organisation tables.") from e
        except (Error, PoolTimeout) as e:
            log.error("store error: %s", e.__class__.__name__)
            raise ServiceError(503, "The reports database is unavailable right now.") from e

    # ---- drafts (edits and manual entries) ---------------------------------------------------
    def get(self, id: str) -> dict | None:
        with self._c() as c:
            r = c.execute(self.sql.SQL("SELECT data FROM {} WHERE id=%s").format(self.drafts), (id,)).fetchone()
        return r[0] if r else None

    def get_many(self, ids: list[str]) -> dict[str, dict]:
        if not ids:
            return {}
        with self._c() as c:
            return {i: d for i, d in c.execute(self.sql.SQL("SELECT id, data FROM {} WHERE id = ANY(%s)").format(self.drafts), (list(ids),))}

    def patch(self, id: str, part: dict) -> dict:
        from psycopg.types.json import Jsonb
        with self._c() as c:
            c.execute(self.sql.SQL("INSERT INTO {} (id, kind, data) VALUES (%s, 'form', '{{}}'::jsonb) ON CONFLICT (id) DO NOTHING").format(self.drafts), (id,))
            rec = {**c.execute(self.sql.SQL("SELECT data FROM {} WHERE id=%s FOR UPDATE").format(self.drafts), (id,)).fetchone()[0], **part}
            kind, zone, date = _index(rec)
            c.execute(self.sql.SQL("UPDATE {} SET kind=%s, zone_id=%s, entry_date=%s::date, data=%s, updated_at=now() WHERE id=%s").format(self.drafts),
                      (kind, zone, date if date and _DATE.match(str(date)) else None, Jsonb(rec), id))
        return rec

    def remove(self, id: str) -> None:
        with self._c() as c:
            c.execute(self.sql.SQL("DELETE FROM {} WHERE id=%s").format(self.drafts), (id,))

    def moved_ids(self, frm: str, to: str) -> list[str]:
        with self._c() as c:
            return [r[0] for r in c.execute(self.sql.SQL("SELECT id FROM {} WHERE kind='form' AND entry_date BETWEEN %s::date AND %s::date").format(self.drafts), (frm, to))]

    def manual_between(self, frm: str, to: str) -> list[tuple[str, dict]]:
        with self._c() as c:
            return [(i, d) for i, d in c.execute(self.sql.SQL("SELECT id, data FROM {} WHERE kind='manual' AND entry_date BETWEEN %s::date AND %s::date").format(self.drafts), (frm, to))]

    def count(self) -> int:
        with self._c() as c:
            return c.execute(self.sql.SQL("SELECT count(*) FROM {}").format(self.drafts)).fetchone()[0]

    # ---- placements --------------------------------------------------------------------------
    def placements(self, ids: list[str]) -> dict[str, dict]:
        if not ids:
            return {}
        with self._c() as c:
            return {i: d for i, d in c.execute(self.sql.SQL("SELECT id, data FROM {} WHERE id = ANY(%s)").format(self.plc), (list(ids),))}

    def put_placements(self, rows: dict[str, dict]) -> None:
        if not rows:
            return
        from psycopg.types.json import Jsonb
        with self._c() as c:
            c.cursor().executemany(self.sql.SQL("INSERT INTO {} (id, data) VALUES (%s, %s) ON CONFLICT (id) DO UPDATE SET data=excluded.data, updated_at=now()").format(self.plc),
                                   [(i, Jsonb(r)) for i, r in rows.items()])

    # ---- audit -------------------------------------------------------------------------------
    def audit(self, actor: str, action: str, **detail) -> None:
        from psycopg.types.json import Jsonb
        with self._c() as c:
            c.execute(self.sql.SQL("INSERT INTO {} (actor, action, detail) VALUES (%s, %s, %s)").format(self.aud), (actor, action, Jsonb(detail)))

    def audit_log(self, limit: int = 200) -> list[dict]:
        with self._c() as c:
            rows = c.execute(self.sql.SQL("SELECT at, actor, action, detail FROM {} ORDER BY id DESC LIMIT %s").format(self.aud), (limit,)).fetchall()
        return [{"at": a.isoformat(), "actor": b, "action": x, "detail": d} for a, b, x, d in reversed(rows)]

    # ---- reports -----------------------------------------------------------------------------
    def submit_reports(self, items: list[tuple[dict, list[tuple[str, str, float]]]], actor: str) -> list[int]:
        """All or nothing, in one transaction: each report, its values, its submission marked "submitted" (only if it is still "received"),
        and the audit lines. Any problem rolls everything back."""
        from psycopg.types.json import Jsonb
        sql = self.sql
        cols = sql.SQL(", ").join(sql.Identifier(c) for c in REPORT_COLS)
        insert = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING id").format(self.reports, cols, sql.SQL(", ").join(sql.Placeholder() * len(REPORT_COLS)))
        out = []
        with self._c() as c:
            for report, values in items:
                rid = c.execute(insert, [report[k] for k in REPORT_COLS]).fetchone()[0]
                c.cursor().executemany(sql.SQL("INSERT INTO {} (report_id, indicator, kind, value) VALUES (%s, %s, %s, %s)").format(self.values),
                                       [(rid, i, k, v) for i, k, v in values])
                sub = report["form_submission_id"]
                if sub is not None:
                    n = c.execute(sql.SQL("UPDATE {} SET {} = %s WHERE {} = %s AND {} = %s").format(self.subs, self.sst, self.sid, self.sst),
                                  (self.s.status_submitted, sub, self.s.status_received)).rowcount
                    if n != 1:
                        raise ServiceError(409, "A submission in this week has already been reported (or is no longer waiting). Reload and try again.")
                c.execute(sql.SQL("INSERT INTO {} (actor, action, detail) VALUES (%s, 'report', %s)").format(self.aud),
                          (actor, Jsonb({"reportId": str(rid), "submissionId": _s(sub), "zoneId": _s(report["zone_id"]), "date": str(report["date"])})))
                out.append(rid)
        return out

    def _fetch_reports(self, c, where, params) -> list[dict]:
        sql = self.sql
        rows = c.execute(sql.SQL("SELECT id, {} FROM {} WHERE ").format(sql.SQL(", ").join(sql.Identifier(k) for k in REPORT_COLS[:-2]), self.reports) + where
                         + sql.SQL(" ORDER BY id"), params).fetchall()
        # (date is read as text so it stays a plain YYYY-MM-DD)
        dates = {r[0]: (r[1], r[2]) for r in c.execute(sql.SQL("SELECT id, date::text, email FROM {} WHERE id = ANY(%s)").format(self.reports), ([r[0] for r in rows],))}
        ids = [r[0] for r in rows]
        vals: dict[int, list] = {}
        for rid, ind, kind, v in c.execute(sql.SQL("SELECT report_id, indicator, kind, value FROM {} WHERE report_id = ANY(%s)").format(self.values), (ids,)):
            vals.setdefault(rid, []).append((ind, kind, v))
        meta = {r[0]: (r[1], r[2]) for r in c.execute(sql.SQL("SELECT detail->>'reportId', actor, at FROM {} WHERE action='report' AND detail->>'reportId' = ANY(%s)").format(self.aud),
                                                      ([str(i) for i in ids],))}
        out = []
        for r in rows:
            d = dict(zip(("id",) + REPORT_COLS[:-2], r))
            by = meta.get(str(r[0]))
            out.append({**{k: _s(v) for k, v in d.items()}, "date": dates[r[0]][0], "email": _s(dates[r[0]][1]), "values": vals.get(r[0], []),
                        "by": by[0] if by else "", "at": by[1].isoformat() if by else ""})
        return out

    def reports_between(self, frm: str, to: str) -> list[dict]:
        with self._c() as c:
            return self._fetch_reports(c, self.sql.SQL("date BETWEEN %s::date AND %s::date"), (frm, to))

    def reports_for_submissions(self, ids: list[str]) -> dict[str, dict]:
        ids = [int(i) for i in ids if str(i).isdigit()]
        if not ids:
            return {}
        with self._c() as c:
            return {r["form_submission_id"]: r for r in self._fetch_reports(c, self.sql.SQL("form_submission_id = ANY(%s)"), (ids,))}

    def report_by_id(self, rid: str) -> dict | None:
        if not str(rid).isdigit():
            return None
        with self._c() as c:
            r = self._fetch_reports(c, self.sql.SQL("id = %s"), (int(rid),))
        return r[0] if r else None

    def delete_report(self, rid: str, actor: str) -> dict:
        """Take a report back (unlock): remove it and its values, put its submission back to "received", keep a copy in the audit log."""
        from psycopg.types.json import Jsonb
        sql = self.sql
        with self._c() as c:
            rep = self._fetch_reports(c, sql.SQL("id = %s"), (int(rid),))
            if not rep:
                raise ServiceError(404, "Report not found.")
            rep = rep[0]
            c.execute(sql.SQL("DELETE FROM {} WHERE id = %s").format(self.reports), (int(rid),))
            if rep["form_submission_id"]:
                c.execute(sql.SQL("UPDATE {} SET {} = %s WHERE {} = %s").format(self.subs, self.sst, self.sid), (self.s.status_received, int(rep["form_submission_id"])))
            c.execute(sql.SQL("INSERT INTO {} (actor, action, detail) VALUES (%s, 'unreport', %s)").format(self.aud), (actor, Jsonb({"report": {**rep, "values": [list(v) for v in rep["values"]]}})))
        return rep
