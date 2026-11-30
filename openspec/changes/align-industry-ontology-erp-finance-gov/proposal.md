# Proposal

## Why

知验台已有本体骨架与标准库：foundation/observation/industry/domain 四层模板、`standard-alignment` 断言、`coverage_ledger`、幂等实例灌入，生产 `standards` 域 7280 词条、`legal` 域已接 LKIF/Akoma/fd-legal-kg。但**三个行业域只有类型空壳**：`enterprise-base`(ERP)、`finance-market`(金融)、`gov-domain`(政务) 定义了实体类型，却**没有对齐任何公开行业本体**，实例也很薄（erp 23账户/8组织、finance 105 fact、gov 十几个）。

结果是"行业本体层"名义存在、实际不可用：数据侧的业务实体无法借公开本体被外部系统理解，也无法用覆盖率度量"对齐了多少"。本变更把现有资产（各域真实数据 + `fd-*` 数据源）建成真正的行业本体层，并对齐可复用的国际公开本体；中国特有的部分（无开源机器可读本体）本地自建并显式声明。

## What Changes

- **行业模板对齐公开本体**：给 `enterprise-base` / `finance-market` / `gov-domain` 各自补 `aligned_with` 与 `standard-alignment` KUs，指向：
  - ERP：UBL（发票/订单/付款文档结构）、EU Core Business（组织）、schema.org(已)；
  - 金融：FIBO（已）、ACTUS（合约现金流，CC-BY-SA-4.0）、ISO 20022（支付报文，Apache 模型）；
  - 政务：EU Core Public Organisation / Person / Location（CC BY 4.0）。
- **现有资产实例化**：从 erp/finance/gov/data-ontology 各域真实数据与 `fd-*` 数据源，幂等灌入实体实例并发布快照，按域算覆盖率。
- **中国特有项本地自建（显式声明）**：GB 32100 统一社会信用代码、GB/T 19488 电子政务数据元、JR/T 金融数据元、术语表——无可公开抓取的机器可读本体，本地建词表/crosswalk 并标 `authority: platform`。
- **受限/付费本体只用 crosswalk**：UNSPSC/GS1 等不 embed 正文，仅建映射行。
- 全程复用既有机制（`ontology-standard-alignment` / `ontology-instance-seeding` / `coverage_ledger` / `load_standard_library` 模式），**零内核改动**。

## Capabilities

### New Capabilities
- `industry-ontology-alignment`: 行业/领域模板声明并落地对公开行业本体的对齐（UBL/EU Core/FIBO/ACTUS/ISO 20022），中国特有词表本地自建并显式声明，按域给出对齐覆盖率；复用现有标准对齐与实例灌入机制。

### Modified Capabilities
<!-- 无：复用 ontology-standard-alignment / ontology-instance-seeding 现有行为，不新增 spec 级改动 -->

## Impact

- **law-bench-internal**：`scripts/register_layered_templates.py`（industry 模板补 `aligned_with`）、`data/standard_alignment/*`（新公开本体词表）、`scripts/load_standard_library.py`（扩到行业域）、新增按域种子脚本/数据；`src/bench/standard_alignment.py` 复用不改。
- **数据源**：`fd-*` 包 / `semantic_observations` / 各域现有数据作为实例来源（只读）。
- **生产域**：`erp` / `finance` / `gov`（+ `data-ontology`）灌入实例与对齐；`standards` 域扩入新公开本体词表。全部幂等、可查。
- **许可**：MIT/Apache-2.0/CC BY 4.0/CC-BY-SA-4.0 可直接用；UNSPSC/GS1 受限仅 crosswalk；中国国标类无开源本体→自建。**零内核改动**。
- **风险**：公开本体术语 id 需逐条核对；EU Core Vocab 机器可读在 joinup（非 GitHub），需取数核实；中国政务数据元/信用代码需自建（无外部权威可抓）。
