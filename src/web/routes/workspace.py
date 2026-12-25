"""良律工作台（Matter Workspace）路由：HTML 页面 + JSON API。

页面面（登录后可见，``content:read``）：
- ``GET  /workspace``                    事项列表 + 新建
- ``POST /workspace/matters``            新建事项（表单）
- ``GET  /workspace/{id}``               事项工作台：材料 / 运行 / 审查表 / 引证核验
- ``POST /workspace/{id}/materials``     上传材料（multipart）
- ``POST /workspace/{id}/materials/{mid}/delete``
- ``POST /workspace/{id}/runs``          执行一次运行（kind=review_table|research|verify）
- ``GET  /workspace/{id}/export``        导出（``?fmt=md|docx``）
- ``GET  /skills`` + ``POST /skills`` + ``POST /skills/{id}/delete``  Skills Builder

JSON API（/api/workspace/*）与页面共用同一套 store / run 函数。

租户判定只取自已校验身份（``user.sub``）：他人事项一律 404（不泄露存在性）。
"""

from __future__ import annotations

import hashlib
import io
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field

from ..auth.deps import User, get_current_user, require_scope
from ..deps import DbConn, get_db
from ..templating import templates as _templates
from ...workspace import authority, extract
from ...workspace import run as run_mod
from ...workspace import store

router = APIRouter(tags=["workspace"])
api_router = APIRouter(prefix="/api/workspace", tags=["workspace-api"])

#: 单份上传大小上限（字节）：20MB
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


def _own_matter(db: DbConn, user: User, matter_id: str) -> dict[str, Any]:
    matter = store.get_matter(db, matter_id, user.sub)
    if matter is None:
        raise HTTPException(status_code=404, detail="事项不存在")
    return matter


def _split_questions(raw: str | None) -> list[str]:
    if not raw:
        return []
    parts = [p.strip() for p in raw.replace("，", "\n").replace(",", "\n").splitlines()]
    return [p for p in parts if p]


def _save_upload(db: DbConn, matter_id: str, filename: str, content_type: str | None,
                 data: bytes) -> dict[str, Any]:
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="文件超过 20MB 上限")
    sha = hashlib.sha256(data).hexdigest()
    text, status = extract.extract_text(filename, content_type, data)
    return store.add_material(
        db, matter_id,
        filename=filename or "未命名材料",
        content_type=content_type,
        size_bytes=len(data),
        sha256=sha,
        text=text,
        text_status=status,
    )


# ── HTML pages ─────────────────────────────────────────────────────────────


@router.get("/workspace", include_in_schema=False, name="page_workspace_list",
            dependencies=[Depends(require_scope("content:read"))])
def workspace_list(request: Request, user: User = Depends(get_current_user),
                   db: DbConn = Depends(get_db)):
    matters = store.list_matters(db, user.sub)
    return _templates.TemplateResponse(request, "workspace_list.html", {"matters": matters})


@router.post("/workspace/matters", include_in_schema=False,
             dependencies=[Depends(require_scope("content:write"))])
def workspace_create_matter(
    title: str = Form(""),
    cause: str = Form(""),
    user: User = Depends(get_current_user),
    db: DbConn = Depends(get_db),
):
    if not (title or "").strip():
        return RedirectResponse("/workspace?err=title", status_code=303)
    m = store.create_matter(db, user.sub, title.strip(), (cause or "").strip() or None)
    return RedirectResponse(f"/workspace/{m['id']}", status_code=303)


@router.get("/workspace/{matter_id}", include_in_schema=False, name="page_workspace_detail",
            dependencies=[Depends(require_scope("content:read"))])
def workspace_detail(request: Request, matter_id: str,
                     user: User = Depends(get_current_user),
                     db: DbConn = Depends(get_db)):
    matter = _own_matter(db, user, matter_id)
    materials = store.list_materials(db, matter_id)
    runs = store.list_runs(db, matter_id)
    skills = store.list_skills(db, user.sub)
    return _templates.TemplateResponse(request, "workspace_detail.html", {
        "matter": matter,
        "materials": materials,
        "runs": runs,
        "skills": skills,
        "default_questions": "\n".join(run_mod.REVIEW_TABLE_DEFAULT_QUESTIONS),
    })


