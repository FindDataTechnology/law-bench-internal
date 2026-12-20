#!/usr/bin/env python3
"""Materialize the fd-open-data observation domain into 知验台.

Combines two sources into one domain:

* the standards skeleton (ISO 3166 countries, GB/T 4754 industries, GB/T 2260
  provinces) — the entity instances every fd-open-data measurement is keyed on;
* the fd-open-data concept/family graph (``data/observatory/fd_observatory.json``)
  and its ``belongs_to`` edges.

The plan's ``source_declarations`` add one ``source`` unit per key data source
(each contributing >= 3 distinct concepts) and at least one ``belongs_to`` edge
to the family it feeds; a declaration with zero edges is refused.

The plan's ``disclosure_calendar`` carries real rows from the
``eastmoney-disclosure-plan`` periodic-report disclosure calendar (first
appointment / reschedule / actual publication dates). Each row is materialized
as ``kind=event`` units (one per date milestone) with ``affects``
(event -> stock) and ``actor_of`` (organization -> event) participant edges,
per change ``add-ontology-event-units``. The closed event-type vocabulary is
NOT declared in this script: it is read from the anchored domain template's
``event_types`` (``src.bench.events.event_types``); ``build_plan`` also takes
the plan's ``event_types`` declaration and ``_materialize`` re-reads the
template so a template vocabulary change is what moves the gate.

Relationships that can be derived from existing fields go straight into the graph
(closed set, endpoints closed). Relationships that need human judgement — e.g.
organization→industry ``has_sector`` — are NOT written as edges: they go into the
domain's proposal inbox (``src.bench.proposals``) as pending proposals carrying
their evidence and confidence, and only a reviewer's confirmation turns one into a
live edge.

Every external key is prefixed with its kind (``place:12`` vs ``industry:12``)
because publication identity is the bare ``external_key``: the standards domain
already lost a publication to two kinds sharing code ``12``. Before touching the
DB, ``assert_unique_external_keys`` hard-gates that every key is unique across
kinds and refuses (writes nothing) on any duplicate. Seeding is idempotent
(upsert by ``(kind, external_key)``); ``--dry-run`` touches no DB.

Run (needs database_url for a real run):
    uv run python scripts/materialize_fd_open_data_ontology.py --dry-run
    uv run python scripts/materialize_fd_open_data_ontology.py --publish
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

DATA = REPO_ROOT / "data" / "standard_alignment"
DEFAULT_PLAN = REPO_ROOT / "data" / "observatory" / "fd_observatory.json"
DEFAULT_CROSSWALK = REPO_ROOT / "data" / "observatory" / "fd_open_data_crosswalk.json"
DEFAULT_PROPOSALS = (
    REPO_ROOT / "data" / "observatory" / "fd_open_data_proposal_candidates.json")

DEFAULT_DOMAIN = "fd-open-data-ontology"
OPERATOR = "import:fd-open-data-ontology"
SOURCE_VERSION = "2026-12-02"
# In-process extraction identity: the only trust basis for `extract:` is that it is
# called in-process, so the submit below MUST pass `via=submitters.VIA_IN_PROCESS`.
PROPOSAL_SOURCE = "extract:ontology-materializer:2026-12-02"

ENTITY_TYPES = ["country", "place", "industry", "concept", "family", "source",
                "organization", "stock", "event"]
# Closed set of relationship kinds this domain may materialize. Every derived or
# declared edge's kind MUST be one of these; `assert_relationships_closed` gates it.
# `has_sector` is in it because a confirmed proposal writes a live edge of that kind;
# a candidate is only ever *submitted*, so it never appears as an edge until
# confirmation. `actor_of` (entity -> event) and `affects` (event -> entity) are
# the participant edges of the event layer (foundation-v2).
RELATIONSHIP_KINDS = ["belongs_to", "located_in", "has_sector", "actor_of",
                      "affects"]
# Relation kinds that need human judgement: submitted as proposals, never derived.
PROPOSAL_RELATION_KINDS = ["has_sector"]
# Every GB/T 2260 province is an administrative division of China (ISO 3166 CN).
CHINA_COUNTRY_KEY = "country:cn"

# Key sources declare what they are in the plan's ``source_declarations``:
# a source unit plus at least one ``belongs_to`` edge to the family grouping it
# feeds. The gate below refuses a source with zero edges (the whole point of
# task 3.3) or an edge outside the closed relation set.
SOURCE_ENTITY_TYPES = ["source"]

# Event layer (change ``add-ontology-event-units``). The closed vocabulary lives
# in the domain template's ``event_types`` (seeded from the plan's top-level
# ``event_types`` and read back through ``src.bench.events.event_types``); this
# script keeps only the milestone -> event_type mapping for the disclosure
# calendar. Never a local closed-set constant: adding a type means changing the
# template, and the gate below follows the template.
DISCLOSURE_SOURCE = "eastmoney-disclosure-plan"
DISCLOSURE_MILESTONES = {
    "appointment": "disclosure-appointment",
    "change": "disclosure-change",
    "actual": "disclosure-actual",
}
DISCLOSURE_MILESTONE_LABELS = {
    "appointment": "预约披露",
    "change": "变更披露",
    "actual": "实际披露",
}
REPORT_TYPE_SLUGS = {
    "一季报": "q1",
    "半年报": "h1",
    "三季报": "q3",
    "年报": "annual",
}
EVENT_CONCEPT_STRUCTURE = ["event_type", "occurred_at", "ends_at"]


def key_of(kind: str, raw: str) -> str:
    """Kind-prefixed identity; the prefix is what keeps the key space disjoint."""
    return f"{kind}:{raw}"


def _j(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def plan_event_types(plan: dict) -> list[str]:
    """The plan's declared event-type closure ([] when absent or unusable)."""
    value = plan.get("event_types") if isinstance(plan, dict) else None
    if not isinstance(value, list) or not value:
        return []
    if not all(isinstance(v, str) and v.strip() for v in value):
        return []
    return list(value)


