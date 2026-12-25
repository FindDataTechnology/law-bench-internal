"""材料文本抽取：把上传文件变成可审查的纯文本。

规则（fail-honest）：抽得出就 ``extracted``；文件是文本但为空就 ``empty``；
格式/解析不支持就 ``unavailable``——**绝不编造**材料内容。

支持：txt / md / csv / json / log / yaml / xml / html 等文本类、docx（zip+xml，
stdlib 解析）、pdf（pypdf）。doc/xls/图片等返回 ``unavailable``。
"""

from __future__ import annotations

import html
import io
import re
from zipfile import BadZipFile, ZipFile

#: 单份材料抽取文本上限（字符）；超出截断并留标记（不静默）。
MAX_TEXT_CHARS = 200_000

_TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".log",
    ".yaml", ".yml", ".xml", ".html", ".htm",
}
_DOCX_EXTS = {".docx"}
_PDF_EXTS = {".pdf"}

_TAG_RE = re.compile(r"<[^>]+>")


def _ext(filename: str) -> str:
    name = (filename or "").lower()
    dot = name.rfind(".")
    return name[dot:] if dot >= 0 else ""


def _clip(text: str) -> str:
    if len(text) <= MAX_TEXT_CHARS:
        return text
    return text[:MAX_TEXT_CHARS] + "\n…〔文本超过 200,000 字，已截断；完整内容以原件为准〕"


def _from_docx(data: bytes) -> str:
    with ZipFile(io.BytesIO(data)) as zf:
        xml = zf.read("word/document.xml").decode("utf-8", errors="replace")
    # 段落 -> 行；单元格/换行 -> 分隔；再去标签、反转义
    text = xml.replace("</w:p>", "\n").replace("<w:br/>", "\n").replace("</w:tc>", "\t")
    text = _TAG_RE.sub("", text)
    text = html.unescape(text)
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def _from_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    parts: list[str] = []
    for page in reader.pages:
        try:
            parts.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001 - 单页失败不拖垮整份
            parts.append("")
    return "\n".join(p.strip() for p in parts if p.strip())


def extract_text(filename: str, content_type: str | None, data: bytes) -> tuple[str | None, str]:
    """抽取材料文本。

    Returns ``(text, status)``，``status ∈ {'extracted', 'empty', 'unavailable'}``。
    """
    ext = _ext(filename)
    ctype = (content_type or "").split(";")[0].strip().lower()

    if ext in _DOCX_EXTS or ctype == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        try:
            text = _from_docx(data).strip()
        except (BadZipFile, KeyError, ValueError):
            return None, "unavailable"
        if not text:
            return None, "empty"
        return _clip(text), "extracted"

    if ext in _PDF_EXTS or ctype == "application/pdf":
        try:
            text = _from_pdf(data).strip()
        except Exception:  # noqa: BLE001 - pypdf 对坏文件抛的异常类型不稳定
            return None, "unavailable"
        if not text:
            return None, "empty"
        return _clip(text), "extracted"

    if ext in _TEXT_EXTS or ctype.startswith("text/") or ctype in {
        "application/json", "application/xml", "application/yaml",
    }:
        text = data.decode("utf-8", errors="replace")
        if ext in {".html", ".htm"} or ctype == "text/html":
            text = _TAG_RE.sub(" ", text)
            text = html.unescape(text)
        text = text.strip()
        if not text:
            return None, "empty"
        return _clip(text), "extracted"

    return None, "unavailable"