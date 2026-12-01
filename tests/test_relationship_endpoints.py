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
    # local endpoints do not carry scope attrs (content purity across domains)
    assert "from_scope" not in row["attrs"] and "to_scope" not in row["attrs"]


def test_cross_domain_ok(conn):
    row = authoring.authoring_create_relationship(
        conn, domain_key="a", kind="belongs_to", from_key="c1", to_key="b/c1",
        body="x", operator="t")
    assert row["attrs"]["to_scope"] == "b" and row["attrs"]["from_scope"] == "a"
    assert row["attrs"]["to_key"] == "b/c1"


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


def test_cross_domain_edge_publishes_and_resolves(conn):
    """Task 3.2 e2e (throwaway local DB): a cross-domain edge publishes with its
    scope, and pulling both domains lets a consumer resolve the target."""
    from src.bench import distribution

    # a's entity c1 --belongs_to--> b's entity c1 (fixture seeds c1 in both a and b)
    authoring.authoring_create_relationship(
        conn, domain_key="a", kind="belongs_to", from_key="c1", to_key="b/c1",
        body="x", operator="t")

    mani_a, _, rel_count_a = distribution.build_manifest(
        conn, domain=workspaces.get_domain(conn, domain_key="a"))
    assert rel_count_a == 1
    edge = next(r for r in mani_a["relationships"] if r["kind"] == "belongs_to")
    # published shape carries the qualified ref origin-verbatim + scope in attrs
    assert edge["to_key"] == "b/c1"
    assert edge["attrs"]["to_scope"] == "b"
    assert edge["attrs"]["from_scope"] == "a"

    # consumer resolves: pull target domain, its live entity keys include c1
    mani_b, _, _ = distribution.build_manifest(
        conn, domain=workspaces.get_domain(conn, domain_key="b"))
    live_b = {e["external_key"] for e in mani_b["entities"]}
    scope, _, local = edge["to_key"].partition("/")
    assert (scope or "b") == "b" and local in live_b


def test_cross_domain_wrong_type_prefix_rejected(conn):
    """Regression: a wrong `<type>:` prefix must NOT be accepted just because the
    bare key exists (the crosswalk bare_key stripping bug). ``b/x:c1`` strips to
    ``c1`` which IS live in b, but ``x:c1`` is not a real external key."""
    with pytest.raises(ValueError, match="not a live/pending"):
        authoring.authoring_create_relationship(
            conn, domain_key="a", kind="belongs_to", from_key="c1", to_key="b/x:c1",
            body="x", operator="t")
    # the real bare key is accepted
    row = authoring.authoring_create_relationship(
        conn, domain_key="a", kind="belongs_to", from_key="c1", to_key="b/c1",
        body="x", operator="t")
    assert row["attrs"]["to_key"] == "b/c1"
