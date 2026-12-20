"""Event contract gate (change add-ontology-event-units, tasks 2.1-2.2).

An event is an ordinary ``kind="event"`` knowledge unit, so what this file tests
is not a second storage path but the judgement the kernel deliberately does not
make: the event's *content*.

- ``attrs.event_type`` must belong to the domain template's closed
  ``event_types`` — refused with the kernel's ``VOCAB_OUT_OF_SET`` code and the
  allowed values, and refused by name when the template declares no vocabulary
  at all.
- ``attrs.occurred_at`` is required and ISO-8601; ``attrs.ends_at`` is optional
  and may not precede it; ``attrs.payload`` must be an object.
- ``external_key`` must be ``event:<event_type>:<natural key>``.
- Every refusal is a **pre-write** refusal: no ``knowledge_units`` row, no
  ``authoring_events`` row. The positive cases prove the same gate is not
  over-eager (date-only instants, ``Z`` suffixes, an ``ends_at`` window, a
  payload object all pass).
"""

from __future__ import annotations

import pytest

from src.bench import authoring, events, templates, workspaces
from src.bench.promotion import SENSITIVITY_LEVELS
from src.bench.store import get_knowledge_unit
from src.bench.tiers import TIERS
from src.eval.store import ensure_schema
from fd_ontology_kernel.errors import VocabOutOfSet

EVENT_TYPES = ["earnings-announcement", "dividend"]


@pytest.fixture()
def db_conn(empty_db):  # noqa: F811 - provided by tests/conftest.py
    # Inject the fixture's own connection so DDL lands on the per-test DB
    # instead of the process-wide cached shared connection.
    ensure_schema(db_path=empty_db)
    yield empty_db


def event_schema(*, event_types=EVENT_TYPES, entity_types=None) -> dict:
    """A template that can hold events: ``event`` in entity_types + a closed set."""
    schema = {
        "entity_types": list(entity_types or ["company", "event"]),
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


def make_domain(conn, key: str, *, event_types=EVENT_TYPES, entity_types=None) -> dict:
    templates.create_template(
        conn,
        name=f"tpl-{key}",
        schema=event_schema(event_types=event_types, entity_types=entity_types),
        created_by="admin-1",
    )
    return workspaces.instantiate_domain(
        conn,
        key=key,
        name=f"Domain {key}",
        template_name=f"tpl-{key}",
        template_version=None,
        created_by="admin-1",
    )


def event_attrs(**overrides) -> dict:
    attrs = {
        "event_type": "earnings-announcement",
        "occurred_at": "2026-12-18T09:00:00+08:00",
    }
    attrs.update(overrides)
    return attrs


def ku_count(conn, namespace: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM knowledge_units WHERE namespace = %s",
        (namespace,),
    ).fetchone()
    return row["n"]


def audit_count(conn, domain_id: int) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM authoring_events WHERE domain_id = %s",
        (domain_id,),
    ).fetchone()
    return row["n"]


# ------------------------------------------------------------------ 正例


def test_valid_event_lands_with_attrs_and_paired_audit_event(db_conn):
    """合法事件: attrs 原样落库、tier raw、配对 authoring_events 一行。"""
    domain = make_domain(db_conn, "dom-ev-ok")

    written = authoring.authoring_create_unit(
        db_conn,
        domain_key="dom-ev-ok",
        kind="event",
        external_key="event:earnings-announcement:600519:2026-12-18",
        body="贵州茅台 2026-12-18 披露",
        operator="expert-1",
        attrs=event_attrs(payload={"source": "eastmoney"}),
    )

    assert written["kind"] == "event"
    assert written["namespace"] == "dom-ev-ok"
    assert written["tier"] == "raw"
    assert written["attrs"]["event_type"] == "earnings-announcement"
    assert written["attrs"]["occurred_at"] == "2026-12-18T09:00:00+08:00"
    assert written["attrs"]["payload"] == {"source": "eastmoney"}

    # physical row agrees with the returned dict
    row = get_knowledge_unit(
        db_conn,
        kind="event",
        external_key="event:earnings-announcement:600519:2026-12-18",
        namespace="dom-ev-ok",
    )
    assert row is not None
    assert row["attrs"]["event_type"] == "earnings-announcement"

    assert audit_count(db_conn, domain["id"]) == 1


