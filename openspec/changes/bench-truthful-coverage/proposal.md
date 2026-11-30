# Proposal

## Why

2026-12-01 实测：同一个「覆盖率」在四个出口给出不同数字。

- `GET /api/v1/distribution/{domain}/standards`（客户/机器面读的那个）分母是
  「所有非 standard/standard-alignment 的单元」，把关系边（`defines`/`part_of`/`belongs_to`）、
  crosswalk、以及作为资产搁架的 `fact` 都算成待对齐实体：erp 19/80=23.8%、
  gov 20/52=38.5%、finance 6647/6771=98.2%、fd-observatory 0/320。
- `scripts/bench_estate_ledger.py` 用模板 entity_types 作分母：erp 19/45=42.2%、
  gov 20/23=87.0%、finance 6647/6666=99.7%、fd-observatory 0/166。
- 两处都自称「与 console/CLI 同源」，实际口径不同；谦面展示的是端点数字。

「有意不对齐」（deliberate）在 `coverage_ledger` 里已有参数，但**没有任何存储或出口**：
clause（4986 条，条款是实例）、index（计算量非工具）、account（会计原语无公开本体）这些
「本就不该对齐」的单元被算成缺口，把 legal 压到 1.8%、erp 压到 23.8%。

另外两条实测问题：
- 控制台 `/console/{domain}/ontology` 每次打开跑 `bench_ledger.ledger`：finance 3.76s、
  standards 2.59s；成本来自逐单元读，不是数据量本身。
- 机器面只有「读者在跑」，没有「消费者真的能拉到且内容与台账一致」的每日证据。

## What Changes

- **一个覆盖率函数，三处共用**：`src/bench/coverage_view.py::domain_coverage(conn, domain)`。
  分母 = 模板 `entity_types` 的实体单元（排除关系 kind 与资产搁架 kind）；
  有意不对齐**必须带理由**并由 `coverage_policy.py` 显式登记；端点 `/standards`、
  台账、控制台都读它，出口数字一致，并回传 `basis`/`deliberate` 明细。
- **删除重复口径**：`pull_domain_standards` 内联的 entities/ledger 计算改为调用新函数；
  响应新增 `basis`、`deliberate`、`unaligned_gap` 字段（additive，不改既有键）。
- **控制台性能**：`ledger.ledger` 的逐单元读取改为聚合 SQL；补 `(namespace, kind)` 索引；
  目标 finance/standards 页面查询 <500ms。
- **消费者探针**：新脚本 `scripts/bench_consumer_probe.py` + 消费者 `bench-probe` + CronJob：
  对每个已发布域用真实 token 拉 `/ontology` 与 `/standards`，核对 digest 与 DB 发布行一致、
  覆盖率与 `domain_coverage` 一致；4 态退出（0/1/2/3），登记 `chain-probes.json`。

## Capabilities

### New Capabilities
- `bench-coverage-truth`: 覆盖率只有一个口径；分母与 deliberate 有明确定义与理由；端点/台账/控制台数字必须一致；deliberate 不得吞掉真实缺口。

### Modified Capabilities
- `bench-domain-estate`: 台账的覆盖率读数改为复用同口径函数。
- `ontology-standard-alignment`: deliberate 的存储与出口（policy 登记 + 校验）。

## Impact

- law-bench-internal：新 `src/bench/coverage_view.py`、`src/bench/coverage_policy.py`；
  `src/web/routes/distribution.py`（`/standards` 改造，additive）；`src/bench/ledger.py`（聚合）；
  `src/eval/store.py`（索引）；控制台模板（coverage 区块）；测试若干。
- fd-infra-deploy：CronJob `bench-consumer-probe` + Secret `law-bench-probe` + `chain-probes.json`。
- 风险：改动 `/standards` 的 `coverage` 数值（客户可见）——这是本变更的目的；字段形状保持兼容，
  数值变化在 proposal 里逐域列出前后值。deliberate 政策由人策展，评审时逐条看理由是否成立。
