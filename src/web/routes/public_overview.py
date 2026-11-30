"""Anonymous read-only platform overview for the public API pod.

Change ``add-bench-public-overview-tier``: one narrowly-exempted endpoint,
``GET /api/public/overview``, that lets unauthenticated callers (the intro
website via same-origin proxy, external evaluators) read the platform's
published-ontology state:

- ``as_of``: the newest ``published_at`` among the listed snapshots — the
  *data's* timestamp, never the server clock (an empty state yields ``null``).
  This is the honest-freshness contract the website's hydration layer relies
  on: a stale overview never masquerades as fresh.
- ``ontology_versions``: the LATEST published version per domain
  (``domain_key``/``version``/``digest``/``published_at``/``counts``), a
  read-only projection of the ``ontology_publications`` rows owned by
  ``src.bench.distribution`` (same digest values the distribution pull API
  serves — the overview is not a second publication surface).
- ``totals``: platform-level sums over those latest snapshots.
- ``assets``: the LATEST published version per (domain, asset-kind) for the
  typed non-ontology assets (rulers, gold sets, …): ``domain_key``/``kind``/
  ``label``/``version``/``digest``/``published_at``/``shape_version``/
  ``entry_count``/``status``. Identity and size only — the manifest's entry
  ``name``/``summary`` (summary is content, it enters the digest) is counted,
  never emitted. A digest that no longer matches the frozen manifest is marked
  ``missing`` rather than served as healthy. Read from ``asset_publications``
  directly, so no domain-pack import is needed on the public pod.

What deliberately does NOT leave the building: the manifest itself (it carries
every unit's ``body`` — corpus content), the changelog, ``published_by``, and
consumer/credential rows. Counts are *derived from* the manifest without
emitting it.

Degradation is honest: a database failure yields ``503`` with an error class
reason (never an exception string — DSN/host details must not leak), and there
is no stale-cache fallback. The route is strictly read-only: no table writes,
no ``last_used_at`` touches (it consumes no credential at all).

Sibling paths under ``/api/public/`` are registered as an authenticated
catch-all so an anonymous caller gets ``401`` (constructor-level auth runs
before the handler) instead of FastAPI's default route-less ``404`` — the
exemption covers exactly one path and nothing around it. A valid key on a
sibling still 404s (nothing is served there).
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from fd_ontology_kernel import manifest as kernel_manifest

from ...bench import publication_kinds
from .. import i18n
from ..deps import DbConn, get_db

router = APIRouter(prefix="/api/public")

# The exact path registered as the public pod's app-level auth exemption.
OVERVIEW_PATH = "/api/public/overview"

# Tiers always present in the distribution payload (a tier outside this set is
# still counted — added honestly to the dict rather than dropped).
_TIERS = ("gold", "silver", "bronze")

# Bound each read. The public pod reads a read-replica that is re-dumped in
# place every 15 min (pg_dump --clean); during that restore the DDL waits on
# relation locks held by readers, and a reader that hangs both sees a multi-
# second stall AND starves the restore. A statement timeout turns a lock-wait
# into a fast, honest 503 (ontology) / assets_error (assets) and shortens the
# read-side lock hold, so the restore drains instead of deadlocking.
_STATEMENT_TIMEOUT_MS = 3000

# Latest publication per domain. DISTINCT ON pins one row per domain at the
# highest version; the join resolves the publication's domain_id to its public
# domain key (workspaces owns the domains table).
_LATEST_SQL = (
    "SELECT DISTINCT ON (p.domain_id) "
    "d.key AS domain_key, p.version, p.digest, p.published_at, p.manifest "
    "FROM ontology_publications p "
    "JOIN domains d ON d.id = p.domain_id "
    # Per-domain visibility (change redesign-facet-bench-resources): 'private'
    # domains never appear on the anonymous overview; 'public'/'login' do (the
    # overview is summary-level; detail gating happens on the authenticated face).
    # Archived domains are a soft exit (change optimize-bench-domain-estate):
    # their historical publications must not keep them on the public face.
    "WHERE COALESCE(d.visibility, 'public') <> 'private' "
    "AND d.archived_at IS NULL "
    "ORDER BY p.domain_id, p.version DESC"
)

_ROW_FIELDS = ("domain_key", "version", "digest", "published_at", "manifest")

# Latest typed asset publication per (domain, kind). Unlike ontology, the set of
# kinds is deployment-registered and CANNOT be trusted to be loaded in this
# process (the public app does not import the domain packs), so we read what was
# actually published from the table rather than iterating a registry. No
# registry dependence is what keeps the projection honest: a published row is
# the truth, registered-or-not.
_LATEST_ASSET_SQL = (
    "SELECT DISTINCT ON (p.domain_id, p.asset_kind) "
    "d.key AS domain_key, p.asset_kind, p.version, p.digest, "
    "p.shape_version, p.published_at, p.manifest "
    "FROM asset_publications p "
    "JOIN domains d ON d.id = p.domain_id "
    # Same rules as the ontology projection above: a private domain's assets
    # are not anonymous either, and archived domains leave the face.
    "WHERE COALESCE(d.visibility, 'public') <> 'private' "
    "AND d.archived_at IS NULL "
    "ORDER BY p.domain_id, p.asset_kind, p.version DESC"
)

_ASSET_ROW_FIELDS = (
    "domain_key",
    "asset_kind",
    "version",
    "digest",
    "shape_version",
    "published_at",
    "manifest",
)


def _row_values(row: Any) -> tuple:
    """Normalize a driver row (dict-row or tuple) to the projected field order."""
    if isinstance(row, dict):
        return tuple(row.get(k) for k in _ROW_FIELDS)
    return tuple(row)


def _asset_row_values(row: Any) -> tuple:
    """Normalize an asset-publication row to the projected field order."""
    if isinstance(row, dict):
        return tuple(row.get(k) for k in _ASSET_ROW_FIELDS)
    return tuple(row)


def _kind_label(kind: str) -> str:
    """Display label for an asset kind in the default locale, never raising.

    Prefer the registered provider's ``label_key``; if this process has no pack
    loaded (the public pod does not import domain packs), fall back to the
    stable ``bench_catalog.kind.<kind>`` convention the packs use. An unknown
    kind degrades to its raw id — never blank, never invented.
    """
    try:
        key = publication_kinds.resolve(kind)["label_key"]
    except Exception:  # noqa: BLE001 - no pack loaded is a normal public-pod state
        key = f"bench_catalog.kind.{kind}"
    return i18n._walk(i18n.LOCALES.get(i18n.DEFAULT, {}), key) or kind


def _build_assets(rows: list) -> list[dict]:
    """Project latest asset-publication rows into identity-only entries.

    Only identity + size leave the building: ``manifest.entries`` carries each
    asset's ``name``/``summary`` (summary is content and enters the digest) — it
    is counted, never copied. A digest that no longer matches the frozen
    manifest is a tampered/corrupt row: it is marked ``missing`` rather than
    served as healthy.
    """
    out: list[dict] = []
    for row in rows:
        (
            domain_key,
            kind,
            version,
            digest,
            shape_version,
            published_at,
            manifest,
        ) = _asset_row_values(row)
        decoded = _decode_manifest(manifest)
        entries = decoded.get("entries") or []
        item: dict[str, Any] = {
            "domain_key": domain_key,
            "kind": kind,
            "label": _kind_label(kind),
            "version": version,
            "digest": digest,
            "published_at": _iso(published_at),
            "shape_version": shape_version,
            "entry_count": len(entries) if isinstance(entries, list) else 0,
            "status": "ok",
        }
        if not isinstance(digest, str) or not digest:
            item["status"] = "missing"
            item["reason"] = "digest-missing"
        else:
            try:
                recomputed = kernel_manifest.digest_of(decoded)
            except Exception:  # noqa: BLE001 - undecodable manifest cannot be verified
                recomputed = None
            if recomputed != digest:
                item["status"] = "missing"
                item["reason"] = "digest-mismatch"
        out.append(item)
    return out


def _decode_manifest(raw: Any) -> dict:
    """Decode the publication manifest (jsonb dict or JSON text) to a dict."""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, (str, bytes, bytearray)):
        try:
            decoded = json.loads(bytes(raw).decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw)
        except (ValueError, UnicodeDecodeError):
            return {}
        return decoded if isinstance(decoded, dict) else {}
    return {}


def _count_manifest(manifest: dict) -> dict:
    """Derive tier/shape counts from a manifest WITHOUT emitting its content.

    The manifest's ``entities``/``relationships`` entry lists carry every
    unit's ``body`` — counted here, never copied into the response.
    """
    entities = manifest.get("entities") or []
    relations = manifest.get("relationships") or []
    by_tier: dict[str, int] = {tier: 0 for tier in _TIERS}
    for entry in [*entities, *relations]:
        if not isinstance(entry, dict):
            continue
        tier = entry.get("tier")
        by_tier[tier] = by_tier.get(tier, 0) + 1
    return {"entities": len(entities), "relations": len(relations), "by_tier": by_tier}


def _ts_key(val: Any) -> Optional[datetime]:
    """Comparable datetime for freshness ordering; ``None`` when unusable."""
    if isinstance(val, datetime):
        return val
    if isinstance(val, str):
        try:
            return datetime.fromisoformat(val)
        except ValueError:
            return None
    return None


def _iso(val: Any) -> Optional[str]:
    if val is None:
        return None
    return val.isoformat() if hasattr(val, "isoformat") else str(val)


def _build_overview(rows: list, asset_rows: Optional[list] = None) -> dict:
    """Project publication rows into the public payload (pure, no I/O)."""
    versions: list[dict] = []
    totals = {"domains": 0, "entities": 0, "relations": 0, "by_tier": {t: 0 for t in _TIERS}}
    newest_raw: Any = None
    newest_key: Optional[datetime] = None
    for row in rows:
        domain_key, version, digest, published_at, manifest = _row_values(row)
        counts = _count_manifest(_decode_manifest(manifest))
        versions.append(
            {
                "domain_key": domain_key,
                "version": version,
                "digest": digest,
                "published_at": _iso(published_at),
                "counts": counts,
            }
        )
        totals["domains"] += 1
        totals["entities"] += counts["entities"]
        totals["relations"] += counts["relations"]
        for tier, n in counts["by_tier"].items():
            totals["by_tier"][tier] = totals["by_tier"].get(tier, 0) + n
        key = _ts_key(published_at)
        if key is not None and (newest_key is None or key > newest_key):
            newest_key = key
            newest_raw = published_at
    assets = _build_assets(asset_rows or [])
    # The asset publishes are part of the same freshness window: a newer
    # ruler/gold release makes the overview fresher, exactly as a newer
    # ontology snapshot does.
    for asset_row in asset_rows or []:
        key = _ts_key(_asset_row_values(asset_row)[5])
        if key is not None and (newest_key is None or key > newest_key):
            newest_key = key
            newest_raw = _asset_row_values(asset_row)[5]
    # as_of is the DATA's timestamp (newest publish), never the query clock —
    # an overview of untouched data must not look fresh.
    return {
        "as_of": _iso(newest_raw),
        "ontology_versions": versions,
        "assets": assets,
        "totals": totals,
    }


@router.get("/overview")
def public_overview(db: DbConn = Depends(get_db)) -> JSONResponse:
    """Anonymous platform overview (see module docstring for the contract)."""
    # Bound every read below (see _STATEMENT_TIMEOUT_MS). A failed SET is not
    # fatal — the queries then run unbounded as before, exactly the pre-change
    # behavior, so this can only improve liveness.
    try:
        db.execute(f"SET statement_timeout = {_STATEMENT_TIMEOUT_MS}")
    except Exception:  # noqa: BLE001 - a missing bound must not 503 the route
        pass
    try:
        rows = list(db.execute(_LATEST_SQL).fetchall())
    except Exception as exc:  # noqa: BLE001 - degrade honestly, never fake freshness
        # Reason is the exception CLASS only: a string could carry DSN/host
        # internals, which must not cross the anonymous boundary.
        return JSONResponse(
            status_code=503,
            content={"error": "overview unavailable", "reason": type(exc).__name__},
        )
    # Assets degrade independently: a replica without the asset_publications
    # table (or without the pack that writes it) must not take the ontology
    # overview down with it — report the absence instead of failing the whole
    # payload.
    asset_rows: list = []
    assets_error: Optional[str] = None
    try:
        asset_rows = list(db.execute(_LATEST_ASSET_SQL).fetchall())
    except Exception as exc:  # noqa: BLE001 - asset absence is reported, not raised
        assets_error = type(exc).__name__
    payload = _build_overview(rows, asset_rows)
    if assets_error is not None:
        payload["assets_error"] = assets_error
    return JSONResponse(payload)


@router.api_route("/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
def public_overview_no_siblings(rest: str) -> JSONResponse:
    """Authenticated catch-all under ``/api/public/``.

    The constructor-level auth dependency runs BEFORE this handler, so an
    anonymous caller on any sibling path gets ``401`` (the exemption covers
    exactly ``/api/public/overview`` — no prefixes, no wildcards). A validly
    keyed caller reaches the handler and gets ``404``: nothing is served on
    siblings, but the 404 here proves the route boundary, not an open door.
    """
    raise HTTPException(status_code=404, detail="not found")
