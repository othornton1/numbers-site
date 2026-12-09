"""ASGI app factory. Run with:  python -m numbers_site   (or: uvicorn numbers_site.main:create_app --factory)
It is a plain FastAPI app, so it can be mounted into a NiceGUI app later (see docs/DEPLOY.md)."""
from __future__ import annotations

import json
import logging
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.sessions import SessionMiddleware
from starlette.staticfiles import StaticFiles

from . import __version__
from .api import auth_router, gateway_router
from .api import debug as debug_router
from .api import router
from .auth import DebugAuth, GatewayAuth
from .config import SHARED, ROOT, Settings, load_settings
from .errors import ServiceError
from .mapping import MappingError, load_mapping
from .directory import FakeDirectory, PgDirectory
from .graph import PgGraph
from .service import Service
from .sources import make_source
from .pgstore import PgStore
from .store import Store
from .structure import StructureProvider

log = logging.getLogger("numbers_site")
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


class ConfigError(RuntimeError):
    pass


def create_app(settings: Settings | None = None) -> FastAPI:
    s = settings or load_settings()
    problems = s.problems()
    if problems:
        raise ConfigError("Configuration problems:\n - " + "\n - ".join(problems))

    try:
        mapping = load_mapping(s)
    except MappingError as e:
        raise ConfigError(f"Form mapping problem: {e}")
    source = make_source(s)
    store = PgStore(s) if s.store_kind == "postgres" else Store(s.store_file)
    structure = StructureProvider(s, PgGraph(s, source) if s.data_source == "postgres" else None)
    if s.data_source == "postgres":
        directory = PgDirectory(s, source)
    else:
        demo = json.loads((SHARED / "demo_structure.json").read_text())
        directory = FakeDirectory(a["name"] for z in demo["zones"] for a in z["areas"])
    service = Service(s, source, store, structure, mapping, directory)
    auth = GatewayAuth(s, structure) if s.auth_mode == "gateway" else DebugAuth(s, structure)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await service.ensure_ready()
        log.info("numbers-site %s up: data=%s structure=%s auth=%s debug=%s store=%s", __version__, source.name, structure.mode, s.auth_mode, s.debug,
                 "postgres" if s.store_kind == "postgres" else ("memory" if store.memory else s.store_file))
        yield
        await service.shutdown()

    app = FastAPI(title="numbers-site", version=__version__, lifespan=lifespan,
                  docs_url="/api/docs" if s.debug else None, redoc_url=None, openapi_url="/api/openapi.json" if s.debug else None)
    app.state.settings, app.state.source, app.state.store = s, source, store
    app.state.structure, app.state.service, app.state.auth, app.state.mapping = structure, service, auth, mapping

    secret = s.secret_key or secrets.token_urlsafe(48)               # signs the session cookie (template login, or the gateway hand-off)
    if not s.secret_key:
        log.warning("SECRET_KEY not set: using a throwaway key (sessions reset on restart). Fine for debugging only.")
    app.add_middleware(SessionMiddleware, secret_key=secret, session_cookie="numbers_session",
                       max_age=s.gateway_session_seconds if s.auth_mode == "gateway" else 8 * 3600, same_site="lax", https_only=s.session_https_only)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        await service.ensure_ready()
        if request.method in UNSAFE:                                        # CSRF: browsers always send Origin on cross-site writes
            origin = request.headers.get("origin", "").lower().rstrip("/")
            host = request.headers.get("host", "").lower()
            if (origin and origin.split("://", 1)[-1] != host and origin not in s.origins) or \
               (not origin and request.headers.get("sec-fetch-site") == "cross-site"):
                return JSONResponse({"error": "Cross-origin request blocked."}, status_code=403)
        resp = await call_next(request)
        h = resp.headers
        h["X-Content-Type-Options"] = "nosniff"; h["X-Frame-Options"] = "DENY"; h["Referrer-Policy"] = "same-origin"
        h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        h["Cache-Control"] = "no-store" if request.url.path.startswith("/api") else "no-cache"
        if s.session_https_only: h["Strict-Transport-Security"] = "max-age=31536000"
        return resp

    @app.exception_handler(ServiceError)
    async def _svc_err(request: Request, e: ServiceError):
        return JSONResponse({"error": e.message, "details": e.details, **e.extra}, status_code=e.status)

    @app.exception_handler(RequestValidationError)
    async def _bad_req(request: Request, e: RequestValidationError):
        return JSONResponse({"error": "Invalid request", "details": [f"{'.'.join(str(x) for x in i['loc'])}: {i['msg']}" for i in e.errors()]}, status_code=400)

    @app.exception_handler(Exception)
    async def _boom(request: Request, e: Exception):
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse({"error": str(e) if s.debug else "Server error"}, status_code=500)

    app.include_router(router)
    app.include_router(gateway_router if s.auth_mode == "gateway" else auth_router)
    if s.show_debug_endpoints:
        app.include_router(debug_router)

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "DELETE"], include_in_schema=False)
    async def _no_such_route(rest: str):
        raise ServiceError(404, "Not found")

    app.mount("/", StaticFiles(directory=str(ROOT / "public"), html=True), name="static")
    return app
