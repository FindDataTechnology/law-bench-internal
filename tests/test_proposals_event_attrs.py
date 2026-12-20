"""Proposal inbox event attrs passthrough (change add-ontology-event-units, tasks 2.3-2.4).

The proposal row has no attrs column, so an event proposal carries its attrs
inside ``evidence["attrs"]``. Confirmation is still the only ontology write and
goes through ``authoring.authoring_create_unit`` — which runs the same
``events.validate_event`` gate as every other entry point:

- a valid event proposal confirms and the unit's attrs are complete (not an
  empty shell: event_type / occurred_at / payload survive the round trip);
- a malformed event proposal (missing occurred_at, out-of-vocab event_type,
  inverted ends_at, no attrs dict at all) is refused at confirm, names the
  offending field, and leaves no ``knowledge_units`` row and no audit event;
- other lanes are untouched: a non-event proposal's evidence.attrs is not
  copied into the unit's attrs;
- red/green: with ``validate_event`` removed the same malformed proposal
  lands (with its attrs), proving both that the passthrough is wired and that
  the gate is what refuses the bad one.
"""

from __future__ import annotations

import pytest

from src.bench import events, proposals, templates, workspaces
from src.bench.promotion import SENSITIVITY_LEVELS
from src.bench.tiers import TIERS
from src.eval.store import ensure_schema
from fd_ontology_kernel.errors import VocabOutOfSet

EVENT_TYPES = ["earnings-announcement", "dividend"]


@pytest.fixture()
def db_conn(empty_db):  # noqa: F811 - provided by tests/conftest.py
    ensure_schema(db_path=empty_db)
    yield empty_db


def authoring_schema(*, event_types=EVENT_TYPES) -> dict:
    schema = {
        "entity_types": ["company", "event"],
        "concept_structures": {
            "event": ["event_type", "occurred_at", "ends_at"],
        },
        "relationship_kinds": ["belongs_to"],
        "tier_vocabulary": list(TIERS),
        "sensitivity_vocabulary": list(SENSITIVITY_LEVELS),
        "corpus_declaration": {},
    }
    if event_types is not None:
        schema["event_types"] = list(event_types)
    return schema


def make_domain(conn, key: str, *, event_types=EVENT_TYPES) -> dict:
    templates.create_template(
        conn,
        name=f"tpl-{key}",
        schema=authoring_schema(event_types=event_types),
        created_by="admin-1",
    )
    domain = workspaces.instantiate_domain(
        conn,
        key=key,
        name=f"Domain {key}",
        template_name=f"tpl-{key}",
        template_version=None,
        created_by="admin-1",
    )
    from _fleet_fixtures import provision_default_fleet_world

    provision_default_fleet_world(conn, domains=[key])
    return domain


def event_attrs(**overrides) -> dict:
    attrs = {
        "event_type": "earnings-announcement",
        "occurred_at": "2026-12-18T09:00:00+08:00",
    }
    attrs.update(overrides)
    return attrs


def submit_event(
    conn,
    domain_key: str,
    *,
    external_key: str = "event:earnings-announcement:600519:2026-12-18",
    attrs=None,
    submitted_by: str = "expert-1",
) -> dict:
    evidence: dict = {"citation": "公告编号 2026-118"}
    if attrs is not None:
        evidence["attrs"] = attrs
    return proposals.submit(
        conn,
        domain_key=domain_key,
        source="fleet:a/1",
        kind="event",
        external_key=external_key,
        body="贵州茅台 2026-12-18 业绩披露",
        evidence=evidence,
        impact="补一条披露事件",
        submitted_by=submitted_by,
    )


def ku_count(conn, namespace: str, kind: str | None = None) -> int:
    if kind is None:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM knowledge_units WHERE namespace = %s",
            (namespace,),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM knowledge_units "
            "WHERE namespace = %s AND kind = %s",
            (namespace, kind),
        ).fetchone()
    return row["n"]


def audit_count(conn, domain_id: int) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM authoring_events WHERE domain_id = %s",
        (domain_id,),
    ).fetchone()
    return row["n"]


# ------------------------------------------------------------------ 正例


