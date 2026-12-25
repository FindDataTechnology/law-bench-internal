"""良律工作台（src/workspace + /workspace 页面 + /api/workspace）测试。

Hermetic：不访问网络；LLM 与法规库都用假件（``complete_fn`` / 假连接 / 环境变量）。
"""

from __future__ import annotations

import io

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from src.workspace import authority, extract, store
from src.workspace import run as run_mod


# ── fixtures / fakes ───────────────────────────────────────────────────────


class _Cur:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class FakeLawConn:
    """只实现 authority 用到的两条查询：laws 标题定位 / guide_cases 案号。"""

    def __init__(self, laws=None, guide=None):
        self.laws = laws or {}
        self.guide = guide or {}
        self.closed = False

    def execute(self, sql, params=()):
        if "FROM laws" in sql:
            needle = params[0]
            if "ILIKE" in sql:
                fuzzy = needle.strip("%")
                for title, row in self.laws.items():
                    if fuzzy in title:
                        return _Cur({**row, "title": title})
                return _Cur(None)
            return _Cur(self.laws.get(needle))
        if "FROM guide_cases" in sql:
            return _Cur(self.guide.get(params[0]))
        return _Cur(None)

    def close(self):
        self.closed = True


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


# ── store ──────────────────────────────────────────────────────────────────


def test_store_matter_material_run_skill_roundtrip(seeded_db):
    db = seeded_db
    m = store.create_matter(db, "alice", "  借款合同审查  ", "借款合同")
    assert m["title"] == "借款合同审查"
    assert m["status"] == "open"
    assert [x["id"] for x in store.list_matters(db, "alice")] == [m["id"]]
    assert store.list_matters(db, "bob") == []
    assert store.get_matter(db, m["id"], "bob") is None

    mat = store.add_material(db, m["id"], filename="a.txt", content_type="text/plain",
                             size_bytes=5, sha256="abc", text="hello", text_status="extracted")
    mats = store.list_materials(db, m["id"])
    assert [x["id"] for x in mats] == [mat["id"]]
    full = store.get_material(db, mat["id"], m["id"])
    assert full["text"] == "hello"

    run = store.add_run(db, m["id"], kind="verify", query="《民法典》第五百七十七条",
                        status="done", plan=[{"step": "x", "status": "done", "detail": "1"}],
                        result={"ok": True}, citations=[{"citation": "c", "verdict": "ok"}])
    assert run["citations"][0]["citation"] == "c"
    assert run["result"] == {"ok": True}
    assert [r["id"] for r in store.list_runs(db, m["id"])] == [run["id"]]
    assert store.get_run(db, run["id"])["kind"] == "verify"

    sk = store.create_skill(db, "alice", name="违约审查", description="d", kind="review_table",
                            prompt="检查违约责任", shared=True)
    assert [s["id"] for s in store.list_skills(db, "alice")] == [sk["id"]]
    assert [s["id"] for s in store.list_skills(db, "bob")] == [sk["id"]]  # shared 可见
    upd = store.update_skill(db, sk["id"], "alice", name="违约审查v2", shared=False)
    assert upd["name"] == "违约审查v2" and upd["shared"] is False
    assert store.update_skill(db, sk["id"], "bob", name="hack") is None
    assert store.delete_skill(db, sk["id"], "bob") is False
    assert store.delete_skill(db, sk["id"], "alice") is True
    assert store.list_skills(db, "bob") == []

    assert store.update_matter(db, m["id"], "alice", status="archived")["status"] == "archived"
    assert store.delete_material(db, mat["id"], m["id"]) is True
    assert store.delete_matter(db, m["id"], "alice") is True
    assert store.get_matter(db, m["id"], "alice") is None
    assert store.list_runs(db, m["id"]) == []  # CASCADE


# ── extract ────────────────────────────────────────────────────────────────


def test_extract_text_plain_and_html():
    text, status = extract.extract_text("a.txt", "text/plain", "《民法典》第五百七十七条".encode())
    assert status == "extracted" and "第五百七十七条" in text

    text, status = extract.extract_text("a.html", "text/html", b"<p>hello <b>world</b></p>")
    assert status == "extracted" and "hello" in text and "<p>" not in text

    text, status = extract.extract_text("empty.txt", "text/plain", b"   ")
    assert text is None and status == "empty"

    text, status = extract.extract_text("a.png", "image/png", b"\x89PNG....")
    assert text is None and status == "unavailable"


