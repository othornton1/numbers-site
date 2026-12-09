"""A major restructuring: wards and areas get renamed, moved between areas/zones, removed and created while entries exist.
The organisation graph is simulated in memory (the same build_structure the database path uses)."""
import json

from fastapi.testclient import TestClient

from numbers_site.config import SHARED
from numbers_site.graph import build_structure
from numbers_site.main import create_app
from numbers_site.util import add_days, today_local, week_start
from numbers_site.forms import METRICS
from numbers_site.validation import breakdown, same_place
from .helpers import login, settings

TZ = "America/Los_Angeles"
WEEK = week_start(today_local(TZ)); Q = f"from={WEEK}&to={add_days(WEEK, 6)}"


class Graph:
    """The demo structure as org_node/org_edge rows, with helpers that restructure it the way the real database would."""
    def __init__(self):
        demo = json.loads((SHARED / "demo_structure.json").read_text())
        self.nodes, self.edges, self.ids, self._n, self._pos = [], [], {}, 1000, {}
        mission = self.node("Mission", "MISSION")
        for z in demo["zones"]:
            zid = self.node(z["name"], "ZONE"); self.edge(mission, zid)
            for a in z["areas"]:
                aid = self.node(a["name"], "AREA", True); self.edge(zid, aid)
                for w in a["wards"]:
                    self.edge(aid, self.ids.get(w) or self.node(w, "UNIT"))
        for k in demo["stakes"]:
            kid = self.node(k["name"], "UNIT")
            for w in k["wards"]: self.edge(kid, self.ids[w])

    def node(self, name, typ, has_units=None):
        self._n += 1; self.ids[name] = self._n; self.nodes.append([self._n, name, typ, has_units]); return self._n

    def edge(self, parent, child):
        self._pos[parent] = self._pos.get(parent, -1) + 1; self.edges.append([parent, child, self._pos[parent]])

    def rename(self, old, new):
        n = next(n for n in self.nodes if n[1] == old); n[1] = new; self.ids[new] = self.ids.pop(old)

    def move_area(self, area, zone):
        e = next(e for e in self.edges if e[1] == self.ids[area] and self._type(e[0]) == "ZONE"); e[0] = self.ids[zone]

    def remove(self, name):
        i = self.ids.pop(name); self.nodes = [n for n in self.nodes if n[0] != i]; self.edges = [e for e in self.edges if i not in e[:2]]

    def add_ward(self, name, area, stake=None):
        w = self.node(name, "UNIT"); self.edge(self.ids[area], w)
        if stake: self.edge(self.ids[stake], w)

    def _type(self, i): return next(n[2] for n in self.nodes if n[0] == i)
    async def structure(self): return build_structure(self.nodes, self.edges)


class Site:
    def __init__(self, prepare=None, **kw):
        self.g = Graph()
        if prepare: prepare(self.g)                  # a change that happened before the app first saw the graph
        self.app = create_app(settings(**kw))
        self.app.state.structure.mode, self.app.state.structure.graph = "org", self.g
        self.c = TestClient(self.app, base_url="http://testserver")

    def __enter__(self):
        self.c.__enter__(); login(self.c, "master@example.invalid"); return self

    def __exit__(self, *a): self.c.__exit__(*a)

    def changed(self):                      # the app re-reads the graph every few minutes; tests do not wait
        self.app.state.structure.refresh()

    def zone(self, name): return str(self.g.ids[name])
    def entries(self, zone, frm=None, to=None):
        return self.c.get(f"/api/zones/{self.zone(zone)}/entries?from={frm or WEEK}&to={to or add_days(WEEK, 6)}").json()
    def history(self, zone): return self.entries(zone, add_days(WEEK, -42), add_days(WEEK, 6))     # this week + the seeded earlier weeks
    def find(self, zone, area, ward): return next((e for e in self.entries(zone) if e["area"] == area and e["ward"] == ward), None)
    def structure(self): return self.c.get("/api/structure").json()


def submit_one(site, zone, entry):
    """Fill in the monthly numbers the way the portal does, then submit just this entry."""
    hist = [x for x in site.c.get(f"/api/zones/{site.zone(zone)}/entries?from={add_days(WEEK, -91)}&to={add_days(WEEK, -1)}").json() if x["status"] == "submitted"]
    metrics = json.loads(json.dumps(entry["metrics"]))
    for m in METRICS:
        b = breakdown(entry, hist, m["key"]); metrics[m["key"]]["ma"], metrics[m["key"]]["ma"] = str(b["ma"])
    r = site.c.put(f"/api/entries/{entry['id']}", json={**{k: entry[k] for k in ("area", "ward", "date", "notes")}, "metrics": metrics}); assert r.status_code == 200, r.text
    r = site.c.post(f"/api/zones/{site.zone(zone)}/weeks/{WEEK}/submit", json={"ids": [entry["id"]]})
    assert r.status_code == 200, r.text


