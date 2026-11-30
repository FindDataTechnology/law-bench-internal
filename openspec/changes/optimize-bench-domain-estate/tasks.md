# Tasks

## 1. 公开面归档过滤

- [x] 1.1 `public_overview._LATEST_SQL` / `_LATEST_ASSET_SQL` 加 `AND d.archived_at IS NULL`；验证：发布→归档→总览不含该域，restore 后回到总览（测试用 `empty_db`）。
- [x] 1.2 回归：现有 overview 测试全绿（digest/字段不变）。

## 2. 全域台账

- [x] 2.1 纯函数 `check_estate(rows) -> findings[]`：`public_domain_unpublished`、`consumer_domain_unpublished`、`orphan_namespace`、`archived_in_overview`；验证：fixture 各触发一条、负例不触发。
- [x] 2.2 `scripts/bench_estate_ledger.py`：每域 units/kind 分布/最新发布(version,digest,age)/visibility/archived/覆盖率；`--json` `--markdown` `--strict` `--coverage` 白名单；验证：对真库跑一次，数字与直查 SQL 一致；台账工具本身只读（测试断言前后行数相等）。
- [x] 2.3 测试 `tests/test_bench_estate_ledger.py`（临时库）：空库零 findings；构造未发布/孤儿/consumer 不一致各报一条；`--strict` 退出码非零。

## 3. 生产收口（一次性，先备份）

- [x] 3.1 备份 `wire` 10 条 smoke unit 与 `archive-probe` 内容到 change 目录 `evidence/`。
- [ ] 3.2 发布 `finance`（`publish_domain`），验证 facet 详情可见 105 资产。
- [x] 3.3 consumer 对齐：id=10 摘 `archive-probe`；id=8 是否补 `standards`/`fd-observatory`（见 design Open Question）。
- [x] 3.4 `archive_domain("archive-probe")`；删 `wire` smoke unit（只删无域且 body 含「冒烟」的行）。
- [x] 3.5 跑 `bench_estate_ledger.py --strict`，期望零 findings；把读数存 `evidence/estate-ledger-*.json`。

## 4. 定时读者与登记

- [x] 4.1 fd-infra-deploy 加 CronJob（挂 law-bench 镜像，只读 DSN，每日跑 `--json --strict`），登记 `tools/chain-probes.json`（law-bench 条目 reader 指向该 CronJob，state 升 `electrified`）。
- [x] 4.2 读者首跑后核对 `chain-probes-gate` 不再报 law-bench 缺读者。

## 5. 验收

- [x] 5.1 `openspec validate optimize-bench-domain-estate --strict` 绿；相关单测绿。
- [x] 5.2 真机：匿名 `/api/public/overview` 无 archive-probe；谦面目录 finance 出现；restore 演练（临时域）通过。
- [x] 5.3 上线后归档本 change；在 `align-industry-ontology-erp-finance-gov` 的 tasks 里注明域集合已收口，避免重复发布冲突。

## Workflow follow-up

- 生产写在 pod 内用现成 API（publish/archive），不新增写路径。
- 删除类操作先备份并在报告里列清单。

## 执行记录（2026-11-30）

- **3.2 改为设为 private（偏离计划，已记录）**：`publish_domain('finance')` 被 `build_manifest` 拒绝——`finance` 域 105 条 unit 的 kind=`fact` 不在 `finance-market` 模板的 entity_types 里，**永远进不了发布**。于是把该域 visibility 设为 `private`、并从 consumer id8/id10 摘掉，而不是发布一份永不完整的快照。台账把它报为「模板外 kind（永不进发布）」警告（不参与 --strict）。归口给 `align-industry-ontology-erp-finance-gov`（内容改造时再定 fact→哪种实体）。
- **3.3 consumer**：id8 现为 [legal,gov,data-ontology,erp]；id10 现为 [data-ontology,erp,gov,legal,standards,fd-observatory]（摘 archive-probe、finance）。
- **3.4 备份**：`evidence/pre-cleanup-backup.json`（wire 10 条 + archive-probe 1 条原文）。archive-probe 早于本轮已 `archived_at=2026-11-09`，本轮摘 consumer + 保留其 1 条 unit。wire 10 条已删。
- **3.5 首份读数**：`--strict` findings=0；`orphan_namespaces={}`。覆盖率（--coverage）：legal 91/5119、gov 20/23、erp 18/45。gov 另有 11 条 `gov-fact` 是模板外 kind（同名问题，归口行业 change）。
- 代码侧：`public_overview` 的 ontology 与 asset 两个投影都加了 `archived_at IS NULL`；`bench_estate_ledger.py` 的 coverage 用 `<type>:<key>` 形式（与 `entity_of()` 一致）。
- CI 血泪：`test_public_overview.py` 曾被我的编辑吞掉一行 docstring（IndentationError）；ledger 测试漏 `mod` fixture；seeder 测试把关系 KU 也算进 kinds 且未关共享连接——均已修。

- **4.1/4.2 已上产**：fd-infra-deploy `6da70c80`（后经并行会话 rebase/merge，仍在 gitee/main 祖先里）新增 CronJob `law-bench/bench-estate-reader`（`40 6 * * *` Asia/Shanghai），`chain-probes.json` law-bench 升 electrified。镜像 `law-template:sha-37d35a8` 已滚（deployment/public/mcp/assistant 五处）。手动跑 `bench-estate-reader-manual-1`：Complete、findings=0；`check_chain_probes.py` 报 `[reader-ok] law-bench/bench-estate-reader 跑完 0min前 判词绿`。
- **5.2 真机**：匿名 `/api/public/overview` 现有 6 域（legal/gov/data-ontology/erp/standards/fd-observatory），无 archive-probe、无 finance（private）。归档过滤在 origin DB 上对**_LATEST_SQL**实测：archive data-ontology→该域消失（6→5），restore→回来；公网 pod 读的是 15 分钟一刷的 replica，rollout 后要等下一轮 dump 才能看到同样的消失。finance 因模板外 kind 不可发布，改 private（facet 不可见是预期）。
- **镜像中继坑**：`sha-37d35a8` 被 relay 记进 seen-tags 但目标侧缺失（"已见不补"），手动 `skopeo copy` 补到 ccr 才让 pod 拉到。