def test_extract_text_docx_roundtrip():
    from docx import Document

    doc = Document()
    doc.add_paragraph("第一条 合同标的物为 A100 型号设备。")
    doc.add_paragraph("第二条 违约金为合同总额的 20%。")
    buf = io.BytesIO()
    doc.save(buf)
    text, status = extract.extract_text("contract.docx",
                                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                                        buf.getvalue())
    assert status == "extracted"
    assert "A100 型号设备" in text and "违约金" in text


def test_extract_text_caps_length():
    big = ("字" * (extract.MAX_TEXT_CHARS + 50)).encode()
    text, status = extract.extract_text("big.txt", "text/plain", big)
    assert status == "extracted"
    assert "已截断" in text


# ── authority verify ───────────────────────────────────────────────────────


def test_extract_citations_kinds_and_dedupe():
    text = ("依据《中华人民共和国民法典》第五百七十七条，参照《民法典》第 577 条；"
            "另见（2023）京01民终1234号。再次引用《中华人民共和国民法典》第五百七十七条。")
    cites = authority.extract_citations(text)
    statutes = [c for c in cites if c["kind"] == "statute"]
    cases = [c for c in cites if c["kind"] == "case"]
    assert any(c["title"] == "中华人民共和国民法典" and c["article"] == "五百七十七" for c in statutes)
    assert any(c["title"] == "民法典" and c["article"] == "577" for c in statutes)
    assert len(statutes) == 2  # 第三条重复的《民法典》去重
    assert cases[0]["case_no"] == "（2023）京01民终1234号"


def test_verify_citations_verdict_matrix():
    conn = FakeLawConn(
        laws={
            "中华人民共和国民法典": {"id": 1, "title": "中华人民共和国民法典", "status": "有效",
                               "publish": "2020-05-28", "expiry": None, "type": "法律",
                               "category": "法律", "content": "……第五百七十七条 当事人一方……"},
            "旧条例": {"id": 2, "title": "旧条例", "status": "已废止", "publish": "1990-01-01",
                     "expiry": "2001-01-01", "type": "行政法规", "category": "行政法规",
                     "content": "第一条"},
            "修订法": {"id": 3, "title": "修订法", "status": "已修改", "publish": "2000-01-01",
                     "expiry": None, "type": "法律", "category": "法律", "content": "第一条"},
        },
        guide={
            "（2020）最高法民申1号": {"case_no": "（2020）最高法民申1号", "title": "t",
                                   "doc_type": "指导案例", "reference_status": "不再参照",
                                   "reference_note": "再审改判", "source": "x", "publish_at": None},
        },
    )
    text = ("《中华人民共和国民法典》第五百七十七条；《中华人民共和国民法典》第九百九十九条；"
            "《旧条例》第一条；《修订法》第一条；《不存在的法》第一条；"
            "（2020）最高法民申1号；（2021）京01民终9号。")
    out = authority.verify_citations(text, conn=conn)
    by = {c["citation"]: c for c in out["citations"]}

    assert by["《中华人民共和国民法典》第五百七十七条"]["verdict"] == "ok"
    assert by["《中华人民共和国民法典》第九百九十九条"]["verdict"] == "warn"  # 条号未命中
    assert by["《旧条例》第一条"]["verdict"] == "fail"
    assert by["《修订法》第一条"]["verdict"] == "warn"
    assert by["《不存在的法》第一条"]["verdict"] == "unverified"
    assert by["（2020）最高法民申1号"]["verdict"] == "fail"
    assert by["（2021）京01民终9号"]["verdict"] == "unverified"
    assert out["summary"]["fail"] == 2
    assert out["as_of"]
    assert out["source"] == "laws+guide_cases"


def test_verify_citations_unavailable_is_honest(monkeypatch):
    monkeypatch.setattr(authority, "law_db_dsn", lambda: None)
    out = authority.verify_citations("《中华人民共和国民法典》第五百七十七条")
    assert out["summary"]["unavailable"] is True
    assert out["summary"]["unverified"] == 1
    assert out["citations"][0]["verdict"] == "unverified"


def test_verify_citations_no_citations_returns_empty():
    out = authority.verify_citations("这段话没有引用任何法条。", conn=FakeLawConn())
    assert out["citations"] == []
    assert out["summary"]["total"] == 0


