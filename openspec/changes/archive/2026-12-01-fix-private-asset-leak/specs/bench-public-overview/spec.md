# Spec Delta — bench-public-overview

## MODIFIED Requirements

### Requirement: 匿名只读概览端点

公共 app SHALL 提供 `GET /api/public/overview` 端点，无需任何凭据可访问（豁免机制见 `public-api-service`），返回 JSON 载荷：`as_of`、`ontology_versions`、`assets`、`totals`。端点 SHALL 纯只读。载荷 SHALL NOT 包含语料正文、条款内容、客户身份、内部主机/凭据等非公开标识。版本与 digest 数据 SHALL 来自已发布状态。版本集合 SHALL 只包含 `archived_at IS NULL` 且可见性非 `private` 的域；**typed asset 投影 SHALL 使用同一可见性与归档规则**——私有或已归档域的资产 MUST NOT 出现在匿名面。

#### Scenario: 匿名请求返回概览载荷

- **WHEN** 无任何凭据的请求到达公共 pod 的 `GET /api/public/overview`
- **THEN** 响应 200，载荷含 `as_of`、`ontology_versions`（含 legal v1 的 version/digest/counts）、`totals`，且不含任何语料正文或内部标识字段

#### Scenario: digest 与发布版本对账

- **WHEN** 概览载荷中列出某本体版本
- **THEN** 其 `digest` 与 `published_at` 与分发面已发布版本记录一致

#### Scenario: 语料正文不出门

- **WHEN** 解析概览载荷全量字段
- **THEN** 载荷不含条款/实体正文内容、评估记录、客户名、API key、内部主机名或路径

#### Scenario: 归档域从概览消失

- **WHEN** 一个有历史发布版本的域被软归档
- **THEN** 该域的 `domain_key` 不再出现在概览载荷中，其余已发布域不受影响

#### Scenario: 私有域资产不匿名

- **WHEN** 一个 `private` 域发布了 typed asset（如 finance 的 `fact` 金标集）
- **THEN** 该资产 MUST NOT 出现在匿名 `assets` 列表中；把域改回 `public` 后可见