def _iso_date_field(row: dict, field: str, *, required: bool = False) -> str | None:
    value = row.get(field) if isinstance(row, dict) else None
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ValueError(f"disclosure row missing required {field!r}: {row!r}")
        return None
    text = str(value).strip()
    try:
        date.fromisoformat(text)
    except ValueError:
        raise ValueError(
            f"disclosure row {field!r} is not an ISO-8601 YYYY-MM-DD date: {value!r}"
        ) from None
    return text


def disclosure_event_units(
    rows, *, source: str = DISCLOSURE_SOURCE
) -> dict:
    """Pure: map disclosure-calendar rows to event units and participant edges.

    Every row's date milestones become ``kind=event`` units:
    ``first_appoint_date`` -> ``disclosure-appointment`` (its optional
    ``ends_at`` is the later change/actual date when the row was rescheduled
    forward or published after the scheduled day), ``change_date`` ->
    ``disclosure-change``, ``actual_publish_date`` -> ``disclosure-actual``.
    Each event is keyed ``event:<event_type>:<stock_code>:<fiscal_year>:<slug>``;
    the issuer is an ``organization`` unit (``organization:bank-<code>``) with
    ``actor_of`` -> event, the traded instrument a ``stock`` unit
    (``stock:<code>``) with event ``affects`` -> stock.
    """
    if rows is None:
        rows = []
    if not isinstance(rows, list):
        raise ValueError(f"disclosure_calendar rows must be a list, got {type(rows).__name__}")
    events: list[dict] = []
    stocks: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(f"disclosure row must be an object, got {type(row).__name__}")
        stock_code = str(row.get("stock_code") or "").strip()
        if len(stock_code) != 6 or not stock_code.isdigit():
            raise ValueError(f"disclosure row stock_code must be 6 digits: {row.get('stock_code')!r}")
        stock_name = str(row.get("stock_name") or "").strip()
        if not stock_name:
            raise ValueError(f"disclosure row {stock_code} has empty stock_name")
        report_type = str(row.get("report_type") or "").strip()
        slug = REPORT_TYPE_SLUGS.get(report_type)
        if slug is None:
            raise ValueError(
                f"disclosure row {stock_code} has unknown report_type {report_type!r}; "
                f"known: {sorted(REPORT_TYPE_SLUGS)}"
            )
        fiscal_year = row.get("fiscal_year")
        if isinstance(fiscal_year, bool) or not isinstance(fiscal_year, int):
            try:
                fiscal_year = int(str(fiscal_year).strip())
            except (TypeError, ValueError):
                raise ValueError(
                    f"disclosure row {stock_code} fiscal_year is not an integer: {fiscal_year!r}"
                ) from None
        first = _iso_date_field(row, "first_appoint_date", required=True)
        change = _iso_date_field(row, "change_date")
        actual = _iso_date_field(row, "actual_publish_date")
        row_source = str(row.get("source") or source)
        stocks[stock_code] = stock_name
        natural = f"{stock_code}:{fiscal_year}:{slug}"
        milestones: list[tuple[str, str]] = [("appointment", first)]
        if change:
            milestones.append(("change", change))
        if actual:
            milestones.append(("actual", actual))
        for milestone, occurred in milestones:
            event_type = DISCLOSURE_MILESTONES[milestone]
            ends_at = None
            if milestone == "appointment":
                later = [d for d in (change, actual) if d and d > occurred]
                if later:
                    ends_at = max(later)
            payload = {
                "stock_code": stock_code,
                "stock_name": stock_name,
                "report_type": report_type,
                "fiscal_year": fiscal_year,
                "first_appoint_date": first,
                "change_date": change,
                "actual_publish_date": actual,
                "plan_status": row.get("plan_status"),
                "source": row_source,
                "milestone": milestone,
            }
            if row.get("scraped_at"):
                payload["scraped_at"] = row["scraped_at"]
            attrs = {
                "event_type": event_type,
                "occurred_at": occurred,
                "payload": payload,
            }
            if ends_at:
                attrs["ends_at"] = ends_at
            key = f"event:{event_type}:{natural}"
            events.append({
                "kind": "event",
                "external_key": key,
                "body": (
                    f"{stock_name}({stock_code}) FY{fiscal_year} {report_type} "
                    f"{DISCLOSURE_MILESTONE_LABELS[milestone]} {occurred}"
                ),
                "attrs": attrs,
                "provenance": {
                    "source": source,
                    "source_version": SOURCE_VERSION,
                    "locator": f"{source}:{natural}#{milestone}",
                },
            })
    events.sort(key=lambda u: u["external_key"])
    units: list[dict] = list(events)
    for code in sorted(stocks):
        name = stocks[code]
        units.append({
            "kind": "stock",
            "external_key": f"stock:{code}",
            "body": name,
            "attrs": {"code": code, "name": name},
            "provenance": {
                "source": source,
                "source_version": SOURCE_VERSION,
                "locator": f"{source}:stock:{code}",
            },
        })
        units.append({
            "kind": "organization",
            "external_key": f"organization:bank-{code}",
            "body": name,
            "attrs": {"stock_code": code, "role": "issuer"},
            "provenance": {
                "source": source,
                "source_version": SOURCE_VERSION,
                "locator": f"{source}:issuer:{code}",
            },
        })
    edges: list[dict] = []
    for event in events:
        code = event["attrs"]["payload"]["stock_code"]
        event_key = event["external_key"]
        org_key = f"organization:bank-{code}"
        stock_key = f"stock:{code}"
        edges.append({"from": event_key, "kind": "affects", "to": stock_key,
                      "body": f"{event_key} affects {stock_key}"})
        edges.append({"from": org_key, "kind": "actor_of", "to": event_key,
                      "body": f"{org_key} actor_of {event_key}"})
    return {"units": units, "relationships": edges,
            "rows": len(rows), "events": len(events)}


