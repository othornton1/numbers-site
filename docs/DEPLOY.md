# Deploying (Proxmox LXC)

The app is a FastAPI ASGI service run by uvicorn (`python -m numbers_site`), with optional worker processes. Put nginx
(or any reverse proxy) in front for TLS. State lives in one SQLite file, so there is no extra service to run besides
the existing PostgreSQL.

> **Use `AUTH_MODE=cloudflare` for anything real** (`docs/CLOUDFLARE.md`). `AUTH_MODE=debug` (template logins) is for development only: keep `HOST=127.0.0.1`
> and use an SSH tunnel; the app refuses real data on any other host unless you override it.

## Install
```
adduser --system --group --home /opt/numbers-site numbers
git clone <repo> /opt/numbers-site && cd /opt/numbers-site
python3 -m venv .venv &&  # needs Python 3.11 or newer
 .venv/bin/pip install -r requirements.txt
cp .env.example .env && chmod 600 .env          # fill in; see comments in the file
mkdir -p data/private && chown -R numbers:numbers data
cp deploy/numbers-site.service /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now numbers-site
```
Checks: `curl localhost:3000/api/ready` (200 when the database answers), `journalctl -u numbers-site -f`.

## Database account (read-only)
Create a dedicated login that can only read the one table (use your own names for the placeholders):
```sql
CREATE ROLE numbers_ro LOGIN PASSWORD '<strong password>';
GRANT CONNECT ON DATABASE <database> TO numbers_ro;
GRANT USAGE ON SCHEMA <schema> TO numbers_ro;
GRANT SELECT ON <schema>.<table> TO numbers_ro;
-- zones, areas, stakes and wards are read from the organisation graph:
GRANT USAGE ON SCHEMA public TO numbers_ro;
GRANT SELECT ON public.org_node, public.org_edge TO numbers_ro;
-- the submitter-email check (optional; without it entries just say "nothing to compare"):
GRANT USAGE ON SCHEMA mission_organization TO numbers_ro;
GRANT SELECT ON mission_organization.mission_units, mission_organization.missionaries TO numbers_ro;
```
The app additionally opens every session read-only with a statement timeout.

## Reverse proxy
`deploy/nginx.conf.example`. Keep `proxy_set_header Host $host` (the CSRF check compares `Origin` with `Host`), set
`SESSION_HTTPS_ONLY=1`, and keep `FORWARDED_ALLOW_IPS` to the proxy's address.

## Backups and operations
* State to back up: `data/private/app.db` (edits, submissions, audit log) and your private structure/users files.
  Consistent copy while running: `sqlite3 data/private/app.db ".backup '/backups/app-$(date +%F).db'"`.
* Workers: `WORKERS=2` or more is safe (SQLite WAL + atomic read-modify-write); it requires `SECRET_KEY`.
* Update: `git pull && .venv/bin/pip install -r requirements.txt && systemctl restart numbers-site`.
* Tests: `.venv/bin/pip install -r requirements-dev.txt && .venv/bin/pytest` (add `TEST_DATABASE_URL=...` for a THROWAWAY database to include the Postgres test).

## Using it inside your NiceGUI site later
The whole thing is a normal FastAPI app and the frontend works under any URL prefix, so it can be mounted into NiceGUI's app:
```python
from nicegui import app, ui
from numbers_site.config import load_settings
from numbers_site.main import create_app

numbers = create_app(load_settings())           # same .env
app.mount('/numbers', numbers)                  # portal at /numbers/portal/, API at /numbers/api/
app.on_shutdown(numbers.state.service.shutdown)
```
The sub-app starts itself lazily on the first request, because a host app does not run its lifespan. Its session
cookie is separate from NiceGUI's. Mounting under a prefix is covered by a test using plain FastAPI; it has **not** been run inside NiceGUI itself.
Later you can also rebuild the pages natively in NiceGUI: `numbers_site.service.Service` and `numbers_site.validation` are importable
without HTTP, so a NiceGUI page can call them directly.

## Keeping the browser and server rules identical
The browser keeps its own copy of the validation/transform rules (`public/js/*.js`, for instant feedback); the server
runs the Python port when submitting. `tests/golden/golden.json` is generated from the JavaScript and the Python tests must
reproduce it exactly. After changing a rule in the JS: `node tools/gen_golden.cjs`, then `pytest`; a test fails if you forget.
Node is only needed for that dev step.
