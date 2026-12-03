"""Zones/areas/wards (+ stakes). Real data: a private JSON file named in .env. "derived": built from the submissions
(placeholder ward, debug aid). "fake": the demo structure."""
from __future__ import annotations

import json
import re

from .config import SHARED, Settings
from .forms import parse
from .sources import Source


def slug(s: str) -> str:
    return re.sub(r"(^-|-$)", "", re.sub(r"[^a-z0-9]+", "-", str(s).lower())) or "x"


def normalize(raw: dict) -> dict:
    if not isinstance(raw, dict) or not isinstance(raw.get("zones"), list):
        raise ValueError('Structure file must look like {"zones":[{"id","name","areas":[{"name","wards":[...]}]}],"stakes":[{"id","name","wards":[...]}]}')
    return {
        "zones": [{"id": z.get("id") or slug(z["name"]), "name": str(z["name"]),
                   "areas": [{"name": str(a["name"]), "wards": [str(w) for w in a.get("wards", [])]} for a in z.get("areas", [])]} for z in raw["zones"]],
        "stakes": [{"id": k.get("id") or slug(k["name"]), "name": str(k["name"]), "wards": [str(w) for w in k.get("wards", [])]} for k in raw.get("stakes", [])],
    }


class StructureProvider:
    def __init__(self, s: Settings, source: Source):
        self.s, self.source = s, source
        self.mode = s.structure_source or ("file" if s.structure_file else "fake" if s.data_source == "fake" else "derived")
        self._cache = None
        self._stamp = None

    async def get(self) -> dict:
        import time
        if self.mode == "fake":
            if not self._cache: self._cache = normalize(json.loads((SHARED / "demo_structure.json").read_text()))
            return self._cache
        if self.mode == "file":
            path = self.s.structure_path
            mtime = path.stat().st_mtime        # reloaded automatically when the file changes
            if self._cache is None or mtime != self._stamp:
                self._cache, self._stamp = normalize(json.loads(path.read_text())), mtime
            return self._cache
        if self._cache is None or time.time() - self._stamp > 300:
            zones: dict[str, set] = {}
            for r in await self.source.recent(120, 2000):
                p = parse(r["payload"])
                if p["zoneName"]:
                    zones.setdefault(p["zoneName"], set())
                    if p["area"]: zones[p["zoneName"]].add(p["area"])
            self._cache = {"zones": [{"id": slug(n), "name": n, "areas": [{"name": a, "wards": ["Unassigned"]} for a in sorted(areas)]}
                                     for n, areas in zones.items()], "stakes": []}
            self._stamp = time.time()
        return self._cache
