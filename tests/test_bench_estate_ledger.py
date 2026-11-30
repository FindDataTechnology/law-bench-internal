"""bench_estate_ledger: hygiene findings (pure) + read-only estate build."""

import importlib.util
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT = _ROOT / "scripts" / "bench_estate_ledger.py"


@pytest.fixture()
def mod():
    spec = importlib.util.spec_from_file_location("bench_estate_ledger", _SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _estate(domains, consumers=(), orphans=None):
    return {"generated_at": "t", "domains": domains, "consumers": list(consumers),
            "orphan_namespaces": orphans or {}}


def _dom(key="d", visibility="public", archived=False, published=None, units=0):
    return {"key": key, "name": key, "visibility": visibility,
            "archived": archived, "units": units, "kinds": {},
            "published": published}


def test_clean_estate_has_no_findings(mod):
    estate = _estate([_dom("legal", published={"version": 1})],
                     [{"name": "fd-wire", "domains": ["legal"]}])
    assert mod.check_estate(estate) == []


def test_public_unpublished_domain_reported(mod):
    findings = mod.check_estate(_estate([_dom("finance", units=105)]))
    assert [f["check"] for f in findings] == ["public_domain_unpublished"]
    assert findings[0]["domain"] == "finance"


def test_asset_published_domain_is_not_a_gap(mod):
    """finance: no ontology publication, but its gold set is a published asset."""
    dom = _dom("finance", units=105)
    dom["assets"] = {"fact": {"version": 1, "digest": "x"}}
    assert mod.check_estate(_estate([dom])) == []


def test_private_domain_may_stay_unpublished(mod):
    assert mod.check_estate(_estate([_dom("secret", visibility="private")])) == []


def test_archived_public_domain_is_not_a_gap(mod):
    assert mod.check_estate(_estate([_dom("old", archived=True)])) == []


def test_consumer_referencing_unpublished_domain(mod):
    findings = mod.check_estate(_estate(
        [_dom("legal", published={"version": 2})],
        [{"name": "c", "domains": ["legal", "finance"]}]))
    assert [f["check"] for f in findings] == ["consumer_domain_unpublished"]
    assert findings[0]["domain"] == "finance"


def test_consumer_on_asset_only_domain_is_fine(mod):
    dom = _dom("finance", units=105)
    dom["assets"] = {"fact": {"version": 1, "digest": "x"}}
    assert mod.check_estate(_estate([dom], [{"name": "c", "domains": ["finance"]}])) == []


def test_consumer_referencing_archived_domain(mod):
    findings = mod.check_estate(_estate(
        [_dom("old", archived=True, published={"version": 1})],
        [{"name": "c", "domains": ["old"]}]))
    assert [f["check"] for f in findings] == ["archived_domain_consumed"]


def test_orphan_namespace_reported(mod):
    findings = mod.check_estate(_estate([], orphans={"wire": 10}))
    assert [f["check"] for f in findings] == ["orphan_namespace"]
    assert findings[0]["namespace"] == "wire"


def test_build_estate_is_read_only(empty_db, mod):
    """Build on a fresh DB: no domains, no findings, and no rows created."""
    from src.eval.store import ensure_schema
    ensure_schema(db_path=empty_db)

    def counts():
        return tuple(empty_db.execute(f"SELECT count(*) c FROM {t}").fetchone()["c"]
                     for t in ("domains", "knowledge_units", "ontology_publications"))

    before = counts()
    estate = mod.build_estate(empty_db)
    assert estate["domains"] == [] and estate["orphan_namespaces"] == {}
    assert mod.check_estate(estate) == []
    assert counts() == before
    from src.eval.db import close_shared_conn
    close_shared_conn()


# --- relationship issue checks (change cross-domain-links, DB-backed) ---

def _rel_schema():
    from src.bench.promotion import SENSITIVITY_LEVELS
    from src.bench.tiers import TIERS
    return {"entity_types": ["company"], "concept_structures": {},
            "relationship_kinds": ["belongs_to"], "tier_vocabulary": list(TIERS),
            "sensitivity_vocabulary": list(SENSITIVITY_LEVELS),
            "corpus_declaration": {}}


@pytest.fixture()
def db(empty_db):
    from src.bench import authoring, templates, workspaces
    from src.eval.store import ensure_schema
    ensure_schema(db_path=empty_db)
    t = templates.create_template(conn=empty_db, name="tpl-rel", schema=_rel_schema(),
                                  created_by="t")
    for key in ("a", "b"):
        workspaces.instantiate_domain(conn=empty_db, key=key, name=key,
                                      template_name="tpl-rel",
                                      template_version=t["version"], created_by="t")
        authoring.authoring_create_unit(conn=empty_db, domain_key=key, kind="company",
                                        external_key="c1", body="x", operator="t")
    authoring.authoring_create_unit(conn=empty_db, domain_key="a", kind="company",
                                    external_key="c2", body="y", operator="t")
    yield empty_db
    from src.eval.db import close_shared_conn
    close_shared_conn()


def test_relationship_issues_clean(mod, db):
    from src.bench import authoring
    authoring.authoring_create_relationship(db, domain_key="a", kind="belongs_to",
                                            from_key="c1", to_key="c2", body="x", operator="t")
    assert mod._relationship_issues(db) == []


def test_dangling_local_edge_reported(mod, db):
    from src.bench import authoring
    authoring.authoring_create_relationship(db, domain_key="a", kind="belongs_to",
                                            from_key="c1", to_key="c2", body="x", operator="t")
    # simulate a historical dangling edge written before endpoint validation
    db.execute("""UPDATE knowledge_units SET attrs = jsonb_set(attrs, '{to_key}', '\"c-missing\"')
                  WHERE namespace='a' AND attrs->>'to_key'='c2'""")
    db.commit()
    issues = mod._relationship_issues(db)
    assert any(i["check"] == "dangling_edges" and "c-missing" in i["detail"] for i in issues)


def test_cross_ref_to_archived_domain_reported(mod, db):
    from src.bench import authoring
    authoring.authoring_create_relationship(db, domain_key="a", kind="belongs_to",
                                            from_key="c1", to_key="b/c1", body="x", operator="t")
    db.execute("UPDATE domains SET archived_at='2026-01-01T00:00:00Z' WHERE key='b'")
    db.commit()
    issues = mod._relationship_issues(db)
    assert any(i["check"] == "dangling_cross_ref" and "archived" in i["detail"] for i in issues)


def test_cross_ref_to_private_domain_reported(mod, db):
    from src.bench import authoring
    authoring.authoring_create_relationship(db, domain_key="a", kind="belongs_to",
                                            from_key="c1", to_key="b/c1", body="x", operator="t")
    db.execute("UPDATE domains SET visibility='private' WHERE key='b'")
    db.commit()
    issues = mod._relationship_issues(db)
    assert any(i["check"] == "cross_ref_to_private_domain" for i in issues)
