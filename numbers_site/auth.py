"""DEBUG auth only: template logins picked on /login/ and kept in a signed session cookie. Anyone who can reach the
server can pick any of them, which is why real data is refused on a non-loopback HOST. SSO replaces this (TODO)."""
from __future__ import annotations

import json

from fastapi import Request

from .config import Settings
from .errors import ServiceError
from .forms import norm
from .structure import StructureProvider


class Auth:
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
        return {"email": u["email"], "name": u["name"], "master": u["master"], "zoneIds": self._zone_ids(await self.structure.get(), u["zones"])}

    async def public_users(self) -> list[dict]:
        st = await self.structure.get()
        names = {z["id"]: z["name"] for z in st["zones"]}
        return [{"email": u["email"], "name": u["name"], "master": u["master"], "zones": [names[i] for i in self._zone_ids(st, u["zones"])]} for u in await self.users()]

    async def current(self, request: Request) -> dict | None:
        return await self.resolve(request.session.get("email") or self.s.debug_autologin)


async def current_user(request: Request) -> dict:
    user = await request.app.state.auth.current(request)
    if not user:
        raise ServiceError(401, "Not signed in")
    return user
