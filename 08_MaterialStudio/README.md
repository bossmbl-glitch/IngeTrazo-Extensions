# 材質工作室

- 管理 ID：`MAT-01`；類別：材質／UV
- develop 原始碼可確認版本：**0.5.1**（2026-12-17 盤點）
- 已可確認正式發布／獨立 Release：待確認
- 狀態：來源版本／0.5.11 有歷史實測；0.6.0 待驗。實機安裝版本不能從 Git 推定。
- 功能摘要：材質色彩及貼圖、批量選取上色、油漆桶 B、Alt 滴管、貼圖 90°／180°，保留未選取同名材質面。

## 實際程式與相依來源
- `plugins/it_material_studio/`
- 入口：[入口原始碼](../plugins/it_material_studio/__init__.py)。

## 安裝與操作
Windows 先儲存模型、關閉 IngeTrazo，備份原外掛（及適用的資料庫／設定／橋接資料）至 plugins 外。使用目標版本既有安裝包，保持入口及同相對位置資產，放入 `%APPDATA%\IngeTrazo\plugins\`；重啟確認版本及選單。不要把管理目錄或歷史副本當成新外掛，也不因此更新宿主或外掛。；[原操作說明](../plugins/it_material_studio/README.md)。

選面／群組→面板套用或油漆桶；Alt 滴管，B 恢復；多選貼圖旋轉；Ctrl+Z。

## 管理文件
- [功能規格](SPEC.md) · [版本紀錄](CHANGELOG.md) · [已知問題](KNOWN_ISSUES.md) · [測試規格](TESTS.md)
- 來源：[入口原始碼](../plugins/it_material_studio/__init__.py)；[原操作說明](../plugins/it_material_studio/README.md)；[歷史原始碼盤點](../INSTALLED_PLUGINS_AUDIT.md)（2026-11-12，非當前驗收）。
- 最先確認版本差異，未指定需求保持討論模式。詳細安裝包／驗證狀態待核對者不可推定正式。
