"""Who is allowed in, from the organisation database: the missionaries table (email, leadership JSON, area) and the units
table (zone id -> zone name). Read-only. Names of the schema/tables come from .env."""
from __future__ import annotations

import json
import time

from .config import Settings
from .errors import ServiceError
from .forms import norm
from .structure import StructureProvider


def zone_scope_ids(leadership, role_ids: set[str]) -> list[str]:
    """Zone ids from a leadership JSON value such as
    [{"scope":"zone","role_id":2,"scope_id":17,"role_name":"..."}], keeping only roles in `role_ids`."""
    if isinstance(leadership, (str, bytes)):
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
        self.units_q = sql.SQL("SELECT {id}::text, {name} FROM {t} WHERE {id}::text = ANY(%s::text[])").format(
            id=I(s.org_units_id_column), name=I(s.org_units_name_column), t=sql.SQL("{}.{}").format(I(s.org_schema), I(s.org_units_table)))

    async def people(self, email: str) -> list[dict]:
        return [{"leadership": r[0], "area_id": r[1]} for r in await self.source.fetch(self.people_q, [email])]

    async def unit_names(self, ids: list[str]) -> dict[str, str]:
        return {r[0]: r[1] for r in await self.source.fetch(self.units_q, [list(ids)])} if ids else {}


class PgUnits:
    """Stakes and their wards/branches from the ecclesiastical units table: a unit whose type is a stake type is a stake;
    units of a ward type whose parent_unit_number is a stake's unit_number are that stake's wards."""
    def __init__(self, s: Settings, source):
        from psycopg import sql
        I = sql.Identifier
        self.s, self.source = s, source
        self.q = sql.SQL("SELECT {num}::text, {parent}::text, {name}, {typ} FROM {t} WHERE lower({typ}) = ANY(%s::text[])").format(
            num=I(s.org_ecc_number_column), parent=I(s.org_ecc_parent_column), name=I(s.org_ecc_name_column), typ=I(s.org_ecc_type_column),
            t=sql.SQL("{}.{}").format(I(s.org_schema), I(s.org_ecc_table)))

    async def stakes(self) -> list[dict]:
        rows = await self.source.fetch(self.q, [self.s.stake_type_set + self.s.ward_type_set])
        stake_t, ward_t = set(self.s.stake_type_set), set(self.s.ward_type_set)
        stakes = {r[0]: {"id": r[0], "unitNumber": r[0], "name": str(r[2]).strip(), "wards": []} for r in rows if str(r[3]).strip().lower() in stake_t}
        for num, parent, name, typ in rows:
            if str(typ).strip().lower() in ward_t and parent in stakes and str(name).strip() not in stakes[parent]["wards"]:
                stakes[parent]["wards"].append(str(name).strip())
        for k in stakes.values():
            k["wards"].sort(key=str.lower)
        return sorted(stakes.values(), key=lambda k: k["name"].lower())


class FakeUnits:
    """Development stand-in: the demo stakes."""
    async def stakes(self) -> list[dict]:
        import json
        from .config import SHARED
        return [{"id": str(1000 + i), "unitNumber": str(1000 + i), "name": k["name"], "wards": list(k["wards"])}
                for i, k in enumerate(json.loads((SHARED / "demo_structure.json").read_text())["stakes"], 1)]


class FakeOrg:
    """Development stand-in (fake data + DEBUG only). ZONE LEADERS: zl.a / zl.b / zl.both; ADMIN needs ADMIN_AREA_IDS=900."""
    UNITS = {"101": "Demo Zone A", "102": "Demo Zone B"}
    PEOPLE = {
        "zl.a@example.invalid": {"leadership": [{"scope": "zone", "role_id": 2, "scope_id": 101, "role_name": "ZL_ROLE"}], "area_id": "11"},
        "zl.b@example.invalid": {"leadership": [{"scope": "zone", "role_id": 2, "scope_id": 102, "role_name": "ZL_ROLE"}], "area_id": "12"},
        "zl.both@example.invalid": {"leadership": [{"scope": "zone", "role_id": 2, "scope_id": 101}, {"scope": "zone", "role_id": 2, "scope_id": 102}], "area_id": "13"},
        "assistant@example.invalid": {"leadership": [{"scope": "zone", "role_id": 3, "scope_id": 101, "role_name": "SOMETHING_ELSE"}], "area_id": "14"},
        "admin@example.invalid": {"leadership": [], "area_id": "900"},
    }

    async def people(self, email: str) -> list[dict]:
        p = self.PEOPLE.get(email.lower())
        return [{"leadership": json.dumps(p["leadership"]), "area_id": p["area_id"]}] if p else []

    async def unit_names(self, ids: list[str]) -> dict[str, str]:
        return {i: self.UNITS[i] for i in ids if i in self.UNITS}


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
        names = await self.org.unit_names(unit_ids)
        wanted = [names[i] for i in unit_ids if i in names]
        known = {norm(z["name"]) for z in st["zones"]}
        zone_ids = [z["id"] for z in st["zones"] if norm(z["name"]) in {norm(n) for n in wanted}]
        return {"email": email, "name": email, "master": False, "zoneIds": zone_ids, "zoneNames": wanted,
                "unmatchedZones": [n for n in wanted if norm(n) not in known]}
