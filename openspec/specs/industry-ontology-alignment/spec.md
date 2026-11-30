# industry-ontology-alignment Specification

## Purpose
把「行业/领域模板与其实体，对齐到可复用的公开行业本体」这一行为固定下来：可对齐的国际本体（FIBO/ACTUS/ISO 20022/UBL/EU Core 等）声明并落地对齐；无公开机器可读本体的中国特有/受限部分本地自建并显式声明；按域给出对齐覆盖率，且对外口径由台账派生。

## Requirements

### Requirement: 行业模板对齐必须指向已登记标准，且走既有对齐机制

每个行业/领域模板（如 `enterprise-base` / `finance-market` / `gov-domain`）SHALL 声明其对公开行业本体的对齐：或以模板 `aligned_with` 表达类型级对齐，或以 `standard-alignment` 知识单元表达实体/类型级对齐。
对齐的目标标准 SHALL 已在标准登记中登记（未登记一律拒绝并点名）；关系 SHALL 取 SKOS 闭集（`exact/close/broader/narrower/related`）。对齐 SHALL 经内核唯一写路径落库，MUST NOT 新增平行读写面。

#### Scenario: 对齐到未登记标准被拒
- **WHEN** 某 ERP 实体对齐到未登记的标准标识
- **THEN** 写入被拒绝并报「先登记该标准」，不产生对齐行

#### Scenario: 对齐复用既有读面
- **WHEN** 查询某域实体对其标准的对齐
- **THEN** 结果来自既有 `standard-alignment` 读面，控制台/CLI/DB 三处同源一致

### Requirement: 中国特有与受限本体必须本地自建并显式声明，不得伪装成外部标准

对无公开机器可读本体的项（如 GB 32100 统一社会信用代码、GB/T 19488 电子政务数据元、JR/T 金融数据元）SHALL 本地建词表/crosswalk，并声明 `authority: platform` 与「自建」理由。
对许可受限或付费本体（如 UNSPSC、GS1）MUST NOT embed 其正文，SHALL 仅以 crosswalk 行表达映射。

#### Scenario: 受限本体只建 crosswalk
- **WHEN** 需把本地商品类型映射到 UNSPSC
- **THEN** 只产生 crosswalk 映射行，不把 UNSPSC 词表正文复制进本平台

#### Scenario: 自建词表带来源与理由
- **WHEN** 本地建 GB/T 19488 政务数据元词表
- **THEN** 该词表标记为平台自建并注明「无公开机器可读本体」，不冒充外部权威

### Requirement: 每个行业域必须给出对齐覆盖率，且「已对齐/有意不对齐/待补」分开计数

系统 SHALL 按域给出对某标准的对齐覆盖率（分子/分母/口径）。覆盖率 SHALL 只计入已确认且未过期的对齐；「有意不对齐」（带理由）与「尚未对齐」MUST 分开统计，不得合并为一个缺口计数。同一实体挂多条与挂一条，对覆盖率贡献相同。

#### Scenario: 低置信/过期不计入
- **WHEN** 某实体仅有低于阈值或已过期的对齐
- **THEN** 覆盖率计为未对齐，读面标「待复核/待核实」

#### Scenario: 有意不对齐不算缺口
- **WHEN** 某类型被声明「有意不对齐（领域不覆盖）」
- **THEN** 台账把它计入「有意不对齐」而非「待补缺口」

### Requirement: 对外「已对齐某本体」的声明必须由台账派生

任何对外或报告中的「某域已对齐某公开本体」SHALL 由覆盖台账（宣称 vs 实际落库的双向差集）派生，MUST NOT 由手写清单给出。

#### Scenario: 宣称多于实际被拦
- **WHEN** 报告称某域已对齐某本体但无已确认对齐落库
- **THEN** 双向差集报「宣称未落地」，该声明不成立
