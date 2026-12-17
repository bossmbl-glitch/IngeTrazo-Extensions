# IngeTrazo-Extensions 完整套件索引

盤點日期：2026-12-17（僅 GitHub 靜態／歷史證據，不是執行或安裝驗收）。以 [AGENTS.md](../AGENTS.md) 為入口，務必使用目標套件的管理文件。

## 盤點範圍與計數
檢查 GitHub 的三個既有分支完整未截斷目錄樹（develop 723 項、main 776 項、release/toolbox-v1.0.0 816 項，含目錄/檔案），入口、版本標示／manifest、現有管理文件及使用說明、歷史提交與 5 筆 GitHub Release。2026-11-12 的 [原始碼盤點報告](../INSTALLED_PLUGINS_AUDIT.md)、[分類快照](FULL_EXTENSIONS_ORGANIZATION.md) 及 SOURCE_FILE_MAP.csv 為歷史證據，不再以 7 個工具或工具列顯示數作總計。
    
基準：`develop` c379adc9d56be01b126de17be36673756d2c7ad7、`main` 10aff3805502536c0b22f03e0793ac2f3b5a006b、`release/toolbox-v1.0.0` d471df4e4c52b7fe91d65f81f2daff305c7cf335。main 預設分支；三者均保留。

**總計 23 個可辨識套件入口：21 一般外掛（包含整合工具箱）＋2 宿主試用補丁。** 整合工具箱有 17 已登記功能分區（另有 1.0.0 封存版擴充功能），不另算獨立套件。既有歷史安裝包、素材、程式副本、發布封存 & 測試均不重複計數。獨立櫃門片與整合櫃體雖功能重疊，仍為不同入口。

## 快速定位（名稱/ID、程式、版本、類型）
「來源」是 develop 入口版本；「正式」僅指本次可查的既有正式發布證據，**非本次實機驗收**。待確認不等於沒有版本或不存在；未標明是否為正式的來源不得當作穩定版。管理目錄每個有 README、SPEC、CHANGELOG、KNOWN_ISSUES、TESTS；點名稱進入。
    
