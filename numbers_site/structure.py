"""Zones, areas, wards and stakes.
  org    (default with DATA_SOURCE=postgres) read from the organisation graph (public.org_node / public.org_edge), see graph.py
  file   a private JSON file (STRUCTURE_FILE), for development without the database
  fake   demo data
Whatever the source, the shape is {"zones": [{id, name, areas: [{name, wards: [...]}]}], "stakes": [{id, name, wards}], "issues": [...]}.
Which zone an entry belongs to is not stored anywhere: it follows from the ward/area the form names (forms.locate)."""
from __future__ import annotations

import json
import re
import time

from .config import SHARED, Settings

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


class StructureProvider:
    def __init__(self, s: Settings, graph=None):
        self.s, self.graph = s, graph
        self.mode = s.structure_source or ("file" if s.structure_file else "fake" if s.data_source == "fake" else "org")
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
        if self.mode == "org":
            return await self.graph.structure()
        if self.mode == "file":
            return normalize(json.loads(self.s.structure_path.read_text()))
        return normalize(json.loads((SHARED / "demo_structure.json").read_text()))
