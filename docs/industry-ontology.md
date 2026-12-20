# 行业本体对齐与许可台账（知验台）

本文件是「我们声称对齐了哪些公开本体」的唯一人读台账；机读读数是
`scripts/standard_alignment_coverage.py`（单域）与 `scripts/bench_estate_ledger.py --coverage`
（全域）。对外宣称 SHALL 由台账派生，禁手写。

## 已加载的公开本体（`standards` 域，2026-11-30）

| 标准 | 版本 | 许可 | 取数来源 | 规模 |
|---|---|---|---|---|
| schema.org | 当前 | Apache-2.0 | schemaorg 数据 | 类型约 900+（`schemaorg_types.json`） |
| FIBO | — | MIT | EDM Council | 金融类 `fibo_instruments.json` |
| LKIF-Core | — | 见仓库 LICENSE | ESTRELLA | `lkif_classes.json` |
| Akoma Ntoso | — | OASIS | OASIS LegalDocML | `akoma_ntoso.json` |
| ACTUS | — | CC-BY-SA-4.0 | ACTUS 字典 | 32 合约类型 + 124 术语 |
| UBL | 2.x | OASIS | UBL 实体清单 | 2221 实体 |
| EU Core Business | 2.2.0 | CC BY 4.0 | SEMICeu/Core-Business-Vocabulary | 2 classes + 4 properties |
| EU Core Person | 2.1.2 | CC BY 4.0 | SEMICeu/Core-Person-Vocabulary | 3 classes + 9 properties |
| EU Core Location | 2.1.1 | CC BY 4.0 | SEMICeu/Core-Location-Vocabulary | 1 class + 8 properties |
| EU Core Public Organisation | 2.1.2 | CC BY 4.0 | SEMICeu/CPOV | 4 classes + 5 properties |
| EU Core Public Service | 3.2.0 | CC BY 4.0 | SEMICeu/CPSV-AP | 6 classes + 16 properties |
| ISO 20022 | pain.001.001.09 / pacs.008.001.08 / camt.053.001.08 | ISO 20022 免费使用（只存结构） | iso20022.org XSD | 3 报文（结构：根元素+一级子元素名） |
| FD-Glossary（自建） | 2026-12-01 | platform-built | 本仓 `glossary.json` | 40 术语（12 家族 + 28 类型，中英标签） |
| ISO 3166-1 | — | 公开数据 | lukes/ISO-3166-Countries | 249 国家 |
| GB/T 2260 | 2017 | WTFPL | ramwin/china-public-data | 31 省（键加 `p` 前缀防撞） |
| GB/T 4754 | 2017 | 公开分类数据 | ramwin/china-public-data | 1699 行业（含 1358 part_of） |

### 自建（无开源机器可读本体，`authority: platform`，显式声明）

| 标准 | 依据 | 说明 |
|---|---|---|
| GB 32100 | GB 32100-2015 公开算法 | 统一社会信用代码校验器 `src/bench/gb32100.py` + 词表 |
| GB/T 19488 | 电子政务数据元结构 | 结构参照国标，正文自建，**不声称对齐标准正文** |
| JR/T | 金融数据元结构 | 同上 |

### 受限/未取（只允许 crosswalk 或声明 deliberate）

- **UNSPSC / GS1**：正文付费授权，不 embed；我们的 `item`/`account` 若对其映射，只建映射行。
- **ISO 20022**：官方 XSD 可免费下载（`iso20022.org`）；我们只存结构（报文 id/根元素/一级元素名），不 embed schema 正文。已登记并可对齐（`payment~pacs.008`、`invoice~pain.001`、`account~camt.053`，relation=`related`）。

## 对齐方式

每个对齐是 `standard-alignment` KU，键为 `<type>:<entity_key>#<standard>:<term>`，attrs 带
`standard/term/relation/confidence/evidence{source,quote}`；覆盖率只统计 state=`aligned`
（低置信/过期/标准未登记都不算），`deliberate`（有意不对齐，带理由）单独计，不并入缺口。

## 重跑（幂等）

```bash
# 1) 取 EU Core 词表（任一版本）→ 我们的 JSON
uv run python scripts/fetch_eu_core_vocab.py --ttl core-person-ap.ttl \
  --standard EU-Core-Person --namespace http://data.europa.eu/m8g/ \
  --source-url <upstream url> --edition 2.1.2 --out data/standard_alignment/eu_core_person.json
# 2) 灌入（在 law-bench pod 内执行；data/ 与脚本要一并拷进 /app）
python /app/scripts/load_standard_library.py --domain standards
# 3) 发布（按 digest 幂等）
python -c "..."  # distribution.publish_domain(domain_key='standards')
```

## 跨域引用（change cross-domain-links，2026-12-01）

