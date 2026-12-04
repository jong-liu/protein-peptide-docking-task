# Protein–Peptide Docking Task

建立以真實 docking 與結構精修為核心的 Protein–Peptide 多代理人 pipeline，將輸入前處理、LightDock docking、FlexPepDock refinement、評分、分群與輸出流程分階段實作。

## Project Documents

- [Implementation Plan](PROJECT_PLAN.md)
- [Project Blueprint](CLAUDE.md)
- [Agent Framework](LightDock_FlexPepDock_Agent_Framework.md)
- [Agent Prompt](LightDock_FlexPepDock_Agent_prompt.md)
- [Technical Tasks](protein_peptide_docking_agent_technical_tasks.md)
- [Workflow Installation Package](09-工作流程安裝分享包.md)

## Current Workflow

1. Receptor 與 peptide 輸入驗證
2. 結構修復與格式轉換
3. Binding-site constraint 產生
4. LightDock 產生多重 docking poses
5. FlexPepDock 精修
6. Consensus scoring、clustering 與 Top 9 complex 輸出
