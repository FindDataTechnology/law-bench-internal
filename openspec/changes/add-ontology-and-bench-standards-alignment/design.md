# Design

## Context

知验台内核（`fd-ontology-kernel`）已提供六端口、唯一写路径、append-only 事件、闭集词表、`aligned_with` 跨层对齐与五类可移植资产（`ontology-template / vocabulary-release / ruler-set / gold-set / eval-suite`）。模板分四层（foundation/observation/industry/domain），层内 `extends`、跨层只 `aligned_with`。评测侧已有 `eval-verdict-ledger`（subject/ruler 地址、四道门、三态、digest 可比）、`judge-channel-selection`（校准门）、`asset-publication`（typed 发布）。
已有的对齐先例是 `fd-open-data-protocol/.../vocabulary/alignment/foundation.yaml` + `scripts/import_protocol_ontology.py`（把对齐声明变成模板 `aligned_with`），以及 SKOS 式 `crosswalks/datacommons-worldbank.yaml`。本设计沿用这些先例，不引入平行机制。见 proposal.md 的 Why。

## Goals / Non-Goals

**Goals**
- 标准对齐是「内核纪律下的一种知识单元」，可版本化、可核对、可出覆盖/诚实台账。
- 实例灌入幂等、可溯源、可发布快照，不覆盖既有活单元。
- 外部套件作为既有 `gold-set`/`eval-suite` 资产导入，经薄 runner 落统一台账，外部通道与本地通道并列可比、互不污染。
- 零或极小内核改动；全部内容/脚本/layering 之上叠加。

**Non-Goals**
- 不改六端口与五类资产闭集。
- 不内嵌任何标准正文；不造新评测引擎。
- 不把外部 gold 接入生成/训练路径。

## Decisions

**D1 标准对齐 = 一种知识单元，经内核唯一写路径，不建独立表。**
标准↔类型对齐以特殊 `kind` 的 KU 存放（`external_key = <类型>:<标准标识>:<术语标识>`），走词表闸 + 追加式事件。备选「独立对齐表」被否：它会成为绕过唯一写路径的第二份写入面，必然与事件流分叉。`kind` 由域包在 import 时注册，内核零改（与 `publication_kinds`/`domain_assets` 同模式）。

**D2 标准登记 = `vocabulary-release` 资产。**
每个采纳标准登记为一份可版本化资产（id/版次/来源 URI/许可/核实日期）。备选「代码常量/注释」被否：不可版本化、不可核实、漂移后无法追。登记未核实或过期时，依赖它的对齐读面退回「待核实」而非删除（对齐要求见 spec）。

**D3 关系闭集用 SKOS，不与 `crosswalk-seam` 的本地闭集混用。**
标准对齐用 `exact/close/broader/narrower/related`（SKOS 语义，和 `datacommons-worldbank.yaml` 一致）；本地层↔共享层的 `same_as/role_of/maps_to` 仍归 `crosswalk-seam`。两组关系回答不同问题（对标国际词表 vs 对齐本地与共享本体），不重载、不合并，避免一个闭集被两种语义拉扯。

**D4 实例灌入复用 `publish_domain_snapshot`/`vocabulary-release`，幂等键 =（作用域+kind+external_key）。**
上游变更走新版本、旧版本字节不变；键冲突（来源不同）跳过并报告而非覆盖——覆盖会静默改写别人维护的内容。备选「全量 upsert 覆盖」被否。

**D5 外部套件 = 既有 `gold-set` + `eval-suite` 资产；runner 是 `src/eval/` 里的一层薄适配器。**
runner 读 suite 任务定义 → 调套件自带 scorer 或我们的判官 → 写 `eval-verdict-ledger`（`channel=external-suite`，带 runner_ref + suite digest）。备选「新起评测引擎」被否：既有判官管线、校准门、三态台账已覆盖，重造只会多一条不可比的通道。

**D6 外部 gold 隔离在评测侧资产架。**
gold 资产只挂评测域、runner 运行时断言生成/训练路径不可读；这用既有的 `authority:external` 模板闸 + 资产归属（`domain-bench-catalog`）实现，不需要新权限模型。

**D7 `fd-legal-kg` 七类以 `external` 权威对端对齐，不并入 legal-domain。**
它有自己的发布节奏（sibling product），合并会强迫一侧接受另一侧生命周期（与 `ontology-template-layering` 的权威判据一致）。收口判据：每类要么已确认对齐、要么「有意不对齐」，无「未处置」。

**D8 许可/来源/上游钉定进入 digest，只约束 external 资产。**
扩 `asset-publication`：external 的 `gold-set`/`eval-suite` 三项必填并进 content-only digest；platform 资产不受影响（spec 已声明）。这样「同名不同许可」两份资产 digest 不同，可被消费者区分。

**D9 首批按「许可可商用 + 杠杆」选，法律优先。**
标准：GB/T 4754（行业）、GB/T 2260（区划）、GB/T 18391（数据元，=ISO/IEC 11179）、ISO 3166/4217、UN/LOCODE、schema.org、FIBO/ISO 20022、LKIF/Akoma Ntoso/ELI。套件：CUAD / LegalBench / LawBench / LexEval 中按许可挑 1–2 先落地；C-Eval/CMMLU 仅作判官/模型选型校准，不作合同质量结论。

## Risks / Trade-offs

- **[标准编号/版本未在线核实（本机无外网）]** → 全部走 `authority:external` + 导入脚本 + golden digest；编号、版次、许可落地前逐条在线核对，错一条即一条假对齐。
- **[GB 正文不可自由分发]** → 只存编号 + 自建映射，不 embed 正文；对外只引用编号。
- **[外部套件许可「研究≠商用」]** → 导入时必填许可与用途；不可商用时不接受商用声明。
- **[评测污染]** → D6 gold 隔离；runner 启动断言生成路径不可读 gold。
- **[digest 不稳]** → 复用内核 canonical JSON；payload 不含时间戳/发布者/版本号；golden 测试守护。
- **[判官 4.1 未必能销账]** → 外部 gold 提供独立校准源，但「无候选过分层门」是链路问题；销账与否如实报，不预设成功。
- **[两套法律本体若不对齐，跨域比较皆假]** → 收口报告「未处置」计数作为硬判据。

## Migration Plan

纯叠加、可回滚：先落标准登记与对齐断言（新增 KU/资产，不改既有表结构），再灌实例快照（新版本，不动存量），最后接入外部套件通道（新增结论行）。脚本全部幂等 + `--dry-run`。回滚 = 停用新通道、撤发布版本；append-only 事件保留不删。内核零改；`fd-open-data-protocol` 只新增 `alignment/*.yaml`，既有六份被 pinned 词表与 golden digest 不动。

## Open Questions

- 首批具体套件的许可能否商用（LegalBench/CUAD/LawBench/LexEval 逐个在线核实后再定清单）。
- `fd-legal-kg` 收口方向：对端对齐 vs 作为 domain 扩展注册——由该线 owner 拍板，不改变本 spec 的「未处置=缺口」判据。
- 标准对齐 KU 是否需在 `fd-ontology-kernel` 词表侧登记为新 kind，还是完全由域包 advertise——倾向后者（零内核改），落地时用 conformance 沙箱验证。
