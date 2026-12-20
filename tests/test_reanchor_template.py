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


# ------------------------------- event vocabulary (add-ontology-event-units)


def _event_aware_schema(event_types):
    """A template that can hold events and names the closed event vocabulary."""
    return {
        "entity_types": ["organization", "event"],
        "concept_structures": {"event": ["event_type", "occurred_at", "ends_at"]},
        "relationship_kinds": ["part_of", "actor_of", "affects"],
        "tier_vocabulary": list(TIERS),
        "sensitivity_vocabulary": list(SENSITIVITY_LEVELS),
        "corpus_declaration": {},
        "event_types": list(event_types),
    }


def test_reanchor_onto_a_version_that_declares_event_types(empty_db):
    """A same-name version bump is how an existing domain gains the closure.

    Before the move the domain's gate reads no event vocabulary at all, so every
    ``kind=event`` write must be refused; after it, ``_vocabulary`` answers with
    the closed set (task 1.4's acceptance).
    """
    from src.bench import authoring

    ensure_schema(db_path=empty_db)
    templates.create_template(
        conn=empty_db, name="observer",
        schema=_schema(["organization", "event"], ["part_of"]), created_by="t")
    workspaces.instantiate_domain(
        conn=empty_db, key="fd", name="FD", template_name="observer",
        template_version=1, created_by="t")
    domain = workspaces.get_domain(empty_db, domain_key="fd")
    assert authoring._vocabulary(empty_db, domain=domain, key="event_types") == []

    templates.update_template(
        conn=empty_db, name="observer",
        schema=_event_aware_schema(["earnings-announcement", "dividend"]),
        created_by="ops:x/y")
    workspaces.reanchor_template(
        empty_db, domain_key="fd", to_version=2, actor="ops:x/y")

    domain = workspaces.get_domain(empty_db, domain_key="fd")
    assert domain["template_version"] == 2
    assert authoring._vocabulary(empty_db, domain=domain, key="event_types") == [
        "earnings-announcement", "dividend"
    ]
    from src.eval.db import close_shared_conn

    close_shared_conn()


def test_reanchor_refuses_a_version_that_drops_an_event_type(empty_db):
    """``event_types`` is a closed vocabulary: dropping a word turns the events
    already written with it into unreadable history, so the move is refused."""
    ensure_schema(db_path=empty_db)
    templates.create_template(
        conn=empty_db, name="observer",
        schema=_event_aware_schema(["earnings-announcement", "dividend"]),
        created_by="t")
    workspaces.instantiate_domain(
        conn=empty_db, key="fd", name="FD", template_name="observer",
        template_version=1, created_by="t")
    templates.update_template(
        conn=empty_db, name="observer",
        schema=_event_aware_schema(["earnings-announcement"]), created_by="ops:x/y")

    with pytest.raises(ValueError) as exc:
        workspaces.reanchor_template(empty_db, domain_key="fd", to_version=2,
                                     actor="ops:x/y")
    assert "event_types" in str(exc.value) and "dividend" in str(exc.value)
    assert workspaces.get_domain(empty_db, domain_key="fd")["template_version"] == 1
    from src.eval.db import close_shared_conn

    close_shared_conn()


def test_naming_the_same_template_keeps_the_forward_only_rule(conn):
    """``to_template`` equal to the anchored name is the same-name path — it must
    not become a way to step backwards."""
    with pytest.raises(ValueError):
        workspaces.reanchor_template(
            conn, domain_key="d", to_version=1, to_template="tpl", actor="ops:x/y")
