"""法律域扩展包测试：行业包 / 合规模块 / 模板库 / 批量审查 / 交付包 / Word 修订稿。

Hermetic：不访问网络；LLM 与法规库用假件。
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile

from docx import Document

from src.workspace import deliverable, packs, revisions, store
from src.workspace import run as run_mod


def _fake_verify(text: str):
    return {
        "citations": [{
            "citation": "《中华人民共和国民法典》第五百七十七条", "kind": "statute",
            "verdict": "ok", "status": "有效", "note": "现行有效",
            "as_of": "2026-12-25",
        }],
        "summary": {"total": 1, "ok": 1, "warn": 0, "fail": 0, "unverified": 0},
        "as_of": "2026-12-25",
    }


def _fail_verify(text: str):
    return {
        "citations": [{
            "citation": "《中华人民共和国合同法》第一百零七条", "kind": "statute",
            "verdict": "fail", "status": "已废止", "note": "已被民法典替代",
            "as_of": "2026-12-25",
            "provenance": {"source": "laws", "stable_id": "law-contract-old"},
        }],
        "summary": {"total": 1, "ok": 0, "warn": 0, "fail": 1, "unverified": 0},
        "as_of": "2026-12-25",
    }


# ── 行业包 / 合规模块 / 模板库 ───────────────────────────────────────────────


def test_packs_templates_and_compliance_data_shape():
    pack_keys = [p["key"] for p in packs.INDUSTRY_PACKS]
    assert len(pack_keys) == len(set(pack_keys)) >= 5
    for p in packs.INDUSTRY_PACKS:
        assert p["name"] and p["description"] and p["causes"] and p["questions"]
        assert len(p["skills"]) >= 2
        for s in p["skills"]:
            assert s["name"] and s["prompt"] and s["kind"] in ("review_table", "research", "verify")

    tpl_keys = [t["key"] for t in packs.SKILL_TEMPLATES]
    assert len(tpl_keys) == len(set(tpl_keys)) >= 5
    for t in packs.SKILL_TEMPLATES:
        assert t["name"] and t["prompt"]

    mod_keys = [m["key"] for m in packs.COMPLIANCE_MODULES]
    assert len(mod_keys) == len(set(mod_keys)) >= 5
    for m in packs.COMPLIANCE_MODULES:
        assert m["items"]
        for it in m["items"]:
            assert it["title"] and it["requirement"] and it["basis"]


def test_pack_install_idempotent_and_matter_creation(seeded_db):
    db = seeded_db
    pack = packs.get_pack("construction")
    assert pack is not None

    res = packs.install_pack(db, "alice", "construction")
    assert len(res["installed"]) == len(pack["skills"]) and res["skipped"] == []
    again = packs.install_pack(db, "alice", "construction")
    assert again["installed"] == [] and len(again["skipped"]) == len(pack["skills"])
    names = {s["name"] for s in store.list_skills(db, "alice")}
    assert "施工合同审查" in names
    assert packs.install_pack(db, "alice", "nope") is None

    tpl = packs.install_skill_template(db, "alice", "contract_risk")
    assert len(tpl["installed"]) == 1
    assert packs.install_skill_template(db, "alice", "contract_risk")["installed"] == []
    assert packs.install_skill_template(db, "alice", "nope") is None

    m = packs.create_pack_matter(db, "alice", "ecommerce", "   ")
    assert m["cause"] == "网络购物合同纠纷" and "电商零售" in m["title"]
    m2 = packs.create_pack_matter(db, "alice", "ecommerce", "我的电商案子")
    assert m2["title"] == "我的电商案子"
    assert packs.create_pack_matter(db, "alice", "nope") is None


def test_compliance_matter_preinstalls_checklist_skill(seeded_db):
    db = seeded_db
    res = packs.create_compliance_matter(db, "alice", "labor")
    assert res is not None
    assert res["matter"]["cause"] == "合规自查·劳动用工"
    skill = res["skill"]
    assert skill["name"] == "合规自查·劳动用工" and skill["kind"] == "review_table"
    assert "书面劳动合同" in skill["prompt"]
    assert "《中华人民共和国劳动合同法》第十条" in skill["prompt"]
    assert skill["owner"] == "alice"
    assert packs.create_compliance_matter(db, "alice", "nope") is None
    titled = packs.create_compliance_matter(db, "alice", "data", "数据合规自查")
    assert titled["matter"]["title"] == "数据合规自查"


# ── 批量审查 ────────────────────────────────────────────────────────────────


def test_batch_review_run_and_csv(seeded_db):
    db = seeded_db
    m = store.create_matter(db, "alice", "批量纠纷")
    for i in range(3):
        store.add_material(db, m["id"], filename=f"case{i}.txt", content_type="text/plain",
                           size_bytes=4, sha256=str(i), text=f"案件{i}材料", text_status="extracted")
    run = run_mod.execute_run(db, m, kind="batch_review", questions=["核心结论", "法律依据"],
                              complete_fn=lambda p: "结论：应支付货款。", verify_fn=_fake_verify)
    assert run["kind"] == "batch_review"
    assert run["result"]["batch"] is True
    assert run["result"]["truncated"] is False
    assert len(run["result"]["rows"]) == 3
    assert all(c["status"] == "ok" for r in run["result"]["rows"] for c in r["cells"])
    assert len(run["citations"]) == 1  # 相同引证去重

    runs = store.list_runs(db, m["id"])
    csv_text, target = run_mod.render_batch_csv(runs)
    assert target["id"] == run["id"]
    lines = [ln for ln in csv_text.splitlines() if ln.strip()]
    assert lines[0].startswith("材料,问题,结论,状态,引证核验")
    assert len(lines) == 1 + 3 * 2
    assert "case0.txt" in lines[1] and "核心结论" in lines[1]


def test_batch_review_caps_cells_at_120(seeded_db):
    db = seeded_db
    m = store.create_matter(db, "alice", "大批量")
    for i in range(30):  # 30 份 × 5 问 = 150 > MAX_BATCH_CELLS(120)
        store.add_material(db, m["id"], filename=f"c{i}.txt", content_type="text/plain",
                           size_bytes=1, sha256=str(i), text="内容", text_status="extracted")
    run = run_mod.execute_run(db, m, kind="batch_review", questions=["a", "b", "c", "d", "e"],
                              complete_fn=lambda p: "答", verify_fn=_fake_verify)
    assert run["result"]["truncated"] is True
    assert len(run["result"]["rows"]) == run_mod.MAX_BATCH_CELLS // 5 == 24
    assert any(s["step"] == "截断" and "120" in s["detail"] for s in run["plan"])


def test_batch_csv_without_review_run_raises():
    try:
        run_mod.render_batch_csv([])
    except ValueError as err:
        assert "没有审查运行" in str(err)
    else:  # pragma: no cover
        raise AssertionError("expected ValueError")


# ── 摘要 / 加厚 Markdown ────────────────────────────────────────────────────


def test_summarize_and_thickened_markdown(seeded_db):
    db = seeded_db
    m = store.create_matter(db, "alice", "摘要事项", "买卖合同")
    mat = store.add_material(db, m["id"], filename="合同.txt", content_type="text/plain",
                             size_bytes=4, sha256="abcd1234", text="第一条 合同", text_status="extracted")
    run = run_mod.execute_run(db, m, kind="review_table", questions=["法律依据"],
                              complete_fn=lambda p: "依据《合同法》第一百零七条。", verify_fn=_fail_verify)
    runs = store.list_runs(db, m["id"])
    mats = store.list_materials(db, m["id"])
    stats = run_mod.summarize(mats, runs)
    assert stats["materials"] == 1 and stats["materials_extracted"] == 1
    assert stats["runs"] == 1 and stats["citations_total"] == 1 and stats["fail"] == 1
    assert stats["fail_items"][0]["citation"] == "《中华人民共和国合同法》第一百零七条"

    md = run_mod.render_markdown(m, mats, runs)
    assert "## 摘要" in md and "## 风险提示（引证核验）" in md
    assert "## 交付说明" in md and "已废止" in md
    assert "《中华人民共和国合同法》第一百零七条" in md
    assert run["kind"] == "review_table"


# ── Word 修订稿 ─────────────────────────────────────────────────────────────


def test_tracked_docx_has_insertions_and_comment(seeded_db):
    db = seeded_db
    m = store.create_matter(db, "alice", "修订事项")
    mat = store.add_material(db, m["id"], filename="合同.txt", content_type="text/plain",
                             size_bytes=10, sha256="abc", text="第一条 标的\n第二条 违约金 30%",
                             text_status="extracted")
    full = store.get_material(db, mat["id"], m["id"])
    run_mod.execute_run(db, m, kind="review_table", questions=["核心结论", "风险等级"],
                        complete_fn=lambda p: "建议将违约金调整为不超过 20%。", verify_fn=_fake_verify)
    runs = store.list_runs(db, m["id"])
    run = revisions.pick_review_run(runs)
    assert run is not None
    assert revisions.pick_material([full], mat["id"])["id"] == mat["id"]

    data = revisions.build_tracked_docx(m, full, run)
    assert data[:2] == b"PK"
    zf = zipfile.ZipFile(io.BytesIO(data))
    xml = zf.read("word/document.xml").decode("utf-8")
    assert "w:ins" in xml and revisions.REVISION_AUTHOR in xml
    assert "【修订·核心结论】" in xml
    assert "建议将违约金调整为不超过 20%。" in xml
    assert "第二条 违约金 30%" in xml
    assert "word/comments.xml" in zf.namelist()
    comments = zf.read("word/comments.xml").decode("utf-8")
    assert "【核心结论】" in comments
    reopened = Document(io.BytesIO(data))
    assert len(list(reopened.comments)) == 1

    # 无文本材料（text_status unavailable）也要能出稿并如实说明
    mat2 = store.add_material(db, m["id"], filename="scan.pdf", content_type="application/pdf",
                              size_bytes=3, sha256="def", text=None, text_status="unavailable")
    full2 = store.get_material(db, mat2["id"], m["id"])
    data2 = revisions.build_tracked_docx(m, full2, None)
    xml2 = zipfile.ZipFile(io.BytesIO(data2)).read("word/document.xml").decode("utf-8")
    assert "审查运行" in xml2 and "unavailable" in xml2
    assert "w:ins" not in xml2


# ── 交付包 zip ──────────────────────────────────────────────────────────────


def test_delivery_zip_contents_manifest_and_hashes(seeded_db):
    db = seeded_db
    m = store.create_matter(db, "alice", "交付事项", "买卖合同")
    mat = store.add_material(db, m["id"], filename="合同.txt", content_type="text/plain",
                             size_bytes=10, sha256="abc", text="第一条 标的\n第二条 违约金",
                             text_status="extracted")
    full = store.get_material(db, mat["id"], m["id"])
    run_mod.execute_run(db, m, kind="review_table", questions=["法律依据"],
                        complete_fn=lambda p: "依据《合同法》第一百零七条。", verify_fn=_fail_verify)
    runs = store.list_runs(db, m["id"])

    data = deliverable.build_delivery_zip(m, [full], runs, generated_at="2026-12-25T12:00:00Z")
    zf = zipfile.ZipFile(io.BytesIO(data))
    names = set(zf.namelist())
    assert {"审查报告.md", "审查报告.docx", "引证清单.csv", "修订稿.docx",
            "批量审查.csv", "manifest.json"} <= names

    manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
    assert manifest["matter_id"] == m["id"] and manifest["generated_at"] == "2026-12-25T12:00:00Z"
    assert manifest["summary"]["fail"] == 1 and manifest["summary"]["citations_total"] == 1
    by_name = {f["name"]: f for f in manifest["files"]}
    for name, meta in by_name.items():
        blob = zf.read(name)
        assert meta["size"] == len(blob)
        assert meta["sha256"] == hashlib.sha256(blob).hexdigest()

    md = zf.read("审查报告.md").decode("utf-8")
    assert "## 摘要" in md and "## 风险提示（引证核验）" in md
    csv_text = zf.read("引证清单.csv").decode("utf-8-sig")
    assert csv_text.splitlines()[0].startswith("引证,类型,判定")
    assert "已废止" in csv_text
    docx = Document(io.BytesIO(zf.read("审查报告.docx")))
    assert docx.paragraphs  # 能被 python-docx 重新打开
    rev_xml = zipfile.ZipFile(io.BytesIO(zf.read("修订稿.docx"))).read("word/document.xml").decode()
    assert "w:ins" in rev_xml
    batch_csv = zf.read("批量审查.csv").decode("utf-8-sig")
    assert "合同.txt" in batch_csv

    # 没有运行时：不生成 修订稿.docx / 批量审查.csv，其余仍在
    empty_zip = zipfile.ZipFile(io.BytesIO(deliverable.build_delivery_zip(m, [full], [])))
    assert "修订稿.docx" not in empty_zip.namelist()
    assert "批量审查.csv" not in empty_zip.namelist()
    assert {"审查报告.md", "审查报告.docx", "引证清单.csv", "manifest.json"} <= set(empty_zip.namelist())


# ── 页面 / API 贯通 ─────────────────────────────────────────────────────────


def _add_fake_review_run(db, matter_id, material_id, filename="合同.txt"):
    return store.add_run(
        db, matter_id, kind="review_table", query="法律依据", status="done",
        plan=[{"step": "逐材料逐问题审查", "status": "done", "detail": "全部完成"}],
        result={"questions": ["法律依据"], "truncated": False, "batch": False, "model": "fake",
                "citation_summary": {"total": 1, "ok": 1, "warn": 0, "fail": 0, "unverified": 0},
                "rows": [{"material_id": material_id, "filename": filename,
                          "cells": [{"question": "法律依据", "answer": "依据《民法典》第五百七十七条。",
                                     "status": "ok", "citations": [{"citation": "《中华人民共和国民法典》第五百七十七条",
                                                                    "verdict": "ok"}]}]}]},
        citations=[{"citation": "《中华人民共和国民法典》第五百七十七条", "kind": "statute",
                    "verdict": "ok", "status": "有效", "note": "现行有效", "as_of": "2026-12-25",
                    "provenance": {"source": "laws", "stable_id": "civil-code"}}],
    )


def test_extras_pages_api_and_exports(app_client, seeded_db, monkeypatch):
    from src.workspace import authority

    monkeypatch.setattr(authority, "law_db_dsn", lambda: None)

    # 行业包页面 + 安装 + API
    r = app_client.get("/packs")
    assert r.status_code == 200 and "建筑工程施工" in r.text and "垂直行业包" in r.text
    r = app_client.get("/packs/construction")
    assert r.status_code == 200 and "施工合同审查" in r.text
    assert app_client.get("/packs/nope").status_code == 404

    r = app_client.post("/packs/construction/install", follow_redirects=False)
    assert r.status_code == 303 and "/skills?installed=3&skipped=0" in r.headers["location"]
    r = app_client.get(r.headers["location"])
    assert r.status_code == 200 and "已启用 3 个技能" in r.text and "技能模板库" in r.text

    # 合规页面 + 生成自查事项（带 skill 预选）
    r = app_client.get("/compliance")
    assert r.status_code == 200 and "劳动用工" in r.text and "企业合规自查" in r.text
    r = app_client.get("/compliance/labor")
    assert r.status_code == 200 and "书面劳动合同" in r.text and "劳动合同法》第十条" in r.text
    assert app_client.get("/compliance/nope").status_code == 404

    r = app_client.post("/compliance/labor/matters", data={"title": "劳动用工自查"},
                        follow_redirects=False)
    assert r.status_code == 303
    loc = r.headers["location"]
    assert loc.startswith("/workspace/mt_") and "?skill=sk_" in loc
    r = app_client.get(loc)
    assert r.status_code == 200
    assert "劳动用工自查" in r.text and "合规自查·劳动用工" in r.text
    assert "selected" in r.text
    matter_id = loc.split("/workspace/")[1].split("?")[0]

    # 模板库启用 + 编辑技能
    r = app_client.post("/skills/from-template", data={"template_key": "contract_risk"},
                        follow_redirects=False)
    assert r.status_code == 303 and "installed=1" in r.headers["location"]
    skill = next(s for s in store.list_skills(seeded_db, "test-user") if s["name"] == "合同风险审查")
    r = app_client.post(f"/skills/{skill['id']}/edit",
                        data={"name": "合同风险审查v2", "description": "d2", "kind": "review_table",
                              "prompt": "新要求", "shared": "1"}, follow_redirects=False)
    assert r.status_code == 303
    updated = store.get_skill(seeded_db, skill["id"])
    assert updated["name"] == "合同风险审查v2" and updated["prompt"] == "新要求" and updated["shared"] is True
    r = app_client.get("/skills")
    assert r.status_code == 200 and "合同风险审查v2" in r.text

    # API 列表
    assert len(app_client.get("/api/workspace/packs").json()["packs"]) == len(packs.INDUSTRY_PACKS)
    assert len(app_client.get("/api/workspace/compliance").json()["modules"]) == len(packs.COMPLIANCE_MODULES)
    assert len(app_client.get("/api/workspace/skill-templates").json()["templates"]) == len(packs.SKILL_TEMPLATES)

    # 多文件上传页面表单
    r = app_client.post(
        f"/workspace/{matter_id}/materials",
        files=[("files", ("a.txt", "甲方材料".encode(), "text/plain")),
               ("files", ("b.txt", "乙方材料".encode(), "text/plain"))],
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text
    mats = store.list_materials(seeded_db, matter_id)
    assert {m["filename"] for m in mats} == {"a.txt", "b.txt"}

    # 无审查运行时：docx-rev / csv 404；zip / docx / md 200
    assert app_client.get(f"/workspace/{matter_id}/export?fmt=docx-rev").status_code == 404
    assert app_client.get(f"/workspace/{matter_id}/export?fmt=csv").status_code == 404
    assert app_client.get(f"/workspace/{matter_id}/export?fmt=zip").status_code == 200
    assert app_client.get(f"/workspace/{matter_id}/export?fmt=unknown").status_code == 400

    # 加一次审查运行后：页面按钮出现、修订稿 / csv / zip / docx 均可导出
    first = mats[0]
    _add_fake_review_run(seeded_db, matter_id, first["id"], first["filename"])
    r = app_client.get(f"/workspace/{matter_id}")
    assert r.status_code == 200 and "批量审查" in r.text and "导出交付包" in r.text
    assert "导出 Word 修订版" in r.text

    r = app_client.get(f"/workspace/{matter_id}/export?fmt=docx-rev")
    assert r.status_code == 200 and r.content[:2] == b"PK"
    assert "revisions.docx" in r.headers.get("content-disposition", "")
    rev_xml = zipfile.ZipFile(io.BytesIO(r.content)).read("word/document.xml").decode("utf-8")
    assert "w:ins" in rev_xml

    r = app_client.get(f"/workspace/{matter_id}/export?fmt=csv")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert r.content.startswith("\ufeff".encode("utf-8")) or r.content[:3] == b"\xef\xbb\xbf"
    assert "材料,问题,结论" in r.content.decode("utf-8-sig")

    r = app_client.get(f"/workspace/{matter_id}/export?fmt=zip")
    assert r.status_code == 200 and r.content[:2] == b"PK"
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    assert {"审查报告.md", "审查报告.docx", "引证清单.csv", "修订稿.docx",
            "批量审查.csv", "manifest.json"} <= set(zf.namelist())

    r = app_client.get(f"/workspace/{matter_id}/export?fmt=docx")
    assert r.status_code == 200 and r.content[:2] == b"PK"
    r = app_client.get(f"/workspace/{matter_id}/export?fmt=md")
    assert r.status_code == 200 and "## 摘要" in r.text

    # API 安装行业包 & 生成行业事项
    r = app_client.post("/api/workspace/packs/ecommerce/install")
    assert r.status_code == 200 and len(r.json()["installed"]) == 3
    r = app_client.post("/api/workspace/packs/ecommerce/matters")
    assert r.status_code == 200 and r.json()["cause"] == "网络购物合同纠纷"
    r = app_client.post("/api/workspace/compliance/data/matters")
    assert r.status_code == 200
    assert r.json()["skill"]["name"] == "合规自查·个人信息与数据合规"
    assert app_client.post("/api/workspace/packs/nope/install").status_code == 404