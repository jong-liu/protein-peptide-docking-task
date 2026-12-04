# Protein–Peptide Docking Task 實作規劃

> 規劃依據：[Agent Framework](LightDock_FlexPepDock_Agent_Framework.md)、[Agent Prompt](LightDock_FlexPepDock_Agent_prompt.md) 與 [Technical Tasks](protein_peptide_docking_agent_technical_tasks.md)。

## 1. 專案範圍與非目標

本專案建立可重現、可批次執行的 protein–peptide docking pipeline：

1. receptor 固定為 Protein Chain A，peptide 固定為 Ligand Chain B。
2. 接受 receptor PDB、peptide 序列或 PDB，以及可選的 receptor binding-site residues。
3. 使用 genuine docking，不使用端到端 complex prediction 取代搜尋。
4. 使用 LightDock 進行 restrained/global-local pose generation。
5. 使用 FlexPepDock refinement 增加 peptide backbone、side-chain 與 interface flexibility。
6. 以 consensus scoring、RMSD clustering 與 deterministic selection 輸出 Top 9 complexes。
7. 優先支援 Linux、Docker/Apptainer 與 SLURM；保留本機與雲端執行介面。

### 明確排除

- AlphaFold 3、Chai-1、Boltz-1、Boltz-2 或類似 AF3 架構作為 complex prediction/docking 引擎。
- 將單一模型 score 視為生物活性保證。
- 在沒有 binding-site constraints 時任意強制縮小搜尋空間。
- 在未安裝或未授權 LightDock/Rosetta 時宣稱完整計算成功。

## 2. 核心設計決策

| 決策 | 初始方案 | 理由 / 限制 |
|---|---|---|
| Orchestration | Python DAG + 命令列，後續可接 Prefect | 先降低狀態與部署複雜度；每個 stage 保持純介面 |
| Structural I/O | PDB + Biopython + 結構化 JSON | 生物結構工具相容；中繼資料不可依賴檔名 |
| Receptor preparation | PDBFixer / Biopython | 修復與標準化；protonation 保留可選工具 |
| Peptide preparation | 使用者 PDB，或產生簡單多起始 conformer ensemble | 不引入被禁止的 complex prediction |
| Docking | LightDock | 支援 residue restraint 與多 pose 搜尋 |
| Refinement | Rosetta FlexPepDock | 專門處理 peptide flexibility；需提前確認授權與安裝 |
| Clustering | MDAnalysis/MDTraj + agglomerative clustering | 先選可解釋、固定 cutoff、可重現方案 |
| Scoring | Robust normalized consensus score | 避免不同工具 score 的單位與尺度直接相加 |
| Execution | subprocess adapter + immutable run manifest | 可測試、可抽換、可重跑且避免依賴 LLM 控制核心數值邏輯 |

「Agent」代表具明確輸入、輸出、失敗契約的 stage，不代表讓 LLM 臨場產生 docking 命令或結果。

## 3. 系統架構

```mermaid
flowchart TD
    I[Input Agent] --> RP[Receptor Preparation Agent]
    I --> PP[Peptide Preparation Agent]
    RP --> C[Constraint Generation Agent]
    PP --> D[LightDock Agent]
    C --> D
    D --> F[Pose Filtering Agent]
    F --> R[FlexPepDock Agent]
    R --> Q[Quality Control + Scoring Agent]
    Q --> CL[RMSD Clustering Agent]
    CL --> S[Top 9 Selection Agent]
    S --> O[Report Agent]
    O --> X[Top 9 PDB + JSON + CSV + Logs]
```

### Component contracts

| Component | Input | Output | 主要驗證 / 失敗處理 |
|---|---|---|---|
| Input | `job.json`、PDB、sequence | canonical `request.json` | schema、路徑、chain、residue、sequence validation |
| Receptor Preparation | receptor PDB | `receptor_clean.pdb`、QC JSON | 缺原子、alternate location、非標準 residue、chain A |
| Peptide Preparation | peptide PDB 或 sequence | `peptide_init_<n>.pdb` | 長度、殘基字母、chain B、backbone completeness |
| Constraint Generation | receptor + residues | LightDock restraints、normalized metadata | chain/residue/AA numbering existence |
| LightDock | prepared structures、restraints、run config | poses、raw scores、setup metadata | executable check、timeout、partial run detection |
| Pose Filtering | docking outputs | retained pose manifest | 非有限值、duplicate、restraint proximity threshold |
| FlexPepDock | retained complexes | refined complexes、Rosetta score files | chain topology、process failure、bad/NaN scores |
| Scoring | docking/refinement/QC metrics | normalized consensus CSV | metric direction、missing value policy、weight validation |
| Clustering | refined complexes | cluster labels + centroids | peptide/interface RMSD、insufficient poses |
| Top 9 Selection | ranked cluster members | selected manifest | no duplicate、quota balance、deterministic tie-break |
| Report | all stage manifests | PDB、tables、plots、summary JSON | cross-file count/hash completeness |

