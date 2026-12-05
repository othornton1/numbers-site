# When the organisation changes

Zones, areas, stakes and wards are read from `org_node` / `org_edge` and cached for 5 minutes, so a change in the database shows up in the
portal within about 5 minutes.

**History follows the structure.** Every entry remembers the node ids of its area and ward (its *placement*). Whenever an entry is shown,
those ids are looked up in the current graph, so a reorganisation moves the entry's whole history, submitted weeks included:

| Change | What happens to existing entries |
|---|---|
| **New ward / area / zone** | Appears on its own. The sign-in service must hand zone leaders the new zone's node id. |
| **Ward or area renamed** | Every entry shows the new name. Monthly totals continue (history is matched by id, not by name). |
| **Ward moved to another area** | All of its entries, old and new, move to the new area. If it now belongs to several areas, the one in the same zone as before wins. |
| **Area moved to another zone** | All of its entries, old and new, move to the new zone's leader, and stay submitted. |
| **Ward removed** | Its entries stay with their area, under the ward's last known name. |
| **Area removed** | Its entries stay in their zone under the area's last known name. |
| **Zone removed** | Its entries are kept, but nobody can open them in the portal (the zone no longer exists to sign in to). |

Manual entries and entries a zone leader edited follow in the same way.

## How it is remembered
* The first time a submission is seen, or at start-up, or **just before a changed structure replaces the old one**, the app records which ward/area ids it belongs to (`placement` table in the app's own SQLite file, never in the source database). That last step is what catches submissions nobody had opened yet.
* Entries submitted under a name the app has never been able to match (for example a rename that happened before the app first started) cannot be recorded. They show up in `/api/debug/unmatched` (`unknownWards`, `unknownAreas`, `unplaced`). Put `"Old name" = "Current name"` in the aliases file (`data/aliases.example.toml`, `ALIASES_FILE=`) and they are placed correctly from then on.
* `LEDGER_DAYS` (default 400) is how far back submissions are recorded.

## Safety nets
* If the organisation tables cannot be read, or come back with no zones, the last good structure keeps being used (a warning is logged).
* An alias that points at nothing is reported in `/api/debug/mapping` (`issues`).

## Rules
* **Names must be unique** among wards and among areas (`/api/debug/mapping` lists duplicates). During a rename, do not have the old and the new unit in the database at the same time.
* **Never reuse a node id** for a different ward or area, or history will follow the id to the wrong place.
* The form is updated by its own process; this app does not need to know when it changes.

## After a big reorganisation
1. Open `/api/debug/mapping`: `issues` should be empty (duplicate names, zones without areas, aliases pointing nowhere).
2. Open `/api/debug/unmatched`: `unplaced`, `unknownWards`, `unknownAreas` show anything that still needs an alias.
