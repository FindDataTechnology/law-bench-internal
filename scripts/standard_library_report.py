#!/usr/bin/env python3
"""Render a domain's standards library to a self-contained HTML report.

Change: add-ontology-and-bench-standards-alignment. Read-only: queries
``knowledge_units`` in one namespace and writes a single HTML file — registry,
per-kind counts, coverage, and alignments grouped by standard. No server, no
deploy: run it anywhere ``database_url`` is set (incl. inside a pod) and open
the file.

    uv run python scripts/standard_library_report.py --domain standards --out /tmp/std.html
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--domain", default="standards")
    ap.add_argument("--out", default="standard_library_report.html")
    args = ap.parse_args(argv)

    import psycopg
    from src.eval import db as edb
    from src.bench import standard_alignment as sa

    conn = psycopg.connect(edb._dsn(), row_factory=psycopg.rows.dict_row)
    try:
        kinds = conn.execute(
            "SELECT kind, count(*) c FROM knowledge_units WHERE namespace=%s "
            "AND (tags->>'deleted') IS NULL GROUP BY kind ORDER BY kind", (args.domain,)
        ).fetchall()
        registry = conn.execute(
            "SELECT external_key, attrs FROM knowledge_units WHERE namespace=%s AND kind='standard' "
            "AND (tags->>'deleted') IS NULL ORDER BY external_key", (args.domain,)
        ).fetchall()
        # entity endpoints = live units whose kind is a data kind (not standard/*)
        ent_rows = conn.execute(
            "SELECT kind, external_key FROM knowledge_units WHERE namespace=%s "
            "AND (tags->>'deleted') IS NULL AND kind NOT IN ('standard','standard-alignment')",
            (args.domain,)
        ).fetchall()
        entities = [f"{r['kind']}:{r['external_key']}" for r in ent_rows]
        ledger = sa.coverage_from_domain(conn, domain_key=args.domain, entities=entities, threshold=0.5)
        # alignments grouped by standard
        al_rows = conn.execute(
            "SELECT external_key, attrs FROM knowledge_units WHERE namespace=%s "
            "AND kind='standard-alignment' AND (tags->>'deleted') IS NULL", (args.domain,)
        ).fetchall()
    finally:
        conn.close()

    by_std: dict[str, int] = {}
    for r in al_rows:
        std = (r["attrs"] or {}).get("standard") or "?"
        by_std[std] = by_std.get(std, 0) + 1

    def esc(x):
        return html.escape(str(x))

    rows_kinds = "".join(f"<tr><td>{esc(k['kind'])}</td><td>{k['c']}</td></tr>" for k in kinds)
    rows_reg = "".join(
        f"<tr><td>{esc(r['external_key'])}</td><td>{esc((r['attrs'] or {}).get('edition',''))}</td>"
        f"<td>{esc((r['attrs'] or {}).get('license',''))}</td>"
        f"<td>{esc((r['attrs'] or {}).get('verified_at',''))[:10]}</td></tr>"
        for r in registry
    )
    rows_std = "".join(f"<tr><td>{esc(s)}</td><td>{n}</td></tr>" for s, n in sorted(by_std.items()))
    cov = ledger["coverage"]

    doc = f"""<!doctype html><html><head><meta charset="utf-8">
<title>Standards library — {esc(args.domain)}</title>
<style>
body{{font:14px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;margin:2rem;color:#1f2328}}
h1{{font-size:1.3rem}} h2{{font-size:1.05rem;margin-top:1.6rem;border-bottom:1px solid #d0d7de;padding-bottom:.3rem}}
table{{border-collapse:collapse;margin:.4rem 0}} td,th{{border:1px solid #d0d7de;padding:4px 10px;text-align:left}}
.kpi{{display:flex;gap:2rem;margin:1rem 0}} .kpi b{{font-size:1.6rem;display:block}}
.muted{{color:#656d76;font-size:.85rem}}
</style></head><body>
<h1>标准库总览 · <code>{esc(args.domain)}</code></h1>
<div class="kpi">
  <div><b>{cov:.1%}</b><span class="muted">实体覆盖率（{len(ledger['aligned'])}/{ledger['denominator']}）</span></div>
  <div><b>{ledger['denominator']}</b><span class="muted">实体总数</span></div>
  <div><b>{sum(by_std.values())}</b><span class="muted">对齐断言</span></div>
  <div><b>{len(registry)}</b><span class="muted">已登记标准</span></div>
</div>
<p class="muted">stale={len(ledger['stale'])} · unregistered={len(ledger['unregistered'])} · unaligned={len(ledger['unaligned'])}</p>
<h2>按 kind 计数</h2><table><tr><th>kind</th><th>数量</th></tr>{rows_kinds}</table>
<h2>已登记标准</h2><table><tr><th>id</th><th>版次</th><th>许可</th><th>核实日期</th></tr>{rows_reg}</table>
<h2>对齐断言（按标准）</h2><table><tr><th>标准</th><th>对齐数</th></tr>{rows_std}</table>
<p class="muted">生成自 database_url 指向的库；只读。标准数据来源见 data/standard_alignment/*.json。</p>
</body></html>"""
    Path(args.out).write_text(doc, encoding="utf-8")
    print(f"wrote {args.out}  (coverage {cov:.3f}, entities {ledger['denominator']}, "
          f"alignments {sum(by_std.values())}, standards {len(registry)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
