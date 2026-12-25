"""Shared pytest fixtures for the chinese-contract-drafter test suite.

Fixtures:
- seeded_db : a live connection to a shared session PostgreSQL DB, reset
  (TRUNCATE ... RESTART IDENTITY) and reseeded with one harbor and one local
  rubric before each test. ``database_url`` is monkeypatched to this DB so code
  that opens its own connection also hits it.
- empty_db : a fresh per-test PostgreSQL DB with no schema (for tests that
  exercise schema creation / harbor self-heal from a clean slate).
- app_client : a FastAPI TestClient whose ``get_db`` dependency is overridden to
  the ``seeded_db`` connection, so web tests never touch the dev database.
- fake_judge : a factory building a deterministic offline ``FakeJudge``.

Hermetic: requires a reachable local PostgreSQL (maintenance DSN derived from
``database_url``) but no Elasticsearch, MinIO, OpenRouter, or LLM endpoint.
"""

from __future__ import annotations

import atexit
import os
import sys
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import psycopg
import pytest
from dotenv import load_dotenv
from fastapi import Request
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

load_dotenv()
# Legal contract text must not leave the machine; opt out of deepeval telemetry
# for the whole suite (src/eval/run.py sets the same at runtime).
os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "true")
# CrewAI's telemetry handler raises SystemExit(0) when its posthog client
# misbehaves mid-run, which kills the whole pytest session (observed: a run
# stopped dead at 881 passed with INTERNALERROR). The suite is hermetic and has
# no telemetry worth sending; forbid it outright.
os.environ.setdefault("OTEL_SDK_DISABLED", "true")
os.environ.setdefault("CREWAI_TELEMETRY_OPT_OUT", "true")
# Constructing CrewAI/LiteLLM LLMs otherwise triggers a remote model-cost-map
# fetch; point it at an empty URL so it fails fast and falls back to the local
# copy (keeps the suite hermetic and network-free).
os.environ.setdefault("LITELLM_MODEL_COST_MAP_URL", "")

# Auth env for the test session. Dummy values so create_app()'s fail-closed
# startup check_auth_config() passes and the src.settings module constants
# bind non-empty. logto.verify_reachable() is monkeypatched per-fixture (see
# app_client) so no real IdP HTTP call is made. setdefault honors any real
# values from .env (a locally-configured Logto is still not hit in tests).
# AUTH_COOKIE_SECURE=0 lets TestClient (http) set/read session cookies.
os.environ.setdefault("LOGTO_ENDPOINT", "http://test-logto.local")
os.environ.setdefault("LOGTO_CLIENT_ID", "test-client-id")
os.environ.setdefault("LOGTO_CLIENT_SECRET", "test-client-secret")
os.environ.setdefault("LOGTO_REDIRECT_URI", "http://localhost/auth/callback")
os.environ.setdefault("AUTH_SESSION_SECRET", "test-session-secret-stable-value")
os.environ.setdefault("AUTH_COOKIE_SECURE", "0")

from src.eval.harbor_seed import create_schema  # noqa: E402
from src.web.app import create_app  # noqa: E402
from src.web.auth import logto  # noqa: E402
from src.web.auth.deps import User, get_current_user  # noqa: E402
from src.web.deps import get_db  # noqa: E402

from _fakes import FakeJudge  # noqa: E402  (tests/ is on sys.path via conftest)

REPO_ROOT = Path(__file__).resolve().parents[1]

# All tables that may hold seed/test rows - truncated between tests for isolation.
# law_catalog.* tables are created during session setup (see _session_db_name).
_ALL_TABLES = (
    "review_tasks",
    "eval_criteria_results",
    "eval_runs",
    "compare_runs",
    "criteria",
    "rubrics",
    "prompts",
    "law_info",
    "clauses",
    "contract_artifacts",
    "generation_jobs",
    "api_keys",
    "law_catalog.laws",
    "law_catalog.aliases",
    "law_catalog.clause_law_refs",
    "law_catalog.clause_article_refs",
    "law_catalog.successor_map",
    "law_catalog.citation_revisions",
    # Workspace tables (see src/bench/workspace_store.py). Referencing tables
    # go first; TRUNCATE ... CASCADE handles the rest regardless of order.
    "domain_members",
    "domain_invitations",
    "authoring_events",
    "authoring_tasks",
    "ontology_publications",
    "asset_publications",
    "asset_pull_events",
    "corpus_publications",
    "corpus_pull_events",
    "distribution_consumers",
    "rag_corpora",
    "domains",
    "ontology_templates",
    # 良律工作台（src/workspace/store.py）：引用方（ws_runs/ws_materials）在前
    "ws_runs",
    "ws_materials",
    "ws_skills",
    "ws_matters",
)


def _base_dsn() -> str:
    return (
        os.environ.get("database_url")
        or os.environ.get("DATABASE_URL")
        or "postgresql://app:CHANGEME@localhost:5432/law_bench"
    )


def _with_db(dsn: str, db_name: str) -> str:
    p = urlparse(dsn)
    return urlunparse(p._replace(path=f"/{db_name}"))


