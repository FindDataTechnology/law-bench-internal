# Spec Delta

## ADDED Requirements

### Requirement: 通道是闭集，外部套件通道须携带 runner 与套件版本

评测结论的「通道」SHALL 取闭集之一：`text`（本地 rubric 判官）、`data`（确定性数据检查）、`external-suite`（运行外部套件）。闭集外的通道 SHALL 被拒绝并列出闭集成员。
`channel=external-suite` 的记录 SHALL 额外携带 runner 标识（`runner_ref`）、runner 版本（`runner_version`）与所运行套件的 digest（记在尺子 digest 上）；任一缺失时写入 SHALL 被拒绝并点名缺项。

#### Scenario: 外部套件记录缺 runner 被拒
- **WHEN** 以 `channel=external-suite` 写入但未提供 runner 标识
- **THEN** 写入被拒绝并报「缺少运行器身份」

#### Scenario: 未知通道被拒
- **WHEN** 以 `channel=manual`（不在闭集内）写入
- **THEN** 写入被拒绝并列出闭集成员

### Requirement: 跨通道结论不得自动比较，须显式声明可比性

不同通道的结论 SHALL NOT 在未显式声明时被当作可比 baseline。系统 SHALL 在记录层保留通道标识，并在聚合/晋升时要求调用方显式声明跨通道比较；未声明时 SHALL 按通道分组，MUST NOT 混算。

#### Scenario: 未声明跨通道比较时分组
- **WHEN** 某对象同时有 `rubric-judge` 与 `external-suite` 结论且调用方未声明可比
- **THEN** 聚合按通道分组，不产生单一的跨通道通过率