| ID／中文名稱 | 英文識別／程式入口（相對根目錄） | develop 來源 | 已確認正式發布 | 類別與開發狀態 |
|---|---|---|---|---|
| PB-01 [快速輪廓生成器](../01_ProfileBuilder/README.md) | `plugins/ingetrazo_profile_builder_v0_1/__init__.py` | 2.2.4 | 2.2.5 | 建模／掃掠；正式版已發布；develop 較舊 |
| INT-01 [萊姆整合工具箱](../02_IntegratedTools/README.md) | `plugins/lime_integrated_tools_ingetrazo.py` | 0.19.0 | 1.0.0（發行分支封存） | 綜合建模；已發布 1.0.0；develop/main 入口仍 0.19.0；部分子功能實驗性 |
| DOOR-01 [櫃門片樣式工具](../03_CabinetDoor/README.md) | `plugins/one_degree_cabinet_door.py` | 1.25.1 | 待確認 | 門片／參數模型；原始碼已備份／歷史工具，獨立使用狀態待確認 |
| D5-01 [D5 LiveSync](../04_D5LiveSync/README.md) | `plugins/ingetrazo_d5_livesync/__init__.py` | 0.9.12 | 0.9.12 | 渲染同步；正式已發布；首次移轉實機待驗 |
| VENT-01 [兩點出風口與燈條](../05_VentAndLight/README.md) | `plugins/lime_two_point_vent.py` | 0.2.0 | 待確認 | 建模／出風口燈條；試用版／實機待驗 |
| ROT-01 [方向鍵旋轉工具](../06_Rotation/README.md) | `plugins/lime_directional_mirror.py` | 0.3.1 | 待確認 | 旋轉／定位；原始碼存檔；驗收／發布待確認 |
| FRAME-01 [固定邊框縮放](../07_FrameScale/README.md) | `plugins/it_frame_scale/__init__.py` | 0.6.1 | 待確認 | 幾何／縮放柔化；來源有驗證；0.6.0／發行待確認 |
| MAT-01 [材質工作室](../08_MaterialStudio/README.md) | `plugins/it_material_studio/__init__.py` | 0.5.1 | 待確認 | 材質／UV；來源版本／0.5.11 有歷史實測；0.6.0 待驗 |
| LIGHT-01 [燈光生成器](../09_LightingGenerator/README.md) | `plugins/it_lighting_generator/__init__.py` | 1.0.2 | 待確認 | 模型資產／燈具；有歷史 0.5.11/0.6.0 測試；使用者正式驗收待確認 |
| IMPORT-01 [模型匯入](../10_ModelImport/README.md) | `plugins/it_model_import/__init__.py` | 0.5.1 | 待確認 | 檔案匯入；明確測試版；MAX 實驗性 |
| INSPECT-01 [模型檢查器](../11_ModelInspector/README.md) | `plugins/it_model_inspector/__init__.py` | 1.2.0 | 待確認 | 幾何檢查；有歷史自動及 0.5.11 原生測試；正式驗收待確認 |
| UV-01 [滑鼠 UV 工具](../12_MouseUV/README.md) | `plugins/it_mouse_uv/__init__.py` | 0.3.0 | 待確認 | 貼圖／UV；0.5.11 歷史驗證；0.6.0 待確認 |
| BEVEL-01 [倒角工具](../13_Bevel/README.md) | `plugins/ingetrazo_bevel/__init__.py` | 1.0.2 | 待確認 | 幾何／倒角；來源存在；發行／驗收待確認 |
| FLAT-01 [平面壓平](../14_FlattenPlan/README.md) | `plugins/it_flatten_plan/__init__.py` | 1.0.0 | 待確認 | CAD／幾何；來源存在；發行／驗收待確認 |
| FACE-01 [補面工具](../15_FaceFill/README.md) | `plugins/lime_fill_faces.py` | 0.1.1 | 待確認 | 幾何／補面；來源存在；發行／驗收待確認 |
| CLEAN-01 [共平面清理](../16_CleanCoplanar/README.md) | `plugins/lime_clean_coplanar.py` | 1.0.2 | 待確認 | 幾何／共平面清理；來源存在；發行／驗收待確認 |
| ISO-01 [ALT+Q 快速隔離](../17_QuickIsolate/README.md) | `plugins/lime_altq_isolate.py` | 1.0.0 | 待確認 | 顯示／隔離；來源存在；發行／驗收待確認 |
| LAYERS-01 [圖層管理](../18_LayerTools/README.md) | `plugins/lime_layer_tools.py` | 0.1.0 | 待確認 | 圖層／分類；來源存在；發行／驗收待確認 |
| LAYERBG-01 [圖層背景色](../19_LayerBackground/README.md) | `plugins/lime_layer_background.py` | 0.1.0 | 待確認 | 圖層／介面；來源存在；發行／驗收待確認 |
| SPLIT-01 [剪刀分割群組](../20_ScissorsSplit/README.md) | `plugins/lime_scissors_split.py` | 1.2.0 | 待確認 | 幾何／群組切割；來源存在；發行／驗收待確認 |
| SOFT-01 [柔化邊線](../21_SoftenEdges/README.md) | `plugins/soften_edges.py` | 1.0.0 | 待確認 | 幾何顯示／柔化；來源存在；0.5.11 標示／0.6.0 待確認 |
| FIX-01 [共平面移動補丁](../22_FixCoplanarMove/README.md) | `plugins/BUG_FIX_Lime_Coplanar_Move/__init__.py` | 0.1.0 | 待確認 | 宿主補丁；宿主試用補丁／待驗 |
| FIX-02 [巢狀群組推拉顯示補丁](../23_FixNestedPushPull/README.md) | `plugins/BUG_FIX_Lime_Nested_PushPull/__init__.py` | 0.1.0 | 待確認 | 宿主補丁；宿主試用補丁／待驗 |

