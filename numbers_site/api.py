"""HTTP API. Same contract the browser frontend already uses (see docs/API.md)."""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from .auth import current_master, current_user
from .errors import ServiceError
from .util import is_date

router = APIRouter(prefix="/api")


class EntryIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    area: str = ""
    ward: str = ""
    date: str = ""
    notes: str = ""
    metrics: dict[str, dict[str, Any]] = Field(default_factory=dict)


class LoginIn(BaseModel):
    email: str


class SubmitIn(BaseModel):
    ids: list[str] | None = None


class UnlockIn(BaseModel):
    reason: str = ""


def _svc(request: Request): return request.app.state.service
def _cfg(request: Request): return request.app.state.settings


# ---- public ------------------------------------------------------------------------------------
@router.get("/health")
async def health():
    return {"ok": True}


@router.get("/ready")
async def ready(request: Request):
    ok = await request.app.state.source.ping()
    return JSONResponse({"ok": ok}, status_code=200 if ok else 503)


@router.get("/config")
async def config(request: Request):
    s = _cfg(request)
    return {"siteName": s.site_name, "siteSubtitle": s.site_subtitle, "contact": {"email": s.contact_email, "phone": s.contact_phone}, "dataSource": request.app.state.source.name, "authMode": s.auth_mode,
            "debug": s.debug, "structureSource": request.app.state.structure.mode, "timeZone": s.time_zone, "weekStartsOn": s.week_starts_on,
            **s.metrics_config}


# ---- template logins (only registered when AUTH_MODE=debug) -------------------------------------
auth_router = APIRouter(prefix="/api")


@auth_router.get("/auth/users")
async def auth_users(request: Request):
    return await request.app.state.auth.public_users()


@auth_router.post("/auth/login")
async def auth_login(body: LoginIn, request: Request):
    u = await request.app.state.auth.resolve(body.email)
    if not u:
        raise ServiceError(404, "Unknown template user.")
    request.session.clear(); request.session["email"] = u["email"]
    return {"ok": True, "email": u["email"]}


@auth_router.post("/auth/logout")
async def auth_logout(request: Request):
    request.session.clear()
    return {"ok": True}


# ---- gateway hand-off (only registered when AUTH_MODE=gateway; see docs/AUTH.md) -----------------
gateway_router = APIRouter(prefix="/api")


@gateway_router.get("/auth/callback")
async def gateway_callback(request: Request):
    """The sign-in service sends the browser here with ?token=<signed token>. We verify it, start a session and move on (303), so the
    token does not stay in the address bar. A refused token goes to the login page with the reason."""
    s, auth = _cfg(request), request.app.state.auth
    try:
        token = request.query_params.get(s.gateway_token_param, "")
        if not token:
            raise ServiceError(400, "No sign-in token came with that request.")
        auth.sign_in(request, token)
    except ServiceError as e:
        return RedirectResponse(f"/login/?error={quote(e.message)}", status_code=303)
    return RedirectResponse(s.gateway_landing, status_code=303)


@gateway_router.post("/auth/logout")
async def gateway_logout(request: Request):
    request.session.clear()
    return {"ok": True, "redirect": _cfg(request).gateway_logout_url or None}


# ---- authenticated -----------------------------------------------------------------------------
@router.get("/session")
async def session(user: dict = Depends(current_user)):
    return {"email": user["email"], "missionaryId": user.get("missionaryId"), "name": user["name"], "master": user["master"], "zones": user["zoneIds"],
            "zoneNames": user.get("zoneNames", []), "unmatchedZones": user.get("unmatchedZones", [])}


@router.get("/structure")
async def structure(request: Request, user: dict = Depends(current_user)):
    st = await request.app.state.structure.get()
    zones = [z for z in st["zones"] if z["id"] in user["zoneIds"]]
    wards = {w for z in zones for a in z["areas"] for w in a["wards"]}
    stakes = [{**k, "wards": [w for w in k["wards"] if w in wards]} for k in st["stakes"]]
    return {"zones": zones, "stakes": [k for k in stakes if k["wards"]]}


