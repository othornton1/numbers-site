"""Settings come from the environment / .env (see .env.example). Nothing sensitive has a default."""
from __future__ import annotations

import json
import os
import re
from functools import cached_property
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent
SHARED = ROOT / "shared"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _path(p: str) -> Path | None:
    if not p:
        return None
    q = Path(p)
    return q if q.is_absolute() else ROOT / q


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", case_sensitive=False)

    # server
    host: str = "127.0.0.1"          # loopback by default; debug auth must never be reachable from a network by accident
    port: int = 3000
    workers: int = 1
    log_level: str = "info"
    forwarded_allow_ips: str = "127.0.0.1"   # reverse proxies whose X-Forwarded-* headers we trust
    debug: bool = False
    debug_endpoints: bool | None = None      # defaults to DEBUG
    site_name: str = "Mission key indicators"
    site_subtitle: str = "Weekly key indicators: review, correct and submit, with the history alongside."
    contact_email: str = ""                   # shown by the "Report a problem / request a feature" button
    contact_phone: str = ""
    time_zone: str = "America/Los_Angeles"
    week_starts_on: int = 1                   # 0 = Sunday, 1 = Monday

    # auth
    auth_mode: str = "debug"                  # debug (template logins) | gateway (signed token from the zone-leader authentication service)
    debug_autologin: str = ""
    users_file: str = ""
    secret_key: str = ""                      # signs the session cookie (required with multiple workers)
    session_https_only: bool = False          # set true behind TLS
    allowed_origins: str = ""                 # extra origins allowed to POST (comma separated); same-origin always allowed
    allow_debug_auth_on_network: bool = False

    # gateway sign-in (AUTH_MODE=gateway). Cloudflare Access protects the hostname; a separate service checks that the person is a zone
    # leader and which zone they lead, then sends them here with a signed token. See docs/AUTH.md: everything below is meant to be edited.
    gateway_login_url: str = ""               # where browsers without a session are sent (that other service)
    gateway_return_param: str = "return_to"   # query parameter that tells it where to send people back (our /api/auth/callback). "" = do not add
    gateway_public_url: str = ""              # our public address, used to build that callback (default: the address of the request)
    gateway_logout_url: str = ""              # where to go after signing out ("" = our login page)
    gateway_landing: str = "/portal/"         # where people land after a successful hand-off
    gateway_token_param: str = "token"        # the query parameter the token arrives in, on /api/auth/callback
    gateway_token_header: str = ""            # ALSO accept a token on every request in this header (e.g. Authorization, X-Gateway-Token). "" = off
    gateway_algorithms: str = "HS256"         # HS256 (shared secret) | RS256 / ES256 ... (public key file)
    gateway_secret: str = ""                  # shared secret for HS256/384/512
    gateway_public_key_file: str = ""         # PEM public key (or certificate) for RS*/ES*/PS*
    gateway_issuer: str = ""                  # "" = not checked
    gateway_audience: str = ""                # "" = not checked
    gateway_leeway: int = 30                  # seconds of clock difference tolerated
    gateway_claim_id: str = "sub"             # the missionary's id
    gateway_claim_scope: str = "scope"        # the zone(s) they lead: node ids, as a string/number, a comma or space separated string, or a list
    gateway_claim_email: str = "email"        # optional
    gateway_claim_name: str = "name"          # optional
    gateway_claim_admin: str = "admin"        # optional: true = sees every zone
    gateway_admin_ids: str = ""               # missionary ids that are admins whatever the token says (comma separated)
    gateway_session_seconds: int = 28800      # how long a hand-off keeps someone signed in

    # where information comes from in the form (see data/form_mapping.example.toml)
    form_mapping_file: str = ""
    ledger_days: int = 400                    # how far back submissions are recorded against the org graph (so history follows reorganisations)
    aliases_file: str = ""                    # old name -> current name for renamed wards/areas (see data/aliases.example.toml)

    # who an area's submissions may come from (read-only): the area's own email and the missionaries assigned to it
    org_schema: str = "mission_organization"
    org_missionaries_table: str = "missionaries"     # area_id (= org_node id of the area), email_address
    org_units_table: str = "mission_units"           # id (= org_node id of the area), email
    org_email_column: str = "email_address"
    org_area_column: str = "area_id"
    org_units_id_column: str = "id"
    org_units_email_column: str = "email"
    directory_cache_seconds: int = 300

    # the organisation graph: one row per zone/district/area/stake/ward in the node table, parent -> child links in the edge table
    org_graph_schema: str = "public"
    org_node_table: str = "org_node"          # id, name, type (ZONE | MISSION | DISTRICT | AREA | UNIT), has_units
    org_edge_table: str = "org_edge"          # parent_id, child_id, position

    # data
    data_source: str = "fake"                 # fake | postgres
    structure_source: str = ""                # org | file | fake
    structure_file: str = ""
    # Where the app keeps what it creates. Outside debug this is always Postgres (see docs/schema.sql / `python -m numbers_site.dbsetup`):
    #   reports + report_values  the zone leaders' confirmed numbers      report_drafts  edits and manual entries not yet reported
    #   submission_placements    which ward/area each submission is in    audit_log      who did what
    store_backend: str = ""                   # "" = postgres unless DEBUG; or sqlite (debug only) | postgres
    database_write_url: str = ""              # connection used for those tables and for marking submissions "submitted" (default: DATABASE_URL)
    app_schema: str = "public"
    reports_table: str = "reports"
    report_values_table: str = "report_values"
    drafts_table: str = "report_drafts"
    placements_table: str = "submission_placements"
    audit_table: str = "audit_log"
    store_path: str = "data/private/app.db"   # SQLite file for edits/submissions/audit (":memory:" for throwaway)
    database_url: str = ""
    pghost: str = ""
    pgport: int | None = None
    pguser: str = ""
    pgpassword: str = ""
    pgdatabase: str = ""
    db_ssl: str = ""                          # "" (libpq default) | disable | require (verify certificate) | no-verify (encrypt only)
    db_pool_size: int = 4
    db_schema: str = ""
    db_table: str = ""
    db_id_column: str = "id"                  # primary key of a submission (int8); its identity everywhere in the app
    db_status_column: str = "processing_status"   # "received" until a zone leader reports it, then "submitted"
    status_received: str = "received"
    status_submitted: str = "submitted"
    db_payload_column: str = "payload"
    db_submitted_column: str = "submitted_at"
    weekly_form_type: str = "weekly_numbers"  # only submissions whose payload has this form_type are read ("" = any)
    weekly_form_id: str = ""                  # optional extra filter on the payload's form_id

    @property
    def show_debug_endpoints(self) -> bool:
        return self.debug if self.debug_endpoints is None else self.debug_endpoints

    @cached_property
    def metrics_config(self) -> dict:
        return json.loads((SHARED / "metrics.json").read_text())

    @property
    def structure_path(self) -> Path | None:
        return _path(self.structure_file)

    @property
    def users_path(self) -> Path | None:
        return _path(self.users_file)

    @property
    def store_kind(self) -> str:
        if self.store_backend:
            return self.store_backend
        return "postgres" if (self.data_source == "postgres" and not self.debug) else "sqlite"

    @property
    def store_file(self) -> str:
        if self.store_path == ":memory:":
            return ":memory:"
        return str(_path(self.store_path))

    @property
    def aliases_path(self) -> Path | None:
        return _path(self.aliases_file)

    @property
    def form_mapping_path(self) -> Path | None:
        return _path(self.form_mapping_file)

    @property
    def gateway_admins(self) -> set[str]:
        return {a.strip() for a in self.gateway_admin_ids.split(",") if a.strip()}

    @property
    def gateway_algs(self) -> list[str]:
        return [a.strip() for a in self.gateway_algorithms.split(",") if a.strip()]

    @property
    def origins(self) -> set[str]:
        return {o.strip().rstrip("/").lower() for o in self.allowed_origins.split(",") if o.strip()}

    def problems(self) -> list[str]:
        p: list[str] = []
        if self.auth_mode not in ("debug", "gateway"):
            p.append(f"AUTH_MODE={self.auth_mode} is not supported (use 'debug' or 'gateway').")
        if self.auth_mode == "gateway":
            algs = self.gateway_algs
            if not algs:
                p.append("GATEWAY_ALGORITHMS needs at least one algorithm (e.g. HS256).")
            if any(a.lower() == "none" for a in algs):
                p.append("GATEWAY_ALGORITHMS must not contain 'none'.")
            if any(a.upper().startswith("HS") for a in algs) and len(self.gateway_secret) < 32:
                p.append("GATEWAY_SECRET (at least 32 characters) is required for HS256/HS384/HS512 tokens.")
            if any(not a.upper().startswith("HS") for a in algs) and not self.gateway_public_key_file:
                p.append("GATEWAY_PUBLIC_KEY_FILE is required for RS*/ES*/PS* tokens.")
            if not self.secret_key:
                p.append("SECRET_KEY is required with AUTH_MODE=gateway (it signs the session cookie created after the hand-off).")
            if not self.debug and not self.session_https_only:
                p.append("SESSION_HTTPS_ONLY=1 is required with AUTH_MODE=gateway unless DEBUG=1.")
            if not self.gateway_landing.startswith("/") or self.gateway_landing.startswith("//"):
                p.append("GATEWAY_LANDING must be a path on this site, like /portal/.")
        if self.data_source not in ("fake", "postgres"):
            p.append("DATA_SOURCE must be 'fake' or 'postgres'.")
        if self.data_source == "postgres":
            if not self.weekly_form_id and not self.weekly_form_type:
                p.append("Set WEEKLY_FORM_TYPE (default weekly_numbers) and/or WEEKLY_FORM_ID when DATA_SOURCE=postgres.")
            if not self.database_url and not (self.pghost and self.pgdatabase):
                p.append("Set DATABASE_URL (or PGHOST + PGDATABASE [+ PGUSER, PGPASSWORD]) when DATA_SOURCE=postgres.")
            for name in ("db_schema", "db_table"):
                if not getattr(self, name):
                    p.append(f"{name.upper()} is required when DATA_SOURCE=postgres.")
            for name in ("db_schema", "db_table", "db_payload_column", "db_submitted_column"):
                v = getattr(self, name)
                if v and not _IDENT.match(v):
                    p.append(f"{name.upper()} must be a plain SQL identifier (letters, digits, underscore).")
            if self.auth_mode == "debug" and self.host not in LOOPBACK and not self.allow_debug_auth_on_network:
                p.append("Refusing to serve REAL data with debug auth on a non-loopback HOST. Keep HOST=127.0.0.1 "
                         "(use an SSH tunnel) until SSO exists, or set ALLOW_DEBUG_AUTH_ON_NETWORK=1 if you accept the risk.")
        if self.store_backend not in ("", "sqlite", "postgres"):
            p.append("STORE_BACKEND must be sqlite or postgres.")
        if self.store_kind == "sqlite" and not self.debug:
            p.append("The SQLite store is for DEBUG only: outside debug the app keeps reports, drafts and the audit log in Postgres (STORE_BACKEND=postgres).")
        if self.store_kind == "postgres" and self.data_source != "postgres":
            p.append("STORE_BACKEND=postgres needs DATA_SOURCE=postgres.")
        for name in ("app_schema", "reports_table", "report_values_table", "drafts_table", "placements_table", "audit_table", "db_id_column", "db_status_column"):
            if not _IDENT.match(getattr(self, name)):
                p.append(f"{name.upper()} must be a plain SQL identifier (letters, digits, underscore).")
        for name in ("org_schema", "org_missionaries_table", "org_units_table", "org_email_column", "org_area_column", "org_units_id_column", "org_units_email_column",
                     "org_graph_schema", "org_node_table", "org_edge_table"):
            if not _IDENT.match(getattr(self, name)):
                p.append(f"{name.upper()} must be a plain SQL identifier (letters, digits, underscore).")
        if self.structure_source and self.structure_source not in ("org", "file", "fake"):
            p.append("STRUCTURE_SOURCE must be org, file or fake.")
        if self.structure_source == "org" and self.data_source != "postgres":
            p.append("STRUCTURE_SOURCE=org reads the organisation tables, so it needs DATA_SOURCE=postgres.")
        if self.structure_source == "file" and not self.structure_file:
            p.append("STRUCTURE_SOURCE=file needs STRUCTURE_FILE.")
        if self.auth_mode == "debug" and self.workers > 1 and not self.secret_key:
            p.append("SECRET_KEY is required when WORKERS > 1 (all workers must share the session signing key).")
        if self.secret_key and len(self.secret_key) < 32:
            p.append("SECRET_KEY should be at least 32 characters (try: python -c 'import secrets;print(secrets.token_urlsafe(48))').")
        if self.auth_mode == "debug" and not self.debug and not self.secret_key:
            p.append("SECRET_KEY is required when DEBUG is off.")
        return p


def load_settings(env_file: str | os.PathLike | None = None, **overrides) -> Settings:
    """Environment variables win over the .env file. ENV_FILE selects a different file."""
    f = env_file or os.environ.get("ENV_FILE") or ROOT / ".env"
    return Settings(_env_file=str(f) if Path(f).exists() else None, **overrides)
