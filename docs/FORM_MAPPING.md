# Telling the app where things are in the form

Everything about *where information comes from in the Google Form* lives in one commented file:
copy `data/form_mapping.example.toml` to `data/private/form_mapping.toml`, set `FORM_MAPPING_FILE=data/private/form_mapping.toml` in `.env`,
edit, restart. Anything you leave out keeps its default.

## What you can change
| Section | Meaning |
|---|---|
| `report_by = "zone"` or `"stake"` | **The toggle.** `zone`: the form asks for the zone. `stake`: the form asks for the stake, and the zone is worked out from `[zone_stakes]`. (`REPORT_BY` in `.env` overrides it.) |
| `[questions]` `zone`, `stake`, `area`, `ward` | The form question that holds each. `ward` is optional (otherwise the zone leader picks it). |
| `[metrics]` | The question behind each number (NPBT, PM@S, ...). Answers look like `actual/goal`, e.g. `3/6`. |
| `[zone_stakes]` | `"Zone name" = ["Stake name or unit number", ...]` |

A question is written `{ title = "..." }` (capitals/extra spaces ignored), or `{ id = "123456" }`, or several: `{ titles = ["A", "B"], ids = ["123"] }`.
Titles are safer than ids because the same question can have a different id in each zone's section of the form. If several answers match,
the last non-empty one is used.

## Stakes and wards
Stakes come from the ecclesiastical units table (`ORG_ECC_TABLE`): a unit of type `Stake` is a stake; units of type `Ward` or `Branch` whose
`parent_unit_number` equals its `unit_number` are its wards. (Types and column names are configurable in `.env`.)
`[zone_stakes]` links them to zones. Zone names must match the names in the mission directory.

* In **zone mode** it is optional, but it gives every area the wards of its zone's stakes to choose from (instead of "Unassigned"), when areas come from the submissions.
* In **stake mode** it is required: it decides which zone's leaders see an entry. A stake listed under two zones sends its entries to the first one.
* If the form also contains a stake answer, the portal shows it on the entry and narrows the ward dropdown to that stake.

## Finding the right titles (admin only, `DEBUG_ENDPOINTS=1`)
| Open | It shows |
|---|---|
| `/api/debug/form` | every question title and id found in recent submissions, how often, sample answers, which mapping entry uses it, mapping entries that match nothing (`configuredButNotFoundInForm`), and the zone/stake/area values people actually chose |
| `/api/debug/mapping` | the mapping as the app understood it, the zones and stakes it built, and problems (a stake that is not in the units table, a stake listed under two zones, ...) |
| `/api/debug/unmatched` | answers in the submissions that could not be placed: unknown zones/stakes/areas |

Typical loop: set `DEBUG_ENDPOINTS=1`, open `/api/debug/form`, copy the exact titles into the file, restart, check `/api/debug/unmatched` is empty.
