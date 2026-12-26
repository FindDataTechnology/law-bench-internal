"""良律工作台（Matter Workspace）路由：HTML 页面 + JSON API。

页面面（登录后可见，``content:read``）：
- ``GET  /workspace``                    事项列表 + 新建
- ``POST /workspace/matters``            新建事项（表单）
- ``GET  /workspace/{id}``               事项工作台：材料 / 运行 / 审查表 / 引证核验
- ``POST /workspace/{id}/materials``     上传材料（multipart）
- ``POST /workspace/{id}/materials/{mid}/delete``
- ``POST /workspace/{id}/runs``          执行一次运行（kind=review_table|batch_review|research|verify）
- ``GET  /workspace/{id}/export``        导出（``?fmt=md|docx|zip|csv|docx-rev[&material_id=]``）
- ``GET  /skills`` + ``POST /skills`` + ``POST /skills/{id}/edit`` + ``POST /skills/from-template``
  + ``POST /skills/{id}/delete``  Skills Builder（模板库 / 编辑）
- ``GET  /packs`` + ``GET /packs/{key}`` + ``POST /packs/{key}/install|matters``  垂直行业包
- ``GET  /compliance`` + ``GET /compliance/{key}`` + ``POST /compliance/{key}/matters``  企业合规自查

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

from src.web.auth.deps import User, get_current_user, require_scope
from src.web.deps import DbConn, get_db
from src.web.templating import templates as _templates
from src.workspace import authority, deliverable, extract, packs, revisions
from src.workspace import run as run_mod
from src.workspace import store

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
def workspace_detail(request: Request, matter_id: str, skill: str = "",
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
        "has_review_run": any(r["kind"] in run_mod.REVIEW_KINDS for r in runs),
        "preselected_skill": skill,
        "default_questions": "\n".join(run_mod.REVIEW_TABLE_DEFAULT_QUESTIONS),
    })


@router.post("/workspace/{matter_id}/materials", include_in_schema=False,
             dependencies=[Depends(require_scope("content:write"))])
async def workspace_upload_material(
    matter_id: str,
    files: list[UploadFile] | None = File(None),
    file: UploadFile | None = File(None),
    user: User = Depends(get_current_user),
    db: DbConn = Depends(get_db),
):
    _own_matter(db, user, matter_id)
    uploads = [f for f in (files or []) if f is not None]
    if file is not None:
        uploads.append(file)
    if not uploads:
        raise HTTPException(status_code=400, detail="缺少上传文件")
    for up in uploads:
        data = await up.read()
        _save_upload(db, matter_id, up.filename or "未命名材料", up.content_type, data)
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
def workspace_export(matter_id: str, fmt: str = "md", material_id: str = "",
                     user: User = Depends(get_current_user),
                     db: DbConn = Depends(get_db)):
    matter = _own_matter(db, user, matter_id)
    materials = store.list_materials(db, matter_id)
    runs = store.list_runs(db, matter_id)
    docx_media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if fmt == "docx":
        data = _build_docx(matter, materials, runs)
        return Response(
            content=data,
            media_type=docx_media,
            headers={"Content-Disposition": f'attachment; filename="matter-{matter["id"]}.docx"'},
        )
    if fmt == "zip":
        full = [store.get_material(db, m["id"], matter_id) or m for m in materials]
        data = deliverable.build_delivery_zip(matter, full, runs)
        return Response(
            content=data,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="matter-{matter["id"]}-delivery.zip"'},
        )
    if fmt == "csv":
        try:
            csv_text, _ = run_mod.render_batch_csv(runs)
        except ValueError as err:
            raise HTTPException(status_code=404, detail=str(err)) from err
        return Response(
            content="\ufeff" + csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="matter-{matter["id"]}-review.csv"'},
        )
    if fmt == "docx-rev":
        run = revisions.pick_review_run(runs)
        if run is None:
            raise HTTPException(status_code=404, detail="没有审查运行（review_table / batch_review），无法生成修订稿")
        picked = revisions.pick_material(materials, (material_id or "").strip() or None)
        if picked is None:
            raise HTTPException(status_code=404, detail="事项没有材料，无法生成修订稿")
        full = store.get_material(db, picked["id"], matter_id) or picked
        data = revisions.build_tracked_docx(matter, full, run)
        return Response(
            content=data,
            media_type=docx_media,
            headers={"Content-Disposition": f'attachment; filename="matter-{matter["id"]}-revisions.docx"'},
        )
    if fmt != "md":
        raise HTTPException(status_code=400, detail=f"不支持的导出格式：{fmt}（可选 md|docx|zip|csv|docx-rev）")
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
    return _templates.TemplateResponse(request, "skills.html", {
        "skills": store.list_skills(db, user.sub),
        "skill_templates": packs.SKILL_TEMPLATES,
    })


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


@router.post("/skills/from-template", include_in_schema=False,
             dependencies=[Depends(require_scope("content:write"))])
def skills_from_template(template_key: str = Form(""),
                         user: User = Depends(get_current_user),
                         db: DbConn = Depends(get_db)):
    res = packs.install_skill_template(db, user.sub, (template_key or "").strip())
    if res is None:
        return RedirectResponse("/skills?err=template", status_code=303)
    n, k = len(res["installed"]), len(res["skipped"])
    return RedirectResponse(f"/skills?installed={n}&skipped={k}", status_code=303)


@router.post("/skills/{skill_id}/edit", include_in_schema=False,
             dependencies=[Depends(require_scope("content:write"))])
def skills_edit(skill_id: str, name: str = Form(""), description: str = Form(""),
                kind: str = Form("review_table"), prompt: str = Form(""),
                shared: str = Form(""), user: User = Depends(get_current_user),
                db: DbConn = Depends(get_db)):
    updated = store.update_skill(
        db, skill_id, user.sub,
        name=name.strip() or None, description=description or None,
        kind=kind or None, prompt=prompt,
        shared=shared in {"1", "true", "on"},
    )
    if updated is None:
        return RedirectResponse("/skills?err=forbidden", status_code=303)
    return RedirectResponse("/skills?updated=1", status_code=303)


@router.post("/skills/{skill_id}/delete", include_in_schema=False,
             dependencies=[Depends(require_scope("content:write"))])
def skills_delete(skill_id: str, user: User = Depends(get_current_user),
                  db: DbConn = Depends(get_db)):
    store.delete_skill(db, skill_id, user.sub)
    return RedirectResponse("/skills", status_code=303)


# ── 垂直行业包 & 企业合规自查（页面）──────────────────────────────────────────


@router.get("/packs", include_in_schema=False, name="page_packs",
            dependencies=[Depends(require_scope("content:read"))])
def packs_page(request: Request, user: User = Depends(get_current_user)):
    return _templates.TemplateResponse(request, "packs.html", {"packs": packs.INDUSTRY_PACKS})


@router.get("/packs/{pack_key}", include_in_schema=False, name="page_pack_detail",
            dependencies=[Depends(require_scope("content:read"))])
def pack_detail_page(request: Request, pack_key: str,
                     user: User = Depends(get_current_user)):
    pack = packs.get_pack(pack_key)
    if pack is None:
        raise HTTPException(status_code=404, detail="行业包不存在")
    return _templates.TemplateResponse(request, "pack_detail.html", {"pack": pack})


@router.post("/packs/{pack_key}/install", include_in_schema=False,
             dependencies=[Depends(require_scope("content:write"))])
def pack_install(pack_key: str, user: User = Depends(get_current_user),
                 db: DbConn = Depends(get_db)):
    res = packs.install_pack(db, user.sub, pack_key)
    if res is None:
        raise HTTPException(status_code=404, detail="行业包不存在")
    n, k = len(res["installed"]), len(res["skipped"])
    return RedirectResponse(f"/skills?installed={n}&skipped={k}", status_code=303)


@router.post("/packs/{pack_key}/matters", include_in_schema=False,
             dependencies=[Depends(require_scope("content:write"))])
def pack_create_matter(pack_key: str, title: str = Form(""),
                       user: User = Depends(get_current_user),
                       db: DbConn = Depends(get_db)):
    matter = packs.create_pack_matter(db, user.sub, pack_key, title)
    if matter is None:
        raise HTTPException(status_code=404, detail="行业包不存在")
    return RedirectResponse(f"/workspace/{matter['id']}", status_code=303)


@router.get("/compliance", include_in_schema=False, name="page_compliance",
            dependencies=[Depends(require_scope("content:read"))])
def compliance_page(request: Request, user: User = Depends(get_current_user)):
    return _templates.TemplateResponse(request, "compliance_list.html",
                                       {"modules": packs.COMPLIANCE_MODULES})


@router.get("/compliance/{module_key}", include_in_schema=False, name="page_compliance_detail",
            dependencies=[Depends(require_scope("content:read"))])
def compliance_detail_page(request: Request, module_key: str,
                           user: User = Depends(get_current_user)):
    mod = packs.get_compliance_module(module_key)
    if mod is None:
        raise HTTPException(status_code=404, detail="合规模块不存在")
    return _templates.TemplateResponse(request, "compliance_detail.html", {"module": mod})


@router.post("/compliance/{module_key}/matters", include_in_schema=False,
             dependencies=[Depends(require_scope("content:write"))])
def compliance_create_matter(module_key: str, title: str = Form(""),
                             user: User = Depends(get_current_user),
                             db: DbConn = Depends(get_db)):
    res = packs.create_compliance_matter(db, user.sub, module_key, title)
    if res is None:
        raise HTTPException(status_code=404, detail="合规模块不存在")
    return RedirectResponse(
        f"/workspace/{res['matter']['id']}?skill={res['skill']['id']}#run", status_code=303
    )


def _build_docx(matter: dict[str, Any], materials: list[dict[str, Any]],
                runs: list[dict[str, Any]]) -> bytes:
    """把事项与最近一次运行导出为加厚版 Word（.docx）；实现见 workspace.deliverable。"""
    return deliverable.build_report_docx(matter, materials, runs)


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


@api_router.get("/packs", dependencies=[Depends(require_scope("content:read"))])
def api_list_packs():
    return {"packs": packs.INDUSTRY_PACKS}


@api_router.get("/compliance", dependencies=[Depends(require_scope("content:read"))])
def api_list_compliance():
    return {"modules": packs.COMPLIANCE_MODULES}


@api_router.get("/skill-templates", dependencies=[Depends(require_scope("content:read"))])
def api_list_skill_templates():
    return {"templates": packs.SKILL_TEMPLATES}


@api_router.post("/skill-templates/{template_key}/install",
                 dependencies=[Depends(require_scope("content:write"))])
def api_install_skill_template(template_key: str, user: User = Depends(get_current_user),
                               db: DbConn = Depends(get_db)):
    res = packs.install_skill_template(db, user.sub, template_key)
    if res is None:
        raise HTTPException(status_code=404, detail="模板不存在")
    return res


@api_router.post("/packs/{pack_key}/install",
                 dependencies=[Depends(require_scope("content:write"))])
def api_install_pack(pack_key: str, user: User = Depends(get_current_user),
                     db: DbConn = Depends(get_db)):
    res = packs.install_pack(db, user.sub, pack_key)
    if res is None:
        raise HTTPException(status_code=404, detail="行业包不存在")
    return res


@api_router.post("/packs/{pack_key}/matters",
                 dependencies=[Depends(require_scope("content:write"))])
def api_pack_matter(pack_key: str, user: User = Depends(get_current_user),
                    db: DbConn = Depends(get_db)):
    matter = packs.create_pack_matter(db, user.sub, pack_key)
    if matter is None:
        raise HTTPException(status_code=404, detail="行业包不存在")
    return matter


@api_router.post("/compliance/{module_key}/matters",
                 dependencies=[Depends(require_scope("content:write"))])
def api_compliance_matter(module_key: str, user: User = Depends(get_current_user),
                          db: DbConn = Depends(get_db)):
    res = packs.create_compliance_matter(db, user.sub, module_key)
    if res is None:
        raise HTTPException(status_code=404, detail="合规模块不存在")
    return res
