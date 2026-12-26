"""Legal domain pack web surface (legal business routes).

These routes belong to the legal vertical (contract drafting / clause corpus /
statute catalog / law workbench / legal solution dashboard). They are kept
inside the domain pack so the domain-agnostic kernel app
(``src.web.kernel_app``) never imports or serves them.

``include_legal_routers(app)`` is the one place that composes them, used by the
full deployment app (``src.web.app``) and any standalone legal product app.
"""

from __future__ import annotations

from fastapi import FastAPI

from . import (
    clauses,
    contract_context,
    contracts,
    copilot,
    dashboard,
    generation,
    law_catalog,
    law_info,
    samples,
    solution,
    workspace,
)

# Same relative order the full app used before the split.
LEGAL_ROUTERS = (
    copilot.router,
    contract_context.router,
    generation.router,
    samples.router,
    law_info.router,
    law_catalog.router,
    contracts.router,
    clauses.router,
    dashboard.router,
    workspace.router,
    workspace.api_router,
    solution.router,
)


def include_legal_routers(app: FastAPI) -> None:
    """Mount every legal business router onto ``app``."""
    for router in LEGAL_ROUTERS:
        app.include_router(router)