def test_validate_event_is_silent_on_a_valid_contract(db_conn):
    """直调闸: 合法契约返回 None（不是「有返回值但没人看」）。"""
    domain = make_domain(db_conn, "dom-ev-direct")

    assert (
        events.validate_event(
            db_conn,
            domain=domain,
            external_key="event:dividend:600519:2025-06-20",
            attrs=event_attrs(event_type="dividend", occurred_at="2025-06-20"),
        )
        is None
    )
    # the resolved-by-key form is the same judgement
    assert (
        events.validate_event(
            db_conn,
            domain="dom-ev-direct",
            external_key="event:dividend:600519:2025-06-20",
            attrs=event_attrs(event_type="dividend", occurred_at="2025-06-20"),
        )
        is None
    )


def test_date_only_and_zulu_instants_are_accepted(db_conn):
    """日期粒度与 Z 后缀都是合法瞬时: 日历类源只有日期，不能逼它编时间。"""
    make_domain(db_conn, "dom-ev-time")

    for key, occurred in (
        ("event:earnings-announcement:600519:2026-12-18", "2026-12-18"),
        ("event:earnings-announcement:600000:2026-12-19", "2026-12-19T09:30:00Z"),
    ):
        written = authoring.authoring_create_unit(
            db_conn,
            domain_key="dom-ev-time",
            kind="event",
            external_key=key,
            body="披露",
            operator="expert-1",
            attrs=event_attrs(occurred_at=occurred),
        )
        assert written["attrs"]["occurred_at"] == occurred


def test_ends_at_window_and_equal_instant_are_accepted(db_conn):
    """ends_at 合法: 晚于 occurred_at 或与之相等都通过（零长窗口不是倒挂）。"""
    make_domain(db_conn, "dom-ev-window")

    later = authoring.authoring_create_unit(
        db_conn,
        domain_key="dom-ev-window",
        kind="event",
        external_key="event:earnings-announcement:600519:2026-12-18",
        body="披露窗口",
        operator="expert-1",
        attrs=event_attrs(ends_at="2026-12-18T17:00:00+08:00"),
    )
    assert later["attrs"]["ends_at"] == "2026-12-18T17:00:00+08:00"

    equal = authoring.authoring_create_unit(
        db_conn,
        domain_key="dom-ev-window",
        kind="event",
        external_key="event:earnings-announcement:600000:2026-12-19",
        body="瞬时事件",
        operator="expert-1",
        attrs=event_attrs(
            occurred_at="2026-12-19T09:00:00+08:00",
            ends_at="2026-12-19T09:00:00+08:00",
        ),
    )
    assert equal["attrs"]["ends_at"] == equal["attrs"]["occurred_at"]


def test_mixed_zone_ends_at_is_ordered_not_type_errored(db_conn):
    """带时区的 occurred_at 与裸日期 ends_at 比得上（否则 TypeError 而非拒绝）。"""
    make_domain(db_conn, "dom-ev-mixed")

    written = authoring.authoring_create_unit(
        db_conn,
        domain_key="dom-ev-mixed",
        kind="event",
        external_key="event:earnings-announcement:600519:2026-12-18",
        body="跨格式时间",
        operator="expert-1",
        attrs=event_attrs(
            occurred_at="2026-12-18T09:00:00+08:00", ends_at="2026-12-19"
        ),
    )
    assert written["attrs"]["ends_at"] == "2026-12-19"


# ------------------------------------------------------------------ 负例


