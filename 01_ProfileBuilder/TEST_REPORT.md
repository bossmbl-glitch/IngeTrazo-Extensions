# 快速輪廓生成器 v2.2.5｜develop 同步驗證（2026-12-17）

- PB-01-T01 通過。以 git diff 比對 main `10aff3805502536c0b22f03e0793ac2f3b5a006b`，套件 134 個追蹤檔及 releases 全部一致。正式 ZIP 通過 sha256sum -c SHA256SUMS.txt。
- PB-01-T02 共 41 支，40 通過、0 失敗、1 略過。Linux／Python 3.12、PySide6-Essentials 6.12.1、NumPy 2.5.5、離屏 Qt，使用 IngeTrazo 0.6.0 核心 e61132a7f8a098ca77fb6b0e7cac488c1bd410cb。
- PYTHONPATH 加入宿主根目錄及本庫 plugins，設定 QT_QPA_PLATFORM=offscreen，在套件目錄逐一執行 python test_*.py。test_v17.py 需缺少的歷史 v1.6 ZIP，未執行。首次環境尚未解壓完整，13 支無法匯入模組，以上為解壓完成後全套重跑結果。
- PB-01-T03、T04 未執行。尚待 Windows x64 實機與使用者模型驗收，本次未重新發布。

# 快速輪廓生成器 v2.2.4｜測試報告

## 自動化結果

34 支測試腳本通過、1 支略過、0 支失敗。略過的 test_v17.py 需要未提供的歷史 v1.6 ZIP。

環境：Linux / Python 3.12 / PySide6 6.12.0 / 離屏 Qt；IngeTrazo 0.6.0 核心 commit e61132a7f8a098ca77fb6b0e7cac488c1bd410cb。

- 實際 Qt 與 Scene/Mesh/Group/History 驗證按＋無命名／寫檔、尺寸、取消／另存、圖庫／匯出／同步隔離、重開面板吸取、線板／戳記／編輯及 Undo/Redo。
- 既有 18 組單一面原生推拉、96 組牆框、水平踢腳、圖庫卡片與 float32 密集剖面測試通過。
- AST 比對掃掠、三角化、邊線分類、float32 比對鍵與 v2.2.3 核心一致。
- 正式包與驗收測試包比較：僅版本字串與文件不同。ZIP 完整性、語法及正式包整合測試通過。

## 使用者驗收

使用者回覆「可以」確認測試版可用，隨後確認整理正式版並指示同步 GitHub main。此為使用者驗收紀錄，不表示代理已在 Windows 桌面操作或完成全部 IGZ／大型專案測試。

詳細腳本結果見 [隨版驗證紀錄](../plugins/ingetrazo_profile_builder_v0_1/驗證結果_v2.2.4_Test1.txt)。
