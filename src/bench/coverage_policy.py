"""Deliberate non-alignment policy (change ``bench-truthful-coverage``, D2).

Which entity kinds are *intentionally* not mapped to an external ontology, and
why. The policy data lives in ``packs/coverage/policy.json`` so that domain
vocabulary stays out of the kernel (``src/bench`` is gated domain-free); this
module only loads and validates it.

Rules enforced here:

1. The unit of exemption is the **kind**, never a single entity.
2. Every entry must carry a non-empty reason; a blank reason is a load error.
3. A kind that has a public ontology but is not aligned is a real gap and must
   not be listed — that is a review rule, enforced by the reviewer reading the
   file, not by code.
"""

from __future__ import annotations

import json
from pathlib import Path

_POLICY_PATH = Path(__file__).resolve().parents[2] / "packs" / "coverage" / "policy.json"


def _load() -> dict[str, dict[str, str]]:
    raw = json.loads(_POLICY_PATH.read_text(encoding="utf-8"))
    deliberate = raw.get("deliberate") or {}
    for domain, kinds in deliberate.items():
        if not isinstance(kinds, dict):
            raise ValueError(f"deliberate policy for {domain!r} must be a mapping")
        for kind, reason in kinds.items():
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError(f"deliberate policy {domain}/{kind} needs a non-empty reason")
    return deliberate


DELIBERATE: dict[str, dict[str, str]] = _load()


def reasons_for(domain_key: str) -> dict[str, str]:
    """``kind -> reason`` for a domain; empty when it declares none."""
    return dict(DELIBERATE.get(domain_key) or {})
