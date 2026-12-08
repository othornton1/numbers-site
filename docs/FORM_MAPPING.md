# Telling the app where things are in the form

The built-in defaults match the current weekly form (`form_type` = `weekly_numbers`), so no file is needed unless a question is renamed.
To change something, copy `data/form_mapping.example.toml` to `data/private/form_mapping.toml`, set `FORM_MAPPING_FILE=...` in `.env`, edit, restart.
Questions are always found by **title** (capitals and extra spaces ignored), never by id.

## What the form sends
```
{ "email": "<who submitted>", "form_type": "weekly_numbers", "response_id": "...", "submitted_at": "...",
  "answers": { "<id>": { "title": "NPBT Weekly", "value": "3/6" }, ... } }
```
| Title (default) | Used for |
|---|---|
| `Pick your current Teaching Area` | the area |
| `Pick your Ward / Branch` | the ward. **Only present when the area covers several wards**; otherwise the portal assumes the area's only ward |
| `Which stake?` | when the ward is missing and the area has several, the stake picks the ward |
| `NPBT Weekly` / `NPBT Monthly`, `PMAS ...` (PM@S), `RCAS ...` (RC@S), `MPL ...` (MPLs), `On-date ...` (OD), `B+C ...` (B/C) | the weekly and monthly numbers, each answered as `actual/goal` |
| top-level `email` | the address the form was submitted from (shown in the portal, checked against the area, see below) |
| everything else (`Service Hours`, `Lessons`, `MPL in person or over video-call`, `Do you have friend baptismal updates this week?`) | not used |

The monthly numbers come from the form. The portal recalculates the monthly **actual** (earlier submitted weeks of the month + this week; a snapshot metric equals this week) and flags a difference. The monthly **goal** is never calculated from the weekly goals: it is whatever the area reported (only checked to be at least the weekly goal).

## Which submissions are read
`WEEKLY_FORM_TYPE` (default `weekly_numbers`) is matched against the payload's `form_type`; `WEEKLY_FORM_ID` is an optional extra filter on `form_id`.

## How an entry finds its zone
1. The **area** is named and known: that area, and its zone.
2. Otherwise the **ward** is known and exactly one area covers it: that area.
3. The ward is covered by several areas: the zone is known only if they are all in one zone; the area stays blank until the zone leader picks it.
4. Otherwise the optional `zone` question, if the form has one.

If the **ward** is missing: the area's only ward is used; if the area has several, the stake answer narrows them; if that still leaves more than one, the ward is left blank for the zone leader to choose.
Names are compared ignoring capitals and extra spaces. Ward and area names must be unique in the database (`/api/debug/mapping` lists duplicates).

## The mapping file
| Section | Meaning |
|---|---|
| `[questions]` `area`, `ward`, `stake`, `zone` | the question for each |
| `[metrics]` `KEY = { weekly = "...", monthly = "..." }` | the two questions behind a number. A plain `KEY = "title"` sets only the weekly one |

A question is written `"Title"`, `{ title = "..." }`, `{ id = "123456" }`, or several: `{ titles = ["A", "B"], ids = ["123"] }`. If several answers match, the last non-empty one is used.
Old settings (`report_by`, `[zone_stakes]`) are ignored with a note in `/api/debug/mapping`: delete them.

## Who submitted it
The portal shows the submitting address on each entry and compares it with `mission_organization.mission_units.email` (the area's own address) and with `mission_organization.missionaries.email_address` for the missionaries whose `area_id` is that area. A different address is flagged as a warning (it never blocks submitting); if nothing is on file for the area, or the area is unknown, the portal says it cannot compare. The tables and columns are settings (`ORG_*` in `.env.example`); if they cannot be read the check quietly shows "nothing to compare".

## Finding the right titles (admin only, `DEBUG_ENDPOINTS=1`)
| Open | It shows |
|---|---|
| `/api/debug/form` | every question title found in recent submissions, how often, sample answers, which mapping entry uses it, mapping entries that match nothing (`configuredButNotFoundInForm`), and the ward/area/stake values people chose |
| `/api/debug/mapping` | the mapping as understood, warnings about old settings, the zones and stakes read from the database, and data problems |
| `/api/debug/unmatched` | submissions that could not be placed: `unknownWards`, `unknownAreas`, `wardNotInArea`, `ambiguousWardNoArea`, `noZone`, `unplaced` |
