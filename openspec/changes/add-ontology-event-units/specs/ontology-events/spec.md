# Spec Delta — ontology-events

## Purpose

事件是一等本体单元（kind=event）：有闭集类型、合法时间、参与者关系，以及与实体相同的写闸、发布与消费语义；不新开存储或第二套写路径。

## ADDED Requirements

### Requirement: 事件以 kind=event 的本体单元表达

系统 SHALL 以 `kind="event"` 的 knowledge unit 表示业务事件；事件 SHALL 与实体共享同一身份（external_key）、tier、来源、版本、发布与审计语义，MUST NOT 另建事件表或第二套写路径。事件的 `external_key` SHALL 形如 `event:<event_type>:<自然键>`，其 `<event_type>` SHALL 等于 `attrs.event_type`。

#### Scenario: 合法事件写入并发布可读
- **WHEN** 写入 kind=event、external_key=`event:earnings-announcement:600519:2026-12-18`、attrs 含 event_type 与 occurred_at 的单元并发布
- **THEN** 写入成功、`authoring_events` 有配对变更记录；manifest 的 entities 含该条目（attrs 原样）；wire 按 `kind=event` 可读到它

#### Scenario: 键前缀与 event_type 不一致被拒
- **WHEN** external_key=`event:dividend:600519:2025-06-20` 但 attrs.event_type=`earnings-announcement`
- **THEN** 写前被拒并点名「key 前缀与 event_type 不一致」

### Requirement: 事件时间与字段契约

kind=event 的单元 SHALL 带 `attrs.event_type`（必填）与 `attrs.occurred_at`（必填，ISO-8601 date 或 datetime）；`attrs.ends_at` SHALL 可选，若在 MUST ≥ occurred_at；`attrs.payload` 若在 MUST 是 JSON object。缺项或非法 MUST 在写入前拒绝，错误点名具体字段；被拒写入 MUST NOT 留下 `knowledge_units` 行。

#### Scenario: 缺 occurred_at 被拒
- **WHEN** kind=event 单元缺 `attrs.occurred_at`
- **THEN** 写前被拒并点名 occurred_at，`knowledge_units` 无新行

#### Scenario: ends_at 早于 occurred_at 被拒
- **WHEN** `attrs.ends_at` 早于 `attrs.occurred_at`
- **THEN** 写前被拒并点名 ends_at

#### Scenario: 只给 occurred_at 通过
- **WHEN** 只给 occurred_at、无 ends_at 的合法事件
- **THEN** 写入成功

### Requirement: 模板 event_types 闭集词表与继承

模板 schema SHALL 可选声明 `event_types`（非空字符串列表）；仅当该模板的 `entity_types` 含 `event` 时 SHALL 允许声明；`event_types` MUST NOT 与 entity_types ∪ relationship_kinds 有交集。`event_types` SHALL 参与模板继承且只增不删。写入 kind=event 时 `attrs.event_type` SHALL 属于该域锚定模板的有效 `event_types`；越界 MUST 以错误码 `VOCAB_OUT_OF_SET` 拒绝并列出允许值；模板未声明 `event_types` 时 MUST 拒绝 kind=event 写入并点名缺词表。

#### Scenario: 越界 event_type 被拒并列出允许值
- **WHEN** 模板 event_types 闭集为 [earnings-announcement, dividend]，写入 attrs.event_type=`merger` 的 event
- **THEN** 被拒，错误码 VOCAB_OUT_OF_SET，附允许值列表，DB 无行

#### Scenario: 未声明 event_types 的模板拒绝事件
- **WHEN** 域锚定模板没有 event_types 或其为空
- **THEN** kind=event 写入被拒并点名模板缺 event_types

#### Scenario: 继承只增不删
- **WHEN** 子模板 extends 父模板并在 event_types 增补一项
- **THEN** 有效词表为父子并集；子模板试图删父项被拒

#### Scenario: 重词被拒
- **WHEN** 模板声明的 event_types 与 entity_types 或 relationship_kinds 出现同名词
- **THEN** 模板校验被拒并点名冲突词

### Requirement: 参与者以关系边表达

foundation-v2 SHALL 声明 `actor_of`（entity → event）与 `affects`（event → entity）关系种类；参与者 MUST 用关系 unit 表达，MUST NOT 塞入事件 attrs。关系端点 SHALL 沿用既有端点校验（本地活单元或合法跨域限定引用）。

#### Scenario: actor_of / affects 写入成功
- **WHEN** 对一条 event 写 `actor_of`（organization→event）与 `affects`（event→本域或限定跨域实体）
- **THEN** 两条关系写入成功并可被发布与遍历

#### Scenario: 端点不存在被拒
- **WHEN** affects 的端点是本地不存在的 key
- **THEN** 写前被拒（沿用既有端点校验）

### Requirement: 事件写闸覆盖所有写入口

系统 SHALL 在 `authoring._create_unit`（含 update）、`authoring_create_units` 批量、以及提案箱 confirm 的写入路径上执行同一 `validate_event` 闸；经提案箱 confirm 的 event 提案 SHALL 保留 `evidence.attrs` 落库并过同一道闸；任何入口的不合法事件 MUST 写前拒绝且 DB 不留行。

#### Scenario: 提案箱确认的 event 带 attrs 落库
- **WHEN** 一条 evidence 带 attrs（event_type 与 occurred_at）的 event 提案被 confirm
- **THEN** 生成的 unit attrs 完整（不是只有 body），并通过事件写闸

#### Scenario: 任何入口的非法事件都落不了库
- **WHEN** 经 authoring_create_unit / authoring_create_units / 提案 confirm 写入缺 occurred_at 的 event
- **THEN** 三个入口均写前拒绝，`knowledge_units` 无新行

### Requirement: 事件走同一发布与消费流

发布 manifest 的 `entities` SHALL 包含 `kind=event` 的条目（attrs 原样）；manifest `shape_version` SHALL 保持 2，header 键集不变；wire 实体列表 SHALL 支持按 `kind=event` 过滤；不含事件的域发布 digest SHALL 不变。

#### Scenario: 发布含事件
- **WHEN** 某域有 kind=event 单元并发布
- **THEN** manifest 的 entities 含该条目且 attrs 有 event_type / occurred_at；shape_version 仍为 2

#### Scenario: wire 按 kind 过滤
- **WHEN** wire 调 `GET .../bench-ontology/{domain}/entities?kind=event`
- **THEN** 返回事件条目，关系 from_key/to_key 可解析

### Requirement: 首个真域事件物化（eastmoney-disclosure-plan）

物化脚本 SHALL 从模板 `event_types` 读取闭集（MUST NOT 保留本地硬编码 `EVENT_TYPES`）；SHALL 将 `eastmoney-disclosure-plan` 的披露日历行物化为 event 单元（event_type 在闭集内）并挂 `affects` / `actor_of` 关系；灌入 SHALL 幂等（同源重复灌入不新增版本或行）。

#### Scenario: 物化条数与源事件数一致
- **WHEN** 跑 fd-open-data-ontology 的事件物化
- **THEN** 事件单元数等于源事件数，全部过写闸

#### Scenario: 重复灌入幂等
- **WHEN** 对同一源再跑一次物化
- **THEN** 不新增行或版本

#### Scenario: 闭集唯一来源是模板
- **WHEN** 检查脚本源码
- **THEN** 无 `EVENT_TYPES` 本地常量；词表来自模板 `event_types`