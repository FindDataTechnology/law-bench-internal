# Tasks

- [x] 1 资产投影加 visibility 过滤；测试：私有域资产匿名不可见、公开可见。
- [x] 2 台账识别 asset 发布（`assets` 字段 + 规则修正）；测试：有资产无 ontology 发布不报、两无才报。
- [x] 3 生产：finance 恢复 public、consumer id=10 挂回 finance；`bench_estate_ledger --strict` 零 findings。
- [x] 4 出片滚 sha + relay；匿名总览资产列表复核（finance fact 在、private 域不在）。
- [x] 5 归档本 change。

执行记录（2026-12-01）：镜像 sha-4768ee1（CI 绿）已滚（6 处 law-template 引用），relay 用 skopeo 直补 ccr；ArgoCD 同步后新 pod Running。真机复核：finance 公开时匿名 `assets` 含 `finance/fact 105`；把 finance 改 private → 触发 public-sync → `assets` 只剩 `legal/rubric`；改回 public → 恢复。该复现即 spec 的「私有域资产不匿名」场景。ledger `--strict` 0 findings，gov 的 11 条 `gov-fact` 仍作模板外警告（非资产搁架）。smoke_prod PASS。
