# Proposal

## Why

知验台本体只有「实体 + 关系」两个一等公民，事件一直只是占位：foundation-v1 的 `event` 概念结构只有 `["occurred_at","kind"]`（`scripts/register_layered_templates.py:73`），fd-open-data 物化脚本的 `EVENT_TYPES = ["earnings-announcement","dividend"]` 只做声明闸不落库（`scripts/materialize_fd_open_data_ontology.py:79,300,489`），发布 manifest（shape 2，`fd_ontology_kernel/manifest.py:245-269`）与 wire 面无事件语义。「财报披露、分红」这类发生的事只能塞进普通实体 attrs 或另起炉灶，本体答不了「什么时候发生了什么、影响了谁」。

按「事件即对象（带起止时间的 object type + link）」的做法，把事件做成受约束的一等本体单元：模板 `event_types` 闭集 + 事件契约写闸 + 参与者关系 + 首个真域（eastmoney-disclosure-plan）真实物化，并把这套契约写进 Builder 建队队默认看到的知验台本体说明（蓝图：`paas-tide/product-blueprints/data-ontology.yaml` v9 三条 + `team-builder.yaml` v2 一条），供后续 tide + Builder 队按域并行改造所有领域。

## What Changes

- **模板**：schema 新增可选键 `event_types`（非空字符串列表、闭集；仅当 `entity_types` 含 `event` 时可声明；与 entity_types ∪ relationship_kinds 不相交）；`inheritance.EXTENSIBLE_KEYS` 加入 `event_types`（继承只增不减）；新增 `foundation-v2`：`concept_structures.event` 改为 `["event_type","occurred_at","ends_at"]`，`relationship_kinds` 追加 `actor_of`（entity → event）与 `affects`（event → entity）。
- **事件契约写闸**：新增 `src/bench/events.py::validate_event`——`attrs.event_type` ∈ 模板 `event_types`（VOCAB_OUT_OF_SET，带允许值），`attrs.occurred_at` 必填且 ISO-8601，`attrs.ends_at` 可选且 ≥ occurred_at，`external_key` 前缀 = `event:<event_type>:`，`attrs.payload` 可 dict；接入 `authoring._create_unit`、`authoring.authoring_create_units` 批量、`authoring_update_unit` 与提案箱 confirm 写路径（`proposals._write_through_kernel` 为非关系 lane 透传 `evidence.attrs`）。
- **首个真域物化**：`materialize_fd_open_data_ontology.py` 删本地 `EVENT_TYPES`、改读模板 `event_types`；用 `eastmoney-disclosure-plan`（42 家 A 股银行，2007 年至今的预约披露日历）物化真实事件单元（预约披露 / 变更 / 实际披露）并挂 `affects` / `actor_of` 关系，发布后 wire 按 `kind=event` 可拉取。
- **不做**：不新开 events 表；不在 manifest 加顶层 events 数组、不升 shape 2（事件就是 entities 流里 `kind=event` 的条目）；不把 event_type 做成 entity_type；不改 `authoring_events` 审计流语义；v1 不做状态投影 / 事件溯源、关系时间窗、事件因果边、action type。
- **跨仓**：Builder 建队队认知面（`team-builder.yaml` us-tb-ontology-event-aware）的实现在 paas-tide（建队本体资产 / 建队说明），不在本仓 tasks；由另开的 paas-tide change 承接。

## Capabilities

### New Capabilities

- `ontology-events`: 事件作为一等本体单元——模板 `event_types` 闭集与继承、`kind=event` 契约与写闸、参与者关系 `actor_of` / `affects`、发布与 wire 可见、首个真域物化。

### Modified Capabilities

（无——现有 `ontology-template` / `ontology-authoring` 的既有要求不改；事件层是新增能力。）

## Impact

- law-bench-internal：`src/bench/templates.py`（`_LIST_KEYS` 与 schema 校验）、`src/bench/inheritance.py`（`EXTENSIBLE_KEYS`）、新增 `src/bench/events.py`、`src/bench/authoring.py`（写入口）、`src/bench/proposals.py`（attrs 透传）、`scripts/register_layered_templates.py`（foundation-v2）、`scripts/materialize_fd_open_data_ontology.py`、测试。
- 兼容：不改 manifest shape 2 与 digest；不改既有模板实例；不含事件的域发布 digest 不变。
- 跨仓：paas-tide `product-blueprints/data-ontology.yaml` v9、`team-builder.yaml` v2 已落 story。