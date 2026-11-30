# Spec Delta — ontology-standard-alignment

## ADDED Requirements

### Requirement: 有意不对齐（deliberate）的登记与出口

"有意不对齐" SHALL 由 `src/bench/coverage_policy.py` 按 `domain → kind → reason` 显式登记；
系统 MUST NOT 通过空理由、按单实体、或默认规则产生 deliberate。`coverage_ledger`/`domain_coverage`
SHALL 把 deliberate 与未对齐缺口分开返回，且 `deliberate_not_aligned` 中的单元 MUST 不出现在
`unaligned` 中。

#### Scenario: 政策粒度是 kind
- **WHEN** 政策登记 legal.clause
- **THEN** legal 域所有 clause 单元计入 deliberate，输出带 reason；law/concept 的缺口不受影响
