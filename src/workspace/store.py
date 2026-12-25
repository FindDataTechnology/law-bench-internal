"""良律工作台（Matter Workspace）数据层：事项 / 材料 / 运行 / 技能。

四张表：

- ``ws_matters``   一个事项（案卷）：材料、运行记录与产物的容器；owner = Logto sub
- ``ws_materials`` 材料（上传文件）：内容寻址；抽得出文本就存 ``text``，
  抽不出如实标 ``text_status='unavailable'``（不编造）
- ``ws_runs``      一次 Agent 运行：``plan`` → ``result`` → ``citations`` 全程留痕
- ``ws_skills``    Skills Builder：可复用、可共享（``shared``）的审查/研究技能

DDL 幂等（``CREATE TABLE IF NOT EXISTS``），经 ``src.eval.store.ensure_schema``
在首次连接时执行（本仓无迁移框架，沿用 ``src/bench/workspace_store`` 的约定）。
所有函数接收一个 ``dict_row`` 的 psycopg 连接（``src.web.deps.DbConn``），
事务由调用方 ``commit``。
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

LEX_WORKSPACE_SCHEMA = """
CREATE TABLE IF NOT EXISTS ws_matters (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    cause       TEXT,
    status      TEXT NOT NULL DEFAULT 'open',
    owner       TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ws_matters_owner_idx
    ON ws_matters (owner, created_at DESC);

CREATE TABLE IF NOT EXISTS ws_materials (
    id           TEXT PRIMARY KEY,
    matter_id    TEXT NOT NULL REFERENCES ws_matters(id) ON DELETE CASCADE,
    filename     TEXT NOT NULL,
    content_type TEXT,
    size_bytes   INTEGER NOT NULL DEFAULT 0,
    sha256       TEXT NOT NULL,
    text         TEXT,
    text_status  TEXT NOT NULL DEFAULT 'unavailable',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ws_materials_matter_idx
    ON ws_materials (matter_id, created_at);

CREATE TABLE IF NOT EXISTS ws_runs (
    id          TEXT PRIMARY KEY,
    matter_id   TEXT NOT NULL REFERENCES ws_matters(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,
    query       TEXT,
    status      TEXT NOT NULL DEFAULT 'done',
    plan        JSONB NOT NULL DEFAULT '[]'::jsonb,
    result      JSONB NOT NULL DEFAULT '{}'::jsonb,
    citations   JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ws_runs_matter_idx
    ON ws_runs (matter_id, created_at DESC);

CREATE TABLE IF NOT EXISTS ws_skills (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    description TEXT,
    kind        TEXT NOT NULL DEFAULT 'review_table',
    prompt      TEXT NOT NULL DEFAULT '',
    shared      BOOLEAN NOT NULL DEFAULT FALSE,
    owner       TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ws_skills_owner_idx
    ON ws_skills (owner);
"""

MATTER_STATUSES = frozenset({"open", "archived"})
TEXT_STATUSES = frozenset({"extracted", "unavailable", "empty"})
RUN_KINDS = frozenset({"review_table", "batch_review", "research", "verify"})


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def ensure_schema(db: Any) -> None:
    """幂等建 ws_* 四表（``ensure_schema`` 启动链的一部分）。"""
    db.execute(LEX_WORKSPACE_SCHEMA)


def _iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, datetime) else value


def _matter(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title": row["title"],
        "cause": row.get("cause"),
        "status": row["status"],
        "owner": row["owner"],
        "created_at": _iso(row["created_at"]),
        "updated_at": _iso(row["updated_at"]),
        **({"material_count": row["material_count"]} if "material_count" in row else {}),
        **({"run_count": row["run_count"]} if "run_count" in row else {}),
    }


def _material(row: dict[str, Any], *, with_text: bool = False) -> dict[str, Any]:
    out = {
        "id": row["id"],
        "matter_id": row["matter_id"],
        "filename": row["filename"],
        "content_type": row.get("content_type"),
        "size_bytes": row["size_bytes"],
        "sha256": row["sha256"],
        "text_status": row["text_status"],
        "text_len": len(row.get("text") or ""),
        "created_at": _iso(row["created_at"]),
    }
    if with_text:
        out["text"] = row.get("text") or ""
    return out


def _run(row: dict[str, Any]) -> dict[str, Any]:
    def _as_obj(v: Any, fallback: Any) -> Any:
        if v is None:
            return fallback
        if isinstance(v, str):
            try:
                return json.loads(v)
            except ValueError:
                return fallback
        return v

    return {
        "id": row["id"],
        "matter_id": row["matter_id"],
        "kind": row["kind"],
        "query": row.get("query"),
        "status": row["status"],
        "plan": _as_obj(row.get("plan"), []),
        "result": _as_obj(row.get("result"), {}),
        "citations": _as_obj(row.get("citations"), []),
        "created_at": _iso(row["created_at"]),
        "finished_at": _iso(row.get("finished_at")),
    }


def _skill(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "description": row.get("description"),
        "kind": row["kind"],
        "prompt": row["prompt"],
        "shared": bool(row["shared"]),
        "owner": row["owner"],
        "created_at": _iso(row["created_at"]),
        "updated_at": _iso(row["updated_at"]),
    }


# ── matters ────────────────────────────────────────────────────────────────


def create_matter(db: Any, owner: str, title: str, cause: str | None = None) -> dict[str, Any]:
    mid = new_id("mt")
    row = db.execute(
        "INSERT INTO ws_matters (id, title, cause, owner) VALUES (%s, %s, %s, %s) "
        "RETURNING id, title, cause, status, owner, created_at, updated_at",
        (mid, title.strip(), (cause or "").strip() or None, owner),
    ).fetchone()
    db.commit()
    return _matter(row)


def list_matters(db: Any, owner: str) -> list[dict[str, Any]]:
    rows = db.execute(
        "SELECT m.id, m.title, m.cause, m.status, m.owner, m.created_at, m.updated_at, "
        "  (SELECT count(*) FROM ws_materials x WHERE x.matter_id = m.id) AS material_count, "
        "  (SELECT count(*) FROM ws_runs r WHERE r.matter_id = m.id) AS run_count "
        "FROM ws_matters m WHERE m.owner = %s ORDER BY m.created_at DESC LIMIT 200",
        (owner,),
    ).fetchall()
    return [_matter(r) for r in rows]


def get_matter(db: Any, matter_id: str, owner: str) -> dict[str, Any] | None:
    row = db.execute(
        "SELECT id, title, cause, status, owner, created_at, updated_at "
        "FROM ws_matters WHERE id = %s AND owner = %s",
        (matter_id, owner),
    ).fetchone()
    return _matter(row) if row else None


def update_matter(
    db: Any,
    matter_id: str,
    owner: str,
    *,
    title: str | None = None,
    status: str | None = None,
) -> dict[str, Any] | None:
    if status is not None and status not in MATTER_STATUSES:
        raise ValueError(f"unknown matter status: {status}")
    current = get_matter(db, matter_id, owner)
    if current is None:
        return None
    new_title = title.strip() if title and title.strip() else current["title"]
    new_status = status or current["status"]
    row = db.execute(
        "UPDATE ws_matters SET title = %s, status = %s, updated_at = now() "
        "WHERE id = %s AND owner = %s "
        "RETURNING id, title, cause, status, owner, created_at, updated_at",
        (new_title, new_status, matter_id, owner),
    ).fetchone()
    db.commit()
    return _matter(row) if row else None


def delete_matter(db: Any, matter_id: str, owner: str) -> bool:
    cur = db.execute("DELETE FROM ws_matters WHERE id = %s AND owner = %s", (matter_id, owner))
    db.commit()
    return bool(cur.rowcount)


# ── materials ──────────────────────────────────────────────────────────────


def add_material(
    db: Any,
    matter_id: str,
    *,
    filename: str,
    content_type: str | None,
    size_bytes: int,
    sha256: str,
    text: str | None,
    text_status: str,
) -> dict[str, Any]:
    if text_status not in TEXT_STATUSES:
        raise ValueError(f"unknown text_status: {text_status}")
    mid = new_id("mm")
    row = db.execute(
        "INSERT INTO ws_materials "
        "(id, matter_id, filename, content_type, size_bytes, sha256, text, text_status) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
        "RETURNING id, matter_id, filename, content_type, size_bytes, sha256, "
        "          text, text_status, created_at",
        (mid, matter_id, filename, content_type, size_bytes, sha256, text, text_status),
    ).fetchone()
    db.commit()
    return _material(row)


def list_materials(db: Any, matter_id: str) -> list[dict[str, Any]]:
    rows = db.execute(
        "SELECT id, matter_id, filename, content_type, size_bytes, sha256, "
        "       text, text_status, created_at "
        "FROM ws_materials WHERE matter_id = %s ORDER BY created_at ASC",
        (matter_id,),
    ).fetchall()
    return [_material(r) for r in rows]


def get_material(db: Any, material_id: str, matter_id: str) -> dict[str, Any] | None:
    row = db.execute(
        "SELECT id, matter_id, filename, content_type, size_bytes, sha256, "
        "       text, text_status, created_at "
        "FROM ws_materials WHERE id = %s AND matter_id = %s",
        (material_id, matter_id),
    ).fetchone()
    return _material(row, with_text=True) if row else None


def delete_material(db: Any, material_id: str, matter_id: str) -> bool:
    cur = db.execute(
        "DELETE FROM ws_materials WHERE id = %s AND matter_id = %s",
        (material_id, matter_id),
    )
    db.commit()
    return bool(cur.rowcount)


# ── runs ───────────────────────────────────────────────────────────────────


def add_run(
    db: Any,
    matter_id: str,
    *,
    kind: str,
    query: str | None,
    status: str,
    plan: list[dict[str, Any]],
    result: dict[str, Any],
    citations: list[dict[str, Any]],
) -> dict[str, Any]:
    rid = new_id("run")
    row = db.execute(
        "INSERT INTO ws_runs (id, matter_id, kind, query, status, plan, result, citations, finished_at) "
        "VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, now()) "
        "RETURNING id, matter_id, kind, query, status, plan, result, citations, created_at, finished_at",
        (
            rid,
            matter_id,
            kind,
            query,
            status,
            json.dumps(plan, ensure_ascii=False),
            json.dumps(result, ensure_ascii=False),
            json.dumps(citations, ensure_ascii=False),
        ),
    ).fetchone()
    db.execute("UPDATE ws_matters SET updated_at = now() WHERE id = %s", (matter_id,))
    db.commit()
    return _run(row)


def list_runs(db: Any, matter_id: str, limit: int = 50) -> list[dict[str, Any]]:
    rows = db.execute(
        "SELECT id, matter_id, kind, query, status, plan, result, citations, created_at, finished_at "
        "FROM ws_runs WHERE matter_id = %s ORDER BY created_at DESC LIMIT %s",
        (matter_id, limit),
    ).fetchall()
    return [_run(r) for r in rows]


def get_run(db: Any, run_id: str) -> dict[str, Any] | None:
    row = db.execute(
        "SELECT id, matter_id, kind, query, status, plan, result, citations, created_at, finished_at "
        "FROM ws_runs WHERE id = %s",
        (run_id,),
    ).fetchone()
    return _run(row) if row else None


# ── skills ─────────────────────────────────────────────────────────────────


def list_skills(db: Any, owner: str) -> list[dict[str, Any]]:
    rows = db.execute(
        "SELECT id, name, description, kind, prompt, shared, owner, created_at, updated_at "
        "FROM ws_skills WHERE owner = %s OR shared = TRUE ORDER BY created_at DESC LIMIT 200",
        (owner,),
    ).fetchall()
    return [_skill(r) for r in rows]


def get_skill(db: Any, skill_id: str) -> dict[str, Any] | None:
    row = db.execute(
        "SELECT id, name, description, kind, prompt, shared, owner, created_at, updated_at "
        "FROM ws_skills WHERE id = %s",
        (skill_id,),
    ).fetchone()
    return _skill(row) if row else None


def create_skill(
    db: Any,
    owner: str,
    *,
    name: str,
    description: str | None,
    kind: str,
    prompt: str,
    shared: bool = False,
) -> dict[str, Any]:
    sid = new_id("sk")
    row = db.execute(
        "INSERT INTO ws_skills (id, name, description, kind, prompt, shared, owner) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) "
        "RETURNING id, name, description, kind, prompt, shared, owner, created_at, updated_at",
        (sid, name.strip(), description, kind, prompt, bool(shared), owner),
    ).fetchone()
    db.commit()
    return _skill(row)


def update_skill(
    db: Any,
    skill_id: str,
    owner: str,
    *,
    name: str | None = None,
    description: str | None = None,
    kind: str | None = None,
    prompt: str | None = None,
    shared: bool | None = None,
) -> dict[str, Any] | None:
    current = get_skill(db, skill_id)
    if current is None or current["owner"] != owner:
        return None
    row = db.execute(
        "UPDATE ws_skills SET name = %s, description = %s, kind = %s, prompt = %s, "
        "       shared = %s, updated_at = now() "
        "WHERE id = %s AND owner = %s "
        "RETURNING id, name, description, kind, prompt, shared, owner, created_at, updated_at",
        (
            (name or current["name"]).strip(),
            description if description is not None else current["description"],
            kind or current["kind"],
            prompt if prompt is not None else current["prompt"],
            current["shared"] if shared is None else bool(shared),
            skill_id,
            owner,
        ),
    ).fetchone()
    db.commit()
    return _skill(row) if row else None


def delete_skill(db: Any, skill_id: str, owner: str) -> bool:
    cur = db.execute("DELETE FROM ws_skills WHERE id = %s AND owner = %s", (skill_id, owner))
    db.commit()
    return bool(cur.rowcount)