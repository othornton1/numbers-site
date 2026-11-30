# API contract expected by the frontend (`mode: 'http'`)

All endpoints are JSON, cookie-session authenticated (`credentials: include`). 401 -> frontend redirects to `/auth/login?next=...`.
Every endpoint must check the session user is a zone leader **for that zone** (zone from the entry, not from the request body).

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/session` | `{email, name, zones:[zoneId]}` or 401 |
| GET | `/api/structure` | `{zones:[{id,name,areas:[{name,wards:[]}]}], stakes:[{id,name,wards:[]}]}` filtered to what the user may see |
| GET | `/api/zones/:zone/entries?from=YYYY-MM-DD&to=YYYY-MM-DD` | entries with `date` in range (portal asks for the week, plus the month-to-date before it as history) |
| POST | `/api/zones/:zone/entries` | create manual entry |
| PUT | `/api/entries/:id` | save edits (reject if `status==='submitted'`) |
| DELETE | `/api/entries/:id` | delete (reject if submitted); keep an audit row |
| POST | `/api/zones/:zone/weeks/:weekStart/submit` | body `{ids:[]}`; server re-validates, copies to final tables, marks submitted |
| POST | `/api/zones/:zone/weeks/:weekStart/unlock` | body `{reason}`; audit-logged |

## Entry shape
```json
{ "id":"...", "zoneId":"elk-grove", "area":"Elk Grove 2", "ward":"Elk Grove 3rd Ward", "date":"2026-11-26",
  "source":"form|manual", "responseId":"...", "status":"pending|submitted", "notes":"",
  "submittedBy":null, "submittedAt":null,
  "metrics": { "NPBT": {"wa":"6","wg":"6","ma":"21","mg":"24"}, "PM@S": {...}, "RC@S": {...}, "MPLs": {...}, "OD": {...}, "B/C": {...} } }
```
Values are strings in the UI (so half-typed input is representable); the server should parse to integers.
`wa/wg` = weekly actual/goal, `ma/mg` = monthly actual/goal.

`OD` is a snapshot metric: its monthly values equal the latest weekly value, never a sum. The server must apply the same rule (see `snapshot` in `public/js/config.js` and `breakdown()` in `public/js/validation.js`).
