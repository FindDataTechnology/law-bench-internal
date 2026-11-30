#!/usr/bin/env python3
"""Print a domain's standard-alignment coverage/honesty ledger (machine read face).

Change: ``add-ontology-and-bench-standards-alignment`` (capability
``ontology-standard-alignment``, task 1.4). Reads the domain's ``standard`` and
``standard-alignment`` units and the caller-supplied entity universe; prints
aligned / deliberate / unaligned / low_confidence / stale / unregistered and the
coverage fraction. This is the read face the console can call; keeping the logic
in ``src/bench/standard_alignment.py`` means the console and this CLI cannot
disagree.

Run:
    uv run python scripts/standard_alignment_coverage.py --domain legal \\
        --entities-file entities.json [--threshold 0.5] [--max-age-days 365]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))


def _entities(path: str | None) -> list[str] | None:
    if not path:
        return None
    p = Path(path)
    if not p.is_file():
        raise SystemExit(f"entities file not found at {p}")
    data = json.loads(p.read_text(encoding="utf-8"))
    return [str(x) for x in data] if isinstance(data, list) else [str(data)]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--domain", default="legal")
    ap.add_argument("--entities-file", default=None)
    ap.add_argument("--threshold", type=float, default=None)
    ap.add_argument("--max-age-days", type=float, default=None)
    args = ap.parse_args(argv)

    import psycopg

    from src.bench import standard_alignment as sa
    from src.eval import db as edb

    conn = psycopg.connect(edb._dsn(), row_factory=psycopg.rows.dict_row)
    try:
        entities = _entities(args.entities_file)
        if entities is None:
            # No universe supplied: cover the entities that at least have an
            # alignment, and say so — do not pretend this is domain-wide.
            al = sa.load_alignments(conn, domain_key=args.domain)
            entities = sorted({a["entity"] for a in al})
            print("(no --entities-file: denominator = entities that have an alignment)")
        ledger = sa.coverage_from_domain(
            conn,
            domain_key=args.domain,
            entities=entities,
            threshold=args.threshold,
            max_age_days=args.max_age_days,
        )
    finally:
        conn.close()

    print(f"domain={args.domain} coverage={ledger['coverage']:.3f} "
          f"({len(ledger['aligned'])}/{ledger['denominator']})")
    for k in ("aligned", "deliberate_not_aligned", "unaligned",
              "low_confidence", "stale", "unregistered"):
        print(f"  {k:22s} {len(ledger[k]):3d}  {ledger[k]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
