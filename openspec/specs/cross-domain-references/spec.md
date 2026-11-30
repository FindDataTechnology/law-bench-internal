# cross-domain-references Specification

## Purpose
跨域引用是「一份本体」在结构上的前提：语法唯一、写入即校验、发布形态可解析、悬空可被每日发现。

## Requirements

### Requirement: 限定引用语法唯一

跨域引用 SHALL 使用 `<domain>/<type>:<key>`；`<domain>` MUST 是已存在的 `domains.key`，其余部分是目标域完整的 external_key。解析 SHALL 由唯一的纯函数完成；无法解析的引用 MUST 被拒绝或在台账报出。

#### Scenario: 合法引用
- **WHEN** 引用为 `finance/stock:600519` 且 finance 域存在
- **THEN** 解析为 (scope=finance, key=stock:600519)

#### Scenario: 未知域前缀
- **WHEN** 引用为 `nope/stock:600519`
- **THEN** 解析失败；写入被拒绝，或台账报出该悬空引用

### Requirement: 关系端点写入即校验

写入关系的两个端点 SHALL 可解析为本地活单元或合法的限定跨域引用；不可解析 MUST 拒绝。跨域端点 MUST 在目标域是活单元且目标域未归档。既有历史写入 SHALL 先以只读方式报告，再切换为拒绝。

#### Scenario: 本地悬空被拒
- **WHEN** 写入 from_key="stock:does-not-exist" 的关系
- **THEN** 被拒绝并指出缺失端点

#### Scenario: 跨域目标缺失被拒
- **WHEN** 写入 to_key="finance/index:NOT-EXIST" 的关系
- **THEN** 被拒绝

#### Scenario: 跨域目标归档被拒
- **WHEN** 目标域已归档
- **THEN** 写入被拒绝

### Requirement: 发布形态携带 scope 且消费者可解析

已发布关系的 attrs SHALL 携带 `from_scope`/`to_scope`；`from_key`/`to_key` SHALL 原样保留（可含限定前缀）。消费者 SHALL 能在同一拉取时点、用目标域最新发布解析跨域引用；跨域边 MUST NOT 隐式携带目标域内容。entry 键集不变（不改 shape_version）。

#### Scenario: 发布可解析
- **WHEN** 消费者拉取来源域 /ontology 并遇到限定引用
- **THEN** attrs 里有目标 scope/key，且按契约可从目标域最新发布解析

### Requirement: 悬空与私有引用被台账报出

每日台账 SHALL 报出 `dangling_edges`（本地端点不存在）、`dangling_cross_ref`（跨域端点不可解析或目标域归档）、`cross_ref_to_private_domain`（来源为公开域、目标为私有域）；`--strict` SHALL 判红。

#### Scenario: 归档导致悬空
- **WHEN** 目标域被归档，而来源域仍有指向它的边
- **THEN** 台账报 `dangling_cross_ref`
