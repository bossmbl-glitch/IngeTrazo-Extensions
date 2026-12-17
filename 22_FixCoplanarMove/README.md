# 共平面移動補丁

- 管理 ID：`FIX-01`；類別：宿主補丁
- develop 原始碼可確認版本：**0.1.0**（2026-12-17 盤點）
- 已可確認正式發布／獨立 Release：待確認
- 狀態：宿主試用補丁／待驗。實機安裝版本不能從 Git 推定。
- 功能摘要：IngeTrazo 0.6.0 共平面獨立平面移到面上之宿主移動修正；運行時補丁。

## 實際程式與相依來源
- `plugins/BUG_FIX_Lime_Coplanar_Move/`
- 入口：[入口原始碼](../plugins/BUG_FIX_Lime_Coplanar_Move/__init__.py)。

## 安裝與操作
Windows 先儲存模型、關閉 IngeTrazo，備份原外掛（及適用的資料庫／設定／橋接資料）至 plugins 外。使用目標版本既有安裝包，保持入口及同相對位置資產，放入 `%APPDATA%\IngeTrazo\plugins\`；重啟確認版本及選單。不要把管理目錄或歷史副本當成新外掛，也不因此更新宿主或外掛。 宿主補丁只能在隔離環境確認版本及回復方式後載入。。

備份後載入，按原生移動工具重現；用副本驗，移除／重啟回復。

## 管理文件
- [功能規格](SPEC.md) · [版本紀錄](CHANGELOG.md) · [已知問題](KNOWN_ISSUES.md) · [測試規格](TESTS.md)
- 來源：[入口原始碼](../plugins/BUG_FIX_Lime_Coplanar_Move/__init__.py)；[歷史原始碼盤點](../INSTALLED_PLUGINS_AUDIT.md)（2026-11-12，非當前驗收）。
- 最先確認版本差異，未指定需求保持討論模式。詳細安裝包／驗證狀態待核對者不可推定正式。
