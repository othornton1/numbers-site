# Deploying (Proxmox LXC)

The app is a FastAPI ASGI service run by uvicorn (`python -m numbers_site`), with optional worker processes. Put nginx
(or any reverse proxy) in front for TLS. State lives in Postgres (reports, drafts, audit log), so there is no extra service to run besides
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

## Database accounts
Two logins, so the part that reads submissions can never write:

**Reader** (`DATABASE_URL`): the app opens every session read-only with a statement timeout.
```sql
CREATE ROLE numbers_ro LOGIN PASSWORD '<strong password>';
GRANT CONNECT ON DATABASE <database> TO numbers_ro;
GRANT USAGE ON SCHEMA <schema> TO numbers_ro;
GRANT SELECT ON <schema>.<submissions table> TO numbers_ro;
GRANT USAGE ON SCHEMA public TO numbers_ro;
GRANT SELECT ON public.org_node, public.org_edge TO numbers_ro;
-- the submitter-email check (optional; without it entries just say "nothing to compare"):
GRANT USAGE ON SCHEMA mission_organization TO numbers_ro;
GRANT SELECT ON mission_organization.mission_units, mission_organization.missionaries TO numbers_ro;
```
**Writer** (`DATABASE_WRITE_URL`; outside debug the app needs it): creates reports and marks submissions "submitted". Create the tables with
`python -m numbers_site.dbsetup` (prints the SQL; `--apply` runs it; the same SQL is in `docs/schema.sql`), then grant what the end of that SQL lists:
`UPDATE` on only the status column of the submissions table, `INSERT/DELETE/SELECT` on the report tables, `INSERT/UPDATE/DELETE` on drafts and placements, `INSERT/SELECT` on the audit log.

## Reverse proxy
`deploy/nginx.conf.example`. Keep `proxy_set_header Host $host` (the CSRF check compares `Origin` with `Host`), set
`SESSION_HTTPS_ONLY=1`, and keep `FORWARDED_ALLOW_IPS` to the proxy's address.

## Backups and operations
* Everything the app creates is in Postgres (reports, report values, drafts, placements, audit log): back it up with the rest of the database. There is no local state to back up outside debug (only your private structure/users files, which are for development).
* Workers: `WORKERS=2` or more is safe (every write is a transaction in Postgres); it requires `SECRET_KEY`.
* Update: `git pull && .venv/bin/pip install -r requirements.txt && systemctl restart numbers-site`.
