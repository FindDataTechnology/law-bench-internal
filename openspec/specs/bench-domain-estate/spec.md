# bench-domain-estate Specification

## Purpose
知验台对外暴露的域集合 SHALL 由可复跑、可校验的台账派生，而不是靠记忆或一次性脚本：已发布的域就是消费者能看到的域，归档的域不再出现在公开面，孤儿数据被报出来而不是静默存在。

## Requirements

### Requirement: 公开发布域与消费域必须一致

消费者（`distribution_consumers`）声明的 domains 集合 SHALL 等于对应可见性下已发布域的集合；不一致 SHALL 被台账报出并可在 `--strict` 下判红。
未发布的域 MUST NOT 出现在任何 consumer 的 domains 中。
「已发布」SHALL 同时承认 ontology 发布与 typed asset 发布——只有资产的域（如 finance 的 `fact` 金标集）视为已发布。

#### Scenario: 未发布域挂了消费者
- **WHEN** 某 domain 既无 ontology 发布也无 asset 发布，却出现在某个 consumer 的 domains 里
- **THEN** 台账报 `consumer_domain_unpublished`，`--strict` 退出非零

#### Scenario: 公开域没有发布
- **WHEN** 一个 `visibility != private` 的域有内容、但 ontology 与 typed asset 都没有发布
- **THEN** 台账报 `public_domain_unpublished`，并给出该域 units 数

#### Scenario: 只有资产发布的域不算缺口
- **WHEN** 一个公开域没有 ontology 发布，但有 typed asset 发布（如 finance/fact v1）
- **THEN** 台账不报 `public_domain_unpublished`

### Requirement: 归档域不进匿名公开面

匿名总览（`/api/public/overview`）SHALL 只列 `archived_at IS NULL` 的域；已归档域即使有历史发布版本也不出现。

#### Scenario: 归档后总览消失
- **WHEN** 一个已发布域被 `archive_domain` 软归档
- **THEN** 下一次总览请求不再包含该 `domain_key`，其余域不受影响

### Requirement: 全域台账可复跑且不写库

`scripts/bench_estate_ledger.py` SHALL 对每个域产出 units 数/kind 分布、最新发布版本与 digest、发布时间与 age、覆盖率、卫生检查结果；覆盖率 SHALL 由 `domain_coverage` 计算（与 `/standards` 同口径，含 deliberate 与 basis）；SHALL 提供 `--json` 与 `--markdown` 两种出口；运行 SHALL NOT 修改数据库。台账查询在 16k 单元量级 SHALL 在 500ms 内完成（聚合 SQL + `(namespace, kind)` 索引）。

#### Scenario: 台账口径与真库一致
- **WHEN** 台账输出某域 unit 数
- **THEN** 与 `knowledge_units` 同 namespace 未删除行数相等

#### Scenario: 台账不写
- **WHEN** 以任意参数运行台账（含 `--strict`）
- **THEN** 运行前后 `domains`/`knowledge_units`/`ontology_publications` 行数不变

#### Scenario: 覆盖口径与端点一致
- **WHEN** 同一域同时跑台账与 `/standards`
- **THEN** `aligned`/`denominator` 相等

### Requirement: 无主命名空间必须被报出

台账 SHALL 列出有 `knowledge_units` 但不存在对应 `domains` 行的 namespace（如冒烟残留）；这些 unit MUST NOT 被静默忽略。

#### Scenario: wire 残留被报
- **WHEN** `wire` namespace 有 unit 而无 domain
- **THEN** 台账输出 `orphan_namespaces: {wire: <n>}`

### Requirement: 台账有定时读者

该台账 SHALL 以只读方式在集群内定时运行并把读数留下（登记于 `fd-infra-deploy/tools/chain-probes.json`，reader 为 CronJob）；宣称「域资产卫生可核」SHALL 由该读者的每日读数派生。

#### Scenario: 读者每日留读数
- **WHEN** 定时任务运行完成
- **THEN** 产出可查的 JSON 读数（含每域 units/发布/覆盖率与卫生检查），失败时退出非零
