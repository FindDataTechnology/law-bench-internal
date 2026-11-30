# Design

## Context

见 proposal.md（Why）。现状：四层模板 + `standard-alignment` + `coverage_ledger` + `instance_seeding` + `load_standard_library` 已在产（standards 域 7280 词条）。行业三模板只有类型、无外部对齐、实例薄。本设计只补内容与接线，不新造机制。

## Goals / Non-Goals

**Goals**
- 三行业域各接一个可复用的公开本体集，并按域产出覆盖率。
- 中国特有/受限部分本地自建、显式声明，不伪装外部权威。
- 现有资产（各域数据 + fd-* 源）幂等实例化，可查可复算。

**Non-Goals**
- 不改内核六端口/五类资产；不新增平行读面。
- 不 embed 受限/付费本体正文；不自建"通用上层本体"（已有 foundation）。

## Decisions

**D1 对齐 = 已登记标准 + `standard-alignment` KU（复用）。** 行业对齐与既有标准对齐同源，读面唯一。备选"行业专用表"被否：平行面必分叉。

**D2 公开本体按许可分层采纳。**
- 直接用：FIBO(MIT,已)、ACTUS(CC-BY-SA-4.0)、ISO 20022 模型(Apache)、UBL(OASIS)、EU Core Vocab(joinup, CC BY 4.0)、schema.org(已)。
- 仅 crosswalk：UNSPSC/GS1（受限/付费）。
- EU Core 机器可读在 joinup 非 GitHub（需取数核实并登记来源）。

**D3 中国特有 = 平台自建 `authority: platform`。** GB 32100、GB/T 19488、JR/T 金融数据元、术语表：无公开机器可读本体，本地建词表+crosswalk，并声明"自建/无外部权威"。（已做的 GB/T 4754/2260 属公开分类镜像，保持。）

**D4 现有资产实例化复用 `instance_seeding`。** 来源=各域真实数据/`fd-*` 源，provenance 必填、冲突不覆盖、幂等；发布快照按 `publish_domain`（空层拒发）。

**D5 覆盖率按域复用 `coverage_from_domain`。** 「已对齐/有意不对齐/待补」分计；对外口径由双向差集派生。

**D6 落地顺序（同一 change 内）：** 金融（复用率最高，先验证）→ ERP → 政务 → 中国自建项。每域独立幂等脚本，可分批推进不阻塞。

## Risks / Trade-offs

- **[术语 id 需逐条核对]** → 每标准取真实文件、建 golden 对齐；未核实的标 stale 不计数。
- **[EU Core 在 joinup 非 GitHub]** → 取数脚本记录来源 URI + 许可；取不到则该域对齐降级为"待补"，不伪造。
- **[中国政务数据元/信用代码无外源]** → 自建词表声明平台权威；不声称"对齐国家标准正文"，只声明"按国标结构自建"。
- **[数据未喂]** → `fd-*` 源/各域真实实例若缺，按"能灌多少灌多少 + 覆盖读数如实"；不补造假数据。
- **[受限本体]** → 只 crosswalk，避免版权与体积风险。

## Migration Plan

纯叠加、幂等、可回滚：先登记公开标准+建对齐（新增 KU/资产），再按域灌实例（新版本、不动存量），最后出覆盖率。宿主域不存在时不改内核；脚本 `--dry-run` + 幂等键。回滚=停用新对齐/撤快照版本，append-only 事件保留。

## Open Questions

- EU Core Vocab 的机器可读文件当前取数入口（joinup 直链/镜像）与许可文本——落地时核实。
- 各域"现有资产"里哪些是真实业务实例、哪些只是标注(fact)——需按域核实后决定灌入范围。
