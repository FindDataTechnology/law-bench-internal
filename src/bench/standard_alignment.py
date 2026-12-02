"""Standard alignment: the seam between our ontology and external standards.

A *standard alignment* says "this type in our ontology corresponds to that term
in an external standard" — GB/T 4754, ISO 3166, schema.org, FIBO, LKIF, … —
with a SKOS relation and a confidence. Like a crosswalk, it is modelled as one
knowledge unit so it inherits the proposal inbox, verbatim-evidence checking,
the append-only event trail and publication digests for free; a separate table
would reimplement all of those.

Two differences from ``src/bench/crosswalk.py``, kept in separate modules on
purpose (design D3):

* the relation vocabulary is **SKOS** (``exact`` / ``close`` / ``broader`` /
  ``narrower`` / ``related``), because we are aligning to a published external
  vocabulary, not to a local system record;
* the *target* is a **registered standard**, so an alignment to an unregistered
  (or unverified / expired) standard does not count toward coverage and cannot
  back an external claim.

The standard registry is itself a knowledge unit (kind ``standard``) so it too
gets versioning and the event trail. "Registered" = a live unit of that kind in
the same domain; the ledger treats an alignment whose standard is unregistered
or whose verification is stale as **not aligned** (fail closed).

This module is deliberately pure: validation and the coverage/honesty math are
functions of plain data, so the write path and every read face share one
definition and no test needs a database to check the rules.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping, Optional, Sequence

#: SKOS alignment relations, closed. Submitted anything else is refused with the
#: set named — never silently mapped onto "something similar".
SKOS_RELATIONS = ("exact", "close", "broader", "narrower", "related")

#: Registry fields every adopted standard must carry. Missing one is named.
REGISTRY_REQUIRED = ("id", "edition", "source_uri", "license", "verified_at")

#: Alignment states, in increasing order of "you may rely on it".
ALIGNMENT_STATES = ("unregistered", "stale", "low_confidence", "aligned")


class StandardAlignmentError(ValueError):
    """A standard or alignment assertion is malformed (message names the problem)."""


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _parse_when(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- registry


def validate_standard(attrs: Any) -> list[str]:
    """Every problem with a standard registry entry; empty list means valid."""
    if not isinstance(attrs, dict):
        return ["standard attrs must be a dict"]
    problems: list[str] = []
    for field in REGISTRY_REQUIRED:
        if _blank(attrs.get(field)):
            problems.append(f"standard requires a non-empty {field!r}")
    if not _blank(attrs.get("verified_at")) and _parse_when(attrs["verified_at"]) is None:
        problems.append(
            f"verified_at {attrs.get('verified_at')!r} is not an ISO-8601 timestamp"
        )
    return problems


def registry_stale(
    entry: Mapping[str, Any],
    *,
    max_age_days: Optional[float] = None,
    now: Optional[datetime] = None,
) -> Optional[str]:
    """Why this registry entry is not "verified now", or ``None`` if it is.

    ``max_age_days is None`` means the domain declared no expiry — in which case
    an entry never goes stale, but the read face must say "no expiry declared"
    rather than treat old evidence as fresh. A missing/invalid ``verified_at`` is
    stale by definition (a verification nobody dated is not a verification).
    """
    when = _parse_when(entry.get("verified_at")) if isinstance(entry, Mapping) else None
    if when is None:
        return "verified_at missing or unparseable"
    # An entry explicitly marked unverified/unknown is never "verified", no matter
    # what date it carries — this is how the shipped skeleton stays honest.
    license_ = entry.get("license") if isinstance(entry, Mapping) else None
    if isinstance(license_, str) and license_.strip().upper() in ("UNVERIFIED", "UNKNOWN"):
        return f"license marked {license_.strip().upper()}"
    if max_age_days is None:
        return None
    now = now or datetime.now(timezone.utc)
    if (now - when).days > float(max_age_days):
        return f"verified_at older than {max_age_days} days"
    return None


# ---------------------------------------------------------------- alignment


def validate_standard_alignment(attrs: Any) -> list[str]:
    """Every problem with an alignment's ``attrs``; empty list means valid.

    ``attrs`` carries the *target* (``standard`` id, ``term`` id, ``relation``)
    and the evidence. The entity being aligned lives in the unit's external key,
    not here — same shape as a crosswalk.
    """
    if not isinstance(attrs, dict):
        return ["standard alignment attrs must be a dict"]
    problems: list[str] = []
    for field in ("standard", "term"):
        if _blank(attrs.get(field)):
            problems.append(f"alignment requires a non-empty {field!r}")
    relation = attrs.get("relation")
    if relation not in SKOS_RELATIONS:
        problems.append(f"relation {relation!r} is not one of {list(SKOS_RELATIONS)}")

    confidence = attrs.get("confidence")
    if confidence is not None:
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
            problems.append("confidence must be a number")
        elif not (0.0 <= float(confidence) <= 1.0):
            problems.append("confidence must be within [0, 1]")

    # Evidence is the only material a reviewer has; absent/empty is refused the
    # way the proposal inbox refuses an empty evidence object.
    evidence = attrs.get("evidence")
    if evidence is None or (isinstance(evidence, str) and not evidence.strip()):
        problems.append("alignment requires non-empty evidence")
    elif isinstance(evidence, (dict, list)) and len(evidence) == 0:
        problems.append("alignment requires non-empty evidence")
    return problems


def entity_of(external_key: str) -> str:
    """The entity endpoint half of an alignment key.

    Alignment keys are ``<type>:<entity_key>#<standard>:<term>``. The part before
    ``#`` is the near end (the entity that must already exist); this is what the
    write path checks for existence, the counterpart of a crosswalk's own end.
    """
    return (external_key or "").split("#", 1)[0]


def entity_identity(kind: str, external_key: str) -> str:
    """The near-endpoint identity an alignment key uses for one stored unit.

    Normally a unit key is bare and its identity is ``<kind>:<key>``. A domain may
    already store kind-prefixed keys (fd-open-data does, to keep province code 12
    and industry code 12 apart), in which case prefixing again would make every
    alignment miss its own entity.
    """
    return (external_key if external_key.startswith(f"{kind}:")
            else f"{kind}:{external_key}")


def alignment_key(entity_type: str, entity_key: str, standard: str, term: str) -> str:
    """The KU external key for one alignment: entity + target, all semantic.

    Includes the standard and term so one entity may align to several terms /
    standards without its keys colliding; the entity stays the prefix so the
    near-endpoint existence rule is the same one crosswalks use.
    """
    for name, value in (
        ("entity_type", entity_type),
        ("entity_key", entity_key),
        ("standard", standard),
        ("term", term),
    ):
        if _blank(value):
            raise StandardAlignmentError(f"alignment key requires a non-empty {name}")
    return f"{entity_type.strip()}:{entity_key.strip()}#{standard.strip()}:{term.strip()}"


def is_confirmed(attrs: Mapping[str, Any], *, threshold: Optional[float]) -> bool:
    """Whether an alignment has a confidence a human stood behind.

    Absent confidence fails closed, exactly like a crosswalk: a mapping nobody put
    a number on has not been reviewed, and counting it would inflate coverage with
    the very rows still awaiting review.
    """
    confidence = attrs.get("confidence") if isinstance(attrs, Mapping) else None
    if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
        return False
    if threshold is None:
        return True
    return float(confidence) >= float(threshold)


# ----------------------------------------------------------------- ledger


def effective_state(
    alignment: Mapping[str, Any],
    *,
    registry: Mapping[str, Mapping[str, Any]],
    threshold: Optional[float],
    max_age_days: Optional[float],
    now: Optional[datetime] = None,
) -> str:
    """One alignment's effective state, the honest answer to "may I rely on it".

    Precedence: an unregistered standard is ``unregistered``; a registered but
    stale one is ``stale``; a well-verified one below the confidence threshold is
    ``low_confidence``; only a confident alignment on a live standard is
    ``aligned``.
    """
    standard = alignment.get("standard")
    entry = registry.get(standard) if isinstance(standard, str) else None
    if entry is None:
        return "unregistered"
    if registry_stale(entry, max_age_days=max_age_days, now=now) is not None:
        return "stale"
    if not is_confirmed(alignment, threshold=threshold):
        return "low_confidence"
    return "aligned"


def coverage_ledger(
    entities: Sequence[str],
    *,
    alignments: Sequence[Mapping[str, Any]],
    deliberate: Optional[Mapping[str, str]] = None,
    registry: Optional[Mapping[str, Mapping[str, Any]]] = None,
    threshold: Optional[float] = None,
    max_age_days: Optional[float] = None,
    now: Optional[datetime] = None,
) -> dict:
    """Coverage + honesty for one standard scope, as plain data.

    Rules the spec pins and this function enforces:

    * an entity counts once, however many alignments it has (a set, not a sum);
    * only ``aligned``-state alignments count toward coverage — low-confidence,
      stale and unregistered do not;
    * ``deliberate`` (entity -> reason) is reported **separately** from the
      unaligned gap, never merged into one "problems" count.

    ``alignments`` items carry ``entity`` (the near-endpoint key), ``standard``,
    ``relation``, and optionally ``confidence``. ``registry`` maps standard id ->
    entry with ``verified_at``.
    """
    registry = registry or {}
    deliberate = deliberate or {}
    ents = list(dict.fromkeys(entities))  # de-dup, keep order
    ent_set = set(ents)

    aligned: set[str] = set()
    low_confidence: set[str] = set()
    stale: set[str] = set()
    unregistered: set[str] = set()

    for a in alignments:
        ent = a.get("entity")
        if ent not in ent_set:
            continue  # an alignment to an entity outside this scope contributes nothing
        state = effective_state(
            a,
            registry=registry,
            threshold=threshold,
            max_age_days=max_age_days,
            now=now,
        )
        if state == "aligned":
            aligned.add(ent)
        elif state == "low_confidence":
            low_confidence.add(ent)
        elif state == "stale":
            stale.add(ent)
        else:
            unregistered.add(ent)

    # A deliberately-unmapped entity is neither aligned nor a gap.
    deliberate_here = {e for e in ent_set if e in deliberate}
    unaligned = ent_set - aligned - deliberate_here

    denominator = len(ents)
    return {
        "denominator": denominator,
        "aligned": sorted(aligned),
        "deliberate_not_aligned": sorted(deliberate_here),
        "unaligned": sorted(unaligned),
        # Diagnose *why* an unaligned entity was not counted, without merging it
        # into the gap count.
        "low_confidence": sorted(low_confidence - aligned),
        "stale": sorted(stale - aligned - low_confidence),
        "unregistered": sorted(unregistered - aligned - low_confidence - stale),
        "coverage": (len(aligned) / denominator) if denominator else 0.0,
    }


def two_way_diff(declared: Sequence[str], landed: Sequence[str]) -> dict:
    """Declared-vs-landed difference, both directions.

    Used to keep an external "we adopt these standards" claim honest: a standard
    on the claim list with no verified alignment is ``declared_not_landed``, and
    an alignment to a standard nobody claimed is ``landed_not_declared``. An
    external claim must be derived from this, never hand-written.
    """
    d = set(declared)
    l = set(landed)
    return {
        "declared_not_landed": sorted(d - l),
        "landed_not_declared": sorted(l - d),
    }


# --------------------------------------------------------- read face (DB)


def load_registry(conn: Any, *, domain_key: str) -> dict:
    """``{standard_id: attrs}`` for the domain's live registry units."""
    rows = conn.execute(
        "SELECT external_key, attrs FROM knowledge_units "
        "WHERE namespace = %s AND kind = 'standard' "
        "  AND (tags->>'deleted') IS NULL",
        (domain_key,),
    ).fetchall()
    return {r["external_key"]: (r["attrs"] or {}) for r in rows}


