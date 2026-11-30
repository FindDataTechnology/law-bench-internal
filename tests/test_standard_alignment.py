"""Unit tests for src/bench/standard_alignment.py — pure, no database.

Covers the rules the spec pins: closed SKOS set, mandatory evidence, registry
required fields, fail-closed confidence, stale/unregistered not counting toward
coverage, deliberate-not-aligned kept separate from the gap, and the two-way
declared-vs-landed diff.
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
from datetime import datetime, timezone

from src.bench import standard_alignment as sa


def _entry(**over):
    base = {
        "id": "GB-T-4754",
        "edition": "2017",
        "source_uri": "https://std.example/gb-t-4754",
        "license": "reference-only",
        "verified_at": "2026-11-30T00:00:00Z",
    }
    base.update(over)
    return base


# ------------------------------------------------------------------ registry


def test_validate_standard_rejects_missing_required_fields():
    problems = sa.validate_standard({"id": "X"})
    joined = " ".join(problems)
    for field in ("edition", "source_uri", "license", "verified_at"):
        assert field in joined


def test_validate_standard_rejects_bad_timestamp():
    problems = sa.validate_standard(_entry(verified_at="last tuesday"))
    assert any("verified_at" in p and "ISO-8601" in p for p in problems)


def test_validate_standard_accepts_complete_entry():
    assert sa.validate_standard(_entry()) == []


def test_registry_stale_missing_verified_at_is_stale():
    assert sa.registry_stale({"id": "X"}) is not None


def test_registry_stale_no_expiry_declared_is_not_stale():
    # max_age_days=None means the domain declared no expiry.
    assert sa.registry_stale(_entry(), max_age_days=None) is None


def test_registry_stale_older_than_window():
    now = datetime(2026, 12, 31, tzinfo=timezone.utc)
    stale = sa.registry_stale(_entry(), max_age_days=30, now=now)
    assert stale is not None and "older than" in stale


# ----------------------------------------------------------------- alignment


def test_relation_out_of_closed_set_is_refused_with_members():
    problems = sa.validate_standard_alignment(
        {"standard": "S", "term": "T", "relation": "identical", "evidence": "x"}
    )
    assert any("exact" in p for p in problems)  # lists the closed set


def test_relation_in_closed_set_passes():
    problems = sa.validate_standard_alignment(
        {"standard": "S", "term": "T", "relation": "exact", "evidence": "x"}
    )
    assert problems == []


def test_evidence_is_mandatory_and_empty_container_refused():
    for evidence in (None, "", {}, []):
        problems = sa.validate_standard_alignment(
            {"standard": "S", "term": "T", "relation": "exact", "evidence": evidence}
        )
        assert any("evidence" in p for p in problems), evidence


def test_confidence_must_be_in_unit_interval():
    problems = sa.validate_standard_alignment(
        {
            "standard": "S",
            "term": "T",
            "relation": "close",
            "evidence": "x",
            "confidence": 1.5,
        }
    )
    assert any("confidence" in p for p in problems)


def test_alignment_key_shape_and_entity_of():
    key = sa.alignment_key("instrument", "equity", "FIBO", "Share")
    assert key == "instrument:equity#FIBO:Share"
    assert sa.entity_of(key) == "instrument:equity"


def test_alignment_key_requires_every_part():
    for args in [("", "k", "s", "t"), ("t", "", "s", "t"), ("t", "k", "", "t")]:
        try:
            sa.alignment_key(*args)
        except sa.StandardAlignmentError:
            continue
        raise AssertionError(f"expected refusal for {args}")


def test_is_confirmed_fails_closed_without_confidence():
    assert sa.is_confirmed({}, threshold=0.5) is False
    assert sa.is_confirmed({"confidence": 0.9}, threshold=0.5) is True
    assert sa.is_confirmed({"confidence": 0.4}, threshold=0.5) is False


# -------------------------------------------------------------------- ledger


def _reg():
    return {"GB-T-4754": _entry()}


def test_effective_state_precedence():
    kwargs = {"registry": _reg(), "threshold": 0.5, "max_age_days": None}
    # unregistered
    assert (
        sa.effective_state(
            {"standard": "NOPE", "confidence": 0.9}, **kwargs
        )
        == "unregistered"
    )
    # low confidence on a live standard
    assert (
        sa.effective_state(
            {"standard": "GB-T-4754", "confidence": 0.1}, **kwargs
        )
        == "low_confidence"
    )
    # aligned
    assert (
        sa.effective_state(
            {"standard": "GB-T-4754", "confidence": 0.9}, **kwargs
        )
        == "aligned"
    )
    # stale standard
    stale_kwargs = dict(kwargs)
    stale_kwargs["max_age_days"] = 1
    later = datetime(2027, 1, 1, tzinfo=timezone.utc)
    assert (
        sa.effective_state(
            {"standard": "GB-T-4754", "confidence": 0.9},
            now=later,
            **{k: v for k, v in stale_kwargs.items()},
        )
        == "stale"
    )


def test_many_alignments_per_entity_count_once():
    ledger = sa.coverage_ledger(
        ["a", "b"],
        alignments=[
            {"entity": "a", "standard": "GB-T-4754", "relation": "exact", "confidence": 0.9},
            {"entity": "a", "standard": "GB-T-4754", "relation": "related", "confidence": 0.9},
            {"entity": "b", "standard": "GB-T-4754", "relation": "close", "confidence": 0.9},
        ],
        registry=_reg(),
        threshold=0.5,
        max_age_days=None,
    )
    assert ledger["aligned"] == ["a", "b"]
    assert ledger["coverage"] == 1.0


def test_low_confidence_excluded_but_reported_separately():
    ledger = sa.coverage_ledger(
        ["a", "b"],
        alignments=[
            {"entity": "a", "standard": "GB-T-4754", "relation": "exact", "confidence": 0.9},
            {"entity": "b", "standard": "GB-T-4754", "relation": "close", "confidence": 0.2},
        ],
        registry=_reg(),
        threshold=0.5,
        max_age_days=None,
    )
    assert ledger["aligned"] == ["a"]
    assert ledger["coverage"] == 0.5
    assert ledger["low_confidence"] == ["b"]
    # b is still reported as unaligned too (it is not aligned yet)
    assert "b" in ledger["unaligned"]


def test_stale_standard_does_not_count():
    ledger = sa.coverage_ledger(
        ["a"],
        alignments=[
            {"entity": "a", "standard": "GB-T-4754", "relation": "exact", "confidence": 0.9},
        ],
        registry=_reg(),
        threshold=0.5,
        max_age_days=1,
        now=datetime(2027, 6, 1, tzinfo=timezone.utc),
    )
    assert ledger["aligned"] == []
    assert ledger["coverage"] == 0.0
    assert ledger["stale"] == ["a"]


def test_deliberate_not_aligned_is_separate_from_gap():
    ledger = sa.coverage_ledger(
        ["a", "b"],
        alignments=[
            {"entity": "a", "standard": "GB-T-4754", "relation": "exact", "confidence": 0.9},
        ],
        deliberate={"b": "instrument belongs to the industry layer, not the foundation"},
        registry=_reg(),
        threshold=0.5,
        max_age_days=None,
    )
    assert ledger["aligned"] == ["a"]
    assert ledger["deliberate_not_aligned"] == ["b"]
    assert ledger["unaligned"] == []  # b is not counted as a gap


def test_unaligned_gap_when_neither_aligned_nor_deliberate():
    ledger = sa.coverage_ledger(
        ["a", "b", "c"],
        alignments=[
            {"entity": "a", "standard": "GB-T-4754", "relation": "exact", "confidence": 0.9},
        ],
        deliberate={"c": "intentionally unmapped"},
        registry=_reg(),
        threshold=0.5,
        max_age_days=None,
    )
    assert ledger["aligned"] == ["a"]
    assert ledger["deliberate_not_aligned"] == ["c"]
    assert ledger["unaligned"] == ["b"]
    assert ledger["denominator"] == 3


def test_alignment_to_entity_outside_scope_is_ignored():
    ledger = sa.coverage_ledger(
        ["a"],
        alignments=[
            {"entity": "z", "standard": "GB-T-4754", "relation": "exact", "confidence": 0.9},
        ],
        registry=_reg(),
        threshold=0.5,
        max_age_days=None,
    )
    assert ledger["aligned"] == []
    assert ledger["denominator"] == 1


# -------------------------------------------------------------- two-way diff


def test_two_way_diff_reports_both_directions():
    diff = sa.two_way_diff(
        declared=["GB-T-4754", "ISO-3166"], landed=["GB-T-4754", "FIBO"]
    )
    assert diff["declared_not_landed"] == ["ISO-3166"]
    assert diff["landed_not_declared"] == ["FIBO"]


# ------------------------------------------------------------------ importer

_ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load_importer():
    path = _ROOT / "scripts" / "import_standard_alignment.py"
    spec = importlib.util.spec_from_file_location("_std_alignment_import", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_manifest_validator_flags_bad_registry_and_relation():
    mod = _load_importer()
    problems = mod.validate_manifest(
        {
            "standards": [{"id": "X"}],  # missing edition/source/license/verified_at
            "alignments": [
                {
                    "entity_type": "t",
                    "entity_key": "k",
                    "standard": "S",
                    "term": "T",
                    "relation": "identical",
                    "evidence": "x",
                }
            ],
        }
    )
    assert any("standard 'X'" in p for p in problems)
    assert any("relation" in p for p in problems)


def test_shipped_manifest_is_valid_and_unverified_entries_are_stale():
    mod = _load_importer()
    data = json.loads((_ROOT / "data" / "standard_alignment" / "standards.json").read_text())
    assert mod.validate_manifest(data) == []
    # Entries explicitly marked unverified stay stale (no external claim); entries
    # given a real verified_at + defined license are allowed to count.
    for entry in data["standards"]:
        if str(entry.get("license")).strip().upper() in ("UNVERIFIED", "UNKNOWN"):
            assert sa.registry_stale(entry, max_age_days=None) is not None
