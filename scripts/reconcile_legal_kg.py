#!/usr/bin/env python3
"""Reconcile a sibling ontology's types against the platform's (gap = untreated).

Change: ``add-ontology-and-bench-standards-alignment`` (capability
``ontology-instance-seeding``, task 2.4). Reads a reconciliation declaration and
reports which external types (e.g. ``fd-legal-kg``'s Court/Judge/…) are aligned,
deliberately not aligned, or **untreated** (a gap). Exits non-zero when any type
is untreated — two ontologies living side by side with an unaccounted type is
the failure this guards against.

Run:
    uv run python scripts/reconcile_legal_kg.py
    uv run python scripts/reconcile_legal_kg.py --declaration path.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

DEFAULT_DECL = REPO_ROOT / "data" / "ontology_seeds" / "legal_kg_reconciliation.json"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--declaration", default=str(DEFAULT_DECL))
    args = ap.parse_args(argv)

    path = Path(args.declaration)
    if not path.is_file():
        raise SystemExit(f"declaration not found at {path}")
    data = json.loads(path.read_text(encoding="utf-8"))

    from src.bench import instance_seeding as isd

    result = isd.reconcile_external_types(
        data.get("declared_types", []), data.get("entries", [])
    )
    authority = data.get("external_authority", "?")
    print(f"external authority: {authority}")
    print(f"  aligned   ({len(result['aligned'])}): {result['aligned']}")
    print(f"  deliberate({len(result['deliberate'])}): {result['deliberate']}")
    print(f"  untreated ({len(result['untreated'])}): {result['untreated']}")
    if result["untreated"]:
        print("INCOMPLETE — every external type must be aligned or deliberately unmapped")
        return 1
    print("complete — no untreated external type")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
