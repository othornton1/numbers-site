import json
from concurrent.futures import ProcessPoolExecutor

from numbers_site.store import Store


def _worker(args):
    path, who = args
    s = Store(path)
    for i in range(40):
        s.patch("shared", {f"{who}-{i}": i})       # read-modify-write on the same record from several processes


def test_patch_is_atomic_across_processes(tmp_path):
    path = str(tmp_path / "app.db")
    Store(path)
    with ProcessPoolExecutor(4) as ex:
        list(ex.map(_worker, [(path, w) for w in range(4)]))
    rec = Store(path).get("shared")
    assert len(rec) == 160, "no update may be lost"


def test_indexes_and_audit(tmp_path):
    s = Store(str(tmp_path / "x.db"))
    s.patch("a", {"fields": {"date": "2026-11-26"}})
    s.patch("m1", {"manual": True, "entry": {"zoneId": "z", "date": "2026-11-27"}})
    s.patch("m2", {"manual": True, "entry": {"zoneId": "other", "date": "2026-11-27"}})
    assert s.moved_ids("2026-11-23", "2026-11-29") == ["a"] and s.moved_ids("2026-12-01", "2026-12-07") == []
    assert [i for i, _ in s.manual_in("z", "2026-11-23", "2026-11-29")] == ["m1"]
    s.audit("me", "edit", id="a"); assert s.audit_log()[0]["actor"] == "me"
    assert (tmp_path / "x.db").stat().st_mode & 0o777 == 0o600
