#!/usr/bin/env python3
"""Run an external benchmark suite over provided predictions → one verdict row.

Change: ``add-ontology-and-bench-standards-alignment`` (capability
``external-bench-adoption``). This runner does NOT call a model: it scores a
predictions file against the suite's gold and writes ONE row through the
existing ledger (``channel='external-suite'``, runner identity recorded). The
same predictions therefore always produce the same verdict — reproducible by
construction.

Scoring/scoring rules live in ``src/bench/external_bench.py`` (pure); this script
only does IO + the single write.

Run:
    uv run python scripts/run_external_suite.py --dry-run
    uv run python scripts/run_external_suite.py --suite ... --predictions ...
    uv run python scripts/run_external_suite.py --commercial \
        --generation-inputs prompts.json      # refuse if gold leaked into prompts
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

RUNNER_REF = "runner:external-suite"
RUNNER_VERSION = "1.0"

DEFAULT_SUITE = REPO_ROOT / "data" / "external_suite" / "example_suite.json"
DEFAULT_PREDICTIONS = REPO_ROOT / "data" / "external_suite" / "example_predictions.json"


def _load_json(path: str, label: str) -> dict:
    p = Path(path)
    if not p.is_file():
        raise SystemExit(f"{label} not found at {p}")
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"{label} is not valid JSON: {exc}") from exc


def _generation_inputs(path: str | None) -> list[str]:
    if not path:
        return []
    p = Path(path)
    if not p.is_file():
        raise SystemExit(f"generation-inputs not found at {p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return [str(x) for x in data] if isinstance(data, list) else [str(data)]
    except json.JSONDecodeError:
        return p.read_text(encoding="utf-8").splitlines()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--suite", default=str(DEFAULT_SUITE))
    ap.add_argument("--predictions", default=str(DEFAULT_PREDICTIONS))
    ap.add_argument("--generation-inputs", default=None)
    ap.add_argument("--commercial", action="store_true",
                    help="assert commercial use (refuses an uncleared license)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    suite = _load_json(args.suite, "suite")
    predictions = _load_json(args.predictions, "predictions")

    from src.bench import external_bench as eb

    try:
        run = eb.run_suite(
            suite,
            predictions,
            generation_inputs=_generation_inputs(args.generation_inputs),
            commercial=args.commercial,
        )
    except eb.ExternalSuiteError as exc:
        print(f"refused: {exc}")
        return 1

    digest = eb.suite_digest(suite)
    subject = eb.subject_of_predictions(predictions)
    for t in run["tasks"]:
        print(f"  {t['id']:14s} {t['verdict']:12s} {t['reasoning']}")
    print(f"outcome={run['outcome']} ({run['n_pass']}/{run['n_total']}) "
          f"suite_digest={digest[:16]}")

    if args.dry_run:
        print("DRY-RUN — nothing written.")
        return 0

    from src.bench import verdicts
    from src.eval import store as eval_store

    problem = verdicts.verdict_problem(
        subject_kind=subject["subject_kind"],
        subject_key=subject["subject_key"],
        subject_version=subject["subject_version"],
        ruler_kind="eval-suite",
        ruler_key=str(suite.get("name")),
        ruler_digest=digest,
        gate="all-pass",
        outcome=run["outcome"],
        channel="external-suite",
        runner_ref=RUNNER_REF,
        runner_version=RUNNER_VERSION,
    )
    if problem is not None:
        print(f"refused: {problem}")
        return 1

    existing = eval_store.find_verdict_run(
        channel="external-suite",
        ruler_digest=digest,
        subject_version=subject["subject_version"],
    )
    if existing is not None:
        print(f"幂等命中：run #{existing}（同套件 digest + 同预测已入账，不重复写）")
        return 0

    result = {
        "rubric": f"external:{suite.get('name')}@{suite.get('version')}",
        "score": run["n_pass"],
        "max_score": run["n_total"],
        "all_pass": run["outcome"] == "pass",
        "n_criteria": run["n_total"],
        "n_passed": run["n_pass"],
        "criteria_results": run["tasks"],
        "judge_model": RUNNER_REF,
    }
    run_id = eval_store.store_result(
        result,
        channel="external-suite",
        runner_ref=RUNNER_REF,
        runner_version=RUNNER_VERSION,
        subject_kind=subject["subject_kind"],
        subject_key=subject["subject_key"],
        subject_version=subject["subject_version"],
        ruler_kind="eval-suite",
        ruler_key=str(suite.get("name")),
        ruler_digest=digest,
        gate="all-pass",
        outcome=run["outcome"],
    )
    print(f"wrote verdict run #{run_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
