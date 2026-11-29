# Design

## Context

见 proposal.md。`public_overview.py` 现查 `ontology_publications` 取最新一版/域；`asset_publications`（`workspace_store.py` 建表）存非本体种类的已发布版本，列含 `asset_kind/version/digest/shape_version/manifest/published_at`。`publication_kinds` 的注册在公共 pod **不一定加载**（domain pack 只在 console 路由导入），所以不能靠注册表枚举种类。

## Goals / Non-Goals

**Goals:** 匿名面能列出已发布资产（身份+规模）；不泄露内容；失败/篡改如实报。

**Non-Goals:** 不露条目正文；不新增匿名端点；不改发布/拉取；不引入价格/结算。

## Decisions

### D1 读表而不是读注册表

- 决策：`SELECT DISTINCT ON (domain_id, asset_kind) ... FROM asset_publications`。
- 理由：已发布行就是事实；注册表是「本部署能发布什么」，公共 pod 未必加载，靠它会漏。
- 备选：遍历 `publication_kinds.list_kinds()`——被否（公共 pod 通常为空，且会把「没发布」与「没注册」混为一谈）。

### D2 字段闭集 + digest 对账

- 决策：每项固定九字段；用 `kernel_manifest.digest_of(manifest)` 重算并比对存储 digest，不符/缺失 → `status:"missing"` + `reason`；`entry_count = len(manifest.entries)`，不发 entries 本身。
- 理由：`summary` 是内容（进 digest），`name` 可能含业务细节；只出计数即可让人核对「有什么、多大、哪版」。digest 对账是唯一能抓篡改/腐坏行的廉价判据。
- 备选：信任存储 digest 不重算——被否（篡改行会静默显示为健康）。

### D3 资产段独立降级

- 决策：本体查询失败仍 503（既有）；资产查询失败只让 `assets=[]` 并带 `assets_error`，不回退不 503。
- 理由：一张还没有 `asset_publications` 的副本不应把本体概览一起打掉。
- 备选：一并 503——被否（回归与资产无关的可用面）。

### D4 label 的诚实解析

- 决策：优先注册 provider 的 `label_key`；注册表为空时按 `bench_catalog.kind.<kind>` 约定查 i18n（默认 zh），仍取不到则回退 `kind` 本身。
- 理由：不编造、不空白；公共 pod 无注册表时仍给出「评分规则」这类可读名。

## Risks / Trade-offs

- [重算 digest 的 CPU] 每个资产版本一次 `digest_of`——数量级为「域×已发布种类」，可忽略。
- [ClusterIP 依赖] 谦面侧消费此端点用 in-cluster ClusterIP（facet pod 无集群 DNS），Service 重建换 IP 会断；已在部署清单注明。
- [未来 kind 命名不符约定] label 会回退为 kind id（如 `rubric`）——仍可读、不编造；补 i18n 词条即恢复。

## Migration Plan

向后兼容：旧消费方不读 `assets[]` 不受影响；新增字段不改变既有字段。回滚 = 回退该路由文件，前端读到缺 `assets` 时按空处理。
