# What the app stores, and where

**Submissions** are rows of the Google Form table (`DB_SCHEMA.DB_TABLE`); the primary key `id` (int8) identifies a submission everywhere. `processing_status` is `received` until a zone leader reports it, then `submitted`.
**Reports** are what zone leaders confirm in the portal. Outside debug everything below is in Postgres; run `python -m numbers_site.dbsetup` for the SQL (also `docs/schema.sql`, with the default names; change names with the `*_TABLE` / `APP_SCHEMA` settings).

| Table | Holds |
|---|---|
| `reports` | one row per confirmed entry: `id`, `form_submission_id` (FK; NULL for a manual entry), `area_id/name`, `district_id/name`, `zone_id/name`, `ward_id/name`, `stake_id/name`, `date`, `email`. All ids are bigint and refer to `org_node` |
| `report_values` | the numbers: `id`, `report_id` (FK, deleted with its report), `indicator`, `kind` (`actual` / `goal`), `value` (float) |
| `report_drafts` | edits to a submission and manual entries, until they are reported |
| `submission_placements` | the ward/area ids each submission belongs to, so history follows reorganisations (see RESTRUCTURING.md) |
| `audit_log` | who did what, including who confirmed each report and a copy of every report that was taken back |

## Submitting a week
For each pending entry (all in one transaction, so a week is reported completely or not at all): insert the `reports` row, insert its `report_values` rows, set the submission's `processing_status` from `received` to `submitted` (refused, with nothing written, if it is no longer `received`), write the audit line. A manual entry has no submission, so its report has `form_submission_id` NULL and the draft is removed.

* **Indicators** are named like the form questions: `NPBT Weekly`, `NPBT Monthly`, `PMAS ...`, `RCAS ...`, `MPL ...`, `On-date ...`, `B+C ...`; each has an `actual` and a `goal` row. Blank values get no row.
* **`email`** is the address the form was submitted from; for a manual entry it is the zone leader who made it.
* **Unlock** takes a report back: the report and its values are deleted, the submission goes back to `received`, and the audit log keeps a copy. A manual entry becomes a draft again.
* Reports keep the ids and names as reported. In the portal their area, ward and zone are looked up by id in the current structure, so reorganisations move history; if an area or ward is removed the stored name is shown.

## SQLite
Outside debug nothing is written to SQLite. In debug (`DEBUG=1`, no `STORE_BACKEND=postgres`) the local file `STORE_PATH` stands in for drafts, placements, the audit log and "submitted" state, so you can run without write access to a database. Its uses, all replaced by the tables above: edits and manual entries and deletions (`report_drafts`), "submitted" state and who submitted (`reports` + `audit_log`), the placement ledger (`submission_placements`), the audit log (`audit_log`), and counting records to seed fake history in demo mode.
