# 整合工具箱｜子功能總索引

目前主程式仍為 `plugins/lime_integrated_tools_ingetrazo.py`，資產仍為 `plugins/lime_integrated_assets/`。
**FFD、參數櫃體等子資料夾只用來獨立管理規格、Bug、測試，不代表已把 Python 程式拆成多份。**

| 子資料夾 | 目前程式內註冊 ID | 功能 |
|---|---|---|
| `features/01_FFD` | `ffd;ffd_snap` | FFD 自由變形 |
| `features/02_CabinetBuilder` | `cabinet;cabinet_edit` | 參數櫃體 |
| `features/03_Lathe` | `lathe` | Lathe 旋轉成形 |
| `features/04_FloorGenerator` | `floor` | 產生輪廓地板 |
| `features/05_CenterAlign` | `center_object;center_face` | 置中對齊 |
| `features/06_ResizeHeight` | `resize` | 調整尺寸與高度 |
| `features/07_CADHeight` | `cad_height` | CAD 圖層長高度 |
| `features/08_MaterialPaint` | `paint` | 群組上色 |
| `features/09_Clearance` | `clearance` | 物件離地高度 |
| `features/10_GlassDoor` | `glass_new;glass_edit` | 玻璃門 |
| `features/11_Louvers` | `louver_new;louver_edit` | 百葉窗 |
| `features/12_DecorativeDoor` | `decorative_new;decorative_edit` | 造型門片 |
| `features/13_AccessoryLibrary` | `profile_library` | 配件資料庫 |
| `features/14_BatchExport` | `export` | 元件批次匯出 |
| `features/15_CompositeCabinet` | `cabinet_composite` | 組合櫃 |
| `features/16_LegacyHandles` | `legacy_handles` | 舊版把手相容 |
| `features/17_Dashboard` | `home` | 整合工具箱主介面 |


## 2026-12-17 版本、試驗與測試
上方 17 分區為 0.19.0 的管理索引（不等同獨立安裝套件，也不等同工具列按鈕數）；各分區 README、KNOWN_ISSUES 及 TESTS.md 已連結母套件 SPEC/CHANGELOG。功能在來源存在不代表全數正式驗收。既有試驗工具包括 FFD、吸附、CAD 長高度、輪廓地板、組合櫃、批次匯出，舊把手為歷史相容區（以 [1.0.0 Release](https://github.com/bossmbl-glitch/IngeTrazo-Extensions/releases/tag/toolbox-v1.0.0) 說明與原索引核對）。

**1.0.0 封存包新增/擴充功能（不另算套件；不確認 develop 有）：**
- 門組、窗型／窗組：封存 `lime_integrated_assets/door_system.py`、`windows.py`、`window_ui.py`；測門框/扇寬、離牆/高度、尺寸與保持定位。
- 開關／插座面板、統一配件：封存 `electrical_panels.py`、`unified_library.py`；測中心高度（預設 120 cm）、正負離牆、連續放置、Backspace 復原、模型/範本引用。
- 批次櫃體、操作與診斷：封存 `cabinet_editor.py`、`handle_sharing.py`、`toolbox_usability.py`、`cabinet_diagnostics.py`；測只變指定欄、按項排除、相同設定不重建、診斷與交易復原。
- 來源位置：[發行封存包樹](https://github.com/bossmbl-glitch/IngeTrazo-Extensions/tree/d471df4e4c52b7fe91d65f81f2daff305c7cf335/02_CabinetBuilder/releases/1.0.0/package)；Windows／GPU/顯示縮放/安裝待驗。測試與驗收規格見母套件 [TESTS.md](TESTS.md)；尚未執行。
