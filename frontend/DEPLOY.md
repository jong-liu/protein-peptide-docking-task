# 前端部署：GitHub Pages 入口 + 本機後端（隧道）

前端是純靜態頁面，發佈在 GitHub Pages；它透過使用者在 UI 填入的 **API base**
連到後端。後端（Flask + 真實 LightDock/FlexPepDock 引擎）跑在本機，用
cloudflared / ngrok 隧道取得一個公開 HTTPS 網址——與 kif2c 相同的模式。

```
GitHub Pages (靜態前端, https)
      │  Authorization: Bearer <JWT>
      ▼
cloudflared/ngrok 隧道 (https)  ──►  本機 Flask 後端 :5000
                                          └─► build_default_dag() 真實引擎
                                              (.venv-engine / .venv-rosetta)
```

## 一次性設定

### 1. 開啟 GitHub Pages（👤 你操作一次）
Repo → Settings → Pages → Build and deployment → **Source: GitHub Actions**。
之後每次 push 動到 `frontend/**`，`.github/workflows/pages.yml` 會自動發佈。
入口網址：`https://jong-liu.github.io/protein-peptide-docking-task/`

### 2. 準備後端環境
後端要能呼叫兩個引擎 venv（見 `ENGINES_SETUP.md`）：
`.venv-engine`（LightDock）與 `.venv-rosetta`（PyRosetta）。

## 每次啟動

### A. 啟動後端（CORS 要放行 Pages 來源）
```bash
cd protein_peptide_docking_task
# .env.production 已含 CORS_ORIGINS=https://jong-liu.github.io
cp backend/.env.production backend/.env   # 或自行設定
.venv/bin/python backend/api_server.py    # 監聽 :5000
```
> 若自己設 `CORS_ORIGINS`，務必包含 `https://jong-liu.github.io`，
> 否則瀏覽器會擋下跨來源請求。

### B. 開隧道，取得公開 HTTPS 網址
```bash
cloudflared tunnel --url http://localhost:5000
# 或： ngrok http 5000
```
記下它印出的 `https://xxxx.trycloudflare.com`。

### C. 在前端填入 API base
打開 Pages 入口 → 右上「API Base」欄 → 貼上隧道的 **https** 網址 → 儲存
（存在 localStorage `ppdock_api_base`，下次免填）。接著登入
（預設帳號見 `backend/.env`）即可送單、看結果。

## 常見踩坑

| 症狀 | 原因 | 解法 |
|------|------|------|
| 請求被瀏覽器擋、console 報 Mixed Content | Pages 是 https，API base 填了 `http://` | 隧道一定用 **https** 網址；`http://localhost:5000` 只能本機測試 |
| CORS error | 後端未放行 Pages 來源 | `CORS_ORIGINS` 要含 `https://jong-liu.github.io` |
| 送單後一直 pending | 後端未接到引擎 venv | 照 `ENGINES_SETUP.md` 裝 `.venv-engine` / `.venv-rosetta` |
| 隧道網址每次重開就變 | cloudflared 臨時隧道特性 | 重貼新網址，或改用具名 cloudflared tunnel 綁固定網域 |

## 本機純前端預覽（不連後端）
直接用瀏覽器開 `frontend/index.html`，API base 預設 `http://localhost:5000`；
需要後端在本機 :5000 才有資料。
