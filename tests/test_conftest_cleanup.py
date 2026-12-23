"""Teardown / stale-reaper checks for per-test PostgreSQL databases."""

from __future__ import annotations

import psycopg

import conftest


def _exists(name: str) -> bool:
    conn = psycopg.connect(conftest._maint_dsn())
    conn.autocommit = True
    try:
        row = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (name,)
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def test_drop_db_forces_past_active_connection():
    name = conftest._new_db_name()
    conftest._create_db(name)
    conn = psycopg.connect(conftest._with_db(conftest._base_dsn(), name))
    conn.autocommit = True
    try:
        conn.execute("SELECT 1")
        assert _exists(name)
        conftest._drop_db(name)
        assert not _exists(name), "DROP DATABASE ... WITH (FORCE) must remove a DB with live connections"
    finally:
        conn.close()


def test_stale_reaper_drops_dead_pid_dbs_and_keeps_live_ones():
    dead_name = f"{conftest._TEST_DB_PREFIX}999999_1"
    live_name = conftest._new_db_name()
    conftest._create_db(dead_name)
    conftest._create_db(live_name)
    try:
        dropped = conftest._cleanup_stale_test_dbs()
        assert dead_name in dropped
        assert not _exists(dead_name)
        assert live_name not in dropped
        assert _exists(live_name), "reaper must not drop a DB owned by a live/current process"
    finally:
        conftest._drop_db(dead_name)
        conftest._drop_db(live_name)