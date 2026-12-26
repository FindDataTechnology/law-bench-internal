"""Kernel-only FastAPI application for FACET-managed local deployment.

Run with::

    uvicorn src.web.kernel_app:app --host 127.0.0.1 --port 8010

This surface serves ONLY the domain-agnostic knowledge-evaluation kernel
(rubrics / prompts / eval / domains / distribution / assets / review). Legal
business routes live in the legal domain pack (``packs.legal.web``) and are
composed by the full app (``src.web.app``); they are physically absent from
this ASGI app's route table.

Auth: FACET trusted gateway mode (``AUTH_MODE=facet``) for local deployments,
or Logto OIDC when running standalone. Both share the same auth dependency.
"""

from __future__ import annotations

from fastapi import FastAPI

from .app_core import build_web_app
from .kernel_routes import include_kernel_routers


def create_app() -> FastAPI:
    app = build_web_app(scope="kernel")
    include_kernel_routers(app)
    return app


app = create_app()