"""materialize_fd_open_data_ontology.py: dry-run purity, idempotency, no cross-kind collision."""

import importlib.util
import json
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT = _ROOT / "scripts" / "materialize_fd_open_data_ontology.py"
_PLAN = _ROOT / "data" / "observatory" / "fd_observatory.json"
_DOMAIN = "fd-open-data-ontology"


@pytest.fixture()
def mod():
    spec = importlib.util.spec_from_file_location(
        "materialize_fd_open_data_ontology", _SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _units(conn, domain):
    rows = conn.execute(
        "SELECT kind, count(*) c FROM knowledge_units WHERE namespace=%s "
        "AND (tags->>'deleted') IS NULL GROUP BY kind", (domain,)).fetchall()
    return {r["kind"]: r["c"] for r in rows}


def _duplicate_external_keys(conn, domain):
    return conn.execute(
        "SELECT external_key, count(*) c FROM knowledge_units WHERE namespace=%s "
        "AND (tags->>'deleted') IS NULL GROUP BY external_key HAVING count(*) > 1",
        (domain,)).fetchall()


def test_build_plan_counts_and_kind_prefixes(mod):
    built = mod.build_plan()
    assert built["kinds"] == {
        "country": 249, "place": 31, "industry": 1699,
        "concept": 154, "family": 12,
    }
    assert len(built["relationships"]) == 154

    keys = {u["external_key"] for u in built["units"]}
    # The standards collision case: province code `12` and industry code `12`.
    assert "place:12" in keys and "industry:12" in keys
    assert "12" not in keys
    for e in built["relationships"]:
        assert e["from"] in keys and e["to"] in keys


def test_dry_run_writes_nothing(empty_db, mod, capsys):
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        mod.main(["--dry-run"])
        assert empty_db.execute("SELECT count(*) c FROM domains").fetchone()["c"] == 0
        out = capsys.readouterr().out
        assert "units=2145" in out
        assert "relationships=154" in out
        assert "dry_run=True" in out
    finally:
        close_shared_conn()


def test_materialize_idempotent_and_publishes_without_collision(empty_db, mod):
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        mod.main([])
        expected = {"country": 249, "place": 31, "industry": 1699,
                    "concept": 154, "family": 12, "belongs_to": 154}
        assert _units(empty_db, _DOMAIN) == expected
        assert _duplicate_external_keys(empty_db, _DOMAIN) == []

        mod.main([])  # idempotent: same node/edge counts, no duplicates
        assert _units(empty_db, _DOMAIN) == expected
        assert _duplicate_external_keys(empty_db, _DOMAIN) == []

        mod.main(["--publish"])  # publishes only if no cross-entry key collision
        pub = empty_db.execute(
            "SELECT p.version, p.manifest FROM ontology_publications p "
            "JOIN domains d ON d.id = p.domain_id WHERE d.key = %s "
            "ORDER BY p.version DESC LIMIT 1", (_DOMAIN,)).fetchone()
        assert pub["version"] == 1
        assert len(pub["manifest"]["relationships"]) == 154 > 0
        # Publication identity is the bare external_key: no key may repeat.
        published_keys = [e["external_key"] for e in pub["manifest"]["entities"]]
        assert len(published_keys) == len(set(published_keys)) == 2145
        assert _units(empty_db, _DOMAIN) == expected
        assert _duplicate_external_keys(empty_db, _DOMAIN) == []
    finally:
        close_shared_conn()


@pytest.mark.parametrize("dup_kind", ["place", "concept"])
def test_gate_rejects_duplicate_external_key_before_writing(empty_db, mod, dup_kind):
    """Same-kind and cross-kind duplicates both abort before any DB write."""
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        built = mod.build_plan()
        dup = dict(next(u for u in built["units"] if u["external_key"] == "place:12"))
        dup["kind"] = dup_kind  # same kind for 'place', cross-kind for 'concept'
        built["units"].append(dup)

        with pytest.raises(ValueError, match="external_key collision.*'place:12'"):
            mod._materialize(empty_db, built, publish=True)

        # Nothing was written or published: the gate fired before the first write.
        assert empty_db.execute("SELECT count(*) c FROM domains").fetchone()["c"] == 0
        assert empty_db.execute(
            "SELECT count(*) c FROM ontology_publications").fetchone()["c"] == 0
        assert empty_db.execute(
            "SELECT count(*) c FROM knowledge_units").fetchone()["c"] == 0
    finally:
        close_shared_conn()


def test_event_types_closed_set_and_sources_declare_one(mod):
    assert mod.EVENT_TYPES == ["earnings-announcement", "dividend"]
    built = mod.build_plan()
    decls = built["event_type_declarations"]
    # A real event-type source declares a closed type (业绩公告).
    assert {"source": "eastmoney-disclosure-plan",
            "event_type": "earnings-announcement",
            "locator": "fd-industry-data/spiders/eastmoney-disclosure-plan/manifest.yaml"} in decls
    assert {d["event_type"] for d in decls} <= set(mod.EVENT_TYPES)
    assert len({d["source"] for d in decls}) == len(decls)


def test_each_closed_event_type_is_declarable(mod):
    for event_type in mod.EVENT_TYPES:
        mod.assert_event_types_closed([{"source": "some-source",
                                        "event_type": event_type}])


def test_unknown_event_type_rejected(mod):
    with pytest.raises(ValueError, match="not in the closed event-type set"):
        mod.assert_event_types_closed([{"source": "x", "event_type": "ipo"}])


def test_source_cannot_declare_two_event_types(mod):
    with pytest.raises(ValueError, match="more than one event type"):
        mod.assert_event_types_closed([
            {"source": "x", "event_type": "dividend"},
            {"source": "x", "event_type": "earnings-announcement"},
        ])


def test_build_plan_rejects_unknown_event_type(tmp_path, mod):
    plan = json.loads(_PLAN.read_text(encoding="utf-8"))
    plan["event_type_declarations"].append(
        {"source": "x", "event_type": "ipo"})
    bad = tmp_path / "plan.json"
    bad.write_text(json.dumps(plan), encoding="utf-8")
    with pytest.raises(ValueError, match="not in the closed event-type set"):
        mod.build_plan(plan_path=bad)


def test_materialize_rejects_unknown_event_type_before_writing(empty_db, mod):
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        built = mod.build_plan()
        built["event_type_declarations"].append(
            {"source": "x", "event_type": "ipo"})
        with pytest.raises(ValueError, match="not in the closed event-type set"):
            mod._materialize(empty_db, built, publish=True)
        assert empty_db.execute("SELECT count(*) c FROM domains").fetchone()["c"] == 0
        assert empty_db.execute(
            "SELECT count(*) c FROM knowledge_units").fetchone()["c"] == 0
    finally:
        close_shared_conn()
