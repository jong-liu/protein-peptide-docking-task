# 🖥️ SLURM HPC Deployment Guide

Protein-Peptide Docking Platform 在高性能計算（HPC）集群上的部署方式。

---

## 📋 Overview

本目錄提供在 SLURM 資源管理系統下執行 docking 任務的工具和指南。

**檔案**：
- `docking-job.sh` — SLURM 任務提交腳本（#SBATCH 設定）
- `README.md` — 本檔案

---

## 🚀 快速開始

### 1️⃣ 準備環境

```bash
# 登入 HPC 集群
ssh user@hpc-cluster.example.com

# 克隆或複製應用程式
cd /work/user
git clone https://github.com/jong-liu/protein-peptide-docking-task.git
cd protein-peptide-docking-task

# 建立虛擬環境（如果集群不提供）
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
```

### 2️⃣ 準備任務規格

```bash
cat > docking-job.json <<EOF
{
  "receptor": {
    "source": "sequence",
    "sequence": "MVHLTPEEKS"
  },
  "peptide": {
    "source": "sequence",
    "sequence": "RPKLGYAA"
  },
  "docking": {
    "swarms": 10,
    "glowworms": 5,
    "steps": 100
  },
  "output": {
    "top_complexes": 9
  }
}
EOF
```

### 3️⃣ 提交任務

```bash
sbatch deploy/slurm/docking-job.sh docking-job.json

# 檢查任務狀態
squeue -u $(whoami)

# 查看任務詳細資訊
scontrol show job JOBID
```

### 4️⃣ 監控進度

```bash
# 實時查看日誌
tail -f logs/docking-*.log

# 完成後查看結果
tar tzf results-*.tar.gz
```

---

## 🔧 SLURM 配置

### 預設 #SBATCH 指令

```bash
#SBATCH --job-name=docking-peptide     # 任務名稱
#SBATCH --partition=gpu                # 分區（gpu/cpu/long）
#SBATCH --gres=gpu:1                   # GPU 數量
#SBATCH --cpus-per-task=4              # CPU 核心數
#SBATCH --mem=16GB                     # 內存
#SBATCH --time=4:00:00                 # 時間限制
#SBATCH --mail-type=ALL                # 郵件通知
#SBATCH --mail-user=user@example.com   # 郵件地址
```

### 客製化參數

編輯 `docking-job.sh` 或在提交時覆蓋：

```bash
# 增加內存和時間
sbatch \
  --mem=32GB \
  --time=8:00:00 \
  --cpus-per-task=8 \
  deploy/slurm/docking-job.sh \
  docking-job.json

# 使用不同分區
sbatch \
  --partition=long \
  deploy/slurm/docking-job.sh \
  docking-job.json
```

---

## 📊 任務規格格式

### 完整範例

```json
{
  "receptor": {
    "source": "pdb",
    "path": "/path/to/receptor.pdb",
    "chain": "A"
  },
  "peptide": {
    "source": "sequence",
    "sequence": "RPKLGYAA",
    "chain": "B"
  },
  "binding_site_residues": [
    "A:120-140",
    "A:Y45",
    "A:K48"
  ],
  "docking": {
    "swarms": 20,
    "glowworms": 10,
    "steps": 200
  },
  "output": {
    "top_complexes": 9
  }
}
```

### 欄位說明

| 欄位 | 型別 | 說明 |
|------|------|------|
| `receptor.source` | string | `sequence` 或 `pdb` |
| `receptor.sequence` | string | 蛋白質序列（若 source=sequence） |
| `receptor.path` | string | PDB 檔案路徑（若 source=pdb） |
| `receptor.chain` | string | 蛋白質鏈 ID（預設：A） |
| `peptide.source` | string | `sequence` 或 `pdb` |
| `peptide.sequence` | string | 肽段序列（若 source=sequence） |
| `peptide.path` | string | PDB 檔案路徑（若 source=pdb） |
| `peptide.chain` | string | 肽段鏈 ID（預設：B） |
| `binding_site_residues` | array | 結合位點約束（選填） |
| `docking.swarms` | int | LightDock swarm 數（預設：10） |
| `docking.glowworms` | int | 每個 swarm 的 glowworm 數（預設：5） |
| `docking.steps` | int | 優化步數（預設：100） |
| `output.top_complexes` | int | 輸出前 N 複合物（預設：9） |

---

## 📈 任務監控

### 檢查任務狀態

```bash
# 查看自己的所有任務
squeue -u $(whoami)

# 查看特定任務
squeue -j JOBID

# 連續監控
watch -n 5 "squeue -u \$(whoami)"
```

### 狀態說明

| 狀態 | 說明 |
|------|------|
| PD | 等待中 (Pending) |
| R | 執行中 (Running) |
| CG | 完成中 (Completing) |
| CD | 已完成 (Completed) |
| F | 失敗 (Failed) |
| CA | 已取消 (Cancelled) |

### 查看輸出

