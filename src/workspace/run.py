"""工作台运行器：plan → execute → verify 三段留痕。

支持的 ``kind``（``ws_runs.kind``）：

- ``review_table``：材料 × 问题 的表格化审查（每格 = LLM 依据材料作答 + 引证核验）
- ``batch_review``：批量纠纷审查（B 端批量材料同一套问题逐份审查，上限 120 格）
- ``research``：研究型回答（法条语义检索 → LLM 综合 → 引证核验）
- ``verify``：只做引证核验（query 视为待核验文本）

所有 LLM 调用经 ``src.bench.extraction.complete``（测试可 monkeypatch）；缺配置 /
调用失败时如实标 ``unavailable``，不编造答案。所有引证核验经
``src.workspace.authority.verify_citations``（法规库不可达 → unverified）。
"""

from __future__ import annotations

import csv
import io
import os
from typing import Any, Callable

from . import authority, store

#: 单次 review_table 允许的最大单元格数（材料 × 问题）；超出只取前 N 个并标注截断
MAX_REVIEW_CELLS = 12
#: 批量纠纷审查（batch_review）的单元格上限：批量材料 × 问题
MAX_BATCH_CELLS = 120
MATERIAL_EXCERPT_CHARS = 6000
REVIEW_KINDS = ("review_table", "batch_review")

REVIEW_TABLE_DEFAULT_QUESTIONS = ["核心结论", "法律依据", "风险等级"]


def _model_name() -> str:
    return os.environ.get("EVAL_MODEL") or os.environ.get("EXTRACT_MODEL") or ""


def _complete(prompt: str) -> str:
    from ..bench import extraction

    return extraction.complete(prompt)


def _call_llm(prompt: str, complete_fn: Callable[[str], str] | None = None) -> tuple[str | None, str | None]:
    """调 LLM；返回 (answer, error)。失败如实返回错误（不编造）。"""
    fn = complete_fn or _complete
    try:
        out = fn(prompt)
    except Exception as err:  # noqa: BLE001 - 模型/配置失败 → unavailable
        return None, f"{type(err).__name__}: {err}"
    text = (out or "").strip()
    if not text:
        return None, "模型返回空回答"
    return text, None


def _review_prompt(filename: str, text: str, question: str, skill_prompt: str = "") -> str:
    excerpt = (text or "").strip()[:MATERIAL_EXCERPT_CHARS]
    hint = f"\n额外审阅要求：{skill_prompt.strip()}\n" if (skill_prompt or "").strip() else ""
    return (
        "你是严谨的中国法律审阅助手。只依据下面给出的材料作答，不要补造材料里没有的事实。\n"
        f"材料《{filename}》：\n\"\"\"\n{excerpt}\n\"\"\"\n"
        f"问题：{question}\n"
        f"{hint}"
        "要求：\n"
        "1. 结论先行，不超过 150 字。\n"
        "2. 引用法条时写成《法规全称》第X条的完整格式；材料没有依据就写「材料未见依据」。\n"
        "3. 不确定就写「材料不足以判断」。"
    )


def _research_prompt(query: str, hits: list[dict[str, Any]]) -> str:
    if hits:
        ctx = "\n\n".join(
            f"[{h.get('title') or '未知法规'}｜状态:{h.get('law_status') or '未知'}｜law_id={h.get('law_id')}]\n"
            f"{(h.get('chunk_text') or '').strip()[:1500]}"
            for h in hits[:5]
        )
        source_block = f"以下是从法规库检索到的原文片段（优先引用它们）：\n{ctx}\n\n"
    else:
        source_block = ""
    return (
        "你是严谨的中国法律研究助手。\n"
        f"问题：{query}\n\n"
        f"{source_block}"
        "要求：\n"
        "1. 结论先行，不超过 400 字。\n"
        "2. 只引用你能确认的法条，写成《法规全称》第X条；无法确认的法条不要写。\n"
        "3. 最后列一行「依据：」列出所引法规全称。"
    )


def _flat_citations(verifications: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """把多次核验的结果去重展平为 run.citations。"""
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, Any]] = []
    for v in verifications:
        for item in v.get("citations", []):
            key = (str(item.get("kind")), str(item.get("citation")))
            if key in seen:
                continue
            seen.add(key)
            out.append(item)
    return out


