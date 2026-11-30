# Proposal

## Why

2026-12-01 实测：知验台有 7 个域、约 2.1 万个单元，但**边几乎不存在**，图只在
standards（1358 part_of 行业树）和 legal（25 defines）上有形状；finance 有 6666 个
工具单元、**0 条关系**——「本体是张图」在产品上还只是口号。

同时 canonical（`fd_open_data`）里已经躺着一张真实的图
（`entity_relationships` 6433 条，端点全部可解析）：

```
stock --belongs_to--> industry      5202     industry 62（GICS/申万，均有 code）
fund  --managed_by--> person         696     person 4280（均有 code/name）
fund  --issued_by----> organization   384     organization 100（均有 code/name）
fund  --tracks-------> index          143     index 19（已是我们的 instrument:index:<code>）
stock --traded_on----> exchange         8     exchange 1
```

把这张图导入 finance 域，知验台的图从「行业树 + 几条规定」变成**多跳可查的业务图**
（基金→管理人→机构、基金→跟踪指数、股票→行业→大类、股票→交易所），且全部来自真数据、
可溯源到 canonical 行。

## What Changes

- **finance-market 模板 v4**：entity_types 增加 `industry`、`exchange`；relationship_kinds
  增加 `belongs_to`、`managed_by`、`tracks`、`traded_on`。只增不删（superset）。
- **域模板再锚定能力**：现有代码没有把域升级到新模板版本的路径（只有 ledger 报 stale）。
  新增 `workspaces.reanchor_template()`（superset 校验 + 显式 actor）+ CLI
  `scripts/reanchor_domain_template.py --domain finance --to-version 4 [--dry-run]`。
- **关系快照与导入**：`data/finance/relations.json`（从 canonical 导出，端点带类型前缀）+
  `scripts/seed_finance_relations.py`：先物化被引用的端点单元（`industry:<code>`、
  `person:<code>`、`org:<code>`、`venue:<code>`），再按 relation_type 生成关系 KU（幂等）。
- **发布 finance v3** 并在真机验证：`/ontology` 的 relationships 增长、facet 图可渲染、
  覆盖率数字**不变**（关系不进分母）、消费者探针仍 PASS。
- **不改**：kernel 的 endpoint 校验、跨域关系（另开 change）、`/ontology` 冻结字段形状。

## Capabilities

### New Capabilities
- `finance-knowledge-graph`: 关系必须两端在同域内可解析；端点单元先物化再连边；导入必须真数据、带 provenance、幂等；发布后机器面能看到关系。

### Modified Capabilities
- `domain-lifecycle`: 域可以在保留内容的前提下显式再锚定到更新的模板版本；新模板词汇必须是旧的超集，且再锚定要可审计。

## Impact

- law-bench-internal：`src/bench/workspaces.py`（reanchor）、`scripts/reanchor_domain_template.py`、
  `scripts/seed_finance_relations.py`、`data/finance/relations.json`、测试；finance 域数据（新增端点单元与关系）。
- 生产：finance 模板 v4、域再锚定、关系导入、finance v3 发布；manifest 预计 0.15MB→约 0.6MB。
- 风险：词汇变更影响 authoring 闸（只增不减）；端点 key 冲突（统一类型前缀规避）；
  关系导入量大（6433 条，upsert 幂等）；facet 图渲染节点上限需要复核。