def _maint_dsn() -> str:
    """DSN for the maintenance DB (used to CREATE / DROP per-test databases)."""
    return _with_db(_base_dsn(), "postgres")


_counter = {"n": 0}
_TEST_DB_PREFIX = "law_bench_test_"
_created_test_dbs: set[str] = set()


def _new_db_name() -> str:
    _counter["n"] += 1
    return f"{_TEST_DB_PREFIX}{os.getpid()}_{_counter['n']}"


def _test_db_pid(name: str) -> int | None:
    """Return the owning PID encoded in a law_bench_test_* database name."""
    if not name.startswith(_TEST_DB_PREFIX):
        return None
    parts = name[len(_TEST_DB_PREFIX):].rsplit("_", 1)
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        return None
    return int(parts[0])


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _create_db(name: str) -> None:
    conn = psycopg.connect(_maint_dsn())
    conn.autocommit = True
    try:
        conn.execute(f'CREATE DATABASE "{name}"')
        _created_test_dbs.add(name)
    finally:
        conn.close()


def _drop_db(name: str) -> None:
    """Drop a disposable test DB even when sessions still hold connections.

    ``WITH (FORCE)`` terminates any straggling connection (e.g. the shared
    connection from load_vocab_from_db or a test's own connect()) before
    dropping; plain DROP leaves law_bench_test_* shells behind on interrupt or
    teardown failure. Kept best-effort so cleanup never masks a test failure.
    """
    try:
        conn = psycopg.connect(_maint_dsn())
    except Exception as exc:  # noqa: BLE001 - cleanup failure must not mask tests
        print(f"[conftest] drop {name} skipped: {exc}", file=sys.stderr)
        return
    conn.autocommit = True
    try:
        conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    except Exception as exc:  # noqa: BLE001
        print(f"[conftest] drop {name} failed: {exc}", file=sys.stderr)
    finally:
        conn.close()
        _created_test_dbs.discard(name)


def _drop_created_test_dbs() -> None:
    """atexit backstop for a test run interrupted before fixture teardown."""
    for name in list(_created_test_dbs):
        _drop_db(name)


def _cleanup_stale_test_dbs() -> list[str]:
    """Drop law_bench_test_* DBs left by previous test processes that died.

    The owning PID is parsed from the database name; DBs owned by the current
    process or any live process are left alone. Returns dropped names.
    """
    current = os.getpid()
    try:
        conn = psycopg.connect(_maint_dsn())
    except Exception:  # noqa: BLE001 - no DB yet; tests will fail with a clearer error
        return []
    conn.autocommit = True
    dropped: list[str] = []
    try:
        rows = conn.execute(
            "SELECT datname FROM pg_database WHERE datname LIKE 'law_bench_test_%'"
        ).fetchall()
        for (name,) in rows:
            pid = _test_db_pid(name)
            if pid is None or pid == current or _pid_alive(pid):
                continue
            try:
                conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
                _created_test_dbs.discard(name)
                dropped.append(name)
            except Exception as exc:  # noqa: BLE001 - keep reaping the rest
                print(f"[conftest] stale drop {name} failed: {exc}", file=sys.stderr)
    finally:
        conn.close()
    return dropped


atexit.register(_drop_created_test_dbs)


def seed_db(conn) -> None:
    """Reset the schema's tables and seed one harbor + one local rubric on ``conn``.

    Truncate + all inserts run as one multi-statement round trip (criteria use
    subqueries against the just-inserted rubrics) to keep the fixture cheap on
    high-RTT connections.
    """
    now = "2026-01-01T00:00:00+00:00"
    conn.execute(
        "TRUNCATE " + ", ".join(_ALL_TABLES) + " RESTART IDENTITY CASCADE; "
        "INSERT INTO rubrics (name, context, source, source_path, description, created_at) "
        f"VALUES ('h_rubric', 'check', 'harbor:v0.20.0', 'p.toml', 'harbor test', '{now}'); "
        "INSERT INTO rubrics (name, context, source, source_path, description, created_at) "
        f"VALUES ('l_rubric', 'contract', 'local', NULL, 'local test', '{now}'); "
        "INSERT INTO criteria (rubric_id, name, description, guidance, ordinal) "
        "SELECT id, 'h_c1', 'hd', 'hg', 0 FROM rubrics WHERE name = 'h_rubric'; "
        "INSERT INTO criteria (rubric_id, name, description, guidance, ordinal) "
        "SELECT id, 'c1', 'd', 'g', 0 FROM rubrics WHERE name = 'l_rubric'; "
        "INSERT INTO criteria (rubric_id, name, description, guidance, ordinal) "
        "SELECT id, 'c2', 'd', 'g', 1 FROM rubrics WHERE name = 'l_rubric';"
    )
    conn.commit()


@pytest.fixture(scope="session", autouse=True)
def _reap_stale_test_dbs() -> None:
    """Reap law_bench_test_* DBs from dead test processes once per session."""
    _cleanup_stale_test_dbs()


