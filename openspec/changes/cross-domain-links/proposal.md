# Proposal

## Why

2026-12-01 知验台有 7 个域、约 2.5 万个单元、7800+ 条边（standards 行业树 1358、finance 业务图 6433、
legal/gov/fd-observatory 其余）。但**所有边都被锁在各自的 namespace 里**：关系端点按域内
`external_key` 解析，跨域引用没有语法、没有校验、也没有消费者语义。七个域实际是七座孤岛——
「一份本体」在结构上还不成立。

同时发现一个更基础的问题：`authoring_create_relationship` **完全不校验端点存在**（对齐有校验、
关系没有）。今天写一条指向不存在键的关系不会报错，发布时它会作为悬空边进入 `/ontology`。
也就是说，在谈跨域之前，「域内边」本身还没有防守。

## What Changes

- **限定引用语法**：`<domain>/<type>:<key>`（如 `finance/stock:600519`）。域键来自 `domains` 表，
  键部分沿用现有 external_key 形态；引用解析集中在一个纯函数里（`cross_ref.parse/format`）。
- **关系端点校验（先补本地，再放跨域）**：
  - 本地端点必须存在 → 关系写入与对齐同一套校验（新增，今天没有）；
  - 跨域端点必须是**目标域的活单元** → 只读查目标域，不存在则拒绝；归档/私有的目标域按可见性规则处理。
- **发布与契约**：关系 entry 的 `from_key/to_key` 原样携带限定引用，并在 attrs 记录
  `from_scope/to_scope`（additive）；`/ontology` 形状不变。消费者解析规则写进契约文档：
  限定引用在**同一拉取时点**到目标域的最新发布里解析；跨域边不隐式携带目标域内容。
- **可见性与生命周期**：目标域被归档后，引用它的边 MUST 在台账报出（`dangling_cross_ref`）；
  私有域被公开域引用 MUST 报出（不默默泄露域存在性——引用本身只含 key，不含内容）。
- **facet**：域详情图把跨域端点渲染为「外部节点」，可跳转目标域；不合并另一域的图。

## Capabilities

### New Capabilities
- `cross-domain-references`: 跨域引用的语法、写入校验、发布形态与消费者解析规则必须唯一且可核；
  悬空引用必须被台账报出。

### Modified Capabilities
- `finance-knowledge-graph` / 关系写入通用约束：关系端点必须可解析（本地或限定跨域），不存在即拒绝。

## Impact

- law-bench-internal：新 `src/bench/cross_ref.py`（纯解析/格式化）；`authoring.authoring_create_relationship`
  增加端点校验；`bench_estate_ledger` 增加 `dangling_cross_ref` 检查；契约文档与测试。
- 生产：现有边全部是本地键，无需迁移；校验上线后历史悬空边（若有）只会出现在台账里，不自动删。
- facet：前端图渲染外部节点（paas 侧小改）。
- 风险：收紧校验可能挡住历史上能写入的调用方（先只读扫描存量悬空边，报告后再切换为拒绝）。

## Open Questions

- 跨域引用是否要求目标域也公开引用来源域（双向可见性）？倾向不要求，只要求来源域可见。
- 目标域有新版本时，跨域边的解析时点是否要钉 digest？倾向「同一拉取时点最新发布」，不做跨域 digest 钉。
