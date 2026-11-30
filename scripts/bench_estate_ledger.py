#!/usr/bin/env python3
"""知验台域资产台账（只读）：每域 units / 发布 / 覆盖率 / 卫生检查。

change: optimize-bench-domain-estate。台账是发布状态与消费者声明的只读投影，
不写任何表。卫生规则一条，按可见性分别成立：

  * 公开（visibility != private）且未归档的域 MUST 已发布；
  * consumer 声明的域 MUST 已发布；
  * 归档域 MUST NOT 仍挂在 active consumer 上；
  * 有 unit 却没有 domain 行的 namespace 是孤儿，必须报出。

Run (needs database_url):
    uv run python scripts/bench_estate_ledger.py --json
    uv run python scripts/bench_estate_ledger.py --markdown --strict
    uv run python scripts/bench_estate_ledger.py --json --coverage legal,erp
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))


# ---------------------------------------------------------------- pure logic


def check_estate(estate: dict) -> list[dict]:
    """Findings over a built estate snapshot. Pure; shared by CLI and tests."""
    findings: list[dict] = []
    for dom in estate["domains"]:
        if dom.get("archived"):
            continue
        if (dom["visibility"] != "private" and dom.get("published") is None
                and not dom.get("assets") and dom["units"] > 0):
            findings.append({"check": "public_domain_unpublished", "domain": dom["key"],
                             "detail": f"{dom['units']} units, no ontology or asset publication"})
    published = {d["key"] for d in estate["domains"]
                 if d.get("published") is not None or d.get("assets")}
    archived = {d["key"] for d in estate["domains"] if d.get("archived")}
    for consumer in estate["consumers"]:
        for key in consumer["domains"]:
            if key not in published:
                findings.append({"check": "consumer_domain_unpublished", "consumer": consumer["name"],
                                 "domain": key, "detail": "consumer references a domain with no publication"})
            if key in archived:
                findings.append({"check": "archived_domain_consumed", "consumer": consumer["name"],
                                 "domain": key, "detail": "consumer still references an archived domain"})
    for ns, n in estate["orphan_namespaces"].items():
        findings.append({"check": "orphan_namespace", "namespace": ns,
                         "detail": f"{n} units with no domain row"})
    findings.extend(estate.get("relationship_issues") or [])
    return findings


def _relationship_issues(conn) -> list[dict]:
    """Dangling / cross-domain edge checks (change cross-domain-links). Read-only."""
    from src.bench import cross_ref

    issues: list[dict] = []
    dom_rows = conn.execute(
        "SELECT id, key, visibility, archived_at FROM domains").fetchall()
    known = {r["key"]: r for r in dom_rows}
    live: dict[str, set] = {}
    for key in known:
        live[key] = {r["external_key"] for r in conn.execute(
            "SELECT external_key FROM knowledge_units WHERE namespace=%s "
            "AND (tags->>'deleted') IS NULL", (key,)).fetchall()}
    for r in conn.execute(
            "SELECT namespace, external_key, attrs FROM knowledge_units "
            "WHERE kind NOT IN ('standard','standard-alignment','crosswalk') "
            "AND attrs ? 'from_key' AND (tags->>'deleted') IS NULL").fetchall():
        ns = r["namespace"]
        attrs = r["attrs"] or {}
        for side in ("from_key", "to_key"):
            ref = attrs.get(side)
            if not ref:
                continue
            try:
                scope, local = cross_ref.parse_ref(ref, known_domains=known)
            except cross_ref.CrossRefError as exc:
                issues.append({"check": "dangling_cross_ref", "domain": ns,
                               "detail": f"{side}={ref}: {exc}"})
                continue
            if scope is None or scope == ns:
                if local not in live.get(ns, set()):
                    issues.append({"check": "dangling_edges", "domain": ns,
                                   "detail": f"{side}={ref} not a live unit"})
                continue
            target = known[scope]
            if target["archived_at"] is not None:
                issues.append({"check": "dangling_cross_ref", "domain": ns,
                               "detail": f"{side}={ref} targets archived domain"})
                continue
            if local not in live.get(scope, set()):
                issues.append({"check": "dangling_cross_ref", "domain": ns,
                               "detail": f"{side}={ref} not live in {scope}"})
                continue
            src_vis = (known[ns]["visibility"] or "public")
            if src_vis != "private" and (target["visibility"] or "public") == "private":
                issues.append({"check": "cross_ref_to_private_domain", "domain": ns,
                               "detail": f"{side}={ref} references a private domain"})
    return issues


def _cov_text(dom: dict) -> str:
    cov = dom.get("coverage")
    if not cov:
        return ""
    text = cov.get("ratio_text") or "n/a"
    if cov.get("deliberate"):
        text += f" (+{cov['deliberate']} deliberate)"
    return text


def render_markdown(estate: dict, findings: list[dict]) -> str:
    lines = ["# 知验台域资产台账", "",
             f"_生成于 {estate['generated_at']} · 域 {len(estate['domains'])} 个_", "",
             "| domain | visibility | archived | units | kinds | published | age(d) | coverage |",
             "|---|---|---|---|---|---|---|---|"]
    for d in estate["domains"]:
        pub = d.get("published")
        lines.append(
            f"| {d['key']} | {d['visibility']} | {'yes' if d.get('archived') else ''} | "
            f"{d['units']} | {len(d['kinds'])} | "
            f"{'v'+str(pub['version']) if pub else '—'} | {d.get('published_age_days', '')} | "
            f"{_cov_text(d)} |")
    lines += ["", "## 卫生检查", ""]
    if not findings:
        lines.append("全部通过（0 findings）")
    else:
        for f in findings:
            lines.append(f"- `{f['check']}` {f.get('domain', f.get('namespace', ''))} — {f.get('detail', '')}")
    if estate["orphan_namespaces"]:
        lines += ["", "## 孤儿命名空间", "",
                  ", ".join(f"{k}({v})" for k, v in estate["orphan_namespaces"].items())]
    outside = [d for d in estate["domains"] if d.get("kinds_outside_template")]
    if outside:
        lines += ["", "## 模板外 kind（永不进发布）", ""]
        for d in outside:
            lines.append(f"- {d['key']}: {d['kinds_outside_template']}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- DB reads


def _assets_by_domain(conn) -> dict[int, dict]:
    """Latest typed-asset publication per (domain, kind)."""
    rows = conn.execute(
        "SELECT DISTINCT ON (domain_id, asset_kind) domain_id, asset_kind, version, digest "
        "FROM asset_publications ORDER BY domain_id, asset_kind, version DESC").fetchall()
    out: dict[int, dict] = {}
    for r in rows:
        out.setdefault(r["domain_id"], {})[r["asset_kind"]] = {
            "version": r["version"], "digest": str(r["digest"])[:12]}
    return out


def _published_by_domain(conn) -> dict[int, dict]:
    rows = conn.execute(
        "SELECT DISTINCT ON (domain_id) domain_id, version, digest, published_at "
        "FROM ontology_publications ORDER BY domain_id, version DESC").fetchall()
    return {r["domain_id"]: dict(r) for r in rows}


def _kinds_by_namespace(conn) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for r in conn.execute(
            "SELECT namespace, kind, count(*) AS c FROM knowledge_units "
            "WHERE (tags->>'deleted') IS NULL GROUP BY 1, 2 ORDER BY 1, 2"):
        out.setdefault(r["namespace"], {})[r["kind"]] = r["c"]
    return out


def _template_schema(conn, domain: dict) -> dict:
    """The domain's template schema (latest version of the named template)."""
    row = conn.execute(
        "SELECT schema FROM ontology_templates WHERE name = %s "
        "ORDER BY version DESC LIMIT 1", (domain.get("template_name"),)).fetchone()
    schema = row["schema"] if row else {}
    if isinstance(schema, str):
        schema = json.loads(schema)
    return schema or {}


