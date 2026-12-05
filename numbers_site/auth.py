"""Authentication.
  debug    template logins picked on /login/ (signed session cookie). Anyone who can reach the server can use any of them.
  gateway  Cloudflare Access protects the hostname and validates the person's account. A separate service then decides whether they are
           a zone leader and which zone they lead, and sends the browser here with a signed token (a JWT) that carries the missionary's
           id and the zone(s) they lead. We verify the token, keep a signed session cookie, and place the zone(s) in the current
           organisation graph. This site no longer looks anyone up in a database or checks Cloudflare's token itself.
           The gateway part is deliberately small and written to be edited: see the "EDIT HERE" markers and docs/AUTH.md."""
from __future__ import annotations

import json
import logging
import re
import time
from urllib.parse import quote, urlencode

import jwt
from fastapi import Request

from .config import Settings
from .errors import ServiceError
from .forms import norm
from .structure import StructureProvider

log = logging.getLogger("numbers_site.auth")


# ---- debug ---------------------------------------------------------------------------------------
class DebugAuth:
    mode = "debug"

    def __init__(self, s: Settings, structure: StructureProvider):
        self.s, self.structure = s, structure

    async def users(self) -> list[dict]:
        st = await self.structure.get()
        users = [{"email": "master@example.invalid", "name": "Master (all zones)", "zones": ["*"], "master": True}]
        users += [{"email": f"{z['id']}@example.invalid", "name": f"{z['name']} zone leader", "zones": [z["id"]], "master": False} for z in st["zones"]]
        path = self.s.users_path
        if path and path.exists():                     # private file adds/overrides users
            for u in json.loads(path.read_text()):
                rec = {"email": str(u["email"]), "name": u.get("name") or u["email"], "zones": list(u.get("zones", [])), "master": "*" in u.get("zones", [])}
                i = next((i for i, x in enumerate(users) if x["email"].lower() == rec["email"].lower()), None)
                if i is None: users.append(rec)
                else: users[i] = rec
        return users

    def _zone_ids(self, st: dict, wanted: list[str]) -> list[str]:
        if "*" in wanted:
            return [z["id"] for z in st["zones"]]
        return [z["id"] for z in st["zones"] if any(norm(w) in (norm(z["id"]), norm(z["name"])) for w in wanted)]

    async def resolve(self, email: str) -> dict | None:
        u = next((x for x in await self.users() if x["email"].lower() == str(email or "").lower()), None)
        if not u:
            return None
        st = await self.structure.get()
        ids = self._zone_ids(st, u["zones"])
        return {"email": u["email"], "name": u["name"], "master": u["master"], "zoneIds": ids,
                "zoneNames": [z["name"] for z in st["zones"] if z["id"] in ids], "unmatchedZones": []}

    async def public_users(self) -> list[dict]:
        st = await self.structure.get()
        names = {z["id"]: z["name"] for z in st["zones"]}
        return [{"email": u["email"], "name": u["name"], "master": u["master"], "zones": [names[i] for i in self._zone_ids(st, u["zones"])]} for u in await self.users()]

    async def current(self, request: Request) -> dict | None:
        return await self.resolve(request.session.get("email") or self.s.debug_autologin)


# ---- gateway hand-off ----------------------------------------------------------------------------
def parse_scope(value) -> list[str]:
    """The zone(s) a token says the person leads, as a list of strings.  EDIT HERE if the gateway sends something else.
    Accepts: 123 | "123" | "123,456" | "123 456" | ["123", 456] | [{"zone": 123}] | [{"id": 123}] | [{"scope_id": 123, "scope": "zone"}] | "*" (all)."""
    if value is None or value == "":
        return []
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        return [str(int(value))]
    if isinstance(value, str):
        return [x for x in re.split(r"[\s,;]+", value.strip()) if x]
    if isinstance(value, dict):
        for k in ("zone", "zone_id", "zoneId", "scope_id", "id"):
            if k in value:
                return parse_scope(value[k])
        return []
    if isinstance(value, (list, tuple, set)):
        out: list[str] = []
        for v in value:
            out += parse_scope(v)
        return list(dict.fromkeys(out))
    return []


def truthy(v) -> bool:
    return v is True or (isinstance(v, str) and v.strip().lower() in ("1", "true", "yes")) or (isinstance(v, int) and not isinstance(v, bool) and v == 1)


