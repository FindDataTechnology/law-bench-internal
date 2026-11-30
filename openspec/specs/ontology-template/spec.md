# ontology-template Specification

## Purpose

领域本体模板是一等物：三件套（本体 schema + 语料模板声明 + rubric 引用）打包、带版本、实例化开域。模板让「新增一个领域」从改代码变成发模板，是平台多领域扩张的骨架。总纲见 `docs/knowledge-platform-blueprint.md`。

## Requirements

### Requirement: 模板三件套与 schema 完整性

平台 SHALL 以结构化记录承载领域本体模板，模板 SHALL 包含三件套：本体 schema（实体类型词表、概念结构定义、关系种类词表、知识档位 tier 与 sensitivity 词表）、语料模板声明（语料源类型与组织约定，声明级，不含语料本身）、审核 rubric 引用（可指向既有 rubric 库条目）。

#### Scenario: 合法模板可保存并展示
- **WHEN** 平台管理员提交含完整四类词表与语料声明的模板
- **THEN** 模板保存成功并出现在模板列表，详情页可读全部三件套内容

#### Scenario: 缺词表模板拒绝实例化
- **WHEN** 对一个缺少档位词表的模板发起实例化
- **THEN** 实例化被拒绝并报明缺失项，不产生域

#### Scenario: 子模板只增不删
- **WHEN** 子模板 `extends legal-domain v1` 但尝试移除父模板的实体类型 `clause`
- **THEN** 模板保存被拒绝并报明「继承项不可删除」

#### Scenario: 继承后的有效词表
- **WHEN** 子模板在父模板基础上新增实体类型 `claim`
- **THEN** 以子模板实例化的域，其有效实体类型为父模板全部类型 + `claim`，且模板详情标出 `claim` 为本域新增

#### Scenario: 缺层声明拒绝保存
- **WHEN** 提交一份没有 `layer` 的模板
- **THEN** 保存被拒绝并报明缺失的层声明

### Requirement: 为必填 (#1)

本体 schema 的四类词表 SHALL 为必填；

#### Scenario: split-out behaviour 1
- **WHEN** this behaviour is exercised
- **THEN** the requirement above holds

### Requirement: 可被实例化 (#2)

缺失任一必填项的模板 SHALL NOT 可被实例化。

#### Scenario: split-out behaviour 2
- **WHEN** this behaviour is exercised
- **THEN** the requirement above holds

### Requirement: 可声明 `extends`（指向另一模板的某个具体版本），继承其四类词表与概念结构 (#3)

**继承约束**：模板 SHALL 可声明 `extends`（指向另一模板的某个具体版本），继承其四类词表与概念结构。

#### Scenario: split-out behaviour 3
- **WHEN** this behaviour is exercised
- **THEN** the requirement above holds

### Requirement: 只能**增补**词表项，SHALL NOT 删除或重命名父模板的项 (#4)

继承后子模板 SHALL 只能**增补**词表项，SHALL NOT 删除或重命名父模板的项；

#### Scenario: split-out behaviour 4
- **WHEN** this behaviour is exercised
- **THEN** the requirement above holds

### Requirement: 以子模板为准并在模板详情中标注覆盖来源 (#5)

同一词表项在父子冲突时 SHALL 以子模板为准并在模板详情中标注覆盖来源。

#### Scenario: split-out behaviour 5
- **WHEN** this behaviour is exercised
- **THEN** the requirement above holds

### Requirement: 校验**继承后的有效词表**完整（而非仅校验子模板自身的增量） (#6)

实例化前 SHALL 校验**继承后的有效词表**完整（而非仅校验子模板自身的增量）。

#### Scenario: split-out behaviour 6
- **WHEN** this behaviour is exercised
- **THEN** the requirement above holds

### Requirement: 另声明 `layer`（闭集见 `ontology-template-layering`）与 `authority`（`platform` 或 `external`） (#7)

**分层约束**：模板 SHALL 另声明 `layer`（闭集见 `ontology-template-layering`）与 `authority`（`platform` 或 `external`）。

#### Scenario: split-out behaviour 7
- **WHEN** this behaviour is exercised
- **THEN** the requirement above holds

### Requirement: 同层，跨层继承 SHALL 被拒绝 (#8)

`extends` 两端 SHALL 同层，跨层继承 SHALL 被拒绝；

#### Scenario: split-out behaviour 8
- **WHEN** this behaviour is exercised
- **THEN** the requirement above holds

### Requirement: 只能以 `aligned_with` 声明且不合并词表 (#9)

跨层语义关联 SHALL 只能以 `aligned_with` 声明且不合并词表。

#### Scenario: split-out behaviour 9
- **WHEN** this behaviour is exercised
- **THEN** the requirement above holds

### Requirement: 接受词表就地修改 (#10)

