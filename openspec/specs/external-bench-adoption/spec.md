# external-bench-adoption Specification

## Purpose
把外部 benchmark 套件（题集 + 金标）作为可版本化、可核对的输入导入，经一个确定性运行器把「给定预测」跑出结论、写进统一的评测结论台账（`channel=external-suite`），使外部结论可复现、与本地 rubric 结论并列可比，且金标不泄漏进生成侧。

## Requirements

### Requirement: 外部套件必须携带许可、来源与上游钉定，并进入内容 digest

一份外部套件 SHALL 是一个可版本化清单，至少携带 `name`、`version`、`license`、`provenance`、`upstream_pin`，以及非空 `tasks`（每项含 `id`、`scorer`、`gold`）。许可/来源/上游钉定 MUST 进入该套件的内容 digest——两份「同名不同上游」的套件 digest SHALL 不相等。
声明商用用途而许可为 `UNVERIFIED`/`UNKNOWN`/`UNLICENSED` 时 SHALL 被拒绝并点名许可值。

#### Scenario: 缺许可拒绝
- **WHEN** 套件清单缺少 `license`
- **THEN** 校验失败并报缺少 `license`，运行不发生

#### Scenario: 上游钉定改变 digest
- **WHEN** 同一套件只改 `upstream_pin`
- **THEN** 两次的内容 digest 不相等

### Requirement: 运行器对给定预测打分，写出一条 external-suite 结论

对一份套件与一组预测（`task id -> 模型输出`）的一次运行 SHALL 经 `eval-verdict-ledger` 写出一条结论，`channel=external-suite`，至少携带：被评对象地址（预测集内容指纹作 subject）、尺子地址（套件 `name` + 内容 digest）、runner 标识与版本、逐条结果、结局。
运行器 MUST NOT 调用模型：同一预测集与同一套件 SHALL 总是产出同一结论（可复现）。

#### Scenario: 同输入产出同结论
- **WHEN** 用同一套件与同一预测重复运行
- **THEN** 结局与逐条结果相同

### Requirement: 评分失败记为 inconclusive，不得记为 fail

某任务无法评分（评分器抛错、超时、未知 scorer 等非判定性失败）SHALL 记为 `inconclusive`；只有评分器明确判为不通过才记 `fail`。
整轮结局折叠规则：任一 `fail` → `fail`；否则任一 `inconclusive` → `inconclusive`；否则 `pass`；空运行 → `inconclusive`（什么都没判，不是 pass）。

#### Scenario: 评分器异常记 inconclusive
- **WHEN** 某任务的评分器抛错
- **THEN** 该任务结局为 `inconclusive`，整轮若其余皆过则为 `inconclusive`

### Requirement: 金标隔离——gold 出现在生成输入里即拒绝运行

运行器 SHALL 支持传入生成输入（产生这些预测所用的提示/输入）。若任一任务的 gold 文本出现在任一生成输入中，该运行 SHALL 被拒绝并报「金标隔离被破坏」，MUST NOT 计入。
若未提供生成输入，则不做该检查，但读面/文档 SHALL 说明这是「未验证隔离」而非「已隔离」。

#### Scenario: gold 泄漏进提示被拒
- **WHEN** 某任务 gold 文本出现在 `--generation-inputs` 里
- **THEN** 运行被拒绝并报隔离破坏，不写结论

### Requirement: 运行按「套件 digest + 预测集版本」幂等

对同一套件 digest 与同一预测集（subject 版本 = 预测内容指纹）重放 SHALL 命中幂等，MUST NOT 产生重复结论行；套件或预测变化 SHALL 产生新记录。

#### Scenario: 同套件同预测重放命中等幂
- **WHEN** 对相同套件 digest 与相同预测重跑
- **THEN** 返回既有结论行标识，不新增行
