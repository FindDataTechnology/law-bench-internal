"""coverage_view.domain_coverage: one denominator, deliberate excluded, assets out."""

import json

import pytest

from src.bench import authoring, coverage_policy, coverage_view, templates, workspaces
from src.bench.promotion import SENSITIVITY_LEVELS
from src.bench.tiers import TIERS
from src.eval.store import ensure_schema


def _schema():
    return {"entity_types": ["company", "clause", "fact"], "concept_structures": {},
            "relationship_kinds": ["belongs_to"], "tier_vocabulary": list(TIERS),
            "sensitivity_vocabulary": list(SENSITIVITY_LEVELS),
            "corpus_declaration": {}}


@pytest.fixture()
def conn(empty_db):
    ensure_schema(db_path=empty_db)
    t = templates.create_template(conn=empty_db, name="tpl-cov", schema=_schema(), created_by="t")
    workspaces.instantiate_domain(conn=empty_db, key="legal", name="法律", template_name="tpl-cov",
                                  template_version=t["version"], created_by="t")
    yield empty_db
    from src.eval.db import close_shared_conn
    close_shared_conn()


def _unit(conn, kind, key, **kw):
    return authoring.authoring_create_unit(conn, domain_key="legal", kind=kind,
                                           external_key=key, body=kw.pop("body", "b"),
                                           operator="t", **kw)


def _domain(conn):
    return workspaces.get_domain(conn, domain_key="legal")


def _align(conn, entity_kind, entity_key):
    authoring.authoring_create_standard(conn, domain_key="legal", standard_id="X",
                                        body="X", operator="t",
                                        attrs={"id": "X", "label": "X", "edition": "1",
                                               "source_uri": "u", "license": "MIT",
                                               "verified_at": "2026-11-30T00:00:00Z"})
    authoring.authoring_create_standard_alignment(
        conn, domain_key="legal", external_key=f"{entity_kind}:{entity_key}#X:T",
        body="b", operator="t",
        attrs={"standard": "X", "term": "T", "relation": "close", "confidence": 1.0,
               "evidence": {"source": "X", "quote": "q"}})


def test_denominator_excludes_relationships_and_assets(conn):
    _unit(conn, "company", "c1")
    _unit(conn, "company", "c2")
    _unit(conn, "clause", "a1")
    _unit(conn, "clause", "a2")
    authoring.authoring_create_relationship(conn, domain_key="legal", kind="belongs_to",
                                            from_key="c1", to_key="c2", body="r1", operator="t")
    _unit(conn, "fact", "f1")
    conn.execute(
        "INSERT INTO asset_publications (domain_id, asset_kind, version, digest, shape_version,"
        " manifest, changelog, published_by) VALUES (%s,'fact',1,'d',1,'{}','{}','t')",
        (_domain(conn)["id"],))
    conn.commit()
    _align(conn, "company", "c1")

    cov = coverage_view.domain_coverage(conn, domain=_domain(conn))
    # universe = 2 companies + 2 clauses; clause is deliberate in policy.legal
    assert cov["deliberate"]["count"] == 2
    assert cov["deliberate"]["by_kind"] == {"clause": 2}
    assert cov["denominator"] == 2
    assert cov["aligned"] == 1
    assert cov["ratio"] == 0.5
    assert cov["unaligned_gap"] == ["company:c2"]
    assert cov["basis"] == "template_entity_types"


def test_all_deliberate_is_not_applicable(conn):
    # domain whose whole universe is deliberate -> denominator 0, ratio None
    t = templates.create_template(conn=conn, name="tpl-obs",
                                  schema={"entity_types": ["concept"], "concept_structures": {},
                                          "relationship_kinds": ["belongs_to"],
                                          "tier_vocabulary": list(TIERS),
                                          "sensitivity_vocabulary": list(SENSITIVITY_LEVELS),
                                          "corpus_declaration": {}}, created_by="t")
    workspaces.instantiate_domain(conn=conn, key="fd-observatory", name="观测",
                                  template_name="tpl-obs", template_version=t["version"],
                                  created_by="t")
    authoring.authoring_create_unit(conn, domain_key="fd-observatory", kind="concept",
                                    external_key="v1", body="b", operator="t")
    cov = coverage_view.domain_coverage(
        conn, domain=workspaces.get_domain(conn, domain_key="fd-observatory"))
    assert cov["denominator"] == 0 and cov["ratio"] is None
    assert cov["deliberate"]["count"] == 1


def test_policy_reasons_are_non_empty():
    for domain, kinds in coverage_policy.DELIBERATE.items():
        for kind, reason in kinds.items():
            assert reason.strip(), f"{domain}/{kind} lacks a reason"
