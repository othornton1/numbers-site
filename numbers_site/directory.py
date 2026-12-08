"""Does the address a form was submitted from belong to the area? Read-only lookups in the organisation database:
  <ORG_SCHEMA>.<ORG_UNITS_TABLE>          id (= the area's org_node id) and email: the area's own address
  <ORG_SCHEMA>.<ORG_MISSIONARIES_TABLE>   area_id and email_address: the missionaries currently assigned to the area
Results (per entry, in `formEmailCheck`):
  area        the address is the area's own email
  missionary  the address belongs to a missionary assigned to the area
  mismatch    neither: shown to the zone leader as a warning
  unknown     nothing on file for that area (or the area is not known), so nothing can be compared
  none        the submission carried no address
Both tables are read in full and cached for a few minutes. If they cannot be read the answer is `unknown`, never an error."""
from __future__ import annotations

import logging
import re
import time

from .config import Settings

log = logging.getLogger("numbers.directory")


def emails_in(value) -> set[str]:
    """One cell may hold several addresses (comma/semicolon/space separated). Compared in lower case."""
    return {x.lower() for x in re.split(r"[\s,;]+", str(value or "")) if "@" in x}


def verdict(email: str, area_emails: set[str] | None, people_emails: set[str] | None) -> str:
    e = (email or "").strip().lower()
    if not e:
        return "none"
    if not area_emails and not people_emails:
        return "unknown"
    if e in (area_emails or set()):
        return "area"
    if e in (people_emails or set()):
        return "missionary"
    return "mismatch"


class PgDirectory:
    def __init__(self, s: Settings, source):
        from psycopg import sql
        I = sql.Identifier
        self.s, self.source, self._data, self._at = s, source, None, 0.0
        self.units_q = sql.SQL("SELECT {id}::text, {email} FROM {t} WHERE {email} IS NOT NULL").format(
            id=I(s.org_units_id_column), email=I(s.org_units_email_column), t=sql.SQL("{}.{}").format(I(s.org_schema), I(s.org_units_table)))
        self.people_q = sql.SQL("SELECT {area}::text, {email} FROM {t} WHERE {area} IS NOT NULL AND {email} IS NOT NULL").format(
            area=I(s.org_area_column), email=I(s.org_email_column), t=sql.SQL("{}.{}").format(I(s.org_schema), I(s.org_missionaries_table)))

    async def _load(self) -> dict | None:
        if self._data is not None and time.time() - self._at < self.s.directory_cache_seconds:
            return self._data
        try:
            area, people = {}, {}
            for i, e in await self.source.fetch(self.units_q, None):
                area.setdefault(i, set()).update(emails_in(e))
            for i, e in await self.source.fetch(self.people_q, None):
                people.setdefault(i, set()).update(emails_in(e))
            self._data, self._at = {"area": area, "people": people}, time.time()
        except Exception as e:                                  # the portal must keep working without this check
            log.warning("could not read the area/missionary emails (%s); submitter emails will show as 'unknown'", e.__class__.__name__)
            self._at = time.time() - self.s.directory_cache_seconds + 60          # try again in a minute
        return self._data

    async def check(self, entry: dict) -> str:
        aid = str(entry.get("areaId") or "")
        if not (entry.get("formEmail") or "").strip():
            return "none"
        data = await self._load()
        if not aid or data is None:
            return "unknown"
        return verdict(entry["formEmail"], data["area"].get(aid), data["people"].get(aid))


class FakeDirectory:
    """Development stand-in keyed by area NAME (the fake structure has no ids): area.<slug>@areas..., elder.<slug>@missionary..."""
    def __init__(self, area_names):
        self.areas = {n for n in area_names}

    async def check(self, entry: dict) -> str:
        from .sources import fake_slug
        name = entry.get("area") or ""
        if not (entry.get("formEmail") or "").strip():
            return "none"
        if name not in self.areas:
            return "unknown"
        s = fake_slug(name)
        return verdict(entry["formEmail"], {f"area.{s}@areas.example.invalid"},
                       {f"elder.{s}@missionary.example.invalid", f"sister.{s}@missionary.example.invalid"})
