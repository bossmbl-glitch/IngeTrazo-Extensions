# 萊姆整合工具箱｜累計版本紀錄

本文件整理可查證的版本及更新來源，不更新實際版號或發布；2026-12-17 僅文件管理。「來源可查」不等於已驗收。
    
### 0.19.0（儲存庫來源基準，非本次發布）
- 版本：0.19.0
- 發行類型：已發布 1.0.0；develop/main 入口仍 0.19.0；部分子功能實驗性
- 日期：2026-11-12 初次封存可查；原發行日期待確認
- 新增功能：未能單獨確認逐版差異者不推定；本版本可查功能：17 個既有子功能分區，包含參數櫃體、FFD、Lathe、地板、門組、百葉、定位、上色、配件。1.0.0 發行包另含窗型、統一庫、面板放置、批次櫃體與 40 項操作優化。
- 功能調整／BUG 修正：詳下方歷史來源。
- 已知問題：1.0.0 封存於 release/toolbox-v1.0.0；Windows GPU、顯示縮放及 PowerShell 安裝待驗，勿誤用 plugins/ 舊版。
- 測試及驗收狀態：正式 Release 記載 357 項自動回歸、31 個公區櫃體換把手、整批復原重做、ZIP 校驗；Windows GPU、顯示縮放、PowerShell 安裝待驗。
- 來源：[入口原始碼](../plugins/lime_integrated_tools_ingetrazo.py)；[歷史原始碼盤點](../INSTALLED_PLUGINS_AUDIT.md)（2026-11-12，非當前驗收）。

## 可追溯歷史（來源保留原日期／類型）
- 0.19.0：2026-11-12 原始碼備份（發行日期／類型不明），含 20 工具入口與 17 管理分區；完整早期 0.1.0 至前版記錄缺失，勿推定版本存在。
- 1.0.0-rc1、rc2、rc3（2026-11-24，候選版）以及 1.0.0（2026-11-25，既有正式 Release）：[封存包完整 CHANGELOG](https://github.com/bossmbl-glitch/IngeTrazo-Extensions/blob/d471df4e4c52b7fe91d65f81f2daff305c7cf335/02_CabinetBuilder/releases/1.0.0/package/CHANGELOG.md)。rc1 抽屜／批次／資料庫，rc2 多櫃只改指定欄、固定高度與漂移修正，rc3 40 項操作優化；1.0.0 封存 rc3、資源與功能一致。
- 前版 0.34.2 由 rc1 文字提到，本文檔不補造內容；該路徑未在本次三分支樹找到。1.0.0 [發行說明](../02_CabinetBuilder/releases/1.0.0/RELEASE_NOTES.md)、[Release](https://github.com/bossmbl-glitch/IngeTrazo-Extensions/releases/tag/toolbox-v1.0.0)、[驗證](https://github.com/bossmbl-glitch/IngeTrazo-Extensions/blob/d471df4e4c52b7fe91d65f81f2daff305c7cf335/02_CabinetBuilder/releases/1.0.0/package/VALIDATION.md)。

## 後續每版統一格式
- 版本：
- 發行類型（測試／正式／BUG 修正）：
- 日期：
- 新增功能：
- 功能調整：
- BUG 修正：
- 已知問題：
- 測試及驗收狀態（環境／證據／未執行）：
- Git SHA、安裝包／回復：
