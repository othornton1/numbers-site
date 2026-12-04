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
    site_name: str = "Mission numbers"
    site_subtitle: str = "Weekly statistics: entry, validation and history, in one place."
    time_zone: str = "America/Los_Angeles"
    week_starts_on: int = 1                   # 0 = Sunday, 1 = Monday

    # auth
    auth_mode: str = "debug"                  # debug (template logins) | cloudflare (Cloudflare Access + org database)
    debug_autologin: str = ""
    users_file: str = ""
    secret_key: str = ""                      # signs the session cookie (required with multiple workers)
    session_https_only: bool = False          # set true behind TLS
    allowed_origins: str = ""                 # extra origins allowed to POST (comma separated); same-origin always allowed
    allow_debug_auth_on_network: bool = False

    # cloudflare access (AUTH_MODE=cloudflare)
    cf_access_team_domain: str = ""           # e.g. yourteam.cloudflareaccess.com
    cf_access_aud: str = ""                   # Application Audience (AUD) tag(s) of the Access application, comma separated
    cf_access_dev_jwks_file: str = ""         # DEBUG ONLY: read signing keys from this local JWKS file instead of Cloudflare
    access_cache_seconds: int = 60            # how long an email's permissions are cached (also how fast revocations apply)
    org_schema: str = "mission_organization"  # the missionaries table (zone leaders / admins are looked up here)
    org_missionaries_table: str = "missionaries"
    org_email_column: str = "email_address"
    org_leadership_column: str = "leadership"
    org_area_column: str = "area_id"          # matches org_node.id (admins are listed by it)
    zl_role_ids: str = "2"                    # role ids (in the leadership JSON) that make someone a zone leader
    admin_area_ids: str = ""                  # missionaries in one of these areas are admins (all zones)

    # where information comes from in the form (see data/form_mapping.example.toml)
    form_mapping_file: str = ""

    # the organisation graph: one row per zone/district/area/stake/ward in the node table, parent -> child links in the edge table
    org_graph_schema: str = "public"
    org_node_table: str = "org_node"          # id, name, type (ZONE | MISSION | DISTRICT | AREA | UNIT), has_units
    org_edge_table: str = "org_edge"          # parent_id, child_id, position

    # data
    data_source: str = "fake"                 # fake | postgres
    structure_source: str = ""                # org | file | fake
    structure_file: str = ""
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
    db_payload_column: str = "payload"
    db_submitted_column: str = "submitted_at"
    weekly_form_id: str = ""
    weekly_form_type: str = ""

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
    def store_file(self) -> str:
        if self.store_path == ":memory:":
            return ":memory:"
        return str(_path(self.store_path))

    @property
    def form_mapping_path(self) -> Path | None:
        return _path(self.form_mapping_file)

    @property
    def cf_audiences(self) -> list[str]:
        return [a.strip() for a in self.cf_access_aud.split(",") if a.strip()]

    @property
    def zl_roles(self) -> set[str]:
        return {r.strip() for r in self.zl_role_ids.split(",") if r.strip()}

    @property
    def admin_areas(self) -> set[str]:
        return {a.strip() for a in self.admin_area_ids.split(",") if a.strip()}

    @property
    def cf_team_host(self) -> str:
        return self.cf_access_team_domain.strip().removeprefix("https://").removeprefix("http://").rstrip("/")

    @property
    def origins(self) -> set[str]:
        return {o.strip().rstrip("/").lower() for o in self.allowed_origins.split(",") if o.strip()}

    def problems(self) -> list[str]:
        p: list[str] = []
        if self.auth_mode not in ("debug", "cloudflare"):
            p.append(f"AUTH_MODE={self.auth_mode} is not supported (use 'debug' or 'cloudflare').")
        if self.auth_mode == "cloudflare":
            if not self.cf_team_host.endswith(".cloudflareaccess.com"):
                p.append("CF_ACCESS_TEAM_DOMAIN must look like yourteam.cloudflareaccess.com.")
            if not self.cf_audiences:
                p.append("CF_ACCESS_AUD (the Access application's AUD tag) is required when AUTH_MODE=cloudflare.")
            if self.data_source == "fake" and not self.debug:
                p.append("AUTH_MODE=cloudflare with DATA_SOURCE=fake is a development setup and needs DEBUG=1.")
            if self.cf_access_dev_jwks_file and not self.debug:
                p.append("CF_ACCESS_DEV_JWKS_FILE only works with DEBUG=1 (it replaces Cloudflare's signing keys).")
            for name in ("org_schema", "org_missionaries_table", "org_email_column", "org_leadership_column", "org_area_column"):
                v = getattr(self, name)
                if v and not _IDENT.match(v):
                    p.append(f"{name.upper()} must be a plain SQL identifier (letters, digits, underscore).")
        if self.data_source not in ("fake", "postgres"):
            p.append("DATA_SOURCE must be 'fake' or 'postgres'.")
        if self.data_source == "postgres":
            if not self.weekly_form_id:
                p.append("WEEKLY_FORM_ID is required when DATA_SOURCE=postgres.")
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
        for name in ("org_graph_schema", "org_node_table", "org_edge_table"):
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