@router.post("/workspace/{matter_id}/materials", include_in_schema=False,
             dependencies=[Depends(require_scope("content:write"))])
async def workspace_upload_material(
    matter_id: str,
    file: UploadFile = File(None),
    user: User = Depends(get_current_user),
    db: DbConn = Depends(get_db),
):
    _own_matter(db, user, matter_id)
    if file is None:
        raise HTTPException(status_code=400, detail="缺少上传文件")
    data = await file.read()
    _save_upload(db, matter_id, file.filename or "未命名材料", file.content_type, data)
    return RedirectResponse(f"/workspace/{matter_id}#materials", status_code=303)


@router.post("/workspace/{matter_id}/materials/{material_id}/delete", include_in_schema=False,
             dependencies=[Depends(require_scope("content:write"))])
def workspace_delete_material(matter_id: str, material_id: str,
                              user: User = Depends(get_current_user),
                              db: DbConn = Depends(get_db)):
    _own_matter(db, user, matter_id)
    store.delete_material(db, material_id, matter_id)
    return RedirectResponse(f"/workspace/{matter_id}#materials", status_code=303)


@router.post("/workspace/{matter_id}/runs", include_in_schema=False,
             dependencies=[Depends(require_scope("content:write"))])
def workspace_run(
    matter_id: str,
    kind: str = Form("review_table"),
    query: str = Form(""),
    questions: str = Form(""),
    skill_id: str = Form(""),
    user: User = Depends(get_current_user),
    db: DbConn = Depends(get_db),
):
    matter = _own_matter(db, user, matter_id)
    try:
        run_mod.execute_run(
            db, matter, kind=kind, query=(query or "").strip() or None,
            questions=_split_questions(questions), skill_id=(skill_id or "").strip() or None,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    return RedirectResponse(f"/workspace/{matter_id}#runs", status_code=303)


@router.get("/workspace/{matter_id}/export", include_in_schema=False,
            dependencies=[Depends(require_scope("content:read"))])
def workspace_export(matter_id: str, fmt: str = "md",
                     user: User = Depends(get_current_user),
                     db: DbConn = Depends(get_db)):
    matter = _own_matter(db, user, matter_id)
    materials = store.list_materials(db, matter_id)
    runs = store.list_runs(db, matter_id)
    if fmt == "docx":
        data = _build_docx(matter, materials, runs)
        return Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="matter-{matter["id"]}.docx"'},
        )
    md = run_mod.render_markdown(matter, materials, runs)
    return Response(
        content=md,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="matter-{matter["id"]}.md"'},
    )


@router.get("/skills", include_in_schema=False, name="page_skills",
            dependencies=[Depends(require_scope("content:read"))])
def skills_page(request: Request, user: User = Depends(get_current_user),
                db: DbConn = Depends(get_db)):
    return _templates.TemplateResponse(request, "skills.html",
                                       {"skills": store.list_skills(db, user.sub)})


@router.post("/skills", include_in_schema=False,
             dependencies=[Depends(require_scope("content:write"))])
def skills_create(name: str = Form(""), description: str = Form(""),
                  kind: str = Form("review_table"),
                  prompt: str = Form(""), shared: str = Form(""),
                  user: User = Depends(get_current_user),
                  db: DbConn = Depends(get_db)):
    if not (name or "").strip():
        return RedirectResponse("/skills?err=name", status_code=303)
    store.create_skill(db, user.sub, name=name, description=(description or None),
                       kind=kind or "review_table", prompt=prompt or "",
                       shared=shared in {"1", "true", "on"})
    return RedirectResponse("/skills", status_code=303)


@router.post("/skills/{skill_id}/delete", include_in_schema=False,
             dependencies=[Depends(require_scope("content:write"))])
def skills_delete(skill_id: str, user: User = Depends(get_current_user),
                  db: DbConn = Depends(get_db)):
    store.delete_skill(db, skill_id, user.sub)
    return RedirectResponse("/skills", status_code=303)


def _build_docx(matter: dict[str, Any], materials: list[dict[str, Any]],
                runs: list[dict[str, Any]]) -> bytes:
    """把事项与最近一次运行导出为 Word（.docx）。"""
    from docx import Document

    doc = Document()
    doc.add_heading(matter["title"], level=0)
    doc.add_paragraph(f"事项 ID：{matter['id']}　状态：{matter.get('status')}")
    if matter.get("cause"):
        doc.add_paragraph(f"案由：{matter['cause']}")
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
        if run["kind"] == "review_table":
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
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ── JSON API ───────────────────────────────────────────────────────────────


class MatterIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    cause: str | None = Field(default=None, max_length=120)


class RunIn(BaseModel):
    kind: str = "review_table"
    query: str | None = None
    questions: list[str] | None = None
    material_ids: list[str] | None = None
    skill_id: str | None = None


class VerifyIn(BaseModel):
    text: str = ""


class SkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = None
    kind: str = "review_table"
    prompt: str = ""
    shared: bool = False


class SkillPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    kind: str | None = None
    prompt: str | None = None
    shared: bool | None = None


@api_router.get("/matters", dependencies=[Depends(require_scope("content:read"))])
def api_list_matters(user: User = Depends(get_current_user), db: DbConn = Depends(get_db)):
    return {"matters": store.list_matters(db, user.sub)}


@api_router.post("/matters", dependencies=[Depends(require_scope("content:write"))])
def api_create_matter(body: MatterIn, user: User = Depends(get_current_user),
                      db: DbConn = Depends(get_db)):
    return store.create_matter(db, user.sub, body.title, body.cause)


@api_router.get("/matters/{matter_id}", dependencies=[Depends(require_scope("content:read"))])
def api_get_matter(matter_id: str, user: User = Depends(get_current_user),
                   db: DbConn = Depends(get_db)):
    matter = _own_matter(db, user, matter_id)
    return {
        **matter,
        "materials": store.list_materials(db, matter_id),
        "runs": store.list_runs(db, matter_id),
    }


@api_router.post("/matters/{matter_id}/materials",
                 dependencies=[Depends(require_scope("content:write"))])
async def api_upload_material(matter_id: str, file: UploadFile = File(...),
                              user: User = Depends(get_current_user),
                              db: DbConn = Depends(get_db)):
    _own_matter(db, user, matter_id)
    data = await file.read()
    return _save_upload(db, matter_id, file.filename or "未命名材料", file.content_type, data)


@api_router.post("/matters/{matter_id}/runs",
                 dependencies=[Depends(require_scope("content:write"))])
def api_run(matter_id: str, body: RunIn, user: User = Depends(get_current_user),
            db: DbConn = Depends(get_db)):
    matter = _own_matter(db, user, matter_id)
    try:
        return run_mod.execute_run(
            db, matter, kind=body.kind, query=body.query, questions=body.questions,
            material_ids=body.material_ids, skill_id=body.skill_id,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@api_router.post("/citations/verify", dependencies=[Depends(require_scope("content:read"))])
def api_verify(body: VerifyIn):
    return authority.verify_citations(body.text)


@api_router.get("/skills", dependencies=[Depends(require_scope("content:read"))])
def api_list_skills(user: User = Depends(get_current_user), db: DbConn = Depends(get_db)):
    return {"skills": store.list_skills(db, user.sub)}


@api_router.post("/skills", dependencies=[Depends(require_scope("content:write"))])
def api_create_skill(body: SkillIn, user: User = Depends(get_current_user),
                     db: DbConn = Depends(get_db)):
    return store.create_skill(db, user.sub, name=body.name, description=body.description,
                              kind=body.kind, prompt=body.prompt, shared=body.shared)


@api_router.patch("/skills/{skill_id}",
                  dependencies=[Depends(require_scope("content:write"))])
def api_patch_skill(skill_id: str, body: SkillPatch,
                    user: User = Depends(get_current_user), db: DbConn = Depends(get_db)):
    updated = store.update_skill(db, skill_id, user.sub, name=body.name,
                                 description=body.description, kind=body.kind,
                                 prompt=body.prompt, shared=body.shared)
    if updated is None:
        raise HTTPException(status_code=404, detail="技能不存在")
    return updated


@api_router.delete("/skills/{skill_id}",
                   dependencies=[Depends(require_scope("content:write"))])
def api_delete_skill(skill_id: str, user: User = Depends(get_current_user),
                     db: DbConn = Depends(get_db)):
    if not store.delete_skill(db, skill_id, user.sub):
        raise HTTPException(status_code=404, detail="技能不存在")
    return {"deleted": True}