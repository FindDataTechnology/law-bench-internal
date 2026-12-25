#!/usr/bin/env python3
"""法律领域解决方案 · 验证清单可复跑脚本。

读取线上（或指定环境）的 ``GET /api/solution/legal/metrics`` 与 ``GET /solution``，
校验快照 schema、指标、验证清单与页面可见面，输出 Markdown / JSON 证据。

用法::

    LAWBENCH_API_KEY=lbk_xxx python scripts/verify_legal_solution.py \\
        --base-url https://lawbench.finddatatech.cloud --out /tmp/legal-solution-verify.json

退出码：0 全部验证项 pass / healthy；2 有 warn/fail/blocked（需关注）且接口正常；
3 接口不可达 / 鉴权失败 / 快照 schema 不合法。退出码 2 是诚实的「发现待办」，不是
脚本故障。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

REQUIRED_KEYS = (
    "schema",
    "as_of",
    "overall",
    "health",
    "kpis",
    "workbench",
    "pipeline",
    "domain_quality",
    "cronjobs",
    "retrieval",
    "verification",
)


def _get(url: str, api_key: str, timeout: float) -> tuple[int, str]:
    req = urllib.request.Request(url)
    if api_key:
        req.add_header("X-API-Key", api_key)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            return int(resp.status), resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read().decode("utf-8", errors="replace")


def _short(text: str, n: int = 180) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def main() -> int:
    parser = argparse.ArgumentParser(description="法律领域解决方案验证清单")
    parser.add_argument(
        "--base-url",
        default=os.environ.get(
            "LAWBENCH_BASE_URL", "https://lawbench.finddatatech.cloud"
        ),
    )
    parser.add_argument("--api-key", default=os.environ.get("LAWBENCH_API_KEY", ""))
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--out", default="", help="把完整证据 JSON 写到该路径")
    parser.add_argument("--json", action="store_true", help="stdout 只输出 JSON")
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    api_url = f"{base}/api/solution/legal/metrics"
    page_url = f"{base}/solution"
    errors: list[str] = []

    try:
        status, body = _get(api_url, args.api_key, args.timeout)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR 请求 {api_url} 失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 3

    metrics: dict | None = None
    if status == 200:
        try:
            metrics = json.loads(body)
        except ValueError as exc:
            errors.append(f"指标接口返回非 JSON：{exc}")
    else:
        errors.append(f"指标接口 HTTP {status}：{_short(body)}")

    if metrics is not None:
        if metrics.get("schema") != "legal-solution-metrics/v1":
            errors.append(f"schema 不符合：{metrics.get('schema')!r}")
        missing = [k for k in REQUIRED_KEYS if k not in metrics]
        if missing:
            errors.append("缺少字段：" + ", ".join(missing))

    # 页面可见面：同一把 API key 访问 HTML 页面，必须 200 且包含标题与看板区块。
    page_status, page_body = 0, ""
    try:
        page_status, page_body = _get(page_url, args.api_key, args.timeout)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"请求 {page_url} 失败：{type(exc).__name__}: {exc}")
    if page_status == 200:
        if "法律领域解决方案" not in page_body or "验证体系" not in page_body:
            errors.append("页面 200 但未找到看板标题/验证体系区块")
    else:
        errors.append(f"看板页面 HTTP {page_status}：{_short(page_body)}")

    checks: list[dict] = []
    if metrics is not None:
        checks = list((metrics.get("verification") or {}).get("checks") or [])
    checks.append(
        {
            "id": "ui_page",
            "label": "管理看板页面 /solution",
            "status": "pass"
            if page_status == 200
            and "法律领域解决方案" in page_body
            and "验证体系" in page_body
            else "fail",
            "detail": (
                "页面 200，含标题与验证体系区块"
                if page_status == 200
                and "法律领域解决方案" in page_body
                and "验证体系" in page_body
                else f"HTTP {page_status}"
            ),
            "evidence": page_url,
        }
    )

    if errors:
        checks.append(
            {
                "id": "contract",
                "label": "快照契约与鉴权",
                "status": "fail",
                "detail": "；".join(errors),
                "evidence": api_url,
            }
        )

    counts: dict[str, int] = {}
    for c in checks:
        counts[c.get("status", "unknown")] = counts.get(c.get("status", "unknown"), 0) + 1
    overall = "error" if errors else (
        "healthy" if counts.get("pass") == len(checks) and checks else "attention"
    )

    evidence = {
        "schema": "legal-solution-verification/v1",
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "base_url": base,
        "api_url": api_url,
        "page_url": page_url,
        "api_http_status": status,
        "page_http_status": page_status,
        "overall": overall,
        "counts": counts,
        "errors": errors,
        "checks": checks,
        "metrics": metrics,
    }

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(evidence, fh, ensure_ascii=False, indent=2)

    if args.json:
        print(json.dumps(evidence, ensure_ascii=False, indent=2))
    else:
        print(f"# 法律领域解决方案验证证据\n")
        print(f"- 检查时间：{evidence['checked_at']}")
        print(f"- 环境：{base}")
        print(f"- 结论：**{overall}**（{json.dumps(counts, ensure_ascii=False)}）")
        if metrics:
            print(f"- 快照时间：{metrics.get('as_of')}")
        print()
        print("| 检查项 | 状态 | 结论 | 证据 |")
        print("|---|---|---|---|")
        for c in checks:
            print(
                f"| {c.get('label', c.get('id', ''))} | {c.get('status', '')} | "
                f"{_short(str(c.get('detail', '')), 220)} | {c.get('evidence', '')} |"
            )
        if errors:
            print("\n## 错误")
            for e in errors:
                print(f"- {e}")

    if errors:
        return 3
    return 0 if overall == "healthy" else 2


if __name__ == "__main__":
    raise SystemExit(main())