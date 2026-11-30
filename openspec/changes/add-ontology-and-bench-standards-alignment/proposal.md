# Proposal

## Why

知验台已经把「本体分层 + 唯一写路径 + 版本化发布 + 评测结论台账」这套内核做通了，但内容面有两个真实缺口：

1. **本体只有类型，没有实例，也对不上任何外部标准。** protocol 词表（30 实体类型 / 30 概念族）、法规目录（3 万部 / 36 万块）已经在库，但实体实例（国家、城市、行业码、具体法规实体）没有灌成可发布的知识单元；而 `alignment/foundation.yaml` 只对齐了「observation → foundation」一层，全球标准（BFO/ISO 21838、schema.org、FIBO/ISO 20022、LKIF/Akoma Ntoso/ELI）与中国标准（GB/T 4754 行业、GB/T 2260 区划、GB/T 18391 数据元、中国分类主题词表）**一条都没有结构化落库**。79 个 `fd-*` 数据源的法律/金融/政务数据因此只活在各自的包里，进不了知验台的本体与对外口径；`fd-legal-kg` 的 7 类法律本体与 legal-domain（clause/law）更是两套互不相认的孤岛。

2. **bench 只有自家 rubric，没有接入行业标准与开源方案。** `eval-verdict-ledger` 已有 subject/ruler 地址、四道门、三态结局、baseline 可比；五类可移植资产已含 `gold-set` / `eval-suite`——但外部 benchmark 套件（LegalBench、CUAD、LawBench、LexEval、CAIL、C-Eval/CMMLU 等）一条都没导入，也没有「外部题集 → 我们 subject/ruler 模型 → 结论台账」的运行适配器，判官校准（4.1 挂账）因此没有独立 gold 可用。

这两件事**平台架构早已留了插座**：新标准 = 一条对齐/crosswalk 记录 + 一份 `authority:external` 的 vocabulary-release；新套件 = 一份 gold-set/eval-suite 资产 + 结论台账的一条通道。本变更就是把这类内容与三个小的机制补口做成。

## What Changes

**本体侧**
- 新增**标准登记与对齐台账**：把全球/中国本体标准登记为一等资产（编号、版本、来源 URI、许可、核实日期），把「某类型 ↔ 某标准术语」写成 SKOS 式对齐断言（走内核唯一写路径，`crosswalk-seam` 关系闭集），并提供**覆盖 + 诚实台账**——已对齐、有意不对齐（带理由）两类分开计数。首批：GB/T 4754、GB/T 2260、GB/T 18391、ISO 3166/4217、UN/LOCODE → observation/industry；schema.org、BFO-lite、FIBO/ISO 20022 → foundation/industry；LKIF/Akoma Ntoso/ELI/ECLI → legal-domain。
- 新增**实例灌入**：从外部权威批量、幂等、可溯源地把实例级知识单元灌入某层模板并发布快照（protocol 的实体实例、法规实体）；`fd-legal-kg` 的 7 类作为 `external` 权威对端，与 legal-domain 经对齐断言收口，不再两套并存却互不相认。

**bench 侧**
- 新增**外部套件采纳**：把外部 benchmark 套件作为 `gold-set` + `eval-suite` 资产导入（带 license / provenance / upstream-pin），经 runner 适配器跑出结论，落进 `eval-verdict-ledger` 的新通道 `external-suite`，与本地 rubric 通道并列可比。

**不做**（Non-goals）
- 不改内核六端口与五类资产闭集（`ontology-template / vocabulary-release / ruler-set / gold-set / eval-suite` 已够）。
- 不重造评测引擎：沿用既有判官/deepeval 管线与 `judge-channel-selection` 校准门。
- 不 distribution/内嵌任何 GB 标准正文；只存编号 + 自建映射（许可与版权限制见 Impact）。
- 不把外部套件 gold 写进起草/训练提示词（防评测污染）。

## Capabilities

### New Capabilities
- `ontology-standard-alignment`: 标准登记 + 类型↔标准术语的 SKOS 式对齐断言（经内核唯一写路径、复用 crosswalk 关系闭集与三态证据）+ 覆盖/诚实台账（已对齐 vs 有意不对齐分计）。
- `ontology-instance-seeding`: 从外部权威把实例级知识单元批量、幂等、可溯源地灌入某层模板并发布为快照；含外部权威本体（如 fd-legal-kg）与平台域本体的对齐收口。
- `external-bench-adoption`: 把外部 benchmark 套件作为 gold-set/eval-suite 资产导入（license/provenance/upstream-pin），经 runner 适配器落 `eval-verdict-ledger` 的 `external-suite` 通道。

### Modified Capabilities
- `eval-verdict-ledger`: 新增 `channel=external-suite`，并要求 runner 的来源、版本与套件 digest 入账，使外部套件结论与本地 rubric 结论同账可比、可判 pass/fail/inconclusive。
- `asset-publication`: 外部来源的 `gold-set`/`eval-suite` 资产 SHALL 携带 license、provenance 与 upstream-pin，纳入既有 digest 与发布面；缺失即拒绝发布。

## Impact

- **law-bench-internal**：`src/bench/`（templates、distribution、publication_kinds、crosswalk、asset_transfer）、`src/eval/`（runner 适配器、verdict 写入）、`scripts/`（标准导入、实例灌入）、`packs/{legal,finance,gov}/asset_catalog.py`（新资产种类注册）、域控制台（覆盖/诚实台账页）。
- **fd-open-data-protocol**：`vocabulary/alignment/*.yaml` 新增标准对齐声明与实例导出入口；golden digest 测试须保持既有六文件不变（对齐声明不进被 pinned 的词表）。
- **fd-ontology-kernel**：预计零改动（复用 envelope 与五类资产；如确需新断言字段再评估，但优先不改）。
- **fd-legal-kg**：只读作为 external 权威对端被对齐，不向其写入。
- **DB**：新增标准登记/对齐断言的存储（优先复用 KU/crosswalk 既有表，仅必要时加表）；verdict ledger 仅新增行，不改既有列。
- **风险**：标准编号与版本、以及每份外部套件与 GB 标准的许可**须在线逐条核实**（本机无外网，提案所述编号为待核）；GB 国标正文不可分发，只存编号+自建映射；外部 gold 必须隔离在评测侧，不得进训练/起草 prompt；判官 4.1 是否可销账取决于外部 gold 能否通过分层校准门，不保证。
