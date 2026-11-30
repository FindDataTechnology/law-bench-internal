"""Pure unit tests for src/bench/external_bench.py (change
add-ontology-and-bench-standards-alignment, capability external-bench-adoption)."""

from __future__ import annotations

import json
import pathlib

import pytest

from src.bench import external_bench as eb

_ROOT = pathlib.Path(__file__).resolve().parents[1]


def _suite(**over):
    base = {
        "name": "CUAD-lite",
        "version": "1.0",
        "license": "MIT",
        "provenance": "github.com/example/cuad@abc123",
        "upstream_pin": "abc123",
        "tasks": [
            {"id": "t1", "scorer": "exact", "gold": "Party A"},
            {"id": "t2", "scorer": "contains", "gold": "三十日"},
        ],
    }
    base.update(over)
    return base


def test_valid_suite_has_no_problems():
    assert eb.validate_external_suite(_suite()) == []


def test_missing_license_provenance_pin_are_named():
    problems = eb.validate_external_suite(
        _suite(license="", provenance="", upstream_pin="")
    )
    joined = " ".join(problems)
    for f in ("license", "provenance", "upstream_pin"):
        assert f in joined


def test_unknown_scorer_and_duplicate_id_and_missing_gold():
    problems = eb.validate_external_suite(
        _suite(
            tasks=[
                {"id": "x", "scorer": "rouge", "gold": "a"},
                {"id": "x", "scorer": "exact", "gold": ""},
            ]
        )
    )
    joined = " ".join(problems)
    assert "rouge" in joined
    assert "duplicated" in joined
    assert "gold" in joined


def test_empty_tasks_refused():
    assert any("tasks" in p for p in eb.validate_external_suite(_suite(tasks=[])))


def test_license_problem_only_blocks_commercial_uncleared():
    assert eb.license_problem({"license": "MIT"}, commercial=True) is None
    assert eb.license_problem({"license": "UNVERIFIED"}, commercial=False) is None
    assert eb.license_problem({"license": "UNVERIFIED"}, commercial=True) is not None


def test_score_exact_and_contains_are_normalized():
    assert eb.score_task({"id": "a", "scorer": "exact", "gold": "Party  A"}, " party a ") == "pass"
    assert eb.score_task({"id": "b", "scorer": "contains", "gold": "三十日"}, "期限为三十日内") == "pass"
    assert eb.score_task({"id": "c", "scorer": "exact", "gold": "x"}, "y") == "fail"


def test_score_task_raises_on_unknown_scorer():
    with pytest.raises(eb.ExternalSuiteError):
        eb.score_task({"id": "a", "scorer": "rouge", "gold": "x"}, "x")


def test_aggregate_outcome_precedence():
    assert eb.aggregate_outcome(["pass", "pass"]) == "pass"
    assert eb.aggregate_outcome(["pass", "inconclusive"]) == "inconclusive"
    assert eb.aggregate_outcome(["inconclusive", "fail"]) == "fail"
    assert eb.aggregate_outcome([]) == "inconclusive"


def test_run_suite_turns_scorer_exception_into_inconclusive(monkeypatch):
    suite = _suite()

    def boom(task, pred):
        raise eb.ExternalSuiteError("scorer timeout")

    monkeypatch.setattr(eb, "score_task", boom)
    run = eb.run_suite(suite, {"t1": "a", "t2": "b"})
    assert all(t["verdict"] == "INCONCLUSIVE" for t in run["tasks"])
    assert run["outcome"] == "inconclusive"


def test_gold_isolation_flags_leaked_gold():
    suite = _suite()
    assert eb.gold_isolation_problem(suite, ["prompt about something else"]) is None
    leak = eb.gold_isolation_problem(suite, ["the answer is 三十日 here"])
    assert leak is not None and "隔离" in leak


def test_validate_predictions_coverage():
    suite = _suite()
    assert eb.validate_predictions(suite, {"t1": "a", "t2": "b"}) == []
    problems = eb.validate_predictions(suite, {"t1": "a"})
    assert any("missing" in p for p in problems)
    problems = eb.validate_predictions(suite, {"t1": "a", "t2": "b", "zzz": "c"})
    assert any("unknown" in p for p in problems)


def test_suite_digest_is_order_independent():
    a = _suite()
    b = _suite(tasks=list(reversed(_suite()["tasks"])))
    assert eb.suite_digest(a) == eb.suite_digest(b)


def test_suite_digest_changes_with_upstream_pin():
    assert eb.suite_digest(_suite()) != eb.suite_digest(_suite(upstream_pin="other"))


# ---------------------------------------------------------------- writes a row


@pytest.fixture()
def db_conn(empty_db):  # noqa: F811
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    yield empty_db


def test_run_suite_writes_one_verdict_row(db_conn):
    from src.bench import verdicts
    from src.eval import store as eval_store

    suite = json.loads(
        (_ROOT / "data" / "external_suite" / "example_suite.json").read_text()
    )
    preds = json.loads(
        (_ROOT / "data" / "external_suite" / "example_predictions.json").read_text()
    )
    run = eb.run_suite(suite, preds)
    assert run["outcome"] == "pass"
    digest = eb.suite_digest(suite)
    subject = eb.subject_of_predictions(preds)

    assert (
        verdicts.verdict_problem(
            subject_kind=subject["subject_kind"],
            subject_key=subject["subject_key"],
            subject_version=subject["subject_version"],
            ruler_kind="eval-suite",
            ruler_key=suite["name"],
            ruler_digest=digest,
            gate="all-pass",
            outcome=run["outcome"],
            channel="external-suite",
            runner_ref="runner:external-suite",
            runner_version="1.0",
        )
        is None
    )

    run_id = eval_store.store_result(
        {
            "rubric": f"external:{suite['name']}@{suite['version']}",
            "score": run["n_pass"],
            "max_score": run["n_total"],
            "all_pass": True,
            "n_criteria": run["n_total"],
            "n_passed": run["n_pass"],
            "criteria_results": run["tasks"],
        },
        db_path=db_conn,
        channel="external-suite",
        runner_ref="runner:external-suite",
        runner_version="1.0",
        subject_kind=subject["subject_kind"],
        subject_key=subject["subject_key"],
        subject_version=subject["subject_version"],
        ruler_kind="eval-suite",
        ruler_key=suite["name"],
        ruler_digest=digest,
        gate="all-pass",
        outcome=run["outcome"],
    )
    assert run_id > 0
    row = eval_store.list_runs(limit=1, db_path=db_conn)[0]
    assert row["channel"] == "external-suite"
    assert row["ruler_digest"] == digest
    assert row["outcome"] == "pass"
    # Idempotency key resolves to the same run for a replay.
    assert (
        eval_store.find_verdict_run(
            channel="external-suite",
            ruler_digest=digest,
            subject_version=subject["subject_version"],
            db_path=db_conn,
        )
        == run_id
    )
