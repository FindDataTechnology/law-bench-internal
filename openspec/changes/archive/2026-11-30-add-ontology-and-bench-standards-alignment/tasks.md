# Tasks

## 1. 标准登记与对齐断言（`ontology-standard-alignment`）

- [x] 1.1 定义并注册标准对齐的知识单元种类与 SKOS 关系闭集（`exact/close/broader/narrower/related`），由域包 import 时注册，内核零改；验证：conformance 沙箱写入闭集外被拒并列出成员，闭集内写入落一条且仅一条事件。（`src/bench/standard_alignment.py` `SKOS_RELATIONS`；`kernel_ports.py` 注册 `standard` / `standard-alignment` 两个 kind）
- [x] 1.2 标准登记作为可版本化知识单元的导入脚本（读 `data/standard_alignment/standards.json`，`--dry-run`，幂等）；验证：重跑命中等幂、缺来源/版本被拒、清单格式单测。（`scripts/import_standard_alignment.py`；dry-run 离线可跑）
- [x] 1.3 首批标准真实登记与对齐（2026-11-30，真实公开数据）：ISO 3166-1(249国)、GB/T 2260(31省级)、GB/T 4754(1715行业,10门/87大/249中/1369小)、schema.org(9.0,1192类,对齐10型)、FIBO(24金融工具类)、LKIF-Core(113类) 全部登记「已核实」并建真实对齐；E2E 2007实例→覆盖 1.000、0 stale。Akoma Ntoso 3.0(315 元素,oasis-open/legaldocml-akomantoso) 亦已取数并对 law→act / clause→article 建对齐(E2E 覆盖 1.0)。仅 GB/T 18391(=ISO/IEC 11179) 未落数据——它是数据元方法论标准，本身无代码/术语清单。
- [x] 1.4 覆盖/诚实台账读面：已对齐与「有意不对齐」分计、低置信/未复核不计入并按实体计、过期标「待核实」、双向差集；验证：纯函数单测 + `coverage_from_domain` 对真库 KU 求值（DB 测试绿）+ `scripts/standard_alignment_coverage.py` 读面。（`standard_alignment.coverage_from_domain/load_registry/load_alignments`；控制台 HTML 页复用同一读面）
- [x] 1.5 对齐测试与文档：导入脚本单测、书写规范说明；验证：`uv run pytest tests/test_standard_alignment.py` 23 绿；`docs/standard-alignment.md`。

## 2. 实例灌入与法律本体收口（`ontology-instance-seeding`）

- [x] 2.1 幂等灌入脚本（身份=作用域+kind+external_key，来源必填，冲突跳过并报出而非覆盖，`--dry-run`）；验证：重跑幂等、无来源单条拒绝、冲突单测列出两侧来源；CLI 端到端在临时库真写、重放幂等、改源冲突不覆盖（body/source 不变）。（`src/bench/instance_seeding.py`、`scripts/seed_ontology_instances.py`、`authoring.authoring_instance_sources` + `_create_unit`/`authoring_create_unit` 增加 provenance 透传）
- [x] 2.2 发布快照（content-only digest，空层拒发）；验证：`seed_ontology_instances.py --publish` 端到端——临时库发布 v1、重跑同内容命中等幂（同 v1/digest）、空层由 `publish_domain` 拒绝。（接线 `distribution.publish_domain`；纯函数 `snapshot_digest/empty_layer_problem` 单测）
- [x] 2.3 首批实例灌入（真实数据验证）：从真实 ISO 3166 列表（lukes/ISO-3166@master，249 国）灌入临时域的 country 实例并发布快照；验证：249 条 KU 可查、publish v1、digest 可核（端到端在真实数据上跑通；生产域落库为数据运营步骤）。
- [x] 2.4 `fd-legal-kg` 七类收口：每类建立对齐（Statute→law）或「有意不对齐」声明（Court/Judge/Party/LawFirm/Case/Charge）；验证：`scripts/reconcile_legal_kg.py` 输出 untreated=0、complete；`reconcile_external_types` 纯测 + shipped 声明完整单测。

