# Design

## Context

`standard_alignment.coverage_ledger` 是纯函数（entities + alignments + deliberate + registry）；
`coverage_from_domain` 从域内 KU 读 alignments/registry。问题不在算法，在**调用方各自决定 entities 与 deliberate**。
现有出口：`pull_domain_standards`（内联）、`bench_estate_ledger`（模板 kinds）、
`standard_alignment_coverage.py`（CLI，调用者传 entities）。

## Goals / Non-Goals

**Goals**：一个函数、一个分母定义、deliberate 有存储与理由、三个出口数字一致；控制台查询 <500ms；
机器面有「消费者真的能拉到且对得上」的每日探针。
**Non-Goals**：不改已发布 manifest/digest；不改 `coverage_ledger` 的算法；不做跨域对齐内容；不改 `/ontology` 冻结契约。

## Decisions

**D1 分母 = 模板 entity_types 的实体单元。** 关系 kind（来自模板 `relationship_kinds`）不是「实体」，
不参与分母；资产搁架 kind（`asset_publications` 里已发布的 kind，如 finance/fact）也不参与——
它们按 typed asset 自己的版本管理。AI 型单元（crosswalk/standard/standard-alignment）永远不进分母。

**D2 deliberate 是显式政策，不是默认豁免。** `src/bench/coverage_policy.py`：
`DELIBERATE = {domain: {entity_kind: reason}}`。规则：
1) 只有当该 kind **没有可对齐的公开本体**时才能登记（有本体没对齐 = 真实缺口，必须留红）；
2) 每条必须有 reason 文案，评审看 reason；
3) 登记粒度是 kind（不是单实体），因此不能挑着放宽；
4) 出口必须同时给出 `deliberate` 明细与数量，且 `unaligned_gap` 不含 deliberate。
初始政策（逐条理由）：
- legal: `clause`（条款是实例；对外部本体逐条对齐是过度对齐，law 层已覆盖）
- erp: `account`、`journal_entry`（会计原语无公开机器可读本体）、`warehouse`、`agreement`（UBL 无通用 Contract 类）
- gov: `concept`（政策概念为平台自建）
- finance: `index`（指数是计算结果，不是可交易工具）
- fd-observatory: `concept`、`family`（自建数据本体，无外部本体可对齐）→ 分母 0，出口显示「自建本体，不适用」

**D3 `/standards` additive 改造。** 保留既有键（`coverage.ratio/aligned/denominator/...`），
新增 `coverage.basis="template_entity_types"`、`coverage.deliberate={count, by_kind}`、
`coverage.unaligned_gap`。数值变化逐域记录在 tasks 的验收表。

**D4 控制台用聚合。** `ledger.ledger` 的 curation 层改为
`SELECT kind,count(*) ... GROUP BY kind`（一个查询）+ 需要的存在性检查；补
`CREATE INDEX IF NOT EXISTS knowledge_units_namespace_kind_idx ON knowledge_units(namespace, kind)`。
目标：finance/standards 的 `ledger()` <500ms（现在 3.76s/2.59s）。

**D5 探针用自己的消费者。** 新 consumer `bench-probe`（token 存 Secret），CronJob 每日跑：
对每个「已发布、未归档」域 GET `/api/v1/distribution/{d}/ontology` 与 `/standards`：
HTTP 200；`ontology` 的 `digest/version` == DB 最新发布行；`standards.coverage` 的
`aligned/denominator` == 同进程 `domain_coverage` 的结果；故意 401/404/5xx 分别映射退出码
2（配置错）/3（服务不可用）。登记 `chain-probes.json`（law-bench 第二条 reader 或独立条目）。

## Risks / Trade-offs

- **[客户可见数字变化]** → 目的；proposal 列出新旧值，归档前在谦面截图核对。
- **[deliberate 被滥用成「刷高覆盖率」]** → D2 的四条规则 + 评审理由；真缺口（法律 concept、erp 未对齐类型）仍留红。
- **[探针需要凭据]** → 专用 consumer + Secret；token 只挂 CronJob，不入仓。
- **[索引加锁]** → `CREATE INDEX IF NOT EXISTS`（非 CONCURRENTLY）在 ensure_schema 启动时执行，16k 行秒级；不合适时改 CONCURRENTLY + 迁移。

## Migration Plan

1) coverage_view + policy + 测试（临时库）→ 2) 端点改造（additive）+ 测试 → 3) ledger 聚合 + 索引 + 计时 →
4) console 展示接新口径 → 5) 出片滚版 → 6) 探针 + Secret + CronJob + chain-probes → 7) 谦面/端点核对后归档。
回滚：端点字段 additive，回滚=回旧镜像；索引可 drop；探针可停。

## Open Questions

- `fd-observatory` 的「自建本体不适用」是否要在谦面上显示成 n/a（而不是 0%）——我倾向 n/a + 一句解释。
- gov 的 11 条 `gov-fact` 是否也进 deliberate（现在连模板 vocabulary 都不在）——落地时归到「资产/噪声」而不是 deliberate。
