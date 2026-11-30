# 外部 benchmark 套件对接（external-bench adoption）

> 变更：`add-ontology-and-bench-standards-alignment`（能力 `external-bench-adoption`）。
> 相关：`eval-verdict-ledger`（结论台账）、`judge-channel-selection`（判官校准）。

## 一句话

外部 benchmark 套件 = 一份**可版本化清单**（题集 + 金标 + 许可/来源/上游钉定）；
运行器对**给定预测**打分（不调模型），经既有台账写出一条 `channel=external-suite`
结论。同输入必得同结论，可复现；评分器出错记 `inconclusive`，绝不记 `fail`。

## 为什么不让运行器调模型

调模型会让"同一套件同一预测"每次结果不同、并引入成本与网络依赖。这里把「产预测」与
「评测」分开：谁生成的预测（人/另一条链/模型）不归本运行器管，它只对**给出的预测**与
金标求值。这样评测侧是确定性、可离线、可复算的。

## 用法

```bash
uv run python scripts/run_external_suite.py --dry-run           # 只打分，不写
uv run python scripts/run_external_suite.py                      # 写成一条结论
uv run python scripts/run_external_suite.py --commercial         # 商用：拒绝未清许可
uv run python scripts/run_external_suite.py --generation-inputs prompts.json  # gold 泄漏即拒
```

输入：
- `--suite`：套件清单（格式见 `data/external_suite/example_suite.json`）；
- `--predictions`：`task id -> 模型输出` 的 JSON；
- `--generation-inputs`（可选）：产预测所用的提示/输入，用于金标隔离检查。

落点：`eval_runs`（PostgreSQL），`channel='external-suite'`、`runner_ref/runner_version`、
`ruler_kind='eval-suite'`、`ruler_digest`=套件内容 digest、三态 `outcome`。

## 记法与规则（`src/bench/external_bench.py`，纯函数）

- 评分器闭集：`exact`（归一化后相等）、`contains`（gold 子串出现在预测中）；
- 结局折叠：任一 `fail`→`fail`；否则任一 `inconclusive`→`inconclusive`；否则 `pass`；空→`inconclusive`；
- `suite_digest`：对 `name/version/license/provenance/upstream_pin/tasks` 用内核 canonical digest，tasks 按 id 排序（行序不影响 digest）；
- 幂等：`(套件 digest, 预测集版本)` 命中则不重复写。

## 边界

- 库内示例 `example_suite.json` 是**格式示例**，非真实数据集。
- 真实套件（LegalBench/CUAD/LawBench/LexEval…）的**许可须在线核实**后方可声明商用；研究许可 ≠ 商用许可。
- gold 必须隔离在评测侧：用 `--generation-inputs` 自查；不传则该检查不执行，属「未验证隔离」。
