"""Instance seeding: bulk, idempotent seeding of instance-level units.

Turns "our own data" into real knowledge units (countries, cities, laws, …)
without ever overwriting someone else's curated content. A seed unit is
identified by ``(kind, external_key)`` and carries a ``provenance`` naming its
authority (``source`` + a ``locator`` inside that source).

Three outcomes when a key already exists, decided here as pure data:

* same source   → ``idempotent`` (safe to re-write; upstream changed → new version)
* other source  → ``conflict`` (skip and report; NEVER overwrite a unit another
  source owns — that silently rewrites curated content)
* absent        → ``new``

Seeding writes via the ordinary authoring path (the caller passes the unit's
provenance through), so it inherits the event trail and vocabulary gate.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

#: Provenance pieces a seed unit must carry. ``source`` names the authority;
#: ``locator`` says where in it (row key / identifier) the unit came from.
REQUIRED_PROVENANCE = ("source", "locator")


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def validate_seed_unit(unit: Any) -> list[str]:
    """Every problem with one seed unit; empty list means valid."""
    if not isinstance(unit, dict):
        return ["seed unit must be a dict"]
    problems: list[str] = []
    for field in ("kind", "external_key"):
        if _blank(unit.get(field)):
            problems.append(f"seed unit requires a non-empty {field!r}")
    prov = unit.get("provenance")
    if not isinstance(prov, dict):
        problems.append("seed unit requires a 'provenance' object")
    else:
        for field in REQUIRED_PROVENANCE:
            if _blank(prov.get(field)):
                problems.append(f"seed unit provenance requires {field!r}")
    return problems


def composite_key(unit: Mapping[str, Any]) -> str:
    """``<kind>:<external_key>`` — the identity a seed collides on."""
    return f"{unit.get('kind')}:{unit.get('external_key')}"


def seed_plan(
    existing: Mapping[str, Mapping[str, Any]], units: Sequence[Mapping[str, Any]]
) -> dict:
    """Classify each seed unit as new / idempotent / conflict / invalid.

    ``existing`` maps ``composite_key`` → ``{"source": <source>}`` for the units
    already live in the domain.
    """
    new: list = []
    idempotent: list = []
    conflicts: list = []
    invalid: list = []
    for unit in units:
        problems = validate_seed_unit(unit)
        if problems:
            invalid.append({"unit": unit, "problems": problems})
            continue
        ck = composite_key(unit)
        source = unit["provenance"]["source"]
        if ck not in existing:
            new.append(unit)
        elif (existing[ck] or {}).get("source") == source:
            idempotent.append(unit)
        else:
            conflicts.append(
                {
                    "key": ck,
                    "existing_source": (existing[ck] or {}).get("source"),
                    "incoming_source": source,
                }
            )
    return {
        "new": new,
        "idempotent": idempotent,
        "conflicts": conflicts,
        "invalid": invalid,
    }


def empty_layer_problem(units: Sequence[Any]) -> str | None:
    """A snapshot of nothing is not a snapshot; refuse to publish an empty layer."""
    return None if units else "空层不能发布：没有任何实例的快照钉不住东西"


def snapshot_digest(units: Sequence[Mapping[str, Any]]) -> str:
    """Content-only digest of a seeded layer, via the shared kernel recipe.

    Sorted by composite key so row order in the source cannot flip the digest.
    Raises ``ValueError`` on an empty layer (same rule as publishing).
    """
    from .distribution import canonical_digest

    ordered = sorted(units, key=composite_key)
    if not ordered:
        raise ValueError(empty_layer_problem(units))
    payload = [
        {
            "kind": u.get("kind"),
            "external_key": u.get("external_key"),
            "body": u.get("body"),
        }
        for u in ordered
    ]
    return canonical_digest({"units": payload})


def reconcile_external_types(
    declared_types: Sequence[str], entries: Sequence[Mapping[str, Any]]
) -> dict:
    """Reconcile a sibling ontology's types against ours: aligned / deliberate / gap.

    Every external type must be either **aligned** (``{"type": T, "alignment":
    {"target": <our type>, ...}}``) or **deliberately not aligned** (``{"type":
    T, "deliberate": "<reason>"}``). A type that is neither is ``untreated`` — a
    gap, and ``complete`` is False. Two ontologies living side by side without
    one being accounted for is exactly what this exists to prevent.
    """
    by_type = {e.get("type"): e for e in entries if isinstance(e, Mapping)}
    aligned: list[str] = []
    deliberate: list[str] = []
    untreated: list[str] = []
    for t in declared_types:
        e = by_type.get(t)
        if e is None:
            untreated.append(t)
            continue
        alignment = e.get("alignment")
        if isinstance(alignment, Mapping) and not _blank(alignment.get("target")):
            aligned.append(t)
        elif not _blank(e.get("deliberate")):
            deliberate.append(t)
        else:
            untreated.append(t)
    return {
        "aligned": aligned,
        "deliberate": deliberate,
        "untreated": untreated,
        "complete": not untreated,
    }
