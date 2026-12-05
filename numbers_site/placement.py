"""Where an entry belongs NOW, given where it was last known to be.

An entry remembers the node ids of its area and ward (its "placement"). Whenever it is shown, those ids are looked up in the current
organisation graph, so the entry's whole history follows the structure:
  ward renamed                -> shows the new name
  ward moved to another area  -> moves with it (all of its past entries too)
  area moved to another zone  -> moves with it (all of its past entries too)
  ward / area removed         -> keeps the last known name (and zone), so the history stays readable
Entries without ids (names the database never knew) stay where their names put them."""
from __future__ import annotations

from .forms import _index, norm

KEYS = ("zoneId", "zoneName", "areaId", "area", "wardId", "ward", "stake")


def _s(v) -> str:
    return str(v if v is not None else "").strip()


def placement_of(e: dict) -> dict:
    return {k: _s(e.get(k)) for k in KEYS}


def follow(src: dict, structure: dict) -> dict:
    """The placement of `src` (an entry, or its stored placement) in the current structure."""
    ix = _index(structure)
    area_id, ward_id, zone_id = _s(src.get("areaId")), _s(src.get("wardId")), _s(src.get("zoneId"))
    ward_now = ix["wardNameById"].get(ward_id) if ward_id else None
    old = ix["areaById"].get(area_id) if area_id else None                      # (zone, area) the entry was in, if that area still exists
    zone = area = None
    if ward_now:
        cands = ix["wardAreasById"].get(ward_id, [])
        if old and ward_id in [str(w) for w in old[1].get("wardIds") or []]:
            zone, area = old                                                      # still covered by the same area
        elif cands:                                                               # the ward moved: follow it (prefer the same zone if several)
            zone, area = next((c for c in cands if old and c[0]["id"] == old[0]["id"]), None) or \
                         next((c for c in cands if c[0]["id"] == zone_id), None) or cands[0]
        elif old:
            zone, area = old
    elif old:
        zone, area = old                                                          # ward removed (or unknown): stay with the area
    out = placement_of(src)
    if area:
        out.update(zoneId=_s(zone["id"]), zoneName=zone["name"], areaId=_s(area.get("id")), area=area["name"])
    elif zone_id in ix["zoneById"]:
        out["zoneName"] = ix["zoneById"][zone_id]["name"]                         # the area is gone: keep it by its last name, in its zone
    if ward_now:
        out.update(ward=ward_now, stake=ix["stakeOf"].get(norm(ward_now), out["stake"]))
    return out