def _merge_summary(items: list[dict[str, Any]]) -> dict[str, int]:
    return authority._summary(items)  # noqa: SLF001 - 同包共享统计口径


def execute_run(
    db: Any,
    matter: dict[str, Any],
    *,
    kind: str,
    query: str | None = None,
    questions: list[str] | None = None,
    material_ids: list[str] | None = None,
    skill_id: str | None = None,
    complete_fn: Callable[[str], str] | None = None,
    verify_fn: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """执行一次运行并落库，返回 ``ws_runs`` 行（含 plan/result/citations）。"""
    if kind not in store.RUN_KINDS:
        raise ValueError(f"unknown run kind: {kind}")
    verify = verify_fn or authority.verify_citations
    matter_id = matter["id"]

    if kind == "verify":
        text = (query or "").strip()
        v = verify(text)
        items = v.get("citations", [])
        plan = [
            {"step": "抽取引证", "status": "done", "detail": f"{len(items)} 条"},
            {"step": "法规/案例核验", "status": "done" if not v.get("summary", {}).get("unavailable") else "degraded",
             "detail": _summary_text(v.get("summary", {})), "as_of": v.get("as_of")},
        ]
        return store.add_run(
            db, matter_id, kind=kind, query=text, status="done",
            plan=plan, result={"verification": v}, citations=items,
        )

    if kind in REVIEW_KINDS:
        qs = [q.strip() for q in (questions or []) if q and q.strip()] or list(REVIEW_TABLE_DEFAULT_QUESTIONS)
        mats = store.list_materials(db, matter_id)
        if material_ids:
            wanted = set(material_ids)
            mats = [m for m in mats if m["id"] in wanted]
        cell_cap = MAX_BATCH_CELLS if kind == "batch_review" else MAX_REVIEW_CELLS
        truncated = False
        if len(mats) * len(qs) > cell_cap:
            truncated = True
            per_row = max(1, cell_cap // max(1, len(qs)))
            mats = mats[:per_row]
        skill_prompt = ""
        if skill_id:
            sk = store.get_skill(db, skill_id)
            if sk:
                skill_prompt = sk.get("prompt") or ""

        rows: list[dict[str, Any]] = []
        verifications: list[dict[str, Any]] = []
        error_count = 0
        for m in mats:
            full = store.get_material(db, m["id"], matter_id) or {}
            text = full.get("text") or ""
            cells: list[dict[str, Any]] = []
            for q in qs:
                if m.get("text_status") != "extracted" or not text:
                    cells.append({"question": q, "answer": None, "status": "unavailable",
                                  "error": "材料文本未抽取（unavailable），不能审查该材料"})
                    continue
                answer, err = _call_llm(_review_prompt(m["filename"], text, q, skill_prompt), complete_fn)
                if err is not None:
                    error_count += 1
                    cells.append({"question": q, "answer": None, "status": "unavailable", "error": err})
                    continue
                cell_v = verify(answer)
                verifications.append(cell_v)
                cells.append({"question": q, "answer": answer, "status": "ok",
                              "citations": cell_v.get("citations", [])})
            rows.append({"material_id": m["id"], "filename": m["filename"], "cells": cells})

        cites = _flat_citations(verifications)
        summary = _merge_summary(cites)
        plan = [
            {"step": "读取材料", "status": "done", "detail": f"{len(mats)} 份（问题 {len(qs)} 个，单元格 {len(mats) * len(qs)}）"},
            {"step": "逐材料逐问题审查",
             "status": "done" if error_count == 0 else "degraded",
             "detail": "全部完成" if error_count == 0 else f"{error_count} 个单元格不可用"},
            {"step": "引证核验", "status": "done", "detail": _summary_text(summary)},
        ]
        if truncated:
            plan.insert(0, {"step": "截断", "status": "warn",
                            "detail": f"单元格超过 {cell_cap} 个上限，仅审查前 {len(mats)} 份材料"})
        result = {
            "questions": qs,
            "rows": rows,
            "truncated": truncated,
            "batch": kind == "batch_review",
            "model": _model_name(),
            "citation_summary": summary,
        }
        status = "done" if error_count == 0 else ("failed" if all(r["cells"] and all(c["status"] != "ok" for c in r["cells"]) for r in rows) and rows else "partial")
        return store.add_run(
            db, matter_id, kind=kind, query=query or "\n".join(qs), status=status,
            plan=plan, result=result, citations=cites,
        )

    # kind == "research"
    q = (query or "").strip()
    if not q:
        raise ValueError("research 需要 query")
    hits: list[dict[str, Any]] = []
    search_detail = "未启用（LAW_API_KEY/LAW_SEARCH_ENABLED 缺失）"
    try:
        from ..law_api import client as law_client

        if law_client.enabled():
            hits = law_client.search(q, top_k=5) or []
            search_detail = f"命中 {len(hits)} 段"
        else:
            search_detail = "未启用"
    except Exception as err:  # noqa: BLE001 - 检索降级，研究仍可作答
        search_detail = f"检索失败：{type(err).__name__}"

    answer, err = _call_llm(_research_prompt(q, hits), complete_fn)
    verifications: list[dict[str, Any]] = []
    if answer:
        verifications.append(verify(answer))
    cites = _flat_citations(verifications)
    summary = _merge_summary(cites)
    plan = [
        {"step": "拆解问题", "status": "done", "detail": q[:80]},
        {"step": "法规检索", "status": "done" if hits else "degraded", "detail": search_detail},
        {"step": "综合回答", "status": "done" if answer else "degraded",
         "detail": "已生成" if answer else (err or "无回答")},
        {"step": "引证核验", "status": "done", "detail": _summary_text(summary)},
    ]
    result = {
        "query": q,
        "answer": answer,
        "error": err if answer is None else None,
        "hits": [
            {"law_id": h.get("law_id"), "title": h.get("title"),
             "law_status": h.get("law_status"), "chunk_text": h.get("chunk_text")}
            for h in hits
        ],
        "citation_summary": summary,
        "model": _model_name(),
    }
    return store.add_run(
        db, matter_id, kind=kind, query=q,
        status="done" if answer else "failed",
        plan=plan, result=result, citations=cites,
    )


def _summary_text(summary: dict[str, Any]) -> str:
    if not summary:
        return "无引证"
    return (
        f"共 {summary.get('total', 0)} 条：ok {summary.get('ok', 0)} / "
        f"warn {summary.get('warn', 0)} / fail {summary.get('fail', 0)} / "
        f"unverified {summary.get('unverified', 0)}"
    )


def summarize(materials: list[dict[str, Any]], runs: list[dict[str, Any]]) -> dict[str, Any]:
    """汇总事项级交付摘要：材料/运行计数 + 引证去重统计 + fail/warn 明细。"""
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for run in runs:
        for c in run.get("citations") or []:
            key = (str(c.get("kind")), str(c.get("citation")))
            if key not in seen:
                seen[key] = c
    items = list(seen.values())
    counts = {"ok": 0, "warn": 0, "fail": 0, "unverified": 0}
    for c in items:
        verdict = str(c.get("verdict") or "unverified")
        counts[verdict if verdict in counts else "unverified"] += 1
    return {
        "materials": len(materials),
        "materials_extracted": sum(1 for m in materials if m.get("text_status") == "extracted"),
        "runs": len(runs),
        "citations_total": len(items),
        **counts,
        "fail_items": [c for c in items if c.get("verdict") == "fail"],
        "warn_items": [c for c in items if c.get("verdict") == "warn"],
    }


def render_batch_csv(runs: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    """把最近一次审查运行（review_table / batch_review）的每个单元格导出为 CSV 文本。

    返回 ``(csv_text, run)``；没有审查运行时抛 ``ValueError``。
    """
    target = next((r for r in runs if r.get("kind") in REVIEW_KINDS), None)
    if target is None:
        raise ValueError("没有审查运行（review_table / batch_review）可导出")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["材料", "问题", "结论", "状态", "引证核验", "运行ID", "运行类型"])
    res = target.get("result") or {}
    for row in res.get("rows") or []:
        for c in row.get("cells") or []:
            cites = c.get("citations") or []
            cite_text = "; ".join(
                f"{x.get('citation')}={x.get('verdict')}" for x in cites
            )
            answer = (c.get("answer") or c.get("error") or "").replace("\n", " ")
            writer.writerow([
                row.get("filename") or "",
                c.get("question") or "",
                answer,
                c.get("status") or "",
                cite_text,
                target.get("id") or "",
                target.get("kind") or "",
            ])
    return buf.getvalue(), target


def render_markdown(matter: dict[str, Any], materials: list[dict[str, Any]],
                    runs: list[dict[str, Any]]) -> str:
    """把事项与最近一次运行渲染成可下载的 Markdown 报告。"""
    lines: list[str] = [f"# {matter['title']}", ""]
    lines.append(f"- 事项 ID：`{matter['id']}`")
    if matter.get("cause"):
        lines.append(f"- 案由：{matter['cause']}")
    lines.append(f"- 状态：{matter.get('status')}")
    lines.append("")
    lines.append("## 材料")
    if not materials:
        lines.append("- （无）")
    for m in materials:
        lines.append(
            f"- {m['filename']}（{m['size_bytes']} bytes，文本 {m['text_status']}，sha256 `{m['sha256'][:16]}…`）"
        )
    lines.append("")
    lines.append("## 摘要")
    stats = summarize(materials, runs)
    lines.append(
        f"- 材料 {stats['materials']} 份：文本已抽取 {stats['materials_extracted']} 份，"
        f"未抽取/空文本 {stats['materials'] - stats['materials_extracted']} 份"
    )
    lines.append(
        f"- 运行 {stats['runs']} 次；引证去重 {stats['citations_total']} 条："
        f"ok {stats['ok']} / warn {stats['warn']} / fail {stats['fail']} / unverified {stats['unverified']}"
    )
    lines.append("")
    lines.append("## 风险提示（引证核验）")
    if stats["fail_items"]:
        lines.append("**已废止 / 不再参照（fail，不得引用）**：")
        for c in stats["fail_items"]:
            lines.append(f"- {c.get('citation')}（{c.get('kind')}）：{c.get('note') or ''}")
    if stats["warn_items"]:
        lines.append("**需复核（warn）**：")
        for c in stats["warn_items"]:
            lines.append(f"- {c.get('citation')}（{c.get('kind')}）：{c.get('note') or ''}")
    if stats["unverified"]:
        lines.append(f"- 另有 {stats['unverified']} 条未能核验（unverified），引用前需人工确认。")
    if not (stats["fail_items"] or stats["warn_items"] or stats["unverified"]):
        lines.append("- 未发现废止 / 需复核引证。")
    lines.append("")
    lines.append("## 交付说明")
    lines.append("- 本报告由良律工作台生成，属 AI 辅助审查材料，不构成正式法律意见；引证以核验 as_of 时间为准。")
    lines.append("")
    lines.append("## 运行记录")
    for run in runs[:3]:
        lines.append("")
        lines.append(f"### {run['kind']} · `{run['id']}` · {run['status']}")
        for step in run.get("plan") or []:
            lines.append(f"- [{step.get('status')}] {step.get('step')}：{step.get('detail', '')}")
        res = run.get("result") or {}
        if run["kind"] in REVIEW_KINDS:
            qs = res.get("questions") or []
            for row in res.get("rows") or []:
                lines.append(f"\n#### {row['filename']}")
                lines.append("| 问题 | 结论 | 状态 |")
                lines.append("|---|---|---|")
                for c in row.get("cells") or []:
                    ans = (c.get("answer") or c.get("error") or "").replace("\n", " ").replace("|", "\\|")
                    lines.append(f"| {c.get('question')} | {ans} | {c.get('status')} |")
            if qs:
                lines.append("")
        elif run["kind"] == "research":
            lines.append("")
            lines.append(res.get("answer") or f"（无回答：{res.get('error')}）")
        cites = run.get("citations") or []
        if cites:
            lines.append("")
            lines.append("#### 引证核验")
            lines.append("| 引证 | 判定 | 状态 | 说明 | as_of |")
            lines.append("|---|---|---|---|---|")
            for c in cites:
                lines.append(
                    f"| {c.get('citation')} | {c.get('verdict')} | {c.get('status') or '-'} | "
                    f"{(c.get('note') or '').replace('|', '/')} | {c.get('as_of') or '-'} |"
                )
    return "\n".join(lines) + "\n"