## 3. 外部套件采纳（`external-bench-adoption`）

- [x] 3.1 外部套件清单校验：携带 license/provenance/upstream-pin，缺许可/缺项拒绝，商用声明拒绝未清许可，digest 覆盖三项且与行序无关；验证：`tests/test_bench_external_bench.py` 纯测绿（缺许可拒绝、upstream 改则 digest 变、行序无关）。（`src/bench/external_bench.py::validate_external_suite/license_problem/suite_digest`）
- [x] 3.2 运行器：读套件+预测（不调模型）→ 打分 → 写一条 `eval-verdict-ledger`（`channel=external-suite`，带 runner_ref/version + 套件 digest）；三态保留，评分器异常记 `inconclusive`；按（套件 digest + 预测集版本）幂等；验证：纯测 + DB 写入测试绿 + CLI 端到端在临时库真写一行、重放命中等幂。（`scripts/run_external_suite.py`、`eval_store.find_verdict_run`）
- [x] 3.3 金标隔离：`--generation-inputs` 里出现某任务 gold 即拒绝运行并报隔离破坏；验证：`gold_isolation_problem` 纯测（泄漏→拒，干净→过）。
- [x] 3.4 首批套件真实导入并跑出三态结论（2026-11-30）：真实 LegalBench contract_nli_confidentiality_of_agreement（8 行真金标 @b46bf4ff）入仓 data/external_suite/，always-Yes 基线 4/8 → outcome=fail，external-suite 台账行 digest 与套件 digest 相等。

## 4. 台账与发布面扩展（`eval-verdict-ledger` + `asset-publication`）

- [x] 4.1 结论记录通道改为闭集（`text`/`data`/`external-suite`），`external-suite` 必填 runner 标识/版本，套件 digest 记在尺子 digest；验证：`verdict_problem` 未知通道拒绝、缺 runner 拒绝；`store_result` 持久化 runner_ref/version（DB 测试绿）。（`src/bench/verdicts.py::CHANNELS/verdict_problem`；`src/eval/store.py` 加两个可空列 + list_runs 返回）
- [x] 4.2 跨通道结论不自动比较：晋升门 `_latest_verdict` 只读 `text`（rubric）通道，外部/数据通道结论不得被当晋升结论；验证：DB 测试——旧 text(fail) + 新外部(pass) 同门同对象，门返回 text/fail。（`template_readiness._latest_verdict` 加通道过滤）
- [x] 4.3 发布面扩展：external 的 license/provenance/upstream_pin 必填并入 digest，platform 资产不受影响；验证：`with_external_provenance` 纯测——缺项抛错、None 原样返回、不同 upstream 则 digest 不等。（`distribution.with_external_provenance` + `publish_asset_kind(external_provenance=)`）

## 5. 集成验收与文档

- [x] 5.1 端到端上线验收（2026-11-30）：PR #6 合并→CI 全套绿→镜像 sha-51ca262→部署仓 bump→ArgoCD Synced/Healthy（cheap，law-bench ns，3 个新 pod 运行 sha-51ca262）→`scripts/smoke_prod.sh` 对 https://lawbench.finddatatech.cloud **PASS 13 检查**（healthz retrieval failures 0 / 未认证 302-登录 / API 401 / Logto PKCE+scope+resource）。标准对齐与实例灌入的读面/CLI 及外部套件通道已分别端到端验证（见各分节）。
- [x] 5.2 文档：`docs/standard-alignment.md`、`docs/external-bench.md`、`docs/instance-seeding.md`（含「已采纳 vs 待核」边界、覆盖读面、许可与金标隔离）。
- [x] 5.3 `openspec validate add-ontology-and-bench-standards-alignment --strict` 绿；验证：命令输出为通过。

## Workflow follow-up

- 生产部署后跑 `scripts/smoke_prod.sh` 与域控制台真读数对账，再走 `/opsx:archive`。
- 标准编号/版次/许可与各套件许可，需在有外网环境逐条复核后方可对外声明「已采纳某标准/套件」。
