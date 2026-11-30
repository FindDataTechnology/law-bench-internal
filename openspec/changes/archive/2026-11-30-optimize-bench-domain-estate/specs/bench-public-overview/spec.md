# Spec Delta — bench-public-overview

## MODIFIED Requirements

### Requirement: 匿名只读概览端点

公共 app SHALL 提供 `GET /api/public/overview` 端点，无需任何凭据可访问（豁免机制见 `public-api-service`），返回 JSON 载荷：`as_of`（数据快照时间）、`ontology_versions`（每个已发布本体版本：`domain_key`、`version`、`digest`、`published_at`、`counts`（实体数、关系数、gold/silver/bronze 分层分布））、`totals`（平台级汇总）。端点 SHALL 纯只读：不写任何表、不触 `last_used_at`、不产生发布或升格副作用。载荷 SHALL NOT 包含语料正文、条款内容、客户身份、内部主机/凭据等非公开标识。版本与 digest 数据 SHALL 来自已发布状态（复用 `knowledge-distribution` 的发布版本记录），不另建账。版本集合 SHALL 只包含 `archived_at IS NULL` 且可见性非 `private` 的域——归档是软退出，其历史发布版本 MUST NOT 继续出现在匿名面。

#### Scenario: 匿名请求返回概览载荷

- **WHEN** 无任何凭据的请求到达公共 pod 的 `GET /api/public/overview`
- **THEN** 响应 200，载荷含 `as_of`、`ontology_versions`（含 legal v1 的 version/digest/counts）、`totals`，且不含任何语料正文或内部标识字段

#### Scenario: digest 与发布版本对账

- **WHEN** 概览载荷中列出某本体版本
- **THEN** 其 `digest` 与 `published_at` 与分发面已发布版本记录一致（概览是发布状态的只读投影，不是第二发布面）

#### Scenario: 语料正文不出门

- **WHEN** 解析概览载荷全量字段
- **THEN** 载荷不含条款/实体正文内容、评估记录、客户名、API key、内部主机名或路径

#### Scenario: 归档域从概览消失

- **WHEN** 一个有历史发布版本的域被软归档（`archived_at` 置位）
- **THEN** 该域的 `domain_key` 不再出现在概览载荷的 `ontology_versions` 中，其余已发布域不受影响
