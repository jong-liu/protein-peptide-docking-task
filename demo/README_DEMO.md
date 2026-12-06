# 📦 Demo 資料包 — 指南

一組可直接送進 pipeline 的樣本輸入與預生成結果，用於本機測試、CI 驗證與前端展示。
所有 JSON 皆為**真實 `JobRequest` schema**（可被後端 Pydantic 驗證通過），
不是示意用的假格式。

---

## 📁 檔案清單

| 檔案 | 說明 |
|------|------|
| `sample-receptor.pdb` | Receptor，chain **A**，6 殘基，47 個 ATOM |
| `sample-peptide.pdb` | Peptide，chain **A**，6 殘基，44 個 ATOM |
| `demo-job-task.json` | 標準配置 |
| `demo-job-task-quick.json` | 快速測試（CI / 冒煙） |
| `demo-job-task-high-accuracy.json` | 高精度 |
| `demo-job-task-flexible.json` | 柔性肽 |
| `demo-results-manifest.json` | 一次真實跑完（quick）的 manifest |
| `DEMO_DATA_USAGE.md` | 詳細使用指南 |
| `DEMO_TESTING_GUIDE.md` | API 測試範例 |
| `README_DEMO.md` | 本檔 |
| `../scripts/validate-demo-data.py` | 驗證腳本 |

> ⚠️ **兩個樣本檔自身都是 chain A**（各自檔案內）。所以 spec 裡 `peptide.chain`
> 也填 `"A"`（代表「上傳檔裡哪條鏈是 peptide」）。pipeline 下游的
> `normalize_complex` 會把 receptor 正規化成 A、peptide 成 B。前端上傳模式現在也會
> 自動偵測這點，不會再硬套預設 "B"。

---

## 🧩 任務配置對照

真實 schema 欄位（非舊的 `number_of_runs` / `glowworms_per_run` / `peptide_flexibility`）：

| 配置 | swarms | glowworms | steps | retain_poses | decoys_per_pose | rmsd_cutoff(Å) | top_complexes | binding_site |
|------|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--|
| `demo-job-task.json` | 100 | 10 | 200 | 50 | 1 | 2.5 | 9 | A:3–5,20,21,34,35 |
| `-quick.json` | 5 | 3 | 20 | 5 | 1 | 3.0 | 3 | 無（null） |
| `-high-accuracy.json` | 500 | 20 | 500 | 50 | 10 | 1.5 | 9 | A:3–5,20,21,34,35 |
| `-flexible.json` | 200 | 15 | 300 | 50 | 3 | 2.5 | 9 | 無（null） |

標準配置（真實內容）：

```json
{
  "job_id": "demo-standard",
  "receptor": { "chain": "A", "source": "pdb", "path": "demo/sample-receptor.pdb" },
  "peptide":  { "chain": "A", "source": "pdb", "path": "demo/sample-peptide.pdb" },
  "binding_site_residues": ["A:3", "A:4", "A:5", "A:20", "A:21", "A:34", "A:35"],
  "docking":    { "swarms": 100, "glowworms": 10, "steps": 200 },
  "filtering":  { "retain_poses": 50 },
  "refinement": { "decoys_per_pose": 1 },
  "clustering": { "peptide_rmsd_cutoff_angstrom": 2.5 },
  "output":     { "top_complexes": 9 }
}
```

**關鍵欄位**
- `binding_site_residues`：格式 `"鏈:殘基編號"`（如 `"A:3"`），或 `null` 表示無約束。
  **指定時 LightDock 會忽略 `docking.swarms`**，改以每個受限殘基配置一個 swarm
  （故標準／高精度配置的 `swarms` 值實際不生效）。
- `refinement.decoys_per_pose`：Rosetta 建議每個 pose ≥ 200；demo 為求快用 1–10，
  結果僅供流程驗證，**不作科學結論**（manifest 會帶「取樣不足」警告）。
- `output.top_complexes`：最終輸出的 Top N 複合物數。

