"""Channel vocabulary + external-suite runner provenance (change
add-ontology-and-bench-standards-alignment, group 4).

Pure rules live in ``verdicts.verdict_problem``; the persistence check uses the
``empty_db`` fixture (real PostgreSQL in CI; locally the 5432 instance).
"""

from __future__ import annotations

import pytest

from src.bench import verdicts
from src.bench import template_readiness
from src.bench.distribution import with_external_provenance, canonical_digest
from src.eval import store as eval_store
from src.eval.store import ensure_schema


# ---------------------------------------------------------------- pure rules


def _base(**over):
    kwargs = {
        "subject_kind": "contract",
        "subject_key": "k",
        "subject_version": "v1",
        "ruler_kind": "eval-suite",
        "ruler_key": "CUAD",
        "ruler_digest": "sha256:abc",
        "gate": "all-pass",
        "outcome": "inconclusive",
    }
    kwargs.update(over)
    return kwargs


def test_channels_is_a_closed_set():
    assert verdicts.CHANNELS == frozenset({"text", "data", "external-suite"})


def test_unknown_channel_refused_with_members():
    problem = verdicts.verdict_problem(**_base(channel="manual"))
    assert problem is not None and "channel" in problem and "text" in problem


def test_external_suite_requires_runner_identity():
    problem = verdicts.verdict_problem(**_base(channel="external-suite"))
    assert problem is not None and "runner" in problem


def test_external_suite_with_runner_is_valid():
    problem = verdicts.verdict_problem(
        **_base(channel="external-suite", runner_ref="runner:cuad", runner_version="1.2.0")
    )
    assert problem is None


def test_text_channel_needs_no_runner():
    assert verdicts.verdict_problem(**_base(channel="text")) is None


# ---------------------------------------------------------------- persistence


@pytest.fixture()
def db_conn(empty_db):  # noqa: F811
    ensure_schema(db_path=empty_db)
    yield empty_db


def _result():
    return {
        "rubric": "external:CUAD",
        "score": 0,
        "max_score": 1,
        "all_pass": False,
        "n_criteria": 1,
        "n_passed": 0,
        "criteria_results": [{"id": "c1", "verdict": "FAIL", "reasoning": "x"}],
    }


def test_store_result_persists_external_suite_runner(db_conn):
    run_id = eval_store.store_result(
        _result(),
        db_path=db_conn,
        channel="external-suite",
        runner_ref="runner:cuad",
        runner_version="1.2.0",
        subject_kind="contract",
        subject_key="k",
        subject_version="v1",
        ruler_kind="eval-suite",
        ruler_key="CUAD",
        ruler_digest="sha256:abc",
        gate="all-pass",
        outcome="inconclusive",
    )
    assert run_id > 0
    rows = eval_store.list_runs(limit=1, db_path=db_conn)
    assert rows[0]["channel"] == "external-suite"
    assert rows[0]["runner_ref"] == "runner:cuad"
    assert rows[0]["runner_version"] == "1.2.0"
    assert rows[0]["outcome"] == "inconclusive"


def test_legacy_row_has_null_runner(db_conn):
    eval_store.store_result(_result(), db_path=db_conn)  # all defaults
    rows = eval_store.list_runs(limit=1, db_path=db_conn)
    assert rows[0]["channel"] == "text"
    assert rows[0]["runner_ref"] is None


def _template_verdict(db_conn, *, channel, outcome, runner=False):
    return eval_store.store_result(
        _result(),
        db_path=db_conn,
        channel=channel,
        runner_ref="runner:x" if runner else None,
        runner_version="1.0" if runner else None,
        subject_kind="template",
        subject_key="tpl",
        subject_version="v1",
        ruler_kind="rubric",
        ruler_key="r",
        ruler_digest="sha256:r",
        gate="no-worse",
        outcome=outcome,
    )


def test_promotion_gate_ignores_non_rubric_channels(db_conn):
    # Older rubric (text) verdict is fail; newer external-suite verdict is pass
    # with the same gate. The gate must read the rubric verdict, not the
    # external one — cross-channel conclusions are not comparable by default.
    _template_verdict(db_conn, channel="text", outcome="fail")
    _template_verdict(db_conn, channel="external-suite", outcome="pass", runner=True)
    latest = template_readiness._latest_verdict(db_conn, "tpl")
    assert latest is not None
    assert latest["channel"] == "text"
    assert latest["outcome"] == "fail"


# ------------------------------------------------------- 4.3 asset provenance


def test_external_provenance_none_leaves_manifest_unchanged():
    m = {"entities": []}
    assert with_external_provenance(m, None) is m


def test_external_provenance_requires_all_three_fields():
    with pytest.raises(ValueError, match="missing"):
        with_external_provenance({}, {"license": "MIT"})


def test_external_provenance_changes_digest_by_upstream():
    base = {"x": 1}
    a = with_external_provenance(
        base, {"license": "MIT", "provenance": "p", "upstream_pin": "1"}
    )
    b = with_external_provenance(
        base, {"license": "MIT", "provenance": "p", "upstream_pin": "2"}
    )
    assert canonical_digest(a) != canonical_digest(b)
