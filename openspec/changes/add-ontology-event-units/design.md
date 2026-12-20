# Design

## Context

- 现有模型：knowledge unit = `kind + external_key + body + attrs + tier + 来源`；`kind` 是否合法由域锚定模板的 `entity_types` / `relationship_kinds` 闭集把（`authoring._gate_kind`，`src/bench/authoring.py:164`）；模板 schema 的 `_LIST_KEYS` 只有四类词表（`templates.py:57`），继承合并的 `EXTENSIBLE_KEYS = ("entity_types","relationship_kinds")`（`inheritance.py:25`）。
- 事件现状：foundation-v1 的 `entity_types` 已有 `event`，但 `concept_structures.event = ["occurred_at","kind"]`（`scripts/register_layered_templates.py:73`，`kind` 还是占位名）；`relationship_kinds` 只有 4 条（part_of / member_of / about / located_at）；物化脚本本地硬编码 `EVENT_TYPES = ["earnings-announcement","dividend"]`（`materialize_fd_open_data_ontology.py:79`），`assert_event_types_closed` 只校验 `event_type_declarations`（:387-398、:489），不入库、不建边、不进 manifest。
- 发布：`build_manifest` 按模板 `entity_types` 把 unit 枚举进 `entities`（`distribution.py:215-301`），entry 含 `kind/external_key/body/attrs/tier`；`fd_ontology_kernel.manifest.normalize_payload_v2` 只认 7 个顶层键（`manifest.py:245-269`）——多塞 header 键会被 canonical 化丢掉。wire `bench_pull.projection.list_entities(kind=...)` 已按 kind 过滤且透传未知 attrs 键。
- 写入口：`authoring._create_unit`（:275）、`authoring_create_unit`（:363）、`authoring_create_units`（:615）、`authoring_update_unit`（:689）、`proposals._write_through_kernel`（`proposals.py:675`，非关系 lane 在 :730-737 调 `authoring_create_unit` **不传 attrs**）。

## Goals / Non-Goals

**Goals**：`kind=event` 成为受约束的一等单元；模板 `event_types` 闭集（含继承）；契约写闸覆盖全部写入口（含提案箱）；参与者用 `actor_of`/`affects` 边；首个真域 `eastmoney-disclosure-plan` 物化并发布→wire 可拉取；不改 manifest shape 2 与既有 digest。

**Non-Goals**：独立 events 存储 / manifest 顶层 events 数组；把 event_type 做成 entity_type；改 `authoring_events` 审计流语义；状态投影 / 事件溯源、关系时间窗、事件因果边、action type；Builder 认知面实现在 paas-tide（另开 change）。

## Decisions

**D1 事件即对象：`kind="event"` 的普通 knowledge unit。** 理由：kernel 一条写路径 + 同事务配对 `authoring_events` + 闭集词表 + content digest + 跨域引用全部复用；新开 events 表要做第二套身份/校验/提案/发布。与 header「entity_types 含 event」天然兼容：`build_manifest` 枚举 `entity_types` 时事件自动进 `entities`，manifest 不动。`external_key` 统一为 `event:<event_type>:<自然键>`，沿用 kind 前缀惯例。

**D2 `event_types` 放模板 schema，不进 manifest header。** 理由：`normalize_payload_v2` 固定 7 键，加 header 键要么被丢要么升 shape 3（要动 golden digest + wire 契约）。事件条目自带 `attrs.event_type`，消费方看得到实际用到的类型。校验：可选键；非空 list[str]；仅 `event_types` 与 entity_types ∪ relationship_kinds 不相交；仅 `entity_types` 含 `event` 时可声明；`EXTENSIBLE_KEYS` 加 `event_types`（继承只增不减，同 entity_types）。

