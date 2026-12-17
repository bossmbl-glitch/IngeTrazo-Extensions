# 萊姆整合工具箱

- 管理 ID：`INT-01`；類別：綜合建模
- develop 原始碼可確認版本：**0.19.0**（2026-12-17 盤點）
- 已可確認正式發布／獨立 Release：1.0.0（發行分支封存）
- 狀態：已發布 1.0.0；develop/main 入口仍 0.19.0；部分子功能實驗性。實機安裝版本不能從 Git 推定。
- 功能摘要：17 個既有子功能分區，包含參數櫃體、FFD、Lathe、地板、門組、百葉、定位、上色、配件。1.0.0 發行包另含窗型、統一庫、面板放置、批次櫃體與 40 項操作優化。

## 實際程式與相依來源
- `plugins/lime_integrated_tools_ingetrazo.py`
- `plugins/lime_integrated_assets/`
- 入口：[入口原始碼](../plugins/lime_integrated_tools_ingetrazo.py)。
- 1.0.0 封存實際入口：[發行分支固定提交](https://github.com/bossmbl-glitch/IngeTrazo-Extensions/blob/d471df4e4c52b7fe91d65f81f2daff305c7cf335/02_CabinetBuilder/releases/1.0.0/package/lime_integrated_tools_ingetrazo.py)、同層 lime_integrated_assets；[Release](https://github.com/bossmbl-glitch/IngeTrazo-Extensions/releases/tag/toolbox-v1.0.0)。入口 plugins/ 在三分支均是 0.19.0。

## 安裝與操作
Windows 先儲存模型、關閉 IngeTrazo，備份原外掛（及適用的資料庫／設定／橋接資料）至 plugins 外。使用目標版本既有安裝包，保持入口及同相對位置資產，放入 `%APPDATA%\IngeTrazo\plugins\`；重啟確認版本及選單。不要把管理目錄或歷史副本當成新外掛，也不因此更新宿主或外掛。 1.0.0 必須以既有封存發行包為來源；不可用舊 plugins 入口替換。。

使用工具箱對應工具；1.0.0 選櫃體進入單／多櫃修改，僅修改指定欄位；資料庫收錄與選用須保留引用。

## 管理文件
- [功能規格](SPEC.md) · [版本紀錄](CHANGELOG.md) · [已知問題](KNOWN_ISSUES.md) · [測試規格](TESTS.md) · [子功能索引](FEATURE_INDEX.md)
- 來源：[入口原始碼](../plugins/lime_integrated_tools_ingetrazo.py)；[歷史原始碼盤點](../INSTALLED_PLUGINS_AUDIT.md)（2026-11-12，非當前驗收）。
- 最先確認版本差異，未指定需求保持討論模式。詳細安裝包／驗證狀態待核對者不可推定正式。