def test_out_of_vocab_event_type_refused_with_code_and_allowed_values(db_conn):
    """越界 event_type: VOCAB_OUT_OF_SET + 允许值；DB 无行、无审计事件。"""
    domain = make_domain(db_conn, "dom-ev-oov")

    with pytest.raises(VocabOutOfSet) as exc:
        authoring.authoring_create_unit(
            db_conn,
            domain_key="dom-ev-oov",
            kind="event",
            external_key="event:merger:600519:2026-12-18",
            body="并购",
            operator="expert-1",
            attrs=event_attrs(event_type="merger"),
        )

    assert exc.value.code.value == "VOCAB_OUT_OF_SET"
    assert "VOCAB_OUT_OF_SET" in str(exc.value)
    assert exc.value.context["allowed"] == EVENT_TYPES
    for allowed in EVENT_TYPES:
        assert allowed in str(exc.value)

    assert ku_count(db_conn, "dom-ev-oov") == 0
    assert audit_count(db_conn, domain["id"]) == 0


def test_missing_occurred_at_refused_naming_the_field(db_conn):
    """缺 occurred_at: 点名字段，DB 无行。"""
    domain = make_domain(db_conn, "dom-ev-no-time")

    with pytest.raises(ValueError) as exc:
        authoring.authoring_create_unit(
            db_conn,
            domain_key="dom-ev-no-time",
            kind="event",
            external_key="event:earnings-announcement:600519:2026-12-18",
            body="缺时间",
            operator="expert-1",
            attrs={"event_type": "earnings-announcement"},
        )

    assert "occurred_at" in str(exc.value)
    assert "required" in str(exc.value)
    assert ku_count(db_conn, "dom-ev-no-time") == 0
    assert audit_count(db_conn, domain["id"]) == 0


def test_unparseable_occurred_at_refused(db_conn):
    """非 ISO-8601 的 occurred_at 被拒（不是「随便一个字符串都算时间」）。"""
    make_domain(db_conn, "dom-ev-bad-time")

    with pytest.raises(ValueError) as exc:
        authoring.authoring_create_unit(
            db_conn,
            domain_key="dom-ev-bad-time",
            kind="event",
            external_key="event:earnings-announcement:600519:2026-12-18",
            body="日期写法不对",
            operator="expert-1",
            attrs=event_attrs(occurred_at="18/12/2026"),
        )

    assert "occurred_at" in str(exc.value)
    assert "ISO-8601" in str(exc.value)
    assert ku_count(db_conn, "dom-ev-bad-time") == 0


def test_ends_at_before_occurred_at_refused(db_conn):
    """ends_at 倒挂: 点名 ends_at，DB 无行。"""
    domain = make_domain(db_conn, "dom-ev-inverted")

    with pytest.raises(ValueError) as exc:
        authoring.authoring_create_unit(
            db_conn,
            domain_key="dom-ev-inverted",
            kind="event",
            external_key="event:earnings-announcement:600519:2026-12-18",
            body="倒挂窗口",
            operator="expert-1",
            attrs=event_attrs(ends_at="2026-12-17T09:00:00+08:00"),
        )

    assert "ends_at" in str(exc.value)
    assert "before occurred_at" in str(exc.value)
    assert ku_count(db_conn, "dom-ev-inverted") == 0
    assert audit_count(db_conn, domain["id"]) == 0


def test_key_prefix_mismatch_refused(db_conn):
    """external_key 前缀与 event_type 不一致被拒（两个身份不能各说一套）。"""
    domain = make_domain(db_conn, "dom-ev-prefix")

    with pytest.raises(ValueError) as exc:
        authoring.authoring_create_unit(
            db_conn,
            domain_key="dom-ev-prefix",
            kind="event",
            external_key="event:dividend:600519:2026-12-18",
            body="前缀不符",
            operator="expert-1",
            attrs=event_attrs(event_type="earnings-announcement"),
        )

    assert "不一致" in str(exc.value)
    assert "event:earnings-announcement:" in str(exc.value)
    assert ku_count(db_conn, "dom-ev-prefix") == 0
    assert audit_count(db_conn, domain["id"]) == 0


