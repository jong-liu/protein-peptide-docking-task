# 🧪 Integration Testing Guide

Protein-Peptide Docking Platform 的整合測試（前後端連接驗證）。

---

## 📋 Overview

整合測試驗證完整的工作流程：
- 使用者註冊 & 認證 (JWT)
- 任務提交
- 任務狀態追蹤
- 結果查詢
- 管理員操作

**測試方式**：
1. **pytest** — 自動化單元測試（推薦開發用）
2. **curl/bash** — 手動 HTTP 測試（無依賴）

---

## 🚀 快速開始

### 方式 1：Pytest（自動化）

```bash
# 1️⃣ 安裝測試依賴
pip install pytest pytest-cov

# 2️⃣ 啟動 API 伺服器（在另一個終端）
python backend/api_server.py

# 3️⃣ 運行整合測試
pytest tests/test_api_integration.py -v

# 4️⃣ 查看覆蓋率
pytest tests/test_api_integration.py --cov=backend --cov-report=html
```

**預期輸出**：
```
tests/test_api_integration.py::TestHealth::test_health_check PASSED
tests/test_api_integration.py::TestAuthentication::test_admin_login PASSED
tests/test_api_integration.py::TestJobSubmission::test_submit_job_valid PASSED
...
======================== 20 passed in 2.34s ========================
```

### 方式 2：Curl/Bash（無依賴）

```bash
# 1️⃣ 啟動 API 伺服器
python backend/api_server.py

# 2️⃣ 在另一個終端運行測試腳本
bash scripts/test-api.sh http://localhost:5000 admin

# 3️⃣ 查看結果
```

**預期輸出**：
```
📋 Suite 1: Health & Public Endpoints
[*] Testing: Health check
[✓] Health check (HTTP 200)

📋 Suite 2: Authentication
[*] Testing: Admin login
[✓] Admin login (HTTP 200)
[✓] Extracted admin token: eyJhbGciOiJIUzI1NiIsIn...

...

📊 Test Results
════════════════════════════════════════════════════════════════
✓ Passed: 20
✗ Failed: 0
════════════════════════════════════════════════════════════════
✅ All tests passed!
```

---

## 📂 測試檔案結構

完整測試套件共 **13 個檔案、208 個測試**（`pytest` 全跑約 20 秒）：

```
tests/
├── conftest.py                 # Pytest fixtures (全域)
├── test_schema.py             # Pydantic JobRequest 驗證
├── test_cli.py                # CLI 命令 (validate / dry-run / run)
├── test_dag.py                # DAG 組裝與 dry-run
├── test_receptor.py          # Receptor 前處理
├── test_pdb_utils.py         # PDB 正規化 / normalize_complex
├── test_lightdock.py         # LightDock adapter
├── test_flexpepdock_adapter.py # FlexPepDock (PyRosetta) adapter
├── test_flexpeptide.py       # Refinement 階段
├── test_clustering.py        # RMSD clustering
├── test_integration.py       # Top9 selection + report generation
├── test_uploads.py           # 上傳路徑安全 (resolve_input_path)
├── test_api_uploads.py       # /api/upload 端點
└── test_api_integration.py   # API 端點整合 (登入/註冊/送單/結果)

scripts/
└── test-api.sh               # 手動 HTTP 測試 (curl)
```

全套件執行：`pytest`（或 `.venv/bin/python -m pytest`）。

---

## 🧪 測試涵蓋範圍

### Suite 1: Health & Public Endpoints
- ✅ `/api/health` — 健康檢查

### Suite 2: Authentication
- ✅ `POST /api/login` — 管理員登入
- ✅ `POST /api/login` — 無效認證
- ✅ `POST /api/register` — 新使用者註冊
- ✅ `POST /api/register` — 重複使用者名稱
- ✅ `POST /api/register` — 弱密碼

### Suite 3: User Approval & Login
- ✅ `POST /api/admin/users/<u>/approve` — 使用者核准
- ✅ 核准後登入

### Suite 4: Job Submission
- ✅ `POST /api/jobs` — 有效任務提交
- ✅ `POST /api/jobs` — 缺少必要欄位
- ✅ `POST /api/jobs` — 未認證請求

### Suite 5: Job Status & History
- ✅ `GET /api/jobs/<id>` — 任務詳情
- ✅ `GET /api/jobs` — 任務列表
- ✅ `GET /api/jobs` — 不存在的任務 (404)

### Suite 6: Access Control
- ✅ 未經認證存取任務
- ✅ 非管理員存取管理員端點 (403)

### Suite 7: Admin Operations
- ✅ `GET /api/admin/users` — 列出所有使用者

---

## 🔍 詳細測試說明

### 測試 1：健康檢查

```bash
curl http://localhost:5000/api/health
```

**預期**：
```json
{"status": "ok", "version": "1.0.0"}
```

### 測試 2：管理員登入

