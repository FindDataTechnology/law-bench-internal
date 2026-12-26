"""Register the fd-caas video content metrics as a first-class Zhiyantai ontology.

The metric semantics live in the Zhiyantai ontology system (data-ontology
template + a ``video-metrics`` domain), not in fd-caas code.  This module is
the idempotent registration path:

1. extend the ``data-ontology`` template with the ``metric`` entity type and
   its closed structural fields (version bump through the readiness gate);
2. create / re-anchor the ``video-metrics`` domain on that template version;
3. write the 24 metric knowledge units, four layer concepts and their
   ``references`` relationships through ``authoring`` (the kernel write path);
4. publish the domain and (optionally) export the exact machine pull payload
   that fd-caas consumes.

It is a command-line operator action: callers pass a human/operator actor, not
an ``agent:`` / ``fleet:`` identity, because template version changes and domain
creation are hard-stop actions.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Optional

from . import authoring, distribution, templates, template_readiness, workspaces

DEFAULT_DATA_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "ontology" / "video_content_metrics.json"
)
TEMPLATE_NAME = "data-ontology"
DOMAIN_KEY = "video-metrics"

#: Closed structural fields for a metric unit.  ``concept_structures`` describes
#: what a reviewer should see on a metric; the payload itself lives in ``attrs``
#: and is also rendered as Markdown in ``body``.
METRIC_STRUCTURE = [
    "metric_id",
    "key",
    "name",
    "layer",
    "definition",
    "formula",
    "unit",
    "grain",
    "window",
    "sources",
    "owner",
    "polarity",
    "threshold_policy",
    "aggregation",
    "rounding",
    "null_semantics",
    "trust_levels",
    "excluded_sources",
    "comparable_dimensions",
    "caveats",
    "status",
    "definition_version",
    "definition_reviewed_at",
    "data_source_verified_at",
    "code_binding",
]


def load_seed(path: Optional[Path] = None) -> dict:
    """Load and lightly validate the checked-in video metrics payload."""
    p = Path(path) if path is not None else DEFAULT_DATA_PATH
    data = json.loads(p.read_text(encoding="utf-8"))
    domain = data.get("domain") or {}
    metrics = data.get("metrics") or []
    if domain.get("key") != DOMAIN_KEY:
        raise ValueError(f"seed domain.key must be {DOMAIN_KEY!r}, got {domain.get('key')!r}")
    if not metrics:
        raise ValueError("seed has no metrics")
    ids = [m.get("metric_id") for m in metrics]
    if any(not mid for mid in ids) or len(set(ids)) != len(ids):
        raise ValueError("every metric needs a unique metric_id")
    for metric in metrics:
        attrs = metric.get("attrs") or {}
        missing = [k for k in ("key", "name", "layer", "definition", "formula") if not attrs.get(k)]
        if missing:
            raise ValueError(
                f"metric {metric.get('metric_id')!r} missing attrs: {', '.join(missing)}"
            )
        if attrs.get("metric_id") != metric["metric_id"]:
            raise ValueError(
                f"metric {metric['metric_id']!r} attrs.metric_id mismatch"
            )
    return data


def build_metric_template_schema(base: dict) -> dict:
    """Return a copy of ``base`` with the ``metric`` entity type appended."""
    schema = copy.deepcopy(base)
    entities = list(schema.get("entity_types") or [])
    if "metric" not in entities:
        entities.append("metric")
    schema["entity_types"] = entities
    structures = dict(schema.get("concept_structures") or {})
    structures["metric"] = list(METRIC_STRUCTURE)
    schema["concept_structures"] = structures
    return schema


def _ensure_template(conn: Any, *, actor: str, dry_run: bool) -> tuple[dict, bool]:
    latest = templates.get_template(conn, name=TEMPLATE_NAME)
    if latest is None:
        raise ValueError(f"template {TEMPLATE_NAME!r} not found")
    schema = latest["schema"]
    structures = schema.get("concept_structures") or {}
    if "metric" in (schema.get("entity_types") or []) and "metric" in structures:
        return latest, False
    upgraded = build_metric_template_schema(schema)
    if dry_run:
        return {"name": TEMPLATE_NAME, "version": int(latest["version"]) + 1,
                "schema": upgraded}, True
    promoted = template_readiness.promote_template_via_gate(
        conn, name=TEMPLATE_NAME, schema=upgraded, created_by=actor,
    )
    return promoted, True


def _ensure_domain(
    conn: Any, *, seed: dict, template_version: int, actor: str, dry_run: bool,
) -> tuple[Optional[dict], bool]:
    domain = workspaces.get_domain(conn, domain_key=DOMAIN_KEY)
    if domain is None:
        if dry_run:
            return None, True
        # The data-ontology template declares the dataset-entity-declaration
        # ruler, which resolves in the data-ontology domain tree.  Make sure
        # the root domain exists (fresh databases may hold the template only)
        # and place video-metrics under it.
        if workspaces.get_domain(conn, domain_key=TEMPLATE_NAME) is None:
            workspaces.instantiate_domain(
                conn,
                key=TEMPLATE_NAME,
                name="数据本体",
                template_name=TEMPLATE_NAME,
                template_version=template_version,
                created_by=actor,
            )
        created = workspaces.instantiate_domain(
            conn,
            key=DOMAIN_KEY,
            name=(seed.get("domain") or {}).get("name") or "视频内容指标本体",
            template_name=TEMPLATE_NAME,
            template_version=template_version,
            created_by=actor,
            parent_key=TEMPLATE_NAME,
        )
        return created, True
    if domain.get("template_name") != TEMPLATE_NAME:
        raise ValueError(
            f"domain {DOMAIN_KEY!r} is anchored to {domain.get('template_name')!r}, "
            f"expected {TEMPLATE_NAME!r}"
        )
    if int(domain.get("template_version") or 0) < int(template_version):
        if dry_run:
            return domain, True
        workspaces.reanchor_template(
            conn, domain_key=DOMAIN_KEY, to_version=int(template_version), actor=actor,
        )
        domain = workspaces.get_domain(conn, domain_key=DOMAIN_KEY)
        return domain, True
    return domain, False


def _metric_body(attrs: dict) -> str:
    lines = [
        f"# {attrs.get('name') or attrs.get('key')}",
        "",
        f"- 指标 ID：`{attrs.get('metric_id')}`",
        f"- 分层：`{attrs.get('layer')}`",
        f"- 定义：{attrs.get('definition')}",
        f"- 公式：`{attrs.get('formula')}`",
        f"- 单位：`{attrs.get('unit')}`；粒度：`{attrs.get('grain')}`",
        f"- 窗口：{attrs.get('window')}",
        f"- 来源：{', '.join(attrs.get('sources') or [])}",
        f"- 空值语义：{attrs.get('null_semantics')}",
        f"- 舍入：{attrs.get('rounding')}",
        f"- 可信来源：{', '.join(attrs.get('trust_levels') or [])}；排除：{', '.join(attrs.get('excluded_sources') or [])}",
        f"- 状态：`{attrs.get('status')}` · 定义 v{attrs.get('definition_version')} · 复核 {attrs.get('definition_reviewed_at')}",
        f"- 平台取数实测：{attrs.get('data_source_verified_at') or '未验证'}",
        f"- 代码绑定：`{attrs.get('code_binding')}`",
        "",
        "## 边界与注意事项",
    ]
    lines.extend(f"- {c}" for c in (attrs.get("caveats") or []))
    return "\n".join(lines) + "\n"


def _layer_body(concept: dict) -> str:
    return (
        f"# {concept['name']}\n\n"
        f"- 分层键：`{concept['key']}`\n"
        f"- 定义：{concept['definition']}\n"
    )


def _upsert_unit(
    conn: Any, *, domain_key: str, kind: str, external_key: str, body: str,
    attrs: dict, actor: str, source_name: str,
) -> bool:
    """Create/update one unit only when content changed. Returns True when written."""
    existing = authoring.authoring_get_unit(
        conn, domain_key=domain_key, kind=kind, external_key=external_key,
    )
    if (
        existing is not None
        and not (existing.get("tags") or {}).get("deleted")
        and existing.get("body") == body
        and (existing.get("attrs") or {}) == attrs
    ):
        return False
    authoring.authoring_create_unit(
        conn,
        domain_key=domain_key,
        kind=kind,
        external_key=external_key,
        body=body,
        operator=actor,
        tags={"sensitivity": "internal", "status": "active", "ontology_version": 1},
        attrs=attrs,
        tier="silver",
        provenance={"operator": actor, "via": "register_video_metrics_ontology",
                    "source_file": source_name},
    )
    return True


def write_units(conn: Any, *, seed: dict, actor: str, source_name: str) -> dict:
    """Write layer concepts, metric units and reference edges. Idempotent."""
    written = {"concepts": 0, "metrics": 0, "relationships": 0}
    layer_keys: dict[str, str] = {}
    for concept in seed.get("layer_concepts") or []:
        layer_keys[concept["key"]] = concept["key"]
        attrs = {
            "layer": concept["key"],
            "name": concept["name"],
            "definition": concept["definition"],
            "order": concept.get("order", 0),
            "status": "active",
            "definition_version": seed.get("ontology_version", 1),
            "definition_reviewed_at": "2026-12-26",
        }
        if _upsert_unit(
            conn, domain_key=DOMAIN_KEY, kind="concept",
            external_key=concept["key"], body=_layer_body(concept), attrs=attrs,
            actor=actor, source_name=source_name,
        ):
            written["concepts"] += 1

    metric_keys: set[str] = set()
    for metric in seed["metrics"]:
        attrs = metric["attrs"]
        metric_keys.add(metric["metric_id"])
        if _upsert_unit(
            conn, domain_key=DOMAIN_KEY, kind="metric",
            external_key=metric["metric_id"], body=_metric_body(attrs), attrs=attrs,
            actor=actor, source_name=source_name,
        ):
            written["metrics"] += 1

    edges: list[tuple[str, str]] = []
    # Metric -> its layer concept.
    for metric in seed["metrics"]:
        layer_key = f"layer:{metric['layer']}"
        if layer_key in layer_keys:
            edges.append((metric["metric_id"], layer_key))
    # Declared metric-to-metric references (e.g. derived rate -> its inputs).
    for rel in seed.get("relationships") or []:
        if rel.get("kind") != "references":
            continue
        src, dst = rel.get("from"), rel.get("to")
        if src in metric_keys and dst in metric_keys:
            edges.append((src, dst))
    seen: set[tuple[str, str]] = set()
    for src, dst in edges:
        if (src, dst) in seen:
            continue
        seen.add((src, dst))
        external_key = authoring.relationship_external_key(
            from_key=src, kind="references", to_key=dst,
        )
        existing = authoring.authoring_get_unit(
            conn, domain_key=DOMAIN_KEY, kind="references", external_key=external_key,
        )
        if existing is not None and not (existing.get("tags") or {}).get("deleted"):
            continue
        authoring.authoring_create_relationship(
            conn,
            domain_key=DOMAIN_KEY,
            kind="references",
            from_key=src,
            to_key=dst,
            body=f"{src} references {dst}",
            operator=actor,
            attrs={"semantic": "metric_dependency"},
        )
        written["relationships"] += 1
    return written


def export_payload(conn: Any, *, domain_key: str = DOMAIN_KEY,
                   version: Optional[int] = None) -> dict:
    """Build the exact payload served by the Zhiyantai distribution pull API."""
    publication = distribution.get_publication(conn, domain_key=domain_key, version=version)
    if publication is None:
        raise ValueError(f"domain {domain_key!r} has no publication")
    manifest = publication.get("manifest") or {}
    return {
        "domain": manifest.get("domain") or domain_key,
        "template_name": manifest.get("template_name"),
        "template_version": manifest.get("template_version"),
        "publication_version": publication["version"],
        "digest": publication["digest"],
        "entities": manifest.get("entities") or [],
        "relationships": manifest.get("relationships") or [],
        "changelog": publication.get("changelog"),
    }


def register(
    conn: Any,
    *,
    data_path: Optional[Path] = None,
    actor: str = "operator:video-metrics-ontology",
    dry_run: bool = False,
    export_snapshot: Optional[Path] = None,
    publish: bool = True,
) -> dict:
    """End-to-end idempotent registration; returns a JSON-serializable summary."""
    seed = load_seed(data_path)
    source = Path(data_path) if data_path is not None else DEFAULT_DATA_PATH
    template, template_changed = _ensure_template(conn, actor=actor, dry_run=dry_run)
    domain, domain_changed = _ensure_domain(
        conn, seed=seed, template_version=int(template["version"]),
        actor=actor, dry_run=dry_run,
    )
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "template": {"name": TEMPLATE_NAME, "version": int(template["version"]),
                         "changed": template_changed},
            "domain": {"key": DOMAIN_KEY, "changed": domain_changed},
            "units": {"metrics": len(seed["metrics"]),
                      "concepts": len(seed.get("layer_concepts") or [])},
            "published": False,
        }
    written = write_units(conn, seed=seed, actor=actor, source_name=source.name)
    publication = None
    if publish:
        publication = distribution.publish_domain(
            conn, domain_key=DOMAIN_KEY, published_by=actor,
        )
    snapshot_path = None
    if export_snapshot is not None:
        payload = export_payload(conn, domain_key=DOMAIN_KEY)
        target = Path(export_snapshot)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
        snapshot_path = str(target)
    return {
        "ok": True,
        "dry_run": False,
        "template": {
            "name": TEMPLATE_NAME,
            "version": int(template["version"]),
            "changed": template_changed,
        },
        "domain": {"key": DOMAIN_KEY, "changed": domain_changed,
                   "template_version": (domain or {}).get("template_version")},
        "written": written,
        "publication": None if publication is None else {
            "version": publication["version"],
            "digest": publication["digest"],
            "published_by": publication.get("published_by"),
        },
        "snapshot_path": snapshot_path,
    }