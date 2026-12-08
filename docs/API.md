# API

JSON over HTTP (FastAPI; interactive docs at `/api/docs` when `DEBUG=1`). Debug auth: `/api/auth/login` sets a signed session cookie
(`numbers_session`). Routes other than config/auth/health/ready return 401 without it. The user must be a zone leader of the zone they touch, or 403.
Writes are rejected (403) when the `Origin` header is not the site itself (CSRF). Errors are `{"error": "...", "details": [...]}`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health`, `/api/ready`, `/api/config` | liveness; database check (503 if down); site text, data source, auth mode, time zone, metric definitions |
| GET | `/api/auth/users` | template logins (debug auth only) |
| POST | `/api/auth/login` `{email}` / `/api/auth/logout` | set / clear the cookie |
| GET | `/api/session` | `{email,name,master,zones:[zoneId]}` |
| GET | `/api/structure` | zones (and stakes) the user may see |
| GET | `/api/zones/:zone/entries?from=YYYY-MM-DD&to=YYYY-MM-DD` | entries whose date is in range |
| POST | `/api/zones/:zone/entries` | create a manual entry |
| PUT | `/api/entries/:id` | save edits (409 if submitted) |
| DELETE | `/api/entries/:id` | delete (409 if submitted) |
| POST | `/api/zones/:zone/weeks/:weekStart/submit` `{ids}` | re-validates server-side; 422 with `details` if any error |
| POST | `/api/zones/:zone/weeks/:weekStart/unlock` `{reason}` | audit-logged |
| GET | `/api/debug/*` | status, raw, unmatched, audit (`DEBUG_ENDPOINTS=1` only) |

## Entry
```json
{ "id":"<response id or m-...>", "zoneId":"demo-zone-a", "area":"Demo Area A2", "ward":"Demo Ward 3", "date":"2026-11-26",
  "source":"form|manual", "responseId":"...", "status":"pending|submitted", "notes":"", "edited":false, "formEmail":"who submitted the form", "formEmailCheck":"area|missionary|mismatch|unknown|none", "areaId":"","wardId":"",
  "submittedBy":null, "submittedAt":null,
  "metrics": { "NPBT": {"wa":"6","wg":"6","ma":"21","mg":"24"}, "PM@S": {}, "RC@S": {}, "MPLs": {}, "OD": {}, "B/C": {} },
  "original": { "area":"", "ward":"", "date":"", "metrics":{} } }
```
`wa/wg` weekly actual/goal, `ma/mg` monthly actual/goal. Values are strings. Form answers look like `actual/goal`.
`OD` is a snapshot stat: monthly = the latest weekly value, never a sum (`snapshot` in `public/js/config.js`).
Entry date = the submission's local date (`TIME_ZONE`), editable by the zone leader.