**D3 契约写闸是 attr 级校验，放 surface，不放 kernel。** 沿用 crosswalk / standard_alignment 先例：kernel 的 `Vocabulary.require(vocab_name, kind)` 只管 kind。新增 `src/bench/events.py::validate_event(conn, *, domain, external_key, attrs)`：
- `attrs.event_type` 必填，∈ 模板有效 `event_types`（用 `Vocabulary` 同款错误码 `VOCAB_OUT_OF_SET` + allowed 列表；模板无 `event_types` 直接点名）；
- `attrs.occurred_at` 必填，`datetime.fromisoformat`（兼容 `Z`）可解析（date / datetime 均可）；
- `attrs.ends_at` 可选，可解析且 ≥ occurred_at；
- `external_key` 前缀 == `event:{event_type}:`；
- `attrs.payload` 若在必为 dict。

接入点（全部写入口）：`authoring._create_unit`、`authoring_create_units` 批前循环（`_gate_kind` 旁）、`authoring_update_unit`、`proposals._write_through_kernel`（非关系 lane 改为从 `proposal["evidence"]["attrs"]` 取 dict 透传给 `authoring_create_unit`，再经同一闸）。

**D4 参与者边进 foundation-v2。** `relationship_kinds` 追加 `actor_of`（entity → event）与 `affects`（event → entity）；`located_at` 原就注释 `organization / event -> place`。角色不塞 attrs（关系才有端点校验、跨域引用、遍历）。foundation-v2 另把 `concept_structures.event` 改成 `["event_type","occurred_at","ends_at"]`（`kind` 占位名弃用）。已有模板实例不动，按需用 `scripts/reanchor_domain_template.py` 再锚定到 v2 / 声明 `event_types`。

**D5 物化改读模板词表。** `materialize_fd_open_data_ontology.py` 删本地 `EVENT_TYPES` 与 `assert_event_types_closed` 的常量比对，改从域模板 `event_types` 读闭集；`eastmoney-disclosure-plan`（42 家 A 股银行，2007 至今，字段 first_appoint_date / change_date / actual_publish_date / plan_status）产出事件 unit + `affects`（→ stock）/ `actor_of`（organization → event）关系；同源重复灌入保持幂等（沿用 `(kind, external_key)` 幂等身份）。

**D6 不改 manifest / digest。** `shape_version` 仍 2；不含事件的域 digest 不变；事件域发布后 `entities` 只是多出 `kind=event` 条目。wire 不用改（`list_entities(kind=...)` 已支持）。

**D7 Builder 认知面跨仓。** `team-builder.yaml` 的 us-tb-ontology-event-aware 讲「建队链的 bench 声明块本体说明含事件层契约」——实现在 paas-tide（建队本体资产/说明与建队校验），本仓不做 tasks；另开 paas-tide change 承接，避免把两仓任务混在一个 change 里。

## Risks / Trade-offs

- `event_types` 与既有 `concept_structures` 都不被现写路径强制——写闸只在 events.py 里做，若有人绕过 authoring 直写 kernel，靠 kernel 的 `entity_types` 仍可写 kind=event（无 attrs 校验）。缓解：接受（与 crosswalk 一致）；直写路径本就不是产品面。
- 提案 confirm 透传 attrs 是行为变化（此前非关系 lane 不落 attrs）：只对 `kind == "event"` 透传并过闸，其余 lane 不动。
- foundation-v2 是新版本而非就地改：只影响显式 re-anchor / 新实例化的域；旧域在 re-anchor 前写 kind=event 会因缺 `event_types` 被闸拒（符合预期：先声明词表）。
- `eastmoney-disclosure-plan` 事件字段与「预约/变更/实际披露」的 event_type 命名要在物化时定稿（进 `event_types` 闭集，之后只增不删）。

## Verification

- 单测：`tests/test_events.py`（正例 + 越界 event_type / 缺 occurred_at / ends_at 倒挂 / 前缀不符 / 无 event_types 模板 的负例）；templates 与 inheritance 的 event_types 校验测试；proposals 透传测试。
- 真库/一次性库：物化 → 发布 → `build_manifest` 断言 entities 含 kind=event、shape_version=2 → wire `list_entities(kind=event)` 非空；旧域 digest 不变。
- `openspec validate add-ontology-event-units --strict`、全量 pytest。