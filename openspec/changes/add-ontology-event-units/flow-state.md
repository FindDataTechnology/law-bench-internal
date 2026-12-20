# flow state for add-ontology-event-units

step1_clarify: done
step2_explore: done
step3_blueprint: done
step4_propose: done
step5_dispatch: done
step6_accept: running
step7_archive: pending
wave: backlog-1797765796607-cofnlf（worktree /Users/chengsishi/finddata/law-bench-internal-drive-ontology-event-wt，branch drive/add-ontology-event-units，base beaea72，harness doubao，7 卡：5 implement + review-verify + merge）

# 人拍板记录（写具体结论，不写「已确认」）
decision1_boundary: 2026-12-20 用户在本会话确认按「事件即对象」设计开工（原话「起」），并追加两条：① 事件机制要放到构造和优化智能体团队的智能体与团队（Builder 建队队 / team-builder）能意识和知道的地方——建队默认带的知验台本体资产与建队说明里写明事件契约；② 后面让 tide + 该智能体团队并行改造现有所有领域。主 change 落 law-bench-internal（openspec root）；Builder 认知面落 paas-tide（team-builder 蓝图 / 知验台本体资产）另行衔接。
decision3_blueprint: 2026-12-20 用户在本会话回复 yes，确认按蓝图草稿原文写入：paas-tide/product-blueprints/data-ontology.yaml v9（+3 故事 us-ont-event-units / us-ont-event-contract-gate / us-ont-event-first-domain）、team-builder.yaml v2（+1 故事 us-tb-ontology-event-aware）；无逐条修改。已落盘并通过 check-product-blueprint --strict（19/10 stories）。
decision4_scope: 2026-12-20 用户在本会话回复「做吧」，确认提案范围：本 change（law-bench-internal，capability `ontology-events`，7 条 requirement，tasks 4 组 14 项）只覆盖蓝图 3 条故事 us-ont-event-units / us-ont-event-contract-gate / us-ont-event-first-domain；us-tb-ontology-event-aware（Builder 建队队认知面）划范围外、另开 paas-tide change；openspec validate --strict 4/4 artifacts 通过。
decision6_merge: 待合并放行

## 澄清三句（step1）
- 领域名：知验台本体事件层（law-bench-internal · 知验台 ontology；联动 fd-open-data-protocol 的 event_types 词表与 paas-tide · team-builder 认知面）
- 要解决的问题：ontology 只有实体 + 关系，事件只是占位（foundation-v1 的 event 结构只有 occurred_at/kind；物化脚本 EVENT_TYPES 只校验不落库；manifest/wire 无事件语义）。补四样：① 模板新增闭集 event_types + 事件契约写闸（validate_event 接全部写入口）；② foundation-v2 补事件概念结构 + 参与者关系 actor_of / affects；③ 首个真域用 eastmoney-disclosure-plan 物化事件 unit 并走通发布 → wire 拉取（kind=event）；④ 把事件机制写进 Builder 建队队默认看的知验台本体资产 / 建队说明，让造队与优化队的智能体默认知道，供后续 tide + Builder 队并行改造所有领域。
- 明确不做什么：不新开 events 表、不在 manifest 加顶层 events 数组、不升 manifest shape 2；不把 event_type 做成 entity_type；不把 authoring_events 审计流当业务事件；不把参与者塞 attrs；v1 不做状态投影 / 事件溯源、关系时间窗、事件因果边、action type（列为后续）。