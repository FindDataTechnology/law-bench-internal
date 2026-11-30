# Design

## Context

见 proposal.md 的实测盘面。已有能力可直接复用：`standard_alignment.coverage_ledger`（单域覆盖率/双向差集）、`workspaces.archive_domain`（软归档，可 restore）、`distribution.publish_domain`（按 digest 幂等）、`public_overview._LATEST_SQL`（发布投影）、`chain-probes.json`（读者登记口径）。在途 change `align-industry-ontology-erp-finance-gov` 负责行业内容深度，本变更只做域资产卫生与读数。

## Goals / Non-Goals

**Goals**：让「哪些域在、哪些可见、谁需要它」由台账派生并可定时核；修掉归档域仍在匿名面的漏洞；清掉残留数据。
**Non-Goals**：行业对齐/实例化/覆盖率口径（在途 change）；web 控制台改版；跨域 SKOS 关系；`/ontology` 冻结契约任何字段变化。

## Decisions

**D1 卫生规则只有一条，且可机检。** 「已发布域集合 == consumer 需要的域集合」按可见性分别成立：`private` 域可以有发布但进私有 consumer；`public`/`login` 域必须已发布；consumer 不得引用未发布域。实现为纯函数 `check_estate(rows) -> findings[]`，台账与测试共用。理由：一条规则能同时挡住「泄权」（多出来）与「不可见」（缺发布）两类事故。

**D2 台账是只读投影，不写库、不缓存。** 每次调用实时读 `domains` / `knowledge_units`（未删除）/ `ontology_publications`（DISTINCT ON 最新版本）/ `distribution_consumers`，覆盖率复用 `coverage_ledger`。`--json` 是机器出口，`--markdown` 是人读；`--strict` 把 findings 映射为非零退出。理由：读者要读「此刻真库」，任何缓存都会让读数与自己宣称的「可核」矛盾。

**D3 归档过滤只改投影 SQL，不改表。** `_LATEST_SQL` 增加 `AND d.archived_at IS NULL`；`asset_publications` 投影同时加（同类漏洞）。加一个测试：发布→归档→总览不含、restore→回来。理由：归档语义本来就是「软退出」，投影侧漏了这一步。

**D4 一次性状态收口用现成 API，不写新脚本。** 发布 finance=`publish_domain`；归档 archive-probe=`archive_domain`；consumer 域集合=现有 consumer 管理入口；wire 的 smoke unit 删除前先 `SELECT` 确认只属于冒烟残留（body 前缀「冒烟」/namespace 无 domain）。理由：这些操作各用一次，做成工具反而多一份要维护的写路径（与上一轮 `maintain-ontology-tooling` 的教训相反面：只有「会重复发生」的写才该收敛成工具）。

**D5 读者不是新服务。** `bench_estate_ledger.py --json --strict` 直接挂 CronJob（挂载 law-bench 镜像，只读 DSN），读数落 stdout→CronJob 日志；`chain-probes.json` 里把 law-bench 条目加第二条 reader（或新条目）指向该 CronJob。理由：chain-electrification 要求「定时读者 + 登记」，不要求新 API。

**D6 finance 现在只有 105 条 gold fact。** 发布它会把「只有事实、没有概念层」的域公开出去；这是诚实的现状，且 `align-industry-*` 之后会再发布新版本（digest 变化→自然 v2）。选择发布而非隐藏：隐藏等于对外谎称没这个域。

## Risks / Trade-offs

- **[删 wire smoke unit 可能误删他人冒烟数据]** → 删除前逐条列出 external_key+body，只删 namespace 无 domain 且 body 含「冒烟」的行；先备份为 JSON 放 change 目录。
- **[归档 archive-probe 后 consumer id=10 仍引用它]** → 顺序：先摘 consumer，再 archive；台账 `--strict` 兜底。
- **[台账读放大]** → 每域一次聚合查询 + 一次 DISTINCT ON，域数量级 ~10；可接受。覆盖率对 13k unit 的 standards 域可能慢，故 `--coverage` 开关（默认跳过超大域或加阈值）。
- **[读者要 DB 权限]** → 只读账号；CronJob 用现有 law-bench secret 的只读 DSN 或同库只读角色。

## Migration Plan

1. 修 overview 归档过滤 + 测试（先落代码，再发布）。
2. 台账脚本 + 测试（临时库）。
3. 生产收口：发布 finance → consumer 对齐 → 摘 archive-probe → 归档 → 删 wire smoke。
4. 出首份 `--strict` 读数（应为零 findings），再登记 CronJob/`chain-probes.json`。
回滚：restore_domain 可逆；发布不可删但内容幂等；smoke 删除有备份 JSON。

## Open Questions

- consumer id=8（deployment-assets）是否真的需要 `standards`/`fd-observatory`——若它只服务壹座资产包，可能刻意不含 standards。落地时按「谁消费谁登记」问 owner 一次，或默认按 D1 对齐后观察。
- 覆盖率对大域（standards 13k）的运行成本是否值得每日跑——先 `--coverage` 白名单，跑一周再定。