关系端点可以是本地键（`stock:600519`）或限定跨域引用 `<domain>/<key>`（如 `finance/stock:600519`）。
`/` 不出现在任何既有键里，所以含 `/` 即限定引用；域前缀必须是已存在的 `domains.key`
（解析器：`src/bench/cross_ref.py`，纯函数）。

写入校验（`authoring_create_relationship`）：两端都必须可解析——本地端点须是本域活单元或待审提案，
跨域端点须在**存在且未归档**的目标域中是活单元/待审提案；否则拒绝。历史关系从未校验，
台账 `bench_estate_ledger` 报 `dangling_edges` / `dangling_cross_ref` / `cross_ref_to_private_domain`（`--strict` 红）。

发布形态：关系 `attrs` 在限定引用时携带 `from_scope`/`to_scope`（本地键不写，保持跨域内容 digest 一致）；`from_key/to_key` 原样（可含前缀）。
消费者解析规则：在同一拉取时点、到目标域的**最新发布**解析；跨域边不隐式携带目标域内容。
`/ontology` 形状与 shape_version 不变。

## finance 业务图（change deepen-finance-graph，2026-12-01）

finance 域的 6433 条关系来自 canonical `entity_relationships`（真数据，端点全部可解析）：

| 边 | 数量 | 端点 |
|---|---|---|
| stock -belongs_to-> industry | 5202 | industry 32（GICS/申万，`industry:<code>`） |
| fund -managed_by-> person | 696 | 基金经理 463（`person:<code>`） |
| fund -issued_by-> organization | 384 | 发行人 87（`org:<code>`） |
| fund -tracks-> index | 143 | 复用 `index:<code>` instrument |
| stock -traded_on-> exchange / crypto -traded_on-> exchange | 14 | `venue:<code>`（NASDAQ/BINANCE/XNAS） |
| stock -listed_as-> exchange | 6 | `venue:<code>`（美股上市关系） |

- 模板：finance-market **v5**（v4 含 entity_types += industry/exchange、relationship_kinds +=
  belongs_to/managed_by/tracks/traded_on；v5 追加 listed_as），域用
  `scripts/reanchor_domain_template.py` 显式再锚定（前进 + superset + actor 必填）。
- 多资产补充（change multi-asset-trading 3.4）：8 只加密币 instrument（`crypto:<code>`，
  exchange=BINANCE）、NASDAQ/BINANCE 两个 venue 端点、14 条 traded_on + 6 条 listed_as。
- 端点 person/organization 物化时对齐 schema.org（Person/Organization）；industry/exchange 无公开本体，
  按 kind 记 deliberate。覆盖率分母 6666→7216（+550 有本体端点），比值维持 ~99.7%。
- 重跑：`python scripts/seed_finance_relations.py --domain finance [--dry-run]`（幂等；缺端点跳过并报告）。
- 发布 finance v3 `d6e45122ce`，manifest 0.15→0.34MB。

## 覆盖率唯一口径（change bench-truthful-coverage）

覆盖率只有一个出口函数：`src/bench/coverage_view.py::domain_coverage`。
分母 = 模板 `entity_types` 的实体单元，**排除**关系 kind、`standard`/`standard-alignment`/`crosswalk`、
以及已作为 typed asset 发布的 kind（如 finance 的 `fact`）。`/api/v1/distribution/{domain}/standards`、
`bench_estate_ledger --coverage`、控制台都读它，同一域同一时刻三个出口数字必须相等。

「有意不对齐」（deliberate）登记在 `packs/coverage/policy.json`，粒度是 **kind**，每条必须带理由；
deliberate 的单元既不进分母也不进缺口，出口单列数量。真缺口不会被 deliberate 吞掉。

实测（2026-12-01，sha-2d3c3d9 部署后）：

| domain | aligned/denominator | ratio | deliberate |
|---|---|---|---|
| erp | 18/18 | 100% | 27 |
| gov | 20/20 | 100% | 3 |
| legal | 91/133 | 68.4% | 4986（clause） |
| finance | 6647/6666 | 99.7% | 0（19 个指数是诚实缺口） |
| fd-observatory | 0/0 | n/a（自建本体） | 166 |
| standards | 6090/6093 | 99.95% | 0 |
| data-ontology | 0/2 | 0% | 0 |

## 读数（2026-11-30 真库）

`bench_estate_ledger.py --coverage legal,gov,erp`：legal 91/5119、gov 20/23、erp 18/45。
`standards` 域 `standard-alignment` 6044 条，`standard` 16 个。分母口径：模板
`entity_types` 里的单元总数；分子：state=`aligned` 的实体数。

## 金融域真实实例（2026-12-01）

