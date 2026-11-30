# 存量悬空边扫描（task 1.2 / 1.3）— 2026-12-01

只读，跑在线上 law-bench 库（`postgres/postgres.svc` ns，db `law_bench`），用
`scripts/bench_estate_ledger.py --json`（cross-domain-links 分支代码，镜像尚未出片）。
通过临时 `kubectl port-forward svc/postgres` 本地连库，未做任何写操作。

## 结果

- `dangling_cross_ref`：0
- `cross_ref_to_private_domain`：0
- `dangling_edges`：**8**（全部在 `finance` 域）

8 条都是 `traded_on` 关系，`from_key` 指向 8 个在库中完全不存在的美股 `stock:*`
（`AAAP/AACB/AACBR/AACBU/AACG/AACI/AACIU/AACIW`，均 SPAC），`to_key=venue:XNAS` 正常。

```
stock:AACBU -traded_on-> venue:XNAS
stock:AACG  -traded_on-> venue:XNAS
stock:AACI  -traded_on-> venue:XNAS
stock:AACIU -traded_on-> venue:XNAS
stock:AACIW -traded_on-> venue:XNAS
stock:AAAP  -traded_on-> venue:XNAS
stock:AACB  -traded_on-> venue:XNAS
stock:AACBR -traded_on-> venue:XNAS
```

## 成因

`scripts/seed_finance_relations.py` 只物化 `industry/person/organization/exchange`
端点（`ENDPOINT_KINDS`），不物化 `stock`；这 8 个美股从 key 拿不到对应 `stock:` 单元，
但关系边仍被写入（当时 `authoring_create_relationship` 尚无端点校验）。

## 已修复（防复发）

写侧端点校验（本 change 阶段 2）上线后，`seed_finance_relations.py` 再跑会自动**跳过**
这 8 条并计入 `skipped`（走 `authoring_create_relationship` 的本地端点校验），不再产生新的悬空边。

## 存量清理（未做，需人）

`authoring_delete_unit` 命中 `hard_stops`（`delete_unit` 机器身份不得执行），故本会话
**未删除**线上这 8 条。处置建议（择一，需人操作或补数据）：
1. 补 `stock:AAAP…` 等 8 个美股单元后再发布 finance（让边变有效）；或
2. 由人工 operator 软删除这 8 条 `traded_on` 边。

在此之前，线上 `bench-estate-reader`（`--strict`）会因这 8 条保持红色——按该 CronJob
注释「允许常态红」，红即事实，不是故障。cross-domain-links 的**代码**（阶段 1 报告 +
阶段 2 写侧拒绝 + D5 台账检查）可先行，存量清理不阻塞代码。