## 核對功能及已知問題
| ID | 已確認主要功能／版本界線 | 問題及待驗 |
|---|---|---|
| PB-01 | 滑鼠繪製、沿路徑／面外框、踢腳、固定牆面線板、剖面圖庫、暫存剖面、連續蓋印；2.2.5 另有直接路徑編輯、倒／圓角、鎖點、整框尺寸和複製。 | develop 2.2.4 與 main 2.2.5 不一致；2.2.5 Windows、真實吸附及大型專案待驗。 [詳細](../01_ProfileBuilder/KNOWN_ISSUES.md) |
| INT-01 | 17 個既有子功能分區，包含參數櫃體、FFD、Lathe、地板、門組、百葉、定位、上色、配件。1.0.0 發行包另含窗型、統一庫、面板放置、批次櫃體與 40 項操作優化。 | 1.0.0 封存於 release/toolbox-v1.0.0；Windows GPU、顯示縮放及 PowerShell 安裝待驗，勿誤用 plugins/ 舊版。 [詳細](../02_IntegratedTools/KNOWN_ISSUES.md) |
| DOOR-01 | 058、鄉村、玻璃格子、門框、口框、線板框、門檻、取手、層板、燈條、吊衣桿、空櫃及百葉；四／六點縮放。 | 0.5.11 核心／離線 Qt 有歷史驗證；0.6.0 原生視窗與整合工具箱並行狀態待確認，備份副本不可當第二套。 [詳細](../03_CabinetDoor/KNOWN_ISSUES.md) |
| D5-01 | IngeTrazo→背景 Blender→官方 D5 Sync；局部／完整同步、圖層正常／hold／排除、具名材質關聯、橋接備份／還原／移機、D5A＋原 SKP 舊案材質移轉、同步診斷。 | 0.9.12 首次移轉、重連後 D5 調材質繼承、維修孔及實際總時間待 Windows/D5 實機核對。 [詳細](../04_D5LiveSync/KNOWN_ISSUES.md) |
| VENT-01 | 兩點定義長度放置出風口或燈條，兩個入口；燈條從資產 JSON 載入。 | 不同方向及短長度、材質/模型版本的實機驗收待確認。 [詳細](../05_VentAndLight/KNOWN_ISSUES.md) |
| ROT-01 | 旋轉工具方向鍵：↑ Z 正、↓ Z 負、→ X 正、← Y 正；顯示 XYZ；非鏡射。 | 原盤點未標版本；入口 docstring 已確認 0.3.1；實機按鍵與原快捷鍵相容待核對。 [詳細](../06_Rotation/KNOWN_ISSUES.md) |
| FRAME-01 | 固定兩端、直段伸縮；右鍵柔化／平滑，角度、共平面與 GPU 平滑法線；存檔保留。 | 與獨立 SoftenEdges 有重疊，0.6.0 共存待驗；不支援完整碰撞／自交檢查。 [詳細](../07_FrameScale/KNOWN_ISSUES.md) |
| MAT-01 | 材質色彩及貼圖、批量選取上色、油漆桶 B、Alt 滴管、貼圖 90°／180°，保留未選取同名材質面。 | 0.6.0、與原生快捷鍵及 MouseUV 共存待驗；歷史說明 v0.5.0，不等於目前 0.5.1。 [詳細](../08_MaterialStudio/KNOWN_ISSUES.md) |
| LIGHT-01 | 21 款 IGZ，搜尋、單顆／排列、安裝錨點、標高／旋轉、連續放置、更新選取舊燈具。 | 舊燈具更新會覆蓋已手改的內部材質／幾何；非渲染光源。 [詳細](../09_LightingGenerator/KNOWN_ISSUES.md) |
| IMPORT-01 | SKP/MAX/DWG/DXF 拖放及批次匯入、進度／失敗紀錄；CAD 每檔外群組；SKP 解析舊格式、矩陣修正；MAX Blender→GLB。 | Ctrl+Alt+I 和 Inspector 衝突；大檔建立階段不能即時取消；MAX 不保證物件樹／特殊材質，1GB 以上未驗。 [詳細](../10_ModelImport/KNOWN_ISSUES.md) |
| INSPECT-01 | 僅檢查選取模型，破洞、缺邊、重複／退化等；勾選後保守修正、重查、報告。 | Ctrl+Alt+I 與 Import 衝突；不能猜測刻意開口、完整實體交疊或材質問題；3000 筆結果上限。 [詳細](../11_ModelInspector/KNOWN_ISSUES.md) |
| UV-01 | 平面/盒狀/圓柱/球面/四邊面/視角 UV 投影，貼圖釘拖移旋轉縮放剪切、鏡射；進階 UV 快照及 OBJ 往返。 | Windows 0.6.0 實機、切換工具提交語意及與獨立材質工具相容待驗。 [詳細](../12_MouseUV/KNOWN_ISSUES.md) |
| BEVEL-01 | 獨立 polygon mesh bevel；入口與 extension.json 均標示 1.0.2。 | 複雜、非流形網格、過大倒角與 Undo/Redo 尚待實機確認。 [詳細](../13_Bevel/KNOWN_ISSUES.md) |
| FLAT-01 | 一鍵壓平選取模型至世界 Z=0。 | 群組變換、材質、平面退化與原資料還原待確認。 [詳細](../14_FlattenPlan/KNOWN_ISSUES.md) |
| FACE-01 | 選封閉輪廓線或只含輪廓線群組補面；含內環；檢查非共面/分岔/自交/重疊。 | 不接受分岔、自交／相接輪廓、非共面、鎖定或未進入巢狀；實際案例待驗。 [詳細](../15_FaceFill/KNOWN_ISSUES.md) |
| CLEAN-01 | 保守移除選取模型共面分隔線，合併面、回報清理數；非隱藏、簡化、爆炸或移動模型。 | 共享實例及不同材質/折角須確認；不是共平面移動宿主補丁。 [詳細](../16_CleanCoplanar/KNOWN_ISSUES.md) |
| ISO-01 | Alt+Q 隱藏選取以外模型，再按恢復本次隱藏；選取面邊界與原隱藏保持。 | 原盤點未標版本；入口 docstring 1.0.0；多層、原隱藏及快捷鍵待實機確認。 [詳細](../17_QuickIsolate/KNOWN_ISSUES.md) |
| LAYERS-01 | 指定選取物件圖層，選項控制遞迴；清除無使用圖層（可復原）。 | 巢狀、survey mesh、已保留場景的圖層及 Undo 須驗。 [詳細](../18_LayerTools/KNOWN_ISSUES.md) |
| LAYERBG-01 | 圖層名稱底色、自訂色/淡黃與清除；文件擴充資料保存。 | 與畫面材質、圖層工具、儲存重開的相容需驗。 [詳細](../19_LayerBackground/KNOWN_ISSUES.md) |
| SPLIT-01 | 一個或多個同層級群組／元件，鼠標平面，Ctrl 切 X/Y/Z，切成兩個補面群組；不相交者略過，一步 Undo。 | 歷史單群組限制與 1.2.0 現有批次入口不同；多群組、巢狀、材質/UV 實機待核對。 [詳細](../20_ScissorsSplit/KNOWN_ISSUES.md) |
| SOFT-01 | 獨立柔化邊線／平滑工具，右鍵柔化面板。 | 與 FrameScale 平滑功能重疊且同時載入待驗；0.6.0 渲染相容待確認。 [詳細](../21_SoftenEdges/KNOWN_ISSUES.md) |
| FIX-01 | IngeTrazo 0.6.0 共平面獨立平面移到面上之宿主移動修正；運行時補丁。 | 宿主更新、載入順序、其他補丁交互、真正共平面／異面移動待驗。 [詳細](../22_FixCoplanarMove/KNOWN_ISSUES.md) |
| FIX-02 | 修正巢狀開放網格執行推拉時的即時視埠繪製顯示；使用原生推拉。 | 需驗宿主版本、GPU、開放巢狀網格、快取、與其他補丁載入順序。 [詳細](../23_FixNestedPushPull/KNOWN_ISSUES.md) |

