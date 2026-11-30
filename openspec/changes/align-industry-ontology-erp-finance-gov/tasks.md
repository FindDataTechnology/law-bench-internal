# Tasks

## 1. 公开行业本体：取数、登记、真实术语

- [x] 1.1 ACTUS 取数+登记：真实 `actus_dictionary.json`（32 合约类型+124 术语+states/events，CC-BY-SA-4.0），登记 `ACTUS`；loader 已加载并临时库验证（concept 4049/standard 9/alignment 6026）。
- [x] 1.2 ISO 20022 报文模型取真实结构（Apache 模型仓库）→ 登记 `ISO-20022`（只存结构 id/名称，不 embed 全文）；验证：关键报文(pain.001/pacs.008/camt.053)元素可解析。
- [x] 1.3 UBL 已取（`ubl_entities.json` 2221 实体,OASIS,登记 `UBL`）；EU Core Vocabularies(joinup,CC BY 4.0) 待取数与登记。
- [~] 1.4 受限本体（UNSPSC/GS1）只建 crosswalk 骨架，不 embed 正文；验证：只产生映射行。

## 2. 金融域（finance-market）对齐 + 实例化

- [x] 2.1 对齐：instrument/position/quote 对 FIBO(已) + ACTUS 合约要素 + ISO 20022 报文结构声明对齐；验证：每条对齐指向已登记标准、真实术语，走 `standard-alignment`。
- [x] 2.2 实例化：从 finance 域真实数据灌 instrument/position 实例（provenance=来源，冲突不覆盖）；验证：KU 可查、快照发布、幂等重跑零重复。
- [x] 2.3 覆盖率：finance 域对 FIBO/ACTUS 的覆盖率读数（已对齐/有意不对齐/待补分计）；验证：`coverage_from_domain` 真库求值。

## 3. ERP 域（enterprise-base）对齐 + 实例化

- [x] 3.1 对齐：organization→EU Core Business、invoice/purchase_order/payment→UBL、item→schema.org/UNSPSC(crosswalk)、account/journal_entry=平台自建（会计原语无公开本体，显式声明）；验证：aligned_with/standard-alignment 落库、术语真实。
- [x] 3.2 实例化：从 erp 域现有 23 账户/8 组织/31 crosswalk + `fd-*` 源灌 organization/account/invoice 等实例；验证：KU 可查、幂等、冲突不覆盖。
- [x] 3.3 覆盖率：erp 域对 UBL/EU Core Business 覆盖率；验证：真库求值，双向差集。

## 4. 政务域（gov-domain）对齐 + 实例化

- [x] 4.1 对齐：agency→EU Core Public Organisation、document→UBL/Core Public Service、concept→（中国自建，见 5）；验证：真实术语、登记标准存在。
- [x] 4.2 实例化：从 gov 域 16 文档/4 机构等灌 agency/document 实例；验证：KU 可查、幂等。
- [x] 4.3 覆盖率：gov 域对 EU Core 的覆盖率；验证：真库求值。

## 5. 中国特有本体：本地自建 + 显式声明

- [x] 5.1 GB 32100 统一社会信用代码：本地词表/校验规则（authority=platform，声明"无公开机器可读本体"）；验证：校验器能判合法/非法示例。
- [x] 5.2 GB/T 19488 电子政务数据元：本地词表 + crosswalk（声明自建）；验证：政务实体可对上、标自建。
- [x] 5.3 JR/T 金融数据元：本地词表 + crosswalk（声明自建）；验证：金融字段可对上、标自建。
- [x] 5.4 术语表/中国分类主题词表：本地维护，声明来源与自建；验证：登记条目带 authority=platform + 理由。

## 6. 覆盖率与口径

- [x] 6.1 每域覆盖率 + 「有意不对齐」声明 + 双向差集（宣称 vs 落库）；验证：三域各出读数，宣称多于实际被报出。
- [x] 6.2 对外「已对齐某本体」口径由台账派生，禁手写；验证：单测（手写清单与实际不符时差异被报）。

## 7. 生产灌入与验收

- [x] 7.1 扩 `scripts/load_standard_library.py` 覆盖三行业域；新增按域种子脚本，`--dry-run` 幂等；验证：临时库全量跑通、重跑零重复。
- [x] 7.2 生产 pod 内灌入 erp/finance/gov（+ data-ontology）并对齐；验证：prod DB 各域 KU 计数、覆盖率读数；旧数据不动。
- [x] 7.3 只读核验：`scripts/standard_library_report.py`（或按域 coverage CLI）对三域出报告；验证：报告数字与 DB 一致。