def validate_event_units(units, allowed) -> int:
    """Gate every ``kind=event`` unit against the closed vocabulary and contract.

    ``allowed`` is the domain template's ``event_types`` list (supplied by the
    caller from the plan/template — never a local constant). Raises naming the
    field/set on the first violation; returns the number of event units checked.
    """
    from src.bench import events as events_mod

    allowed_list = [str(x) for x in (allowed or [])]
    if not allowed_list:
        raise ValueError(
            "domain template declares no event_types: kind 'event' is refused "
            "until the template names the closed event vocabulary it admits"
        )
    checked = 0
    for unit in units:
        if unit.get("kind") != events_mod.EVENT_KIND:
            continue
        checked += 1
        attrs = unit.get("attrs")
        event_type = attrs.get("event_type") if isinstance(attrs, dict) else None
        if event_type not in allowed_list:
            raise ValueError(
                f"event_type {event_type!r} for unit {unit.get('external_key')!r} "
                f"is not in the closed event-type set {allowed_list}"
            )
        problems = events_mod.event_problems(
            attrs=attrs, external_key=unit.get("external_key") or "")
        if problems:
            raise ValueError("event contract invalid: " + "; ".join(problems))
    return checked


def proposal_candidates(units) -> list[dict]:
    """Deterministic candidates for judgement-required relations.

    An ``organization`` unit that carries a ``sector_code`` field yields one
    ``has_sector`` candidate pointing at the GB/T 4754 industry of that code. The
    field is *evidence*, not a verdict: the candidate is submitted for review and
    is never added to the live relationship set here.
    """
    industry_keys = {u["external_key"] for u in units if u["kind"] == "industry"}
    candidates: list[dict] = []
    for u in units:
        if u["kind"] != "organization":
            continue
        attrs = u.get("attrs") or {}
        code = attrs.get("sector_code")
        if not code:
            continue
        to_key = key_of("industry", str(code))
        if to_key not in industry_keys:
            raise ValueError(
                f"organization {u['external_key']!r} sector_code {code!r} "
                "has no industry unit")
        confidence = float(attrs.get("sector_confidence", 0.5))
        if not 0.0 <= confidence <= 1.0:
            raise ValueError(
                f"organization {u['external_key']!r} sector_confidence "
                f"{confidence!r} is outside [0, 1]")
        candidates.append({
            "kind": "has_sector",
            "from": u["external_key"],
            "to": to_key,
            "confidence": confidence,
            "evidence": {
                "from_key": u["external_key"],
                "to_key": to_key,
                "confidence": confidence,
                "source": u["provenance"]["source"],
                "locator": u["provenance"]["locator"],
                "basis": attrs.get("sector_basis", ""),
            },
        })
    return sorted(candidates, key=lambda c: (c["from"], c["to"]))


