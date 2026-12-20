#!/usr/bin/env python3
"""Re-anchor a domain to a newer template version (superset-only, explicit).

    uv run python scripts/reanchor_domain_template.py --domain finance --to-version 4 \\
        --actor ops:finance-graph/reason [--dry-run]

``--to-template`` moves the domain onto a *different* template name (the usual
way out of a vocabulary that cannot express what the domain needs now, e.g.
``foundation-v1`` → ``foundation-v2`` or a domain template that gained an
``event_types`` closure). Version numbers are per template name, so the
"strictly forward" rule applies only within one name; across names the guard is
:func:`src.bench.workspaces.reanchor_problems` — no vocabulary narrows, the layer
may only specialise, the authority may not flip.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--domain", required=True)
    ap.add_argument("--to-version", type=int, required=True)
    ap.add_argument("--to-template", default=None,
                    help="target template NAME when moving off the anchored one "
                         "(default: stay on the same template, version bump only)")
    ap.add_argument("--actor", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    from src.bench import workspaces
    from src.eval.db import connect

    conn = connect()
    domain = workspaces.get_domain(conn, domain_key=args.domain)
    if domain is None:
        raise SystemExit(f"domain {args.domain!r} not found")
    target_name = args.to_template or domain["template_name"]
    print(f"domain {args.domain}: {domain['template_name']} "
          f"v{domain['template_version']} -> {target_name} v{args.to_version}")
    if args.dry_run:
        print("dry_run=True (no row written)")
        return 0
    out = workspaces.reanchor_template(
        conn, domain_key=args.domain, to_version=args.to_version,
        to_template=args.to_template, actor=args.actor)
    print(f"re-anchored: {out['before']} -> {out['after']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