```bash
# 標準輸出
cat slurm-JOBID.out

# 標準錯誤
cat slurm-JOBID.err

# 實時尾部
tail -f slurm-JOBID.out
```

---

## 📂 結果結構

任務完成後，結果存檔為 `results-{JOBID}.tar.gz`：

```
results/
├── manifest.json          # 任務元資料 + 狀態
├── ranked_poses.csv       # 前 9 複合物排名
├── poses/
│   ├── complex_1.pdb
│   ├── complex_2.pdb
│   └── ...
└── logs/
    └── docking-run.log    # 執行日誌
```

### 解析結果

```bash
# 解壓檔案
tar xzf results-JOBID.tar.gz

# 查看排名
cat results/ranked_poses.csv

# 檢視最佳複合物
cat results/poses/complex_1.pdb | head -50
```

---

## 🔄 任務管理

### 取消任務

```bash
# 取消單個任務
scancel JOBID

# 取消所有任務
scancel -u $(whoami)

# 刪除特定狀態任務
scancel -t PENDING -u $(whoami)
```

### 重新提交

```bash
# 修改 docking-job.json
nano docking-job.json

# 重新提交
sbatch deploy/slurm/docking-job.sh docking-job.json
```

### 查看歷史記錄

```bash
# 查看完成的任務
sacct -u $(whoami) --format=JobID,JobName,State,Start,End,Elapsed

# 查看特定時間內的任務
sacct -u $(whoami) --starttime=2024-01-01 -S
```

---

## 🔧 進階配置

### GPU 加速

```bash
#SBATCH --gres=gpu:1              # 1 個 GPU
#SBATCH --gres=gpu:2              # 2 個 GPU

# 指定 GPU 型號
#SBATCH --gres=gpu:v100:1         # NVIDIA V100
#SBATCH --gres=gpu:a100:1         # NVIDIA A100
```

### 多節點並行

```bash
#SBATCH --nodes=2                 # 2 個計算節點
#SBATCH --ntasks=8                # 8 個任務
#SBATCH --ntasks-per-node=4       # 每節點 4 個任務
```

### 陣列任務（批量提交）

```bash
# 提交 10 個類似任務
sbatch \
  --array=1-10%5 \
  deploy/slurm/docking-job.sh \
  docking-job.json

# 在腳本中使用 $SLURM_ARRAY_TASK_ID 區分
```

### 優先級和依賴

```bash
# 設定優先級（需管理員權限）
sbatch --priority=10000 docking-job.sh

# 設定任務依賴（後續任務等待前序完成）
sbatch --dependency=afterok:JOBID \
  deploy/slurm/docking-job.sh \
  next-job.json
```

---

## 🔐 安全與最佳實踐

### 環境變數

```bash
# 在提交腳本中設定敏感信息
export GH_TOKEN="your-token"
export JWT_SECRET="your-secret"

# 或通過環境檔案
source ~/.docking-env
```

### 資料安全

```bash
# 備份結果
cp results-*.tar.gz /archive/docking/

# 壓縮長期存檔
tar czf /archive/results-backup-$(date +%Y%m%d).tar.gz results/

# 定期清理臨時檔案
find /tmp -name "docking-*" -mtime +7 -delete
```

### 監控資源使用

```bash
# 查看任務資源使用情況
seff JOBID

# 預期執行時間
srun --time-limit=10:00 --pty bash  # 分配 10 分鐘互動資源
```

---

## 🐛 故障排除

### 任務無法提交

```bash
# 檢查 SLURM 狀態
sinfo

# 查看隊列信息
squeue -p gpu  # 查看 gpu 分區

# 檢查帳號配額
sprio -u $(whoami)
```

### 任務中途失敗

```bash
# 查看錯誤訊息
tail -f slurm-JOBID.err

# 檢查任務狀態詳細資訊
scontrol show job JOBID

# 增加時間限制重新提交
sbatch --time=8:00:00 deploy/slurm/docking-job.sh job.json
```

### 內存不足

```bash
# 檢查使用內存
sstat -j JOBID.batch --format=AveCPU,MaxRSS,MaxPages

# 增加內存限制
sbatch --mem=32GB deploy/slurm/docking-job.sh job.json
```

### GPU 無法使用

```bash
# 檢查可用 GPU
sinfo -N -O NodeList,Gres

# 測試 GPU 存取
srun --gres=gpu:1 nvidia-smi
```

---

## 📚 HPC 集群特定配置

### NTHU 高速運算中心（NARLabs）

```bash
# 連線
ssh user@node.narlabs.org.tw

# 加載模組
module load python/3.12
module load cuda/12.0
module load openmpi

# 提交
sbatch deploy/slurm/docking-job.sh job.json
```

### 其他常見集群

編輯 `docking-job.sh` 中的 `#SBATCH` 指令以符合集群要求。

---

## 📞 Support

- **SLURM 文檔**: https://slurm.schedmd.com/
- **集群說明**: 聯絡集群管理員
- **應用問題**: https://github.com/jong-liu/protein-peptide-docking-task/issues
