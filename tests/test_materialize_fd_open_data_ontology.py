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
        "concept": 154, "family": 12, "organization": 3,
    }
    assert len(built["relationships"]) == 154

    keys = {u["external_key"] for u in built["units"]}
    # The standards collision case: province code `12` and industry code `12`.
    assert "place:12" in keys and "industry:12" in keys
    assert "12" not in keys
    for e in built["relationships"]:
        assert e["from"] in keys and e["to"] in keys

    # Judgement-required relations are candidates, never built edges.
    candidates = built["proposal_candidates"]
    assert len(candidates) == 3
    edges = {(e["from"], e["kind"], e["to"]) for e in built["relationships"]}
    for c in candidates:
        assert c["kind"] == "has_sector"
        assert c["from"] in keys and c["to"] in keys
        assert c["from"].startswith("organization:")
        assert c["to"].startswith("industry:")
        assert 0.0 <= c["confidence"] <= 1.0
        assert c["evidence"]["from_key"] == c["from"]
        assert c["evidence"]["to_key"] == c["to"]
        assert c["evidence"]["basis"]
        assert (c["from"], c["kind"], c["to"]) not in edges


def test_dry_run_writes_nothing(empty_db, mod, capsys):
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        mod.main(["--dry-run"])
        assert empty_db.execute("SELECT count(*) c FROM domains").fetchone()["c"] == 0
        out = capsys.readouterr().out
        assert "units=2148" in out
        assert "relationships=154" in out
        assert "proposals=3" in out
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
                    "concept": 154, "family": 12, "organization": 3,
                    "belongs_to": 154}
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
        assert len(published_keys) == len(set(published_keys)) == 2148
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


def test_materialize_emits_pending_proposals_not_live_edges(empty_db, mod, capsys):
    """Candidates land in the proposal inbox as pending; none becomes an edge."""
    from src.bench import proposals
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        mod.main([])
        out = capsys.readouterr().out
        assert "proposals_created=3" in out

        pending = proposals.list_proposals(empty_db, domain_key=_DOMAIN, state="pending")
        assert len(pending) == 3
        assert {p["kind"] for p in pending} == {"has_sector"}
        for p in pending:
            # Reviewable: proposed endpoints + evidence + confidence are present.
            assert p["evidence"]["from_key"].startswith("organization:")
            assert p["evidence"]["to_key"].startswith("industry:")
            assert 0.0 <= p["evidence"]["confidence"] <= 1.0
            assert p["evidence"]["basis"]

        # Pending is not materialized: no has_sector KU, only belongs_to edges.
        assert "has_sector" not in _units(empty_db, _DOMAIN)
        assert _units(empty_db, _DOMAIN)["belongs_to"] == 154

        # A second run is idempotent on the inbox too.
        mod.main([])
        assert len(proposals.list_proposals(
            empty_db, domain_key=_DOMAIN, state="pending")) == 3
    finally:
        close_shared_conn()


def test_confirming_a_proposal_materializes_a_closed_kind_edge(empty_db, mod):
    """Accepting a candidate writes one live edge of a closed kind; counts reconcile."""
    from src.bench import authoring, proposals
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        mod.main([])
        pending = proposals.list_proposals(empty_db, domain_key=_DOMAIN, state="pending")
        target = pending[0]

        confirmed = proposals.confirm(
            empty_db, domain_key=_DOMAIN, proposal_id=target["id"],
            actor="user:reviewer")
        assert confirmed["state"] == "confirmed"

        # The live edge exists, with the kernel's deterministic relationship key.
        expected_key = authoring.relationship_external_key(
            from_key=target["evidence"]["from_key"], kind="has_sector",
            to_key=target["evidence"]["to_key"])
        rows = empty_db.execute(
            "SELECT kind, external_key FROM knowledge_units WHERE namespace=%s "
            "AND kind='has_sector' AND (tags->>'deleted') IS NULL", (_DOMAIN,)
        ).fetchall()
        assert [(r["kind"], r["external_key"]) for r in rows] == [
            ("has_sector", expected_key)]

        # Counts reconcile: one candidate accepted, two still pending, derived
        # edges untouched.
        units = _units(empty_db, _DOMAIN)
        assert units["belongs_to"] == 154
        assert units["has_sector"] == 1
        assert len(proposals.list_proposals(
            empty_db, domain_key=_DOMAIN, state="pending")) == 2
        assert len(proposals.list_proposals(
            empty_db, domain_key=_DOMAIN, state="confirmed")) == 1

        # Confirming again is idempotent: no second edge, no second event.
        again = proposals.confirm(
            empty_db, domain_key=_DOMAIN, proposal_id=target["id"],
            actor="user:reviewer")
        assert again["state"] == "confirmed"
        assert _units(empty_db, _DOMAIN)["has_sector"] == 1
    finally:
        close_shared_conn()
