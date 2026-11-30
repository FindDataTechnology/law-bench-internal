#!/usr/bin/env python3
"""Append a new template version by adding vocabulary (superset only).

Reads the current latest version of a template, adds the requested entity types
and relationship kinds, and writes ``max(version)+1`` through
``templates.update_template`` (which refuses in-place edits of external
vocabularies and layer changes).

    uv run python scripts/upgrade_template.py --name finance-market \\
        --add-entity-types industry,exchange \\
        --add-relationship-kinds belongs_to,managed_by,tracks,traded_on \\
        --actor ops:finance-graph/reason --dry-run
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True)
    ap.add_argument("--add-entity-types", default="")
    ap.add_argument("--add-relationship-kinds", default="")
    ap.add_argument("--actor", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    from src.bench import templates
    from src.eval.db import connect

    conn = connect()
    current = templates.get_template(conn, name=args.name)
    if current is None:
        raise SystemExit(f"template {args.name!r} not found")
    schema = dict(current["schema"])
    add_et = [x.strip() for x in args.add_entity_types.split(",") if x.strip()]
    add_rk = [x.strip() for x in args.add_relationship_kinds.split(",") if x.strip()]
    next_et = list(dict.fromkeys(list(schema.get("entity_types") or []) + add_et))
    next_rk = list(dict.fromkeys(list(schema.get("relationship_kinds") or []) + add_rk))
    new_schema = {**schema, "entity_types": next_et, "relationship_kinds": next_rk}
    print(f"template {args.name} v{current['version']} -> adding "
          f"entity_types={add_et} relationship_kinds={add_rk}")
    if args.dry_run:
        print("dry_run=True (no row written)")
        return 0
    from src.bench import template_readiness
    created = template_readiness.promote_template_via_gate(
        conn, name=args.name, schema=new_schema, created_by=args.actor)
    print(f"wrote v{created['version']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
