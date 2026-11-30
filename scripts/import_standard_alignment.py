#!/usr/bin/env python3
"""Import external standard registry entries and ontology alignments.

Change: ``add-ontology-and-bench-standards-alignment`` (capability
``ontology-standard-alignment``). Reads a manifest of:

* ``standards`` — registry entries (id / edition / source_uri / license /
  verified_at), each registered as a KU of kind ``standard``;
* ``alignments`` — ``type:key#standard:term`` assertions, each written as a KU
  of kind ``standard-alignment`` via the kernel's single path.

Validation is the pure ``standard_alignment`` module's, so ``--dry-run`` needs no
database and prints exactly what the write would refuse. An alignment whose
standard is not registered, whose entity does not exist, or whose relation is
outside the SKOS set is reported — not silently dropped.

The shipped manifest (``data/standard_alignment/standards.json``) is an
**unverified skeleton** (`verified_at` epoch, `license` UNVERIFIED): importing it
registers the standards but they count as *stale* — i.e. they do NOT back an
external "we align to X" claim — until someone sets a real `verified_at` after
checking the standard online. That is the whole point of the honesty ledger.

Run:
    uv run python scripts/import_standard_alignment.py --dry-run
    uv run python scripts/import_standard_alignment.py --domain legal
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

DEFAULT_MANIFEST = REPO_ROOT / "data" / "standard_alignment" / "standards.json"
OPERATOR = "import:standard-alignment"

_ALIGNMENT_ATTRS = ("standard", "term", "relation", "confidence", "evidence")


def load_manifest(path: Path) -> dict:
    if not path.is_file():
        raise SystemExit(f"manifest not found at {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"manifest is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise SystemExit("manifest must be a JSON object with 'standards'/'alignments'")
    return data


def validate_manifest(data: dict) -> list[str]:
    """Every problem with the manifest, using the platform's own predicates."""
    from src.bench import standard_alignment as sa

    problems: list[str] = []
    for s in data.get("standards", []):
        for p in sa.validate_standard(s):
            problems.append(f"standard {s.get('id')!r}: {p}")
    for a in data.get("alignments", []):
        for p in sa.validate_standard_alignment(a):
            label = f"{a.get('entity_type')}:{a.get('entity_key')} -> " \
                    f"{a.get('standard')}:{a.get('term')}"
            problems.append(f"alignment {label}: {p}")
    return problems


def _alignment_key(a: dict) -> str:
    from src.bench import standard_alignment as sa

    return sa.alignment_key(
        a["entity_type"], a["entity_key"], a["standard"], a["term"]
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    ap.add_argument("--domain", default="legal")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    data = load_manifest(Path(args.manifest))
    standards = data.get("standards", [])
    alignments = data.get("alignments", [])

    problems = validate_manifest(data)
    if problems:
        print(f"{len(problems)} problem(s); nothing written:")
        for p in problems:
            print(f"  - {p}")
        return 1

    print(
        f"{len(standards)} standard(s), {len(alignments)} alignment(s) "
        f"into domain {args.domain!r}"
    )
    for s in standards:
        note = "UNVERIFIED (epoch)" if str(s.get("license")) == "UNVERIFIED" else ""
        print(f"  standard {s['id']:24s} ed.{s.get('edition'):8s} {note}")
    for a in alignments:
        print(f"  alignment {_alignment_key(a)}")

    if args.dry_run:
        print("\nDRY-RUN — nothing written.")
        return 0

    import psycopg

    from src.bench import authoring
    from src.eval import db as edb

    conn = psycopg.connect(edb._dsn(), row_factory=psycopg.rows.dict_row)
    written = {"standard": 0, "alignment": 0}
    errors: list[str] = []
    try:
        for s in standards:
            try:
                authoring.authoring_create_standard(
                    conn,
                    domain_key=args.domain,
                    standard_id=s["id"],
                    body=s.get("body") or s.get("label") or s["id"],
                    operator=OPERATOR,
                    attrs=s,
                )
                written["standard"] += 1
            except ValueError as exc:
                errors.append(f"standard {s.get('id')!r}: {exc}")
        for a in alignments:
            key = _alignment_key(a)
            attrs = {k: a[k] for k in _ALIGNMENT_ATTRS if k in a}
            try:
                authoring.authoring_create_standard_alignment(
                    conn,
                    domain_key=args.domain,
                    external_key=key,
                    body=a.get("body") or "",
                    operator=OPERATOR,
                    attrs=attrs,
                )
                written["alignment"] += 1
            except ValueError as exc:
                errors.append(f"alignment {key}: {exc}")
        conn.commit()
    finally:
        conn.close()

    print(
        f"\nwrote {written['standard']} standard(s), "
        f"{written['alignment']} alignment(s)"
    )
    if errors:
        print(f"{len(errors)} refused:")
        for e in errors:
            print(f"  - {e}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
