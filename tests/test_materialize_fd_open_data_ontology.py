"""materialize_fd_open_data_ontology.py: dry-run purity, idempotency, no cross-kind collision."""

import importlib.util
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT = _ROOT / "scripts" / "materialize_fd_open_data_ontology.py"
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
        "concept": 154, "family": 12, "source": 14,
    }
    assert len(built["relationships"]) == 171

    keys = {u["external_key"] for u in built["units"]}
    # The standards collision case: province code `12` and industry code `12`.
    assert "place:12" in keys and "industry:12" in keys
    assert "12" not in keys
    for e in built["relationships"]:
        assert e["from"] in keys and e["to"] in keys


def test_key_sources_go_from_zero_to_edges(mod, tmp_path):
    """Task 3.3: without the declarations the domain has 0 source units and 0
    source edges; with them every key source has at least one edge."""
    import json

    plan = json.loads((_ROOT / "data" / "observatory" /
                       "fd_observatory.json").read_text(encoding="utf-8"))
    before_plan = tmp_path / "no_sources.json"
    plan.pop("source_declarations")
    before_plan.write_text(json.dumps(plan), encoding="utf-8")

    before = mod.build_plan(plan_path=before_plan)
    assert before["kinds"].get("source", 0) == 0
    assert len(before["relationships"]) == 154
    source_keys_before = {u["external_key"] for u in before["units"]
                          if u["kind"] == "source"}
    assert source_keys_before == set()

    after = mod.build_plan()
    assert after["kinds"]["source"] == 14
    assert len(after["relationships"]) == 171
    source_keys = {u["external_key"] for u in after["units"]
                   if u["kind"] == "source"}
    edge_from = {e["from"] for e in after["relationships"]}
    assert source_keys and source_keys <= edge_from  # every source has an edge


def test_source_edges_sampled_are_correct(mod):
    """Sampled edges: source -> family, kind closed, both endpoints are units."""
    built = mod.build_plan()
    keys = {u["external_key"] for u in built["units"]}
    edges = {(e["from"], e["kind"], e["to"]) for e in built["relationships"]}

    # restaurant-rpi contributes 11 concepts, all in the `restaurant` family.
    assert ("source:restaurant-rpi", "belongs_to", "family:restaurant") in edges
    # spb-express spans two families, so it carries two edges.
    spb = {e for e in edges if e[0] == "source:spb-express"}
    assert spb == {("source:spb-express", "belongs_to", "family:organization_document"),
                   ("source:spb-express", "belongs_to", "family:trade_logistics")}
    for frm, kind, to in edges:
        if frm.startswith("source:"):
            assert kind in mod.RELATIONSHIP_KINDS
            assert frm in keys and to in keys


@pytest.mark.parametrize("mutation,match", [
    (lambda d: d.update(entity_type="dataset"), "not in the closed set"),
    (lambda d: d.update(relationships=[]), "must have at least one edge"),
    (lambda d: d["relationships"][0].update(kind="part_of"), "outside the closed set"),
    (lambda d: d["relationships"][0].update(target="no_such_family"),
     "cannot prefix it unambiguously"),
])
def test_source_gate_rejects_bad_declarations(mod, tmp_path, mutation, match):
    import json

    plan = json.loads((_ROOT / "data" / "observatory" /
                       "fd_observatory.json").read_text(encoding="utf-8"))
    mutation(plan["source_declarations"][0])
    bad = tmp_path / "bad_sources.json"
    bad.write_text(json.dumps(plan), encoding="utf-8")
    with pytest.raises(ValueError, match=match):
        mod.build_plan(plan_path=bad)


def test_dry_run_writes_nothing(empty_db, mod, capsys):
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        mod.main(["--dry-run"])
        assert empty_db.execute("SELECT count(*) c FROM domains").fetchone()["c"] == 0
        out = capsys.readouterr().out
        assert "units=2159" in out
        assert "relationships=171" in out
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
                    "concept": 154, "family": 12, "source": 14,
                    "belongs_to": 171}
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
        assert len(pub["manifest"]["relationships"]) == 171 > 0
        # Publication identity is the bare external_key: no key may repeat.
        published_keys = [e["external_key"] for e in pub["manifest"]["entities"]]
        assert len(published_keys) == len(set(published_keys)) == 2159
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