## 4. Agent 與工作流契約

每個 agent 必須提供：

- `validate(context)`：在呼叫外部工具前檢查輸入。
- `run(context)`：執行或呼叫對應 adapter。
- `verify(context)`：檢查輸出數量、格式與數值範圍。
- `artifact_manifest`：檔案路徑、SHA-256、程式版本、參數與時間戳。
- `failure_policy`：可重試次數、timeout、可部分成功的輸出、終止條件。

外部命令不得散落於業務邏輯；每個工具建立獨立 adapter：`lightdock`, `flexpepdock`, `pdbfixer`, `rosetta_scores`。禁止由自然語言直接拼接 shell command。

### 狀態機

```text
CREATED → VALIDATING → PREPARING → DOCKING → FILTERING
        → REFINING → SCORING → CLUSTERING → SELECTING
        → REPORTING → COMPLETED
                         ↘ FAILED / FAILED_RETRYABLE
```

stage 完成後只追加 artifact 與 manifest；已完成 stage 預設可由 hash cache 跳過，任何輸入、工具版本或參數改變都必須使 cache 失效。

## 5. Input 與執行設定

```json
{
  "job_id": "example-001",
  "receptor": {"path": "protein.pdb", "chain": "A"},
  "peptide": {"sequence": "RRWQWRMKKLG", "chain": "B"},
  "binding_site_residues": ["A:152", "A:156", "A:160", "A:161"],
  "docking": {
    "swarms": 100,
    "glowworms": 200,
    "steps": 200,
    "max_workers": 4
  },
  "filtering": {"retain_poses": 50},
  "refinement": {"decoys_per_pose": 1},
  "clustering": {"peptide_rmsd_cutoff_angstrom": 2.5},
  "output": {"top_complexes": 9}
}
```

P1 只保證數值欄位存在與合法；最佳預設值必須由小型 benchmark 驗證，不能把 `100 swarms / 200 steps` 當作所有系統的科學最優解。

## 6. Binding-site Constraint Contract

### Validation

1. 解析 `CHAIN:RESIDUE`，拒絕空白、重複與負 residue number。
2. 確認 receptor 含指定 chain 與 residue；同時保留 insertion code 支援規格。
3. 取得 residue 的實際名稱與 canonical numbering。
4. 若任一 residue 無法解析，stage 直接失敗，不靜默忽略。
5. 若沒有 constraints，LightDock 採 unrestricted mode，且在 report 中明示。

### Generated artifacts

- `restraints.list`：由 LightDock adapter 產生的工具格式。
- `restraints.json`：使用者輸入、canonical residues、mapping 與 warning 的單一真實來源。
- `constraint_qc.json`：格式、存在性、幾何中心與 restraint mode。

## 7. LightDock Integration

### Baseline flow

```bash
lightdock3_setup.py receptor_clean.pdb peptide_init.pdb <swarms> [restraint args]
lightdock3.py setup.json <steps>
lgd_generate_conformations.py receptor_clean.pdb peptide_init.pdb output.list <count>
```

實際參數必須由已安裝 LightDock 版本的 capability check 決定，CLI 不硬編碼在 agent。

### Job management

- 每個 swarm 或可獨立 group 建立 job record。
- Local runner 先完成；SLURM runner 使用 array job，但產物介面一致。
- timeout、非零 exit code、missing `setup.json`、pose count 不足屬可診斷失敗。
- 重試只能重跑失敗 shard，成功 shard 不重算。

### Docking QC

至少記錄 pose count、LightDock score、restraint proximity、duplicate geometry、receptor/peptide chain identity、command、seed 與版本。

## 8. FlexPepDock Integration

### Preconditions

