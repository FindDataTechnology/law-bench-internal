"""Domain-agnostic kernel router set.

Only evaluation rules, prompts, domain workspaces / console, distribution,
asset transfer and human review live here. Legal business routes
(contracts / clauses / statute catalog / law workbench / legal solution) stay
inside ``packs.legal.web`` and are NEVER imported by this module.
"""

from __future__ import annotations

from fastapi import FastAPI

from .routes import (
    admin,
    api,
    asset_api,
    asset_transfer,
    auth,
    authoring,
    console,
    distribution,
    pages,
    promotion,
    review,
    search,
)

KERNEL_ROUTERS = (
    api.router,
    admin.router,
    authoring.router,
    auth.router,
    pages.router,
    search.router,
    review.router,
    promotion.router,
    distribution.router,
    asset_api.router,
    asset_transfer.router,
    console.read_only_router,
    console.write_router,
)


def include_kernel_routers(app: FastAPI) -> None:
    """Mount the domain-agnostic kernel routers onto ``app``."""
    for router in KERNEL_ROUTERS:
        app.include_router(router)