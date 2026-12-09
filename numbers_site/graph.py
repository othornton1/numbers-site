"""The organisation graph: public.org_node (one row per zone, district, area, stake, ward, branch...) and public.org_edge
(parent -> child, with a sort position). Read-only.

  zone      type ZONE      children: AREA (or DISTRICT, whose children are AREA)
  area      type AREA      children: UNIT = the wards/branches it covers (has_units = false: no units, not used here)
  stake     type UNIT      children: UNIT = its wards/branches.  A unit that has unit children IS a stake.
  ward      type UNIT      may sit under a stake and under one or more areas

`build_structure` is a plain function (rows in, structure out) so it is easy to test; `PgGraph` only fetches the rows.
Ids are int8 in the database and are strings everywhere in the app (JavaScript cannot hold them exactly)."""
from __future__ import annotations

import hashlib
import json

from .config import Settings

BIG = 10 ** 9


def _s(v) -> str:
    return str(v if v is not None else "").strip()


def build_structure(nodes, edges) -> dict:
    """nodes: (id, name, type, has_units) rows; edges: (parent_id, child_id, position) rows ->
    {"zones": [{id, name, areas: [{id, name, wards: [ward name]}]}], "stakes": [{id, name, unitNumber, wards}],
     "wardIds": {ward id: name}, "issues": [...]}"""
    by_id = {_s(i): {"name": _s(n), "type": _s(t).upper(), "has_units": h} for i, n, t, h in nodes}
    kids: dict[str, list[tuple]] = {}
    for parent, child, pos in edges:
        parent, child = _s(parent), _s(child)
        if parent in by_id and child in by_id:
            kids.setdefault(parent, []).append((pos if pos is not None else BIG, by_id[child]["name"].lower(), child))
    children = {p: [c for _, _, c in sorted(v)] for p, v in kids.items()}
    of_type = lambda pid, *types: [c for c in children.get(pid, []) if by_id[c]["type"] in types]
    issues: list[str] = []

    zones, seen_areas = [], {}
    for zid in (i for i, n in by_id.items() if n["type"] == "ZONE"):
        area_ids, district_of = [], {}
        for c in of_type(zid, "AREA", "DISTRICT"):               # in the zone's own order; a district contributes its areas
            if by_id[c]["type"] == "AREA":
                area_ids.append(c)
            else:
                for a_ in of_type(c, "AREA"):
                    area_ids.append(a_); district_of[a_] = c
        areas = []
        for aid in area_ids:
            a = by_id[aid]
            unit_ids = [w for w in of_type(aid, "UNIT") if by_id[w]["name"]]
            wards = [by_id[w]["name"] for w in unit_ids]
            if a["has_units"] is False or not wards or not a["name"]:
                continue                                      # areas with no assigned units do not report here
            if a["name"].lower() in seen_areas and seen_areas[a["name"].lower()] != aid:
                issues.append(f'area name "{a["name"]}" is used by more than one area (ids {seen_areas[a["name"].lower()]} and {aid})')
            seen_areas[a["name"].lower()] = aid
            d = district_of.get(aid)
            areas.append({"id": aid, "name": a["name"], "wards": wards, "wardIds": unit_ids,
                          "districtId": d or "", "districtName": by_id[d]["name"] if d else ""})
        zones.append({"id": zid, "name": by_id[zid]["name"], "areas": areas})
    zones.sort(key=lambda z: z["name"].lower())

    stakes = []
    for sid, n in by_id.items():
        if n["type"] == "UNIT" and of_type(sid, "UNIT"):
            stakes.append({"id": sid, "unitNumber": "", "name": n["name"], "wards": [by_id[w]["name"] for w in of_type(sid, "UNIT") if by_id[w]["name"]]})
    stakes.sort(key=lambda k: k["name"].lower())

    stake_ids = {k["id"] for k in stakes}
    ward_ids: dict[str, str] = {}
    by_name: dict[str, str] = {}
    for i, n in by_id.items():
        if n["type"] == "UNIT" and i not in stake_ids and n["name"]:
            ward_ids[i] = n["name"]
            if by_name.setdefault(n["name"].lower(), i) != i:
                issues.append(f'ward/branch name "{n["name"]}" is used by more than one unit (ids {by_name[n["name"].lower()]} and {i}); the form cannot tell them apart')
    for z in zones:
        if not z["areas"]:
            issues.append(f'zone "{z["name"]}" has no areas with units')
    st = {"zones": zones, "stakes": stakes, "wardIds": ward_ids, "issues": issues}
    st["fingerprint"] = fingerprint(st)
    return st


def fingerprint(st: dict) -> str:
    """Changes whenever a zone, area, stake or ward is added, removed, renamed or moved."""
    return hashlib.sha1(json.dumps([st["zones"], st["stakes"], st.get("wardIds", {})], sort_keys=True).encode()).hexdigest()


class PgGraph:
    def __init__(self, s: Settings, source):
        from psycopg import sql
        I = sql.Identifier
        self.source = source
        self.nodes_q = sql.SQL("SELECT id::text, name, type, has_units FROM {}.{}").format(I(s.org_graph_schema), I(s.org_node_table))
        self.edges_q = sql.SQL("SELECT parent_id::text, child_id::text, position FROM {}.{}").format(I(s.org_graph_schema), I(s.org_edge_table))

    async def structure(self) -> dict:
        return build_structure(await self.source.fetch(self.nodes_q, None), await self.source.fetch(self.edges_q, None))
