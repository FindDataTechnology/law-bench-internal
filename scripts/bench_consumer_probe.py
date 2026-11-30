#!/usr/bin/env python3
"""Consumer-side probe: can a real token pull /ontology and /standards, and do
the numbers match the database?

This is the missing half of the machine face: the estate reader proves the DB is
sane, this proves a **consumer** can read it and that the served digest/coverage
equal what the DB says (change ``bench-truthful-coverage``).

Env:
    BENCH_BASE_URL       default http://law-bench:8010
    BENCH_PROBE_TOKEN    required; a consumer token granted every published domain
DB: DATABASE_URL / database_url (same as the service).

Exit codes: 0 all match · 1 mismatch · 2 auth/config · 3 service unavailable.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

BASE = os.environ.get("BENCH_BASE_URL", "http://law-bench:8010").rstrip("/")
TOKEN = os.environ.get("BENCH_PROBE_TOKEN", "")


def _get(path: str) -> tuple[int, dict]:
    req = urllib.request.Request(BASE + path)
    # The distribution routes read the consumer token from `x-consumer-token`
    # (see _authenticate_token); Bearer is the Logto path, not this one.
    req.add_header("x-consumer-token", TOKEN)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {}
    except Exception:  # connection refused / timeout
        return 0, {}


def main() -> int:
    if not TOKEN:
        print("VERDICT config: BENCH_PROBE_TOKEN missing")
        return 2
    import psycopg
    from psycopg.rows import dict_row
    from src.eval import db as edb
    from src.bench import workspaces, coverage_view

    conn = psycopg.connect(edb._dsn(), row_factory=dict_row)
    rows = conn.execute(
        "SELECT d.id, d.key, d.template_id, d.template_version, p.version, p.digest "
        "FROM domains d JOIN ontology_publications p ON p.domain_id = d.id "
        "AND p.version = (SELECT max(version) FROM ontology_publications WHERE domain_id = d.id) "
        "WHERE d.archived_at IS NULL ORDER BY d.key").fetchall()

    problems: list[str] = []
    unreachable = 0
    for r in rows:
        key = r["key"]
        status, body = _get(f"/api/v1/distribution/{key}/ontology")
        if status == 0:
            unreachable += 1
            problems.append(f"{key}: ontology unreachable")
            continue
        if status in (401, 403):
            problems.append(f"{key}: auth {status} (missing/unknown/revoked token or domain not granted)")
            continue
        if status != 200:
            problems.append(f"{key}: ontology HTTP {status}")
            continue
        if body.get("digest") != r["digest"] or body.get("publication_version") != r["version"]:
            problems.append(f"{key}: ontology digest/version != DB "
                            f"({body.get('publication_version')}/{str(body.get('digest'))[:10]} vs "
                            f"{r['version']}/{str(r['digest'])[:10]})")

        status, cov = _get(f"/api/v1/distribution/{key}/standards")
        if status == 0:
            unreachable += 1
            problems.append(f"{key}: standards unreachable")
            continue
        if status != 200:
            problems.append(f"{key}: standards HTTP {status}")
            continue
        domain = workspaces.get_domain(conn, domain_key=key)
        expected = coverage_view.domain_coverage(conn, domain=domain)
        got = cov.get("coverage") or {}
        if (got.get("aligned"), got.get("denominator")) != (expected["aligned"], expected["denominator"]):
            problems.append(f"{key}: coverage {got.get('aligned')}/{got.get('denominator')} "
                            f"!= db {expected['aligned']}/{expected['denominator']}")
        if got.get("basis") != coverage_view.BASIS:
            problems.append(f"{key}: coverage basis {got.get('basis')!r} != {coverage_view.BASIS!r}")

    print(f"domains_checked={len(rows)} problems={len(problems)}")
    for p in problems:
        print(" ", p)
    if unreachable and not any("HTTP" in p or "coverage" in p or "digest" in p for p in problems):
        print("VERDICT service-unavailable")
        return 3
    if problems:
        print("VERDICT mismatch")
        return 1
    print("VERDICT ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
