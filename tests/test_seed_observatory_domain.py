"""seed_observatory_domain.py: dry-run purity, idempotency, baseline counts."""

import importlib.util
import json
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT = _ROOT / "scripts" / "seed_observatory_domain.py"


@pytest.fixture()
def mod():
    spec = importlib.util.spec_from_file_location("seed_observatory_domain", _SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _units(conn, domain):
    row = conn.execute(
        "SELECT kind, count(*) c FROM knowledge_units WHERE namespace=%s "
        "AND (tags->>'deleted') IS NULL GROUP BY kind", (domain,)).fetchall()
    return {r["kind"]: r["c"] for r in row}


def test_fd_observatory_dry_run_then_idempotent(empty_db, mod, monkeypatch):
    from src.eval.db import close_shared_conn
    plan = str(_ROOT / "data" / "observatory" / "fd_observatory.json")

    from src.eval.store import ensure_schema
    ensure_schema(db_path=empty_db)

    mod.main([plan, "--dry-run"])
    assert empty_db.execute("SELECT count(*) c FROM domains").fetchone()["c"] == 0

    mod.main([plan])
    assert _units(empty_db, "fd-observatory") == {"family": 12, "concept": 154, "belongs_to": 154}

    mod.main([plan])  # idempotent: same node counts
    assert _units(empty_db, "fd-observatory") == {"family": 12, "concept": 154, "belongs_to": 154}
    close_shared_conn()


def test_erp_plan_counts(mod, tmp_path):
    plan = json.loads((_ROOT / "data" / "observatory" / "erp.json").read_text(encoding="utf-8"))
    built = mod.build_plan(plan)
    assert len(built["units"]) == 14
    assert len(built["alignments"]) == 10
    assert len(built["edges"]) == 4


def test_plan_dedupes_repeated_keys(mod):
    plan = {"domain": "d", "units": [
        {"kind": "concept", "external_key": "a", "body": "1"},
        {"kind": "concept", "external_key": "a", "body": "2"},
    ], "relationships": [
        {"from": "a", "kind": "k", "to": "b"},
        {"from": "a", "kind": "k", "to": "b"},
    ]}
    built = mod.build_plan(plan)
    assert len(built["units"]) == 1 and built["units"][0]["body"] == "2"
    assert len(built["edges"]) == 1