def test_confirmed_event_proposal_lands_with_full_attrs(db_conn):
    """confirmation of an event proposal keeps evidence.attrs on the unit."""
    domain = make_domain(db_conn, "dom-pe-ok")
    proposal = submit_event(
        db_conn,
        "dom-pe-ok",
        attrs=event_attrs(
            ends_at="2026-12-18T17:00:00+08:00",
            payload={"plan_status": "已披露", "source": "eastmoney"},
        ),
    )

    confirmed = proposals.confirm(
        db_conn, domain_key="dom-pe-ok", proposal_id=proposal["id"], actor="lead-1"
    )
    assert confirmed["state"] == "confirmed"

    row = db_conn.execute(
        "SELECT kind, external_key, body, attrs, tier FROM knowledge_units "
        "WHERE namespace = %s",
        ("dom-pe-ok",),
    ).fetchone()
    assert row["kind"] == "event"
    assert row["external_key"] == "event:earnings-announcement:600519:2026-12-18"
    assert row["body"] == "贵州茅台 2026-12-18 业绩披露"
    assert row["tier"] == "silver"
    # attrs 完整落库，不是只有 body 的空壳
    assert row["attrs"]["event_type"] == "earnings-announcement"
    assert row["attrs"]["occurred_at"] == "2026-12-18T09:00:00+08:00"
    assert row["attrs"]["ends_at"] == "2026-12-18T17:00:00+08:00"
    assert row["attrs"]["payload"] == {
        "plan_status": "已披露",
        "source": "eastmoney",
    }

    assert audit_count(db_conn, domain["id"]) == 1


# ------------------------------------------------------------------ 负例


def test_event_proposal_missing_occurred_at_refused_at_confirm(db_conn):
    """missing occurred_at: confirm raises naming the field, DB stays clean."""
    domain = make_domain(db_conn, "dom-pe-no-time")
    proposal = submit_event(
        db_conn,
        "dom-pe-no-time",
        attrs={"event_type": "earnings-announcement"},
    )

    with pytest.raises(ValueError) as exc:
        proposals.confirm(
            db_conn, domain_key="dom-pe-no-time", proposal_id=proposal["id"], actor="lead-1"
        )

    assert "occurred_at" in str(exc.value)
    assert ku_count(db_conn, "dom-pe-no-time") == 0
    assert audit_count(db_conn, domain["id"]) == 0
    assert proposals.get(
        db_conn, domain_key="dom-pe-no-time", proposal_id=proposal["id"]
    )["state"] == "pending"


def test_event_proposal_out_of_vocab_event_type_refused_at_confirm(db_conn):
    """event_type outside the template's closed set: VOCAB_OUT_OF_SET + allowed."""
    domain = make_domain(db_conn, "dom-pe-oov")
    proposal = submit_event(
        db_conn,
        "dom-pe-oov",
        external_key="event:merger:600519:2026-12-18",
        attrs=event_attrs(event_type="merger"),
    )

    with pytest.raises(VocabOutOfSet) as exc:
        proposals.confirm(
            db_conn, domain_key="dom-pe-oov", proposal_id=proposal["id"], actor="lead-1"
        )

    assert exc.value.code.value == "VOCAB_OUT_OF_SET"
    assert exc.value.context["allowed"] == EVENT_TYPES
    assert ku_count(db_conn, "dom-pe-oov") == 0
    assert audit_count(db_conn, domain["id"]) == 0


def test_event_proposal_inverted_ends_at_refused_at_confirm(db_conn):
    """ends_at before occurred_at: refused naming ends_at, no row."""
    domain = make_domain(db_conn, "dom-pe-inverted")
    proposal = submit_event(
        db_conn,
        "dom-pe-inverted",
        attrs=event_attrs(ends_at="2026-12-17T09:00:00+08:00"),
    )

    with pytest.raises(ValueError) as exc:
        proposals.confirm(
            db_conn,
            domain_key="dom-pe-inverted",
            proposal_id=proposal["id"],
            actor="lead-1",
        )

    assert "ends_at" in str(exc.value)
    assert "before occurred_at" in str(exc.value)
    assert ku_count(db_conn, "dom-pe-inverted") == 0
    assert audit_count(db_conn, domain["id"]) == 0


