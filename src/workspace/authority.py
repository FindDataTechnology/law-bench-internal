"""引证核验（Authority Verify）：对一段文本里的法条 / 案例引用逐条核验。

判定口径（可复现，不猜测）：

- 法条：在法规目录（``laws``）里按标题定位法规 → 读 ``status``：
  有效→ok；已修改 / 尚未生效 / 未知→warn；已废止 / 失效→fail；
  引了条号时再核对正文是否命中该条号（未命中→warn）。
- 案例：在指导案例库（``guide_cases``）按案号命中 → 读 ``reference_status``
  （不再参照→fail，其余→ok）；普通裁判文书不在核验范围→unverified。
- 法规库不可达 / 未配置 → 全部 ``unverified``（不伪造结论）。

每条结果带 ``as_of``（核验日期），供产物 / 报告引用。
"""

from __future__ import annotations

import os
import re
from datetime import date
from typing import Any

#: 《法规名》第X条 —— 条号可省（只引法规时仍核法规状态）
STATUTE_RE = re.compile(
    r"《([^《》\n]{2,80})》\s*(?:第\s*([0-9零一二三四五六七八九十百千万〇两]+)\s*条)?"
)
#: （2023）京01民终1234号 一类案号
CASE_RE = re.compile(r"[（(]\s*((?:19|20)\d{2})\s*[）)]\s*[^\s，。；、）]{1,24}?号")

#: laws.status 封闭词表实测（2026-12-25 law_db）：有效 25811 / 已修改 2530 /
#: 已废止 2006 / 未知 1936 / 尚未生效 65 / 失效 1 / 已失效 1 / NULL 15
STATUS_VERDICT: dict[str, tuple[str, str]] = {
    "有效": ("ok", "现行有效"),
    "已修改": ("warn", "已被修改——引用前核对最新条文"),
    "已废止": ("fail", "已废止——不得作为现行依据引用"),
    "失效": ("fail", "已失效——不得作为现行依据引用"),
    "已失效": ("fail", "已失效——不得作为现行依据引用"),
    "尚未生效": ("warn", "尚未生效——注意施行日期"),
    "未知": ("warn", "状态未知——需人工核对"),
}


def law_db_dsn() -> str | None:
    return (
        os.environ.get("LAW_DB_URL")
        or os.environ.get("LAW_DATABASE_URL")
        or os.environ.get("FDLEX_LAW_DATABASE_URL")
        or None
    )


def open_law_conn(dsn: str | None = None) -> Any:
    """打开只读法规库连接（dict_row）。未配置/不可达抛异常，由调用方降级。"""
    dsn = dsn or law_db_dsn()
    if not dsn:
        raise RuntimeError("未配置法规库（LAW_DB_URL）")
    import psycopg
    from psycopg.rows import dict_row

    return psycopg.connect(dsn, connect_timeout=3, row_factory=dict_row)


def extract_citations(text: str) -> list[dict[str, Any]]:
    """从文本抽法条 / 案例引用，保序去重。

    返回元素：``{"citation", "kind": "statute"|"case", ...}``；
    法条带 ``title`` / ``article``，案例带 ``case_no``。
    """
    if not text:
        return []
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    for m in STATUTE_RE.finditer(text):
        title = m.group(1).strip()
        article = (m.group(2) or "").strip() or None
        citation = m.group(0).strip()
        key = ("statute", f"{title}#{article or ''}")
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "citation": citation,
            "kind": "statute",
            "title": title,
            "article": article,
        })

    for m in CASE_RE.finditer(text):
        case_no = m.group(0).strip().replace("(", "（").replace(")", "）")
        key = ("case", case_no)
        if key in seen:
            continue
        seen.add(key)
        out.append({"citation": case_no, "kind": "case", "case_no": case_no})

    return out


def _find_law(conn: Any, title: str) -> dict[str, Any] | None:
    """标题 → 唯一权威行：exact > 全称（中华人民共和国+简称）> contains。"""
    variants = [title]
    if not title.startswith("中华人民共和国"):
        variants.append("中华人民共和国" + title)
    for v in variants:
        row = conn.execute(
            "SELECT id, title, status, publish, expiry, type, category, content "
            "FROM laws WHERE title = %s LIMIT 1",
            (v,),
        ).fetchone()
        if row:
            return row
    row = conn.execute(
        "SELECT id, title, status, publish, expiry, type, category, content "
        "FROM laws WHERE title ILIKE %s ORDER BY length(title) ASC LIMIT 1",
        (f"%{title}%",),
    ).fetchone()
    return row


