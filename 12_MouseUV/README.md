# 滑鼠 UV 工具

- 管理 ID：`UV-01`；類別：貼圖／UV
- develop 原始碼可確認版本：**0.3.0**（2026-12-17 盤點）
- 已可確認正式發布／獨立 Release：待確認
- 狀態：0.5.11 歷史驗證；0.6.0 待確認。實機安裝版本不能從 Git 推定。
- 功能摘要：平面/盒狀/圓柱/球面/四邊面/視角 UV 投影，貼圖釘拖移旋轉縮放剪切、鏡射；進階 UV 快照及 OBJ 往返。

## 實際程式與相依來源
- `plugins/it_mouse_uv/`
- 入口：[入口原始碼](../plugins/it_mouse_uv/__init__.py)。

## 安裝與操作
Windows 先儲存模型、關閉 IngeTrazo，備份原外掛（及適用的資料庫／設定／橋接資料）至 plugins 外。使用目標版本既有安裝包，保持入口及同相對位置資產，放入 `%APPDATA%\IngeTrazo\plugins\`；重啟確認版本及選單。不要把管理目錄或歷史副本當成新外掛，也不因此更新宿主或外掛。；[原操作說明](../plugins/it_mouse_uv/使用說明.txt)。

選 UV 工具→點面/群組→右鍵投影；紅綠藍釘拖曳→Enter 或右鍵套用；Esc 取消。

## 管理文件
- [功能規格](SPEC.md) · [版本紀錄](CHANGELOG.md) · [已知問題](KNOWN_ISSUES.md) · [測試規格](TESTS.md)
- 來源：[入口原始碼](../plugins/it_mouse_uv/__init__.py)；[原操作說明](../plugins/it_mouse_uv/使用說明.txt)；[歷史原始碼盤點](../INSTALLED_PLUGINS_AUDIT.md)（2026-11-12，非當前驗收）。
- 最先確認版本差異，未指定需求保持討論模式。詳細安裝包／驗證狀態待核對者不可推定正式。
