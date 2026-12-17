# 快速輪廓生成器

- 管理 ID：`PB-01`；類別：建模／掃掠
- develop 原始碼可確認版本：**2.2.5**（2026-12-17 盤點）
- 已可確認正式發布／獨立 Release：2.2.5
- 狀態：正式版已發布；develop 已同步 main 的套件與發行檔。實機安裝版本不能從 Git 推定。
- 功能摘要：滑鼠繪製、沿路徑／面外框、踢腳、固定牆面線板、剖面圖庫、暫存剖面、連續蓋印；2.2.5 另有直接路徑編輯、倒／圓角、鎖點、整框尺寸和複製。

## 實際程式與相依來源
- `plugins/ingetrazo_profile_builder_v0_1/`
- 入口：[入口原始碼](../plugins/ingetrazo_profile_builder_v0_1/__init__.py)。
- main 2.2.5：[入口](https://github.com/bossmbl-glitch/IngeTrazo-Extensions/blob/10aff3805502536c0b22f03e0793ac2f3b5a006b/plugins/ingetrazo_profile_builder_v0_1/__init__.py)、[Release](https://github.com/bossmbl-glitch/IngeTrazo-Extensions/releases/tag/profile-builder-v2.2.5)。

## 安裝與操作
[正式版安裝說明](releases/v2.2.5/README.md) · [更新與操作範例](releases/v2.2.5/RELEASE_NOTES.md)

Windows 先儲存模型、關閉 IngeTrazo，備份原外掛（及適用的資料庫／設定／橋接資料）至 plugins 外。使用目標版本既有安裝包，保持入口及同相對位置資產，放入 `%APPDATA%\IngeTrazo\plugins\`；重啟確認版本及選單。不要把管理目錄或歷史副本當成新外掛，也不因此更新宿主或外掛。[原操作說明](../plugins/ingetrazo_profile_builder_v0_1/README_zh_TW.txt)。

選單面→＋立即載入；沿路徑或滑鼠生成；需要保留才另存圖庫；2.2.5 選線板→編輯路徑→完成。

## 管理文件
- [功能規格](SPEC.md) · [版本紀錄](CHANGELOG.md) · [已知問題](KNOWN_ISSUES.md) · [測試規格](TESTS.md) · [歷史測試報告](TEST_REPORT.md) · [來源對照](SOURCE_REFERENCE.md)
- 來源：[入口原始碼](../plugins/ingetrazo_profile_builder_v0_1/__init__.py)；[原操作說明](../plugins/ingetrazo_profile_builder_v0_1/README_zh_TW.txt)；[歷史原始碼盤點](../INSTALLED_PLUGINS_AUDIT.md)（2026-11-12，非當前驗收）。
- 最先確認版本差異，未指定需求保持討論模式。詳細安裝包／驗證狀態待核對者不可推定正式。
