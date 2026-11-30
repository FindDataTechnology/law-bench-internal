# Design

## Context

- 关系端点存在性今天**没有校验**（`authoring_create_relationship` 只查 kind 词汇，然后
  `relationship_external_key` 拼键）。对齐路径有 `crosswalk.endpoint_problem` +
  `crosswalk_known_endpoints`（域内活单元 ∪ 待审提案）。
- 发布：`_entry_from_unit` 只要求 attrs 有 `from_key/to_key`，不验证端点存在 → 悬空边可发布。
- 域间不共享键空间；`domains.key` 是公开契约的一部分（七个域 key 已稳定）。

## Goals / Non-Goals

**Goals**：跨域引用有唯一语法与解析器；关系端点（本地+跨域）写入即校验；悬空引用可被每日台账发现；
发布层 additively 携带 scope 信息；facet 能渲染外部节点。
**Non-Goals**：把多个域的图合并成一张全局图（消费侧仍是逐域拉取）；跨域权限模型（沿用域可见性）；
自动删除历史悬空边。

## Decisions

**D1 语法 `<domain>/<type>:<key>`。** 理由：现有 external_key 已用 `:` 与 `#` 作内部结构，
`/` 不在任何既有键里；解析器：第一个 `/` 前必须是已存在的 `domains.key`，其后是目标域的完整
external_key（允许再含 `:`）。纯函数 `parse_ref(ref, known_domains) -> (scope|None, key)`，
无 IO、可单测。**拒绝**在非首段出现 `/` 的键（避免歧义）。

**D2 校验分层，先报告后拒绝。**
- 阶段 1（本 change 第一步，read-only）：扫描存量关系，统计本地悬空与跨域悬空，台账加
  `dangling_edges` 检查；不改写。
- 阶段 2：写入路径拒绝——本地端点走与对齐同一套 `endpoint_problem`；跨域端点查目标域
  `authoring_live_keys`。目标域不存在 → 拒绝；目标域私有/归档 → 按 D4 处理。
理由：历史数据可能有悬空边（从未校验），一步切成拒绝会让调用方突然报错且无法解释历史。

**D3 发布形态 additive。** 关系 entry 保持 `external_key/body/attrs` 不变；`attrs` 仅在限定引用时增加
`from_scope/to_scope`（本地键不写：本地即本域，写进去会让两个域的相同内容 digest 不同）；`from_key/to_key` 原样
（可能含 `domain/` 前缀）。不改 shape_version（新增 attrs 不改变 entry 键集）。

**D4 可见性与归档。**
- 跨域边写入：目标域必须存在且未归档；目标域 `visibility='private'` 时，若来源域是 public，
  只允许引用不泄露内容——引用只含 key，允许；**但台账要报 `cross_ref_to_private_domain`** 供评审。
- 目标域归档：已有边保留（软退出语义），台账报 `dangling_cross_ref`。

**D5 台账检查。** `bench_estate_ledger` 新增：`dangling_edges`（本地端点不存在）、
`dangling_cross_ref`（跨域端点在目标域不存在或目标域已归档）、`cross_ref_to_private_domain`。
只读，进 `--strict` 红。

**D6 facet 外部节点。** 详情接口把跨域端点标 `external: {domain, key}`；前端渲染为虚线外部节点，
点击跳到目标域详情。不拉取目标域图。

## Risks / Trade-offs

- **[收紧校验挡住了真实调用]** → 阶段 1 先报告一周；生产目前只有 finance 新写的本地边，风险低。
- **[引用语法与未来键冲突]** → `<domain>/` 前缀只允许域键；域键集合受 `domains` 表约束。
- **[消费者要拉两个域]** → 契约文档写明；`fd-wire` 今天只消费 legal，不受影响。
- **[私有域存在性泄露]** → 引用只含 key 不含内容；台账单独报出，评审决定是否允许。

## Migration Plan

1) `cross_ref` 模块 + 测试 → 2) 台账只读检查上线并跑存量（预期 0 悬空）→ 3) 写入校验（本地）
→ 4) 跨域校验与 attrs scope → 5) facet 外部节点 → 6) 契约文档 + 归档。

## Open Questions

- 阶段 2 切换时机：存量若为 0，可与本 change 同批上线；若非 0 先清理再切。
- 是否提供跨域边的「反向引用」查询（目标域看到谁引用了我）？本轮只做台账报出。