def build_plan(
    domain: str = DEFAULT_DOMAIN,
    standards_dir: Path = DATA,
    plan_path: Path = DEFAULT_PLAN,
    crosswalk_path: Path = DEFAULT_CROSSWALK,
    proposals_path: Path = DEFAULT_PROPOSALS,
) -> dict:
    """Pure: merge the standards skeleton and the fd-open-data graph.

    Units dedupe by ``(kind, prefixed key)`` (last write wins, matching the
    upsert). Relationship endpoints are resolved against the merged units and
    prefixed with the same kind so an edge can never point at a bare code.
    Judgement-required relations are returned separately as ``proposal_candidates``;
    they are never merged into ``relationships``.
    """
    iso = _j(Path(standards_dir) / "iso3166_countries.json")
    gb26 = _j(Path(standards_dir) / "gbt2260_provinces.json")
    gb47 = _j(Path(standards_dir) / "gbt4754_industries.json")
    fd = _j(plan_path)
    crosswalk_spec = _j(crosswalk_path)
    proposal_spec = _j(Path(proposals_path))
    event_declarations = fd.get("event_type_declarations", [])
    event_types = plan_event_types(fd)
    assert_event_types_closed(event_declarations, event_types)

    units: dict[tuple[str, str], dict] = {}
    raw_kinds: dict[str, set[str]] = {}

    def add(kind: str, raw: str, body: str, source: str, locator: str,
            attrs: dict | None = None) -> None:
        raw_kinds.setdefault(raw, set()).add(kind)
        key = key_of(kind, raw)
        units[(kind, key)] = {
            "kind": kind,
            "external_key": key,
            "body": body,
            "attrs": attrs or {},
            "provenance": {
                "source": source,
                "source_version": SOURCE_VERSION,
                "locator": locator,
            },
        }

    for c in iso["countries"]:
        add("country", c["alpha2"].lower(), c["name"], "ISO-3166-1", c["alpha2"])
    for p in gb26["provinces"]:
        add("place", p["code"], p["name"], "GB-T-2260", p["code"])
    for i in gb47["industries"]:
        add("industry", i["code"], i["name"], "GB-T-4754", i["code"])
    for u in fd.get("units", []):
        add(u["kind"], u["external_key"], u.get("body") or u["external_key"],
            (u.get("provenance") or {}).get("source", "fd-open-data"),
            (u.get("provenance") or {}).get("locator", u["external_key"]),
            u.get("attrs"))
    # Proposal endpoints MUST exist before a proposal is submitted, so the
    # organizations that only appear through the proposal table are seeded here.
    for o in proposal_spec.get("organizations", []):
        add("organization", o["external_key"], o.get("body") or o["external_key"],
            (o.get("provenance") or {}).get("source", "fd-open-data-proposals"),
            (o.get("provenance") or {}).get("locator", o["external_key"]),
            o.get("attrs"))

    def resolve(raw: str) -> str:
        kinds = raw_kinds.get(raw) or set()
        if len(kinds) != 1:
            raise ValueError(
                f"relationship endpoint {raw!r} resolves to {sorted(kinds) or 'no unit'}; "
                "cannot prefix it unambiguously")
        return key_of(next(iter(kinds)), raw)

    edges: dict[tuple[str, str, str], dict] = {}

    def add_edge(frm: str, kind: str, to: str, body: str | None = None) -> None:
        edges[(frm, kind, to)] = {"from": frm, "kind": kind, "to": to,
                                  "body": body or f"{frm} {kind} {to}"}

    for e in fd.get("relationships", []):
        add_edge(resolve(e["from"]), e["kind"], resolve(e["to"]), e.get("body"))

    # Deterministic derivation 1: indicator -> family (belongs_to), read straight
    # from each concept's ``attrs.family``. Declared edges are merged above, so
    # this only adds edges the input graph omitted (and asserts the family exists).
    for (kind, key), u in units.items():
        family = (u.get("attrs") or {}).get("family")
        if kind == "concept" and family:
            add_edge(key, "belongs_to", key_of("family", family))

    # Deterministic derivation 2: region -> country (located_in). GB/T 2260 only
    # contains PRC provinces, so every place maps to ISO 3166 ``country:cn``.
    for (kind, key), _ in units.items():
        if kind == "place":
            add_edge(key, "located_in", CHINA_COUNTRY_KEY)

    # Key sources: an entity definition per source plus its edges to the family
    # it feeds. Resolving through ``resolve`` keeps the endpoint from being a
    # bare code.
    declarations = fd.get("source_declarations", [])
    for d in declarations:
        src = d.get("source")
        if not src:
            raise ValueError(f"source declaration without a source: {d!r}")
        add("source", src, d.get("body") or src, "fd-open-data",
            d.get("locator") or f"source:{src}")
    for d in declarations:
        frm = key_of("source", d["source"])
        for r in d.get("relationships") or []:
            to = resolve(r["target"])
            edges[(frm, r["kind"], to)] = {
                "from": frm, "kind": r["kind"], "to": to,
                "body": f"{d['source']} {r['kind']} {r['target']}"}

    # Event layer: disclosure-calendar rows become kind=event units plus their
    # stock/organization participants and actor_of/affects edges. The closed
    # event-type vocabulary is the plan's declared event_types here (seeded into
    # the domain template and re-read from it before any DB write).
    calendar = fd.get("disclosure_calendar") or {}
    if isinstance(calendar, dict):
        calendar_rows = calendar.get("rows") or []
        calendar_source = calendar.get("source") or DISCLOSURE_SOURCE
    else:
        calendar_rows = calendar
        calendar_source = DISCLOSURE_SOURCE
    derived = disclosure_event_units(calendar_rows, source=calendar_source)
    for u in derived["units"]:
        prefix = f"{u['kind']}:"
        raw = u["external_key"][len(prefix):] if u["external_key"].startswith(prefix) else u["external_key"]
        raw_kinds.setdefault(raw, set()).add(u["kind"])
        units[(u["kind"], u["external_key"])] = u
    for e in derived["relationships"]:
        edges[(e["from"], e["kind"], e["to"])] = e

    kinds: dict[str, int] = {}
    for kind, _ in units:
        kinds[kind] = kinds.get(kind, 0) + 1

    # SKOS crosswalk: only deterministic rules from the rule table, never a guess.
    # An external id here is the entity's own ISO alpha-3 (or a documented prefix
    # of it); anything the rules cannot derive stays out and reports as unmapped.
    standards = [
        {"kind": "standard", "external_key": s["id"], "body": s["label"],
         "attrs": dict(s), "provenance": {
             "source": "fd-open-data-crosswalk", "source_version": SOURCE_VERSION,
             "locator": s["id"]}}
        for s in crosswalk_spec["standards"]
    ]
    alignments: dict[str, dict] = {}
    for rule in crosswalk_spec["rules"]:
        if rule["entity_kind"] != "country":
            raise ValueError(f"crosswalk rule kind {rule['entity_kind']!r} has no "
                             "derivation source in build_plan")
        for c in iso["countries"]:
            term = rule.get("term_prefix", "") + c[rule["term_from"]]
            entity = key_of("country", c["alpha2"].lower())
            key = f"{entity}#{rule['standard']}:{term}"
            alignments[key] = {
                "kind": "standard-alignment", "external_key": key,
                "body": f"{entity} {rule['relation']} {rule['standard']}:{term}",
                "attrs": {
                    "standard": rule["standard"], "term": term,
                    "relation": rule["relation"],
                    "confidence": rule["confidence"],
                    "evidence": {"source": "ISO-3166-1", "locator": c["alpha2"],
                                 "quote": f"{c['alpha2']}={c['alpha3']}",
                                 "basis": rule["basis"]},
                },
                "provenance": {"source": "fd-open-data-crosswalk",
                               "source_version": SOURCE_VERSION, "locator": key},
            }
    if len(alignments) != len(crosswalk_spec["rules"]) * len(iso["countries"]):
        raise ValueError("crosswalk rules produced duplicate alignment keys")

    candidates = proposal_candidates(list(units.values()))
    for c in candidates:
        if c["kind"] not in PROPOSAL_RELATION_KINDS:
            raise ValueError(f"proposal candidate kind {c['kind']!r} is not a "
                             f"judgement kind {PROPOSAL_RELATION_KINDS}")
        if (c["from"], c["kind"], c["to"]) in edges:
            raise ValueError(f"proposal candidate {c['from']} {c['kind']} {c['to']} "
                             "is already a derived relationship; it must be one or "
                             "the other, never both")

    built = {"domain": domain, "units": list(units.values()),
             "relationships": list(edges.values()), "kinds": kinds,
             "standards": standards, "alignments": list(alignments.values()),
             "source_declarations": declarations,
             "event_types": event_types,
             "event_type_declarations": event_declarations,
             "disclosure_calendar_rows": derived["rows"],
             "event_count": derived["events"],
             "proposal_candidates": candidates}
    assert_source_declarations(built)
    assert_event_types_closed(event_declarations, event_types)
    validate_event_units(built["units"], event_types)
    assert_unique_external_keys(built)  # fail before any DB write, dry-run included
    assert_relationships_closed(built)
    return built


