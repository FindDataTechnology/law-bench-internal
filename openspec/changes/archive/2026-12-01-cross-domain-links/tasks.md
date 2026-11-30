# Tasks

## 1. 语法与存量报告（只读）

- [x] 1.1 `src/bench/cross_ref.py`：`parse_ref(ref, known_domains)` / `format_ref(scope,key)` / `is_qualified`；纯函数，测试覆盖合法/未知域/非法键。（tests/test_cross_ref.py 5 绿）
- [x] 1.2 台账只读扫描：`dangling_edges`、`dangling_cross_ref`、`cross_ref_to_private_domain`；真库跑一次，记录存量。（线上跑：dangling_cross_ref=0、private=0、dangling_edges=8，全 finance `traded_on` 指向不存在的美股；见 evidence/stock-scan-2026-12-01.md）
- [x] 1.3 存量非 0：清单已落 evidence/stock-scan-2026-12-01.md。**存量清理需人**（`delete_unit` 是 hard-stop，机器身份不得删）；防复发已由 2.x 写侧校验覆盖（seed 再跑会跳过这 8 条）。

## 2. 写入校验

- [x] 2.1 `authoring_create_relationship` 增加本地端点校验（与对齐同一套 `crosswalk.endpoint_problem`）；测试：缺失拒绝、存在通过。（tests/test_relationship_endpoints.py 5 绿，本地 PG 实测）
- [x] 2.2 跨域端点校验：目标域存在、未归档、目标域该键为活单元；拒绝时错误信息点名 scope/key；测试三条拒绝 + 成功。（同上，已覆盖）
- [x] 2.3 attrs 仅在**跨域边**记录 `from_scope/to_scope`（两侧都写；本地边不写，保持 manifest 内容纯函数），外部键原样；测试断言发布 entry 里有 scope。（同上）

## 3. 发布与消费者契约

- [x] 3.1 契约文档：跨域引用的解析规则（同一拉取时点、目标域最新发布、不隐式携带内容）；`/ontology` 形状不变、shape_version 不变。（docs/industry-ontology.md「跨域引用」节）
- [x] 3.2 端到端：造一条真实跨域边（用临时/一次性库，测试数据不留在生产）；拉两个域核对可解析。（tests/test_relationship_endpoints.py::test_cross_domain_edge_publishes_and_resolves，本地一次性库，发布携带 scope + 消费侧可解析）

## 4. facet 外部节点

- [~] 4.1 paas facet 详情接口：跨域端点 `external:{domain,key}`；前端渲染虚线外部节点并可跳转。
- [~] 4.2 真机：详情页看到外部节点（ego 登录复核）。

## 5. 收尾

- [x] 5.1 出片滚版 + 探针/台账绿；`openspec validate cross-domain-links --strict`。
- [ ] 5.2 归档；在 docs/industry-ontology.md 记跨域引用语法与解析规则。

## Workflow follow-up

- 阶段 1 报告与阶段 2 拒绝可以同批上线，前提是存量为 0。
- 私有域被公开域引用：只报不拒（引用不含内容），由评审决定。

## 执行记录（2026-12-01）

- 1.3 存量清理完成（运维身份）：finance 的 8 条 `traded_on` 悬空边已删除（源是美股 ticker，导出时因无名称未物化）；`relations.json` 同步剔除（6433→6425），finance 重新发布 **v4 `7b71d30ac3`**。台账 `--strict` 0 findings。
- 2.3 修正：跨域边两侧都写 scope；本地边不写（写进去会让两个域同内容 digest 不同，被 manifest 纯函数测试抓住）。
- 4.x 移至独立 change（paas）：`facet-cross-domain-nodes`（谦面图渲染外部节点）。
- 上产：镜像 sha-89229dc（跨域引用 + 端点校验 + 台账检查），CI 绿；consumer probe `domains_checked=7 problems=0 VERDICT ok`；estate ledger 0 findings。
