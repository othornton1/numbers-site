# TODO

(No names, ids or credentials belong in this file. Those live in `.env` and `data/private/`.)

## Open questions
- [ ] Confirm the metric <-> form question mapping (`public/js/config.js`, matched by question title).
- [ ] OD is a snapshot stat. Confirm other stats' monthly goals are sums of weekly goals, and how a week that straddles two months is counted.
- [ ] Reporting week boundaries (Monday start assumed, `WEEK_STARTS_ON`) and which week a late/early submission belongs to.
- [ ] Plausible min/max per metric (`hardMax`/`softMax` are placeholders).
- [ ] How areas covering several wards (or part of a ward) report: one form per ward, or does the form need a ward question? Today the ward is picked by the zone leader.
- [ ] Real structure file shape: adapt `server/structure.js` to the existing private JSON.

## Done
- [x] Static frontend: landing, login, portal (entry list, spreadsheet grid, problems panel, right-click calculated/history menu), light/dark; works under any URL prefix
- [x] Python backend (FastAPI/uvicorn, multi-worker safe): read-only Postgres source, form-id filtering, title-based payload parsing, fake data source
- [x] Edits/submissions/audit in SQLite (WAL, atomic updates); signed session cookies, CSRF origin check, security headers
- [x] Server-side validation on submit = Python port of the browser rules, locked together by golden fixtures generated from the JS
- [x] Template logins (development): master (all zones) + one per zone; optional private users file
- [x] Gateway sign-in scaffold: signed hand-off token (missionary id + zone scope) verified, session cookie, zones matched against the organisation graph; docs/AUTH.md
- [x] Zones, areas, stakes and wards from the org_node/org_edge graph (no manual zone/stake mapping: the zone follows from the ward/area the form names); editable form-question mapping (TOML); /api/debug/form shows what the form really contains
- [x] Debug endpoints, debug badge in the portal, pytest suite (API, config, store, parity, Postgres), systemd + nginx examples

## Next: data
- [ ] Decide where final numbers live (own Postgres tables with migrations, written by a separate role) and move submitted data there; the SQLite store is staging only
- [ ] Idempotent importer for new form rows, and handling of re-submitted forms for the same area/week
- [ ] Backfill history so monthly calculations work for months before the site existed
- [ ] Structure: derive areas and their wards from the directory too (today areas come from the submissions or a private file); handle ward names that repeat across stakes; version it over time (renames, splits, moves)
- [ ] Show original form values next to edited ones; per-entry change history

## Next: auth
- [ ] Finish the hand-off with the real sign-in service: confirm token format (algorithm, claims, lifetime), login/return URLs, logout, whether admins come from a claim
- [ ] Revocation: a hand-off session lasts GATEWAY_SESSION_SECONDS; decide if it needs a shorter life or a re-check against the sign-in service
- [ ] Optional single-use tokens (jti) so a leaked callback link cannot be replayed
- [ ] SSO sign-in (OIDC) replacing the template logins; confirm how to register the app with the provider
- [ ] Map verified emails to zones from a private file; deny by default; session cookies (httpOnly, secure, sameSite) + CSRF protection
- [ ] Require a reason when unlocking; limit who may unlock; show who changed what in the portal

## Next: portal
- [ ] Missing-report check (areas/wards with no entry this week); week-over-week anomaly checks
- [ ] Concurrent-edit protection; saving indicator; undo
- [ ] Zone summary/totals and CSV export
- [ ] Mobile polish; keyboard shortcuts (copy/paste ranges); accessibility pass
- [ ] keyboard shortcuts (copy/paste ranges); accessibility pass
- [ ] Inserting new logo (ask user)
- [ ] Add email of whoever submitted report to the top of the ZL portal (warning flag for mismatch)

## Deployment (LXC)
- [ ] Follow docs/DEPLOY.md; SELECT-only database role; scheduled backups of the SQLite file and a restore test
- [ ] CI: pytest + `node tools/gen_golden.cjs --check` on every push
- [ ] Content-security-policy header (needs the inline scripts/styles removed), structured JSON logs, rate limiting
- [ ] NiceGUI: mount into the main site (documented, untested inside NiceGUI) and/or rebuild the pages natively on `Service`

## Later
- [ ] Historical explorer, reports, admin pages

- [x] Real weekly_numbers form: matched by title, weekly + monthly answers, optional ward question (area's only ward assumed, stake narrows several), submitter email shown with a warning when it is not the area's email or one of its missionaries
- [x] Mission logo in the navigation bar, home page and favicon
