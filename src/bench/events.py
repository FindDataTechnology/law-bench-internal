"""The event contract: what a ``kind="event"`` unit must carry, checked before writing.

An event is an ordinary knowledge unit (:mod:`src.bench.authoring`), so it
already has an identity, a tier, provenance, a paired ``authoring_events`` row
and the same publication path as every entity. What it does *not* get from the
kernel is any statement about its **content**: the kernel's
``Vocabulary.require`` gates the kind name only, so ``kind="event"`` with an
empty ``attrs`` would be stored happily and then mean nothing downstream.

This module supplies that missing judgement, and only that:

- ``attrs.event_type`` is required and must be one of the domain's closed
  ``event_types`` (the template's vocabulary, change
  add-ontology-event-units). The refusal is the kernel's ``VocabOutOfSet``, so
  a report can name the code instead of grepping message text.
- ``attrs.occurred_at`` is required and ISO-8601 (a date is a valid instant:
  many disclosure calendars publish a day, not a second).
- ``attrs.ends_at`` is optional; when present it must not precede
  ``occurred_at`` (an event that ends before it starts is a data error, not an
  instant event).
- ``external_key`` must be ``event:<event_type>:<natural key>``: the type is in
  the identity as well as in the attrs, so two different readings of the same
  key cannot disagree about what kind of thing happened.
- ``attrs.payload``, when present, must be a JSON object.

Why a surface module and not kernel code: this is attribute-level validation of
one kind, the same split ``crosswalk`` and ``standard_alignment`` already use
(the kernel owns kinds, the surface owns what a kind means). Pushing it into the
kernel would make every kind's field rules part of the kernel contract.

Wiring: the four write entry points call :func:`validate_event` before anything
is written — ``authoring._create_unit`` (shared by the single-unit creators),
the pre-write loop of ``authoring_create_units`` (so a bad row refuses the whole
batch before the first insert), ``authoring_update_unit``, and the proposal
inbox through ``authoring_create_unit``. A refused write leaves no row and no
event.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Mapping, Optional

from fd_ontology_kernel.errors import VocabOutOfSet

from . import templates, workspaces

#: The entity type an event unit's ``kind`` is.
EVENT_KIND = "event"

#: ``event:<event_type>:<natural key>`` — the prefix every event key must carry.
KEY_PREFIX = "event:"


def event_key_prefix(event_type: str) -> str:
    """The key prefix that ``attrs.event_type`` demands."""
    return f"{KEY_PREFIX}{event_type}:"


def parse_instant(value: Any, *, field: str = "occurred_at") -> datetime:
    """Parse an ISO-8601 date or datetime into a datetime; refuse anything else.

    A date-only value becomes midnight of that day: a disclosure calendar that
    publishes "2026-12-18" states an instant at day granularity, and refusing it
    would force every source to invent a time that is not in the data.

    A trailing ``Z`` is accepted as UTC. Comparing a "Z" datetime with a bare
    naive one is otherwise a ``TypeError``, so values carrying no zone compare
    as wall-clock (see :func:`_comparable`).
    """
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"{field} must be an ISO-8601 date or datetime string, got {value!r}"
        )
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        pass
    try:
        day = date.fromisoformat(text)
    except ValueError:
        raise ValueError(
            f"{field} is not an ISO-8601 date or datetime: {value!r}"
        ) from None
    return datetime(day.year, day.month, day.day)


def _comparable(value: datetime) -> datetime:
    """Drop the zone so a zoned and a naive instant can still be ordered.

    Mixing aware and naive datetimes raises ``TypeError`` in Python, and both
    shapes reach here in practice (an API sends ``2026-12-18T09:00:00Z``, a
    spreadsheet cell sends ``2026-12-18 09:00``). Comparing wall clock is the
    reading a human makes; the alternative is refusing a comparison that is
    obviously answerable.
    """
    return value.replace(tzinfo=None) if value.tzinfo is not None else value


def event_problems(*, attrs: Optional[Mapping[str, Any]], external_key: str) -> list[str]:
    """Everything wrong with an event's *attributes* (pure; no vocabulary).

    Returns problems rather than raising so the caller can report all of them
    at once — a first-error-only gate makes a data producer fix n issues in n
    round trips. The vocabulary check is separate (:func:`validate_event`)
    because it needs the domain's template and its own error code.
    """
    if not isinstance(attrs, Mapping):
        return [
            "event attrs must be a dict carrying event_type and occurred_at "
            f"(got {type(attrs).__name__})"
        ]
    problems: list[str] = []

    event_type = attrs.get("event_type")
    if not isinstance(event_type, str) or not event_type.strip():
        problems.append(
            "event_type is required in attrs and must be a non-empty string"
        )
        event_type = ""
    else:
        event_type = event_type.strip()

    occurred_raw = attrs.get("occurred_at")
    occurred: Optional[datetime] = None
    if occurred_raw is None or (isinstance(occurred_raw, str) and not occurred_raw.strip()):
        problems.append(
            "occurred_at is required in attrs (ISO-8601 date or datetime)"
        )
    else:
        try:
            occurred = parse_instant(occurred_raw, field="occurred_at")
        except ValueError as exc:
            problems.append(str(exc))

    ends_raw = attrs.get("ends_at")
    if ends_raw is not None and not (
        isinstance(ends_raw, str) and not ends_raw.strip()
    ):
        try:
            ends = parse_instant(ends_raw, field="ends_at")
        except ValueError as exc:
            problems.append(str(exc))
        else:
            if occurred is not None and _comparable(ends) < _comparable(occurred):
                problems.append(
                    f"ends_at ({ends_raw!r}) is before occurred_at "
                    f"({occurred_raw!r}): an event cannot end before it starts"
                )

    if event_type:
        expected = event_key_prefix(event_type)
        if not str(external_key or "").startswith(expected):
            problems.append(
                f"external_key {external_key!r} 与 attrs.event_type "
                f"{event_type!r} 不一致：key 前缀必须是 {expected!r}"
            )

    payload = attrs.get("payload")
    if payload is not None and not isinstance(payload, dict):
        problems.append(
            "payload, when present, must be a JSON object (a dict), "
            f"got {type(payload).__name__}"
        )
    return problems


def event_types(conn: Any, *, domain: Mapping[str, Any]) -> list[str]:
    """The domain's effective ``event_types`` vocabulary (``[]`` when undeclared).

    Read from the template version the domain is anchored to — the same row
    ``authoring._gate_kind`` reads — so "what may be written" has exactly one
    source.
    """
    tmpl = templates.get_template_by_id(conn, template_id=domain["template_id"])
    schema = (tmpl or {}).get("schema") or {}
    vocab = schema.get("event_types") if isinstance(schema, dict) else None
    return [str(v) for v in vocab] if isinstance(vocab, list) and vocab else []


def _resolve_domain(conn: Any, domain: Any) -> Mapping[str, Any]:
    if isinstance(domain, Mapping):
        return domain
    row = workspaces.get_domain(conn, domain_key=str(domain))
    if row is None:
        raise ValueError(f"domain {domain!r} not found")
    return row


def validate_event(
    conn: Any,
    *,
    domain: Any,
    external_key: str,
    attrs: Optional[Mapping[str, Any]],
) -> None:
    """Refuse a malformed ``kind="event"`` write; return ``None`` when it may land.

    ``domain`` is the domain row (or its key, resolved here). The vocabulary is
    checked first: a template with no ``event_types`` cannot judge an event at
    all, so it refuses every event by name instead of pretending the set is
    empty-but-fine. Values outside the closed set raise the kernel's
    ``VocabOutOfSet`` (code ``VOCAB_OUT_OF_SET``) carrying the allowed values;
    shape problems raise ``ValueError`` naming the offending field.
    """
    domain_row = _resolve_domain(conn, domain)
    domain_key = domain_row.get("key")
    declared = event_types(conn, domain=domain_row)
    if not declared:
        tmpl = templates.get_template_by_id(
            conn, template_id=domain_row["template_id"]
        )
        anchor = (
            f"{tmpl['name']}@{tmpl['version']}" if tmpl else domain_row["template_id"]
        )
        raise ValueError(
            f"domain {domain_key!r} anchors template {anchor} which declares no "
            "event_types: kind 'event' is refused until the template names the "
            "closed event vocabulary it admits"
        )

    problems = event_problems(attrs=attrs, external_key=external_key)

    event_type = (attrs or {}).get("event_type") if isinstance(attrs, Mapping) else None
    if isinstance(event_type, str) and event_type.strip():
        value = event_type.strip()
        if value not in declared:
            raise VocabOutOfSet(
                f"value {value!r} is not in the 'event_types' vocabulary of "
                f"domain {domain_key!r}; allowed kinds: {declared}",
                set_name="event_types",
                value=value,
                allowed=list(declared),
                scope_id=str(domain_key),
            )

    if problems:
        raise ValueError("event contract invalid: " + "; ".join(problems))
