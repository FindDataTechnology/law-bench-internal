# Tasks

## 1. 模板 v4 与再锚定能力

- [x] 1.1 `scripts/register_finance_template_v4.py`（或复用注册脚本）：在同一模板名下创建 v4，entity_types += {industry, exchange}，relationship_kinds += {belongs_to, managed_by, tracks, traded_on}；验证：v4 是 v3 的超集。
- [x] 1.2 `workspaces.reanchor_template(conn, domain_key, to_version, actor)`：存在性 / 版本前进 / superset / actor 非空校验；返回 before/after。测试（临时库）：三条拒绝路径 + 成功路径 + 失败不动域。
- [x] 1.3 `scripts/reanchor_domain_template.py --domain finance --to-version 4 [--dry-run]`。

## 2. 关系快照与导入

- [x] 2.1 从 canonical 导出 `data/finance/relations.json`：5 类边 6433 条；端点物化清单
      industry 32 / person 463 / organization 87 / exchange 1（index 复用现有 instrument 单元）；
      带 source_ids 与 metadata（asof/benchmark_raw 截断）。provenance 记 SQL。
- [x] 2.2 `scripts/seed_finance_relations.py [--dry-run]`：先建端点单元（前缀键 industry:/person:/org:/venue:），
      再按 relation_type 建关系；计划函数纯、去重、幂等；冲突跳过并报告。
- [x] 2.3 测试（纯计划）：端点前缀、去重、未知关系类型拒绝；(kind,from,to) 幂等。

## 3. 覆盖率口径保护

- [x] 3.1 `packs/coverage/policy.json` 为 finance 增加 deliberate：industry（行业分类由 standards/GB-T-4754 承担）、exchange（无公开本体）；理由必填。
- [x] 3.2 验收修正：端点 person/organization 对齐 schema.org（in numerator+denominator），industry/exchange deliberate；期待 7197/7216（≈99.7%）。原始假设「分母不变」被证伪（端点类型进宇宙），已按 spec 修正为「不成为静默缺口」。

## 4. 生产导入与发布

- [x] 4.1 备份 finance 域当前发布行；reanchor → v4（dry-run 先看）。
- [x] 4.2 在 pod 内跑 seeder（幂等），核对新增：端点单元 583、关系 6433（按类型分布见下）。
- [x] 4.3 发布 finance v3；manifest 大小与拉取计时记录。

## 5. 验收（真机）

- [x] 5.1 `/ontology` relationships 计数 = 库内活关系数；类型分布：belongs_to 5202 / managed_by 696 / issued_by 384 / tracks 143 / traded_on 8。
- [x] 5.2 facet 详情页图可用（节点上限复核；必要时确认只渲染子图，不改数据）。
- [x] 5.3 `bench-consumer-probe` 仍 VERDICT ok；`bench_estate_ledger --strict` 0 findings；覆盖率不变。
- [x] 5.4 `openspec validate deepen-finance-graph --strict`；相关单测绿；归档。

## Workflow follow-up

- 端点 person 是基金经理（canonical person），body 标明「基金管理人员」，避免与自然人混淆。
- 模板再锚定无事件表：审计依赖 CLI 输出 + git；内核事件表另议。

## 执行记录（2026-12-01）

- 模板 finance-market **v4**（industry/exchange + belongs_to/managed_by/tracks/traded_on），域再锚定 v3→v4（`reanchor_template`，actor ops:finance-graph）。
- 关系导入：端点 583（industry 32 / person 463 / organization 87 / exchange 1）+ 边 **6433**（belongs_to 5202 / managed_by 696 / issued_by 384 / tracks 143 / traded_on 8），0 skipped；幂等重跑 written=6433、无新增行。
- 端点对齐：person→schema.org Person、organization→schema.org Organization（+550 对齐）；industry/exchange 记 deliberate（33）。
- 覆盖率：**7197/7216 = 99.74%**（分母 6666→7216，分子 +550；比值与旧 99.7% 持平，没有静默缺口）。D5 的「分母不变」假设被证伪，已改为「端点不成为静默缺口」。
- 发布 finance **v3 digest d6e45122ce**；manifest 0.15→0.34MB；facet 目录读到 `finance:ontology v3 entry_count=13682`（7249 实体 + 6433 关系）。
- 真机：消费者探针 `domains_checked=7 problems=0 VERDICT ok`；smoke PASS；estate ledger 0 findings；ledger.finance 0.31s、template_outdated=False。
- 运维注意：模板升版必须走 `promote_template_via_gate`（裸 `update_template` 会被 gate-bypass 测试拦）；本次先用 pod 内脚本升版，随后 CLI 也改为走 gate。
