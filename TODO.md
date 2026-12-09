# TODO

(No names, ids or credentials belong in this file. Those live in `.env` and `data/private/`.)

## Next: real data submission
- [ ] Decide the final home and names of the reports tables (currently `reports` / `report_values` in `APP_SCHEMA`, editable in `.env`); migrations beyond `dbsetup`
- [ ] Handle a re-submitted form for the same area and week (a second submission for a ward that is already reported)
- [ ] Decide what "delete" of a junk submission should do to its `processing_status` (today it only hides it)
- [ ] A report has no "confirmed by" column: the confirming zone leader is only in the audit log; add a column if reports need it
- [ ] Backfill history so monthly actuals work for months before the site existed
- [ ] Show original form values next to edited ones; per-entry change history
- [ ] Decide what the submitted record keeps (ids and names as submitted) so reports can rely on it after reorganisations

## Auth (gateway hand-off, see docs/AUTH.md)
- [ ] Finish with the real sign-in service: token format (algorithm, claims, lifetime), login/return URLs, logout, whether admins come from a claim
- [ ] Revocation: a session lasts `GATEWAY_SESSION_SECONDS`; decide on a shorter life or a re-check against the sign-in service
- [ ] Optional single-use tokens (`jti`) so a leaked callback link cannot be replayed
- [ ] Limit who may unlock a submitted week; require a reason; show who changed what

## Portal
- [ ] Missing-report check (areas/wards with no entry this week); week-over-week anomaly checks
- [ ] Concurrent-edit protection; saving indicator; undo
- [ ] Zone summary/totals and CSV export
- [ ] Keyboard shortcuts (copy/paste ranges); accessibility pass
- [ ] "Report a problem / request a feature" currently only shows contact details; make it a real form later

## Open questions
- [ ] Reporting week boundaries (`WEEK_STARTS_ON`) and which week a late or early submission belongs to; how a week that straddles two months is counted
- [ ] Plausible min/max per metric (`hardMax` / `softMax` in `public/js/config.js` are placeholders)
- [ ] Does anything besides OD need snapshot (not summed) treatment for the monthly actual?

## Deployment (LXC)
- [ ] Follow docs/DEPLOY.md; SELECT-only database role; scheduled database backups and a restore test (no local state outside debug)
- [ ] CI: pytest + `node tools/gen_golden.cjs --check` on every push
- [ ] Content-security-policy header (needs the inline scripts/styles removed), structured JSON logs, rate limiting
- [ ] NiceGUI: mount into the main site and/or rebuild the pages natively on `Service`

## Later
- [ ] Historical explorer, reports, admin pages

## Done
- [x] Static frontend (home, sign-in, portal with entry list, spreadsheet grid, problems panel, calculated/history menu), light and dark; works under any URL prefix
- [x] Python backend (FastAPI, multi-worker safe): read-only Postgres source filtered by `form_type`, title-based parsing, fake data source
- [x] Reports and report values in Postgres (submitting marks the submissions "submitted", in one transaction; unlock takes a report back); drafts, placements and audit in Postgres, SQLite only in debug; signed session cookies, CSRF origin check, security headers
- [x] Server-side validation on submit, locked to the browser rules by golden fixtures generated from the JS
- [x] Zones, areas, stakes and wards from the org node/edge tables; the zone follows from the ward/area on the form
- [x] History follows reorganisations (renames, moves, removals) through per-entry placements; aliases file for names never seen
- [x] Gateway sign-in scaffold (signed token with missionary id and zone scope); template logins for development
- [x] Real weekly form: weekly and monthly answers, optional ward question, submitter email check against the area and its missionaries
- [x] Monthly goals are reported by the area, never calculated; monthly below weekly is a warning; warnings can be dismissed for the session
- [x] Mission logo, key-indicators wording, week labelled by its end date, contact button
- [x] Debug endpoints and badge, pytest suite (API, config, store, parity, Postgres), systemd + nginx examples
