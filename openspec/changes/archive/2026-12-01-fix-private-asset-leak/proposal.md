# Proposal

## Why

2026-12-01 核对匿名总览时发现：`finance` 域已被设为 `private`，但它发布的 105 条 `fact`
金标资产仍出现在 `/api/public/overview` 的 `assets` 里。原因在 `public_overview._LATEST_ASSET_SQL`:
ontology 投影有 `visibility <> 'private'` 过滤，**资产投影没有**（只有本轮刚加的 archived 过滤）。
私有域的知识资产因此对匿名面泄漏。

同时这也纠正了一个误判：finance 的正确形态不是「未发布域」，它的 gold-v9 情绪金标集早已作为
typed asset `fact` 发布（v1, 105 entry）——只是域本身没有 ontology 发布。旧台账规则
「公开域必须有 ontology 发布」会把这种合法形态误报。

## What Changes

- `public_overview._LATEST_ASSET_SQL` 增加 `COALESCE(d.visibility,'public') <> 'private'`。
- `bench_estate_ledger` 识别 typed asset 发布：`assets` 进每域快照；「公开域必须发布」规则改为
  「有内容且既无 ontology 发布也无 asset 发布」才报。
- 生产：`finance` 恢复 `public`（其资产本就该公开）、挂回 facet 消费者 id=10。

## Capabilities

### New Capabilities
<!-- 无 -->

### Modified Capabilities
- `bench-public-overview`: 匿名资产投影 SHALL 与 ontology 投影同规则——`private` 域资产不出现。
- `bench-domain-estate`: 「公开域必须已发布」SHALL 把 typed asset 发布视为已发布。

## Impact

- law-bench-internal：`src/web/routes/public_overview.py`、`scripts/bench_estate_ledger.py`、
  两个测试文件；需要一次镜像滚动（sha bump）。
- 生产数据：finance 可见性/消费者域集合；无删除。