def test_event_proposal_without_attrs_dict_refused_at_confirm(db_conn):
    """evidence has no attrs dict at all: refused (not stored as an empty shell)."""
    domain = make_domain(db_conn, "dom-pe-no-attrs")
    proposal = submit_event(db_conn, "dom-pe-no-attrs", attrs=None)

    with pytest.raises(ValueError) as exc:
        proposals.confirm(
            db_conn,
            domain_key="dom-pe-no-attrs",
            proposal_id=proposal["id"],
            actor="lead-1",
        )

    assert "event attrs must be a dict" in str(exc.value)
    assert ku_count(db_conn, "dom-pe-no-attrs") == 0
    assert audit_count(db_conn, domain["id"]) == 0


def test_event_proposal_key_prefix_mismatch_refused_at_confirm(db_conn):
    """finalised key prefix disagrees with attrs.event_type: refused at confirm."""
    domain = make_domain(db_conn, "dom-pe-prefix")
    proposal = submit_event(
        db_conn,
        "dom-pe-prefix",
        external_key="event:dividend:600519:2026-12-18",
        attrs=event_attrs(event_type="earnings-announcement"),
    )

    with pytest.raises(ValueError) as exc:
        proposals.confirm(
            db_conn, domain_key="dom-pe-prefix", proposal_id=proposal["id"], actor="lead-1"
        )

    assert "不一致" in str(exc.value)
    assert ku_count(db_conn, "dom-pe-prefix") == 0
    assert audit_count(db_conn, domain["id"]) == 0


def test_template_without_event_types_refuses_confirmed_event(db_conn):
    """template declares no event_types: confirm refuses and names the missing vocab."""
    domain = make_domain(db_conn, "dom-pe-novocab", event_types=None)
    proposal = submit_event(db_conn, "dom-pe-novocab", attrs=event_attrs())

    with pytest.raises(ValueError) as exc:
        proposals.confirm(
            db_conn,
            domain_key="dom-pe-novocab",
            proposal_id=proposal["id"],
            actor="lead-1",
        )

    message = str(exc.value)
    assert "event_types" in message
    assert "declares no" in message
    assert ku_count(db_conn, "dom-pe-novocab") == 0
    assert audit_count(db_conn, domain["id"]) == 0


# ----------------------------------------------------- 其余 lane 行为不动


def test_non_event_proposal_does_not_copy_evidence_attrs_into_unit(db_conn):
    """only kind == "event" reads evidence.attrs; entity lane keeps its old shape."""
    make_domain(db_conn, "dom-pe-entity")
    proposal = proposals.submit(
        db_conn,
        domain_key="dom-pe-entity",
        source="fleet:a/1",
        kind="company",
        external_key="co-1",
        body="某公司条目",
        evidence={"citation": "年报 p.12", "attrs": {"event_type": "dividend"}},
        impact="补齐主体档案",
        submitted_by="expert-1",
    )

    confirmed = proposals.confirm(
        db_conn, domain_key="dom-pe-entity", proposal_id=proposal["id"], actor="lead-1"
    )
    assert confirmed["state"] == "confirmed"

    row = db_conn.execute(
        "SELECT kind, external_key, attrs FROM knowledge_units WHERE namespace = %s",
        ("dom-pe-entity",),
    ).fetchone()
    assert row["kind"] == "company"
    assert row["external_key"] == "co-1"
    assert not (row["attrs"] or {}).get("event_type")


# ------------------------------------------------------------------ 红绿


def test_gate_is_what_refuses_a_bad_event_proposal(db_conn, monkeypatch):
    """red/green: remove validate_event and the same malformed proposal lands."""
    make_domain(db_conn, "dom-pe-nogate")
    proposal = submit_event(
        db_conn,
        "dom-pe-nogate",
        attrs={"event_type": "earnings-announcement"},
    )
    monkeypatch.setattr(events, "validate_event", lambda *a, **kw: None)

    confirmed = proposals.confirm(
        db_conn,
        domain_key="dom-pe-nogate",
        proposal_id=proposal["id"],
        actor="lead-1",
    )
    assert confirmed["state"] == "confirmed"

    row = db_conn.execute(
        "SELECT kind, attrs FROM knowledge_units WHERE namespace = %s",
        ("dom-pe-nogate",),
    ).fetchone()
    assert row["kind"] == "event"
    # attrs 透传确实接线了（否则这里会是空 dict，而不是被原样带过来）
    assert row["attrs"]["event_type"] == "earnings-announcement"
    assert "occurred_at" not in row["attrs"]