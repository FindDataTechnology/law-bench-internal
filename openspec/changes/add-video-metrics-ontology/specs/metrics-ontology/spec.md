# metrics-ontology

## ADDED Requirements

### Requirement: data-ontology 模板提供 metric 闭集结构

`data-ontology` 模板 MUST 支持 `metric` entity_type 与闭集 `concept_structures.metric`；已存在的模板版本 MUST
不可变，追加 `metric` 必须通过 `template_readiness.promote_template_via_gate` 升版。

#### Scenario: 模板升版

- **WHEN** 对已有 data-ontology 模板运行登记
- **THEN** 模板版本递增，`entity_types` 含 `metric`，`concept_structures.metric` 等于 `METRIC_STRUCTURE`；
  重复运行不再升版

### Requirement: video-metrics 子域幂等登记与发布

知验台 MUST 创建 `video-metrics` 作为 `data-ontology` 子域（path `data-ontology/video-metrics`），写入 4 个层概念、
24 个 `fd-caas.content.*` 指标与 37 条关系（17 条 metric→layer + 13 条派生指标 references，关系总数 37），
经 `authoring` 唯一写路径落库并通过 `distribution.publish_domain` 发布；重复运行 MUST 幂等（写入数 0、同版本同 digest）。

#### Scenario: 登记与幂等

- **WHEN** 在仅含 data-ontology 模板的测试库运行登记，再运行第二次
- **THEN** 首次返回 written={concepts:4, metrics:24, relationships:37}、publication.version=1、64 位 hex digest，
  domain.path=data-ontology/video-metrics；第二次 template.changed=false / domain.changed=false、written 全 0、
  同 publication.version 与 digest；dry-run 不写任何行且不建域；导出的 pull payload 含 28 entities / 37 relationships

### Requirement: 视频指标本体种子与覆盖策略

种子 MUST 完整包含 24 指标与 4 层概念；`engagement_rate` 的 formula 为
`(likes + comments + collects + shares) / views`，`data_source_verified_at` MUST 为 `null`；
`packs/coverage/policy.json` MUST 将 `video-metrics` 的 `metric` 与 `concept` 登记为 deliberate。

#### Scenario: 种子完整与覆盖口径

- **WHEN** 读取种子并计算 `video-metrics` 覆盖
- **THEN** 24 指标均含非空必填字段且 `attrs.metric_id` 与顶层一致；coverage deliberate.count=28、denominator=0、ratio=null
