# Tasks

## 1. 模板与词表

- [ ] 1.1 `src/bench/templates.py`：`_LIST_KEYS` 增 `event_types`（可选键；非空 list[str]；仅 `entity_types` 含 `event` 时可声明；与 entity_types ∪ relationship_kinds 不相交，重词被拒）；单测覆盖正例与 3 个负例。**acceptance**：带重词或无 event 却声明 event_types 的模板校验失败并点名。
- [ ] 1.2 `src/bench/inheritance.py`：`EXTENSIBLE_KEYS` 加 `event_types`（父子合并去重、只增不删）；单测：子模板增补生效、删父项被拒。**acceptance**：合并后有效词表 = 父 ∪ 子。
- [ ] 1.3 `scripts/register_layered_templates.py`：新增 `foundation-v2`（`concept_structures.event = ["event_type","occurred_at","ends_at"]`；`relationship_kinds` 追加 `actor_of`、`affects`）；登记脚本可重放幂等。**acceptance**：注册后 foundation-v2 可读、机检通过。
- [ ] 1.4 域模板 re-anchor：对需要事件层的域（fd-open-data-ontology 等）用 `scripts/reanchor_domain_template.py` 切到 foundation-v2 并声明 `event_types` 闭集。**acceptance**：reanchor 后 `_vocabulary(conn, domain, "event_types")` 非空。

## 2. 事件契约写闸

- [ ] 2.1 新增 `src/bench/events.py::validate_event(conn, *, domain_key, external_key, attrs)`：event_type ∈ 模板 event_types（`VOCAB_OUT_OF_SET` + 允许值；模板缺 event_types 点名）、occurred_at 必填 ISO-8601、ends_at 可选且 ≥ occurred_at、external_key 前缀 `event:<event_type>:`、payload 若在必为 dict。**acceptance**：`tests/test_events.py` 正例 1 + 负例 5 全绿。
- [ ] 2.2 接入 `authoring._create_unit`、`authoring_create_units` 批前循环、`authoring_update_unit`（kind == "event" 时调 validate_event，写前拒绝、DB 无行）。**acceptance**：三个入口写非法 event 均 raise 且 `knowledge_units` 无新行。
- [ ] 2.3 `proposals._write_through_kernel` 非关系 lane：kind == "event" 时从 `evidence["attrs"]` 取 dict 透传 `authoring_create_unit`；确认后走同一 validate_event 闸。**acceptance**：提案 confirm 的 event unit attrs 完整（非空壳）；非法 attrs 的提案 confirm 被拒。
- [ ] 2.4 单测：`tests/test_events.py`、`tests/test_proposals_event_attrs.py`（或并入既有 proposals 测试）。**acceptance**：pytest 绿。

## 3. 首个真域物化（eastmoney-disclosure-plan）

- [ ] 3.1 `scripts/materialize_fd_open_data_ontology.py`：删本地 `EVENT_TYPES` 常量与常量比对，`assert_event_types_closed` 改从模板 `event_types` 读闭集。**acceptance**：源码无 `EVENT_TYPES`；模板词表变化即影响闸。
- [ ] 3.2 事件物化：把披露日历行映射为 kind=event unit（event_type 在闭集内，attrs 含 event_type / occurred_at / 可选 ends_at / payload），并建 `affects`（event → stock）与 `actor_of`（organization → event）关系；重复灌入幂等。**acceptance**：物化条数 = 源事件数；再跑一次不新增行。
- [ ] 3.3 发布 → wire：发布 fd-open-data-ontology 新版；wire `GET .../bench-ontology/{domain}/entities?kind=event` 非空；manifest shape_version=2、header 键集不变；旧域 digest 不变。**acceptance**：上述四项在一次性库/真库实测记录。
- [ ] 3.4 真数据复核：核对一条真实披露事件（如 600519 或任一银行）从源 → event unit → wire 的可追溯性。**acceptance**：给出 event external_key 与对应源行。

## 4. 收尾

- [ ] 4.1 `openspec validate add-ontology-event-units --strict` + 全量 pytest。**acceptance**：两条命令 rc=0。
- [ ] 4.2 `docs/industry-ontology.md` 增「事件层」一节：事件契约、event_types 闭集、写闸、actor_of/affects 关系、manifest 形态。
- [ ] 4.3 跨仓遗留登记：paas-tide team-builder 认知面（us-tb-ontology-event-aware）→ 另开 paas-tide change（不在本 change 实现）。

## Workflow follow-up

- 先 1.x 再 2.x（模板词表就位才谈写闸）；3.x 依赖 1.4 与 2.x 全绿。
- 域 re-anchor 涉及多个域时逐个跑，一个域不通过不阻塞其余。