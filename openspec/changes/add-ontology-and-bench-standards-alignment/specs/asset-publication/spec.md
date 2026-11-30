# Spec Delta

## ADDED Requirements

### Requirement: 外部来源资产须携带许可、来源与上游钉定，并纳入 digest

来自外部来源的 `gold-set` / `eval-suite` 资产在发布前 SHALL 携带：许可类型、来源（仓库/版本/提交或发布日期）、upstream-pin。SHA 必须把这三项纳入 content-only digest，使两份“同名不同许可/不同上游”的资产 digest 不相等。
缺任一项时发布 SHALL 被拒绝并点名缺项，MUST NOT 发布一份来历不明的资产。

#### Scenario: 缺许可拒绝发布
- **WHEN** 发布一份没有许可类型的外部 `gold-set`
- **THEN** 发布被拒绝并报「缺少许可」，不产生发布版本

#### Scenario: 上游钉定进入 digest
- **WHEN** 同一内容但 upstream-pin 不同的两份资产分别发布
- **THEN** 两次发布的 digest 不相等，可被消费者区分

### Requirement: 平台自有来源的资产不受外部来源约束

许可/来源/上游钉定 SHALL 只对 `authority: external` 的资产强制。平台自有（`authority: platform`）资产的既有发布流程 SHALL 保持不变，MUST NOT 因本要求被拒绝或被追加必填字段。

#### Scenario: 平台自有资产照常发布
- **WHEN** 发布一份平台自有的 `ruler-set`
- **THEN** 发布成功，不要求许可或上游钉定字段
