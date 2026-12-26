"""Shared FastAPI app scaffolding for zhiyantai's two surfaces.

The kernel app (``src.web.kernel_app``) and the full/legal deployment app
(``src.web.app``) share auth, locale middleware, error mapping and healthz but
mount different router sets. Nothing in this module imports a legal business
route module.
"""

from __future__ import annotations

import logging
from urllib.parse import quote

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.eval.manage import (
    ConflictError,
    HarborReadOnlyError,
    ManageError,
    NotFoundError,
    ValidationError,
)
from src.settings import check_auth_config, check_facet_auth_config, facet_trust_enabled

from .auth import logto
from .auth.deps import get_current_user
from .i18n import resolve_locale
from .paths import STATIC_DIR, TEMPLATES_DIR

logger = logging.getLogger(__name__)

_ERR_STATUS = [
    (NotFoundError, 404),
    (HarborReadOnlyError, 403),
    (ConflictError, 409),
    (ValidationError, 400),
]


def _make_handler(status: int):
    async def handler(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=status, content={"error": str(exc)})

    return handler


def _wants_html(request: Request) -> bool:
    """Is this a browser navigation (vs an API/script call)?"""
    if request.headers.get("sec-fetch-mode", "") == "navigate":
        return True
    accept = request.headers.get("accept", "")
    return "text/html" in accept and "application/json" not in accept


def build_web_app(*, scope: str) -> FastAPI:
    """Create the common app shell; callers mount their router set.

    ``scope`` is ``"kernel"`` or ``"full"`` and is exposed on
    ``app.state.app_scope`` so chrome templates can hide legal-business links
    on the kernel-only surface.
    """
    app = FastAPI(
        title="Evaluation Rules Manager",
        docs_url="/api/docs",
        dependencies=[Depends(get_current_user)],
    )
    app.state.app_scope = scope

    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.middleware("http")
    async def _locale_middleware(request: Request, call_next):
        lang, t = resolve_locale(request)
        request.state.lang = lang
        request.state.t = t
        response = await call_next(request)
        response.set_cookie("lang", lang, samesite="lax", max_age=60 * 60 * 24 * 365)
        return response

    for exc_cls, status in _ERR_STATUS:
        app.add_exception_handler(exc_cls, _make_handler(status))

    @app.exception_handler(ManageError)
    async def _fallback(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=500, content={"error": str(exc)})

    @app.exception_handler(StarletteHTTPException)
    async def _auth_redirect(request: Request, exc: StarletteHTTPException):
        if exc.status_code == 401 and _wants_html(request):
            return RedirectResponse(
                url=f"/auth/login?next={quote(request.url.path)}",
                status_code=302,
            )
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=getattr(exc, "headers", None),
        )

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> JSONResponse:
        payload: dict = {"status": "ok"}
        if scope == "full":
            # Retrieval counters are a legal-RAG detail; kernel stays free of it.
            try:
                from ..search.rag_tool import retrieval_stats

                payload["retrieval"] = retrieval_stats()
            except Exception:  # noqa: BLE001 - probe must not fail on extras
                pass
        return JSONResponse(payload)

    @app.on_event("startup")
    def _verify_auth_startup() -> None:
        if facet_trust_enabled():
            check_facet_auth_config()
        else:
            check_auth_config()
            logto.verify_reachable()

    return app