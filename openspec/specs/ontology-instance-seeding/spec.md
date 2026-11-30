# ontology-instance-seeding Specification

## Purpose
把外部权威里已经存在的实体（国家、城市、行业码、法规实体等）批量、幂等、可溯源地灌入某层本体并发布为快照，使平台本体从「只有类型词表」变成「有真实内容」；同时让外部权威持有的另一套本体（如 `fd-legal-kg` 的 7 类）与平台域本体收口为可查询的对齐，而不是两套互不相认的孤岛。

## Requirements

### Requirement: 实例灌入按「作用域 + 类型 + 外部键」幂等

实例级知识单元的灌入 SHALL 以「作用域 + `kind` + `external_key`」为幂等身份；同一上游内容重复灌入 MUST NOT 新增版本或重复行；上游内容变化时 SHALL 产生一个新版本并记录上游版本标识与来源。
灌入 SHALL 只写实例级单元，MUST NOT 修改或删除既有的非灌入单元。

#### Scenario: 重跑同一上游命中等幂
- **WHEN** 对同一份上游实例数据连续灌入两次
- **THEN** 第一次产生新单元，第二次命中幂等、不新增、不报错

#### Scenario: 上游变更产生新版本
- **WHEN** 上游实例数据自上次灌入后发生变化
- **THEN** 产生一个新版本并记录新的上游版本标识，旧版本保持字节不变

### Requirement: 每条灌入实例必须携带可回溯来源，缺失即拒绝

每条灌入的实例 SHALL 携带来源标识（上游系统、来源版本、来源内定位如标识符或行键）。来源缺失或为空时 SHALL 被拒绝并点名缺项，MUST NOT 落一条无源的实例。
来源 SHALL 能在读面回溯到上游具体位置，供人工核对。

#### Scenario: 无来源实例被拒
- **WHEN** 一条待灌入实例缺少来源标识
- **THEN** 该条被拒绝并报「缺少来源」，其余带源条目照常灌入

### Requirement: 灌入不得覆盖冲突的既有活单元，冲突须报出而非静默改写

当待灌入实例的键已存在一个来源不同的**活**单元时，灌入 MUST NOT 覆盖或删除既有单元；SHALL 跳过该条并在报告中列出冲突（既有来源 vs 待灌入来源）。
同一来源的更新 SHALL 走新版本而非就地改写。

#### Scenario: 键冲突跳过并报出
- **WHEN** 待灌入 `country:CN` 与一条来自另一来源的既有活单元同键
- **THEN** 跳过该条，报告列出两项来源，既有单元不变

### Requirement: 灌入结果可发布为带 digest 的快照，空快照被拒

被灌入的层 SHALL 可发布为 `vocabulary-release` 类快照，携带 content-only digest（payload 不含时间戳、发布者或版本号）。发布前 SHALL 校验该层非空；空层 MUST NOT 发布，因为空快照「钉住」不了任何东西。

#### Scenario: 空层拒绝发布
- **WHEN** 尝试发布一个没有任何已灌入实例的层快照
- **THEN** 发布被拒绝并报「空快照不是任何东西的快照」

#### Scenario: 同一内容重发布 digest 相等
- **WHEN** 同一层内容未变时重新发布
- **THEN** 新快照 digest 与上一次逐字节相等

### Requirement: 外部权威本体必须与平台域本体收口为对齐，不得两套并存却互不相认

当某个外部权威持有与平台域本体语义重叠的实体类型时（例如 `fd-legal-kg` 的 `Court`/`Judge`/`Party`/`LawFirm`/`Statute`/`Case`/`Charge` 与 legal-domain 的 `clause`/`law`），系统 SHALL 为每一对外部类型与平台类型建立对齐表达式（`same_as`/`role_of`/`maps_to` 或标准对齐关系），或显式声明「有意不对齐」并给理由。
收口后，每一外部类型 SHALL 要么有已确认对齐，要么有「有意不对齐」声明；两者皆无的外部类型 SHALL 在收口报告中被列为「未处置」并被算作缺口。

#### Scenario: 未处置的外部类型被计为缺口
- **WHEN** 收口后 `Charge` 既无对齐也无「有意不对齐」声明
- **THEN** 收口报告把 `Charge` 列为「未处置」，缺口计数不为零

#### Scenario: 对齐不复制外部类型
- **WHEN** 为 `Case` 建立到 legal-domain 类型的对齐
- **THEN** legal-domain 的有效类型集合不新增 `Case`，对齐以映射记录存在
