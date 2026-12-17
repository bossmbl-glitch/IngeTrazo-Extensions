# 參數櫃體

- **母套件：** `02_IntegratedTools`
- **功能入口 ID：** `cabinet;cabinet_edit`
- **實際原始碼：** `plugins/lime_integrated_tools_ingetrazo.py`
- **原始圖示與資料：** `plugins/lime_integrated_assets/`
- **功能說明：** 櫃體尺寸、面板、抽屜、把手、量體轉換、拉伸連動

## 後續迭代

使用 Codex 修改本功能時，先閱讀本目錄下的規格與已知問題，然後只修改母套件中相關程式；不得忽略對其他功能的回歸測試。

> 子功能目前沒有獨立 Python 入口，不要直接把主程式切割搬入本目錄。


## 2026-12-17 管理補充
- 版本依 [母套件 README](../../README.md)，develop 0.19.0；1.0.0 為發行封存，不能混用。狀態：已實作來源；1.0.0 封存版多櫃與分格，Windows 待驗。
- 核對規格：[母套件 SPEC](../../SPEC.md)；[子功能測試](TESTS.md)、[已知問題](KNOWN_ISSUES.md)、[母套件累計歷史](../../CHANGELOG.md)。
- 目前未新增子功能或拆分主程式。
