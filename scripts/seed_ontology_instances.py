#!/usr/bin/env python3
"""Seed instance-level knowledge units from an authority manifest (idempotent).

Change: ``add-ontology-and-bench-standards-alignment`` (capability
``ontology-instance-seeding``). Reads a manifest of units — each with a
``kind``, ``external_key``, ``body`` and a ``provenance`` naming its source +
locator — and writes them through the ordinary authoring path.

Conflict rule (the whole reason this is a script and not a loop over
``authoring_create_unit``): a unit whose key is already live from a DIFFERENT
source is SKIPPED and reported, never overwritten. Overwriting would silently
rewrite content another source curated.

Plan (new / idempotent / conflict / invalid) is computed by the pure
``src/bench/instance_seeding.py``; ``--dry-run`` still reads existing sources so
the plan is accurate, but writes nothing.

Run:
    uv run python scripts/seed_ontology_instances.py --manifest data/... --dry-run
    uv run python scripts/seed_ontology_instances.py --manifest data/... --domain legal
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

OPERATOR = "import:instance-seed"


def _load(path: str) -> dict:
    p = Path(path)
    if not p.is_file():
        raise SystemExit(f"manifest not found at {p}")
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"manifest is not valid JSON: {exc}") from exc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--domain", default=None, help="override manifest 'domain'")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--publish", action="store_true",
                    help="after seeding, publish the domain snapshot (empty layer refused)")
    args = ap.parse_args(argv)

    data = _load(args.manifest)
    domain = args.domain or data.get("domain")
    if not domain:
        raise SystemExit("no domain: pass --domain or set 'domain' in the manifest")
    units = data.get("units", [])

    from src.bench import instance_seeding as isd

    problems = []
    for u in units:
        for p in isd.validate_seed_unit(u):
            problems.append(f"{u.get('kind')}:{u.get('external_key')}: {p}")
    if problems:
        print(f"{len(problems)} problem(s); nothing written:")
        for p in problems:
            print(f"  - {p}")
        return 1

    import psycopg

    from src.bench import authoring
    from src.eval import db as edb

    conn = psycopg.connect(edb._dsn(), row_factory=psycopg.rows.dict_row)
    try:
        existing = authoring.authoring_instance_sources(conn, domain_key=domain)
        plan = isd.seed_plan(existing, units)
        print(
            f"domain={domain} new={len(plan['new'])} "
            f"idempotent={len(plan['idempotent'])} "
            f"conflicts={len(plan['conflicts'])}"
        )
        for c in plan["conflicts"]:
            print(
                f"  CONFLICT {c['key']}: existing source {c['existing_source']!r} "
                f"vs incoming {c['incoming_source']!r} — skipped, not overwritten"
            )

        if args.dry_run:
            print("DRY-RUN — nothing written.")
            return 0

        wrote = 0
        for u in plan["new"] + plan["idempotent"]:
            authoring.authoring_create_unit(
                conn,
                domain_key=domain,
                kind=u["kind"],
                external_key=u["external_key"],
                body=u.get("body") or u["external_key"],
                operator=OPERATOR,
                tags=u.get("tags"),
                attrs=u.get("attrs"),
                tier=u.get("tier", "raw"),
                provenance=u["provenance"],
            )
            wrote += 1
        conn.commit()
        print(f"wrote {wrote} unit(s); {len(plan['conflicts'])} conflict(s) skipped")

        if args.publish:
            from src.bench import distribution

            pub = distribution.publish_domain(
                conn, domain_key=domain, published_by=OPERATOR
            )
            print(
                f"published snapshot v{pub.get('version')} "
                f"digest {str(pub.get('digest') or '')[:12]}"
            )
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