```bash
curl -X POST http://localhost:5000/api/login \
  -H "Content-Type: application/json" \
  -d '{"username": "admin", "password": "admin"}'
```

**預期**：
```json
{
  "token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "username": "admin",
  "role": "admin"
}
```

### 測試 3：用戶註冊

```bash
curl -X POST http://localhost:5000/api/register \
  -H "Content-Type: application/json" \
  -d '{
    "username": "newuser",
    "email": "new@example.com",
    "password": "securepass123"
  }'
```

**預期**：
```json
{
  "message": "Registration submitted, awaiting admin approval"
}
```

### 測試 4：任務提交

```bash
# 1️⃣ 先登入取得 token
TOKEN=$(curl -s -X POST http://localhost:5000/api/login \
  -H "Content-Type: application/json" \
  -d '{"username": "admin", "password": "admin"}' | jq -r '.token')

# 2️⃣ 提交任務
curl -X POST http://localhost:5000/api/jobs \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "receptor": {
      "source": "sequence",
      "sequence": "MVHLTPEEKS",
      "chain": "A"
    },
    "peptide": {
      "source": "sequence",
      "sequence": "RPKLGYAA",
      "chain": "B"
    },
    "docking": {
      "swarms": 10,
      "glowworms": 5,
      "steps": 100
    },
    "output": {
      "top_complexes": 9
    }
  }'
```

**預期**：
```json
{
  "job_id": "job_1701xxx",
  "status": "pending"
}
```

### 測試 5：查詢任務狀態

```bash
TOKEN="your-token-here"
JOB_ID="job_1701xxx"

curl http://localhost:5000/api/jobs/$JOB_ID \
  -H "Authorization: Bearer $TOKEN"
```

**預期**：
```json
{
  "job_id": "job_1701xxx",
  "status": "pending",
  "user_id": "testuser",
  "created_at": "2026-12-05T...",
  "updated_at": "2026-12-05T..."
}
```

---

## 🔧 環境設定

### .env 設定

```bash
# backend/.env
JWT_SECRET=your-secret-key-at-least-32-chars
GH_TOKEN=your-github-token
CORS_ORIGINS=http://localhost:3000,http://localhost
PORT=5000
HOST=127.0.0.1
JOBS_DIR=./jobs
RESULTS_DIR=./results
DATA_DIR=./backend/data
LOGS_DIR=./logs
```

### 本機虛擬環境

```bash
python -m venv .venv
source .venv/bin/activate  # Linux/Mac
# 或 .venv\Scripts\activate (Windows)

pip install -r backend/requirements.txt
pip install pytest pytest-cov
```

---

## 🐛 故障排除

### 連線被拒 (Connection refused)

```bash
# 確認 API 伺服器正在運行
curl http://localhost:5000/api/health

# 如果失敗，啟動伺服器
python backend/api_server.py
```

### 認證失敗 (401)

```bash
# 檢查 JWT token 是否過期
# 重新登入取得新 token

curl -X POST http://localhost:5000/api/login \
  -H "Content-Type: application/json" \
  -d '{"username": "admin", "password": "admin"}'
```

### 任務提交失敗 (400)

```bash
# 檢查 job spec 格式
# 必要欄位：receptor, peptide, docking, output

curl -X POST http://localhost:5000/api/jobs \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '@- ' << 'EOF'
{
  "receptor": {"source": "sequence", "sequence": "MVHLTPEEKS"},
  "peptide": {"source": "sequence", "sequence": "RPKLGYAA"},
  "docking": {"swarms": 10, "glowworms": 5, "steps": 100},
  "output": {"top_complexes": 9}
}
EOF
```

---

## 📊 測試報告

### 生成覆蓋率報告

```bash
pytest tests/test_api_integration.py --cov=backend --cov-report=html

# 開啟 HTML 報告
open htmlcov/index.html  # Mac
xdg-open htmlcov/index.html  # Linux
start htmlcov/index.html  # Windows
```

### CI/CD 整合

在 GitHub Actions 中運行測試：

```yaml
# .github/workflows/docking.yml
- name: Run integration tests
  run: pytest tests/test_api_integration.py -v
```

---

## 📚 相關文件

- [API Server 文檔](../backend/api_server.py)
- [前端應用](../frontend/app.js)
- [部署指南](../deploy/)
- [CLI 文檔](../src/peptide_docking/cli.py)

---

## ✅ 檢查清單

在部署前，確認所有測試都通過：

- [ ] 健康檢查 ✅
- [ ] 認證流程 ✅
- [ ] 任務提交 ✅
- [ ] 任務查詢 ✅
- [ ] 存取控制 ✅
- [ ] 管理員操作 ✅
- [ ] 錯誤處理 ✅
- [ ] 覆蓋率 > 80% ✅

---

## 🚀 下一步

整合測試完成後：
1. ✅ 提交 git commit
2. ✅ 推送到 GitHub
3. ⏳ 觀察 GitHub Actions CI 結果
4. ⏳ 準備上線部署

