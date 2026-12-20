"""foundation-v2 + re-anchoring a domain onto an event-aware vocabulary.

Change ``add-ontology-event-units``, tasks 1.3 + 1.4. Four claims:

- **foundation-v2 exists and is a strict superset of v1.** Every word v1 granted
  is still granted (§``test_foundation_v2_keeps_every_v1_word``); what v2 adds is
  the event layer: a typed time window on ``concept_structures.event`` and the
  two participant edges ``actor_of`` / ``affects``.
- **The registration script is replayable.** Running it twice writes new
  versions zero times — a second version would silently change the vocabulary
  under every domain anchored to the first.
- **A domain can move onto a vocabulary that can hold events.** The point of the
  whole task: before the move ``event_types`` is empty, after it the domain's own
  gate reads a non-empty closure (``authoring._vocabulary``), which is what
  ``src/bench/events.py`` will require of every event write.
- **Moving is conservative.** A target that narrows a vocabulary, generalises the
  layer, or flips the authority is refused, naming the reason.

Uses the per-test Postgres database (``empty_db``); nothing here touches the real
database.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from src.bench import authoring, templates, workspaces
from src.bench.promotion import SENSITIVITY_LEVELS
from src.bench.tiers import TIERS
from src.eval.store import ensure_schema

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT = _ROOT / "scripts" / "register_layered_templates.py"


@pytest.fixture()
def registry():
    """The registration script as a module (it is a script, not a package)."""
    spec = importlib.util.spec_from_file_location("register_layered_templates", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def db(empty_db):
    ensure_schema(db_path=empty_db)
    yield empty_db
    from src.eval.db import close_shared_conn

    close_shared_conn()


def _template_schema(*, layer=None, entity_types, relationship_kinds,
                     concept_structures=None, event_types=None, authority=None):
    schema = {
        "entity_types": list(entity_types),
        "concept_structures": dict(concept_structures or {}),
        "relationship_kinds": list(relationship_kinds),
        "tier_vocabulary": list(TIERS),
        "sensitivity_vocabulary": list(SENSITIVITY_LEVELS),
        "corpus_declaration": {"source_types": [], "granularity": "document"},
    }
    if layer is not None:
        schema["layer"] = layer
    if authority is not None:
        schema["authority"] = authority
    if event_types is not None:
        schema["event_types"] = list(event_types)
    return schema


# ------------------------------------------------------------ foundation-v2


def test_foundation_v2_declares_the_event_window_and_participant_edges(registry):
    schema = registry.foundation_v2_schema()
    assert templates.validate_template_schema(schema) == []
    assert schema["concept_structures"]["event"] == [
        "event_type",
        "occurred_at",
        "ends_at",
    ], "an event's declaration is its type and its time window — ``kind`` said nothing"
    assert "actor_of" in schema["relationship_kinds"]
    assert "affects" in schema["relationship_kinds"]


def test_foundation_v2_keeps_every_v1_word(registry):
    """v2 is a superset by construction; a re-anchor must never orphan a unit."""
    v1 = registry.foundation_schema()
    v2 = registry.foundation_v2_schema()
    assert set(v1["entity_types"]) <= set(v2["entity_types"])
    assert set(v1["relationship_kinds"]) < set(v2["relationship_kinds"])
    assert set(v2["concept_structures"]) >= set(v1["concept_structures"])
    for name, fields in v1["concept_structures"].items():
        if name != "event":  # the one structure v2 deliberately rewrites
            assert v2["concept_structures"][name] == fields


def test_foundation_v2_declares_no_event_vocabulary(registry):
    """A generic event-type list would either be empty (rejected) or a lie:
    which events exist is the domain's own closed set, not the foundation's."""
    assert "event_types" not in registry.foundation_v2_schema()


def test_foundation_v2_is_registered_and_registration_replays_idempotently(registry, db):
    first = registry.register(db)
    names = [row["name"] for row in first["created"]]
    assert "foundation-v2" in names
    assert first["reused"] == []

    second = registry.register(db)
    assert second["created"] == [], "a replay must not mint a version"
    assert sorted(row["name"] for row in second["reused"]) == sorted(names)

    versions = templates.list_template_versions(db, name="foundation-v2")
    assert len(versions) == 1, "replaying the script must not append a version"
    assert versions[0]["schema"]["concept_structures"]["event"] == [
        "event_type",
        "occurred_at",
        "ends_at",
    ]


def test_registered_plans_are_all_valid(registry):
    for name, schema in registry.plans():
        assert templates.validate_template_schema(schema) == [], name


# ------------------------------------------------------- re-anchoring guard


def test_reanchor_guard_refuses_a_narrowed_event_vocabulary():
    old = _template_schema(
        entity_types=["organization", "event"],
        relationship_kinds=["part_of", "actor_of"],
        event_types=["earnings-announcement", "dividend"],
    )
    new = _template_schema(
        entity_types=["organization", "event"],
        relationship_kinds=["part_of", "actor_of"],
        event_types=["earnings-announcement"],
    )
    problems = workspaces.reanchor_problems(old_schema=old, new_schema=new)
    assert any("event_types" in p and "dividend" in p for p in problems), problems


def test_reanchor_guard_refuses_generalising_the_layer():
    old = _template_schema(
        layer="industry", entity_types=["organization"],
        relationship_kinds=["part_of"],
    )
    new = _template_schema(
        layer="foundation", entity_types=["organization"],
        relationship_kinds=["part_of"],
    )
    problems = workspaces.reanchor_problems(old_schema=old, new_schema=new)
    assert any("less specific" in p for p in problems), problems


def test_reanchor_guard_refuses_the_external_authority_boundary():
    old = _template_schema(
        layer="observation",
        authority={"kind": "external", "source": "p", "version": "2026.11"},
        entity_types=["company"], relationship_kinds=["part_of"],
    )
    new = _template_schema(
        layer="observation",
        authority={"kind": "platform"},
        entity_types=["company"], relationship_kinds=["part_of"],
    )
    problems = workspaces.reanchor_problems(old_schema=old, new_schema=new)
    assert any("authority" in p for p in problems), problems


def test_reanchor_guard_allows_an_additive_move():
    old = _template_schema(
        layer="foundation", entity_types=["organization", "event"],
        relationship_kinds=["part_of"],
    )
    new = _template_schema(
        layer="observation", entity_types=["organization", "event", "company"],
        relationship_kinds=["part_of", "actor_of", "affects"],
        event_types=["earnings-announcement"],
    )
    assert workspaces.reanchor_problems(old_schema=old, new_schema=new) == []


def test_reanchor_guard_treats_legacy_authority_as_platform():
    """A pre-layering template is platform-owned by definition, so naming the
    authority explicitly is not a change of owner."""
    legacy = _template_schema(entity_types=["organization"],
                              relationship_kinds=["part_of"])
    platform = _template_schema(layer="domain",
                                authority={"kind": "platform"},
                                entity_types=["organization"],
                                relationship_kinds=["part_of"])
    assert workspaces.reanchor_problems(old_schema=legacy, new_schema=platform) == []


# ------------------------------------------- moving a domain onto event words


def _domain_before_event_layer(db, registry):
    """A domain opened on foundation-v1 (no ``event_types`` at all)."""
    registry.register(db, plan_list=[("foundation-v1", registry.foundation_schema())])
    workspaces.instantiate_domain(
        db, key="fd-open-data-ontology", name="fd-open-data 观测",
        template_name="foundation-v1", template_version=1, created_by="t",
    )
    return workspaces.get_domain(db, domain_key="fd-open-data-ontology")


def test_reanchor_across_template_names_unlocks_the_event_vocabulary(db, registry):
    """foundation-v1 → foundation-v2, then a domain template declaring the closure.

    The card's acceptance: after re-anchoring, ``authoring._vocabulary(...,
    key="event_types")`` is non-empty for the domain. Two hops are needed because
    the foundation itself declares no event vocabulary — that belongs to the
    domain — so this also pins the cross-name hop (``to_template``), which the
    same-name forward-only rule cannot express.
    """
    _domain_before_event_layer(db, registry)
    registry.register(db)  # foundation-v2 and the industry templates

    # The domain's own template: the foundation's vocabulary (a re-anchor never
    # narrows — a domain anchored to v1 already has every one of those words)
    # plus the event layer and its closed event vocabulary.
    foundation = registry.foundation_schema()
    observer = _template_schema(
        layer="observation",
        entity_types=foundation["entity_types"],
        relationship_kinds=foundation["relationship_kinds"] + ["actor_of", "affects"],
        concept_structures={"event": ["event_type", "occurred_at", "ends_at"]},
        event_types=["earnings-announcement", "dividend"],
    )
    templates.create_template(db, name="fd-open-data-ontology-observer",
                              schema=observer, created_by="ops:seed/1")

    out = workspaces.reanchor_template(
        db, domain_key="fd-open-data-ontology", to_version=1,
        to_template="fd-open-data-ontology-observer", actor="ops:x/y",
    )
    assert out["before"]["template_name"] == "foundation-v1"
    assert out["after"] == {
        "template_name": "fd-open-data-ontology-observer", "template_version": 1
    }

    domain = workspaces.get_domain(db, domain_key="fd-open-data-ontology")
    assert authoring._vocabulary(db, domain=domain, key="event_types") == [
        "earnings-announcement", "dividend"
    ]


def test_reanchor_across_names_ignores_version_ordering_of_the_old_name(db, registry):
    """Version numbers are per name: v1 → v1 is a move, not a backwards step."""
    _domain_before_event_layer(db, registry)
    registry.register(db)
    out = workspaces.reanchor_template(
        db, domain_key="fd-open-data-ontology", to_version=1,
        to_template="foundation-v2", actor="ops:x/y",
    )
    assert out["after"]["template_name"] == "foundation-v2"
    assert out["after"]["template_version"] == 1


def test_reanchor_across_names_still_refuses_narrowing(db, registry):
    _domain_before_event_layer(db, registry)
    narrowed = _template_schema(
        layer="observation",
        entity_types=["organization"],  # drops event / person / place / ...
        relationship_kinds=["part_of"],
    )
    templates.create_template(db, name="narrow-observer", schema=narrowed,
                              created_by="ops:seed/1")
    with pytest.raises(ValueError) as exc:
        workspaces.reanchor_template(
            db, domain_key="fd-open-data-ontology", to_version=1,
            to_template="narrow-observer", actor="ops:x/y",
        )
    assert "narrows entity_types" in str(exc.value)
    assert workspaces.get_domain(
        db, domain_key="fd-open-data-ontology")["template_name"] == "foundation-v1"


def test_reanchor_across_names_needs_the_target_to_exist(db, registry):
    _domain_before_event_layer(db, registry)
    with pytest.raises(ValueError) as exc:
        workspaces.reanchor_template(
            db, domain_key="fd-open-data-ontology", to_version=7,
            to_template="foundation-v2", actor="ops:x/y",
        )
    assert "foundation-v2" in str(exc.value)