def load_alignments(conn: Any, *, domain_key: str) -> list[dict]:
    """Alignments shaped for :func:`coverage_ledger` (entity = near endpoint)."""
    rows = conn.execute(
        "SELECT external_key, attrs FROM knowledge_units "
        "WHERE namespace = %s AND kind = 'standard-alignment' "
        "  AND (tags->>'deleted') IS NULL",
        (domain_key,),
    ).fetchall()
    out: list[dict] = []
    for r in rows:
        attrs = r["attrs"] or {}
        out.append(
            {
                "entity": entity_of(r["external_key"]),
                "standard": attrs.get("standard"),
                "relation": attrs.get("relation"),
                "confidence": attrs.get("confidence"),
            }
        )
    return out


def coverage_from_domain(
    conn: Any,
    *,
    domain_key: str,
    entities: Sequence[str],
    deliberate: Optional[Mapping[str, str]] = None,
    threshold: Optional[float] = None,
    max_age_days: Optional[float] = None,
) -> dict:
    """The coverage/honesty ledger for a domain, read from its own KU rows.

    ``entities`` is the entity universe the caller cares about (the console passes
    the domain's live entity endpoints). Registry and alignments are read from the
    domain's ``standard`` / ``standard-alignment`` units — no second source.
    """
    return coverage_ledger(
        entities,
        alignments=load_alignments(conn, domain_key=domain_key),
        deliberate=deliberate,
        registry=load_registry(conn, domain_key=domain_key),
        threshold=threshold,
        max_age_days=max_age_days,
    )
