"""App state that must survive restarts and be safe across worker processes: edits, deletes, manual entries,
submitted state and the audit log. SQLite in WAL mode (one file, ACID, no extra service). The source database is
never written. Blocking calls: the service runs them in a worker thread."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS overlay (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, zone_id TEXT, entry_date TEXT, data TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS overlay_date ON overlay(entry_date);
CREATE INDEX IF NOT EXISTS overlay_zone_date ON overlay(zone_id, entry_date);
CREATE TABLE IF NOT EXISTS placement (
  id TEXT PRIMARY KEY, data TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL);
"""
SCHEMA_VERSION = 2


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Store:
    has_reports = False          # SQLite (debug only): submitted state lives in the overlay; there are no report tables
    def __init__(self, path: str):
        self.path, self.memory = path, path == ":memory:"
        self._lock = threading.RLock()
        self._shared = None
        if self.memory:
            self._shared = sqlite3.connect(":memory:", check_same_thread=False, isolation_level=None)
        else:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)
            if c.execute("PRAGMA user_version").fetchone()[0] < SCHEMA_VERSION:
                c.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        if not self.memory:
            try: os.chmod(path, 0o600)
            except OSError: pass

    @contextmanager
    def _conn(self):
        if self.memory:
            with self._lock:
                yield self._shared
            return
        c = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            c.execute("PRAGMA journal_mode=WAL"); c.execute("PRAGMA synchronous=NORMAL"); c.execute("PRAGMA busy_timeout=10000")
            yield c
        finally:
            c.close()

    # ---- overlay records -------------------------------------------------------------------------
    @staticmethod
    def _index(rec: dict):
        if rec.get("manual"):
            e = rec.get("entry") or {}
            return "manual", e.get("zoneId"), e.get("date")
        return "form", None, (rec.get("fields") or {}).get("date")

    def get(self, id: str) -> dict | None:
        with self._conn() as c:
            r = c.execute("SELECT data FROM overlay WHERE id=?", (id,)).fetchone()
        return json.loads(r[0]) if r else None

    def get_many(self, ids: list[str]) -> dict[str, dict]:
        out: dict[str, dict] = {}
        with self._conn() as c:
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                for id_, data in c.execute(f"SELECT id, data FROM overlay WHERE id IN ({','.join('?' * len(chunk))})", chunk):
                    out[id_] = json.loads(data)
        return out

    def patch(self, id: str, part: dict) -> dict:
        """Atomic read-modify-write (safe across worker processes)."""
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                r = c.execute("SELECT data FROM overlay WHERE id=?", (id,)).fetchone()
                rec = {**(json.loads(r[0]) if r else {}), **part}
                kind, zone, date = self._index(rec)
                c.execute("INSERT INTO overlay(id,kind,zone_id,entry_date,data,updated_at) VALUES(?,?,?,?,?,?) "
                          "ON CONFLICT(id) DO UPDATE SET kind=excluded.kind, zone_id=excluded.zone_id, entry_date=excluded.entry_date, data=excluded.data, updated_at=excluded.updated_at",
                          (id, kind, zone, date, json.dumps(rec), _now()))
                c.execute("COMMIT")
            except BaseException:
                c.execute("ROLLBACK"); raise
        return rec

    def remove(self, id: str) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM overlay WHERE id=?", (id,))

    def moved_ids(self, frm: str, to: str) -> list[str]:
        """Form entries whose (edited) date was moved into [frm, to]."""
        with self._conn() as c:
            return [r[0] for r in c.execute("SELECT id FROM overlay WHERE kind='form' AND entry_date BETWEEN ? AND ?", (frm, to))]

    def manual_in(self, zone_id: str, frm: str, to: str) -> list[tuple[str, dict]]:
        with self._conn() as c:
            return [(r[0], json.loads(r[1])) for r in c.execute(
                "SELECT id, data FROM overlay WHERE kind='manual' AND zone_id=? AND entry_date BETWEEN ? AND ?", (zone_id, frm, to))]

    def manual_between(self, frm: str, to: str) -> list[tuple[str, dict]]:
        """Every manual entry in the date range, whatever zone it was created in (zones move; the service re-places them)."""
        with self._conn() as c:
            return [(i, json.loads(d)) for i, d in c.execute("SELECT id, data FROM overlay WHERE kind='manual' AND entry_date BETWEEN ? AND ?", (frm, to))]

    # ---- placements: the last known area/ward ids and names of every entry, so history follows reorganisations ----
    def placements(self, ids: list[str]) -> dict[str, dict]:
        out: dict[str, dict] = {}
        with self._conn() as c:
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                for id_, data in c.execute(f"SELECT id, data FROM placement WHERE id IN ({','.join('?' * len(chunk))})", chunk):
                    out[id_] = json.loads(data)
        return out

    def put_placements(self, rows: dict[str, dict]) -> None:
        if not rows:
            return
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                c.executemany("INSERT INTO placement(id,data,updated_at) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at",
                              [(i, json.dumps(r), _now()) for i, r in rows.items()])
                c.execute("COMMIT")
            except BaseException:
                c.execute("ROLLBACK"); raise

    def count(self) -> int:
        with self._conn() as c:
            return c.execute("SELECT count(*) FROM overlay").fetchone()[0]

    # ---- audit -----------------------------------------------------------------------------------
    def audit(self, actor: str, action: str, **detail) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO audit(at,actor,action,detail) VALUES(?,?,?,?)", (_now(), actor, action, json.dumps(detail)))

    def audit_log(self, limit: int = 200) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT at,actor,action,detail FROM audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [{"at": a, "actor": b, "action": x, "detail": json.loads(d)} for a, b, x, d in reversed(rows)]

    def open(self) -> None:
        pass

    def close(self) -> None:
        if self._shared is not None:
            self._shared.close()
