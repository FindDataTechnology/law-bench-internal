# Spec Delta — domain-lifecycle

## ADDED Requirements

### Requirement: 模板再锚定必须显式且保守

域 SHALL 能显式再锚定到更新的模板版本；再锚定 MUST 校验目标版本存在、版本号大于当前、且目标模板词汇是当前词汇的超集；不满足 MUST 拒绝。再锚定 SHALL 需要非空 actor，并返回再锚定前后的模板名/版本对照。

#### Scenario: 超集才允许
- **WHEN** 目标模板缺少当前模板已用到的某个 entity_type
- **THEN** 再锚定被拒绝，域保持原版本

#### Scenario: 版本只能前进
- **WHEN** 请求把域锚回旧版本
- **THEN** 被拒绝

#### Scenario: 再锚定后闸门使用新词汇
- **WHEN** 再锚定到 v4 后向域写入 v4 新增的 relationship kind
- **THEN** 写入被接受（authoring 读的是锚定模板）