- Rosetta/FlexPepDock executable 與 licence/configuration 明確可用。
- Input complex 有 receptor Chain A、peptide Chain B。
- PDB residue numbering 與 atom ordering 經標準化。
- 每個 input pose 有唯一 pose ID 與 source hash。

### Run contract

- 每個 selected pose 對應獨立 refinement 工作目錄。
- `FlexPepDocking` 命令與 flags 由 adapter/version profile 組合。
- 收集 `total_score`、`interface_score`、`reweighted_sc`、能量元件、RMSD（若工具提供）。
- 每個 process 記錄 seed、wall time、memory hint、exit code。
- 壞 pose 可標記 `pose_failed`，不允許靜默使用 partial output。

Rosetta/FlexPepDock 不是一般 OSI open-source 套件；P1 必須提供可中止的 license check、安裝說明與容器掛載/外部執行支援，不應將其宣稱為 unrestricted open-source dependency。

## 9. Consensus Scoring

先將「越低越好」的 metric 轉為 higher-is-better z/percentile score。每組 metric 先在 batch 內以 median/MAD robust scaling：

$$
z_i = \frac{x_i - \operatorname{median}(x)}{1.4826\operatorname{MAD}(x)+\epsilon}
$$

將 clip 後的值透過 sigmoid/percentile mapping 形成 $[0,1]$ 的 $s_i$。初始 consensus：

$$
S_{consensus}=0.30S_{Rosetta}+0.25S_{interface}+0.15S_{LightDock}+0.10S_{contacts}+0.10S_{restraint}+0.10S_{BSA}
$$

P1 限制：

- 權重必須加總為 1 且不得在執行時由 LLM 修改。
- 任何指標缺失時使用明確的 `renormalize` 或 `reject` policy，不自動補 0。
- 若所有值常數，提供固定 neutral score 並記錄 warning。
- 權重屬可配置研究參數；benchmark 通過前不得宣稱生物學最優。

## 10. Clustering 與 Top 9 Selection

### Clustering

1. 先對 receptor Cα 對齊，消除整體 rigid-body 差異。
2. 使用 peptide backbone/interface heavy atom 計算 pairwise RMSD。
3. P1 使用 agglomerative clustering、average linkage，cutoff 預設 2.5 Å。
4. 保留 cluster size、silhouette、centroid distance、intra-cluster RMSD。
5. 只評估有效為 `2–3 Å peptide RMSD` 的系統相依 cutoff；實際 benchmark 再校準。

### Deterministic Top 9 algorithm

1. 排除 QC fail、duplicate 與 constraint violation。
2. 每個 cluster 先選 consensus score 最高的 representative。
3. 依 cluster size 加權的 `cluster priority` 排序，先給每個合格 cluster 一席，避免結果集中在單一 basin。
4. 若 cluster 數少於 9，再依 score 從各 cluster 選下一位，但候選與已選 pose 的 peptide/interface RMSD 必須大於 diversity floor。
5. diversity floor 不可達成時，保留合格數量並輸出 warning，不用低品質 duplicate 硬湊 9 筆。
6. 若無足夠 qualified poses，job 狀態為 `COMPLETED_WITH_WARNINGS`。
7. ties 依 pose ID 與 source hash 排序，確保跨機器可重現。

## 11. Output 與可重現性

```text
runs/<job_id>/
├── manifest.json
├── input/
├── preparation/
├── restraints/
├── lightdock/
├── filtering/
├── flexpepdock/
├── scoring/
├── clustering/
├── output/
│   ├── Complex_01.pdb ... Complex_09.pdb
│   ├── ranking.csv
│   ├── contacts.csv
│   ├── cluster_summary.csv
│   └── summary.json
└── logs/
```

必要 metadata：input hash、git commit、container digest、工具版本、seed、command log、stage timing、score schema、constraint mode 與 warning/error。

## 12. 軟體與部署

### Software stack

- Python 3.11+
- Biopython、NumPy、Pandas、SciPy、scikit-learn
- MDAnalysis 或 MDTraj（benchmark 後選定其一，避免重複依賴）
- PDBFixer
- LightDock
- Rosetta FlexPepDock
- pytest、Ruff、mypy/pyright
- Docker/Apptainer；P1 local runner 與 SLURM adapter

### Deployment levels