def duplicate_external_keys(units) -> list[tuple[str, list[str]]]:
    """Every ``external_key`` claimed by more than one unit, with the claiming kinds."""
    kinds_by_key: dict[str, list[str]] = {}
    for u in units:
        kinds_by_key.setdefault(u["external_key"], []).append(u["kind"])
    return sorted((key, sorted(kinds)) for key, kinds in kinds_by_key.items()
                  if len(kinds) > 1)


def assert_unique_external_keys(built: dict) -> None:
    """Hard gate: publication identity is the bare ``external_key``, so it MUST be
    unique across the whole domain, not just within a kind. The ``<kind>:`` prefix
    keeps kinds apart; this catches anything that slips past it instead of
    silently publishing a collapsed identity. Called before any DB write."""
    dups = duplicate_external_keys(
        built["units"] + built.get("standards", []) + built.get("alignments", []))
    if dups:
        detail = "; ".join(f"{key!r} claimed by {kinds}" for key, kinds in dups)
        raise ValueError(
            f"external_key collision in domain {built['domain']!r}: {detail}")


def assert_relationships_closed(built: dict) -> None:
    """Hard gate: every relationship kind is in the closed set and every endpoint
    resolves to an existing prefixed unit key (no dangling edges). Called from
    ``build_plan`` so dry-run validates the same graph a publish would write."""
    allowed = set(RELATIONSHIP_KINDS)
    keys = {u["external_key"] for u in built["units"]}
    for e in built["relationships"]:
        if e["kind"] not in allowed:
            raise ValueError(
                f"relationship kind {e['kind']!r} outside closed set {sorted(allowed)}")
        missing = [end for end in (e["from"], e["to"]) if end not in keys]
        if missing:
            raise ValueError(
                f"relationship {e['from']!r} {e['kind']} {e['to']!r} has dangling "
                f"endpoint(s) {missing}")


