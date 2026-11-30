# Spec Delta — bench-domain-estate

## MODIFIED Requirements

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
