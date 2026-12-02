#!/usr/bin/env python3
"""Materialize the fd-open-data observation domain into 知验台.

Combines two sources into one domain:

* the standards skeleton (ISO 3166 countries, GB/T 4754 industries, GB/T 2260
  provinces) — the entity instances every fd-open-data measurement is keyed on;
* the fd-open-data concept/family graph (``data/observatory/fd_observatory.json``)
  and its ``belongs_to`` edges.

Relationships that can be derived from existing fields go straight into the graph
(closed set, endpoints closed). Relationships that need human judgement — e.g.
organization→industry ``has_sector`` — are NOT written as edges: they go into the
domain's proposal inbox (``src.bench.proposals``) as pending proposals carrying
their evidence and confidence, and only a reviewer's confirmation turns one into a
live edge.

Every external key is prefixed with its kind (``place:12`` vs ``industry:12``)
because publication identity is the bare ``external_key``: the standards domain
already lost a publication to two kinds sharing code ``12``. Before touching the
DB, ``assert_unique_external_keys`` hard-gates that every key is unique across
kinds and refuses (writes nothing) on any duplicate. Seeding is idempotent
(upsert by ``(kind, external_key)``); ``--dry-run`` touches no DB.

Run (needs database_url for a real run):
    uv run python scripts/materialize_fd_open_data_ontology.py --dry-run
    uv run python scripts/materialize_fd_open_data_ontology.py --publish
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

DATA = REPO_ROOT / "data" / "standard_alignment"
DEFAULT_PLAN = REPO_ROOT / "data" / "observatory" / "fd_observatory.json"
DEFAULT_PROPOSALS = (
    REPO_ROOT / "data" / "observatory" / "fd_open_data_proposal_candidates.json")

DEFAULT_DOMAIN = "fd-open-data-ontology"
OPERATOR = "import:fd-open-data-ontology"
SOURCE_VERSION = "2026-12-02"
# In-process extraction identity: the only trust basis for `extract:` is that it is
# called in-process, so the submit below MUST pass `via=submitters.VIA_IN_PROCESS`.
PROPOSAL_SOURCE = "extract:ontology-materializer:2026-12-02"

ENTITY_TYPES = ["country", "place", "industry", "concept", "family", "organization"]
# Closed set of relationship kinds this domain may materialize. `has_sector` is in
# it because a confirmed proposal writes a live edge of that kind; a candidate is
# only ever *submitted*, so it never appears as an edge until confirmation.
RELATIONSHIP_KINDS = ["belongs_to", "has_sector"]
# Relation kinds that need human judgement: submitted as proposals, never derived.
PROPOSAL_RELATION_KINDS = ["has_sector"]


def key_of(kind: str, raw: str) -> str:
    """Kind-prefixed identity; the prefix is what keeps the key space disjoint."""
    return f"{kind}:{raw}"


def _j(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def proposal_candidates(units) -> list[dict]:
    """Deterministic candidates for judgement-required relations.

    An ``organization`` unit that carries a ``sector_code`` field yields one
    ``has_sector`` candidate pointing at the GB/T 4754 industry of that code. The
    field is *evidence*, not a verdict: the candidate is submitted for review and
    is never added to the live relationship set here.
    """
    industry_keys = {u["external_key"] for u in units if u["kind"] == "industry"}
    candidates: list[dict] = []
    for u in units:
        if u["kind"] != "organization":
            continue
        attrs = u.get("attrs") or {}
        code = attrs.get("sector_code")
        if not code:
            continue
        to_key = key_of("industry", str(code))
        if to_key not in industry_keys:
            raise ValueError(
                f"organization {u['external_key']!r} sector_code {code!r} "
                "has no industry unit")
        confidence = float(attrs.get("sector_confidence", 0.5))
        if not 0.0 <= confidence <= 1.0:
            raise ValueError(
                f"organization {u['external_key']!r} sector_confidence "
                f"{confidence!r} is outside [0, 1]")
        candidates.append({
            "kind": "has_sector",
            "from": u["external_key"],
            "to": to_key,
            "confidence": confidence,
            "evidence": {
                "from_key": u["external_key"],
                "to_key": to_key,
                "confidence": confidence,
                "source": u["provenance"]["source"],
                "locator": u["provenance"]["locator"],
                "basis": attrs.get("sector_basis", ""),
            },
        })
    return sorted(candidates, key=lambda c: (c["from"], c["to"]))


def build_plan(
    domain: str = DEFAULT_DOMAIN,
    standards_dir: Path = DATA,
    plan_path: Path = DEFAULT_PLAN,
    proposals_path: Path = DEFAULT_PROPOSALS,
) -> dict:
    """Pure: merge the standards skeleton and the fd-open-data graph.

    Units dedupe by ``(kind, prefixed key)`` (last write wins, matching the
    upsert). Relationship endpoints are resolved against the merged units and
    prefixed with the same kind so an edge can never point at a bare code.
    Judgement-required relations are returned separately as ``proposal_candidates``;
    they are never merged into ``relationships``.
    """
    iso = _j(Path(standards_dir) / "iso3166_countries.json")
    gb26 = _j(Path(standards_dir) / "gbt2260_provinces.json")
    gb47 = _j(Path(standards_dir) / "gbt4754_industries.json")
    fd = _j(plan_path)
    proposal_spec = _j(Path(proposals_path))

    units: dict[tuple[str, str], dict] = {}
    raw_kinds: dict[str, set[str]] = {}

    def add(kind: str, raw: str, body: str, source: str, locator: str,
            attrs: dict | None = None) -> None:
        raw_kinds.setdefault(raw, set()).add(kind)
        key = key_of(kind, raw)
        units[(kind, key)] = {
            "kind": kind,
            "external_key": key,
            "body": body,
            "attrs": attrs or {},
            "provenance": {
                "source": source,
                "source_version": SOURCE_VERSION,
                "locator": locator,
            },
        }

    for c in iso["countries"]:
        add("country", c["alpha2"].lower(), c["name"], "ISO-3166-1", c["alpha2"])
    for p in gb26["provinces"]:
        add("place", p["code"], p["name"], "GB-T-2260", p["code"])
    for i in gb47["industries"]:
        add("industry", i["code"], i["name"], "GB-T-4754", i["code"])
    for u in fd.get("units", []):
        add(u["kind"], u["external_key"], u.get("body") or u["external_key"],
            (u.get("provenance") or {}).get("source", "fd-open-data"),
            (u.get("provenance") or {}).get("locator", u["external_key"]),
            u.get("attrs"))
    # Proposal endpoints MUST exist before a proposal is submitted, so the
    # organizations that only appear through the proposal table are seeded here.
    for o in proposal_spec.get("organizations", []):
        add("organization", o["external_key"], o.get("body") or o["external_key"],
            (o.get("provenance") or {}).get("source", "fd-open-data-proposals"),
            (o.get("provenance") or {}).get("locator", o["external_key"]),
            o.get("attrs"))

    def resolve(raw: str) -> str:
        kinds = raw_kinds.get(raw) or set()
        if len(kinds) != 1:
            raise ValueError(
                f"relationship endpoint {raw!r} resolves to {sorted(kinds) or 'no unit'}; "
                "cannot prefix it unambiguously")
        return key_of(next(iter(kinds)), raw)

    edges: dict[tuple[str, str, str], dict] = {}
    for e in fd.get("relationships", []):
        frm, to = resolve(e["from"]), resolve(e["to"])
        edges[(frm, e["kind"], to)] = {"from": frm, "kind": e["kind"], "to": to,
                                       "body": e.get("body") or f"{frm} {e['kind']} {to}"}

    kinds: dict[str, int] = {}
    for kind, _ in units:
        kinds[kind] = kinds.get(kind, 0) + 1
    candidates = proposal_candidates(list(units.values()))
    for c in candidates:
        if c["kind"] not in PROPOSAL_RELATION_KINDS:
            raise ValueError(f"proposal candidate kind {c['kind']!r} is not a "
                             f"judgement kind {PROPOSAL_RELATION_KINDS}")
        if (c["from"], c["kind"], c["to"]) in edges:
            raise ValueError(f"proposal candidate {c['from']} {c['kind']} {c['to']} "
                             "is already a derived relationship; it must be one or "
                             "the other, never both")
    return {"domain": domain, "units": list(units.values()),
            "relationships": list(edges.values()), "kinds": kinds,
            "proposal_candidates": candidates}


def duplicate_external_keys(units) -> list[tuple[str, list[str]]]:
    """Every ``external_key`` claimed by more than one unit, with the claiming kinds."""
    kinds_by_key: dict[str, list[str]] = {}
    for u in units:
        kinds_by_key.setdefault(u["external_key"], []).append(u["kind"])
    return sorted((key, sorted(kinds)) for key, kinds in kinds_by_key.items()
                  if len(kinds) > 1)


def assert_unique_external_keys(built: dict) -> None:
    """Hard gate: publication identity is the bare ``external_key``, so it MUST be
    unique across the whole domain, not just within a kind. The ``<kind>:`` prefix
    keeps kinds apart; this catches anything that slips past it instead of
    silently publishing a collapsed identity. Called before any DB write."""
    dups = duplicate_external_keys(built["units"])
    if dups:
        detail = "; ".join(f"{key!r} claimed by {kinds}" for key, kinds in dups)
        raise ValueError(
            f"external_key collision in domain {built['domain']!r}: {detail}")


def _ensure_domain(conn, domain: str) -> None:
    from src.bench import templates, workspaces
    from src.bench.promotion import SENSITIVITY_LEVELS
    from src.bench.tiers import TIERS

    if conn.execute("SELECT 1 FROM domains WHERE key=%s", (domain,)).fetchone():
        return
    tname = f"{domain}-observer"
    trow = conn.execute("SELECT version FROM ontology_templates WHERE name=%s "
                        "ORDER BY version DESC LIMIT 1", (tname,)).fetchone()
    tver = trow["version"] if trow else templates.create_template(
        conn, name=tname, schema={
            "entity_types": ENTITY_TYPES, "concept_structures": {},
            "relationship_kinds": RELATIONSHIP_KINDS,
            "tier_vocabulary": list(TIERS),
            "sensitivity_vocabulary": list(SENSITIVITY_LEVELS),
            "corpus_declaration": {"source_types": []}, "layer": "observation",
            "authority": {"kind": "platform"}}, created_by=OPERATOR)["version"]
    workspaces.instantiate_domain(conn, key=domain, name="fd-open-data 观测",
        template_name=tname, template_version=tver, created_by=OPERATOR)
    conn.commit()


def _materialize(conn, built: dict, publish: bool) -> dict:
    from src.bench import authoring, distribution, instance_seeding as isd

    assert_unique_external_keys(built)  # fail loudly before anything is written
    domain = built["domain"]
    _ensure_domain(conn, domain)
    plan = isd.seed_plan(
        authoring.authoring_instance_sources(conn, domain_key=domain), built["units"])
    for c in plan["conflicts"]:
        print(f"  CONFLICT {c['key']}: {c['existing_source']!r} vs "
              f"{c['incoming_source']!r} — skipped, not overwritten")
    for u in plan["new"] + plan["idempotent"]:
        authoring.authoring_create_unit(
            conn, domain_key=domain, kind=u["kind"], external_key=u["external_key"],
            body=u["body"], operator=OPERATOR, attrs=u.get("attrs"),
            provenance=u["provenance"])
    conn.commit()

    edges = 0
    for e in built["relationships"]:
        authoring.authoring_create_relationship(
            conn, domain_key=domain, kind=e["kind"], from_key=e["from"],
            to_key=e["to"], body=e["body"], operator=OPERATOR)
        edges += 1
    conn.commit()

    # Judgement-required relations go to the proposal inbox only. A pending
    # proposal is not an edge: it becomes one only when a reviewer confirms it
    # through src.bench.proposals, which writes via the kernel.
    from src.bench import proposals, submitters

    proposals_created = proposals_idempotent = 0
    for c in built.get("proposal_candidates", []):
        _, created = proposals.submit(
            conn, domain_key=domain, source=PROPOSAL_SOURCE, kind=c["kind"],
            external_key=f"{c['from']}->{c['kind']}:{c['to']}",
            body=f"{c['from']} {c['kind']} {c['to']}",
            evidence=c["evidence"], impact=f"confidence={c['confidence']:.2f}",
            submitted_by=OPERATOR, with_created=True,
            via=submitters.VIA_IN_PROCESS)
        proposals_created += int(created)
        proposals_idempotent += int(not created)

    result = {"new": len(plan["new"]), "idempotent": len(plan["idempotent"]),
              "conflicts": len(plan["conflicts"]), "edges": edges,
              "proposals_created": proposals_created,
              "proposals_idempotent": proposals_idempotent}
    if publish:
        result["publication"] = distribution.publish_domain(
            conn, domain_key=domain, published_by=OPERATOR)
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--domain", default=DEFAULT_DOMAIN)
    ap.add_argument("--standards-dir", default=str(DATA))
    ap.add_argument("--plan", default=str(DEFAULT_PLAN))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--publish", action="store_true",
                    help="publish a snapshot after materializing (empty layer refused)")
    args = ap.parse_args(argv)

    built = build_plan(domain=args.domain, standards_dir=args.standards_dir,
                       plan_path=args.plan)
    print(f"domain={built['domain']} units={len(built['units'])} "
          f"kinds={built['kinds']} relationships={len(built['relationships'])} "
          f"proposals={len(built['proposal_candidates'])}")
    if args.dry_run:
        print("dry_run=True (no DB touched)")
        return 0

    import psycopg
    from psycopg.rows import dict_row

    from src.eval import db as edb
    from src.eval.store import ensure_schema

    ensure_schema()
    conn = psycopg.connect(edb._dsn(), row_factory=dict_row)
    try:
        result = _materialize(conn, built, publish=args.publish)
        print(f"materialized domain={built['domain']} new={result['new']} "
              f"idempotent={result['idempotent']} conflicts={result['conflicts']} "
              f"edges={result['edges']} proposals_created={result['proposals_created']} "
              f"proposals_idempotent={result['proposals_idempotent']}")
        pub = result.get("publication")
        if pub:
            print(f"published v{pub.get('version')} digest {str(pub.get('digest'))[:12]}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
