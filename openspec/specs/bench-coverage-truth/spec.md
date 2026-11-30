# bench-coverage-truth Specification

## Purpose
覆盖率是知验台对外的核心承诺之一；它必须只有一个口径、可解释、且不被"有意不对齐"悄悄吞掉缺口。

## Requirements

### Requirement: 覆盖率只有一个口径

覆盖率 SHALL 由 `domain_coverage(conn, domain)` 单点计算；分母 SHALL 是模板 `entity_types`
的实体单元；关系 kind、`standard`/`standard-alignment`/`crosswalk`、以及已作为 typed asset
发布的 kind MUST NOT 进入分母。`/api/v1/distribution/{domain}/standards`、`bench_estate_ledger`、
控制台 SHALL 使用同一函数，同一域在同一时刻的 `aligned`/`denominator` MUST 相等。

#### Scenario: 三个出口数字一致
- **WHEN** 对同一域分别调用 `/standards`、台账 `--coverage`、控制台
- **THEN** 三者返回的 `aligned` 与 `denominator` 相同，且 `basis="template_entity_types"`

#### Scenario: 关系与资产不进分母
- **WHEN** 一个域有 `defines`/`part_of` 关系单元，或 `fact` 已作为资产发布
- **THEN** 这些单元不出现在覆盖率分母中

### Requirement: 有意不对齐必须显式且带理由

`deliberate` SHALL 只来自 `coverage_policy.DELIBERATE[domain][kind]`，每项必须有非空理由；
出口 SHALL 回传 deliberate 的数量与按 kind 的明细；`unaligned_gap` MUST NOT 包含 deliberate 的单元。

#### Scenario: 无理由不生效
- **WHEN** 政策表某项理由为空，或想按单个实体豁免
- **THEN** 不产生 deliberate 效果（实现上政策粒度只有 kind，评审拒收空理由）

#### Scenario: 真缺口仍留红
- **WHEN** 某 kind 在政策表之外且未对齐
- **THEN** 它计入 `unaligned_gap`，覆盖率随之下降

#### Scenario: 自建本体显示不适用
- **WHEN** 一个域的全部实体 kind 都是 deliberate（如 fd-observatory）
- **THEN** 出口返回 `denominator=0` 且 `ratio=null`，并标注「自建本体，不适用」
