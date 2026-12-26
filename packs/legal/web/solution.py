"""法律领域解决方案 · 管理看板页面 + 只读指标 JSON API。

- ``GET /solution``：服务端渲染的管理看板（需 ``content:read``，与工作台同权限）。
- ``GET /api/solution/legal/metrics``：同一份快照的 JSON，供看板自动刷新、
  脚本与客户证据复用。

数据组装全部在 ``src.solution.legal``；这里只做薄路由，避免把口径散在 web 层。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from src.solution import legal as legal_solution
from src.web.auth.deps import require_scope
from src.web.deps import DbConn, get_db
from src.web.templating import templates as _templates

router = APIRouter(tags=["solution"])


@router.get(
    "/solution",
    include_in_schema=False,
    name="page_legal_solution",
    dependencies=[Depends(require_scope("content:read"))],
)
def page_legal_solution(request: Request, db: DbConn = Depends(get_db)):
    metrics = legal_solution.collect_legal_metrics(db)
    return _templates.TemplateResponse(
        request,
        "solution_legal.html",
        {"m": metrics},
    )


@router.get(
    "/api/solution/legal/metrics",
    include_in_schema=False,
    dependencies=[Depends(require_scope("content:read"))],
)
def api_legal_solution_metrics(db: DbConn = Depends(get_db)):
    return JSONResponse(legal_solution.collect_legal_metrics(db))