@pytest.fixture(scope="session")
def _session_db_name() -> str:
    """A shared session PostgreSQL DB with the real schema, created once.

    ``database_url`` is pointed at this DB for the whole session so any code that
    opens its own connection (``connect()``) defaults to it; per-test fixtures
    (``seeded_db``/``empty_db``) may override it further.
    """
    from src.eval.store import ensure_schema  # local import to avoid heavy import

    name = _new_db_name()
    _create_db(name)
    dsn = _with_db(_base_dsn(), name)
    os.environ["database_url"] = dsn
    conn = psycopg.connect(dsn, row_factory=dict_row)
    try:
        create_schema(conn)  # rubrics / criteria / prompts
        conn.commit()
    finally:
        conn.close()
    # eval_runs / eval_criteria_results / compare_runs / bench kernel ...
    ensure_schema()
    # Assert the bootstrap actually landed before seeding. Without this a
    # bootstrap that did not finish surfaces as "UndefinedTable: review_tasks"
    # from the fixture's own TRUNCATE — pointing at whatever the test happened to
    # touch instead of at the thing that failed (fix-ensure-schema-lock-masking).
    from src.eval.store import _missing_required_tables

    _probe = psycopg.connect(dsn, row_factory=dict_row)
    try:
        _absent = _missing_required_tables(_probe)
    finally:
        _probe.close()
    if _absent:
        pytest.fail(
            "schema bootstrap did not complete on the session DB: "
            f"{len(_absent)} required table(s) absent ({', '.join(_absent)}). "
            "This is the bootstrap, not the test under it."
        )
    # law_catalog schema (法规目录副本) - created up front so the per-test
    # TRUNCATE of _ALL_TABLES (which includes law_catalog.*) never hits a
    # missing table in a fresh session DB.
    from src.law_catalog.store import ensure_schema as ensure_law_catalog_schema

    ensure_law_catalog_schema()
    # Seed the tag_dims vocabulary (from the manifests) into the session DB and
    # load it into the in-memory TAG_VOCAB, so tag tests see the full vocab.
    # tag_dims is intentionally NOT in _ALL_TABLES - it is read-only reference
    # data, seeded once per session and preserved across per-test truncations.
    from src.clauses.seed_manifest import seed_tag_dims
    from src.clauses.tags import load_vocab_from_db

    seed_tag_dims()
    load_vocab_from_db()
    yield name
    # Close any process-wide cached connection to the session DB so the DROP
    # below isn't blocked by "database is being accessed by other users" (the
    # shared connection opened by load_vocab_from_db / store calls via
    # get_shared_conn leaks across the session otherwise). _drop_db also uses
    # WITH (FORCE) as the belt-and-braces path.
    from src.eval.db import close_shared_conn

    try:
        close_shared_conn()
    finally:
        _drop_db(name)


@pytest.fixture
def seeded_db(_session_db_name: str, monkeypatch) -> "psycopg.Connection":
    """A connection to the session DB, reset + reseeded per test."""
    dsn = _with_db(_base_dsn(), _session_db_name)
    monkeypatch.setenv("database_url", dsn)
    conn = psycopg.connect(dsn, row_factory=dict_row)
    seed_db(conn)
    yield conn
    conn.close()


@pytest.fixture
def empty_db(monkeypatch) -> "psycopg.Connection":
    """A fresh per-test Postgres DB with no schema (for self-heal / migration tests)."""
    name = _new_db_name()
    _create_db(name)
    dsn = _with_db(_base_dsn(), name)
    monkeypatch.setenv("database_url", dsn)
    conn = psycopg.connect(dsn, row_factory=dict_row)
    try:
        yield conn
    finally:
        conn.close()
        _drop_db(name)


def _test_user(request: Request) -> User:
    """Stub authenticated user for the non-auth test suite.

    Installed as a dependency_overrides replacement for get_current_user so
    every protected route sees an authenticated caller without per-test
    tokens. Mirrors the real dependency's contract by setting
    ``request.state.user``, which the ``has_scope`` template helper reads to
    render the chrome. Auth behavior itself is exercised in
    tests/test_web_auth.py via a separate fixture that does NOT override
    get_current_user.
    """
    user = User(
        sub="test-user",
        name="Test User",
        email="test@example.com",
        scopes=["*"],
        channel="test",
    )
    request.state.user = user
    return user


@pytest.fixture
def app_client(seeded_db, monkeypatch) -> TestClient:
    """A TestClient whose web routes read/write the throwaway DB.

    Auth is bypassed for the existing suite: logto.verify_reachable is
    neutralized so the fail-closed startup probe doesn't hit a real IdP, and
    get_current_user is overridden to a stub test user so every protected
    route sees an authenticated caller. (Auth-channel behavior — 401 without
    creds, cookie/bearer/apikey paths — is covered by tests/test_web_auth.py
    with a fixture that leaves get_current_user real.)
    """
    monkeypatch.setattr(logto, "verify_reachable", lambda: None)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: seeded_db
    app.dependency_overrides[get_current_user] = _test_user
    with TestClient(app) as client:
        yield client


@pytest.fixture
def fake_judge():
    """Factory building a deterministic offline FakeJudge with given verdicts."""

    def _make(verdicts: list, model_name: str | None = "fake-judge") -> FakeJudge:
        return FakeJudge(verdicts=verdicts, model_name=model_name)

    return _make