`authority: external` 的模板 SHALL NOT 接受词表就地修改。

#### Scenario: split-out behaviour 10
- **WHEN** this behaviour is exercised
- **THEN** the requirement above holds

### Requirement: 模板版本化

模板 SHALL 带单调递增版本号；已存在实例的模板 SHALL 不可就地改写历史版本（改字段即出新版本）；实例 SHALL 记录其据以创建的模板版本，且 SHALL NOT 因模板后续出新版本而自动变化。

**本变更新增**：父模板出新版本 SHALL NOT 自动改变子模板或已实例化域的继承基（继承是钉到具体版本的）。域 SHALL 能看到「父模板已有更新版本」的提示，但升级继承基 SHALL 为显式动作并留下记录。

#### Scenario: 修订出新版
- **WHEN** 管理员修改既有模板的任一字段并保存
- **THEN** 系统产生新版本，旧版本内容保持不变，已实例化域仍指向旧版本

#### Scenario: 父模板升版不静默传播
- **WHEN** 父模板发布 v2，子模板仍钉在 v1
- **THEN** 子模板与相关域的有效词表不变，界面提示「父模板可升级」

#### Scenario: 实例锚定创建版本
- **WHEN** 查看任一由 v2 模板实例化的域
- **THEN** 该域展示其模板来源为 v2，即使模板已到 v5

### Requirement: 实例化开域且内核零改动

模板实例化 SHALL 创建对应领域工作区并落「域↔模板版本」绑定；实例化过程 SHALL NOT 修改内核代码或内核数据结构（域包插拔契约：新领域不触 `src/bench` 内核分支）；实例化产物 SHALL 具备承接该模板词表内知识单元的能力。

#### Scenario: 新领域实例化
- **WHEN** 平台管理员以一份完整模板执行实例化并命名新领域
- **THEN** 系统创建该领域工作区、绑定模板版本，内核文件零改动，该域即可按模板词表登记知识单元

### Requirement: 法律域追溯登记

法律域 SHALL 作为第一个模板实例被追溯性登记（补建模板与绑定记录），登记过程 SHALL NOT 改变法律域任何运行时行为（存量测试全绿、既有页面/接口无可观测变化）。

#### Scenario: 法律域登记零回归
- **WHEN** 完成法律域模板追溯登记并运行全量既有测试
- **THEN** 全部通过，法律域组装/评测/复核/导出行为无可观测变化

### Requirement: 模板声明的作用域与可读性

模板详情 SHALL 展示其层、权威出处、继承链（若有）与跨层对齐声明。继承链 SHALL 标出每一跳的模板名与版本，使读者能回答「这个类型是从哪一层来的」。

模板的层与权威 SHALL 可被机器读面按域查询，MUST NOT 只能从模板详情页目视读取。

#### Scenario: 详情展示分层来源
- **WHEN** 查看一份 `extends foundation-v1` 的行业模板详情
- **THEN** 详情标出层为 `industry`、权威为 `platform`、继承链含 `foundation-v1`，并逐项标出哪些类型来自父层

#### Scenario: 机器读面可查层与权威
- **WHEN** 以域为参数调用模板元数据读面
- **THEN** 返回层与权威标识，无该域时如实报无而不是返回空对象

### Requirement: 模板可声明复制血缘

模板 SHALL 可选地声明 `derived_from`、`fork_diff` 与 `upstream{name, version, digest}`。三者一旦声明 `derived_from`，`fork_diff` 与 `upstream` SHALL 同时存在；缺任一项 SHALL 被拒绝。血缘 SHALL 只读记录来源，MUST NOT 改变模板的层、继承规则或实例化行为。

#### Scenario: 缺差异说明拒绝

- **WHEN** 保存一份 `derived_from` 指向官方模板但没有 `fork_diff` 的模板
- **THEN** 拒绝并说明复制件必须记录与来源的差异

#### Scenario: 血缘不改变层规则

- **WHEN** 一份带血缘的模板声明了与父模板不同的 `layer`
- **THEN** 仍按既有分层规则拒绝跨层继承

### Requirement: 导入模板受既有继承与完整性规则约束

从信封导入的模板 SHALL 通过与手工创建相同的 schema 校验（四类词表完整、tier/sensitivity 词表、层声明、`extends` 同层只增不删）。导入 MUST NOT 绕过这些规则；校验失败 SHALL 整体拒绝且不创建模板。

#### Scenario: 缺词表的导入模板被拒

- **WHEN** 导入一个缺少 tier 词表的模板信封
- **THEN** 拒绝并报明缺失项，模板未被创建

#### Scenario: 合规导入模板可实例化

- **WHEN** 导入的模板通过全部校验
- **THEN** 它可以像手工创建的模板一样被实例化为域，且有效词表完整
