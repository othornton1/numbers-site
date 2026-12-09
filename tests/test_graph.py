"""The organisation graph (org_node / org_edge) -> portal structure."""
import asyncio

from numbers_site.graph import PgGraph, build_structure
from .helpers import settings

NODES = [(1, "Mission", "MISSION", None), (10, "Zone A", "ZONE", None), (11, "Zone B", "ZONE", None), (20, "District", "DISTRICT", None),
         (30, "Area 1", "AREA", True), (31, "Area 2", "AREA", True), (32, "Area 3", "AREA", False), (33, "Area 4", "AREA", True), (34, "Area 5", "AREA", True),
         (100, "Stake X", "UNIT", None), (101, "W1", "UNIT", None), (102, "W2", "UNIT", None), (103, "W3", "UNIT", None), (200, "Stake Y", "UNIT", None), (201, "W9", "UNIT", None),
         (590000000000000001, "Big Id Area", "AREA", True)]
EDGES = [(1, 10, 0), (1, 11, 1), (10, 20, 0), (20, 30, 0), (10, 31, 1), (10, 32, 2), (10, 590000000000000001, 3), (11, 33, 0), (11, 34, 1),
         (100, 101, 0), (100, 102, 1), (100, 103, 2), (200, 201, 0),
         (30, 102, 1), (30, 101, 0), (31, 102, 0), (33, 102, 0), (33, 103, 1), (590000000000000001, 201, 0)]


def test_structure_from_nodes_and_edges():
    st = build_structure(NODES, EDGES)
    zones = {z["name"]: z for z in st["zones"]}
    assert [a["name"] for a in zones["Zone A"]["areas"]] == ["Area 1", "Area 2", "Big Id Area"]        # a district contributes its areas, in edge order
    assert zones["Zone A"]["areas"][0] == {"id": "30", "name": "Area 1", "wards": ["W1", "W2"], "wardIds": ["101", "102"], "districtId": "20", "districtName": "District"}          # wards in edge position order
    assert [a["name"] for a in zones["Zone B"]["areas"]] == ["Area 4"]                                    # no units (has_units false / no unit children): left out
    assert zones["Zone A"]["areas"][2]["id"] == "590000000000000001"                                      # int8 ids are strings
    assert [(k["name"], k["wards"]) for k in st["stakes"]] == [("Stake X", ["W1", "W2", "W3"]), ("Stake Y", ["W9"])]
    assert st["wardIds"] == {"101": "W1", "102": "W2", "103": "W3", "201": "W9"} and st["issues"] == []


def test_problems_are_reported():
    nodes = NODES + [(300, "W1", "UNIT", None), (301, "Area 1", "AREA", True), (12, "Empty Zone", "ZONE", None)]
    edges = EDGES + [(10, 301, 9), (301, 300, 0)]
    issues = " | ".join(build_structure(nodes, edges)["issues"])
    assert 'ward/branch name "W1"' in issues and 'area name "Area 1"' in issues and 'zone "Empty Zone" has no areas' in issues


def test_pg_graph_asks_for_the_right_tables():
    class Src:
        def __init__(self): self.sql = []
        async def fetch(self, q, params=None):
            self.sql.append(q.as_string(None) if hasattr(q, "as_string") else str(q))
            return NODES if len(self.sql) == 1 else EDGES
    src = Src(); g = PgGraph(settings(org_graph_schema="public"), src)
    st = asyncio.run(g.structure())
    assert len(st["zones"]) == 2 and "org_node" in src.sql[0] and "org_edge" in src.sql[1]
