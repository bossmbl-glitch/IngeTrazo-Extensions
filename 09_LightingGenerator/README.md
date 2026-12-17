# 燈光生成器

- 管理 ID：`LIGHT-01`；類別：模型資產／燈具
- develop 原始碼可確認版本：**1.0.2**（2026-12-17 盤點）
- 已可確認正式發布／獨立 Release：待確認
- 狀態：有歷史 0.5.11/0.6.0 測試；使用者正式驗收待確認。實機安裝版本不能從 Git 推定。
- 功能摘要：21 款 IGZ，搜尋、單顆／排列、安裝錨點、標高／旋轉、連續放置、更新選取舊燈具。

## 實際程式與相依來源
- `plugins/it_lighting_generator/`
- 入口：[入口原始碼](../plugins/it_lighting_generator/__init__.py)。

## 安裝與操作
Windows 先儲存模型、關閉 IngeTrazo，備份原外掛（及適用的資料庫／設定／橋接資料）至 plugins 外。使用目標版本既有安裝包，保持入口及同相對位置資產，放入 `%APPDATA%\IngeTrazo\plugins\`；重啟確認版本及選單。不要把管理目錄或歷史副本當成新外掛，也不因此更新宿主或外掛。；[原操作說明](../plugins/it_lighting_generator/使用說明.txt)。

選型號→輸入排列和標高→開始放置→點選；Esc；更新舊燈具會重建內部，先備份手動修改。

## 管理文件
- [功能規格](SPEC.md) · [版本紀錄](CHANGELOG.md) · [已知問題](KNOWN_ISSUES.md) · [測試規格](TESTS.md)
- 來源：[入口原始碼](../plugins/it_lighting_generator/__init__.py)；[原操作說明](../plugins/it_lighting_generator/使用說明.txt)；[歷史原始碼盤點](../INSTALLED_PLUGINS_AUDIT.md)（2026-11-12，非當前驗收）。
- 最先確認版本差異，未指定需求保持討論模式。詳細安裝包／驗證狀態待核對者不可推定正式。
