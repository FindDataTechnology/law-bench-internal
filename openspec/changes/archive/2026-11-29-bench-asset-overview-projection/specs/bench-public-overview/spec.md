# Spec Delta

## ADDED Requirements

### Requirement: 已发布资产的身份投影

概览载荷 SHALL 增设 `assets[]`，每个已发布资产版本一项，字段闭集：`domain_key`、`kind`、`label`、`version`、`digest`、`published_at`、`shape_version`、`entry_count`、`status`（必要时 `reason`）。载荷 MUST NOT 含条目 `name`/`summary`/正文、客户标识或内部主机。投影 SHALL 复用 `asset_publications` 的已发布记录与 `fd_ontology_kernel` 的 digest 实现，MUST NOT 新建第二份资产真源或 digest。匿名豁免 MUST 仍只作用于既有精确路径 `/api/public/overview`。

#### Scenario: 匿名读到资产清单

- **WHEN** 无凭据请求概览端点，且库中有已发布资产版本
- **THEN** 返回 200，`assets[]` 每项含九字段，且不含条目名/摘要/正文

#### Scenario: 未发布的种类缺席

- **WHEN** 某域某 kind 无已发布版本
- **THEN** 该项不出现在 `assets[]`，也不产生条目数为 0 的占位

#### Scenario: 豁免不蔓延

- **WHEN** 无凭据请求 `/api/public/assets` 或 `/api/public/overview/x`
- **THEN** 返回 401（豁免不扩展到同级路径）

### Requirement: digest 不符判 missing 且资产段独立降级

投影 SHALL 用与发布时同一 digest 实现重算 manifest digest；与存储值不符或 digest 缺失的项 SHALL 标 `status:"missing"` 并带 `reason`，MUST NOT 显示为正常。资产查询失败（如副本尚无 `asset_publications` 表）SHALL 使 `assets` 回空并带 `assets_error`，MUST NOT 连带令本体概览失败。

#### Scenario: 篡改 digest 判 missing

- **WHEN** 某行的存储 digest 与其 manifest 重算值不一致
- **THEN** 该项 `status` 为 `missing` 且带 `reason`，其余项不受影响

#### Scenario: 资产表缺失不拖垮本体

- **WHEN** 查询 `asset_publications` 抛错而本体查询正常
- **THEN** 端点仍 200，`assets` 为空且含 `assets_error`，`ontology_versions` 照常返回

#### Scenario: as_of 合流

- **WHEN** 资产版本的 `published_at` 晚于本体最新发布
- **THEN** 端点 `as_of` 取较新的那个，仍为数据时间而非服务器时钟