# ── execute_run ────────────────────────────────────────────────────────────


def _mk_matter(db, owner="alice"):
    m = store.create_matter(db, owner, "测试事项")
    store.add_material(db, m["id"], filename="合同.txt", content_type="text/plain",
                       size_bytes=10, sha256="h", text="第一条 违约金为合同总额的20%。",
                       text_status="extracted")
    return m


def test_execute_run_review_table_with_fake_llm(seeded_db):
    db = seeded_db
    m = _mk_matter(db)
    run = run_mod.execute_run(
        db, m, kind="review_table", questions=["核心结论", "法律依据"],
        complete_fn=lambda prompt: "结论：违约金条款有效，但比例偏高。依据《中华人民共和国民法典》第五百七十七条。",
        verify_fn=_fake_verify,
    )
    assert run["status"] == "done"
    assert run["result"]["questions"] == ["核心结论", "法律依据"]
    row = run["result"]["rows"][0]
    assert row["filename"] == "合同.txt"
    assert [c["question"] for c in row["cells"]] == ["核心结论", "法律依据"]
    assert all(c["status"] == "ok" for c in row["cells"])
    assert len(run["citations"]) == 1  # 去重后只留一条
    assert any(s["step"] == "引证核验" for s in run["plan"])


def test_execute_run_review_table_llm_failure_is_unavailable(seeded_db):
    db = seeded_db
    m = _mk_matter(db)

    def _boom(prompt):
        raise RuntimeError("no llm configured")

    run = run_mod.execute_run(db, m, kind="review_table", questions=["核心结论"],
                              complete_fn=_boom, verify_fn=_fake_verify)
    cell = run["result"]["rows"][0]["cells"][0]
    assert cell["status"] == "unavailable"
    assert "no llm configured" in cell["error"]
    assert run["status"] == "failed"


def test_execute_run_review_table_unavailable_material(seeded_db):
    db = seeded_db
    m = store.create_matter(db, "alice", "空文档")
    store.add_material(db, m["id"], filename="scan.pdf", content_type="application/pdf",
                       size_bytes=3, sha256="h", text=None, text_status="unavailable")
    run = run_mod.execute_run(db, m, kind="review_table", questions=["核心结论"],
                              complete_fn=lambda p: "x", verify_fn=_fake_verify)
    cell = run["result"]["rows"][0]["cells"][0]
    assert cell["status"] == "unavailable"
    assert "文本未抽取" in cell["error"]


def test_execute_run_research_without_law_api(seeded_db, monkeypatch):
    db = seeded_db
    from src.law_api import client as law_client

    monkeypatch.setattr(law_client, "enabled", lambda: False)
    m = store.create_matter(db, "alice", "研究")
    seen = {}

    def _complete(prompt):
        seen["prompt"] = prompt
        return "结论：违约金过高可请求调整。依据《中华人民共和国民法典》第五百七十七条。"

    run = run_mod.execute_run(db, m, kind="research", query="违约金过高怎么办",
                              complete_fn=_complete, verify_fn=_fake_verify)
    assert run["status"] == "done"
    assert run["result"]["answer"].startswith("结论：违约金过高")
    assert run["result"]["query"] == "违约金过高怎么办"
    assert run["result"]["hits"] == []
    assert "问题：违约金过高怎么办" in seen["prompt"]
    steps = {s["step"]: s["status"] for s in run["plan"]}
    assert steps["法规检索"] == "degraded"
    assert steps["综合回答"] == "done"
    assert len(run["citations"]) == 1


def test_execute_run_verify_kind(seeded_db):
    db = seeded_db
    m = store.create_matter(db, "alice", "核验")
    run = run_mod.execute_run(db, m, kind="verify",
                              query="《中华人民共和国民法典》第五百七十七条",
                              verify_fn=_fake_verify)
    assert run["kind"] == "verify"
    assert run["result"]["verification"]["summary"]["ok"] == 1
    assert run["citations"][0]["verdict"] == "ok"


