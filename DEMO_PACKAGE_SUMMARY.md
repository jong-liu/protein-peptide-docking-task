# 📦 Demo 資料包 — 索引

`demo/` 的樣本輸入與預生成結果一覽。詳細說明見
[`demo/README_DEMO.md`](demo/README_DEMO.md)。所有 JSON 皆為真實 `JobRequest`
schema（可被後端 Pydantic 驗證），非示意用假格式。

---

## 檔案清單

| 檔案 | 內容 |
|------|------|
| `demo/sample-receptor.pdb` | Receptor，chain A，6 殘基，47 ATOM |
| `demo/sample-peptide.pdb` | Peptide，chain A，6 殘基，44 ATOM |
| `demo/demo-job-task.json` | 標準配置 |
| `demo/demo-job-task-quick.json` | 快速（CI / 冒煙） |
| `demo/demo-job-task-high-accuracy.json` | 高精度 |
| `demo/demo-job-task-flexible.json` | 柔性肽 |
| `demo/demo-results-manifest.json` | 一次真實 quick 跑完的 manifest |
| `demo/README_DEMO.md` | 總覽與配置對照 ⭐ |
| `demo/DEMO_DATA_USAGE.md` | 檢視 / 修改 / 驗證 |
| `demo/DEMO_TESTING_GUIDE.md` | curl / Python API 範例 |
| `scripts/validate-demo-data.py` | 驗證腳本（真實 schema） |

## 配置對照

| 配置 | swarms | glowworms | steps | retain | decoys | rmsd(Å) | top | binding_site |
|------|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--|
| 標準 | 100 | 10 | 200 | 50 | 1 | 2.5 | 9 | A:3–5,20,21,34,35 |
| quick | 5 | 3 | 20 | 5 | 1 | 3.0 | 3 | 無 |
| high-accuracy | 500 | 20 | 500 | 50 | 10 | 1.5 | 9 | A:3–5,20,21,34,35 |
| flexible | 200 | 15 | 300 | 50 | 3 | 2.5 | 9 | 無 |

> 耗時：quick 本機實測端對端約數十秒；其餘隨 swarms/steps/decoys 與 CPU 成長
> （high-accuracy 最重）。demo 的 `decoys_per_pose` 遠低於 Rosetta 建議 ≥200，
> 結果僅供流程驗證，不作科學結論。

---

## 快速使用

```bash
# 驗證（真實 Pydantic schema + PDB + manifest 必備鍵）
.venv/bin/python scripts/validate-demo-data.py

# 本機 API（帳密見 backend/.env）
.venv/bin/python backend/api_server.py          # 另開終端
# 送單 / 查狀態 / 取結果 的完整指令見 demo/DEMO_TESTING_GUIDE.md

# 線上固定網址（經 Cloudflare + 隧道）
curl -s https://ppdock.biobug.ai/api/health
```

---

## 相關文件

- 部署（固定網址）：[`DEPLOY_NAMED_TUNNEL.md`](DEPLOY_NAMED_TUNNEL.md)
- 前端：[`frontend/README.md`](frontend/README.md)、[`frontend/DEPLOY.md`](frontend/DEPLOY.md)
- 引擎安裝：[`ENGINES_SETUP.md`](ENGINES_SETUP.md)
- 專案藍圖 / 計畫：[`CLAUDE.md`](CLAUDE.md)、[`PROJECT_PLAN.md`](PROJECT_PLAN.md)
