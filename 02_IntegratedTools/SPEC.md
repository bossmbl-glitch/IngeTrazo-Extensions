# 萊姆整合工具箱｜功能規格

## 2026-12-17 靜態盤點基準
- `INT-01`：develop **0.19.0**；可確認正式發布：1.0.0（發行分支封存）；狀態：已發布 1.0.0；develop/main 入口仍 0.19.0；部分子功能實驗性。
- 實際原始碼：[入口原始碼](../plugins/lime_integrated_tools_ingetrazo.py)。
- 1.0.0 封存實際入口：[發行分支固定提交](https://github.com/bossmbl-glitch/IngeTrazo-Extensions/blob/d471df4e4c52b7fe91d65f81f2daff305c7cf335/02_CabinetBuilder/releases/1.0.0/package/lime_integrated_tools_ingetrazo.py)、同層 lime_integrated_assets；[Release](https://github.com/bossmbl-glitch/IngeTrazo-Extensions/releases/tag/toolbox-v1.0.0)。入口 plugins/ 在三分支均是 0.19.0。
- 證據：[入口原始碼](../plugins/lime_integrated_tools_ingetrazo.py)；[歷史原始碼盤點](../INSTALLED_PLUGINS_AUDIT.md)（2026-11-12，非當前驗收）。 若發行包與 develop 不同，以下明示跨版摘要；未核對完整目標程式前不得用發行功能推定舊版已存在。

## 已確認功能（來源文件／入口；非本次功能測試）
17 個既有子功能分區，包含參數櫃體、FFD、Lathe、地板、門組、百葉、定位、上色、配件。1.0.0 發行包另含窗型、統一庫、面板放置、批次櫃體與 40 項操作優化。

## 既有操作
使用工具箱對應工具；1.0.0 選櫃體進入單／多櫃修改，僅修改指定欄位；資料庫收錄與選用須保留引用。

## 參數、幾何、材料、群組及兼容性
UI cm、內部 m、舊參數 mm；維持分件、面板尺寸、材質、UID／資料庫及相對資產路徑。1.0.0 另有 schema 2，不可直接以 0.19.0 覆蓋發行包。
目標 IngeTrazo 0.6.0 / Windows x64；現有版本若手冊較舊須實機確認，不擅自改單位、模型、UI、群組、材質或資料格式。

## 未實作與待確認需求
- 本次沒有新增功能需求或實作。僅有來源明確標示未支援、非目標或待驗者不視為已完成。
- 待確認：1.0.0 封存於 release/toolbox-v1.0.0；Windows GPU、顯示縮放及 PowerShell 安裝待驗，勿誤用 plugins/ 舊版。
- 既往曾實作但最新狀態不明的功能需以當前分支／包及任務驗收核對。不根據歷史對話推定。