def test_execute_run_review_caps_cells(seeded_db):
    db = seeded_db
    m = store.create_matter(db, "alice", "大表")
    for i in range(5):  # 5 份 × 3 问 = 15 > MAX_REVIEW_CELLS(12) → 应截断
        store.add_material(db, m["id"], filename=f"f{i}.txt", content_type="text/plain",
                           size_bytes=1, sha256=str(i), text="内容", text_status="extracted")
    run = run_mod.execute_run(db, m, kind="review_table", questions=["a", "b", "c"],
                              complete_fn=lambda p: "答", verify_fn=_fake_verify)
    assert run["result"]["truncated"] is True
    assert len(run["result"]["rows"]) == 4
    assert len(run["result"]["rows"]) * 3 == run_mod.MAX_REVIEW_CELLS
    assert any(s["step"] == "截断" for s in run["plan"])


# ── web pages + JSON API ──────────────────────────────────────────────────


def test_workspace_pages_and_api_flow(app_client: TestClient, seeded_db, monkeypatch):
    monkeypatch.setattr(authority, "law_db_dsn", lambda: None)

    r = app_client.get("/workspace")
    assert r.status_code == 200 and "事项工作台" in r.text

    # 页面表单新建事项 → 303 → 详情页
    r = app_client.post("/workspace/matters", data={"title": "买卖合同纠纷", "cause": "买卖合同"},
                        follow_redirects=False)
    assert r.status_code == 303
    detail_url = r.headers["location"]
    assert detail_url.startswith("/workspace/")
    r = app_client.get(detail_url)
    assert r.status_code == 200 and "买卖合同纠纷" in r.text

    # JSON API 建事项 + 上传材料 + 详情
    m = app_client.post("/api/workspace/matters", json={"title": "API 事项"}).json()
    assert m["title"] == "API 事项"
    r = app_client.post(
        f"/api/workspace/matters/{m['id']}/materials",
        files={"file": ("合同.txt", "第一条 违约金为合同总额的 20%。".encode(), "text/plain")},
    )
    assert r.status_code == 200, r.text
    mat = r.json()
    assert mat["text_status"] == "extracted" and mat["text_len"] > 0

    got = app_client.get(f"/api/workspace/matters/{m['id']}").json()
    assert [x["id"] for x in got["materials"]] == [mat["id"]]
    assert got["runs"] == []

    # 引证核验 run（无 LAW_DB_URL → 如实 unverified）
    r = app_client.post(f"/api/workspace/matters/{m['id']}/runs",
                        json={"kind": "verify", "query": "《中华人民共和国民法典》第五百七十七条"})
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["status"] == "done"
    assert run["citations"][0]["verdict"] == "unverified"
    assert run["result"]["verification"]["summary"]["unavailable"] is True

    # 页面导出 md / docx
    r = app_client.get(f"/workspace/{m['id']}/export?fmt=md")
    assert r.status_code == 200 and "API 事项" in r.text
    r = app_client.get(f"/workspace/{m['id']}/export?fmt=docx")
    assert r.status_code == 200 and r.content[:2] == b"PK"

    # Skills API + 页面
    sk = app_client.post("/api/workspace/skills",
                         json={"name": "违约责任审查", "prompt": "检查违约责任是否对等", "shared": True}).json()
    assert sk["name"] == "违约责任审查"
    assert any(x["id"] == sk["id"] for x in app_client.get("/api/workspace/skills").json()["skills"])
    r = app_client.get("/skills")
    assert r.status_code == 200 and "违约责任审查" in r.text
    assert app_client.patch(f"/api/workspace/skills/{sk['id']}", json={"name": "改名"}).json()["name"] == "改名"
    assert app_client.delete(f"/api/workspace/skills/{sk['id']}").status_code == 200
    assert app_client.delete(f"/api/workspace/skills/{sk['id']}").status_code == 404


def test_workspace_tenant_isolation(app_client: TestClient, seeded_db):
    m = app_client.post("/api/workspace/matters", json={"title": "alice 的案子"}).json()
    assert app_client.get(f"/api/workspace/matters/{m['id']}").status_code == 200

    from src.web.auth.deps import User, get_current_user

    def _other(request: Request) -> User:
        u = User(sub="intruder", name="Intruder", scopes=["*"], channel="test")
        request.state.user = u
        return u

    app = app_client.app
    app.dependency_overrides[get_current_user] = _other
    try:
        r = app_client.get(f"/api/workspace/matters/{m['id']}")
        assert r.status_code == 404, r.text
        r = app_client.post(f"/api/workspace/matters/{m['id']}/runs",
                            json={"kind": "verify", "query": "x"})
        assert r.status_code == 404, r.text
    finally:
        app.dependency_overrides.pop(get_current_user, None)