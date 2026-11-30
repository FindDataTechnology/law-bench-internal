# Spec Delta — bench-domain-estate

## MODIFIED Requirements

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