def assert_source_declarations(built: dict) -> None:
    """Hard gate: every declared key source resolves to a unit, carries at least
    one edge (0 edges is the state task 3.3 removes), and every source edge uses
    a closed kind with both endpoints present. Called from ``build_plan``
    (dry-run included) and again before seeding."""
    unit_keys = {u["external_key"] for u in built["units"]}
    edges_by_from: dict[str, list[dict]] = {}
    for e in built["relationships"]:
        edges_by_from.setdefault(e["from"], []).append(e)
    seen: set[str] = set()
    for d in built.get("source_declarations", []):
        src = d.get("source")
        if not src:
            raise ValueError(f"source declaration without a source: {d!r}")
        if src in seen:
            raise ValueError(f"source {src!r} declared more than once")
        seen.add(src)
        if d.get("entity_type") not in SOURCE_ENTITY_TYPES:
            raise ValueError(
                f"source {src!r} declares entity_type {d.get('entity_type')!r}, "
                f"not in the closed set {SOURCE_ENTITY_TYPES}")
        key = key_of("source", src)
        if key not in unit_keys:
            raise ValueError(f"source {src!r} has no unit {key!r}")
        edges = edges_by_from.get(key) or []
        if not edges:
            raise ValueError(f"source {src!r} declares no relationships; "
                             "a key source must have at least one edge")
        for e in edges:
            if e["kind"] not in RELATIONSHIP_KINDS:
                raise ValueError(
                    f"source edge kind {e['kind']!r} is outside the closed set "
                    f"{RELATIONSHIP_KINDS}")
            if e["to"] not in unit_keys:
                raise ValueError(
                    f"source {src!r} edge points at missing unit {e['to']!r}")


def assert_event_types_closed(declarations, allowed) -> None:
    """Hard gate: every declared event type is in the closed vocabulary.

    ``allowed`` is the domain template's ``event_types`` list, passed by the
    caller (the plan's declaration in ``build_plan``; the anchored template's
    vocabulary in ``_materialize``). There is no local closed-set constant: a
    template vocabulary change changes this gate.
    """
    allowed_list = [str(x) for x in (allowed or [])]
    if not allowed_list:
        raise ValueError(
            "domain template declares no event_types: cannot judge event types"
        )
    declared: set[tuple[str, str]] = set()
    for d in declarations or []:
        source, event_type = d.get("source"), d.get("event_type")
        if not source:
            raise ValueError(f"event-type declaration without a source: {d!r}")
        if event_type not in allowed_list:
            raise ValueError(
                f"event_type {event_type!r} for source {source!r} is not in "
                f"the closed event-type set {allowed_list}")
        if (source, event_type) in declared:
            raise ValueError(
                f"source {source!r} declares event_type {event_type!r} more than once")
        declared.add((source, event_type))


