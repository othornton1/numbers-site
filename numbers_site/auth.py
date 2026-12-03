"""Authentication.
  debug      template logins picked on /login/ (signed session cookie). Anyone who can reach the server can use any of them.
  cloudflare Cloudflare Access in front of the site. Every request carries a signed JWT (Cf-Access-Jwt-Assertion); we verify
             the signature, issuer, audience and expiry, take the email from the token (never from a plain header), and look the
             email up in the organisation database (see org.py)."""
from __future__ import annotations

import json
import logging

import jwt
from anyio import to_thread
from fastapi import Request

from .config import Settings
from .errors import ServiceError
from .forms import norm
from .org import Authorizer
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


# ---- cloudflare access ---------------------------------------------------------------------------
class AccessKeysUnavailable(Exception):
    pass


class AccessVerifier:
    """Verifies Cloudflare Access JWTs (RS256) against the team's published signing keys."""
    def __init__(self, s: Settings):
        self.issuer = f"https://{s.cf_team_host}"
        self.audiences = s.cf_audiences
        self._file_keys = None
        if s.cf_access_dev_jwks_file:                              # DEBUG only (settings refuse it otherwise)
            self._file_keys = jwt.PyJWKSet.from_dict(json.loads(open(s.cf_access_dev_jwks_file).read()))
            self._client = None
        else:
            self._client = jwt.PyJWKClient(f"{self.issuer}/cdn-cgi/access/certs", cache_keys=True, lifespan=3600, timeout=5)

    def _key(self, token: str):
        if self._file_keys is not None:
            kid = jwt.get_unverified_header(token).get("kid")
            for k in self._file_keys.keys:
                if k.key_id == kid:
                    return k.key
            raise jwt.InvalidTokenError("unknown signing key")
        try:
            return self._client.get_signing_key_from_jwt(token).key
        except jwt.PyJWKClientConnectionError as e:
            raise AccessKeysUnavailable(str(e)) from e

    def verify(self, token: str) -> dict:
        key = self._key(token)
        return jwt.decode(token, key, algorithms=["RS256"], audience=self.audiences, issuer=self.issuer, leeway=30,
                          options={"require": ["exp", "iat", "iss", "aud"]})


class CloudflareAuth:
    mode = "cloudflare"

    def __init__(self, s: Settings, authorizer: Authorizer, verifier: AccessVerifier | None = None):
        self.s, self.authorizer = s, authorizer
        self.verifier = verifier or AccessVerifier(s)

    async def current(self, request: Request) -> dict:
        token = request.headers.get("cf-access-jwt-assertion") or request.cookies.get("CF_Authorization")
        if not token:
            raise ServiceError(401, "Not signed in: no Cloudflare Access token on the request. Open the site through its public address.")
        try:
            claims = await to_thread.run_sync(self.verifier.verify, token)
        except AccessKeysUnavailable:
            log.error("cannot fetch Cloudflare signing keys")
            raise ServiceError(503, "Cannot reach Cloudflare to check your sign-in right now. Try again shortly.")
        except jwt.PyJWTError as e:
            log.warning("rejected access token: %s", e.__class__.__name__)
            raise ServiceError(401, "Your sign-in token was rejected. Reload the page to sign in again.")
        email = claims.get("email")
        if not email:
            raise ServiceError(401, "This token has no user email (service tokens are not allowed here).")
        return await self.authorizer.resolve(email)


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