**耗時**：quick 配置本機實測端對端約數十秒（含真實 LightDock + PyRosetta）；
標準／柔性／高精度顯著更久，隨 swarms/steps/decoys 與 CPU 核心數成長
（high-accuracy 的 `decoys_per_pose: 10` 最重）。

---

## 🚀 快速開始（本機）

```bash
# 1. 啟動後端（127.0.0.1:5000）
.venv/bin/python backend/api_server.py

# 2. 另開終端，驗證 demo 資料
.venv/bin/python scripts/validate-demo-data.py

# 3. 取得 token（帳密見 backend/.env 的 DEMO_USERNAME / DEMO_PASSWORD）
TOKEN=$(curl -s -X POST http://localhost:5000/api/login \
  -H "Content-Type: application/json" \
  -d '{"username":"<demo_user>","password":"<demo_pass>"}' \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['token'])")

# 4. 送出快速任務
curl -s -X POST http://localhost:5000/api/jobs \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d @demo/demo-job-task-quick.json

# 5. 查狀態 / 結果
curl -s http://localhost:5000/api/jobs -H "Authorization: Bearer $TOKEN" | python3 -m json.tool
```

> 線上固定網址版（GitHub Pages 前端 → `https://ppdock.biobug.ai`）的部署見
> `../DEPLOY_NAMED_TUNNEL.md`；前端細節見 `../frontend/README.md`。

---

## ✅ 驗證腳本輸出

`.venv/bin/python scripts/validate-demo-data.py` 以真實 Pydantic `JobRequest` 驗每個 spec：

```
✅ PDB file valid: 47 atoms
✅ PDB file valid: 44 atoms
✅ Job spec valid: demo-standard (swarms=100, top=9)
✅ Job spec valid: demo-quick (swarms=5, top=3)
✅ Job spec valid: demo-high-accuracy (swarms=500, top=9)
✅ Job spec valid: demo-flexible (swarms=200, top=9)
✅ Manifest 'demo-quick': status=completed, ...
✅ ALL VALIDATION CHECKS PASSED
```

---

## 📊 結果 manifest 結構

`demo-results-manifest.json` 是一次真實 quick 跑完的 manifest，頂層鍵：

```
job_id, created_at, completed_at, input_hash, git_commit, status,
container_digest, tool_versions, artifacts[], stages, warnings, errors,
output_directory
```

- `artifacts[]`：每個產物含 `path` / `stage` / `sha256` / `file_size_bytes` /
  `description`（涵蓋 receptor-prep、peptide-prep、lightdock poses、refinement、
  clustering、report 等階段）。
- **沒有** `top_9_poses` / `job_name` / `best_score` / `runtime_seconds` 這類欄位
  （那是舊造假格式）。真實分數在 report 階段的 `ranked_poses.csv`
  （`score` / `cluster_id` / `num_clusters`，源自 `flexpeptide/refinement_scores.json`）。

---

## 🆘 常見問題

| 問題 | 原因 | 解法 |
|------|------|------|
| `Chain B not found in peptide` | 舊版前端硬套 chain "B"，但樣本是 chain A | 前端已修為自動偵測；用 curl 時 spec 的 `peptide.chain` 填 `"A"` |
| `json.JSONDecodeError` | spec 格式錯 | 跑 `validate-demo-data.py` |
| `401 Unauthorized` | token 過期／錯誤 | 重新 `/api/login` |
| 任務卡在 pending | 後端或引擎 venv 沒起來 | 見 `../ENGINES_SETUP.md`（`.venv-engine` / `.venv-rosetta`） |

---

## 📚 相關文件

- `DEMO_DATA_USAGE.md` — 詳細使用指南
- `DEMO_TESTING_GUIDE.md` — curl / Python API 範例
- `../frontend/README.md`、`../frontend/DEPLOY.md` — 前端與部署
- `../DEPLOY_NAMED_TUNNEL.md` — 固定網址常駐部署
- `../ENGINES_SETUP.md` — 雙引擎 venv 安裝