`data/finance/instruments.json` 是从 canonical `entities`（guangzhou-xinru `fd_open_data`）导出的快照：
stock 5598 / fund 1049 / index 19（共 6666；上游 canonical 另 3395 行是 `<code>#<id>` 的重复行，导出时按 (type,code) 去重）。`scripts/seed_finance_instruments.py` 幂等灌入
finance 域（kind=`instrument`，键 `<type>:<code>`——143 个代码在 stock 与 fund 间重名，必须带类型前缀），
按类型对齐 FIBO：stock→EquityInstrument、fund→PackagedFinancialProduct；指数有意不对齐。
发布 finance **v2 digest `a8f7175a66`**；覆盖率 6647/6666（指数 19 个有意不对齐）。持仓/position 无数据源，未建。

重建：`export_sql` 见 `instruments.json` 的 `_provenance`；然后
`python scripts/seed_finance_instruments.py --domain finance [--dry-run]`。

## 事件层（change add-ontology-event-units，2026-12-20）

事件是普通知识单元（`kind="event"`），与实体走同一存储/发布/消费链路，只是多了内容契约：

- **契约**：`attrs.event_type`（闭集内）、`attrs.occurred_at`（必填 ISO-8601，日期可到日粒度）、
  `attrs.ends_at`（可选，不得早于 `occurred_at`）、`attrs.payload`（可选，若在必为 dict）；
  `external_key` 前缀必须是 `event:<event_type>:`。
- **闭集 `event_types`**：写在模板 schema 的 `event_types`（仅当 `entity_types` 含 `event` 时可声明，
  非空 list[str]，与 entity_types/relationship_kinds 不相交）。子模板经 `inheritance.EXTENSIBLE_KEYS`
  只增不删地合并父模板词表。物化脚本不保留本地闭集常量：`build_plan` 读计划声明的 `event_types`，
  `_materialize` 在写库前重读已锚定域模板的 `event_types`（`events.event_types`）再判闸——
  模板词表变了闸就跟着变。
- **写闸**：`src/bench/events.py::validate_event` 校验契约与闭集（越界返回 `VOCAB_OUT_OF_SET`
  并列出允许值；模板无 `event_types` 点名拒绝）。三个写入口（`authoring_create_unit`、
  `authoring_create_units` 批前、`authoring_update_unit`）与提案确认落库（`proposals` 的 event
  非关系 lane，透传 `evidence.attrs`）都必须过这道闸，非法写入在落库前拒绝、不留行。
- **参与者关系**：`actor_of`（主体 → 事件，如 `organization:bank-601398` → event）与
  `affects`（事件 → 受影响实体，如 event → `stock:601398`）；两者都在模板 `relationship_kinds`
  闭集内（foundation-v2 已声明），与普通关系一样发布、可遍历。
- **manifest 形态**：事件与实体/关系同处 shape_version=2 的 manifest；顶层键集固定
  （`domain/template_name/template_version/entity_types/relationship_kinds/entities/relationships`），
  `shape_version` 存在发布行旁、不进 manifest；`entity_types` 含 `event` 时事件条目按 kind 被
  wire `list_entities(kind="event")` 过滤出来，attrs 原样透传。不含事件的域 digest 算法不变。
- **首个真域物化**：`fd-open-data-ontology` 的模板词表含
  `event = disclosure-appointment / disclosure-change / disclosure-actual`。计划
  `data/observatory/fd_observatory.json` 的 `disclosure_calendar` 存有同级源
  `fd-industry-data/spiders/eastmoney-disclosure-plan` 的 32 行真实快照（4 家银行、首约日
  ≥ 2025-01-01）；`scripts/materialize_fd_open_data_ontology.py` 按日期里程碑幂等物化 66 条 event
  （每行预约 + 可选变更 + 可选实际披露），并建 66 条 `affects`（event→stock）与 66 条
  `actor_of`（organization→event），另建 4 个 stock 与 4 个 bank organization 端点。
- **真数据可追溯示例**：工商银行 601398 FY2025 年报（源行 `first_appoint_date=2026-03-31`、
  `change_date=2026-03-28`、`actual_publish_date=2026-03-28`、`plan_status=已披露`）物化为
  `event:disclosure-actual:601398:2025:annual`（occurred_at 2026-03-28，payload 保留整行源字段）、
  `event:disclosure-change:601398:2025:annual` 与
  `event:disclosure-appointment:601398:2025:annual`；前者有
  `stock:601398 <-affects- event` 与 `organization:bank-601398 -actor_of-> event`。
- **验证**：`.venv/bin/python -m pytest tests/test_materialize_fd_open_data_ontology.py tests/test_materialize_events.py -q`
  在一次性库（`empty_db`）上覆盖：闭集来自模板、事件条数=源里程碑数、`actor_of`/`affects` 端点可解析、
  重复灌入不新增行、发布 manifest shape_version=2/header 键集不变、wire `kind="event"` 投影非空。
