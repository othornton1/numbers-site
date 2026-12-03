"""Zones/areas/wards and stakes.
  stakes + wards   from the ecclesiastical units table when configured (ORG_ECC_TABLE), else the structure file / demo data
  zones + areas    "file": a private JSON file | "derived": built from the submissions | "fake": demo data
  zone <-> stakes  the [zone_stakes] table of the form mapping file. It fills ward lists for derived areas and, when the form
                   asks for the stake instead of the zone (report_by = "stake"), decides which zone an entry belongs to."""
from __future__ import annotations

import json
import re
import time

from .config import SHARED, Settings
from .forms import find_stake, parse
from .mapping import FormMapping
from .sources import Source
from .util import norm

TTL = 300


def slug(s: str) -> str:
    return re.sub(r"(^-|-$)", "", re.sub(r"[^a-z0-9]+", "-", str(s).lower())) or "x"


def normalize(raw: dict) -> dict:
    if not isinstance(raw, dict) or not isinstance(raw.get("zones"), list):
        raise ValueError('Structure file must look like {"zones":[{"id","name","areas":[{"name","wards":[...]}]}],"stakes":[{"id","name","wards":[...]}]}')
    return {
        "zones": [{"id": z.get("id") or slug(z["name"]), "name": str(z["name"]),
                   "areas": [{"name": str(a["name"]), "wards": [str(w) for w in a.get("wards", [])]} for a in z.get("areas", [])]} for z in raw["zones"]],
        "stakes": [{"id": str(k.get("id") or slug(k["name"])), "unitNumber": str(k.get("unitNumber", "")), "name": str(k["name"]),
                    "wards": [str(w) for w in k.get("wards", [])]} for k in raw.get("stakes", [])],
    }


def _zone_by_key(zones: list[dict], key: str) -> dict | None:
    return next((z for z in zones if norm(z["name"]) == norm(key) or norm(z["id"]) == norm(key)), None)


class StructureProvider:
    def __init__(self, s: Settings, source: Source, mapping: FormMapping, units=None):
        self.s, self.source, self.mapping, self.units = s, source, mapping, units
        self.mode = s.structure_source or ("file" if s.structure_file else "fake" if s.data_source == "fake" else "derived")
        self._cache, self._at, self._mtime = None, 0.0, None

    async def get(self) -> dict:
        mtime = self.s.structure_path.stat().st_mtime if self.mode == "file" else None
        if self._cache is not None and time.time() - self._at < TTL and mtime == self._mtime:
            return self._cache
        self._cache, self._at, self._mtime = await self._build(), time.time(), mtime
        return self._cache

    def refresh(self) -> None:
        self._cache = None

    async def _build(self) -> dict:
        m, issues = self.mapping, []
        stakes = await self.units.stakes() if self.units else None
        if self.mode == "file":
            base = normalize(json.loads(self.s.structure_path.read_text())); zones = base["zones"]; stakes = stakes if stakes is not None else base["stakes"]
        elif self.mode == "fake":
            base = normalize(json.loads((SHARED / "demo_structure.json").read_text()))
            zones = base["zones"]; stakes = stakes if stakes is not None else base["stakes"]
        else:
            zones, stakes = [], stakes or []
        # zones named in the zone -> stakes table exist even before they have any submissions
        for zname in m.zone_stakes:
            if not _zone_by_key(zones, zname):
                zones.append({"id": slug(zname), "name": zname, "areas": []})
        stake_zones = self._stake_zones(zones, stakes, issues)
        if self.mode == "derived":
            await self._derive_areas(zones, stakes, stake_zones)
        for z in zones:                                                    # attach stakes; fill ward lists from them
            keys = next((v for k, v in m.zone_stakes.items() if norm(k) in (norm(z["name"]), norm(z["id"]))), [])
            z["stakeIds"] = [k["id"] for k in stakes if any(norm(x) in (norm(k["name"]), norm(k["unitNumber"])) for x in keys)]
            wards = sorted({w for k in stakes if k["id"] in z["stakeIds"] for w in k["wards"]}, key=str.lower)
            for a in z["areas"]:
                if wards and (not a["wards"] or a["wards"] == ["Unassigned"]):
                    a["wards"] = list(wards)
                elif not a["wards"]:
                    a["wards"] = ["Unassigned"]
        return {"zones": zones, "stakes": stakes, "stakeZones": stake_zones, "issues": issues}

    def _stake_zones(self, zones: list[dict], stakes: list[dict], issues: list[str]) -> dict[str, str]:
        out: dict[str, str] = {}
        for zkey, skeys in self.mapping.zone_stakes.items():
            zone = _zone_by_key(zones, zkey)
            if not zone:
                issues.append(f'[zone_stakes] zone "{zkey}" is not a known zone'); continue
            for sk in skeys:
                stake = find_stake({"stakes": stakes}, sk)
                if stakes and not stake:
                    issues.append(f'[zone_stakes] "{zkey}": stake "{sk}" was not found in the stakes list')
                for k in {norm(sk)} | ({norm(stake["name"]), norm(stake["unitNumber"])} if stake else set()):
                    if k and out.setdefault(k, zone["id"]) != zone["id"]:
                        issues.append(f'stake "{sk}" is listed under more than one zone; entries go to "{_zone_by_key(zones, out[k])["name"]}"')
        return out

    async def _derive_areas(self, zones: list[dict], stakes: list[dict], stake_zones: dict[str, str]) -> None:
        st = {"zones": zones, "stakes": stakes, "stakeZones": stake_zones}
        from .forms import zone_for
        for r in await self.source.recent(120, 2000):
            p = parse(r["payload"], self.mapping)
            if self.mapping.report_by == "stake":
                zone = zone_for(st, p, self.mapping)
            else:
                zone = _zone_by_key(zones, p["zoneName"]) if p["zoneName"] else None
                if not zone and p["zoneName"]:
                    zone = {"id": slug(p["zoneName"]), "name": p["zoneName"], "areas": []}; zones.append(zone)
            if zone and p["area"] and not any(norm(a["name"]) == norm(p["area"]) for a in zone["areas"]):
                zone["areas"].append({"name": p["area"], "wards": ["Unassigned"]})
        for z in zones:
            z["areas"].sort(key=lambda a: a["name"].lower())