def places(entries, ward): return {(e["zoneName"], e["area"], e["ward"]) for e in entries if e["ward"] == ward}


def test_a_renamed_ward_keeps_its_whole_history_under_the_new_name():
    with Site() as s:
        before = [e for e in s.history("Demo Zone A") if e["ward"] == "Demo Ward 2"]
        assert len(before) >= 6 and {e["status"] for e in before} == {"submitted", "pending"}      # earlier weeks submitted, this week pending
        s.g.rename("Demo Ward 2", "Ward Two (new name)"); s.changed()
        after = [e for e in s.history("Demo Zone A") if e["ward"] == "Ward Two (new name)"]
        assert {e["id"] for e in after} == {e["id"] for e in before}                             # every past entry came along...
        assert not [e for e in s.history("Demo Zone A") if e["ward"] == "Demo Ward 2"]           # ...and none is left under the old name
        assert {e["wardId"] for e in after} == {str(s.g.ids["Ward Two (new name)"])}
        u = s.c.get("/api/debug/unmatched").json(); assert "Demo Ward 2" not in u["unknownWards"] and not [x for x in u["unplaced"] if x["ward"] != "Demo Ward Nowhere"]


def test_a_ward_that_moves_to_another_area_takes_its_history_with_it():
    with Site() as s:
        assert places(s.history("Demo Zone B"), "Demo Ward 9") == {("Demo Zone B", "Demo Area B1", "Demo Ward 9")}
        s.g.edges = [e for e in s.g.edges if not (e[1] == s.g.ids["Demo Ward 9"] and e[0] == s.g.ids["Demo Area B1"])]
        s.g.edge(s.g.ids["Demo Area A1"], s.g.ids["Demo Ward 9"]); s.changed()
        assert places(s.history("Demo Zone A"), "Demo Ward 9") == {("Demo Zone A", "Demo Area A1", "Demo Ward 9")}        # all of it, submitted weeks included
        assert not places(s.history("Demo Zone B"), "Demo Ward 9")
        assert any(e["status"] == "submitted" for e in s.history("Demo Zone A") if e["ward"] == "Demo Ward 9")


def test_an_area_that_moves_to_another_zone_takes_its_history_with_it():
    with Site() as s:
        old = [e for e in s.history("Demo Zone A") if e["area"] == "Demo Area A2"]
        assert old and any(e["status"] == "submitted" for e in old)
        s.g.move_area("Demo Area A2", "Demo Zone B"); s.changed()
        moved = [e for e in s.history("Demo Zone B") if e["area"] == "Demo Area A2"]
        assert {e["id"] for e in moved} == {e["id"] for e in old} and {e["zoneName"] for e in moved} == {"Demo Zone B"}
        assert not [e for e in s.history("Demo Zone A") if e["area"] == "Demo Area A2"]
        assert any(e["status"] == "submitted" for e in moved)                                    # submitted weeks stay submitted, in the new zone


def test_removed_wards_and_areas_stay_in_the_history_under_their_old_names():
    with Site() as s:
        s.g.remove("Demo Ward 2"); s.changed()                                                   # the ward is gone from the database
        kept = [e for e in s.history("Demo Zone A") if e["ward"] == "Demo Ward 2"]
        assert len(kept) >= 6 and {e["area"] for e in kept} == {"Demo Area A2"}                  # still with its area, still named as before
        assert "Demo Ward 2" not in {w for z in s.structure()["zones"] for a in z["areas"] for w in a["wards"]}
        s.g.remove("Demo Area A2"); s.changed()                                                  # now the area goes too
        gone = [e for e in s.history("Demo Zone A") if e["area"] == "Demo Area A2"]
        assert {e["id"] for e in kept} <= {e["id"] for e in gone}                                # still listed in its zone under the old area name
        assert {e["ward"] for e in gone} >= {"Demo Ward 2"}


def test_entries_nobody_has_seen_yet_are_recorded_before_the_structure_changes():
    with Site() as s:
        src = s.app.state.source
        new = json.loads(json.dumps(src.rows[-1]["payload"])); new["response_id"] = "late-1"; late_row_id = "90001"
        for a in new["answers"].values():
            if a["title"] == "Pick your Ward / Branch": a["value"] = "Demo Ward 1"
            if a["title"] == "Pick your current Teaching Area": a["value"] = "Demo Area A1"
        src.rows.append({"payload": new, "submittedAt": src.rows[-1]["submittedAt"], "id": late_row_id, "status": "received"})
        s.g.rename("Demo Ward 1", "Ward One (new)"); s.changed()                                 # the entry arrived, nobody opened it, then the rename
        e = next(x for x in s.entries("Demo Zone A") if x["id"] == late_row_id)
        assert e["ward"] == "Ward One (new)" and e["zoneName"] == "Demo Zone A"


