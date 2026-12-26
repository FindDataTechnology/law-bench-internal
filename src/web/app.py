"""Full deployment FastAPI application (kernel + legal domain pack).

Run locally with::

    uv run uvicorn src.web.app:app --reload --host 127.0.0.1 --port 8010

The kernel routes come from ``src.web.kernel_routes`` (shared with the
kernel-only app ``src.web.kernel_app``). Legal business routes are composed from
the legal domain pack via ``packs.legal.web.include_legal_routers`` — the same
pack module is what the public read-only app mounts its legal subset from.
"""

from __future__ import annotations

from fastapi import FastAPI

from .app_core import build_web_app, logger
from .kernel_routes import include_kernel_routers


def create_app() -> FastAPI:
    app = build_web_app(scope="full")
    include_kernel_routers(app)

    # Legal domain pack routes (contracts / clauses / statute catalog /
    # workbench / solution dashboard). Imported at the app edge, never by the
    # kernel app or by src/bench.
    from packs.legal.web import include_legal_routers

    include_legal_routers(app)

    @app.on_event("startup")
    def _load_tag_vocab() -> None:
        """Populate the in-memory tag vocabulary from the ``tag_dims`` table."""
        try:
            from ..clauses.tags import load_vocab_from_db

            load_vocab_from_db()
        except Exception:  # noqa: BLE001
            pass

    @app.on_event("startup")
    def _reap_stale_generation_jobs() -> None:
        """把上个进程遗留的 pending/running 生成任务收成 failed."""
        try:
            from ..eval.store import reap_stale_generation_jobs

            n = reap_stale_generation_jobs()
            if n:
                logger.warning(
                    "reaped %s stale generation job(s) from a previous process", n
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("stale generation-job sweep skipped: %s", exc)

    return app


app = create_app()