# 🧪 Demo API 測試指南

用 demo 樣本對後端做端對端測試（curl + Python）。配置總覽見
[`README_DEMO.md`](README_DEMO.md)。

> 帳密在 `backend/.env`（`DEMO_USERNAME` / `DEMO_PASSWORD`）——下方以
> `<demo_user>` / `<demo_pass>` 代稱，勿把真實密碼寫進文件或 commit。

---

## 任務配置

直接用 repo 內的真實 spec 檔（皆符合 `JobRequest` schema）：

| 檔案 | 用途 |
|------|------|
| `demo/demo-job-task-quick.json` | 最快，CI / 冒煙（swarms=5, steps=20, top=3） |
| `demo/demo-job-task.json` | 標準 |
| `demo/demo-job-task-high-accuracy.json` | 高精度 |
| `demo/demo-job-task-flexible.json` | 柔性肽 |

欄位對照見 [`README_DEMO.md`](README_DEMO.md#-任務配置對照)。

---

## 使用 curl

```bash
# 1. 登入取 token
TOKEN=$(curl -s -X POST http://localhost:5000/api/login \
  -H "Content-Type: application/json" \
  -d '{"username":"<demo_user>","password":"<demo_pass>"}' \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['token'])")

# 2. 送出任務（用真實 spec 檔）
JOB_ID=$(curl -s -X POST http://localhost:5000/api/jobs \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d @demo/demo-job-task-quick.json \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['job_id'])")

# 3. 查狀態
curl -s http://localhost:5000/api/jobs/$JOB_ID \
  -H "Authorization: Bearer $TOKEN" | python3 -m json.tool

# 4. 取結果（完成後）
curl -s http://localhost:5000/api/results/$JOB_ID \
  -H "Authorization: Bearer $TOKEN" | python3 -m json.tool
```

`/api/results/<id>` 回傳 `{job_id, status, manifest, files, download_url}`：
`manifest` 是完整 run manifest，`files` 是可下載的產物清單，
單檔以 `GET /api/download/<id>/<file>` 下載。

---

## 使用 Python

```python
import json, time, requests

BASE_URL = "http://localhost:5000"
CREDS = {"username": "<demo_user>", "password": "<demo_pass>"}

# 1. 登入
token = requests.post(f"{BASE_URL}/api/login", json=CREDS).json()["token"]
headers = {"Authorization": f"Bearer {token}"}

# 2. 載入真實 spec 並送出
with open("demo/demo-job-task-quick.json") as f:
    job_config = json.load(f)
job_id = requests.post(f"{BASE_URL}/api/jobs", json=job_config, headers=headers).json()["job_id"]
print(f"✅ Job submitted: {job_id}")

# 3. 輪詢
for _ in range(120):
    status = requests.get(f"{BASE_URL}/api/jobs/{job_id}", headers=headers).json()["status"]
    print("status:", status)
    if status in ("completed", "failed"):
        break
    time.sleep(2)

# 4. 結果
if status == "completed":
    results = requests.get(f"{BASE_URL}/api/results/{job_id}", headers=headers).json()
    print(f"✅ {len(results['files'])} result files")
    print("manifest status:", results["manifest"]["status"])
```

---

## 驗證檢查清單

```bash
# 1️⃣ 後端健康
curl -s http://localhost:5000/api/health        # {"status":"ok","version":"1.0.0"}

# 2️⃣ 登入（帳密見 backend/.env）
curl -s -X POST http://localhost:5000/api/login \
  -H "Content-Type: application/json" \
  -d '{"username":"<demo_user>","password":"<demo_pass>"}'

# 3️⃣ demo 資料（含真實 schema 驗證）
.venv/bin/python scripts/validate-demo-data.py

# 4️⃣ 線上固定網址（經 Cloudflare + 隧道）
curl -s https://ppdock.biobug.ai/api/health
```

---

## 相關文件
- [`README_DEMO.md`](README_DEMO.md) — demo 總覽與配置對照
- [`DEMO_DATA_USAGE.md`](DEMO_DATA_USAGE.md) — 檢視 / 修改 / 驗證
- [`../DEPLOY_NAMED_TUNNEL.md`](../DEPLOY_NAMED_TUNNEL.md) — 固定網址部署
