# Tasks

## 1. 投影实现

- [x] 1.1 `assets[]` 投影：新增 `_LATEST_ASSET_SQL`（DISTINCT ON domain_id,asset_kind）、`_asset_row_values`、`_build_assets`、`_kind_label`；每项九字段，不发 entries 本身。
- [x] 1.2 digest 对账：`kernel_manifest.digest_of(manifest)` 重算，与存储不符/缺失 → `status:"missing"` + `reason`。
- [x] 1.3 独立降级：资产查询失败 → `assets=[]` + `assets_error`，本体概览仍 200；`as_of` 取本体/资产较新者。
- [x] 1.4 label 解析：注册 provider `label_key` → `bench_catalog.kind.<kind>` 约定 → `kind` 兜底（公共 pod 无注册表时仍可读）。

## 2. 验证

- [x] 2.1 DB-free 投影逻辑自证（健康项 identity-only、篡改判 missing、ontology-only 兼容、as_of 合流）四项全绿——见交付说明的脚本输出。
- [x] 2.2 新增 `tests/test_public_overview.py` 三例（identity-only 无内容泄露、篡改 digest→missing、无发布→assets=[]）。
- [ ] 2.3 带库跑 `tests/test_public_overview.py` 全绿（本机 15432 隧道未起、无本地 PG，交 CI）。
- [ ] 2.4 生产 `scripts/smoke_prod.sh` 对真落点求值（`bench.finddatatech.cloud/api/public/overview` 含 `assets[]`，且与 `asset_publications` 对账）。

## 3. 收尾

- [ ] 3.1 归档前确认 root change `bench-asset-catalog-surface` 与本仓 delta 未各自实现第二份 digest。
- [ ] 3.2 部署后核对：谦面 `/api/bench-assets-catalog` 与官网资产清单读到同一批 kind/version/digest。