@router.get("/zones/{zone}/entries")
async def list_entries(zone: str, request: Request, user: dict = Depends(current_user)):
    frm, to = request.query_params.get("from", ""), request.query_params.get("to", "")
    _svc(request).assert_zone(user, zone)
    if not is_date(frm) or not is_date(to) or frm > to:
        raise ServiceError(400, "from/to must be YYYY-MM-DD dates.")
    if (int(to[:4]) - int(frm[:4])) > 1:
        raise ServiceError(400, "Date range too large.")
    return await _svc(request).list(zone, frm, to)


@router.post("/zones/{zone}/entries")
async def create_entry(zone: str, body: EntryIn, request: Request, user: dict = Depends(current_user)):
    return await _svc(request).create(user, zone, body.model_dump())


@router.put("/entries/{entry_id:path}")
async def save_entry(entry_id: str, body: EntryIn, request: Request, user: dict = Depends(current_user)):
    return await _svc(request).save(user, entry_id, body.model_dump())


@router.delete("/entries/{entry_id:path}")
async def delete_entry(entry_id: str, request: Request, user: dict = Depends(current_user)):
    await _svc(request).remove(user, entry_id)
    return {"ok": True}


@router.post("/zones/{zone}/weeks/{week}/submit")
async def submit_week(zone: str, week: str, body: SubmitIn, request: Request, user: dict = Depends(current_user)):
    return await _svc(request).submit(user, zone, week, body.ids)


@router.post("/zones/{zone}/weeks/{week}/unlock")
async def unlock_week(zone: str, week: str, body: UnlockIn, request: Request, user: dict = Depends(current_user)):
    return await _svc(request).unlock(user, zone, week, body.reason)


# ---- debug (DEBUG_ENDPOINTS=1) -----------------------------------------------------------------
debug = APIRouter(prefix="/api/debug", dependencies=[Depends(current_master)])   # raw data: admins only


@debug.get("/status")
async def dbg_status(request: Request):
    s, st = _cfg(request), request.app.state
    out: dict = {"dataSource": st.source.name, "structureSource": st.structure.mode, "formIdConfigured": bool(s.weekly_form_id),
                 "formIdHint": (s.weekly_form_id[:4] + "…" + s.weekly_form_id[-4:]) if s.weekly_form_id else "",
                 "storeIsMemory": st.store.memory, "overlayRecords": st.store.count(), "workers": s.workers}
    try: out["source"] = await st.source.stats()
    except ServiceError as e: out["sourceError"] = e.message
    try: out["zones"] = [{"id": z["id"], "name": z["name"], "areas": len(z["areas"])} for z in (await st.structure.get())["zones"]]
    except Exception as e: out["structureError"] = str(e)
    return out


@debug.get("/raw")
async def dbg_raw(request: Request, days: int = 30, limit: int = 10):
    rows = await request.app.state.source.recent(days, min(limit, 200))
    return [{"payload": r["payload"], "submittedAt": str(r["submittedAt"])} for r in rows]


@debug.get("/unmatched")
async def dbg_unmatched(request: Request, days: int = 60):
    return await _svc(request).unmatched(days)


@debug.get("/form")
async def dbg_form(request: Request, days: int = 60):
    return await _svc(request).form_report(days)


@debug.get("/mapping")
async def dbg_mapping(request: Request):
    st = await request.app.state.structure.get()
    return {"mapping": request.app.state.mapping.describe(), "issues": st.get("issues", []),
            "zones": [{"id": z["id"], "name": z["name"], "areas": len(z["areas"]), "wards": len({w for a in z["areas"] for w in a["wards"]})} for z in st["zones"]],
            "stakes": [{"id": k["id"], "name": k["name"], "wards": len(k["wards"])} for k in st["stakes"]]}


@debug.get("/audit")
async def dbg_audit(request: Request):
    return request.app.state.store.audit_log(200)
