# D5 LiveSync

- 管理 ID：`D5-01`；類別：渲染同步
- develop 原始碼可確認版本：**0.9.12**（2026-12-17 盤點）
- 已可確認正式發布／獨立 Release：0.9.12
- 狀態：正式已發布；首次移轉實機待驗。實機安裝版本不能從 Git 推定。
- 功能摘要：IngeTrazo→背景 Blender→官方 D5 Sync；局部／完整同步、圖層正常／hold／排除、具名材質關聯、橋接備份／還原／移機、D5A＋原 SKP 舊案材質移轉、同步診斷。

## 實際程式與相依來源
- `plugins/ingetrazo_d5_livesync/`
- `plugins/livesync-validation.json`
- `plugins/LiveSync驗證與效能.txt`
- `plugins/移機安裝說明.txt`
- 入口：[入口原始碼](../plugins/ingetrazo_d5_livesync/__init__.py)。

## 安裝與操作
Windows 先儲存模型、關閉 IngeTrazo，備份原外掛（及適用的資料庫／設定／橋接資料）至 plugins 外。使用目標版本既有安裝包，保持入口及同相對位置資產，放入 `%APPDATA%\IngeTrazo\plugins\`；重啟確認版本及選單。不要把管理目錄或歷史副本當成新外掛，也不因此更新宿主或外掛。 須先停同步及備份完整 IGZ/橋接/D5 專案；需外部 Blender 及官方 D5 Sync。；[原操作說明](releases/0.9.12/RELEASE_NOTES.md)。

備份 IGZ/橋接/D5；日常連線與暫停／繼續／重新整理；舊案先用 D5 副本，依序選 D5A、原 SKP，只有顯式移轉讀 D5A。

## 管理文件
- [功能規格](SPEC.md) · [版本紀錄](CHANGELOG.md) · [已知問題](KNOWN_ISSUES.md) · [測試規格](TESTS.md)
- 來源：[入口原始碼](../plugins/ingetrazo_d5_livesync/__init__.py)；[原操作說明](releases/0.9.12/RELEASE_NOTES.md)；[歷史原始碼盤點](../INSTALLED_PLUGINS_AUDIT.md)（2026-11-12，非當前驗收）。
- 最先確認版本差異，未指定需求保持討論模式。詳細安裝包／驗證狀態待核對者不可推定正式。
