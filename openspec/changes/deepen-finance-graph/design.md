# Design

## Context

见 proposal 的实测表。finance 域现有 6666 个 `instrument`（键 `<type>:<code>`，含 index 19 个）
与 105 条 gold `fact`（资产搁架）；模板 finance-market v3 的 entity_types 无 industry/exchange，
relationship_kinds 无 belongs_to/managed_by/tracks/traded_on。endpoint 校验是
`crosswalk_known_endpoints`：关系两端必须是本域**活单元**（按 external_key 匹配，无类型前缀语义），
所以端点键要自带类型词避免撞码。

## Goals / Non-Goals

**Goals**：finance 成为知验台第一张多跳业务图（6433 条真边、端点可溯源）；关系导入幂等；
模板演进有显式、可审计的再锚定路径；发布后机器面/facet 都能看到关系且覆盖率数字不变。
**Non-Goals**：跨域关系（内核级改动，另开 change）；kernel endpoint 校验改造；/ontology 契约形状；
边的时间语义（valid_from/to 只存 provenance，不做时态查询）。

## Decisions

**D1 模板 v4 = superset。** entity_types += {industry, exchange}；relationship_kinds +=
{belongs_to, managed_by, tracks, traded_on}。reanchor 前做 superset 校验：新模板必须包含
旧模板全部 entity_types/relationship_kinds，否则拒绝（内容里有 kind 会失去合法性）。

**D2 再锚定是显式动作，不是同步副作用。** `workspaces.reanchor_template(conn, domain_key,
to_version, actor)`：校验版本存在且 > 当前、superset、actor 非空；更新 template_id+version；
返回前后对照。CLI `--dry-run`。审计：返回结构 + ledger 的 template_outdated 归零；**不新增事件表**
（domain_event 表不存在，硬造一张是本变更之外的内核改动；写入审计由调用方日志承担，design 记录此局限）。

**D3 端点先物化，键带类型前缀。** 被引用的端点（industry 32 / person 463 / organization 87 /
exchange 1）先建单元：`industry:<code>`、`person:<code>`、`org:<code>`、`venue:<code>`；
index 目标复用已有 `index:<code>` instrument 单元（不重复建）。前缀保证不与数字型 instrument 码冲突。

**D4 关系按 relation_type 落 kind，body 人读，provenance 溯源。**
kind = relation_type（模板已声明）；body = `"<from> <kind> <to>"`；attrs 记录源的
`{source:"entity_relationships", source_ids:[src,tgt], metadata:{asof, benchmark_raw?}}`；
`from_key/to_key` 用 D3 的键。幂等：同 (kind, from, to) 重复不产生新行（authoring 的 upsert 语义 +
先在计划里去重）。冲突（目标端点缺）跳过并报告，不覆盖。

**D5 覆盖率不受影响。** 关系 kind 与新的 entity 类型（industry/exchange）都不在覆盖率宇宙里吗？
——industry/exchange 会进 `entity_types`：`coverage_view` 的宇宙会包含它们并使分母变大。
**修正**：覆盖率宇宙只取「有对外本体可对齐的业务实体」；industry/exchange 是图的端点而非对齐对象，
在 `packs/coverage/policy.json` 里按 kind 记为 deliberate，保持分母不变（且这两条理由成立：
行业分类已由 GB/T 4754 在 standards 域对齐；交易所无公开本体）。关系 kind 天然不进分母。

**D6 发布即契约。** finance v3 的 manifest relationships 增加 6433 条；`/ontology` 形状不变；
facet 的图组件按 relationships 通用渲染（需真机确认节点上限，必要时只渲染子图，不改数据）。

## Risks / Trade-offs

- **[Manifest 变大]** 0.15MB→~0.6MB，拉取与 facet 渲染成本上升 → 真机计时；若超阈值，按边类型裁剪
  （先 evergreen：tracks+managed_by+belongs_to）。
- **[端点粒度与权威性]** 463 个 person 是基金经理（canonical person 实体），当选者会把「管理人」与
  同名自然人混在一起 → 只导被引用者，键用 person:<canonical code>，并在 body 标「基金管理人员」。
- **[再锚定无事件表]** 审计弱 → 限制为运维 CLI、双人可见（git + 返回值），后续内核事件表另议。
- **[图渲染]** facet OntologyGraph 可能限制节点数 → 验收时看详情页图是否仍可用。

## Migration Plan

1) 模板 v4 + reanchor 函数/CLI + 测试（临时库）→ 2) relations 快照导出 + seeder dry-run →
3) 生产：reanchor finance → seed 端点+边 → 发布 v3 → 4) 真机核对（/ontology 边数、facet 图、探针、覆盖率不变）。

## Open Questions

- 是否要把 manager 的 person 实体换成 organization（管理人是公司）？canonical 明确是 person，先按数据。
- 边的时态（valid_from/to）要不要在 attrs 之外提供查询？本轮只存不查。