def _template_with_kinds(conn, *, name: str, schema: dict, event_types=None) -> dict:
    """Return the newest version of ``name``, growing it to cover our kinds.

    Authoring gates every unit and edge by the vocabulary of the version a
    domain is anchored to. Templates written before ``source``/``organization``/
    ``stock``/``event`` and ``located_in``/``has_sector``/``actor_of``/``affects``
    existed therefore reject this plan's writes even though the plan declares
    them, so append a superset version (never a narrowing) and let the caller
    re-anchor.

    ``event_types`` is special: the template's closed event vocabulary is the
    authority the event write gate reads. It is seeded only when the template
    declares none (a pre-event template); when the template already names a
    closure this function never rewrites it — changing the closure is an
    explicit template evolution, and the materializer must follow it.
    """
    from src.bench import template_readiness, templates

    closure = list(event_types) if event_types is not None else plan_event_types(_j(DEFAULT_PLAN))
    entity_types = list(schema.get("entity_types") or [])
    missing_et = [t for t in ENTITY_TYPES if t not in entity_types]
    missing_rk = [k for k in RELATIONSHIP_KINDS
                  if k not in (schema.get("relationship_kinds") or [])]
    result_entities = list(dict.fromkeys(entity_types + missing_et))
    existing_event_types = schema.get("event_types")
    needs_event_types = (
        (not isinstance(existing_event_types, list) or not existing_event_types)
        and bool(closure)
    )
    structures = dict(schema.get("concept_structures") or {})
    needs_event_structure = (
        "event" in result_entities and "event" not in structures
    )
    if (not missing_et and not missing_rk and not needs_event_types
            and not needs_event_structure):
        return templates.get_template(conn, name=name)
    new_schema = {
        **schema,
        "entity_types": result_entities,
        "relationship_kinds": list(dict.fromkeys(
            list(schema.get("relationship_kinds") or []) + missing_rk)),
    }
    if needs_event_types:
        new_schema["event_types"] = closure
    if needs_event_structure:
        structures["event"] = list(EVENT_CONCEPT_STRUCTURE)
        new_schema["concept_structures"] = structures
    promoted = template_readiness.promote_template_via_gate(
        conn, name=name, schema=new_schema, created_by=OPERATOR)
    print(f"  template {name} -> v{promoted['version']} "
          f"(+entity_types {missing_et}, +relationship_kinds {missing_rk}"
          f"{', +event_types' if needs_event_types else ''})")
    return promoted


def _ensure_domain(conn, domain: str, event_types=None) -> None:
    from src.bench import templates, workspaces
    from src.bench.promotion import SENSITIVITY_LEVELS
    from src.bench.tiers import TIERS

    closure = list(event_types) if event_types is not None else plan_event_types(_j(DEFAULT_PLAN))
    tname = f"{domain}-observer"
    existing = workspaces.get_domain(conn, domain_key=domain)
    if existing is not None:
        anchored = templates.get_template_by_id(
            conn, template_id=existing["template_id"])
        promoted = _template_with_kinds(
            conn, name=existing["template_name"],
            schema=(anchored or {}).get("schema") or {},
            event_types=closure)
        if int(promoted["version"]) > int(existing["template_version"]):
            workspaces.reanchor_template(
                conn, domain_key=domain, to_version=int(promoted["version"]),
                actor=OPERATOR)
        return
    trow = templates.get_template(conn, name=tname)
    if trow is None:
        schema = {
            "entity_types": ENTITY_TYPES,
            "concept_structures": {"event": list(EVENT_CONCEPT_STRUCTURE)},
            "relationship_kinds": RELATIONSHIP_KINDS,
            "tier_vocabulary": list(TIERS),
            "sensitivity_vocabulary": list(SENSITIVITY_LEVELS),
            "corpus_declaration": {"source_types": []}, "layer": "observation",
            "authority": {"kind": "platform"},
        }
        if closure:
            schema["event_types"] = closure
        tver = templates.create_template(
            conn, name=tname, schema=schema, created_by=OPERATOR)["version"]
    else:
        tver = _template_with_kinds(
            conn, name=tname, schema=trow["schema"], event_types=closure)["version"]
    workspaces.instantiate_domain(conn, key=domain, name="fd-open-data 观测",
        template_name=tname, template_version=tver, created_by=OPERATOR)
    conn.commit()


def crosswalk_ledger(conn, domain: str) -> dict:
    """The domain's three-state alignment ledger, read back from its own KUs."""
    from src.bench import coverage_view, workspaces

    d = workspaces.get_domain(conn, domain_key=domain)
    if d is None:
        raise ValueError(f"domain {domain!r} not found")
    return coverage_view.domain_ledger(conn, domain=d)


