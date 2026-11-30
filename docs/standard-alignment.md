# 本体标准对接（standard alignment）

> 变更：`add-ontology-and-bench-standards-alignment`（能力 `ontology-standard-alignment`）。
> 相关：`crosswalk-seam`（本地层↔共享层映射）、`ontology-template-layering`（`aligned_with`）。

## 一句话

「我们本体里的某类型」对应「某个外部标准的某个术语」= 一条**对齐断言**（知识单元，
SKOS 关系）；外部标准本身 = 一条**登记**（知识单元，带版本/来源/许可/核实日期）。
两者都走内核唯一写路径；对齐只有在「标准已核实且未过期 + 置信度过阈」时才算数。

## 为什么不建新表

对齐与交叉映射同源：做成知识单元即免费继承提案箱、逐字证据校验、追加式事件、
发布 digest。独立表会成为绕过唯一写路径的第二写入面（见 `src/bench/crosswalk.py` 同款理由）。

## 与 crosswalk 的区别（刻意分模块，design D3）

| | crosswalk | standard alignment |
|---|---|---|
| 关系闭集 | `same_as / role_of / maps_to` | SKOS：`exact / close / broader / narrower / related` |
| 对端 | 本地另一层 / 外部系统记录 | 已登记的**外部标准**术语 |
| 模块 | `src/bench/crosswalk.py` | `src/bench/standard_alignment.py` |

## 写入

```bash
# 先登记标准（带版本/来源/许可/核实日期），再写对齐；未登记标准会被拒。
uv run python scripts/import_standard_alignment.py --dry-run        # 只校验，不写
uv run python scripts/import_standard_alignment.py --domain legal   # 落地
```

清单格式见 `data/standard_alignment/standards.json`（含 `_alignment_format` 示例）。
**仓内清单是未核实骨架**：`verified_at` 为 epoch、`license` 为 `UNVERIFIED` 的登记会
被导入，但在台账里是 **stale**，不能支撑对外「已对齐某标准」的声明；核对编号/版次/许可后
把 `verified_at` 改成真实 ISO 时间即可转为有效。

写入入口（进程内）：`authoring.authoring_create_standard` /
`authoring.authoring_create_standard_alignment`。对齐的 `external_key` 形如
`<type>:<entity_key>#<standard>:<term>`，近端实体必须已存在（与 crosswalk 同规则）。

## 覆盖 / 诚实台账

`standard_alignment.coverage_ledger(...)` 产出纯数据：

- `aligned`：已核实标准 + 过阈置信度的实体（同一实体挂多条只算一次）；
- `low_confidence` / `stale` / `unregistered`：**不计入**覆盖，且分开报出原因；
- `deliberate_not_aligned`：**有意不对齐**（带理由），与 `unaligned` 缺口分开计数；
- `two_way_diff(declared, landed)`：「宣称采纳」与「实际落库」的双向差集，对外口径必须由它派生。

读面：`coverage_from_domain(conn, domain_key=..., entities=[...])` 直接从该域的
`standard` / `standard-alignment` 单元取值；CLI `scripts/standard_alignment_coverage.py
--domain legal --entities-file entities.json` 打印同一份台账（控制台复用同一函数，二者不会分叉）。

## 边界

- 本机无外网时，标准编号/版次/许可**未核实**——仓内为骨架，落地前逐条在线核对。
- GB 国标正文不可自由分发：只存编号 + 自建映射，不 embed 正文。
