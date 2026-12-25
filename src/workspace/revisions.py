"""Word/WPS 修订版导出：原文 + 审查结论作为「修订插入（w:ins）」+ 批注（comments）。

产出标准 .docx：Word / WPS 打开后「审阅」里能看到修订与批注，可逐条接受或拒绝。
本工具只做**插入修订**，不改写/删除原文——审查结论以修订块形式挂在文末，批注挂在
原文首段；原文缺失或没有匹配的审查结果时如实说明，不编造。
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

REVISION_AUTHOR = "良律工作台"
REVISION_INITIALS = "律"
#: 原文进修订稿的显示上限（字符）；防止超长材料把 docx 撑爆
MAX_ORIGINAL_CHARS = 20_000
REVIEW_KINDS = ("review_table", "batch_review")


def _now_iso(generated_at: str | None = None) -> str:
    if generated_at:
        return generated_at
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def add_tracked_paragraph(
    doc: Any,
    text: str,
    *,
    rev_id: int,
    author: str = REVISION_AUTHOR,
    date: str | None = None,
    style: str | None = None,
):
    """追加一个整段都是「修订插入（w:ins）」的段落。"""
    p = doc.add_paragraph(style=style)
    ins = OxmlElement("w:ins")
    ins.set(qn("w:id"), str(rev_id))
    ins.set(qn("w:author"), author)
    ins.set(qn("w:date"), date or _now_iso())
    r = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    r.append(t)
    ins.append(r)
    p._p.append(ins)
    return p


def pick_review_run(runs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """取最近一次审查运行（review_table / batch_review）。runs 按时间倒序。"""
    for run in runs:
        if run.get("kind") in REVIEW_KINDS:
            return run
    return None


def pick_material(materials: list[dict[str, Any]], material_id: str | None = None) -> dict[str, Any] | None:
    """选出要出修订稿的材料：指定 id 优先，否则第一份抽得出文本的材料。"""
    if material_id:
        for m in materials:
            if m["id"] == material_id:
                return m
        return None
    for m in materials:
        if m.get("text_status") == "extracted":
            return m
    return materials[0] if materials else None


def _review_row(run: dict[str, Any], material_id: str) -> dict[str, Any] | None:
    rows = (run.get("result") or {}).get("rows") or []
    for row in rows:
        if row.get("material_id") == material_id:
            return row
    if len(rows) == 1 and not rows[0].get("material_id"):
        return rows[0]
    return None


def build_tracked_docx(
    matter: dict[str, Any],
    material: dict[str, Any],
    run: dict[str, Any] | None,
    *,
    generated_at: str | None = None,
) -> bytes:
    """生成带修订（w:ins）和批注的 .docx；material 需要含 text 字段。"""
    date = _now_iso(generated_at)
    doc = Document()
    doc.core_properties.title = f"{matter['title']}（修订稿）"
    doc.add_heading(f"{matter['title']}（修订稿）", level=0)
    doc.add_paragraph(
        f"事项 ID：{matter['id']}　材料：{material['filename']}　"
        + (f"审查运行：{run['id']}（{run['kind']}）" if run else "审查运行：无")
    )
    doc.add_paragraph(
        "说明：原文保留；「审查修订」为审阅助手以 Word 修订（插入）形式给出的建议，"
        "在 Word/WPS「审阅」中可逐条接受或拒绝；原文首段附审查结论批注。"
    )

    doc.add_heading("原文", level=1)
    text = (material.get("text") or "").strip()
    if not text:
        doc.add_paragraph(
            f"（该材料文本状态为 {material.get('text_status') or 'unavailable'}，原文未抽取，无法展示原文。）"
        )
        first_run = None
    else:
        clipped = text[:MAX_ORIGINAL_CHARS]
        lines = [ln for ln in clipped.splitlines() if ln.strip()]
        first_run = None
        for ln in lines[:500]:
            p = doc.add_paragraph()
            r = p.add_run(ln)
            if first_run is None:
                first_run = r
        if len(text) > MAX_ORIGINAL_CHARS:
            doc.add_paragraph(f"（原文超过 {MAX_ORIGINAL_CHARS} 字，修订稿中已截断，完整原文以原材料为准。）")

    row = _review_row(run, material["id"]) if run else None
    cells = (row or {}).get("cells") or []

    if first_run is not None and cells:
        comment = "\n".join(
            f"【{c.get('question')}】{(c.get('answer') or c.get('error') or '').strip()}"
            for c in cells
        )[:2000]
        doc.add_comment(runs=[first_run], text=comment, author=REVISION_AUTHOR,
                        initials=REVISION_INITIALS)

    doc.add_heading("审查修订（修订插入，可接受 / 拒绝）", level=1)
    if run is None:
        doc.add_paragraph("（该事项还没有审查运行（review_table / batch_review），未生成修订建议。）")
    elif not cells:
        doc.add_paragraph("（最近一次审查运行未覆盖这份材料，未生成修订建议。）")
    else:
        rev_id = 9000
        for c in cells:
            ans = (c.get("answer") or c.get("error") or "").strip()
            if not ans:
                continue
            label = f"【修订·{c.get('question')}】"
            if c.get("status") and c.get("status") != "ok":
                label += f"（{c.get('status')}）"
            add_tracked_paragraph(doc, label + ans, rev_id=rev_id, date=date)
            rev_id += 1

    cites = (run or {}).get("citations") or []
    if cites:
        doc.add_heading("引证核验", level=1)
        table = doc.add_table(rows=1, cols=4)
        table.style = "Table Grid"
        hdr = table.rows[0].cells
        hdr[0].text, hdr[1].text, hdr[2].text, hdr[3].text = "引证", "判定", "状态", "说明"
        for c in cites:
            row_cells = table.add_row().cells
            row_cells[0].text = str(c.get("citation") or "")
            row_cells[1].text = str(c.get("verdict") or "")
            row_cells[2].text = str(c.get("status") or "-")
            row_cells[3].text = str(c.get("note") or "")

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()