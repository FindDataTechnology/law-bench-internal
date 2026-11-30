#!/usr/bin/env python3
"""Seed the finance domain's real instrument instances from a data snapshot.

Reads ``data/finance/instruments.json`` (exported from the canonical
``entities`` table: stocks / funds / indices) and, in the target domain:

1. registers FIBO;
2. creates one ``instrument`` KU per row (key ``<type>:<code>`` — the type
   prefix is required: 143 codes are shared between a stock and a fund);
3. aligns each instrument to its FIBO class by type (stock ->
   EquityInstrument, fund -> PackagedFinancialProduct); indices are left
   unaligned and count as the honest gap;
4. publishes the domain snapshot (digest-idempotent).

All writes go through the authoring API, so re-running fills gaps and never
duplicates. ``--dry-run`` prints the plan and touches no DB.

Run:
    uv run python scripts/seed_finance_instruments.py --dry-run
    uv run python scripts/seed_finance_instruments.py --domain finance
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
DATA = REPO_ROOT / "data" / "finance" / "instruments.json"

FIBO_BY_TYPE = {"stock": "EquityInstrument", "fund": "PackagedFinancialProduct"}
STANDARDS = {
    "FIBO": {"id": "FIBO", "label": "FIBO", "edition": "current",
             "source_uri": "https://spec.edmcouncil.org/fibo/", "license": "MIT",
             "verified_at": "2026-11-30T09:30:00Z"},
}


def build_plan(doc: dict) -> dict:
    """Pure: units + alignments + counts."""
    units, alignments = [], []
    counts: dict[str, int] = {}
    for it in doc["instruments"]:
        key = it["key"]
        counts[it["type"]] = counts.get(it["type"], 0) + 1
        units.append({"kind": "instrument", "external_key": key, "body": it["name"],
                      "attrs": it["attrs"],
                      "provenance": {"source": "fd-open-data canonical entities",
                                     "locator": f"entities/{it['type']}/{it['code']}"}})
        term = FIBO_BY_TYPE.get(it["type"])
        if term:
            alignments.append({
                "external_key": f"instrument:{key}#FIBO:{term}",
                "body": it["name"],
                "attrs": {"standard": "FIBO", "term": term, "relation": "close",
                          "confidence": 1.0,
                          "evidence": {"source": "FIBO",
                                       "quote": f"{it['type']}~FIBO:{term}"}}})
    return {"units": units, "alignments": alignments, "counts": counts}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", default=str(DATA))
    ap.add_argument("--domain", default="finance")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    doc = json.loads(Path(args.file).read_text(encoding="utf-8"))
    plan = build_plan(doc)
    print(f"domain={args.domain} instruments={len(plan['units'])} "
          f"counts={plan['counts']} alignments={len(plan['alignments'])}")
    if args.dry_run:
        for u in plan["units"][:3]:
            print("  [plan]", u["external_key"], u["body"])
        print("dry_run=True (no DB touched)")
        return 0

    import psycopg
    from src.eval import db as edb
    from src.eval.store import ensure_schema
    from src.bench import authoring, distribution

    ensure_schema()
    conn = psycopg.connect(edb._dsn(), row_factory=psycopg.rows.dict_row)
    op = "ops:finance-instruments"
    for sid, attrs in STANDARDS.items():
        authoring.authoring_create_standard(conn, domain_key=args.domain, standard_id=sid,
                                            body=attrs["label"], operator=op, attrs=attrs)
    conn.commit()
    for u in plan["units"]:
        authoring.authoring_create_unit(conn, domain_key=args.domain, kind=u["kind"],
                                        external_key=u["external_key"], body=u["body"],
                                        operator=op, attrs=u["attrs"],
                                        provenance=u["provenance"])
    conn.commit()
    for a in plan["alignments"]:
        authoring.authoring_create_standard_alignment(conn, domain_key=args.domain,
                                                      external_key=a["external_key"],
                                                      body=a["body"], operator=op, attrs=a["attrs"])
    conn.commit()
    pub = distribution.publish_domain(conn, domain_key=args.domain, published_by=op)
    rows = conn.execute("SELECT kind,count(*) c FROM knowledge_units WHERE namespace=%s "
                        "AND (tags->>'deleted') IS NULL GROUP BY kind ORDER BY kind",
                        (args.domain,)).fetchall()
    print(f"published v{pub.get('version')} digest {str(pub.get('digest'))[:10]} "
          f"kinds={ {r['kind']: r['c'] for r in rows} }")
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
