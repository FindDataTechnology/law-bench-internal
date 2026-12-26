# Design

- `metric` 是 data-ontology 模板的闭集结构（`METRIC_STRUCTURE`），必填关键字段：metric_id/key/name/layer/
  definition/formula/unit/grain/window/sources/owner/polarity/threshold_policy/aggregation/rounding/
  null_semantics/trust_levels/excluded_sources/comparable_dimensions/caveats/status/definition_version/
  definition_reviewed_at/data_source_verified_at/code_binding/ontology_version/order。
- `video-metrics` 必须是 `data-ontology` 子域，模板的 `dataset-entity-declaration` ruler 才能在当前 scope 解析；
  根域 `data-ontology` 缺失时登记函数自动创建。
- 写路径全部走 `authoring` 内核；发布走 `distribution.publish_domain`（同 digest 幂等）；导出 payload 与
  `GET /api/v1/distribution/{domain_key}/ontology` 形状一致。
- 关系：24 条 metric→layer `references` + 13 条派生指标→输入指标 `references` = 37 条。
