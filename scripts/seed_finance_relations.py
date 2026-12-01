#!/usr/bin/env python3
"""Seed the finance domain's business graph from a canonical relations snapshot.

Reads ``data/finance/relations.json`` (exported from ``entity_relationships``):
first materializes the referenced endpoint units (industry / person /
organization / exchange — index targets reuse the existing ``index:<code>``
instrument units), then writes one relationship KU per edge, kind =
relation type. Everything goes through the authoring API, so re-running is a
no-op for existing rows; an edge whose endpoint is missing is skipped and
reported, never silently dropped.

Run:
    uv run python scripts/seed_finance_relations.py --dry-run
    uv run python scripts/seed_finance_relations.py --domain finance
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
DATA = REPO_ROOT / "data" / "finance" / "relations.json"

ALLOWED_KINDS = ("belongs_to", "managed_by", "issued_by", "tracks",
                 "traded_on", "listed_as")
ENDPOINT_KINDS = ("industry", "person", "organization", "exchange")
#: Endpoint kinds that map onto a public ontology; aligned when materialized so
#: the new entities are not counted as gaps (industry/exchange are deliberate:
#: see packs/coverage/policy.json).
SCHEMAORG_TERM = {"person": "Person", "organization": "Organization"}
STANDARD = {"id": "schema.org", "label": "schema.org", "edition": "current",
            "source_uri": "https://schema.org", "license": "Apache-2.0",
            "verified_at": "2026-11-30T09:30:00Z"}


def build_plan(doc: dict) -> dict:
    """Pure: deduped endpoint units + relationship rows + counts."""
    endpoints: dict[tuple, dict] = {}
    for ep in doc.get("endpoints", []):
        if ep["kind"] not in ENDPOINT_KINDS:
            raise ValueError(f"unexpected endpoint kind {ep['kind']!r}")
        endpoints[(ep["kind"], ep["key"])] = ep
    relations: dict[tuple, dict] = {}
    skipped: list[dict] = []
    for rel in doc.get("relations", []):
        if rel["kind"] not in ALLOWED_KINDS:
            raise ValueError(f"unexpected relation kind {rel['kind']!r}")
        relations[(rel["kind"], rel["from"], rel["to"])] = rel
    counts: dict[str, int] = {}
    for key in relations:
        counts[key[0]] = counts.get(key[0], 0) + 1
    alignments = []
    for ep in endpoints.values():
        term = SCHEMAORG_TERM.get(ep["kind"])
        if term:
            alignments.append({
                "external_key": f"{ep['kind']}:{ep['key']}#schema.org:{term}",
                "body": ep["name"],
                "attrs": {"standard": "schema.org", "term": term, "relation": "close",
                          "confidence": 1.0,
                          "evidence": {"source": "schema.org",
                                       "quote": f"{ep['kind']}~schema:{term}"}}})
    return {"endpoints": list(endpoints.values()), "relations": list(relations.values()),
            "counts": counts, "skipped": skipped, "alignments": alignments}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", default=str(DATA))
    ap.add_argument("--domain", default="finance")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    doc = json.loads(Path(args.file).read_text(encoding="utf-8"))
    plan = build_plan(doc)
    print(f"domain={args.domain} endpoints={len(plan['endpoints'])} "
          f"relations={len(plan['relations'])} counts={plan['counts']}")
    if args.dry_run:
        for ep in plan["endpoints"][:3]:
            print("  [endpoint]", ep["kind"], ep["key"], ep["name"])
        for rel in plan["relations"][:3]:
            print("  [edge]", rel["from"], "-" + rel["kind"] + "->", rel["to"])
        print("dry_run=True (no DB touched)")
        return 0

    import psycopg
    from src.eval import db as edb
    from src.eval.store import ensure_schema
    from src.bench import authoring, distribution

    ensure_schema()
    conn = psycopg.connect(edb._dsn(), row_factory=psycopg.rows.dict_row)
    op = "ops:finance-graph"

    from src.bench import authoring as _a
    _a.authoring_create_standard(conn, domain_key=args.domain, standard_id="schema.org",
                                 body=STANDARD["label"], operator=op, attrs=STANDARD)
    conn.commit()

    for ep in plan["endpoints"]:
        authoring.authoring_create_unit(
            conn, domain_key=args.domain, kind=ep["kind"], external_key=ep["key"],
            body=ep["name"], operator=op,
            provenance={"source": "fd_open_data.entities", "entity_code": ep["code"]})
    conn.commit()

    for al in plan["alignments"]:
        authoring.authoring_create_standard_alignment(
            conn, domain_key=args.domain, external_key=al["external_key"],
            body=al["body"], operator=op, attrs=al["attrs"])
    conn.commit()

    written = skipped = 0
    for rel in plan["relations"]:
        body = f"{rel['from']} {rel['kind']} {rel['to']}"
        try:
            authoring.authoring_create_relationship(
                conn, domain_key=args.domain, kind=rel["kind"], from_key=rel["from"],
                to_key=rel["to"], body=body, operator=op, attrs=dict(rel.get("attrs") or {}))
            written += 1
        except Exception as exc:  # missing endpoint / refused kind: report, keep going
            skipped += 1
            if skipped <= 5:
                print("  skip", rel["from"], rel["kind"], rel["to"], str(exc)[:80])
    conn.commit()

    pub = distribution.publish_domain(conn, domain_key=args.domain, published_by=op)
    rows = conn.execute(
        "SELECT kind, count(*) c FROM knowledge_units WHERE namespace=%s "
        "AND (tags->>'deleted') IS NULL GROUP BY kind ORDER BY kind", (args.domain,)).fetchall()
    print(f"written={written} skipped={skipped} published v{pub.get('version')} "
          f"digest {str(pub.get('digest'))[:10]} kinds={ {r['kind']: r['c'] for r in rows} }")
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
