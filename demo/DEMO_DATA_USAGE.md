# 📋 Demo 資料使用指南（詳版）

`demo/` 的樣本輸入與預生成結果，用於本機開發、CI 驗證與前端展示。
總覽與配置對照見 [`README_DEMO.md`](README_DEMO.md)；API 範例見
[`DEMO_TESTING_GUIDE.md`](DEMO_TESTING_GUIDE.md)。本檔聚焦「檢視、修改、驗證」。

---

## 🧬 PDB 檔案

| 檔案 | 鏈 | 殘基 | ATOM 數 | 殘基序列 |
|------|:--:|:--:|:--:|------|
| `sample-receptor.pdb` | A | 6 | 47 | ALA-SER-ASP-TRP-HIS-GLY |
| `sample-peptide.pdb` | A | 6 | 44 | LEU-ASP-SER-THR-ARG-GLY |

> 兩檔**各自都是 chain A**。送 job 時 `receptor.chain` / `peptide.chain` 都填 `"A"`
> （語意是「這個上傳檔裡哪條鏈是該分子」）；pipeline 的 `normalize_complex` 下游會把
> receptor 正規化成 A、peptide 成 B。

檢視結構：

```bash
# 鏈與殘基（Biopython）
python3 -c "
from Bio import PDB
s = PDB.PDBParser(QUIET=True).get_structure('x', 'demo/sample-receptor.pdb')
print('chains:', [c.id for c in s[0].get_chains()])
for r in s[0]['A']:
    print(r.id[1], r.get_resname())
"

# 或純文字
grep '^ATOM' demo/sample-receptor.pdb | wc -l          # ATOM 行數
grep '^ATOM' demo/sample-receptor.pdb | cut -c22 | sort -u   # 鏈 ID（第 22 欄）
```

---

## 📊 任務配置（真實 schema）

欄位為後端 Pydantic `JobRequest` 定義（**不是** `number_of_runs` /
`glowworms_per_run` / `peptide_flexibility` / `constraints.binding_site` 等舊名）。
標準配置：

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

四種變種的參數對照見 [`README_DEMO.md`](README_DEMO.md#-任務配置對照)。重點：

- `peptide.source` 也可為 `"sequence"`（改填 `"sequence": "LDSTRG"`，省略 `path`）；
  伺服器會以 PyRosetta 建延伸構型。
- `binding_site_residues` 為 `null` 時無約束；**有值時 `docking.swarms` 被忽略**
  （改每殘基一個 swarm）。
- `quick.json` / `flexible.json` 另含 `max_workers` 控制平行度。

---

## 🔄 使用情境

### 1. 本機 API 測試
見 [`README_DEMO.md`](README_DEMO.md#-快速開始本機) 的 curl 流程，或
[`DEMO_TESTING_GUIDE.md`](DEMO_TESTING_GUIDE.md)（curl + Python）。帳密在
`backend/.env`（`DEMO_USERNAME` / `DEMO_PASSWORD`）。

### 2. 生產隧道整合測試
```bash
python3 scripts/integration-test-production.py \
  https://ppdock.biobug.ai \
  --demo demo/demo-job-task-quick.json
```

### 3. 前端演示
開 <https://jong-liu.github.io/protein-peptide-docking-task/> → 登入 → 上傳
`demo/sample-receptor.pdb`、`demo/sample-peptide.pdb`（peptide chain 會自動偵測為 A）
→ 送出 → 看結果。

---

## 📝 自訂與驗證

```bash
# 複製一份改參數
cp demo/demo-job-task.json demo/demo-job-task-custom.json

# 驗證：真實 Pydantic schema（比 json.tool 更嚴，會抓欄位/型別錯誤）
.venv/bin/python scripts/validate-demo-data.py
```

`validate-demo-data.py` 會對每個 spec 跑 `JobRequest(**data)`，PDB 檢查 ATOM 記錄，
manifest 檢查 `job_id` / `status` / `stages` / `artifacts` 必備鍵，輸出：

```
✅ PDB file valid: 47 atoms
✅ Job spec valid: demo-standard (swarms=100, top=9)
✅ Manifest 'demo-quick': status=completed, ...
✅ ALL VALIDATION CHECKS PASSED
```

---

## 📊 預期回傳

送單（`POST /api/jobs`）回傳含 `job_id` 與初始 `status`；完成後 manifest 的頂層鍵為：

```
job_id, created_at, completed_at, input_hash, git_commit, status,
container_digest, tool_versions, artifacts[], stages, warnings, errors,
output_directory
```

真實分數在 report 階段的 `ranked_poses.csv`（`score` / `cluster_id` /
`num_clusters`，源自 `flexpeptide/refinement_scores.json`）。
**沒有** `job_name` / `best_score` / `runtime_seconds` / `top_pose_rmsd` 這類舊欄位。

> ⚠️ demo 的 `decoys_per_pose` 遠低於 Rosetta 建議的 ≥200，結果僅供流程驗證，
> 不作科學結論（manifest 會帶「取樣不足」警告）。

---

## 🆘 故障排除

| 問題 | 原因 | 解法 |
|------|------|------|
| `Chain B not found in peptide` | 樣本是 chain A，spec 卻填 B | `peptide.chain` 填 `"A"`（前端已自動偵測） |
| `json.JSONDecodeError` | spec 格式錯 | `python3 -m json.tool <file>` |
| `400 Bad Request` | 不符 `JobRequest` schema | 跑 `validate-demo-data.py` 看哪欄錯 |
| `401 Unauthorized` | token 過期 | 重新 `/api/login` |
| 任務卡 pending | 引擎 venv 未裝 | 見 `../ENGINES_SETUP.md` |

---

## 📚 相關文件

- [`README_DEMO.md`](README_DEMO.md) — demo 總覽與配置對照
- [`DEMO_TESTING_GUIDE.md`](DEMO_TESTING_GUIDE.md) — curl / Python API 範例
- [`../frontend/README.md`](../frontend/README.md) — 前端輸入頁
- [`../DEPLOY_NAMED_TUNNEL.md`](../DEPLOY_NAMED_TUNNEL.md) — 固定網址部署
- [`../ENGINES_SETUP.md`](../ENGINES_SETUP.md) — 雙引擎 venv