def _materialize(conn, built: dict, publish: bool) -> dict:
    from src.bench import authoring, distribution, events, instance_seeding as isd, workspaces

    assert_unique_external_keys(built)  # fail loudly before anything is written
    assert_relationships_closed(built)
    assert_source_declarations(built)
    assert_event_types_closed(
        built.get("event_type_declarations", []), built.get("event_types") or [])
    validate_event_units(built["units"], built.get("event_types") or [])
    domain = built["domain"]
    _ensure_domain(conn, domain, event_types=built.get("event_types"))
    # Re-read the closed vocabulary from the anchored template itself: the
    # template's event_types is the authority the write gate follows.
    anchored_domain = workspaces.get_domain(conn, domain_key=domain)
    template_vocab = events.event_types(conn, domain=anchored_domain)
    assert_event_types_closed(
        built.get("event_type_declarations", []), template_vocab)
    validate_event_units(built["units"], template_vocab)
    plan = isd.seed_plan(
        authoring.authoring_instance_sources(conn, domain_key=domain), built["units"])
    for c in plan["conflicts"]:
        print(f"  CONFLICT {c['key']}: {c['existing_source']!r} vs "
              f"{c['incoming_source']!r} — skipped, not overwritten")
    for u in plan["new"] + plan["idempotent"]:
        authoring.authoring_create_unit(
            conn, domain_key=domain, kind=u["kind"], external_key=u["external_key"],
            body=u["body"], operator=OPERATOR, attrs=u.get("attrs"),
            provenance=u["provenance"])
    conn.commit()

    for s in built.get("standards", []):
        authoring.authoring_create_standard(
            conn, domain_key=domain, standard_id=s["external_key"], body=s["body"],
            operator=OPERATOR, attrs=s["attrs"])
    for a in built.get("alignments", []):
        authoring.authoring_create_standard_alignment(
            conn, domain_key=domain, external_key=a["external_key"], body=a["body"],
            operator=OPERATOR, attrs=a["attrs"])
    conn.commit()

    edges = 0
    for e in built["relationships"]:
        authoring.authoring_create_relationship(
            conn, domain_key=domain, kind=e["kind"], from_key=e["from"],
            to_key=e["to"], body=e["body"], operator=OPERATOR)
        edges += 1
    conn.commit()

    # Judgement-required relations go to the proposal inbox only. A pending
    # proposal is not an edge: it becomes one only when a reviewer confirms it
    # through src.bench.proposals, which writes via the kernel.
    from src.bench import proposals, submitters

    proposals_created = proposals_idempotent = 0
    for c in built.get("proposal_candidates", []):
        _, created = proposals.submit(
            conn, domain_key=domain, source=PROPOSAL_SOURCE, kind=c["kind"],
            external_key=f"{c['from']}->{c['kind']}:{c['to']}",
            body=f"{c['from']} {c['kind']} {c['to']}",
            evidence=c["evidence"], impact=f"confidence={c['confidence']:.2f}",
            submitted_by=OPERATOR, with_created=True,
            via=submitters.VIA_IN_PROCESS)
        proposals_created += int(created)
        proposals_idempotent += int(not created)

    result = {"new": len(plan["new"]), "idempotent": len(plan["idempotent"]),
              "conflicts": len(plan["conflicts"]), "edges": edges,
              "standards": len(built.get("standards", [])),
              "alignments": len(built.get("alignments", [])),
              "ledger": crosswalk_ledger(conn, domain),
              "proposals_created": proposals_created,
              "proposals_idempotent": proposals_idempotent}
    if publish:
        result["publication"] = distribution.publish_domain(
            conn, domain_key=domain, published_by=OPERATOR)
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--domain", default=DEFAULT_DOMAIN)
    ap.add_argument("--standards-dir", default=str(DATA))
    ap.add_argument("--plan", default=str(DEFAULT_PLAN))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--publish", action="store_true",
                    help="publish a snapshot after materializing (empty layer refused)")
    ap.add_argument("--crosswalk-report", default=None, metavar="PATH",
                    help="write the three-state alignment ledger (JSON) to PATH")
    args = ap.parse_args(argv)

    built = build_plan(domain=args.domain, standards_dir=args.standards_dir,
                       plan_path=args.plan)
    print(f"domain={built['domain']} units={len(built['units'])} "
          f"kinds={built['kinds']} relationships={len(built['relationships'])} "
          f"standards={len(built['standards'])} alignments={len(built['alignments'])} "
          f"proposals={len(built['proposal_candidates'])}")
    if args.dry_run:
        print("dry_run=True (no DB touched)")
        return 0

    import psycopg
    from psycopg.rows import dict_row

    from src.eval import db as edb
    from src.eval.store import ensure_schema

    ensure_schema()
    conn = psycopg.connect(edb._dsn(), row_factory=dict_row)
    try:
        result = _materialize(conn, built, publish=args.publish)
        print(f"materialized domain={built['domain']} new={result['new']} "
              f"idempotent={result['idempotent']} conflicts={result['conflicts']} "
              f"edges={result['edges']} standards={result['standards']} "
              f"alignments={result['alignments']} "
              f"proposals_created={result['proposals_created']} "
              f"proposals_idempotent={result['proposals_idempotent']}")
        ledger = result["ledger"]
        print(f"crosswalk total={ledger['total']} aligned={ledger['counts']['aligned']} "
              f"intentionally_unaligned={ledger['counts']['intentionally_unaligned']} "
              f"unmapped={ledger['counts']['unmapped']}")
        if args.crosswalk_report:
            Path(args.crosswalk_report).write_text(
                json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"crosswalk ledger -> {args.crosswalk_report}")
        pub = result.get("publication")
        if pub:
            print(f"published v{pub.get('version')} digest {str(pub.get('digest'))[:12]}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
