# Spec Delta — finance-knowledge-graph

## MODIFIED Requirements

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
