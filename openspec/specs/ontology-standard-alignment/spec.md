# ontology-standard-alignment Specification

## Purpose
把「本平台的某类型与某个外部本体标准的某术语是同一概念」从注释与口头约定，变成可版本化、可核对、可声明覆盖率的平台记录；同时把「我们刻意不对齐」也变成一等记录，使对外本体口径可被双向核实。

## Requirements

### Requirement: 标准登记必须是一等资产，携带版本、来源、许可与核实日期

系统 SHALL 为每个被采纳的外部本体标准维护一条登记，至少包含：标准标识、版本/版次、权威来源 URI、许可类型、核实日期、采纳者。登记 SHALL 以 `vocabulary-release` 类资产形式存在并可版本化，MUST NOT 以散落的代码常量或注释表达。
未登记的标准 MUST NOT 接受任何对齐断言；登记缺少来源或版本时 SHALL 被拒绝并指明缺项。

#### Scenario: 写入指向未登记标准的断言被拒
- **WHEN** 某对齐断言引用的标准标识不在登记表中
- **THEN** 写入被拒绝，错误点名该标准标识与「先登记再对齐」

#### Scenario: 登记缺来源或版本被拒
- **WHEN** 提交的标准登记缺少权威来源 URI 或版本
- **THEN** 登记被拒绝并指明缺哪一项，登记表不产生该行

### Requirement: 对齐断言经内核唯一写路径，关系种类取 SKOS 闭集

「类型 ↔ 标准术语」的一条对齐 SHALL 是一个知识单元（`kind` 属于本能力声明的种类），其身份 SHALL 由「作用域 + `external_key`」确定，`external_key` SHALL 形如 `<类型>:<标准标识>:<术语标识>`。写入 SHALL 经内核唯一写路径（词表闸 + 追加式事件），每次写入只追加一条事件。
关系种类 SHALL 取闭集 `exact` / `close` / `broader` / `narrower` / `related`（SKOS 对齐关系），闭集外一律拒绝并列出闭集成员。
对齐 SHALL NOT 合并两侧词表、SHALL NOT 使任一侧获得对方的类型，也 SHALL NOT 被当作本体关系参与图谱遍历或关系参照完整率统计——它是一层薄映射。

#### Scenario: 闭集外关系被拒
- **WHEN** 某对齐断言的关系种类为 `identical`（不在闭集内）
- **THEN** 写入被拒绝，错误列出闭集成员

#### Scenario: 对齐不改变任一模板的有效词表
- **WHEN** 为 `finance-market` 的 `instrument` 建立到外部标准的对齐
- **THEN** `finance-market` 的有效类型集合不因该对齐而增减

### Requirement: 机器或智能体产生的对齐候选必须走提案箱，且撰写者不得自确认

由机器或智能体产生的对齐候选 SHALL 全部写成待确认提案，MUST NOT 直接进入本体。确认 SHALL 逐条经唯一写路径落地，单条失败 MUST NOT 回滚其余。提案 SHALL 携带来源标识与原文/术语依据，依据 SHALL 可被回源核对。
撰写者 MUST NOT 确认自己的提案。

#### Scenario: 自提自确认被拒
- **WHEN** 某提案的提交者尝试确认该提案
- **THEN** 确认被拒绝并报「撰写者不得自确认」

#### Scenario: 单条确认失败不回滚其余
- **WHEN** 一批对齐提案确认时其中一条因本端类型不存在而失败
- **THEN** 其余条目按原计划落地，失败条目单独报出原因

### Requirement: 覆盖与诚实台账必须把「已对齐」与「有意不对齐」分开计数

质量/覆盖视图 SHALL 给出某标准下本域实体的对齐覆盖率，并给出分子、分母与算法说明。覆盖率 SHALL 只计入**已确认且未过期**的对齐；低置信或未复核的对齐 MUST NOT 计入，且 SHALL 在读面明确标出。
系统 SHALL 允许把某类型显式声明为「有意不对齐」，并携带理由；该类声明 SHALL 与「尚未对齐」分开统计，MUST NOT 合并为一个「缺口」计数。同一实体挂多条对齐与挂一条，对该实体的覆盖率贡献相同。

#### Scenario: 低置信对齐不计入覆盖率
- **WHEN** 某实体只有一条低于该域阈值、未复核的对齐
- **THEN** 该实体在覆盖率中计为未对齐，且读面标出「待复核」

#### Scenario: 有意不对齐与缺口分开
- **WHEN** `stock` 被声明为「有意不对齐 foundation（instrument 属行业层）」
- **THEN** 台账把 `stock` 计入「有意不对齐」而非「未对齐缺口」

### Requirement: 核实过期的标准使对齐退回待核实，而非被删除

当标准登记的核实日期超过该域声明的有效期，或上游标准已更新版本时，指向该标准版本的对齐 SHALL 退回「待核实」状态，读面 SHALL 标出过期而非删除记录。
只有「标准已核实、对齐已确认、证据未过期」三者同时成立的映射，才可用于对外声明「已对齐某标准」。任一缺失 SHALL 报「未对齐/未核实」并点名缺失项，MUST NOT 以「其余两项已通过」推断成立。

#### Scenario: 标准版次过期后对外声明失效
- **WHEN** 某标准登记核实日期超过有效期且未重新核实
- **THEN** 依赖它的对齐读面标为「待核实」，对外对齐声明不可用

### Requirement: 对外宣称的采纳集合必须与实际落库对齐双向可核

系统 SHALL 提供一份「已宣称采纳的标准/术语」与「实际落库且已核实的对齐」的双向差集；任一侧有对方没有的条目 SHALL 被报出。
对外口径 MUST NOT 从手写清单派生，SHALL 从该台账派生——手写清单必然漂移，且漂移方向通常是「宣称得比实际多」。

#### Scenario: 宣称多于实际被报出
- **WHEN** 某标准在宣传清单中但无任何已核实对齐落库
- **THEN** 双向差集报出「宣称未落地」，对外对齐声明不包含该标准

### Requirement: 有意不对齐（deliberate）的登记与出口

"有意不对齐" SHALL 由 `src/bench/coverage_policy.py` 按 `domain → kind → reason` 显式登记；
系统 MUST NOT 通过空理由、按单实体、或默认规则产生 deliberate。`coverage_ledger`/`domain_coverage`
SHALL 把 deliberate 与未对齐缺口分开返回，且 `deliberate_not_aligned` 中的单元 MUST 不出现在
`unaligned` 中。

#### Scenario: 政策粒度是 kind
- **WHEN** 政策登记 legal.clause
- **THEN** legal 域所有 clause 单元计入 deliberate，输出带 reason；law/concept 的缺口不受影响
