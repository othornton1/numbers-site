# numbers-site

Weekly statistics tracking. Areas submit a weekly form; the results land in PostgreSQL; zone leaders check, correct and
submit them through the **Zone Leader Portal**.

Python (FastAPI + uvicorn) backend, plain HTML/JS frontend with no build step. Built so it can be mounted into a NiceGUI site later (see `docs/DEPLOY.md`).

**Sign-in:** `AUTH_MODE=gateway` (Cloudflare Access protects the site; a separate service authenticates the zone leader and hands them over with a signed token, see `docs/AUTH.md`) or `AUTH_MODE=debug` (template
logins for development; the server refuses to serve real data with them on a non-loopback `HOST`).

## Quick start (fake data, no database)
```
python3 -m venv .venv   # Python 3.11+ && .venv/bin/pip install -r requirements.txt
cp .env.example .env               # defaults to DATA_SOURCE=fake
.venv/bin/python -m numbers_site   # http://127.0.0.1:3000
```
Open `/login/` and pick a template login: `master@example.invalid` sees every zone, and each zone has its own `<zone-id>@example.invalid`.
The frontend alone (any static server on `public/`) falls back to browser-only mock data (force it with `?mock=1`).

## Using real data
All sensitive configuration is in `.env` (git-ignored); every option is documented in `.env.example`.
1. `DATA_SOURCE=postgres`, `DATABASE_URL` (or `PG*`), `DB_SCHEMA`, `DB_TABLE`, `WEEKLY_FORM_ID` (only rows whose `payload.form_id` matches are used).
2. The app only runs `SELECT` on that table (sessions are read-only with a statement timeout). Edits, deletes, submissions and the audit
   log go to a Postgres (reports, report values, drafts, placements, audit log: `docs/DATABASE.md`). Only in DEBUG is a local SQLite file used (`STORE_PATH`).
3. Zones, areas, stakes and wards come from the organisation graph, `public.org_node` + `public.org_edge` (`STRUCTURE_SOURCE=org`, the default with postgres).
   Which zones a person leads comes from the sign-in token (`docs/AUTH.md`). There is no zone/stake table to maintain.
4. Reorganisations (renames, moves, new/removed wards and areas) are handled automatically: `docs/RESTRUCTURING.md`.
5. Which form question holds the ward, the area and each number is a small TOML file: `docs/FORM_MAPPING.md`.
6. With `DEBUG_ENDPOINTS=1` (admins only in gateway mode): `/api/debug/status`, `/form` (what questions the form really has), `/mapping`, `/raw`, `/unmatched`, `/audit`.

Answers in the payload are matched by **question title**, not id, because the area question id differs between zones.

## Tests
```
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest                                   # API, config, store, and JS/Python parity tests
TEST_DATABASE_URL=postgres://... .venv/bin/pytest  # also the Postgres test (THROWAWAY database: it creates/drops schema numbers_test)
```

## Layout
```
numbers_site/      FastAPI app: config, sources (Postgres/fake), store (Postgres; SQLite in debug), schema, graph (org_node/org_edge), structure, auth, service, validation, api
public/            static frontend: landing, login, portal (js/ holds the browser copy of the validation/transform rules)
shared/            metrics.json + demo_structure.json (generated from the JS by tools/gen_golden.cjs)
tests/             pytest; tests/golden/ = fixtures generated from the browser JS that the Python must reproduce
tools/             gen_golden.cjs (dev only, needs Node)
deploy/            systemd unit, nginx example
docs/              API.md, DEPLOY.md, AUTH.md (sign-in hand-off), RESTRUCTURING.md, FORM_MAPPING.md
data/*.example.json   file shapes only; real files go in data/private/ or outside the repo
```
