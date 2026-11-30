# finance-knowledge-graph Specification

## Purpose
知验台的本体价值在于「节点之间有关系」。本能力约束：关系必须来自真数据、两端可解析、导入幂等、发布后可被消费者看到。

## Requirements

### Requirement: 关系两端必须在本域可解析

写入的每条关系 SHALL 能在同域内解析到两个活单元（按 external_key），或使用合法的限定跨域引用（`<domain>/<key>`，见 capability cross-domain-references）；端点缺失 MUST 跳过并报告，MUST NOT 覆盖或静默失败。端点单元 SHALL 先于关系物化。

#### Scenario: 端点先物化
- **WHEN** 导入 fund --managed_by--> person 的关系
- **THEN** 对应 person 端点单元先存在；缺失时该边跳过并出现在报告的 skipped 列表

#### Scenario: 幂等重跑
- **WHEN** 同一快照连续导入两次
- **THEN** 第二次报告 0 新增，边数不变

#### Scenario: 跨域端点按限定语法解析
- **WHEN** 一条关系的端点是 `finance/industry:801780` 且 finance 域该单元存在
- **THEN** 写入被接受，attrs 记录 to_scope=finance

### Requirement: 关系数据必须可溯源

每条关系 SHALL 在 attrs/provenance 里记录来源（canonical `entity_relationships` 的源/目标实体 id 与可选 metadata），body SHALL 是可读的 `<from> <kind> <to>`。

#### Scenario: 溯源可查
- **WHEN** 抽取任意一条导入的关系
- **THEN** 其 attrs 含 source 与 source_ids，能与 canonical 行对上

### Requirement: 导入与发布可核对

导入完成后 SHALL 发布域快照；`/api/v1/distribution/{domain}/ontology` 的 relationships 数量 SHALL 等于库内活关系数；覆盖率口径 MUST 不因关系或图端点类型而变化。

#### Scenario: 机器面看到关系
- **WHEN** 消费者拉取 finance 的 /ontology
- **THEN** relationships 含 belongs_to/managed_by/tracks/traded_on 等类型，数量与库一致

#### Scenario: 图端点不成为静默缺口
- **WHEN** 导入引入新的端点实体类型
- **THEN** 有公开本体的端点（person/organization）被对齐并同时进入分子与分母；
  没有公开本体的端点（industry/exchange）按 kind 登记 deliberate 并单列，不静默留红
