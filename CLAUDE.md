# Protein–Peptide Docking Task — 專案藍圖

## 對話開始時請先讀
進度與最近更動都在 Obsidian：`2ndbrain/protein–peptide-docking-task/工作筆記.md`

## 📌 專案目標

建立 Protein–Peptide Docking 多代理人（multi-agent）pipeline，涵蓋輸入前處理、
docking（LightDock）、refinement（FlexPepDock）、評分、分群到輸出的完整流程，
與既有的 protein-ligand（小分子）pipeline 分開維護——peptide 柔性較大，流程與工具選型不同。

## 🏗️ 架構概覽（規劃中，依技術任務文件逐步落實）

| 階段 | 用途 | 工具（選定/評估中） | 狀態 |
|---|---|---|---|
| Input Agent | 接收 receptor 結構與 peptide 序列/結構 | — | ⬜ |
| Preprocessing | 結構修復、格式轉換 | pdbfixer（沿用既有經驗） | ⬜ |
| Docking | 產生 protein-peptide 結合姿態 | LightDock | ⬜ |
| Refinement | 姿態精修 | FlexPepDock（Rosetta） | ⬜ |
| Scoring | 評分排序 | 待定 | ⬜ |
| Clustering | 結果分群 | 待定 | ⬜ |
| Output | 彙整輸出 | 待定 | ⬜ |

詳細任務分解見 `protein_peptide_docking_agent_technical_tasks.md`、
框架草案見 `LightDock_FlexPepDock_Agent_Framework.md` 與 `LightDock_FlexPepDock_Agent_prompt.md`。

## 工作模式
- **加新工具/模組**：對 Claude 說「我想做一個 XXX」→ Claude 建 `tools/<名稱>/` 子資料夾並引導
- **結束工作**：對 Claude 說「**收工**」→ 自動 commit + push + 更新 Obsidian 工作筆記
- **接續工作**：對 Claude 說「**開工**」→ 讀工作筆記、報告 git 狀態、建議下一步

## 一桌三櫃
- 🪑 GDrive 工作桌：`G:\我的雲端硬碟\claude\projects\protein–peptide-docking-task\`（自動跨電腦同步）
- 🐙 GitHub repo：`jong-liu/protein-peptide-docking-task`（公開，Pages：https://jong-liu.github.io/protein-peptide-docking-task/）
- 📘 Obsidian 駕駛艙：`2ndbrain/protein–peptide-docking-task/工作筆記.md`（進度與想法的家）
- 🔥 Firebase（選配）：要存資料時才接

## 工具/模組清單
（之後新增時自動更新）
- （尚無）

## 工作注意事項
- commit 訊息寫清楚「做了什麼 + 為什麼」
- 機密（API key、token、個資）絕不進 repo
- 收工前說「收工」讓 Claude 同步三方
- 本專案與上層 `claude/projects/CLAUDE.md`（protein-ligand pipeline）為獨立專案，不要互相覆蓋對方的工具選型決策
