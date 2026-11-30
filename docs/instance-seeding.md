# 实例灌入（instance seeding）

> 变更：`add-ontology-and-bench-standards-alignment`（能力 `ontology-instance-seeding`）。

## 一句话

把外部权威里已存在的实体（国家/城市/行业码/法规…）批量灌成知识单元：按
`(kind, external_key)` 幂等，每条带 `provenance{source, locator}`；**同键不同源
一律跳过并报出，绝不覆盖**——覆盖等于静默改写别人策展的内容。

## 三种归类（`src/bench/instance_seeding.py`，纯函数）

| 既有键 | 来源 | 归类 |
|---|---|---|
| 不存在 | — | `new` |
| 存在 | 同源 | `idempotent`（可安全重写；上游变则新版本） |
| 存在 | 异源 | `conflict`（跳过、报两侧来源、不改既有） |

快照：`snapshot_digest(units)` 用内核 canonical digest，按 composite key 排序（行序不影响）；空层 `empty_layer_problem` 拒绝发布。

## 用法

```bash
uv run python scripts/seed_ontology_instances.py --manifest data/ontology_seeds/example_organization.json --dry-run
uv run python scripts/seed_ontology_instances.py --manifest ... --domain legal
```

清单格式见 `data/ontology_seeds/example_organization.json`。`external_key` 用裸实体键
（如 `acme`）；crosswalk 的近端存在性检查用 `bare_key` 解析，故 seed 出的实体可被
本体对齐/crosswalk 直接引用。

## 写入路径

经 `authoring.authoring_create_unit(..., provenance=...)`，走内核唯一写路径，继承事件流与词表闸。

## 边界

- 快照发布（接 `publish_domain_snapshot`）尚未接线；`snapshot_digest` 已就绪待接。
- 首批真实数据（protocol 实体、法规实体）与 `fd-legal-kg` 七类收口待做（需真库/真源）。
