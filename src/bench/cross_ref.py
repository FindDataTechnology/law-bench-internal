"""Qualified cross-domain references: one syntax, one parser (change cross-domain-links).

A reference is either a local key (as today, ``stock:600519``) or qualified:
``<domain>/<key>`` — the segment before the first ``/`` must be an existing
``domains.key`` and the rest is the target domain's full external key. ``/`` is
not used by any existing key shape (keys use ``:`` and ``#``), so a key
containing ``/`` is unambiguously qualified and an unknown prefix is an error
rather than something to guess at.

Pure functions only: no DB, no IO. Callers pass the set of known domain keys.
"""

from __future__ import annotations

from typing import Iterable, Optional


class CrossRefError(ValueError):
    """A reference is malformed or names an unknown domain."""


def is_qualified(ref: str) -> bool:
    return "/" in (ref or "")


def parse_ref(ref: str, *, known_domains: Iterable[str]) -> tuple[Optional[str], str]:
    """``(scope, key)`` — ``scope`` is ``None`` for a local key.

    Raises :class:`CrossRefError` when a qualified ref names an unknown domain
    or when either half is empty.
    """
    raw = (ref or "").strip()
    if not raw:
        raise CrossRefError("empty reference")
    if "/" not in raw:
        return None, raw
    scope, _, key = raw.partition("/")
    scope, key = scope.strip(), key.strip()
    if not scope or not key:
        raise CrossRefError(f"qualified reference {ref!r} needs '<domain>/<key>'")
    known = set(known_domains)
    if scope not in known:
        raise CrossRefError(f"unknown domain {scope!r} in reference {ref!r}")
    return scope, key


def format_ref(scope: Optional[str], key: str) -> str:
    """Inverse of :func:`parse_ref` (local keys stay bare)."""
    return key if scope is None else f"{scope}/{key}"