class GatewayAuth:
    mode = "gateway"

    def __init__(self, s: Settings, structure: StructureProvider):
        self.s, self.structure = s, structure
        self.key = self._load_key()

    # ---- EDIT HERE: the key the token is checked with ------------------------------------------
    def _load_key(self):
        algs = self.s.gateway_algs
        if any(a.upper().startswith("HS") for a in algs):
            return self.s.gateway_secret
        return open(self.s.gateway_public_key_file, "rb").read()          # PEM public key / certificate (RS256, ES256, ...)

    # ---- EDIT HERE: how a token is verified ----------------------------------------------------
    def verify(self, token: str) -> dict:
        """Signature, expiry (required), and issuer / audience when configured. Raises jwt.PyJWTError."""
        opts = {"require": ["exp"] + (["iss"] if self.s.gateway_issuer else []) + (["aud"] if self.s.gateway_audience else []),
                "verify_aud": bool(self.s.gateway_audience)}
        return jwt.decode(token, self.key, algorithms=self.s.gateway_algs, issuer=self.s.gateway_issuer or None,
                          audience=self.s.gateway_audience or None, leeway=self.s.gateway_leeway, options=opts)

    # ---- EDIT HERE: what the claims mean -------------------------------------------------------
    def identity(self, claims: dict) -> dict:
        """The person described by a verified token: {id, email, name, scope: [zone ids], admin}."""
        s = self.s
        mid = str(claims.get(s.gateway_claim_id) or "").strip()
        if not mid:
            raise ServiceError(401, f'The sign-in token has no "{s.gateway_claim_id}" (missionary id).')
        scope = parse_scope(claims.get(s.gateway_claim_scope))
        admin = truthy(claims.get(s.gateway_claim_admin)) or mid in s.gateway_admins or "*" in scope
        scope = [z for z in scope if z != "*"]
        if not scope and not admin:
            raise ServiceError(403, "You are signed in, but the sign-in service did not give you a zone to manage.")
        email = str(claims.get(s.gateway_claim_email) or "").strip()
        return {"id": mid, "email": email, "name": str(claims.get(s.gateway_claim_name) or email or mid).strip(), "scope": scope, "admin": admin}

    # ---- how the identity becomes a portal user ------------------------------------------------
    async def user_from(self, ident: dict) -> dict:
        """Zones are matched against the CURRENT organisation graph on every request, so a renamed or moved zone just works."""
        st = await self.structure.get()
        known = {z["id"]: z for z in st["zones"]}
        ids = list(known) if ident["admin"] else [i for i in ident["scope"] if i in known]
        return {"email": ident["email"] or f"missionary-{ident['id']}", "missionaryId": ident["id"], "name": ident["name"], "master": ident["admin"],
                "zoneIds": ids, "zoneNames": [known[i]["name"] for i in ids],
                "unmatchedZones": [] if ident["admin"] else [f"zone #{i}" for i in ident["scope"] if i not in known]}

    def check(self, token: str) -> dict:
        try:
            return self.identity(self.verify(token))
        except jwt.ExpiredSignatureError:
            raise ServiceError(401, "That sign-in has expired. Please sign in again.")
        except jwt.PyJWTError as e:
            log.warning("rejected gateway token: %s", e.__class__.__name__)
            raise ServiceError(401, "The sign-in token was not accepted. Please sign in again.")

    # ---- sessions and redirects ----------------------------------------------------------------
    def sign_in(self, request: Request, token: str) -> dict:
        ident = self.check(token)
        request.session.clear()
        request.session["gw"] = {**ident, "at": int(time.time())}
        return ident

    def callback_url(self, request: Request) -> str:
        base = self.s.gateway_public_url.rstrip("/") or str(request.base_url).rstrip("/")
        return f"{base}/api/auth/callback"

    def login_url(self, request: Request) -> str:
        """Where an unauthenticated browser should go (EDIT HERE if the gateway wants a different shape of URL)."""
        url = self.s.gateway_login_url
        if not url:
            return ""
        if not self.s.gateway_return_param:
            return url
        return url + ("&" if "?" in url else "?") + urlencode({self.s.gateway_return_param: self.callback_url(request)}, quote_via=quote)

    def _unauthenticated(self, request: Request, msg: str) -> ServiceError:
        return ServiceError(401, msg, extra={"loginUrl": self.login_url(request)})

    async def current(self, request: Request) -> dict:
        header = self.s.gateway_token_header
        if header and request.headers.get(header):                       # stateless: the token travels with every request
            token = request.headers[header]
            token = token[7:] if token.lower().startswith("bearer ") else token
            try:
                return await self.user_from(self.check(token))
            except ServiceError as e:
                if e.status == 401:
                    raise self._unauthenticated(request, e.message)
                raise
        gw = request.session.get("gw")
        if not gw:
            raise self._unauthenticated(request, "Not signed in.")
        if time.time() - gw.get("at", 0) > self.s.gateway_session_seconds:
            request.session.clear()
            raise self._unauthenticated(request, "Your sign-in has expired. Please sign in again.")
        return await self.user_from(gw)


async def current_user(request: Request) -> dict:
    user = await request.app.state.auth.current(request)
    if not user:
        raise ServiceError(401, "Not signed in")
    return user


async def current_master(request: Request) -> dict:
    user = await current_user(request)
    if not user["master"]:
        raise ServiceError(403, "Admins only.")
    return user
