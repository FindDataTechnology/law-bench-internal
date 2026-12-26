"""Video metrics ontology registration in Zhiyantai.

Covers the first real ``metric`` domain: data-ontology template gains the
``metric`` closed vocabulary, the ``video-metrics`` domain is created and
re-anchored, 24 metric units + 4 layer concepts + reference edges are written
through authoring, and publishing yields an idempotent snapshot that fd-caas can
consume as the machine pull payload.
"""

from __future__ import annotations

import json

import pytest

from src.bench import (
    authoring,
    coverage_view,
    templates,
    video_metrics_ontology,
    workspaces,
)
from src.bench.promotion import SENSITIVITY_LEVELS
from src.bench.tiers import TIERS
from src.eval.store import ensure_schema


@pytest.fixture()
def db_conn(empty_db):  # noqa: F811 - provided by tests/conftest.py
    ensure_schema(db_path=empty_db)
    yield empty_db


def _seed_data_ontology_template(conn):
    return templates.create_template(
        conn,
        name="data-ontology",
        schema={
            "entity_types": ["dataset", "entity", "field", "concept"],
            "concept_structures": {
                "field": ["dataset", "name", "type", "nullable", "unique"],
                "entity": ["key", "name", "primary_key", "source_dataset"],
                "concept": ["definition", "source_refs"],
                "dataset": ["key", "name", "source_kind", "row_count", "columns"],
            },
            "relationship_kinds": ["n:1", "1:n", "m:n", "has_field", "references"],
            "tier_vocabulary": list(TIERS),
            "sensitivity_vocabulary": list(SENSITIVITY_LEVELS),
            "corpus_declaration": {"source_types": []},
            "layer": "industry",
            "authority": {"kind": "platform"},
        },
        created_by="system:test",
    )


def test_seed_shape_is_complete():
    seed = video_metrics_ontology.load_seed()
    assert seed["domain"]["key"] == "video-metrics"
    assert len(seed["metrics"]) == 24
    assert len(seed["layer_concepts"]) == 4
    er = next(m for m in seed["metrics"] if m["key"] == "engagement_rate")
    attrs = er["attrs"]
    assert er["metric_id"] == "fd-caas.content.engagement_rate"
    assert attrs["formula"] == "(likes + comments + collects + shares) / views"
    assert "4 位小数" in attrs["rounding"]
    assert "views 缺失或 views<=0" in attrs["null_semantics"]
    assert "demo:*" in attrs["excluded_sources"]
    assert attrs["data_source_verified_at"] is None
    for metric in seed["metrics"]:
        assert metric["attrs"]["metric_id"] == metric["metric_id"]
        for required in ("key", "name", "layer", "definition", "formula",
                         "unit", "grain", "sources", "owner", "status"):
            assert metric["attrs"].get(required) not in (None, "", [])


def test_register_publishes_video_metrics_ontology_idempotently(db_conn, tmp_path):
    _seed_data_ontology_template(db_conn)
    snapshot_path = tmp_path / "video-metrics-ontology.json"

    first = video_metrics_ontology.register(
        db_conn, actor="operator:test", export_snapshot=snapshot_path,
    )
    assert first["template"] == {"name": "data-ontology", "version": 2, "changed": True}
    assert first["domain"]["key"] == "video-metrics"
    assert first["domain"]["template_version"] == 2
    assert first["written"] == {"concepts": 4, "metrics": 24, "relationships": 37}
    assert first["publication"]["version"] == 1
    digest = first["publication"]["digest"]
    assert len(digest) == 64 and all(c in "0123456789abcdef" for c in digest)

    latest = templates.get_template(db_conn, name="data-ontology")
    assert latest["version"] == 2
    assert "metric" in latest["schema"]["entity_types"]
    assert latest["schema"]["concept_structures"]["metric"] == (
        video_metrics_ontology.METRIC_STRUCTURE
    )

    domain = workspaces.get_domain(db_conn, domain_key="video-metrics")
    assert domain["template_name"] == "data-ontology"
    assert domain["template_version"] == 2
    # Must live under data-ontology so the template's rulers resolve.
    assert domain["path"] == "data-ontology/video-metrics"

    counts = {
        r["kind"]: r["n"]
        for r in db_conn.execute(
            "SELECT kind, COUNT(*) AS n FROM knowledge_units "
            "WHERE namespace = 'video-metrics' AND (tags->>'deleted') IS NULL "
            "GROUP BY kind"
        ).fetchall()
    }
    assert counts == {"metric": 24, "concept": 4, "references": 37}

    # Derived metric -> input metric edge exists and is readable.
    edge_key = authoring.relationship_external_key(
        from_key="fd-caas.content.engagement_rate",
        kind="references",
        to_key="fd-caas.content.views",
    )
    edge = authoring.authoring_get_unit(
        db_conn, domain_key="video-metrics", kind="references", external_key=edge_key,
    )
    assert edge is not None
    assert edge["attrs"]["from_key"] == "fd-caas.content.engagement_rate"
    assert edge["attrs"]["to_key"] == "fd-caas.content.views"

    # Published pull payload has the exact shape fd-caas consumes.
    payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
    assert payload["domain"] == "video-metrics"
    assert payload["template_name"] == "data-ontology"
    assert payload["template_version"] == 2
    assert payload["publication_version"] == 1
    assert payload["digest"] == digest
    assert len(payload["entities"]) == 28
    metric_entities = [e for e in payload["entities"] if e["kind"] == "metric"]
    assert len(metric_entities) == 24
    assert len(payload["relationships"]) == 37
    er = next(e for e in metric_entities
              if e["external_key"] == "fd-caas.content.engagement_rate")
    assert er["attrs"]["formula"] == "(likes + comments + collects + shares) / views"
    assert er["tier"] == "silver"

    # Coverage policy declares video-metrics metric/concept as deliberate.
    coverage = coverage_view.domain_coverage(db_conn, domain=domain)
    assert coverage["deliberate"]["count"] == 28
    assert coverage["denominator"] == 0
    assert coverage["ratio"] is None

    # Second run: nothing rewritten, same publication version/digest.
    second = video_metrics_ontology.register(
        db_conn, actor="operator:test", export_snapshot=snapshot_path,
    )
    assert second["template"]["changed"] is False
    assert second["domain"]["changed"] is False
    assert second["written"] == {"concepts": 0, "metrics": 0, "relationships": 0}
    assert second["publication"]["version"] == 1
    assert second["publication"]["digest"] == digest


def test_dry_run_writes_nothing(db_conn):
    _seed_data_ontology_template(db_conn)
    out = video_metrics_ontology.register(
        db_conn, actor="operator:test", dry_run=True,
    )
    assert out["dry_run"] is True
    assert out["template"]["version"] == 2
    assert workspaces.get_domain(db_conn, domain_key="video-metrics") is None
    assert templates.get_template(db_conn, name="data-ontology")["version"] == 1