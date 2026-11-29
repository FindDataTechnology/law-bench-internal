# Proposal

## Why

`/api/public/overview` 今天只投影本体的已发布版本。知验台的 bench 资产（尺子/金集/评测套件）与本体之外的知识资产已由 `asset-publication` 冻结成带 version/digest 的不可变版本（`asset_publications` 表），但匿名概览面看不到它们——谦面素材目录与知验台官网因此无法展示「已发布资产有什么」。缺口是**投影**，数据已存在。

## What Changes

- `/api/public/overview` 载荷增设 `assets[]`：每项是一个已发布资产版本的**身份投影**（`domain_key/kind/label/version/digest/published_at/shape_version/entry_count/status`）。只出身份与规模，**不出**条目 name/summary/正文/客户标识/内部主机。
- 投影直接读 `asset_publications` 表（不依赖进程内的 kind 注册表——公共 pod 不导入 domain packs），故公网面在未加载 pack 时也能列出已发布资产。
- 投影期做 digest 对账：重算值与存储值不符、或 digest 缺失 → 该项 `status: "missing"` 带 `reason`，不冒充可用。
- 资产查询独立降级：`asset_publications` 表缺失/查询失败时，`assets` 回空并带 `assets_error`，**不影响**本体概览（仍 200）。
- `as_of` 取本体与资产已发布时间的较新者；仍是「数据时间」不是服务器时钟。
- 匿名豁免不扩大：不新开端点，仍只 `/api/public/overview` 一条精确路径。

## Capabilities

### New Capabilities

（无。）

### Modified Capabilities

- `bench-public-overview`: 新增「已发布资产的身份投影」要求——`assets[]` 字段闭集、无正文/无内部标识、digest 对账判 missing、资产段独立降级、as_of 合流。

## Impact

- `src/web/routes/public_overview.py`：新增 `assets[]` 投影、资产 SQL、`_build_assets`、`_kind_label`，handler 独立降级。
- 只读；不新建账本、不改 digest 实现、不改发布/拉取语义。
- 复用 `fd_ontology_kernel.manifest.digest_of` 做 digest 对账，与发布时同一实现。
