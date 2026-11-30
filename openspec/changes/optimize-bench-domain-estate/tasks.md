# Tasks

## 1. 公开面归档过滤

- [ ] 1.1 `public_overview._LATEST_SQL` / `_LATEST_ASSET_SQL` 加 `AND d.archived_at IS NULL`；验证：发布→归档→总览不含该域，restore 后回到总览（测试用 `empty_db`）。
- [ ] 1.2 回归：现有 overview 测试全绿（digest/字段不变）。

## 2. 全域台账

- [ ] 2.1 纯函数 `check_estate(rows) -> findings[]`：`public_domain_unpublished`、`consumer_domain_unpublished`、`orphan_namespace`、`archived_in_overview`；验证：fixture 各触发一条、负例不触发。
- [ ] 2.2 `scripts/bench_estate_ledger.py`：每域 units/kind 分布/最新发布(version,digest,age)/visibility/archived/覆盖率；`--json` `--markdown` `--strict` `--coverage` 白名单；验证：对真库跑一次，数字与直查 SQL 一致；台账工具本身只读（测试断言前后行数相等）。
- [ ] 2.3 测试 `tests/test_bench_estate_ledger.py`（临时库）：空库零 findings；构造未发布/孤儿/consumer 不一致各报一条；`--strict` 退出码非零。

## 3. 生产收口（一次性，先备份）

- [ ] 3.1 备份 `wire` 10 条 smoke unit 与 `archive-probe` 内容到 change 目录 `evidence/`。
- [ ] 3.2 发布 `finance`（`publish_domain`），验证 facet 详情可见 105 资产。
- [ ] 3.3 consumer 对齐：id=10 摘 `archive-probe`；id=8 是否补 `standards`/`fd-observatory`（见 design Open Question）。
- [ ] 3.4 `archive_domain("archive-probe")`；删 `wire` smoke unit（只删无域且 body 含「冒烟」的行）。
- [ ] 3.5 跑 `bench_estate_ledger.py --strict`，期望零 findings；把读数存 `evidence/estate-ledger-*.json`。

## 4. 定时读者与登记

- [ ] 4.1 fd-infra-deploy 加 CronJob（挂 law-bench 镜像，只读 DSN，每日跑 `--json --strict`），登记 `tools/chain-probes.json`（law-bench 条目 reader 指向该 CronJob，state 升 `electrified`）。
- [ ] 4.2 读者首跑后核对 `chain-probes-gate` 不再报 law-bench 缺读者。

## 5. 验收

- [ ] 5.1 `openspec validate optimize-bench-domain-estate --strict` 绿；相关单测绿。
- [ ] 5.2 真机：匿名 `/api/public/overview` 无 archive-probe；谦面目录 finance 出现；restore 演练（临时域）通过。
- [ ] 5.3 上线后归档本 change；在 `align-industry-ontology-erp-finance-gov` 的 tasks 里注明域集合已收口，避免重复发布冲突。

## Workflow follow-up

- 生产写在 pod 内用现成 API（publish/archive），不新增写路径。
- 删除类操作先备份并在报告里列清单。
