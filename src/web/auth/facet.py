"""FACET gateway trusted-identity channel.

FACET is the control plane in front of a local/pack zhiyantai kernel: it owns
the user session and forwards the verified identity as the same headers its
cell transport stamps (``x-forwarded-email`` / ``x-forwarded-groups``) plus the
shared ``x-cloud-gateway-secret``. This module is the ONLY reader of those
headers; every request in FACET mode must pass the constant-time secret check,
so a caller hitting the kernel directly cannot spoof an identity.

Scope mapping (fallback when the gateway does not send ``x-forwarded-scopes``):
any trusted identity gets ``content:read`` + ``content:write``; members of the
configured admin groups (``FACET_ADMIN_GROUPS``) additionally get ``admin``
(expanded to ``*`` by :func:`scopes_from_claims`). An explicit
``x-forwarded-scopes`` header, when present, is authoritative.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass, field
from typing import Mapping

from src.settings import (
    FACET_GATEWAY_SECRET_HEADER,
    facet_admin_groups,
    facet_gateway_secret,
    facet_trust_enabled,
)

from .scopes import scopes_from_claims

#: Identity headers stamped by FACET's cell/gateway transport.
EMAIL_HEADER = "x-forwarded-email"
GROUPS_HEADER = "x-forwarded-groups"
SCOPES_HEADER = "x-forwarded-scopes"
NAME_HEADER = "x-forwarded-name"
ROLE_ADMIN_HEADER = "x-forwarded-role-admin"

TRUST_CHANNEL = "facet"


@dataclass
class FacetIdentity:
    """Verified FACET identity, ready for :class:`~.deps.User` construction."""

    email: str
    name: str = ""
    groups: list[str] = field(default_factory=list)
    scopes: list[str] = field(default_factory=list)


def enabled() -> bool:
    """True when FACET trusted-identity mode is active (live env read)."""
    return facet_trust_enabled()


def _secret_matches(provided: object, expected: str) -> bool:
    if not isinstance(provided, str) or not expected:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def identity_from_headers(headers: Mapping[str, str]) -> FacetIdentity | None:
    """Return the verified identity, or ``None`` when the hop is not trusted.

    Fail-closed: missing/incorrect gateway secret, missing email, or a missing
    configured secret all yield ``None`` (the caller maps that to 401).
    """
    expected = facet_gateway_secret()
    provided = headers.get(FACET_GATEWAY_SECRET_HEADER, "")
    if not _secret_matches(provided, expected):
        return None

    email = str(headers.get(EMAIL_HEADER, "") or "").strip().lower()
    if not email:
        return None

    groups = [
        part.strip()
        for part in str(headers.get(GROUPS_HEADER, "") or "").split(",")
        if part.strip()
    ]
    explicit_scopes = str(headers.get(SCOPES_HEADER, "") or "").strip()
    if explicit_scopes:
        scopes = scopes_from_claims({"scope": explicit_scopes})
    else:
        scopes = ["content:read", "content:write"]
        admin_groups = facet_admin_groups()
        is_admin = str(headers.get(ROLE_ADMIN_HEADER, "") or "").strip() == "1" or any(
            g.lower() in admin_groups for g in groups
        )
        if is_admin:
            scopes.append("admin")
        scopes = scopes_from_claims({"scope": " ".join(scopes)})

    name = str(headers.get(NAME_HEADER, "") or "").strip() or email
    return FacetIdentity(email=email, name=name, groups=groups, scopes=scopes)