def _entity_types(conn, domain: dict) -> list[str]:
    return list(_template_schema(conn, domain).get("entity_types") or [])


def build_estate(conn, *, coverage: set[str] | None = None) -> dict:
    """Read the estate snapshot. Read-only."""

    pubs = _published_by_domain(conn)
    assets = _assets_by_domain(conn)
    kinds = _kinds_by_namespace(conn)
    domains = []
    now = datetime.now(timezone.utc)
    for row in conn.execute(
            "SELECT d.id, d.key, d.name, COALESCE(d.visibility,'public') AS visibility, "
            "d.archived_at, d.template_id, d.template_version, t.name AS template_name "
            "FROM domains d LEFT JOIN ontology_templates t ON t.id = d.template_id "
            "ORDER BY d.key").fetchall():
        dom = dict(row)
        pub = pubs.get(dom["id"])
        k = kinds.get(dom["key"], {})
        entry = {
            "key": dom["key"], "name": dom["name"],
            "visibility": dom.get("visibility") or "public",
            "archived": dom.get("archived_at") is not None,
            "units": sum(k.values()), "kinds": k,
            "published": None,
            "assets": assets.get(dom["id"], {}),
        }
        schema = _template_schema(conn, dom)
        allowed = (set(schema.get("entity_types") or []) | set(schema.get("relationship_kinds") or [])
                   | {"standard", "standard-alignment", "crosswalk"})
        # A kind published as a typed asset (finance/fact) is intentionally not
        # part of the ontology vocabulary — that is the asset shelf, not a gap.
        shelved = set(entry["assets"])
        outside = {kind: n for kind, n in k.items() if kind not in allowed and kind not in shelved}
        if outside:
            # these units can never be published: build_manifest reads only
            # template vocabulary kinds, so the domain's content is invisible
            entry["kinds_outside_template"] = outside
        if pub:
            published_at = pub["published_at"]
            entry["published"] = {"version": pub["version"],
                                  "digest": str(pub["digest"])[:12],
                                  "published_at": published_at.isoformat()}
            entry["published_age_days"] = round((now - published_at).total_seconds() / 86400, 1)
        if coverage and dom["key"] in coverage:
            from src.bench import coverage_view as cv
            domain_dict = {"id": dom["id"], "key": dom["key"],
                           "template_id": dom.get("template_id"),
                           "template_name": dom.get("template_name")}
            cov = cv.domain_coverage(conn, domain=domain_dict)
            entry["coverage"] = {
                "aligned": cov["aligned"],
                "denominator": cov["denominator"],
                "ratio": cov["ratio"],
                "basis": cov["basis"],
                "deliberate": cov["deliberate"]["count"],
                "ratio_text": (f"{cov['aligned']}/{cov['denominator']}"
                               if cov["denominator"] else "n/a"),
            }
        domains.append(entry)

    issues = _relationship_issues(conn)
    consumers = [{"name": r["name"], "domains": list(r["domains"] or [])}
                 for r in conn.execute(
                     "SELECT name, domains FROM distribution_consumers "
                     "WHERE revoked_at IS NULL ORDER BY id").fetchall()]
    known = {d["key"] for d in domains}
    orphans = {ns: sum(k.values()) for ns, k in kinds.items() if ns not in known}
    return {"generated_at": now.isoformat(), "domains": domains,
            "consumers": consumers, "orphan_namespaces": orphans,
            "relationship_issues": issues}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true", help="print the snapshot as JSON")
    ap.add_argument("--markdown", action="store_true", help="print a human table")
    ap.add_argument("--strict", action="store_true", help="exit 1 when any hygiene check fails")
    ap.add_argument("--coverage", default="", help="comma-separated domains to compute coverage for")
    args = ap.parse_args(argv)

    import psycopg
    from src.eval import db as edb

    conn = psycopg.connect(edb._dsn(), row_factory=psycopg.rows.dict_row)
    try:
        cov = {d.strip() for d in args.coverage.split(",") if d.strip()}
        estate = build_estate(conn, coverage=cov or None)
    finally:
        conn.close()
    findings = check_estate(estate)
    estate["findings"] = findings

    if args.json:
        print(json.dumps(estate, ensure_ascii=False, indent=1, default=str))
    if args.markdown or not args.json:
        print(render_markdown(estate, findings), end="")
    return 1 if (args.strict and findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