## 正式／封存／試驗性分類與分支漂移
- 正式公開 Release 5 筆：Quick Profile 2.2.5、Toolbox 1.0.0、LiveSync 0.9.10/0.9.11/0.9.12（後三為同一套件）；Quick Profile 2.2.3/2.2.4 另有既存正式版管理紀錄。不能按包或 tag 重複計數。發布紀錄中的實機限制照錄。
- **PB-01：** develop 2.2.4、main 2.2.5；2.2.5 有新直接編輯路徑。開發前核對來源分流、不得覆蓋新版：[main 2.2.5 固定提交](https://github.com/bossmbl-glitch/IngeTrazo-Extensions/tree/10aff3805502536c0b22f03e0793ac2f3b5a006b/plugins/ingetrazo_profile_builder_v0_1)。
- **INT-01：** develop/main 的 plugins 入口是 0.19.0；1.0.0 封存在 [發行分支特定提交](https://github.com/bossmbl-glitch/IngeTrazo-Extensions/tree/d471df4e4c52b7fe91d65f81f2daff305c7cf335/02_CabinetBuilder/releases/1.0.0/package)。develop 下 `02_CabinetBuilder/releases/1.0.0/RELEASE_NOTES.md` 是發行文案、不是獨立套件。發行分支內包的主檔標 1.0.0，同層資源需成組；不能直接改 0.19.0 假裝已修改 1.0.0。未授權移植/合併，保留原狀。詳 [17 子功能及封存擴充](../02_IntegratedTools/FEATURE_INDEX.md)。
- **D5-01：** develop/main 都是 0.9.12。已發布 0.9.12，首次舊案材質移轉及重連情境待實機；採副本驗收。舊移機說明標 0.5.0、管理文件曾標 0.9.9、0.9.11，為歷史紀錄。
- **來源標示修正（只管理文件）：** ROT-01 0.3.1、ISO-01 1.0.0（入口 docstring），不能擅自升版。VENT-01 0.2.0、IMPORT-01 0.5.1、FIX-01/02 0.1.0 為來源標示試用／測試；MAX 為實驗性。其他無可核實正式發行證據或完整驗收資料者標來源存在／待確認。
- **歷史與資源：** `plugins/櫃門片樣式工具_IngeTrazo套件/one_degree_cabinet_door.py` 與同名根插件 Git blob SHA 都是 bc13803bf74110459d1cf4192f2396253788aea9，同一份，保留原參考素材與說明。lime_integrated_assets、lime_two_point_vent_assets、第三方 vendor、測試、Release 包及資產不是獨立入口。舊鏡射命名、舊 it_uv_deform、繁體中文化等歷史提及不作目前另存入口計算；若使用者仍有本機未同步工具，另盤點。
- 不確認實際安裝狀態、未上傳歷史或離線工作樹；不同分支的歷史來源不可用文件逕行改版。

## 主要相依與驗收風險
- ModelImport / ModelInspector 同為 Ctrl+Alt+I；必須確認快捷鍵衝突後才由使用者決定調整。
- FrameScale / SoftenEdges 有功能重疊；不能直接移除，實機同載驗。
- 兩宿主補丁涉及版本與載入順序；隔離驗證，非一般幾何清理外掛。
- ProfileBuilder 邊線 float32、既有 mm 欄位與 D5 UID/材質/UV、模型面數等為保護項目。
- 不判定歷史問題已解決，逐項驗收見各 KNOWN_ISSUES/TESTS；沒有本機實機證據時標待確認。

## 未來各任務
讀目標管理目錄（README / SPEC / KNOWN_ISSUES / TESTS；按需 CHANGELOG / TASK_INDEX），只打開必要原始碼。證據不一致先報告、獲得正確基準後再實作。正式與歷史來源另可查 [GitHub Releases](https://github.com/bossmbl-glitch/IngeTrazo-Extensions/releases)。
