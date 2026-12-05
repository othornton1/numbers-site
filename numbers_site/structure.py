"""Zones, areas, wards and stakes.
  org    (default with DATA_SOURCE=postgres) read from the organisation graph (public.org_node / public.org_edge), see graph.py
  file   a private JSON file (STRUCTURE_FILE), for development without the database
  fake   demo data
Whatever the source, the shape is {"zones": [{id, name, areas: [{name, wards: [...]}]}], "stakes": [{id, name, wards}], "issues": [...]}.
Which zone an entry belongs to is not stored anywhere: it follows from the ward/area the form names (forms.locate)."""
from __future__ import annotations

import json
import logging
import re
import time
import tomllib

from .config import SHARED, Settings
from .errors import ServiceError

log = logging.getLogger("numbers.structure")

TTL = 300


def slug(s: str) -> str:
    return re.sub(r"(^-|-$)", "", re.sub(r"[^a-z0-9]+", "-", str(s).lower())) or "x"


def normalize(raw: dict) -> dict:
    if not isinstance(raw, dict) or not isinstance(raw.get("zones"), list):
        raise ValueError('Structure file must look like {"zones":[{"id","name","areas":[{"name","wards":[...]}]}],"stakes":[{"id","name","wards":[...]}]}')
    return {
        "zones": [{"id": str(z.get("id") or slug(z["name"])), "name": str(z["name"]),
                   "areas": [{"name": str(a["name"]), "wards": [str(w) for w in a.get("wards", [])], **({"id": str(a["id"])} if a.get("id") else {})}
                             for a in z.get("areas", [])]} for z in raw["zones"]],
        "stakes": [{"id": str(k.get("id") or slug(k["name"])), "unitNumber": str(k.get("unitNumber", "")), "name": str(k["name"]),
                    "wards": [str(w) for w in k.get("wards", [])]} for k in raw.get("stakes", [])],
        "issues": [],
    }


def load_aliases(path) -> dict:
    """Optional file of renames: [wards] "Old name" = "Current name"   [areas] likewise. A current name may also be a node id."""
    if not path:
        return {"wards": {}, "areas": {}}
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ServiceError(500, f"ALIASES_FILE not found: {path}")
    except tomllib.TOMLDecodeError as e:
        raise ServiceError(500, f"{path}: not valid TOML: {e}")
    bad = set(raw) - {"wards", "areas"}
    if bad:
        raise ServiceError(500, f"{path}: unknown section(s) {sorted(bad)}; allowed: [wards], [areas]")
    return {k: {str(o): str(n) for o, n in (raw.get(k) or {}).items()} for k in ("wards", "areas")}


def check_aliases(structure: dict) -> None:
    """Add a line to structure["issues"] for every alias whose target does not exist (so a typo is visible, not silent)."""
    from .forms import norm
    names = {"wards": {norm(w) for z in structure["zones"] for a in z["areas"] for w in a["wards"]} | {norm(i) for i in structure.get("wardIds", {})},
             "areas": {norm(a["name"]) for z in structure["zones"] for a in z["areas"]} | {norm(a.get("id")) for z in structure["zones"] for a in z["areas"] if a.get("id")}}
    for kind, pairs in structure["aliases"].items():
        for old, new in pairs.items():
            if norm(new) not in names[kind]:
                structure["issues"].append(f'alias [{kind}] "{old}" -> "{new}": no current {kind[:-1]} has that name or id')


class StructureProvider:
    def __init__(self, s: Settings, graph=None):
        self.s, self.graph = s, graph
        self.mode = s.structure_source or ("file" if s.structure_file else "fake" if s.data_source == "fake" else "org")
        self._cache, self._at, self._mtime = None, 0.0, None
        self.before_swap = None            # async callable(old_structure): runs just before a changed structure replaces the old one

    async def get(self) -> dict:
        mtime = self.s.structure_path.stat().st_mtime if self.mode == "file" else None
        if self._cache is not None and time.time() - self._at < TTL and mtime == self._mtime:
            return self._cache
        try:
            fresh = await self._build()
        except Exception as e:
            if self._cache is None:
                raise
            # a restructuring or a database hiccup must not lock everyone out: keep serving the last good structure and retry soon
            log.warning("could not reload the structure (%s); continuing with the previous one", e)
            self._at = time.time() - TTL + 30
            return self._cache
        if self._cache is not None and self.before_swap and fresh.get("fingerprint") != self._cache.get("fingerprint"):
            try:
                await self.before_swap(self._cache)       # let entries record where they are in the OLD structure before it goes away
            except Exception:
                log.exception("recording placements before a structure change failed")
        self._cache, self._at, self._mtime = fresh, time.time(), mtime
        return self._cache

    def refresh(self) -> None:
        self._at = 0.0                     # re-read at the next use, but keep serving the current structure if that fails

    async def _build(self) -> dict:
        if self.mode == "org":
            st = await self.graph.structure()
            if not st["zones"]:
                raise ServiceError(503, "The organisation tables returned no zones; not replacing the working structure with an empty one.")
        elif self.mode == "file":
            st = normalize(json.loads(self.s.structure_path.read_text()))
        else:
            st = normalize(json.loads((SHARED / "demo_structure.json").read_text()))
        if "fingerprint" not in st:
            from .graph import fingerprint
            st["fingerprint"] = fingerprint(st)
        st["aliases"] = load_aliases(self.s.aliases_path)
        check_aliases(st)
        return st
