"""Standard alignment travels the normal write path (change
add-ontology-and-bench-standards-alignment).

The rules are pure and live in ``test_standard_alignment.py``; this file pins the
integration that makes them matter: a standard is registered as a KU, an
alignment is refused when it points at an unregistered standard or a non-existent
entity, and a valid one lands as a knowledge unit with its paired event.

DB-backed (needs the ``empty_db`` fixture → a reachable PostgreSQL), so it runs
in CI rather than on the 8 GB local box.
"""

from __future__ import annotations

import pytest

from src.bench import authoring, standard_alignment, templates, workspaces
from src.bench.promotion import SENSITIVITY_LEVELS
from src.bench.tiers import TIERS
from src.eval.store import ensure_schema


@pytest.fixture()
def db_conn(empty_db):  # noqa: F811
    ensure_schema(db_path=empty_db)
    yield empty_db


@pytest.fixture()
def domain(db_conn):
    tpl = templates.create_template(
        db_conn,
        name="erp-base",
        schema={
            "entity_types": ["organization"],
            "concept_structures": {},
            "relationship_kinds": ["sells_to"],
            "tier_vocabulary": list(TIERS),
            "sensitivity_vocabulary": list(SENSITIVITY_LEVELS),
            "corpus_declaration": {"source_types": []},
            "layer": "industry",
            "authority": {"kind": "platform"},
        },
        created_by="t",
    )
    dom = workspaces.instantiate_domain(
        db_conn,
        key="erp",
        name="ERP",
        template_name="erp-base",
        template_version=tpl["version"],
        created_by="t",
    )
    db_conn.commit()
    return dom


def _registry(**over):
    base = {
        "id": "GB-T-4754",
        "edition": "2017",
        "source_uri": "https://std.example/gb-t-4754",
        "license": "reference-only",
        "verified_at": "2026-11-30T00:00:00Z",
    }
    base.update(over)
    return base


def _register(db_conn):
    return authoring.authoring_create_standard(
        db_conn,
        domain_key="erp",
        standard_id="GB-T-4754",
        body="国民经济行业分类",
        operator="t",
        attrs=_registry(),
    )


def _make_entity(db_conn):
    return authoring.authoring_create_unit(
        db_conn,
        domain_key="erp",
        kind="organization",
        external_key="organization:acme",
        body="Acme",
        operator="t",
    )


def _alignment(domain, **over):
    base = {
        "standard": "GB-T-4754",
        "term": "C",
        "relation": "exact",
        "confidence": 0.9,
        "evidence": {"source": "std table", "quote": "制造业 = C"},
    }
    base.update(over)
    return base


def test_register_standard_lands_as_unit(db_conn, domain):
    _register(db_conn)
    keys = authoring.authoring_live_keys(db_conn, domain_key="erp", kind="standard")
    assert "GB-T-4754" in keys


def test_register_standard_rejects_bad_registry(db_conn, domain):
    with pytest.raises(ValueError, match="standard attrs invalid"):
        authoring.authoring_create_standard(
            db_conn,
            domain_key="erp",
            standard_id="X",
            body="b",
            operator="t",
            attrs={"id": "X"},  # missing edition/source/license/verified_at
        )


def test_alignment_requires_registered_standard(db_conn, domain):
    _make_entity(db_conn)
    key = standard_alignment.alignment_key(
        "organization", "acme", "GB-T-4754", "C"
    )
    with pytest.raises(ValueError, match="unregistered standard"):
        authoring.authoring_create_standard_alignment(
            db_conn,
            domain_key="erp",
            external_key=key,
            body="b",
            operator="t",
            attrs=_alignment(domain),
        )


def test_alignment_requires_live_entity(db_conn, domain):
    _register(db_conn)
    key = standard_alignment.alignment_key(
        "organization", "ghost", "GB-T-4754", "C"
    )
    with pytest.raises(ValueError):  # near endpoint does not exist
        authoring.authoring_create_standard_alignment(
            db_conn,
            domain_key="erp",
            external_key=key,
            body="b",
            operator="t",
            attrs=_alignment(domain),
        )


def test_valid_alignment_lands_and_is_listed(db_conn, domain):
    _register(db_conn)
    _make_entity(db_conn)
    key = standard_alignment.alignment_key(
        "organization", "acme", "GB-T-4754", "C"
    )
    unit = authoring.authoring_create_standard_alignment(
        db_conn,
        domain_key="erp",
        external_key=key,
        body="Acme 属制造业",
        operator="t",
        attrs=_alignment(domain),
    )
    assert unit["kind"] == "standard-alignment"
    units = authoring.authoring_list_units(
        db_conn, domain_key="erp", kind="standard-alignment"
    )
    assert any(u["external_key"] == key for u in units)


def test_bad_relation_refused_before_write(db_conn, domain):
    _register(db_conn)
    _make_entity(db_conn)
    key = standard_alignment.alignment_key(
        "organization", "acme", "GB-T-4754", "C"
    )
    with pytest.raises(ValueError, match="relation"):
        authoring.authoring_create_standard_alignment(
            db_conn,
            domain_key="erp",
            external_key=key,
            body="b",
            operator="t",
            attrs=_alignment(domain, relation="identical"),
        )


def test_coverage_from_domain_counts_aligned(db_conn, domain):
    _register(db_conn)
    _make_entity(db_conn)
    key = standard_alignment.alignment_key(
        "organization", "acme", "GB-T-4754", "C"
    )
    authoring.authoring_create_standard_alignment(
        db_conn,
        domain_key="erp",
        external_key=key,
        body="b",
        operator="t",
        attrs=_alignment(domain),
    )
    ledger = standard_alignment.coverage_from_domain(
        db_conn, domain_key="erp", entities=["organization:acme"], threshold=0.5
    )
    assert ledger["aligned"] == ["organization:acme"]
    assert ledger["coverage"] == 1.0


def test_coverage_marks_entity_without_alignment_as_gap(db_conn, domain):
    _register(db_conn)
    ledger = standard_alignment.coverage_from_domain(
        db_conn, domain_key="erp", entities=["organization:nobody"], threshold=0.5
    )
    assert ledger["aligned"] == []
    assert ledger["unaligned"] == ["organization:nobody"]
    assert ledger["coverage"] == 0.0
