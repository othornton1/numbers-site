# Telling the app where things are in the form

Everything about *which Google Form question holds what* lives in one commented file: copy `data/form_mapping.example.toml` to
`data/private/form_mapping.toml`, set `FORM_MAPPING_FILE=data/private/form_mapping.toml` in `.env`, edit, restart. Anything you leave
out keeps its default. The file does **not** list zones, stakes or wards any more: they come from the organisation database.

## What you can change
| Section | Meaning |
|---|---|
| `[questions]` `ward` | The question whose answer is the ward or branch (its name; an id works too). |
| `[questions]` `area` | The area. Required when several areas cover the ward (the form should ask for it then); otherwise the ward is enough. |
| `[questions]` `zone` | Optional. Only used as a tie-break when the ward and area do not decide the zone. |
| `[metrics]` | The question behind each number (NPBT, PM@S, ...). Answers look like `actual/goal`, e.g. `3/6`. |

A question is written `"Title"`, `{ title = "..." }` (capitals/extra spaces ignored), `{ id = "123456" }`, or several: `{ titles = ["A", "B"], ids = ["123"] }`.
If several answers match (for example one area question per section of the form), the last non-empty one is used.

## How an entry finds its zone
1. The **area** is named and known: that area, and its zone.
2. Otherwise the **ward** is known and exactly one area covers it: that area.
3. The ward is covered by several areas: the zone is known only if they are all in one zone; the area stays blank until the zone leader picks it.
4. Otherwise the `zone` question, if the form still has one.

Names are compared ignoring capitals and extra spaces. Ward and area names must be unique in the database; `/api/debug/mapping` lists any that are not.
Areas with no assigned units (`has_units = false`) are not part of this system and never appear.

## Old settings
`report_by`, `[zone_stakes]` and `[questions].stake` from earlier versions are ignored (with a note in `/api/debug/mapping`): delete them.

## Finding the right titles (admin only, `DEBUG_ENDPOINTS=1`)
| Open | It shows |
|---|---|
| `/api/debug/form` | every question title and id found in recent submissions, how often, sample answers, which mapping entry uses it, mapping entries that match nothing (`configuredButNotFoundInForm`), and the ward/area values people actually chose |
| `/api/debug/mapping` | the mapping as understood, warnings about old settings, the zones and stakes read from the database, and data problems (duplicate names, zones without areas) |
| `/api/debug/unmatched` | submissions that could not be placed: `unknownWards`, `unknownAreas`, `wardNotInArea`, `ambiguousWardNoArea` (several areas, none named), `noZone` |

Typical loop: set `DEBUG_ENDPOINTS=1`, open `/api/debug/form`, copy the exact titles into the file, restart, check `/api/debug/unmatched` is empty.
