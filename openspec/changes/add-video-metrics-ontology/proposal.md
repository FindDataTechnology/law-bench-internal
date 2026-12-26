# Proposal

## Why

知验台是专门的 Ontology 系统，但 `data-ontology` 模板只有 dataset/entity/field/concept，没有 `metric` 语义；
视频内容闭环的 24 项指标此前硬编码在 fd-caas 代码里，跨系统无法保证口径一致，Agent 和用户都需要读代码才能
知道指标的定义、公式、来源与边界。第一版视频指标本体应发布到知验台，fd-caas 改为消费发布版本。

## What Changes

- `data-ontology` 模板新增 `metric` closed-vocabulary entity_type（`concept_structures.metric`），经
  `template_readiness.promote_template_via_gate` 追加不可变版本。
- 新增 `video-metrics` 子域（`parent_key="data-ontology"`，path `data-ontology/video-metrics`，复用
  `dataset-entity-declaration` ruler）；种子 `data/ontology/video_content_metrics.json` 含 4 个层概念 +
  24 个 `fd-caas.content.*` 指标 + 37 条关系。
- 经 `authoring` 幂等写入、`distribution.publish_domain` 发布，导出 fd-caas distribution pull payload。
- `packs/coverage/policy.json` 将 `video-metrics` 的 metric/concept 声明为 deliberate（自建业务口径）。
- 新增 `src/bench/video_metrics_ontology.py`、`scripts/register_video_metrics_ontology.py` 与
  `tests/test_video_metrics_ontology.py`；更新 `docs/industry-ontology.md`。

## Non-Goals

- 不声称平台真实抓取已验证：24 指标 `data_source_verified_at` 当前为 `null`。
- 不在知验台实现来源分级过滤逻辑；只在本体层声明 `trust_levels` / `excluded_sources`。
