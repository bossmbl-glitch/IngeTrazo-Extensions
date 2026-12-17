# 固定邊框縮放

- 管理 ID：`FRAME-01`；類別：幾何／縮放柔化
- develop 原始碼可確認版本：**0.6.1**（2026-12-17 盤點）
- 已可確認正式發布／獨立 Release：待確認
- 狀態：來源有驗證；0.6.0／發行待確認。實機安裝版本不能從 Git 推定。
- 功能摘要：固定兩端、直段伸縮；右鍵柔化／平滑，角度、共平面與 GPU 平滑法線；存檔保留。

## 實際程式與相依來源
- `plugins/it_frame_scale/`
- 入口：[入口原始碼](../plugins/it_frame_scale/__init__.py)。

## 安裝與操作
Windows 先儲存模型、關閉 IngeTrazo，備份原外掛（及適用的資料庫／設定／橋接資料）至 plugins 外。使用目標版本既有安裝包，保持入口及同相對位置資產，放入 `%APPDATA%\IngeTrazo\plugins\`；重啟確認版本及選單。不要把管理目錄或歷史副本當成新外掛，也不因此更新宿主或外掛。；[原操作說明](../plugins/it_frame_scale/使用說明.txt)。

選固定邊框縮放→拖六個面中心控制點；右鍵柔化面板；Esc、Undo。

## 管理文件
- [功能規格](SPEC.md) · [版本紀錄](CHANGELOG.md) · [已知問題](KNOWN_ISSUES.md) · [測試規格](TESTS.md)
- 來源：[入口原始碼](../plugins/it_frame_scale/__init__.py)；[原操作說明](../plugins/it_frame_scale/使用說明.txt)；[歷史原始碼盤點](../INSTALLED_PLUGINS_AUDIT.md)（2026-11-12，非當前驗收）。
- 最先確認版本差異，未指定需求保持討論模式。詳細安裝包／驗證狀態待核對者不可推定正式。
