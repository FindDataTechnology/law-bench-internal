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
