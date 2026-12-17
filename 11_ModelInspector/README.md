# 模型檢查器

- 管理 ID：`INSPECT-01`；類別：幾何檢查
- develop 原始碼可確認版本：**1.2.0**（2026-12-17 盤點）
- 已可確認正式發布／獨立 Release：待確認
- 狀態：有歷史自動及 0.5.11 原生測試；正式驗收待確認。實機安裝版本不能從 Git 推定。
- 功能摘要：僅檢查選取模型，破洞、缺邊、重複／退化等；勾選後保守修正、重查、報告。

## 實際程式與相依來源
- `plugins/it_model_inspector/`
- 入口：[入口原始碼](../plugins/it_model_inspector/__init__.py)。

## 安裝與操作
Windows 先儲存模型、關閉 IngeTrazo，備份原外掛（及適用的資料庫／設定／橋接資料）至 plugins 外。使用目標版本既有安裝包，保持入口及同相對位置資產，放入 `%APPDATA%\IngeTrazo\plugins\`；重啟確認版本及選單。不要把管理目錄或歷史副本當成新外掛，也不因此更新宿主或外掛。；[原操作說明](../plugins/it_model_inspector/使用說明.txt)。

工具列放大鏡／選單，選取→檢查→核對→勾選修正→重查→可一次復原。

## 管理文件
- [功能規格](SPEC.md) · [版本紀錄](CHANGELOG.md) · [已知問題](KNOWN_ISSUES.md) · [測試規格](TESTS.md)
- 來源：[入口原始碼](../plugins/it_model_inspector/__init__.py)；[原操作說明](../plugins/it_model_inspector/使用說明.txt)；[歷史原始碼盤點](../INSTALLED_PLUGINS_AUDIT.md)（2026-11-12，非當前驗收）。
- 最先確認版本差異，未指定需求保持討論模式。詳細安裝包／驗證狀態待核對者不可推定正式。