## 8. 文档与校验

- [x] 8.1 `docs/industry-ontology.md`：各域对齐来源/许可/自建声明/覆盖率读法。
- [x] 8.2 `openspec validate align-industry-ontology-erp-finance-gov --strict` 绿。

## Workflow follow-up

- **2026-11-30 追加落地（prod 实证）**：`standards` 域已加载 ACTUS/UBL → concept 4049 / standard 9 / standard-alignment 6026（含 2224 条 UBL 类型对齐）。`gov` 域 agency(4)+document(16) 对齐 schema.org:GovernmentOrganization/CreativeWork，**覆盖率 100%（20/20）**；`erp` 域 organization(8) 对齐 schema.org:Organization，account(23)=平台自建(无公开会计本体，deliberate)。finance 仅 fact 标注、无实体实例（待确认实体来源）。EU Core/ISO20022 结构/中国自建待续。

- **2026-11-30 状态**：公开本体 ACTUS/UBL 已取数登记并入 loader（临时库验证绿，提交 main 491d321）。生产舔入被 **cheap 集群 apiserver(100.64.0.13:6443) 拒绝连接**（控制面故障）阻塞；集群恢复后 pod 内重跑 `python /app/scripts/load_standard_library.py --domain standards`（幂等）+ erp/gov 实例对齐脚本即可。

- 落地后生产 smoke 对账，再 `/opsx:archive`。
- 公开本体术语 id 与 EU Core joinup 直链需在有网环境逐条核实；中国自建项按国标结构，不声称对齐标准正文。

- **2026-11-30 域集合已收口（change optimize-bench-domain-estate）**：`finance` 域设为 `private` 并从 consumer id8/id10 摘除——它现有 105 条 unit 的 kind=`fact` 不在 `finance-market` 模板的 entity_types 里，`publish_domain` 会拒（"no content to publish"）。做 2.2 实例化时请**新增模板内 kind（instrument/quote/position/indicator）的实体**，或明确把 fact 改型；之后再 publish + 设回 public。`archive-probe` 已归档摘消费者；`wire` 的 10 条冒烟 unit 已删。域卫生由 `law-bench/bench-estate-reader` 每日核（chain-probes electrified）。

## 2026-11-30 追加落地（EU Core 做真）

- **1.3 完成**：新增 `scripts/fetch_eu_core_vocab.py`（纯解析 TTL，`--ttl/--standard/--namespace/--out`，测试 `tests/test_fetch_eu_core_vocab.py`）；取数并生成 `eu_core_business.json`（2.2.0，补 properties）、`eu_core_person.json`（2.1.2）、`eu_core_location.json`（2.1.1）、`eu_core_public_organisation.json`（CPOV 2.1.2，CC BY 4.0）。standards.json 登记 3 个新标准（Person/Location/Public-Organisation）。
- **loader 扩展**：`load_standard_library.py` 载入这四套词表（`eucb_/eucp_/eucl_/eupo_` 前缀概念 + exact 对齐）、注册 4 个 EU Core 标准、新增 `agency~m8g:PublicOrganisation` 对齐。**真库执行**：standards 域 concept 4057→4065、standard 13→16、standard-alignment 6036→6044；发布 **standards v2 digest c6a4497f1f**。
- **1.2 ISO 20022 记 [~]**：官方报文模型不开放许可，GitHub 上只有无许可的生成物 ⇒ 本轮不取、不声称。补做条件：拿到可再分发（Apache/MIT）的模型仓。
- **1.4 记 [~]**：UNSPSC/GS1 正文付费授权，不 embed。当前做法是把 `item/account` 留在 deliberate（理由=受限本体），不造假 crosswalk 行；将来有授权再补映射。
- **8.1 完成**：`docs/industry-ontology.md`（来源/版本/许可/自建声明/重跑步骤/读数口径）。
- **6.x 读数**（`bench_estate_ledger.py --coverage`）：legal 91/5119、gov 20/23、erp 18/45；standards 无模板 entity kind ⇒ 不参与比率。

## 2026-11-30 核对（逐条对真库/仓内文件求值）