def test_names_the_app_never_saw_need_an_alias(tmp_path):
    rename = lambda g: g.rename("Demo Ward 2", "Ward Two (new name)")                            # happened before the app ever started
    with Site(prepare=rename) as s:
        u = s.c.get("/api/debug/unmatched").json()
        assert u["unknownWards"].get("Demo Ward 2", 0) > 0                                        # told exactly which old name needs an alias
        assert s.find("Demo Zone A", "Demo Area A2", "Demo Ward 2")                               # still with its area (the area decides), just flagged
    alias = tmp_path / "aliases.toml"; alias.write_text('[wards]\n"Demo Ward 2" = "Ward Two (new name)"\n')
    with Site(prepare=rename, aliases_file=str(alias)) as s:
        assert s.find("Demo Zone A", "Demo Area A2", "Ward Two (new name)")
        assert "Demo Ward 2" not in s.c.get("/api/debug/unmatched").json()["unknownWards"]


def test_alias_typos_are_reported(tmp_path):
    alias = tmp_path / "aliases.toml"; alias.write_text('[areas]\n"Old Area" = "No Such Area"\n')
    with Site(aliases_file=str(alias)) as s:
        assert any("No Such Area" in i for i in s.c.get("/api/debug/unmatched").json()["structureIssues"])


def test_edits_in_progress_follow_renames_and_moves():
    with Site() as s:
        e = s.find("Demo Zone A", "Demo Area A1", "Demo Ward 1")
        body = {k: e[k] for k in ("area", "ward", "date", "notes", "metrics")}
        r = s.c.put(f"/api/entries/{e['id']}", json=body); assert r.status_code == 200 and r.json()["wardId"] == str(s.g.ids["Demo Ward 1"])
        s.g.rename("Demo Ward 1", "Ward One Renamed"); s.g.move_area("Demo Area A1", "Demo Zone B"); s.changed()
        again = next(x for x in s.entries("Demo Zone B") if x["id"] == e["id"])
        assert again["ward"] == "Ward One Renamed" and again["zoneName"] == "Demo Zone B" and again["edited"]


def test_manual_entries_follow_too():
    with Site() as s:
        zone = s.zone("Demo Zone A")
        r = s.c.post(f"/api/zones/{zone}/entries", json={"area": "Demo Area A1", "ward": "Demo Ward 1", "date": WEEK, "notes": ""}); assert r.status_code == 200, r.text
        mid = r.json()["id"]
        s.g.move_area("Demo Area A1", "Demo Zone B"); s.g.rename("Demo Ward 1", "Ward One Renamed"); s.changed()
        e = next(x for x in s.entries("Demo Zone B") if x["id"] == mid)
        assert (e["zoneName"], e["area"], e["ward"]) == ("Demo Zone B", "Demo Area A1", "Ward One Renamed")
        assert not any(x["id"] == mid for x in s.entries("Demo Zone A"))


def test_creating_wards_and_areas():
    with Site() as s:
        s.g.add_ward("Brand New Ward", "Demo Area A1", "Demo Stake 1"); s.changed()
        a1 = next(a for z in s.structure()["zones"] for a in z["areas"] if a["name"] == "Demo Area A1")
        assert "Brand New Ward" in a1["wards"]
        k = next(k for k in s.structure()["stakes"] if k["name"] == "Demo Stake 1"); assert "Brand New Ward" in k["wards"]


def test_a_broken_or_empty_reload_keeps_the_last_good_structure():
    with Site() as s:
        first = s.structure(); st = s.app.state.structure
        s.g.nodes, s.g.edges = [], []
        st._at = 0                                                                              # the cache expires, the database returns nothing
        assert s.structure() == first                                                           # everyone keeps working on the previous structure


def test_history_matches_by_id_so_renames_and_moves_keep_one_series():
    row = lambda **k: {"area": "A", "ward": "W", "areaId": "1", "wardId": "2", **k}
    assert same_place(row(), row(ward="W renamed"))                       # same ids, new ward name: same series
    assert not same_place(row(), row(areaId="9", area="B"))               # a different area: a different team
    assert same_place({"area": "A", "ward": "W"}, {"area": "A", "ward": "W"})        # no ids (old data): names decide
    assert not same_place({"area": "A", "ward": "W"}, {"area": "A", "ward": "W2"})
