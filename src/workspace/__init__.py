"""良律工作台（Lex Matter Workspace）：事项 / 材料 / 运行 / 技能。

这是法律线「以事项为中心的工作台」的后端内核：一个事项（matter）承载材料
（materials）、Agent 运行（runs：计划 → 执行 → 引证 → 复核）与可复用的
Skills（skills），把已有的检索 / 合同 / 引证核验能力装进一个用户可见的面。
"""

from .store import (  # noqa: F401
    LEX_WORKSPACE_SCHEMA,
    ensure_schema,
)