| 層級 | 支援 | 交付 |
|---|---|---|
| Local Linux / WSL | CPU workflow、已安裝工具 | CLI + config + smoke test |
| Docker | 可重建 Python 環境 | Dockerfile + bind mounts |
| HPC / SLURM | shard parallelism、retry | sbatch templates + array job adapter |
| Apptainer | HPC immutable runtime | definition file + external licensed Rosetta mount |
| Cloud | 使用既有 batch service | 延後；先確保 runner interface 可替換 |

初期不引入 Kubernetes、GPU 或多雲控制面，除非 benchmark 顯示必要。

## 13. 風險與緩解

| 風險 | 影響 | 緩解 |
|---|---|---|
| FlexPepDock license / installation | 無法完成 refinement | executable preflight、外部 mount、文件化 prerequisite |
| LightDock/FlexPepDock CLI 版本差異 | 參數破裂 | adapter capability profiles + integration fixture |
| PDB formatting/residue numbering | 鏈與 restraint mapping 錯誤 | canonical JSON mapping + chain/residue round-trip tests |
| Score 尺度無法直接比較 | 排名失真 | per-batch robust normalization + schema version |
| Top 9 被同一 basin 壟斷 | 缺乏多樣性 | cluster quota + RMSD diversity floor |
| External tools nondeterministic | 無法重現 | seed、container digest、version、hash manifest |
| Peptide sequence 初始結構品質不穩 | downstream failure | PDB input first；多 conformer 為 P2 enhancement |
| HPC partial failure | 混用不完整結果 | per-shard manifest、atomic publish、failed run rejection |

## 14. 分階段交付

### Phase 0：Foundation

- 建立 Python package、CLI、JSON schema、artifact/manifest model。
- 建立 Docker smoke environment 與 CI。
- 建立 contract tests，不需要真正安裝 LightDock/Rosetta。

**驗收：** fixture job 可完整走過 dry-run DAG，輸出 deterministic manifest。

### Phase 1：Input + Preparation + Constraints

- Receptor/peptide validation。
- canonical chain A/B normalization。
- PDBFixer/Biopython adapter。
- binding-site validator 與 restraint generator。

**驗收：**合法/非法 residue、chain、sequence、malformed JSON fixtures 全覆蓋；不得遺失 insertion code mapping。

### Phase 2：LightDock End-to-End

- version detection、setup/run/generation adapters。
- local runner、pose extraction、QC、checkpoint/retry。

**驗收：**小型 integration fixture 可產生非零 poses 並保留 score、seed、command、hash。

### Phase 3：FlexPepDock + Scoring

- refinement adapter、score parser、pose QC。
- normalized consensus score 與 ranking audit table。

**驗收：**缺值、NaN、process failure、partial files 均正確失敗或 warning；score 可由相同 input 重算。

### Phase 4：Clustering + Top 9 + Reports

- receptor alignment、pairwise RMSD、clustering diagnostics。
- deterministic Top 9 selector、PDB/report export。

**驗收：**fixture 驗證 diversity、duplicate prevention、fewer-than-9 warning、tie-break determinism。

### Phase 5：HPC / Packaging

- SLURM、Apptainer、container profile、resource manifest。
- benchmark dataset 與可重現執行指南。

**驗收：**同一 job 可於 local dry-run 與 SLURM worker mode 產生相同 metadata schema。

## 15. 測試策略

- Unit tests：schema、mapping、normalization、score、RMSD、selection。
- Contract tests：所有 external command adapter 的 stdout/stderr、failure fixture。
- Integration tests：小型 receptor/peptide fixture；工具可用時才執行 tagged tests。
- Golden tests：固定 fixture 的 manifest、ranking、cluster assignment、Top 9 IDs。
- Failure injection：timeout、partial output、invalid PDB、missing residue、NaN score、duplicate poses。
- Security：拒絕 shell injection、路徑穿越、arbitrary executable override。

## 16. Definition of Done

專案的 P1 完成條件：

- 三種核心輸入路徑可驗證：receptor PDB、peptide PDB、peptide sequence。
- binding-site constraints 可 round-trip 驗證並成功影響 LightDock。
- LightDock 與 FlexPepDock 的完整或已標註失敗原因均可追查。
- output 產生可驗證的 Top 9 或 `COMPLETED_WITH_WARNINGS` 原因。
- 每個 artifact 有 hash、版本、參數、seed 與 stage manifest。
- 不依賴任何被禁止的 end-to-end complex prediction 工具。
- Linux local runner、CI contract tests 與文件齊備。
- Pages 首頁連結到本規劃與執行文件。
