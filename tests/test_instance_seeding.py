"""Instance seeding: pure plan rules + DB flow (change
add-ontology-and-bench-standards-alignment, capability ontology-instance-seeding)."""

from __future__ import annotations

import pytest

from src.bench import instance_seeding as isd
from src.bench.promotion import SENSITIVITY_LEVELS
from src.bench.tiers import TIERS


# ------------------------------------------------------------------ pure


def _unit(**over):
    base = {
        "kind": "organization",
        "external_key": "acme",
        "body": "Acme",
        "provenance": {"source": "fd-erp", "locator": "row-42"},
    }
    base.update(over)
    return base


def test_validate_seed_unit_requires_kind_key_provenance():
    problems = isd.validate_seed_unit({"kind": "", "external_key": "", "provenance": {}})
    joined = " ".join(problems)
    for f in ("kind", "external_key", "source", "locator"):
        assert f in joined


def test_valid_unit_has_no_problems():
    assert isd.validate_seed_unit(_unit()) == []


def test_composite_key():
    assert isd.composite_key(_unit()) == "organization:acme"


def test_plan_new_idempotent_conflict():
    existing = {"organization:acme": {"source": "fd-erp"}}
    plan = isd.seed_plan(
        existing,
        [
            _unit(external_key="acme"),  # same source → idempotent
            _unit(external_key="globex", provenance={"source": "fd-erp", "locator": "r7"}),
            _unit(external_key="initech", provenance={"source": "other", "locator": "z"}),
        ],
    )
    # acme already live from fd-erp → idempotent
    assert [u["external_key"] for u in plan["idempotent"]] == ["acme"]
    # globex and initech are new keys, so both are new (not conflicts)
    new_keys = {u["external_key"] for u in plan["new"]}
    assert new_keys == {"globex", "initech"}


def test_plan_conflict_when_same_key_other_source():
    existing = {"organization:acme": {"source": "fd-erp"}}
    plan = isd.seed_plan(
        existing, [_unit(provenance={"source": "other", "locator": "z"})]
    )
    assert plan["conflicts"] == [
        {"key": "organization:acme", "existing_source": "fd-erp", "incoming_source": "other"}
    ]
    assert plan["new"] == [] and plan["idempotent"] == []


def test_plan_invalid_units_reported():
    plan = isd.seed_plan({}, [{"kind": "organization"}])
    assert len(plan["invalid"]) == 1
    assert "external_key" in " ".join(plan["invalid"][0]["problems"])


def test_empty_layer_refused_and_digest_raises():
    assert isd.empty_layer_problem([]) is not None
    assert isd.empty_layer_problem([_unit()]) is None
    with pytest.raises(ValueError):
        isd.snapshot_digest([])


def test_snapshot_digest_order_independent():
    a = [_unit(external_key="a"), _unit(external_key="b")]
    b = list(reversed(a))
    assert isd.snapshot_digest(a) == isd.snapshot_digest(b)
    assert isd.snapshot_digest(a) != isd.snapshot_digest([_unit(external_key="a")])


def test_reconcile_untreated_is_a_gap():
    res = isd.reconcile_external_types(
        ["A", "B"], [{"type": "A", "deliberate": "not modelled here"}]
    )
    assert res["untreated"] == ["B"] and res["complete"] is False


def test_reconcile_shipped_legal_declaration_is_complete():
    import json
    import pathlib

    data = json.loads(
        (
            pathlib.Path(__file__).resolve().parents[1]
            / "data"
            / "ontology_seeds"
            / "legal_kg_reconciliation.json"
        ).read_text()
    )
    res = isd.reconcile_external_types(data["declared_types"], data["entries"])
    assert res["complete"], res
    assert "Statute" in res["aligned"]
    assert set(res["aligned"]) | set(res["deliberate"]) == set(data["declared_types"])


# -------------------------------------------------------------------- DB


@pytest.fixture()
def db_conn(empty_db):  # noqa: F811
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    yield empty_db


@pytest.fixture()
def domain(db_conn):
    from src.bench import templates, workspaces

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


def test_seed_flow_new_idempotent_conflict_preserves_existing(db_conn, domain):
    from src.bench import authoring

    units = [_unit()]
    existing = authoring.authoring_instance_sources(db_conn, domain_key="erp")
    plan = isd.seed_plan(existing, units)
    assert len(plan["new"]) == 1
    authoring.authoring_create_unit(
        db_conn,
        domain_key="erp",
        kind="organization",
        external_key="acme",
        body="Acme",
        operator="t",
        provenance=units[0]["provenance"],
    )
    db_conn.commit()

    existing = authoring.authoring_instance_sources(db_conn, domain_key="erp")
    assert existing["organization:acme"]["source"] == "fd-erp"

    # Same source → idempotent (not a conflict).
    assert len(isd.seed_plan(existing, units)["idempotent"]) == 1

    # Different source → conflict, and the existing source is unchanged.
    conflict_plan = isd.seed_plan(
        existing, [_unit(provenance={"source": "other", "locator": "x"})]
    )
    assert len(conflict_plan["conflicts"]) == 1
    still = authoring.authoring_instance_sources(db_conn, domain_key="erp")
    assert still["organization:acme"]["source"] == "fd-erp"