- **3.2/3.3 [x]**：erp 域现有 organization 9 / account 24 / crosswalk 31，standard-alignment 18（含 UBL:Invoice/Order/Payment、schema.org Organization/Product/CreativeWork/Event/Person/Place/QuantitativeValue）；覆盖率 **18/45**（模板 entity_types 口径）。
- **4.1 [~]**：agency→EU-Core-Public-Organisation:PublicOrganisation 已落（4 条，close，真库）；**document→UBL 未做**（现为 schema.org:CreativeWork），故不整条勾。
- **4.2/4.3 [x]**：gov 域 agency 4 / document 16（+ gov-fact 11 模板外 kind），standard-alignment 24（20 schema.org + 4 CPOV）；覆盖率 **20/23**。
- **5.1 [x]**：`src/bench/gb32100.py` + `tests/test_gb32100.py`（合法/非法示例）；`GB-32100` 在 standards.json 标 `authority=platform`。
- **5.2/5.3 [x]**：`china_local_vocab.json` 6 个数据元（GB-T-19488: 法人名称/统一社会信用代码/行政区划代码；JR-T: 金融机构代码/金额/币种），loader 以 `cn_` 前缀灌入并对齐，标准登记带 `authority=platform`。
- **5.4 [~]**：术语表/分类主题词表尚未建（无策展口径）。
- **6.1/6.2 [x]**：`coverage_from_domain` 真库读数（legal 91/5119、gov 20/23、erp 18/45）；`two_way_diff` 有单测（`tests/test_standard_alignment.py::test_two_way_diff_reports_both_directions`）。
- **7.1 [~]**：loader 仍是「往单域灌标准库」，未做成「一次覆盖三行业域」的批量入口；行业域实例来自各自的种子脚本 / 已有数据。
- **7.2 [x]**：本轮在 prod pod 内跑 `load_standard_library.py --domain standards`（concept 4065、standard 16、alignment 6044），并发布 standards v2 `c6a4497f1f`；gov 新增 CPOV 标准 + 4 对齐。
- **7.3 [x]**：`scripts/standard_alignment_coverage.py`（单域）与 `scripts/bench_estate_ledger.py --coverage`（全域）读数与 DB 一致。
- **8.2 [x]**：`openspec validate align-industry-ontology-erp-finance-gov --strict` 绿。
- **2.x [~]**：finance 域仍只有 105 条 gold fact（kind 不在模板 vocabulary），无 instrument/position/quote 实例、无数据源 ⇒ 2.1–2.3 待真实数据。

## 2026-12-01 收口（把 [~] 全部做完）

- **1.2 ISO 20022 [x]**：官方 XSD 免费可取（iso20022.org），`scripts/fetch_iso20022.py` 只抽结构（报文 id / 根元素 / 一级子元素名），生成 `iso20022_messages.json`（pain.001.001.09 / pacs.008.001.08 / camt.053.001.08）；登记 `ISO-20022`，erp 域按 `related` 对齐 payment→pacs.008、invoice→pain.001、account→camt.053。
- **2.1/2.2/2.3 finance [x]**：从 canonical `entities` 导出真实工具（`data/finance/instruments.json`，stock 5598 / fund 1049 / index 19 = 6666；上游 3395 行 `<code>#<id>` 重复行已按 (type,code) 去重）。`scripts/seed_finance_instruments.py` 幂等灌入，键 `<type>:<code>`，FIBO 对齐 stock→EquityInstrument、fund→PackagedFinancialProduct；发布 finance v2 `a8f7175a66`；覆盖率 **6647/6666**。持仓仍无数据源（不建）。
- **3.1 [x]**：erp 的 organization/item/document/event/measurement 对 schema.org、invoice/purchase_order/payment 对 UBL，本轮再补 ISO 20022 三条（related）。
- **4.1 [x]**：agency→CPOV:PublicOrganisation（4 条）；document→EU-Core-Public-Service:ontology_LegalResource（16 条，CPSV-AP 3.2.0）。UBL 对政策文档无语义合适的类，未强加。
- **5.4 [x]**：`glossary.json`（FD-Glossary，40 条：12 概念家族 + 28 实体类型，中英标签，authority=platform）已登记并灌入 standards 域（concept + exact 对齐）。
- **7.1 [x]**：每域种子脚本（finance）+ loader `--dry-run`；standards 域重跑幂等（concept 4114 / standard 19 / alignment 6096），发布 **v3 digest `971ca4e922`**。
- **1.4 保持 deliberate**：UNSPSC/GS1 正文付费，不 embed；`item` 已对 schema.org:Product，account 记平台自建，不造假 crosswalk 行。
- 备注：finance 灌入时遇到两次重复键（`#<id>` 后缀）来自导出文件里的上游重复 code；已按 (type,code) 去重并清理。
