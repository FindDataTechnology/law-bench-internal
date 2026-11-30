# Proposal

## Why

2026-11-30 实测（真库 + 公开面，非文档快照）：知验台 8 个域的盘面不诚实也不自洽——

| 现象 | 实测 |
|---|---|
| `finance` 域 105 条 fact 从未发布 | `ontology_publications` 无该域任何版本 → 匿名面与谦面**根本看不到**这 105 条资产 |
| `archive-probe` 域残留 | 1 条 `探针概念`，未发布，但仍在 `distribution_consumers` id=10 的 domains 里 |
| 无主命名空间 | `wire` 有 10 个 smoke unit（冒烟订单/客户），**没有任何 domain**；不进任何公开面，也不被台账统计 |
| 消费者与已发布域不一致 | consumer id=8（deployment-assets）domains=[legal,gov,data-ontology,erp,finance]，缺 `standards`/`fd-observatory`；id=10 含未发布的 `archive-probe` |
| 归档域仍可能出现在匿名总览 | `public_overview._LATEST_SQL` 只过滤 `visibility`，**不过滤 `archived_at`**——一个已发布域被 archive 后仍会出现在 `/api/public/overview` |
| 没有全域台账/定时读者 | 覆盖率只有单域 CLI（`standard_alignment_coverage.py`）；没有「每域 units/发布版本/age/覆盖率/卫生」的滚动读数，也没有集群内定时读者（`chain-probes.json` 的 law-bench 条目自述 state=`probe_only`） |

**代价**：对外宣称「知验台有 8 个域」与实际「6 个可见、1 个垃圾、1 个孤儿」不符；任何一个域悄悄变空/停止发布/被归档，没人会知道。

**边界**：本变更**不做内容深度**——行业对齐、finance 实体实例化、覆盖率口径（双向差集）由在途 change `align-industry-ontology-erp-finance-gov` 负责，本变更只消费它的产物、不重复实现。

## What Changes

- **域资产卫生（一次性状态收口 + 一条长期规则）**
  - 发布 `finance`（内容幂等，digest 相同则 no-op）；`archive-probe` 软归档并从 consumer id=10 摘除；`wire` 的 10 个 smoke unit 清理（无域、仅冒烟残留）。
  - 新增**卫生规则并让其可校验**：`公开发布的域集合 == consumer 需要的域集合`（多出来=泄权，缺=不可见），未发布域不得挂 consumer；归档域不进匿名总览（修 `_LATEST_SQL`）。
- **全域台账 `scripts/bench_estate_ledger.py`**
  - 每域输出：`key/name/visibility/archived_at`、unit 数与 kind 分布、最新发布版本/digest/发布时间/age、覆盖率（复用 `standard_alignment.coverage_ledger`）、卫生检查结果（已发布⊂consumer、公开⇒有发布、无主 namespace、归档不在公开面）。
  - 两种出口：`--json`（机器读）与 `--markdown`（人读）；`--strict` 时任一卫生检查失败退出码非零。
- **定时读者**
  - 把台账挂成只读探针并登记 `fd-infra-deploy/tools/chain-probes.json`（law-bench 条目从 `probe_only` 升级为 `electrified`），集群内 CronJob 每日跑 `--strict` 留读数。
- **不改**：内核/authoring/distribution 行为；不改 `/ontology` 冻结契约；不动 `align-industry-*` 的模板对齐与实例化工作。

## Capabilities

### New Capabilities
- `bench-domain-estate`: 知验台域资产的可见性与卫生由可复跑台账派生——已发布域=消费域、公开域必有发布、无主命名空间被报出、归档域不进匿名面；台账有定时读者与 `--strict` 闸。

### Modified Capabilities
- `bench-public-overview`: 匿名总览的域集合 SHALL 排除已归档域（schedule 级行为，非契约字段变更）。

## Impact

- **law-bench-internal**：`src/web/routes/public_overview.py`（加 archived 过滤 + 测试）、`scripts/bench_estate_ledger.py`（新）、`tests/test_bench_estate_ledger.py`（新，`empty_db`/临时库）、数据侧一次性操作（发布 finance / 归档 archive-probe / 删 wire smoke unit）。
- **fd-infra-deploy**：`tools/chain-probes.json` 登记 + CronJob 清单。
- **fd-open-data-mcp**：无（`wire` 域本就不属于它，只有 smoke 残留）。
- **风险**：发布/归档是生产写操作，全部幂等或可逆（归档可 restore；发布按 digest 幂等；smoke unit 删除前先确认无引用）。
