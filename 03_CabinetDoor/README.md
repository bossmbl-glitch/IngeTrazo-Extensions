# 櫃門片樣式工具

- 管理 ID：`DOOR-01`；類別：門片／參數模型
- develop 原始碼可確認版本：**1.25.1**（2026-12-17 盤點）
- 已可確認正式發布／獨立 Release：待確認
- 狀態：原始碼已備份／歷史工具，獨立使用狀態待確認。實機安裝版本不能從 Git 推定。
- 功能摘要：058、鄉村、玻璃格子、門框、口框、線板框、門檻、取手、層板、燈條、吊衣桿、空櫃及百葉；四／六點縮放。

## 實際程式與相依來源
- `plugins/one_degree_cabinet_door.py`
- `plugins/櫃門片樣式工具_IngeTrazo套件/`
- 入口：[入口原始碼](../plugins/one_degree_cabinet_door.py)。

## 安裝與操作
Windows 先儲存模型、關閉 IngeTrazo，備份原外掛（及適用的資料庫／設定／橋接資料）至 plugins 外。使用目標版本既有安裝包，保持入口及同相對位置資產，放入 `%APPDATA%\IngeTrazo\plugins\`；重啟確認版本及選單。不要把管理目錄或歷史副本當成新外掛，也不因此更新宿主或外掛。；[原操作說明](../plugins/櫃門片樣式工具_IngeTrazo套件/使用說明.txt)。

工具列門片圖示：無選取新建、選取既有編輯；預覽後雙擊放置；四向箭頭調尺寸，Esc 取消。

## 管理文件
- [功能規格](SPEC.md) · [版本紀錄](CHANGELOG.md) · [已知問題](KNOWN_ISSUES.md) · [測試規格](TESTS.md)
- 來源：[入口原始碼](../plugins/one_degree_cabinet_door.py)；[原操作說明](../plugins/櫃門片樣式工具_IngeTrazo套件/使用說明.txt)；[歷史原始碼盤點](../INSTALLED_PLUGINS_AUDIT.md)（2026-11-12，非當前驗收）。
- 最先確認版本差異，未指定需求保持討論模式。詳細安裝包／驗證狀態待核對者不可推定正式。