def test_template_without_event_types_refuses_events_by_name(db_conn):
    """未声明 event_types 的模板: 点名缺词表，而不是「空集所以全越界」。"""
    domain = make_domain(db_conn, "dom-ev-no-vocab", event_types=None)
    assert events.event_types(db_conn, domain=domain) == []

    with pytest.raises(ValueError) as exc:
        authoring.authoring_create_unit(
            db_conn,
            domain_key="dom-ev-no-vocab",
            kind="event",
            external_key="event:earnings-announcement:600519:2026-12-18",
            body="无词表域",
            operator="expert-1",
            attrs=event_attrs(),
        )

    message = str(exc.value)
    assert "event_types" in message
    assert "declares no" in message
    assert ku_count(db_conn, "dom-ev-no-vocab") == 0
    assert audit_count(db_conn, domain["id"]) == 0


def test_payload_must_be_a_json_object(db_conn):
    """payload 非 dict 被拒；dict 通过。"""
    make_domain(db_conn, "dom-ev-payload")

    with pytest.raises(ValueError) as exc:
        authoring.authoring_create_unit(
            db_conn,
            domain_key="dom-ev-payload",
            kind="event",
            external_key="event:earnings-announcement:600519:2026-12-18",
            body="payload 是字符串",
            operator="expert-1",
            attrs=event_attrs(payload="2026-12-18"),
        )
    assert "payload" in str(exc.value)
    assert ku_count(db_conn, "dom-ev-payload") == 0

    written = authoring.authoring_create_unit(
        db_conn,
        domain_key="dom-ev-payload",
        kind="event",
        external_key="event:earnings-announcement:600519:2026-12-18",
        body="payload 是对象",
        operator="expert-1",
        attrs=event_attrs(payload={"plan_status": "已披露"}),
    )
    assert written["attrs"]["payload"] == {"plan_status": "已披露"}


def test_event_type_is_required(db_conn):
    """缺 event_type 被拒（前缀无从核对，先点名字段）。"""
    make_domain(db_conn, "dom-ev-no-type")

    with pytest.raises(ValueError) as exc:
        authoring.authoring_create_unit(
            db_conn,
            domain_key="dom-ev-no-type",
            kind="event",
            external_key="event:earnings-announcement:600519:2026-12-18",
            body="缺类型",
            operator="expert-1",
            attrs={"occurred_at": "2026-12-18"},
        )

    assert "event_type" in str(exc.value)
    assert ku_count(db_conn, "dom-ev-no-type") == 0


def test_event_types_reads_the_anchored_template_version(db_conn):
    """词表唯一来源是域锚定的模板行（不是本地常量）。"""
    domain = make_domain(db_conn, "dom-ev-vocab")

    assert events.event_types(db_conn, domain=domain) == EVENT_TYPES


def test_the_gate_is_what_refuses_a_bad_event(db_conn, monkeypatch):
    """红绿对照：把闸摘掉，同一条非法 event 就会落库。

    没有这道对照，上面那批负例「全绿」也可能只是别处先拒了——那它们就永远
    不会在真实回归里变红。摘掉 ``events.validate_event`` 后同一次写入成功，
    证明拒绝确实来自这道闸，本文件的负例断言的是它。
    """
    make_domain(db_conn, "dom-ev-nogate")
    monkeypatch.setattr(events, "validate_event", lambda *a, **kw: None)

    written = authoring.authoring_create_unit(
        db_conn,
        domain_key="dom-ev-nogate",
        kind="event",
        external_key="event:merger:600519:2026-12-18",
        body="越界类型 + 前缀不符",
        operator="expert-1",
        attrs={"event_type": "merger", "occurred_at": "not-a-date"},
    )

    assert written["attrs"]["event_type"] == "merger"
    assert ku_count(db_conn, "dom-ev-nogate") == 1
