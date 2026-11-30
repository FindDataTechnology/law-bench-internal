#!/usr/bin/env python3
"""Materialize an observatory/business domain into 知验台 from a JSON plan.

Generalizes the one-off fdobs.py / bizobs.py scripts: the plan file names the
domain, its entity types and relationship kinds, and the units / standard
alignments / relationships to create. Every write goes through the existing
authoring API (upsert by key), so re-running fills gaps and never duplicates.

`--dry-run` prints the plan and touches no DB.

Plan shape (see data/observatory/*.json):
    domain, name, template, entity_types[], relationship_kinds[], operator,
    standards[]?, units[{kind, external_key, body, attrs?, provenance?}],
    alignments[{external_key, body, attrs}],
    relationships[{from, kind, to, body}]

Run (needs database_url; offline -- reads only repo files):
    uv run python scripts/seed_observatory_domain.py data/observatory/fd_observatory.json --dry-run
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))


def build_plan(plan: dict) -> dict:
    """Pure: dedupe units by (kind, external_key) and edges by (from,kind,to).

    Manifest-extracted data can repeat a key; the domain stores one node per
    key, so we keep the last occurrence (matching last-write-wins upsert).
    """
    units: dict[tuple, dict] = {}
    for u in plan["units"]:
        units[(u["kind"], u["external_key"])] = u
    edges: dict[tuple, dict] = {}
    for e in plan["relationships"]:
        edges[(e["from"], e["kind"], e["to"])] = e
    kinds: dict[str, int] = {}
    for (kind, _) in units:
        kinds[kind] = kinds.get(kind, 0) + 1
    return {"units": list(units.values()), "edges": list(edges.values()),
            "alignments": plan.get("alignments") or [], "kinds": kinds}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan", help="JSON plan file")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    built = build_plan(plan)
    print(f"domain={plan['domain']} units={len(built['units'])} "
          f"kinds={built['kinds']} alignments={len(built['alignments'])} "
          f"edges={len(built['edges'])}")
    if args.dry_run:
        for e in built["edges"][:5]:
            print(f"  [edge] {e['from']} -{e['kind']}-> {e['to']}")
        print("dry_run=True (no DB touched)")
        return 0

    import psycopg
    from src.eval import db as edb
    from src.eval.store import ensure_schema
    from src.bench import authoring, distribution, templates, workspaces
    from src.bench.promotion import SENSITIVITY_LEVELS
    from src.bench.tiers import TIERS

    ensure_schema()
    conn = psycopg.connect(edb._dsn(), row_factory=psycopg.rows.dict_row)
    domain, op = plan["domain"], plan["operator"]

    # 1. domain (only when absent; an existing domain keeps its schema)
    if conn.execute("SELECT 1 FROM domains WHERE key=%s", (domain,)).fetchone() is None:
        tname = plan.get("template") or f"{domain}-observer"
        trow = conn.execute("SELECT version FROM ontology_templates WHERE name=%s "
                            "ORDER BY version DESC LIMIT 1", (tname,)).fetchone()
        tver = trow["version"] if trow else templates.create_template(
            conn, name=tname, schema={
                "entity_types": plan["entity_types"], "concept_structures": {},
                "relationship_kinds": plan["relationship_kinds"],
                "tier_vocabulary": list(TIERS),
                "sensitivity_vocabulary": list(SENSITIVITY_LEVELS),
                "corpus_declaration": {"source_types": []}, "layer": "observation",
                "authority": {"kind": "platform"}}, created_by=op)["version"]
        workspaces.instantiate_domain(conn, key=domain, name=plan.get("name", domain),
            template_name=tname, template_version=tver, created_by=op)
        conn.commit()

    # 2. standards the alignments cite
    if plan.get("standards"):
        std = {e["id"]: e for e in json.loads(
            (REPO_ROOT / "data" / "standard_alignment" / "standards.json")
            .read_text(encoding="utf-8"))["standards"]}
        for sid in plan["standards"]:
            authoring.authoring_create_standard(conn, domain_key=domain, standard_id=sid,
                body=std[sid].get("label", sid), operator=op, attrs=std[sid])
        conn.commit()

    # 3. units
    for u in built["units"]:
        authoring.authoring_create_unit(conn, domain_key=domain, kind=u["kind"],
            external_key=u["external_key"], body=u["body"], operator=op,
            attrs=u.get("attrs"), provenance=u.get("provenance"))
    conn.commit()

    # 4. alignments
    for a in built["alignments"]:
        authoring.authoring_create_standard_alignment(conn, domain_key=domain,
            external_key=a["external_key"], body=a["body"], operator=op, attrs=a["attrs"])
    conn.commit()

    # 5. relationships
    edges = errs = 0
    for e in built["edges"]:
        try:
            authoring.authoring_create_relationship(conn, domain_key=domain, kind=e["kind"],
                from_key=e["from"], to_key=e["to"], body=e["body"], operator=op)
            edges += 1
        except Exception as ex:  # endpoint missing / kind refused: report, keep going
            errs += 1
            if errs <= 3:
                print("edge err", e["from"], e["kind"], e["to"], ex)
    conn.commit()

    # 6. publish
    pub = distribution.publish_domain(conn, domain_key=domain, published_by=op)
    rows = conn.execute("SELECT kind,count(*) c FROM knowledge_units WHERE namespace=%s "
                        "AND (tags->>'deleted') IS NULL GROUP BY kind ORDER BY kind",
                        (domain,)).fetchall()
    print(f"published v{pub.get('version')} digest {str(pub.get('digest'))[:10]} "
          f"edges={edges} errs={errs} kinds={ {r['kind']: r['c'] for r in rows} }")
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
