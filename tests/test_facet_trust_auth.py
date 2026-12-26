"""FACET gateway trusted-identity auth mode (local / pack deployment).

In FACET mode the Logto IdP must not be contacted at startup and the only
accepted credential is the gateway secret + forwarded identity. Mirrors the
security posture of FACET's cell transport (``server/auth.js``): wrong or
missing secret is a 401, never a fallthrough to another channel.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src.settings import ConfigError, facet_gateway_secret, facet_trust_enabled
from src.web.app import create_app
from src.web.auth import facet, logto
from src.web.deps import get_db

SECRET = "facet-test-gateway-secret"
_HEADERS = {
    "x-cloud-gateway-secret": SECRET,
    "x-forwarded-email": "Owner@Example.COM",
    "x-forwarded-groups": "users",
}


@pytest.fixture
def facet_client(seeded_db, monkeypatch) -> TestClient:
    monkeypatch.setenv("AUTH_MODE", "facet")
    monkeypatch.setenv("FACET_GATEWAY_SECRET", SECRET)
    monkeypatch.delenv("CELL_GATEWAY_SECRET", raising=False)
    monkeypatch.delenv("FACET_TRUST_AUTH", raising=False)

    def _explode():  # pragma: no cover - only fires on a regression
        raise AssertionError("Logto must not be probed in FACET auth mode")

    monkeypatch.setattr(logto, "verify_reachable", _explode)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: seeded_db
    with TestClient(app) as client:
        yield client


def test_facet_mode_requires_secret_at_startup(monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "facet")
    monkeypatch.delenv("FACET_GATEWAY_SECRET", raising=False)
    monkeypatch.delenv("CELL_GATEWAY_SECRET", raising=False)
    app = create_app()
    with pytest.raises(ConfigError):
        with TestClient(app):
            pass


def test_healthz_open_without_gateway_headers(facet_client: TestClient):
    assert facet_client.get("/healthz").status_code == 200


def test_missing_or_wrong_secret_is_401(facet_client: TestClient):
    assert facet_client.get("/api/rubrics").status_code == 401
    assert (
        facet_client.get(
            "/api/rubrics",
            headers={**_HEADERS, "x-cloud-gateway-secret": "wrong"},
        ).status_code
        == 401
    )
    # Even a previously-valid Logto cookie must not rescue a bad FACET hop.
    assert facet_client.get("/api/rubrics", headers={"x-forwarded-email": "x@y.z"}).status_code == 401


def test_trusted_identity_reads_and_writes(facet_client: TestClient):
    r = facet_client.get("/api/rubrics", headers=_HEADERS)
    assert r.status_code == 200
    # content:write granted by default -> handler runs (404 missing rubric), not 403.
    r = facet_client.patch("/api/rubrics/nope", json={"name": "x", "context": "contract", "description": None}, headers=_HEADERS)
    assert r.status_code == 404


def test_only_admin_groups_get_admin_scope(facet_client: TestClient):
    r = facet_client.delete("/api/rubrics/nope", headers=_HEADERS)
    assert r.status_code == 403
    admin_headers = {**_HEADERS, "x-forwarded-groups": "admin"}
    r = facet_client.delete("/api/rubrics/nope", headers=admin_headers)
    assert r.status_code == 404
    role_admin = {**_HEADERS, "x-forwarded-role-admin": "1"}
    assert facet_client.delete("/api/rubrics/nope", headers=role_admin).status_code == 404


def test_explicit_scopes_header_is_authoritative(facet_client: TestClient):
    ro = {**_HEADERS, "x-forwarded-scopes": "content:read"}
    assert facet_client.get("/api/rubrics", headers=ro).status_code == 200
    assert facet_client.patch("/api/rubrics/nope", json={"name": "x", "context": "contract", "description": None}, headers=ro).status_code == 403


def test_identity_headers_unit(monkeypatch):
    monkeypatch.delenv("AUTH_MODE", raising=False)
    monkeypatch.setenv("FACET_TRUST_AUTH", "1")
    monkeypatch.setenv("CELL_GATEWAY_SECRET", SECRET)
    monkeypatch.delenv("FACET_GATEWAY_SECRET", raising=False)
    assert facet_trust_enabled() is True
    assert facet_gateway_secret() == SECRET

    ident = facet.identity_from_headers(_HEADERS)
    assert ident is not None
    assert ident.email == "owner@example.com"
    assert set(ident.scopes) == {"content:read", "content:write"}

    admin = facet.identity_from_headers({**_HEADERS, "x-forwarded-groups": "owner"})
    assert admin is not None and "admin" in admin.scopes and "*" in admin.scopes

    assert facet.identity_from_headers({**_HEADERS, "x-cloud-gateway-secret": ""}) is None
    assert facet.identity_from_headers({**_HEADERS, "x-forwarded-email": ""}) is None
