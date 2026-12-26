"""Kernel / legal-pack app split gates.

The kernel-only app (``src.web.kernel_app``) is what FACET manages locally; it
must serve the domain-agnostic evaluation kernel and NEVER serve or import the
legal business routes (contracts / clauses / statute catalog / law workbench /
legal solution). The full deployment app (``src.web.app``) composes both.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.web.auth import logto
from src.web.deps import get_db
from src.web.kernel_app import create_app as create_kernel_app

SECRET = "kernel-split-test-secret"
_HEADERS = {
    "x-cloud-gateway-secret": SECRET,
    "x-forwarded-email": "owner@example.com",
    "x-forwarded-groups": "admin",
}
_REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def kernel_client(seeded_db, monkeypatch) -> TestClient:
    monkeypatch.setenv("AUTH_MODE", "facet")
    monkeypatch.setenv("FACET_GATEWAY_SECRET", SECRET)
    monkeypatch.delenv("CELL_GATEWAY_SECRET", raising=False)
    monkeypatch.delenv("FACET_TRUST_AUTH", raising=False)
    monkeypatch.setattr(
        logto,
        "verify_reachable",
        lambda: (_ for _ in ()).throw(AssertionError("Logto must not be probed")),
    )
    app = create_kernel_app()
    app.dependency_overrides[get_db] = lambda: seeded_db
    with TestClient(app) as client:
        yield client


def test_kernel_app_serves_kernel_routes(kernel_client: TestClient):
    assert kernel_client.get("/healthz").status_code == 200
    r = kernel_client.get("/api/rubrics", headers=_HEADERS)
    assert r.status_code == 200
    assert kernel_client.get("/api/prompts", headers=_HEADERS).status_code == 200
    assert kernel_client.get("/api/domains", headers=_HEADERS).status_code in (200, 404)
    # Kernel HTML chrome renders and hides the legal-business navigation.
    page = kernel_client.get("/rubrics", headers=_HEADERS)
    assert page.status_code == 200
    assert "事项工作台" not in page.text
    assert "/workspace" not in page.text


def test_kernel_app_has_no_legal_business_routes(kernel_client: TestClient):
    for path in (
        "/contracts",
        "/api/contracts",
        "/clauses",
        "/workspace",
        "/solution",
        "/api/solution/legal/metrics",
        "/packs",
        "/law-info",
        "/law-catalog/audit",
        "/dashboard",
    ):
        r = kernel_client.get(path, headers=_HEADERS, follow_redirects=False)
        assert r.status_code == 404, f"{path} leaked into kernel app ({r.status_code})"


def test_full_app_still_composes_legal_routes():
    # Import in a fresh interpreter so earlier tests cannot make this vacuous.
    env = {
        **os.environ,
        "AUTH_MODE": "facet",
        "FACET_GATEWAY_SECRET": SECRET,
        "PYTHONPATH": str(_REPO_ROOT),
    }
    code = (
        "import sys\n"
        "from src.web.kernel_app import create_app as kernel\n"
        "kernel_paths = set(kernel().openapi()['paths'])\n"
        "assert '/api/rubrics' in kernel_paths\n"
        "assert '/api/contracts' not in kernel_paths\n"
        "assert 'packs.legal.web' not in sys.modules, 'kernel_app must not import legal web routes'\n"
        "from src.web.app import create_app\n"
        "full_paths = set(create_app().openapi()['paths'])\n"
        "assert '/api/rubrics' in full_paths\n"
        "assert '/api/contracts' in full_paths\n"
        "assert '/api/workspace/matters' in full_paths\n"
    )
    subprocess.run([sys.executable, "-c", code], env=env, cwd=_REPO_ROOT, check=True)