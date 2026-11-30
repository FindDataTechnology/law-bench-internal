"""workspaces.reanchor_template: forward-only, superset-only, explicit actor."""

import pytest

from src.bench import templates, workspaces
from src.bench.promotion import SENSITIVITY_LEVELS
from src.bench.tiers import TIERS
from src.eval.store import ensure_schema


def _schema(et, rk):
    return {"entity_types": list(et), "concept_structures": {},
            "relationship_kinds": list(rk), "tier_vocabulary": list(TIERS),
            "sensitivity_vocabulary": list(SENSITIVITY_LEVELS),
            "corpus_declaration": {}}


@pytest.fixture()
def conn(empty_db):
    ensure_schema(db_path=empty_db)
    t = templates.create_template(conn=empty_db, name="tpl", schema=_schema(["a"], ["r"]), created_by="t")
    workspaces.instantiate_domain(conn=empty_db, key="d", name="D", template_name="tpl",
                                  template_version=t["version"], created_by="t")
    templates.update_template(conn=empty_db, name="tpl",
                              schema=_schema(["a", "b"], ["r", "r2"]), created_by="ops:x/y")
    yield empty_db
    from src.eval.db import close_shared_conn
    close_shared_conn()


def test_reanchor_moves_forward(conn):
    out = workspaces.reanchor_template(conn, domain_key="d", to_version=2, actor="ops:x/y")
    assert out["before"]["template_version"] == 1
    assert out["after"]["template_version"] == 2
    assert workspaces.get_domain(conn, domain_key="d")["template_version"] == 2


def test_reanchor_refuses_backwards(conn):
    with pytest.raises(ValueError):
        workspaces.reanchor_template(conn, domain_key="d", to_version=1, actor="ops:x/y")


def test_reanchor_refuses_unknown_version(conn):
    with pytest.raises(ValueError):
        workspaces.reanchor_template(conn, domain_key="d", to_version=9, actor="ops:x/y")


def test_reanchor_refuses_narrowing(conn):
    # v3 drops 'a', which the domain's anchored v1 uses -> narrowing relative to
    # the anchored version, not to the latest one.
    templates.update_template(conn, name="tpl", schema=_schema(["b"], ["r"]), created_by="ops:x/y")
    with pytest.raises(ValueError):
        workspaces.reanchor_template(conn, domain_key="d", to_version=3, actor="ops:x/y")
    assert workspaces.get_domain(conn, domain_key="d")["template_version"] == 1


def test_reanchor_requires_actor(conn):
    with pytest.raises(ValueError):
        workspaces.reanchor_template(conn, domain_key="d", to_version=2, actor="")
