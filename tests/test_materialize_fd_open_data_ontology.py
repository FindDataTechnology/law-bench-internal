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


def _relation_kinds(built):
    counts = {}
    for e in built["relationships"]:
        counts[e["kind"]] = counts.get(e["kind"], 0) + 1
    return counts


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
    # 154 indicator->family belongs_to + 31 place->country located_in.
    assert len(built["relationships"]) == 185
    assert _relation_kinds(built) == {"belongs_to": 154, "located_in": 31}

    keys = {u["external_key"] for u in built["units"]}
    # The standards collision case: province code `12` and industry code `12`.
    assert "place:12" in keys and "industry:12" in keys
    assert "12" not in keys
    for e in built["relationships"]:
        assert e["from"] in keys and e["to"] in keys  # no dangling endpoint


def test_derived_relations_closed_set_and_shape(mod):
    built = mod.build_plan()
    keys = {u["external_key"] for u in built["units"]}
    assert set(mod.RELATIONSHIP_KINDS) == {"belongs_to", "located_in"}
    assert {e["kind"] for e in built["relationships"]} <= set(mod.RELATIONSHIP_KINDS)

    located = [e for e in built["relationships"] if e["kind"] == "located_in"]
    assert len(located) == 31
    for e in located:  # every place points at the one ISO country
        assert e["from"].startswith("place:") and e["to"] == "country:cn"
    assert "country:cn" in keys

    belongs = [e for e in built["relationships"] if e["kind"] == "belongs_to"]
    families = {k for k in keys if k.startswith("family:")}
    for e in belongs:  # indicator -> family only, family endpoint exists
        assert e["from"].startswith("concept:") and e["to"] in families


def test_closed_gate_rejects_dangling_endpoint_and_unknown_kind(mod):
    built = mod.build_plan()
    dangling = dict(built)
    dangling["relationships"] = built["relationships"] + [
        {"from": "concept:missing", "kind": "belongs_to",
         "to": "family:finance", "body": "x"}]
    with pytest.raises(ValueError, match="dangling endpoint"):
        mod.assert_relationships_closed(dangling)

    unknown = dict(built)
    unknown["relationships"] = built["relationships"] + [
        {"from": "concept:emission.co2", "kind": "invented",
         "to": "family:finance", "body": "x"}]
    with pytest.raises(ValueError, match="outside closed set"):
        mod.assert_relationships_closed(unknown)


def test_dry_run_writes_nothing(empty_db, mod, capsys):
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        mod.main(["--dry-run"])
        assert empty_db.execute("SELECT count(*) c FROM domains").fetchone()["c"] == 0
        out = capsys.readouterr().out
        assert "units=2145" in out
        assert "relationships=185" in out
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
                    "concept": 154, "family": 12,
                    "belongs_to": 154, "located_in": 31,
                    "standard": 2, "standard-alignment": 498}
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
        assert len(pub["manifest"]["relationships"]) == 185 > 0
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


def test_crosswalk_rules_are_deterministic_and_country_only(mod):
    """Only ISO alpha-3-derived ids: no guessed concept/industry mappings."""
    built = mod.build_plan()
    assert {s["external_key"] for s in built["standards"]} == {
        "WorldBank", "DataCommons"}
    keys = {a["external_key"] for a in built["alignments"]}
    assert len(keys) == 249 * 2
    assert "country:cn#WorldBank:CHN" in keys
    assert "country:cn#DataCommons:country/CHN" in keys
    unit_keys = {u["external_key"] for u in built["units"]}
    for a in built["alignments"]:
        near = a["external_key"].split("#", 1)[0]
        assert near in unit_keys
        assert a["attrs"]["relation"] == "exact" and a["attrs"]["evidence"]
    assert not any(a["external_key"].split(":")[0] != "country"
                   for a in built["alignments"])


def test_crosswalk_ledger_partitions_every_entity_three_states(empty_db, mod):
    from src.bench import coverage_view, workspaces
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        mod.main([])
        ledger = coverage_view.domain_ledger(
            empty_db, domain=workspaces.get_domain(empty_db, domain_key=_DOMAIN))
        counts = ledger["counts"]
        assert ledger["total"] == 2145
        assert counts == {"aligned": 249, "intentionally_unaligned": 12,
                          "unmapped": 1884}
        assert sum(counts.values()) == ledger["total"]

        # Deterministically derivable country -> aligned.
        assert "country:cn" in ledger["aligned"]
        # Deliberately excluded kind carries its reason, never a silent gap.
        intentional = {x["entity"]: x["reason"]
                       for x in ledger["intentionally_unaligned"]}
        assert "family:agriculture_food" in intentional
        assert intentional["family:agriculture_food"].strip()
        # Unmapped is the default for everything without a deterministic rule.
        assert "concept:emission.co2" in ledger["unmapped"]
        assert "industry:A" in ledger["unmapped"]

        # Exactly once, in exactly one state.
        seen = (ledger["aligned"]
                + [x["entity"] for x in ledger["intentionally_unaligned"]]
                + ledger["unmapped"])
        assert len(seen) == len(set(seen)) == ledger["total"]
    finally:
        close_shared_conn()
