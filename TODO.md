# TODO

## Questions to confirm first
- [ ] Confirm metric <-> form question mapping in `config.js` (NPBT = New People Being Taught, PM@S = People Being Taught Who Attend Sacrament Meeting, RC@S = New Members Attending Sacrament Meeting, MPLs = Lessons with a Member Participating, OD = People with a Baptismal Date, B/C = People Baptized and Confirmed). Several are guesses.
- [ ] OD (on date) is a snapshot: monthly = value at end of period, no addition (implemented via `snapshot: true` in `config.js`). Confirm whether other stats' monthly goals are really sums of weekly goals, and what happens when a month's last week straddles into the next month.
- [ ] Form values look like `actual/goal` (e.g. `1/2`). Confirm that, and whether monthly values come from the form at all or are always calculated.
- [ ] Reporting week boundaries (Mon-Sun assumed, `weekStartsOn`). Weeks that straddle two months: which month counts?
- [ ] Sane min/max per metric (current `hardMax`/`softMax` are placeholders).
- [ ] The sample payload has no ward. How do multi-ward / part-of-ward areas report: one form per ward covered? Does the form get a ward question?

## Done (frontend, template data)
- [x] Simple landing page and portal: entry list on the left, spreadsheet-style grid that fills the window (column letters, row numbers, formula bar), problems panel on the right, light/dark theme via system setting (teal on blue-grey, squared 2019-style admin look), SVG icons only
- [x] Portal layout: area-ward list, date / ward dropdown / editable area name / delete, 6x4 metric grid
- [x] Week navigation, previous weeks read-only, submit week, unlock week, add/delete entry
- [x] Client-side validation (errors block submit incl. all blank cells, warnings need confirmation); problems panel jumps to the cell
- [x] Right-click / Shift+F10 cell menu: calculated monthly breakdown, ward history (chart + table), use calculated value / row / all
- [x] Keyboard: arrows/Enter move between cells
- [x] Form-payload -> entry transform, monthly calculation (sum, or snapshot for OD), mock API + HTTP adapter stubs

## Design follow-ups
- [ ] Bundle a font (Selawik or similar, licence permitting) instead of relying on the system stack
- [ ] Further mobile polish (grid is usable but dense on phones)
- [ ] Copy/paste of ranges, undo/redo

## Backend
- [ ] Node (or Python) API service; PostgreSQL schema: `form_responses` (raw, existing), `entries` (staging), `final_numbers`, `audit_log`
- [ ] Importer: raw payload -> staged entry (same logic as `transform.js`), idempotent on `response_id`, handle re-submissions/edits of a form
- [ ] Server-side validation (duplicate of `validation.js`; never trust the browser); share rules via one spec if possible
- [ ] Submit endpoint: transactional copy to final tables, lock rows, record who/when
- [ ] Unlock with reason + audit log; maybe restrict to senior roles
- [ ] Private config loader: zones/areas and stakes/wards JSON, zone-leader emails (outside the repo, mounted on the LXC)
- [ ] Structure validation: every area-ward pair exists in both the zone and stake JSON
- [ ] Zone changes over time (areas/wards rename, split, move zones): store structure versions or effective dates

## Auth
- [ ] SSO with churchofjesuschrist.org (confirm OIDC/OAuth availability and how to register the app)
- [ ] Map verified email -> zone(s); deny by default; session cookies (httpOnly, secure, sameSite), CSRF protection
- [ ] Admin role to manage zone leader assignments (later)

## Portal features
- [ ] Unsaved/saving/saved indicator and conflict handling if two ZLs edit the same entry
- [ ] Missing-report check: areas/wards in the zone with no entry this week
- [ ] Checks across weeks: monthly goal changes mid-month, big week-over-week swings, actual > goal trends
- [ ] Per-entry change history (who changed what, original form value vs. edited value, show original)
- [ ] Zone summary view/totals; export week to CSV
- [ ] Keyboard navigation in the grid (Tab/Enter/arrows), mobile layout polish, accessibility pass
- [ ] Optional: comments/notes visible to the next ZL

## Deployment (Proxmox LXC)
- [ ] LXC with Postgres (or separate DB host), app service (systemd), nginx reverse proxy + TLS
- [ ] Env/secret handling, backups (pg_dump + offsite), log rotation
- [ ] CI: lint + tests on push; simple deploy script

## Later sections
- [ ] Historical explorer, key-indicator reports (per stake with ward pages, whole mission), admin pages
- [ ] Tests: unit tests for validation/transform, browser tests for the portal
