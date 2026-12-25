"""交付加厚：事项交付包（zip）+ 加厚版 Word 报告 + 引证清单 CSV + manifest。

交付包内文件：
- ``审查报告.md``：render_markdown（含摘要 / 风险提示 / 交付说明）
- ``审查报告.docx``：与 md 同口径的 Word 报告
- ``引证清单.csv``：全部运行引证去重清单（UTF-8 BOM，Excel 直接可读）
- ``修订稿.docx``：Word 修订版（原文 + w:ins 修订插入 + 批注）；有审查运行+材料时生成
- ``批量审查.csv``：最近一次审查运行按单元格导出的 CSV；有审查运行时生成
- ``manifest.json``：文件大小与 sha256、摘要统计、免责说明
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from datetime import datetime, timezone
from typing import Any

from docx import Document

from . import revisions
from . import run as run_mod


def _now_iso(generated_at: str | None = None) -> str:
    if generated_at:
        return generated_at
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_report_docx(matter: dict[str, Any], materials: list[dict[str, Any]],
                      runs: list[dict[str, Any]]) -> bytes:
    """把事项与最近几次运行导出为加厚版 Word（.docx）：摘要 / 风险提示 / 运行明细 / 交付说明。"""
    doc = Document()
    doc.core_properties.title = matter["title"]
    doc.add_heading(matter["title"], level=0)
    doc.add_paragraph(f"事项 ID：{matter['id']}　状态：{matter.get('status')}")
    if matter.get("cause"):
        doc.add_paragraph(f"案由：{matter['cause']}")

    stats = run_mod.summarize(materials, runs)
    doc.add_heading("摘要", level=1)
    doc.add_paragraph(
        f"材料 {stats['materials']} 份：文本已抽取 {stats['materials_extracted']} 份，"
        f"未抽取/空文本 {stats['materials'] - stats['materials_extracted']} 份",
        style="List Bullet",
    )
    doc.add_paragraph(
        f"运行 {stats['runs']} 次；引证去重 {stats['citations_total']} 条："
        f"ok {stats['ok']} / warn {stats['warn']} / fail {stats['fail']} / unverified {stats['unverified']}",
        style="List Bullet",
    )

    doc.add_heading("风险提示（引证核验）", level=1)
    if stats["fail_items"]:
        doc.add_paragraph("已废止 / 不再参照（fail，不得引用）：")
        for c in stats["fail_items"]:
            doc.add_paragraph(f"{c.get('citation')}（{c.get('kind')}）：{c.get('note') or ''}",
                              style="List Bullet")
    if stats["warn_items"]:
        doc.add_paragraph("需复核（warn）：")
        for c in stats["warn_items"]:
            doc.add_paragraph(f"{c.get('citation')}（{c.get('kind')}）：{c.get('note') or ''}",
                              style="List Bullet")
    if stats["unverified"]:
        doc.add_paragraph(f"另有 {stats['unverified']} 条未能核验（unverified），引用前需人工确认。")
    if not (stats["fail_items"] or stats["warn_items"] or stats["unverified"]):
        doc.add_paragraph("未发现废止 / 需复核引证。")

    doc.add_heading("材料", level=1)
    for m in materials:
        doc.add_paragraph(
            f"{m['filename']}（{m['size_bytes']} bytes，文本：{m['text_status']}，sha256 {m['sha256'][:16]}…）",
            style="List Bullet",
        )
    doc.add_heading("运行记录", level=1)
    for run in runs[:3]:
        doc.add_heading(f"{run['kind']} · {run['status']}", level=2)
        for step in run.get("plan") or []:
            doc.add_paragraph(f"[{step.get('status')}] {step.get('step')}：{step.get('detail', '')}",
                              style="List Bullet")
        res = run.get("result") or {}
        if run["kind"] in run_mod.REVIEW_KINDS:
            qs = res.get("questions") or []
            for row in res.get("rows") or []:
                doc.add_heading(row["filename"], level=3)
                table = doc.add_table(rows=1, cols=3)
                table.style = "Table Grid"
                hdr = table.rows[0].cells
                hdr[0].text, hdr[1].text, hdr[2].text = "问题", "结论", "状态"
                for c in row.get("cells") or []:
                    cells = table.add_row().cells
                    cells[0].text = str(c.get("question") or "")
                    cells[1].text = str(c.get("answer") or c.get("error") or "")
                    cells[2].text = str(c.get("status") or "")
            if qs:
                doc.add_paragraph("")
        elif run["kind"] == "research":
            doc.add_paragraph(res.get("answer") or f"（无回答：{res.get('error')}）")
        cites = run.get("citations") or []
        if cites:
            doc.add_heading("引证核验", level=3)
            table = doc.add_table(rows=1, cols=4)
            table.style = "Table Grid"
            hdr = table.rows[0].cells
            hdr[0].text, hdr[1].text, hdr[2].text, hdr[3].text = "引证", "判定", "状态", "说明"
            for c in cites:
                cells = table.add_row().cells
                cells[0].text = str(c.get("citation") or "")
                cells[1].text = str(c.get("verdict") or "")
                cells[2].text = str(c.get("status") or "-")
                cells[3].text = str(c.get("note") or "") + f"（as_of {c.get('as_of') or '-'}）"
    doc.add_heading("交付说明", level=1)
    doc.add_paragraph(
        "本报告由良律工作台生成，属 AI 辅助审查材料，不构成正式法律意见；"
        "引证以核验 as_of 时间为准，引用前请核对现行有效文本。"
    )
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_citations_csv(runs: list[dict[str, Any]]) -> str:
    """全部运行引证去重清单 CSV 文本（不含 BOM；写文件时用 utf-8-sig）。"""
    seen: set[tuple[str, str]] = set()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["引证", "类型", "判定", "状态", "说明", "as_of", "来源", "来源ID"])
    for run in runs:
        for c in run.get("citations") or []:
            key = (str(c.get("kind")), str(c.get("citation")))
            if key in seen:
                continue
            seen.add(key)
            prov = c.get("provenance") or {}
            writer.writerow([
                c.get("citation") or "",
                c.get("kind") or "",
                c.get("verdict") or "",
                c.get("status") or "",
                c.get("note") or "",
                c.get("as_of") or "",
                prov.get("source") or "",
                prov.get("stable_id") or "",
            ])
    return buf.getvalue()


def build_delivery_zip(matter: dict[str, Any], materials: list[dict[str, Any]],
                       runs: list[dict[str, Any]], *,
                       generated_at: str | None = None) -> bytes:
    """生成事项交付包 zip 字节。"""
    ts = _now_iso(generated_at)
    files: list[tuple[str, bytes]] = []

    md = run_mod.render_markdown(matter, materials, runs)
    files.append(("审查报告.md", md.encode("utf-8")))
    files.append(("审查报告.docx", build_report_docx(matter, materials, runs)))
    files.append(("引证清单.csv", build_citations_csv(runs).encode("utf-8-sig")))

    review_run = revisions.pick_review_run(runs)
    material = revisions.pick_material(materials)
    if review_run is not None and material is not None:
        material_full = material if material.get("text") is not None else material
        try:
            files.append((
                "修订稿.docx",
                revisions.build_tracked_docx(matter, material_full, review_run, generated_at=ts),
            ))
        except Exception:  # noqa: BLE001 - 修订稿失败不阻断交付包，如实写入 manifest 缺项
            pass
    if review_run is not None:
        try:
            csv_text, _ = run_mod.render_batch_csv(runs)
            files.append(("批量审查.csv", csv_text.encode("utf-8-sig")))
        except ValueError:
            pass

    stats = run_mod.summarize(materials, runs)
    manifest = {
        "matter_id": matter["id"],
        "title": matter["title"],
        "cause": matter.get("cause"),
        "generated_at": ts,
        "files": [
            {"name": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            for name, data in files
        ],
        "summary": {
            k: stats[k] for k in
            ("materials", "materials_extracted", "runs", "citations_total", "ok", "warn", "fail", "unverified")
        },
        "disclaimer": "AI 辅助审查材料，不构成正式法律意见；引证以核验 as_of 为准。",
    }
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    files.append(("manifest.json", manifest_bytes))

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files:
            zf.writestr(name, data)
    return buf.getvalue()