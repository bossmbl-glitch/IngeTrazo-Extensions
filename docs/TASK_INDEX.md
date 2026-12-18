# 開發任務索引與雲端接續

新任務只需要簡短需求。依 [AGENTS](../AGENTS.md) 自動整理 [TASK_TEMPLATE](TASK_TEMPLATE.md)，識別套件先查 [EXTENSIONS_INDEX](EXTENSIONS_INDEX.md)。任務狀態：需求討論／待授權／開發中／待驗收／待發行授權／完成／暫停；問題狀態另依 KNOWN_ISSUES。完成或暫停時保留以下交接資料；不能先將未授權的程式變更、安裝包、私人資料推送。若工作尚未同步，記錄保存處及環境限制。

## 任務列表
| 任務編號 | 名稱／目標 | 版本與分支 | 狀態 | 待辦 |
|---|---|---|---|---|
| DOC-20261217-01 | 管理規範標準化（全 23 入口、INT-01 的 17 子功能） | develop，基準 c379adc9 | 文件待使用者確認 | 先確認新規範；之後依版本差異及各套件風險另立任務 |
| PB-01-20261217-02 | 快速輪廓生成器正式版同步 | develop 2.2.4 → 2.2.5 | 完成 | PB-01-002 實機待驗 |

### PB-01-20261217-02｜快速輪廓生成器

- 接續本機 PB-01-20261217-01。使用者同意同步、更新管理文件並提交推送 develop。起點 1d5cb8bfff88ba2adf95962d9299977162f56c98，來源 main 10aff3805502536c0b22f03e0793ac2f3b5a006b。
- 已同步 plugins/ingetrazo_profile_builder_v0_1、01_ProfileBuilder/releases/v2.2.5，保留歷史版本。更新 [管理文件](../01_ProfileBuilder/README.md)、套件及任務索引。成果以 develop 本次同步提交為準，未改 main、其他套件或另行發行。
- [測試報告](../01_ProfileBuilder/TEST_REPORT.md) 記錄來源比對、SHA-256 及 40 支通過、1 支略過。版本差異已解決。下次依 [TESTS](../01_ProfileBuilder/TESTS.md) 執行 T03、T04，未新增實機或使用者驗收結論。

    
### DOC-20261217-01｜專案管理規範建置
- 目標：全專案管理文件；明確授權僅文件，禁止任何程式、版本號、資產、套件目錄、依賴、測試程式、打包或 Release 變更。
- 分支：develop；使用者同意直接提交純文件，不新建分支、不合併 main，不發行。
- 起始 SHA：c379adc9d56be01b126de17be36673756d2c7ad7；main 10aff3805502536c0b22f03e0793ac2f3b5a006b；發行分支 d471df4e4c52b7fe91d65f81f2daff305c7cf335。
- 已完成：完整三分支樹、版本及入口盤點、23 管理目錄及五類文件、17 子功能測試、既有工作流程整合、簡化任務指令、測試及發行規範、跨雲端接續。
- 變更檔案：AGENTS.md、README.md、使用方式_先讀我.md；docs/EXTENSIONS_INDEX.md、DEVELOPMENT_WORKFLOW.md、RELEASE_WORKFLOW.md、RELEASE_CHECKLIST.md、FULL_EXTENSIONS_ORGANIZATION.md、TASK_TEMPLATE.md、TEST_TEMPLATE.md、TASK_INDEX.md；01_ProfileBuilder 至 23_FixNestedPushPull 各自 README/SPEC/CHANGELOG/KNOWN_ISSUES/TESTS；02_IntegratedTools/FEATURE_INDEX.md 及 features 下 17 個 README/TESTS。不改既有 release 文案、程式、安裝包、manifest 或工作流程。
- 測試：本次純文件盤點，未執行原生／功能測試，不新增測試程式。各 TESTS 只建立案例與驗收格式；舊有測試結果標來源，未重新驗證。
- 未完成／限制：未能存取本機 Git 工作樹（Windows 受管理的登入政策），以 GitHub 三分支內容及已知來源為基準；無法讀取未同步本機套件或舊離線 ZIP／完整未上傳歷史。版本或實機狀態缺證據一律待確認。
- 已知問題：PB-01 develop 2.2.4、main 已發布 2.2.5；INT-01 plugins 源 0.19.0 而 1.0.0 封存發行分支，未授權同步；D5-01 0.9.12 首次移轉待實機；IMPORT-01/INSPECT-01 快捷鍵重疊；FRAME-01/SOFT-01 柔化重疊；各套件歷史驗收缺口詳索引及 KNOWN_ISSUES。
- 使用者驗收：管理文件待使用者確認；沒有新增套件驗收/正式發行授權。
- 建議下一步：在 Codex 選擇 develop，直接說目標套件及需求。代理依 AGENTS 整理模板，先核對上列來源分流（尤其 PB-01 與 INT-01）；若需要同步/合併程式另取得授權。本次不動程式。

## 待處理索引（非實作指令）
| 關聯套件 | 待確認／後續事項 | 狀態 |
|---|---|---|
| PB-01 | v2.2.5 基準已同步，Windows 實機、真實吸附及大型專案待驗 | 待確認 |
| INT-01 | 確認 1.0.0 封存來源與 0.19.0 分流如何後續管理；Windows GPU／安裝驗收 | 待確認 |
| D5-01 | 首次 D5A 舊案移轉、重連材質、窗簾／天花維修孔與總耗時 | 待驗收 |
| IMPORT-01 / INSPECT-01 | 兩入口快捷鍵 Ctrl+Alt+I，先實機重現；不得先修改 | 待確認 |
| FRAME-01 / SOFT-01 | 同時載入與 0.6.0 GPU 柔化相容 | 待確認 |
| 其餘 | 各套件 KNOWN_ISSUES、TESTS 所列來源及驗收缺口 | 待確認 |
    
## 後續任務紀錄格式（接續用）
```text
任務編號及名稱：
目標套件／子功能：
任務類型／授權：
開發分支：
起始版本、來源 SHA 和正式版本：
狀態：
已完成事項：
本次修改檔案（限定範圍）：
尚未完成事項：
已執行測試（環境、命令、樣本、結果及證據）：
未執行／略過測試及原因：
已知問題及狀態：
使用者驗收狀態／版本／回覆：
正式發行授權（另行確認）：
最新成果 SHA／分支，是否已同步：
建議下一步：
```
若任務太長，另存 `docs/tasks/<任務編號>.md` 並在此索引連結；只讀關聯紀錄，不重讀全部歷史。


## 全專案互動與授權流程

使用者已批准共用流程。收到問題後先核對現有資料、分析並提出具體方案；針對該方案的「可以」「好」「實作」「改給我」視為實作授權。已批准範圍內直接執行並持續推進，一般技術決定自行處理。關鍵歧義、擴大範圍、破壞性或不可逆操作，以及 AGENTS 第 4 節的 Git/GitHub 寫入，依規定另行詢問並說明原因。每次接手先讀根 AGENTS 與對應最新任務紀錄，保留實際驗證範圍、失敗方案與待辦。

規則提交 `4f33d59b56cb4dacbb5861b9e38faf443bdaa851` 位於 develop。本次範圍為 AGENTS 第 2 節與本索引的規則接續紀錄。
