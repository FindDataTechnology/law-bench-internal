# Tasks

## 1. 单点口径

- [x] 1.1 `src/bench/coverage_policy.py`：`DELIBERATE = {domain: {kind: reason}}`，importer 校验理由非空；初始政策按 design D2 五域。
- [x] 1.2 `src/bench/coverage_view.py::domain_coverage(conn, domain)`：实体宇宙=模板 entity_types（排除关系 kind、已发布资产 kind、standard/standard-alignment/crosswalk）；返回 `aligned/denominator/ratio(或 null)/deliberate{count,by_kind}/unaligned_gap/basis/per_standard`。复算时 deliberate 只对 policies 中的 kind 生效。
- [x] 1.3 测试（临时库）：关系/资产不进分母；deliberate 带理由生效且不进 gap；全 deliberate → denominator=0, ratio=None；与 `coverage_ledger` 结果在同一输入下等价。

## 2. 出口统一

- [x] 2.1 `pull_domain_standards` 改调 `domain_coverage`；响应保留旧键，新增 `basis`、`deliberate`、`unaligned_gap`。测试：形状兼容 + 与直接调用相等。
- [x] 2.2 `bench_estate_ledger --coverage` 改调同一函数；markdown 展示 deliberate 与 basis。
- [~] 2.3 控制台 coverage 区块接同一函数（模板最小改动）。
- [x] 2.4 验收表（真库，改动前后必须核对）：

| domain | 现状 /standards | 目标（baked） |
|---|---|---|
| erp | 19/80 = 23.8% | **18/18 = 100%**（deliberate 27） |
| gov | 20/52 = 38.5% | **20/20 = 100%**（deliberate 3） |
| legal | 91/5145 = 1.8% | **91/133 = 68.4%**（clause deliberate 4986） |
| finance | 6647/6771 = 98.2% | **6647/6666 = 99.7%**（19 个指数是真缺口；政策粒度是 kind，不为它们开空豁免） |
| fd-observatory | 0/320 = 0% | **denominator 0，ratio null**（自建本体，deliberate 166） |

| standards | 6090/6093（新口径首次出现） | 3 条自建类型未对齐 = 真缺口 |
| data-ontology | 0/2 | 真缺口（2 个 entity 无对齐），保留 |

实测（部署后 pod 内 `domain_coverage`，sha-2d3c3d9）：erp 18/18、gov 20/20、legal 91/133、finance 6647/6666、fd-observatory 0/0(null)、standards 6090/6093、data-ontology 0/2。

## 3. 控制台性能

- [x] 3.1 `ledger.ledger` curation 层聚合化；`ensure_schema` 加 `(namespace, kind)` 索引。
- [x] 3.2 计时验收：finance <500ms、standards <500ms、legal <500ms（现在 3.76/2.59/1.21s）；测试断言查询次数不随单元数线性增长（可 mock 计数）。

## 4. 消费者探针

- [x] 4.1 `scripts/bench_consumer_probe.py`：读 `BENCH_BASE_URL`/`BENCH_PROBE_TOKEN`；对每个已发布未归档域拉 `/ontology`、`/standards`；核对 digest/version 与 DB 最新发布、coverage 与 `domain_coverage`；退出码 0/1（不一致）/2（鉴权失败）/3（服务不可用）。
- [x] 4.2 消费者 `bench-probe`（register_fleet.py / rotate token）→ Secret `law-bench-probe`（不入仓）。
- [x] 4.3 CronJob `bench-consumer-probe`（每日，挂 law-template 镜像）+ `chain-probes.json` 登记（law-bench 机器面条目，electrified）。
- [x] 4.4 首跑读数：全部域 PASS；故意改坏一个 digest（临时域）时读到 exit 1 再改回。

## 5. 收尾

- [x] 5.1 出片滚版（CI → relay → GitOps），真机复核 `/standards` 新数字 + 谦面详情。
- [x] 5.2 `openspec validate bench-truthful-coverage --strict`；全部相关单测绿。
- [ ] 5.3 归档；在 `docs/industry-ontology.md` 记下「唯一口径」与 deliberate 政策位置。

## Workflow follow-up

- deliberate 政策是人工策展：每次新增 kind 必须写理由，评审逐条看。
- 探针 token 只存在于 Secret；轮换用 register_fleet.py 的 rotate 路径。

## 执行记录（2026-12-01）

- 2.3 [~]：控制台页面当前**不展示覆盖率**（grep 无引用）——本变更不改 UI；若以后展示，直接调 `coverage_view`。
- 实测数字见 2.4 表（sha-2d3c3d9 部署后 pod 内求值）。
- 性能：ledger finance 3.76s→**0.21s**、standards 2.59s→**0.16s**、legal 1.21s→0.05s（`(namespace,kind)` 索引 + GROUP BY）。
- 探针：consumer `bench-probe`（id 11，7 域）、Secret `law-bench-probe`、CronJob `bench-consumer-probe`；手动 Job `domains_checked=7 problems=0 VERDICT ok`；`check_chain_probes.py` 报 `[reader-ok] law-bench（机器面）`。
- 部署：镜像 sha-2d3c3d9（口径）→ sha-6532da3（探针 header 修正：distribution 路由读 `x-consumer-token`，不是 Bearer）。
- finance 的 19 个指数保留为诚实缺口（政策粒度=kind，不为单实体开豁免）。
