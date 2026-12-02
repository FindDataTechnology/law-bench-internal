#!/usr/bin/env python3
"""Reconcile fd-open-data concept codes into confirmed concept families.

Codes are grouped by top-level prefix (the segment before the first dot), but a
prefix only assigns a family when a human has confirmed it in
``data/observatory/fd_family_confirmation.json``. A machine/legacy family
suggestion (``attrs.family`` in the plan) is reported for review, never applied.
Every code lands in exactly one bucket:

* ``assigned`` — resolved to a confirmed family (explicit code override beats
  the prefix rule);
* ``private`` — explicitly marked branch-private and never published;
* ``unmapped`` — no confirmed family yet, listed separately so it is never
  silently guessed into a family.

``classify`` hard-asserts the partition (each code exactly once, assigned
families declared in the plan's family vocabulary) and rejects a code declared
both private and family-assigned. ``--strict`` exits non-zero while any code is
still unmapped.

Run:
    python scripts/reconcile_fd_open_data_families.py
    python scripts/reconcile_fd_open_data_families.py --strict
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PLAN = REPO_ROOT / "data" / "observatory" / "fd_observatory.json"
DEFAULT_CONFIRMATION = REPO_ROOT / "data" / "observatory" / "fd_family_confirmation.json"


def _j(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def prefix_of(code: str) -> str:
    """Top-level dotted prefix: ``area.flower.rose.planted`` -> ``area``."""
    return code.split(".", 1)[0]


def confirmed_prefix(code: str, prefix_family: dict) -> str | None:
    """Longest confirmed dotted prefix, so ``area.flower`` can refine ``area``."""
    parts = code.split(".")
    for end in range(len(parts) - 1, 0, -1):
        prefix = ".".join(parts[:end])
        if prefix in prefix_family:
            return prefix
    return None


def load_confirmation(path: Path = DEFAULT_CONFIRMATION) -> dict:
    """Human decisions: ``prefix_family`` / ``code_family`` / ``private``."""
    raw = _j(path)
    return {
        "prefix_family": dict(raw.get("prefix_family") or {}),
        "code_family": dict(raw.get("code_family") or {}),
        "private": dict(raw.get("private") or {}),
    }


def concept_codes(plan: dict) -> dict[str, str | None]:
    """Unique concept code -> its plan's suggested family (never trusted here)."""
    out: dict[str, str | None] = {}
    for u in plan.get("units", []):
        if u.get("kind") == "concept":
            out[u["external_key"]] = (u.get("attrs") or {}).get("family")
    return dict(sorted(out.items()))


def family_codes(plan: dict) -> set[str]:
    return {u["external_key"] for u in plan.get("units", []) if u.get("kind") == "family"}


def classify(plan: dict, confirmation: dict) -> dict:
    """Partition concept codes into assigned / private / unmapped, with a hard
    assertion that every code appears exactly once and assigned families exist."""
    codes = concept_codes(plan)
    families = family_codes(plan)
    prefix_family = confirmation["prefix_family"]
    code_family = confirmation["code_family"]
    private = confirmation["private"]

    assigned: dict[str, str] = {}
    private_out: dict[str, str] = {}
    unmapped: dict[str, dict] = {}
    for code, suggestion in codes.items():
        prefix = confirmed_prefix(code, prefix_family)
        if code in private:
            if code in code_family or prefix:
                raise ValueError(
                    f"{code!r} is marked private but also has a family assignment; "
                    "keep exactly one human decision")
            private_out[code] = private[code]
        elif code in code_family:
            assigned[code] = code_family[code]
        elif prefix:
            assigned[code] = prefix_family[prefix]
        else:
            unmapped[code] = {"prefix": prefix_of(code), "suggested_family": suggestion}

    for code, family in assigned.items():
        if family not in families:
            raise ValueError(
                f"{code!r} maps to unknown family {family!r}; "
                f"declared families: {sorted(families)}")

    _assert_partition(set(codes), set(assigned), set(private_out), set(unmapped))

    fam_counts: dict[str, int] = {}
    for family in assigned.values():
        fam_counts[family] = fam_counts.get(family, 0) + 1

    stale = sorted((set(code_family) | set(private)) - set(codes))
    return {
        "codes": len(codes),
        "assigned": assigned,
        "private": private_out,
        "unmapped": unmapped,
        "families": dict(sorted(fam_counts.items())),
        "stale": stale,
    }


def _assert_partition(codes: set[str], *buckets: set[str]) -> None:
    seen: set[str] = set()
    for bucket in buckets:
        overlap = seen & bucket
        if overlap:
            raise ValueError(f"codes in more than one bucket: {sorted(overlap)}")
        seen |= bucket
    missing = codes - seen
    extra = seen - codes
    if missing or extra:
        raise ValueError(f"partition mismatch: missing={sorted(missing)} extra={sorted(extra)}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", default=str(DEFAULT_PLAN))
    ap.add_argument("--confirmation", default=str(DEFAULT_CONFIRMATION))
    ap.add_argument("--strict", action="store_true",
                    help="exit 1 while any code is unmapped")
    args = ap.parse_args(argv)

    result = classify(_j(Path(args.plan)), load_confirmation(Path(args.confirmation)))
    print(f"codes={result['codes']} assigned={len(result['assigned'])} "
          f"private={len(result['private'])} unmapped={len(result['unmapped'])} "
          f"families={len(result['families'])}")
    for family, n in sorted(result["families"].items(), key=lambda x: (-x[1], x[0])):
        print(f"  family {family}: {n}")
    if result["unmapped"]:
        print("unmapped (needs human confirmation):")
        for code, meta in result["unmapped"].items():
            print(f"  {code}  prefix={meta['prefix']}  "
                  f"suggested={meta['suggested_family'] or '-'}")
    if result["stale"]:
        print(f"stale confirmations (code no longer present): {result['stale']}")
    if args.strict and result["unmapped"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
