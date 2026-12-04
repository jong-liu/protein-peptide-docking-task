# Protein–Peptide Docking Task — 專案藍圖

## 對話開始時請先讀
進度與最近更動都在 Obsidian：`2ndbrain/protein–peptide-docking-task/工作筆記.md`

## 📌 專案目標

建立 Protein–Peptide Docking 多代理人（multi-agent）pipeline，涵蓋輸入前處理、
docking（LightDock）、refinement（FlexPepDock）、評分、分群到輸出的完整流程，
與既有的 protein-ligand（小分子）pipeline 分開維護——peptide 柔性較大，流程與工具選型不同。

## 🏗️ 架構與執行規劃

可直接實作的架構、資料契約、風險、測試與分階段交付均以
`PROJECT_PLAN.md` 為單一真實來源。三份原始需求文件保留作為設計依據：
`protein_peptide_docking_agent_technical_tasks.md`、
`LightDock_FlexPepDock_Agent_Framework.md` 與 `LightDock_FlexPepDock_Agent_prompt.md`。

| 階段 | 用途 | 工具 / 介面 | 狀態 |
|---|---|---|---|
| Phase 0 | Python package、schema、manifest、CLI、dry-run DAG | Python 3.11+ / pytest | ⬜ |
| Phase 1 | 輸入驗證、receptor/peptide 前處理、binding-site restraint | Biopython / PDBFixer | ⬜ |
| Phase 2 | Genuine docking、pose QC、失敗重試 | LightDock adapter | ⬜ |
| Phase 3 | Peptide refinement、score parser、consensus scoring | Rosetta FlexPepDock | ⬜ |
| Phase 4 | RMSD clustering、deterministic Top 9、報告 | scipy / scikit-learn | ⬜ |
| Phase 5 | Container、SLURM、benchmark、部署文件 | Docker / Apptainer | ⬜ |

執行流程：Input → Preparation → Constraints → LightDock → Filtering →
FlexPepDock → QC/Scoring → Clustering → Top 9 Selection → Report。

AlphaFold 3、Chai-1、Boltz-1、Boltz-2 或類似 end-to-end complex prediction
不得作為 docking 引擎。Rosetta/FlexPepDock 需要額外處理授權與部署前置條件。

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
