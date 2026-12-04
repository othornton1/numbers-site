"""Who is allowed in, from the organisation database: the missionaries table (email, leadership JSON, area id). Read-only.
A zone leader's zones are the `scope_id`s (org_node ids) of their zone-scope leadership entries; an admin is a missionary whose
area id is listed in ADMIN_AREA_IDS. The zones themselves come from the organisation graph (graph.py)."""
from __future__ import annotations

import json
import time

from .config import Settings
from .errors import ServiceError
from .structure import StructureProvider


def zone_scope_ids(leadership, role_ids: set[str]) -> list[str]:
    """Zone ids from a leadership JSON value such as
    [{"scope":"zone","role_id":2,"scope_id":17,"role_name":"..."}], keeping only roles in `role_ids`."""
    for _ in range(3):                              # a JSON value, or JSON that was stored as text (even text inside text)
        if not isinstance(leadership, (str, bytes)):
            break
        try:
            leadership = json.loads(leadership)
        except ValueError:
            return []
    if isinstance(leadership, dict):
        leadership = [leadership]
    out: list[str] = []
    for item in leadership if isinstance(leadership, list) else []:
        if not isinstance(item, dict) or str(item.get("scope", "")).lower() != "zone":
            continue
        if str(item.get("role_id")) in role_ids and item.get("scope_id") is not None and str(item["scope_id"]) not in out:
            out.append(str(item["scope_id"]))
    return out


class PgOrg:
    def __init__(self, s: Settings, source):
        from psycopg import sql
        self.s, self.source, self.sql = s, source, sql
        I = sql.Identifier
        self.people_q = sql.SQL("SELECT {lead}::text, {area}::text FROM {t} WHERE lower({email}) = lower(%s)").format(
            lead=I(s.org_leadership_column), area=I(s.org_area_column), email=I(s.org_email_column),
            t=sql.SQL("{}.{}").format(I(s.org_schema), I(s.org_missionaries_table)))

    async def people(self, email: str) -> list[dict]:
        return [{"leadership": r[0], "area_id": r[1]} for r in await self.source.fetch(self.people_q, [email])]


class FakeOrg:
    """Development stand-in (fake data + DEBUG only). ZONE LEADERS: zl.a / zl.b / zl.both; ADMIN needs ADMIN_AREA_IDS=900."""
    PEOPLE = {
        "zl.a@example.invalid": {"leadership": [{"scope": "zone", "role_id": 2, "scope_id": "demo-zone-a", "role_name": "ZL_ROLE"}], "area_id": "11"},
        "zl.b@example.invalid": {"leadership": [{"scope": "zone", "role_id": 2, "scope_id": "demo-zone-b", "role_name": "ZL_ROLE"}], "area_id": "12"},
        "zl.both@example.invalid": {"leadership": [{"scope": "zone", "role_id": 2, "scope_id": "demo-zone-a"}, {"scope": "zone", "role_id": 2, "scope_id": "demo-zone-b"}], "area_id": "13"},
        "assistant@example.invalid": {"leadership": [{"scope": "zone", "role_id": 3, "scope_id": "demo-zone-a", "role_name": "SOMETHING_ELSE"}], "area_id": "14"},
        "admin@example.invalid": {"leadership": [], "area_id": "900"},
    }

    async def people(self, email: str) -> list[dict]:
        p = self.PEOPLE.get(email.lower())
        return [{"leadership": json.dumps(p["leadership"]), "area_id": p["area_id"]}] if p else []


def deny(email: str, why: str) -> ServiceError:
    return ServiceError(403, why, extra={"email": email})


class Authorizer:
    """email -> user, using the directory. Decisions are cached for ACCESS_CACHE_SECONDS (so a removed zone leader loses
    access within that time)."""
    def __init__(self, s: Settings, org, structure: StructureProvider):
        self.s, self.org, self.structure = s, org, structure
        self._cache: dict[str, tuple[float, object]] = {}

    async def resolve(self, email: str) -> dict:
        email = (email or "").strip().lower()
        hit = self._cache.get(email)
        if hit and hit[0] > time.monotonic():
            if isinstance(hit[1], ServiceError):
                raise hit[1]
            return hit[1]
        try:
            result: object = await self._compute(email)
        except ServiceError as e:
            if e.status != 403:
                raise                               # outages are never cached
            result = e
        self._cache[email] = (time.monotonic() + self.s.access_cache_seconds, result)
        if isinstance(result, ServiceError):
            raise result
        return result

    def forget(self) -> None:
        self._cache.clear()

    async def _compute(self, email: str) -> dict:
        if not email:
            raise deny(email, "No email address on your sign-in.")
        rows = await self.org.people(email)
        if not rows:
            raise deny(email, "Your account is not in the mission directory, so it has no access to this site.")
        st = await self.structure.get()
        admin = any(r["area_id"] is not None and str(r["area_id"]).strip() in self.s.admin_areas for r in rows)
        if admin:
            return {"email": email, "name": email, "master": True, "zoneIds": [z["id"] for z in st["zones"]],
                    "zoneNames": [z["name"] for z in st["zones"]], "unmatchedZones": []}
        unit_ids: list[str] = []
        for r in rows:
            for i in zone_scope_ids(r["leadership"], self.s.zl_roles):
                if i not in unit_ids:
                    unit_ids.append(i)
        if not unit_ids:
            raise deny(email, "Your account is not a zone leader or an admin, so it has no access to this site.")
        by_id = {z["id"]: z for z in st["zones"]}
        zone_ids = [i for i in unit_ids if i in by_id]
        return {"email": email, "name": email, "master": False, "zoneIds": zone_ids, "zoneNames": [by_id[i]["name"] for i in zone_ids],
                "unmatchedZones": [f"zone #{i}" for i in unit_ids if i not in by_id]}
