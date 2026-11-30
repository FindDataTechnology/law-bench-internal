"""authoring_create_relationship validates endpoints (change cross-domain-links)."""

import pytest

from src.bench import authoring, templates, workspaces
from src.bench.promotion import SENSITIVITY_LEVELS
from src.bench.tiers import TIERS
from src.eval.store import ensure_schema


def _schema():
    return {"entity_types": ["company"], "concept_structures": {},
            "relationship_kinds": ["belongs_to"], "tier_vocabulary": list(TIERS),
            "sensitivity_vocabulary": list(SENSITIVITY_LEVELS),
            "corpus_declaration": {}}


@pytest.fixture()
def conn(empty_db):
    ensure_schema(db_path=empty_db)
    t = templates.create_template(conn=empty_db, name="tpl-rel", schema=_schema(), created_by="t")
    for key in ("a", "b"):
        workspaces.instantiate_domain(conn=empty_db, key=key, name=key, template_name="tpl-rel",
                                      template_version=t["version"], created_by="t")
        authoring.authoring_create_unit(conn=empty_db, domain_key=key, kind="company",
                                        external_key="c1", body="x", operator="t")
    yield empty_db
    from src.eval.db import close_shared_conn
    close_shared_conn()


def test_local_dangling_rejected(conn):
    with pytest.raises(ValueError, match="c-missing"):
        authoring.authoring_create_relationship(
            conn, domain_key="a", kind="belongs_to", from_key="c1", to_key="c-missing",
            body="x", operator="t")


def test_local_ok_and_scope_recorded(conn):
    authoring.authoring_create_unit(conn, domain_key="a", kind="company",
                                    external_key="c2", body="y", operator="t")
    row = authoring.authoring_create_relationship(
        conn, domain_key="a", kind="belongs_to", from_key="c1", to_key="c2",
        body="x", operator="t")
    assert row["attrs"]["from_scope"] == "a" and row["attrs"]["to_scope"] == "a"


def test_cross_domain_ok(conn):
    row = authoring.authoring_create_relationship(
        conn, domain_key="a", kind="belongs_to", from_key="c1", to_key="b/c1",
        body="x", operator="t")
    assert row["attrs"]["to_scope"] == "b" and row["attrs"]["to_key"] == "b/c1"


def test_cross_domain_missing_target_rejected(conn):
    with pytest.raises(ValueError, match="b/c-missing|domain"):
        authoring.authoring_create_relationship(
            conn, domain_key="a", kind="belongs_to", from_key="c1", to_key="b/c-missing",
            body="x", operator="t")


def test_cross_domain_archived_target_rejected(conn):
    conn.execute("UPDATE domains SET archived_at='2026-01-01T00:00:00Z' WHERE key='b'")
    conn.commit()
    with pytest.raises(ValueError, match="archived"):
        authoring.authoring_create_relationship(
            conn, domain_key="a", kind="belongs_to", from_key="c1", to_key="b/c1",
            body="x", operator="t")
