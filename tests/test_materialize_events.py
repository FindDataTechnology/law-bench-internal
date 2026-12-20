"""Event layer materialization (change add-ontology-event-units, task 1.5/3.1-3.4).

The first real domain to carry events is ``fd-open-data-ontology``: the plan's
``disclosure_calendar`` holds real rows from the sibling source
``fd-industry-data/spiders/eastmoney-disclosure-plan`` (periodic-report
disclosure calendar), and the materializer maps each row's date milestones to
``kind=event`` units plus ``affects`` (event -> stock) and ``actor_of``
(organization -> event) participant edges.

What is locked here:

- no local closed event-type constant in the script; the gate takes the
  vocabulary supplied from the plan / the anchored domain template, and a
  template vocabulary change changes the gate;
- event count equals the source milestones; every event satisfies the event
  contract (``event_problems``) with ``event_type`` in the closed set;
- participant edges exist for every event and resolve to stock / organization
  units;
- materialization is idempotent; publishing yields the shape-2 manifest with
  the same header key set, events materialized into it, and the wire-style
  ``kind="event"`` projection non-empty with resolvable endpoints.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT = _ROOT / "scripts" / "materialize_fd_open_data_ontology.py"
_PLAN = _ROOT / "data" / "observatory" / "fd_observatory.json"
_DOMAIN = "fd-open-data-ontology"

MANIFEST_TOP_LEVEL_KEYS = {
    "domain",
    "template_name",
    "template_version",
    "entity_types",
    "relationship_kinds",
    "entities",
    "relationships",
}
MANIFEST_HEADER_KEYS = {
    "domain",
    "template_name",
    "template_version",
    "entity_types",
    "relationship_kinds",
}


@pytest.fixture()
def mod():
    spec = importlib.util.spec_from_file_location(
        "materialize_fd_open_data_ontology_events", _SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _plan() -> dict:
    return json.loads(_PLAN.read_text(encoding="utf-8"))


def _rows() -> list[dict]:
    return _plan()["disclosure_calendar"]["rows"]


def _event_units(built: dict) -> list[dict]:
    return [u for u in built["units"] if u["kind"] == "event"]


def _expected_event_count(rows: list[dict]) -> int:
    # first_appoint_date is always present; change_date / actual_publish_date
    # are optional milestones.
    return sum(
        1 + int(bool(r.get("change_date"))) + int(bool(r.get("actual_publish_date")))
        for r in rows
    )


def _units(conn, domain, kind=None):
    if kind is None:
        rows = conn.execute(
            "SELECT kind, count(*) c FROM knowledge_units WHERE namespace=%s "
            "AND (tags->>'deleted') IS NULL GROUP BY kind", (domain,)).fetchall()
        return {r["kind"]: r["c"] for r in rows}
    row = conn.execute(
        "SELECT count(*) c FROM knowledge_units WHERE namespace=%s "
        "AND kind=%s AND (tags->>'deleted') IS NULL", (domain, kind)).fetchone()
    return row["c"]


# --------------------------------------------------------------------- pure


def test_gate_follows_supplied_template_vocabulary_not_a_local_constant(mod, tmp_path):
    assert "EVENT_TYPES" not in _SCRIPT.read_text(encoding="utf-8")
    built = mod.build_plan()
    closure = built["event_types"]
    decls = built["event_type_declarations"]

    # The plan's closure admits the declarations and every event's type.
    mod.assert_event_types_closed(decls, closure)
    assert {u["attrs"]["event_type"] for u in _event_units(built)} <= set(closure)

    # Same declarations judged against a different vocabulary change the verdict:
    # the vocabulary is data supplied by the template, not a script constant.
    with pytest.raises(ValueError, match="closed event-type set"):
        mod.assert_event_types_closed(decls, ["disclosure-appointment"])
    with pytest.raises(ValueError, match="declares no event_types"):
        mod.assert_event_types_closed(decls, [])

    # Shrinking the plan's declared closure makes build_plan refuse (template
    # vocabulary change moves the gate before any DB write).
    plan = _plan()
    plan["event_types"] = ["disclosure-appointment"]
    bad = tmp_path / "narrow_plan.json"
    bad.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="closed event-type set"):
        mod.build_plan(plan_path=bad)


def test_build_plan_maps_calendar_rows_to_events_with_contract(mod):
    from src.bench import events

    plan = _plan()
    rows = plan["disclosure_calendar"]["rows"]
    assert len(rows) == 32
    expected = _expected_event_count(rows)
    assert expected == 66

    built = mod.build_plan()
    unit_events = _event_units(built)
    assert built["disclosure_calendar_rows"] == len(rows)
    assert built["event_count"] == len(unit_events) == expected
    assert {u["attrs"]["event_type"] for u in unit_events} == set(
        plan["event_types"])

    for u in unit_events:
        attrs = u["attrs"]
        assert u["kind"] == "event"
        assert attrs["event_type"] in built["event_types"]
        assert u["external_key"].startswith(f"event:{attrs['event_type']}:")
        assert attrs["occurred_at"]
        if "ends_at" in attrs:
            assert attrs["ends_at"] > attrs["occurred_at"]
        assert isinstance(attrs["payload"], dict)
        assert attrs["payload"]["source"] == "eastmoney-disclosure-plan"
        assert events.event_problems(attrs=attrs, external_key=u["external_key"]) == []

    # Traceability: the golden anchor row (601398 FY2025 annual) maps to its
    # three milestones with the source row carried in payload.
    anchor_row = next(
        r for r in rows
        if r["stock_code"] == "601398" and r["fiscal_year"] == 2025
        and r["report_type"] == "年报")
    by_key = {u["external_key"]: u for u in unit_events}
    actual = by_key["event:disclosure-actual:601398:2025:annual"]
    appointment = by_key["event:disclosure-appointment:601398:2025:annual"]
    changed = by_key["event:disclosure-change:601398:2025:annual"]
    assert actual["attrs"]["occurred_at"] == anchor_row["actual_publish_date"]
    assert appointment["attrs"]["occurred_at"] == anchor_row["first_appoint_date"]
    assert changed["attrs"]["occurred_at"] == anchor_row["change_date"]
    assert actual["attrs"]["payload"]["first_appoint_date"] == anchor_row["first_appoint_date"]
    assert actual["attrs"]["payload"]["actual_publish_date"] == anchor_row["actual_publish_date"]
    assert actual["attrs"]["payload"]["plan_status"] == anchor_row["plan_status"]

    # Optional ends_at is exercised on the real row that was rescheduled forward.
    assert appointment["attrs"].get("ends_at") is None  # change_date < first_appoint
    forward = by_key["event:disclosure-appointment:601398:2024:annual"]
    assert forward["attrs"]["occurred_at"] == "2025-03-28"
    assert forward["attrs"]["ends_at"] == "2025-03-29"

    keys = {u["external_key"] for u in built["units"]}
    assert {"stock:601398", "organization:bank-601398"} <= keys
    assert {"stock:600036", "stock:601288", "stock:000001"} <= keys


def test_every_event_has_affects_stock_and_actor_of_organization_edges(mod):
    built = mod.build_plan()
    unit_events = _event_units(built)
    keys = {u["external_key"] for u in built["units"]}
    edge_index = {
        (e["from"], e["kind"], e["to"]): e for e in built["relationships"]}
    assert {"actor_of", "affects"} <= set(mod.RELATIONSHIP_KINDS)

    for u in unit_events:
        code = u["attrs"]["payload"]["stock_code"]
        event_key = u["external_key"]
        assert (event_key, "affects", f"stock:{code}") in edge_index
        assert (f"organization:bank-{code}", "actor_of", event_key) in edge_index

    assert sum(1 for e in built["relationships"] if e["kind"] == "affects") \
        == len(unit_events)
    assert sum(1 for e in built["relationships"] if e["kind"] == "actor_of") \
        == len(unit_events)
    for e in built["relationships"]:
        if e["kind"] in {"affects", "actor_of"}:
            assert e["from"] in keys and e["to"] in keys


def test_validate_event_units_refuses_out_of_vocabulary_and_bad_contract(mod):
    built = mod.build_plan()
    with pytest.raises(ValueError, match="declares no event_types"):
        mod.validate_event_units(built["units"], [])
    with pytest.raises(ValueError, match="closed event-type set"):
        mod.validate_event_units(built["units"], ["disclosure-appointment"])
    bad = [{
        "kind": "event",
        "external_key": "event:disclosure-actual:601398:2025:annual",
        "attrs": {"event_type": "disclosure-actual", "occurred_at": "not-a-date"},
    }]
    with pytest.raises(ValueError, match="event contract invalid"):
        mod.validate_event_units(bad, built["event_types"])


def test_disclosure_row_validation_fails_loudly(mod):
    good = {
        "stock_code": "601398",
        "stock_name": "工商银行",
        "report_type": "年报",
        "fiscal_year": 2025,
        "first_appoint_date": "2026-03-31",
        "change_date": None,
        "actual_publish_date": None,
        "plan_status": "预约中",
        "source": "eastmoney-disclosure-plan",
    }
    out = mod.disclosure_event_units([good])
    assert out["events"] == 1
    assert out["units"][0]["attrs"]["event_type"] == "disclosure-appointment"

    for mutation, match in (
        (lambda r: r.update(stock_code="60139"), "6 digits"),
        (lambda r: r.update(report_type="月报"), "unknown report_type"),
        (lambda r: r.pop("first_appoint_date"), "missing required"),
        (lambda r: r.update(actual_publish_date="2026-13-99"), "not an ISO-8601"),
    ):
        row = dict(good)
        mutation(row)
        with pytest.raises(ValueError, match=match):
            mod.disclosure_event_units([row])


# ----------------------------------------------------------------------- DB


def test_materialize_events_idempotent_publish_and_wire_projection(empty_db, mod):
    from fd_ontology_kernel import manifest as kernel_manifest

    from src.bench import authoring, distribution, events, workspaces
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        plan = _plan()
        mod.main(["--publish"])
        expected_events = mod.build_plan()["event_count"]

        assert _units(empty_db, _DOMAIN, "event") == expected_events == 66
        assert _units(empty_db, _DOMAIN, "affects") == expected_events
        assert _units(empty_db, _DOMAIN, "actor_of") == expected_events
        assert _units(empty_db, _DOMAIN, "stock") == 4
        assert _units(empty_db, _DOMAIN, "organization") == 7

        domain = workspaces.get_domain(empty_db, domain_key=_DOMAIN)
        assert authoring._vocabulary(empty_db, domain=domain, key="event_types") \
            == plan["event_types"]
        assert events.event_types(empty_db, domain=domain) == plan["event_types"]

        pub = empty_db.execute(
            "SELECT p.version, p.digest, p.manifest FROM ontology_publications p "
            "JOIN domains d ON d.id = p.domain_id WHERE d.key = %s "
            "ORDER BY p.version DESC LIMIT 1", (_DOMAIN,)).fetchone()
        assert pub["version"] == 1
        manifest = pub["manifest"]
        # shape_version 2: fixed top-level key set, header keys unchanged,
        # shape_version is stored beside the manifest, never inside it.
        assert kernel_manifest.SHAPE_KEY_ADDRESSED == 2
        assert set(manifest) == MANIFEST_TOP_LEVEL_KEYS
        assert MANIFEST_HEADER_KEYS <= set(manifest)
        assert "shape_version" not in manifest
        assert "event" in manifest["entity_types"]
        assert {"actor_of", "affects"} <= set(manifest["relationship_kinds"])

        # Wire-style projection list_entities(kind="event"): core keys present,
        # attrs preserved, non-empty.
        manifest_events = [
            e for e in manifest["entities"] if e.get("kind") == "event"]
        assert len(manifest_events) == expected_events
        for entry in manifest_events:
            assert {"external_key", "kind", "body"} <= set(entry)
            assert entry["attrs"]["event_type"] in plan["event_types"]
            assert entry["attrs"]["occurred_at"]
            assert isinstance(entry["attrs"]["payload"], dict)

        # Traceability of one real source row all the way to the wire manifest
        # (task 3.4): plan row -> event unit -> published entry + participants.
        anchor_row = next(
            r for r in _rows()
            if r["stock_code"] == "601398" and r["fiscal_year"] == 2025
            and r["report_type"] == "年报")
        anchor_key = "event:disclosure-actual:601398:2025:annual"
        anchor = next(
            e for e in manifest_events if e["external_key"] == anchor_key)
        assert anchor["attrs"]["event_type"] == "disclosure-actual"
        assert anchor["attrs"]["occurred_at"] == anchor_row["actual_publish_date"]
        assert anchor["attrs"]["payload"]["stock_code"] == "601398"
        assert anchor["attrs"]["payload"]["first_appoint_date"] \
            == anchor_row["first_appoint_date"]
        assert anchor["attrs"]["payload"]["source"] == "eastmoney-disclosure-plan"
        entity_keys = {e["external_key"] for e in manifest["entities"]}
        assert {"stock:601398", "organization:bank-601398"} <= entity_keys

        # Participant relationships in the published manifest resolve on both ends.
        participant = [
            r for r in manifest["relationships"]
            if r["kind"] in {"affects", "actor_of"}]
        assert len(participant) == expected_events * 2
        for rel in participant:
            assert rel["from_key"] in entity_keys
            assert rel["to_key"] in entity_keys
            if rel["kind"] == "affects":
                assert rel["from_key"].startswith("event:")
                assert rel["to_key"].startswith("stock:")
            else:
                assert rel["from_key"].startswith("organization:bank-")
                assert rel["to_key"].startswith("event:")

        # Idempotent re-ingest: no new rows, no new publication version, and the
        # content digest is unchanged on re-publish.
        counts_before = _units(empty_db, _DOMAIN)
        mod.main([])
        assert _units(empty_db, _DOMAIN) == counts_before
        again = distribution.publish_domain(
            empty_db, domain_key=_DOMAIN, published_by=mod.OPERATOR)
        assert again["version"] == 1
        assert again["digest"] == pub["digest"]
        assert empty_db.execute(
            "SELECT count(*) c FROM ontology_publications").fetchone()["c"] == 1
    finally:
        close_shared_conn()


def test_template_vocabulary_change_gates_materialization(empty_db, mod):
    """The anchored template's event_types is the authority: narrowing it makes
    the next materialization refuse before writing any event unit."""
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        plan = _plan()
        mod._ensure_domain(empty_db, _DOMAIN, event_types=plan["event_types"])
        row = empty_db.execute(
            "SELECT id, schema FROM ontology_templates WHERE name = %s "
            "ORDER BY version DESC LIMIT 1", (f"{_DOMAIN}-observer",)).fetchone()
        schema = row["schema"]
        schema["event_types"] = ["disclosure-appointment"]
        empty_db.execute(
            "UPDATE ontology_templates SET schema = %s WHERE id = %s",
            (json.dumps(schema), row["id"]))
        empty_db.commit()

        built = mod.build_plan()
        with pytest.raises(ValueError, match="closed event-type set"):
            mod._materialize(empty_db, built, publish=False)
        assert _units(empty_db, _DOMAIN) == {}
    finally:
        close_shared_conn()