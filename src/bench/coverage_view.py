"""One coverage number, computed one way (change ``bench-truthful-coverage``).

Every export — ``/api/v1/distribution/{domain}/standards``, the estate ledger,
the console — calls :func:`domain_coverage`; nobody re-derives the denominator.

Definition:

* **universe** = units whose kind is in the domain template's ``entity_types``,
  minus relationship kinds, minus kinds already published as typed assets
  (their versioning lives in ``asset_publications``), minus the kernel alignment
  kinds (``standard`` / ``standard-alignment`` / ``crosswalk``).
* **deliberate** = kinds listed in :mod:`coverage_policy`; reported separately and
  excluded from both denominator and gap.
* **aligned / denominator** = the SKOS-aligned entities over the remaining
  universe; ``ratio`` is ``None`` when the denominator is zero (a self-defined
  ontology such as fd-observatory is "not applicable", not 0%).
"""

from __future__ import annotations

from typing import Any

from . import coverage_policy
from . import standard_alignment as sa

NON_ENTITY_KINDS = frozenset({"standard", "standard-alignment", "crosswalk"})
BASIS = "template_entity_types"


def _template_schema(conn: Any, domain: dict) -> dict:
    row = conn.execute(
        "SELECT schema FROM ontology_templates WHERE id = %s",
        (domain.get("template_id"),),
    ).fetchone()
    if row is None:
        return {}
    schema = row["schema"] if isinstance(row, dict) else row[0]
    if isinstance(schema, str):
        import json

        schema = json.loads(schema)
    return schema or {}


def entity_kinds(conn: Any, domain: dict) -> list[str]:
    """The kinds that make up the coverage universe, in template order."""
    schema = _template_schema(conn, domain)
    declared = list(schema.get("entity_types") or [])
    rel = set(schema.get("relationship_kinds") or [])
    shelved = {
        r["asset_kind"] for r in conn.execute(
            "SELECT DISTINCT asset_kind FROM asset_publications WHERE domain_id = %s",
            (domain.get("id"),),
        ).fetchall()
    }
    return [k for k in declared if k not in rel and k not in shelved and k not in NON_ENTITY_KINDS]


def domain_coverage(conn: Any, *, domain: dict) -> dict:
    """Coverage + honesty ledger for one domain. Read-only."""
    kinds = entity_kinds(conn, domain)
    rows = conn.execute(
        "SELECT kind, external_key FROM knowledge_units "
        "WHERE namespace = %s AND (tags->>'deleted') IS NULL AND kind = ANY(%s)",
        (domain["key"], kinds),
    ).fetchall()
    entities = [sa.entity_identity(r["kind"], r["external_key"]) for r in rows]

    policy = coverage_policy.reasons_for(domain["key"])
    deliberate_map: dict[str, str] = {}
    by_kind: dict[str, int] = {}
    for r in rows:
        reason = policy.get(r["kind"])
        if reason:
            deliberate_map[sa.entity_identity(r["kind"], r["external_key"])] = reason
            by_kind[r["kind"]] = by_kind.get(r["kind"], 0) + 1

    # Deliberate entities leave the universe entirely: they are neither a gap nor
    # a denominator entry (design D2 rule 4).
    scored = [e for e in entities if e not in deliberate_map]
    ledger = sa.coverage_from_domain(
        conn, domain_key=domain["key"], entities=scored,
    )

    per_standard: dict[str, int] = {}
    for a in sa.load_alignments(conn, domain_key=domain["key"]):
        if a.get("standard") and a.get("entity") in set(entities):
            per_standard[a["standard"]] = per_standard.get(a["standard"], 0) + 1

    denominator = ledger["denominator"]  # already excludes deliberate
    return {
        "basis": BASIS,
        "aligned": len(ledger["aligned"]),
        "denominator": denominator,
        "ratio": round(ledger["coverage"], 4) if denominator else None,
        "deliberate": {"count": len(deliberate_map),
                       "by_kind": dict(sorted(by_kind.items()))},
        "unaligned_gap": sorted(ledger["unaligned"]),
        "stale": sorted(ledger["stale"]),
        "unregistered": sorted(ledger["unregistered"]),
        "per_standard": dict(sorted(per_standard.items())),
    }


def domain_ledger(conn: Any, *, domain: dict) -> dict:
    """The three-state external-alignment ledger for one domain, read-only.

    Every entity in the coverage universe lands in exactly one state:
    ``aligned`` (a live, confirmed SKOS alignment), ``intentionally_unaligned``
    (its kind is in the deliberate policy, with the reason), or ``unmapped``
    (the honest default). Counts are asserted to partition the universe.
    """
    kinds = entity_kinds(conn, domain)
    rows = conn.execute(
        "SELECT kind, external_key FROM knowledge_units "
        "WHERE namespace = %s AND (tags->>'deleted') IS NULL AND kind = ANY(%s)",
        (domain["key"], kinds),
    ).fetchall()
    entities = [sa.entity_identity(r["kind"], r["external_key"]) for r in rows]

    policy = coverage_policy.reasons_for(domain["key"])
    deliberate = {
        sa.entity_identity(r["kind"], r["external_key"]): policy[r["kind"]]
        for r in rows
        if policy.get(r["kind"])
    }
    ledger = sa.coverage_from_domain(
        conn, domain_key=domain["key"], entities=entities, deliberate=deliberate,
    )
    intentional = [
        {"entity": e, "reason": deliberate[e]}
        for e in ledger["deliberate_not_aligned"]
    ]
    counts = {
        "aligned": len(ledger["aligned"]),
        "intentionally_unaligned": len(intentional),
        "unmapped": len(ledger["unaligned"]),
    }
    total = len(entities)
    if sum(counts.values()) != total:
        raise ValueError(
            f"crosswalk ledger does not partition domain {domain['key']!r}: "
            f"{counts} vs {total} entities")
    return {"domain": domain["key"], "total": total,
            "aligned": ledger["aligned"],
            "intentionally_unaligned": intentional,
            "unmapped": ledger["unaligned"], "counts": counts}