def _verify_statute(conn: Any, cite: dict[str, Any], as_of: str) -> dict[str, Any]:
    title = cite.get("title") or ""
    article = cite.get("article")
    base = {"citation": cite.get("citation"), "kind": "statute", "as_of": as_of,
            "title": title, "article": article}
    row = _find_law(conn, title)
    if row is None:
        return {**base, "found": False, "verdict": "unverified",
                "status": None, "note": "法规目录未命中该标题（不猜测，请人工核对）"}

    status = (row.get("status") or "").strip() or None
    verdict, note = STATUS_VERDICT.get(status or "", ("warn", "状态缺少权威标注——需人工核对"))
    extra_note = ""
    if article:
        content = row.get("content") or ""
        if content and f"第{article}条" not in content:
            verdict = "warn" if verdict == "ok" else verdict
            extra_note = f"；正文未命中「第{article}条」，核对条号"
    return {
        **base,
        "found": True,
        "verdict": verdict,
        "status": status,
        "note": note + extra_note,
        "law_id": row.get("id"),
        "law_title": row.get("title"),
        "publish": row.get("publish"),
        "expiry": row.get("expiry"),
        "type": row.get("type"),
        "category": row.get("category"),
    }


def _verify_case(conn: Any, cite: dict[str, Any], as_of: str) -> dict[str, Any]:
    case_no = cite.get("case_no") or cite.get("citation") or ""
    base = {"citation": case_no, "kind": "case", "as_of": as_of, "case_no": case_no}
    row = conn.execute(
        "SELECT case_no, title, doc_type, reference_status, reference_note, source, publish_at "
        "FROM guide_cases WHERE case_no = %s LIMIT 1",
        (case_no,),
    ).fetchone()
    if row is None:
        return {**base, "found": False, "verdict": "unverified", "status": None,
                "note": "未在指导案例库命中（普通裁判文书不在此库核验范围）"}

    ref = (row.get("reference_status") or "").strip()
    ref_note = (row.get("reference_note") or "").strip()
    if ref and ("不再参照" in ref or "废止" in ref or "失效" in ref):
        verdict, note = "fail", f"{ref}{('：' + ref_note) if ref_note else ''}"
    elif ref:
        verdict, note = "ok", f"参考状态：{ref}"
    else:
        verdict, note = "ok", "指导案例（未见不再参照标注）"
    return {
        **base,
        "found": True,
        "verdict": verdict,
        "status": ref or None,
        "note": note,
        "case_title": row.get("title"),
        "doc_type": row.get("doc_type"),
        "source": row.get("source"),
    }


def verify_citations(
    text: str | None = None,
    *,
    citations: list[dict[str, Any]] | None = None,
    conn: Any = None,
    as_of: str | None = None,
) -> dict[str, Any]:
    """核验一段文本（或给定的引证列表）里的全部引证。

    返回 ``{"citations": [...], "summary": {...}, "as_of": "...", "source": "laws+guide_cases"}``。
    法规库不可达时：所有条目的 ``verdict = unverified``，``summary.unavailable = True``。
    """
    as_of = as_of or date.today().isoformat()
    cites = list(citations) if citations is not None else extract_citations(text or "")
    if not cites:
        return {"citations": [], "summary": {"total": 0, "ok": 0, "warn": 0, "fail": 0, "unverified": 0},
                "as_of": as_of, "source": "laws+guide_cases"}

    own_conn = conn is None
    try:
        if conn is None:
            conn = open_law_conn()
    except Exception as err:  # noqa: BLE001 - 法规库不可达 → 如实 unverified
        items = [
            {**(c if isinstance(c, dict) else {"citation": str(c)}), "verdict": "unverified",
             "found": False, "status": None, "as_of": as_of,
             "note": f"法规库不可用（{type(err).__name__}）：未核验"}
            for c in cites
        ]
        return {"citations": items, "summary": {**_summary(items), "unavailable": True},
                "as_of": as_of, "source": "laws+guide_cases"}

    try:
        items = []
        for c in cites:
            if isinstance(c, dict) and c.get("kind") == "case":
                items.append(_verify_case(conn, c, as_of))
            elif isinstance(c, dict):
                items.append(_verify_statute(conn, c, as_of))
            else:
                items.append({"citation": str(c), "kind": "statute", "verdict": "unverified",
                              "found": False, "status": None, "as_of": as_of,
                              "note": "无法识别的引证条目"})
    finally:
        if own_conn:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass

    return {"citations": items, "summary": _summary(items), "as_of": as_of,
            "source": "laws+guide_cases"}


def _summary(items: list[dict[str, Any]]) -> dict[str, int]:
    out = {"total": len(items), "ok": 0, "warn": 0, "fail": 0, "unverified": 0}
    for it in items:
        v = it.get("verdict") or "unverified"
        out[v] = out.get(v, 0) + 1
    return out