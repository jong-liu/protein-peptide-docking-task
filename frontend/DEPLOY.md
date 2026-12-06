# 前端部署：GitHub Pages 入口 + 本機後端（固定網址）

前端是純靜態頁面，發佈在 GitHub Pages。它連到的後端網址**已寫死在 `app.js`**
（`DEFAULT_API_BASE`），不再由使用者在 UI 填——登入頁的「後端 API 設定」欄位已移除。

- 入口（Pages）：<https://jong-liu.github.io/protein-peptide-docking-task/>
- 後端固定網址：<https://ppdock.biobug.ai>（cloudflared **具名隧道** + systemd 常駐）

```
GitHub Pages (靜態前端, https)
      │  Authorization: Bearer <JWT>
      ▼
cloudflared 具名隧道 → https://ppdock.biobug.ai  ──►  本機 Flask 後端 :5000
                                                        └─► build_default_dag() 真實引擎
                                                            (.venv-engine / .venv-rosetta)
```

## 後端常駐部署（固定網址）

完整步驟（具名隧道建立、`config.yml` 範本、systemd unit、linger、驗證、踩坑）
見 **[`../DEPLOY_NAMED_TUNNEL.md`](../DEPLOY_NAMED_TUNNEL.md)**。重點：

- 後端 + 隧道由兩個 user systemd 服務常駐（`ppdock-api` / `ppdock-tunnel`，
  `Restart=always` + linger）——關 session、重開機都會自動續跑。
- 日常只需：`systemctl --user restart ppdock-api.service`（改完後端程式後）。

## Pages 設定（一次性，👤 你操作）

Repo → Settings → Pages → Build and deployment → **Source: GitHub Actions**。
之後每次 push 動到 `frontend/**`，`.github/workflows/pages.yml` 會自動發佈。

## 換後端網址時

網址寫死在 `frontend/app.js` 的 `DEFAULT_API_BASE`，以及 `frontend/results.html`
的 `apiBase()`。若未來換網域，這兩處要一起改，push 後 Pages 重新部署。

## 本機／開發測試（連本機後端）

因為 API base 已寫死成 `https://ppdock.biobug.ai`，純開瀏覽器不會自動連 localhost。
要對**本機後端**測試有兩種做法：

```bash
# 1. 後端（127.0.0.1:5000）
.venv/bin/python backend/api_server.py

# 2a. 直接用線上固定網址測（最省事）：
#     確認 ppdock-api / ppdock-tunnel 在跑，開 Pages 入口即可。

# 2b. 想完全離線對本機後端：暫時把 app.js 的 DEFAULT_API_BASE 改成
#     "http://localhost:5000"，再起靜態伺服器（勿 commit 此暫改）：
cd frontend && python3 -m http.server 8778 --bind 127.0.0.1
#     開 http://127.0.0.1:8778/index.html；port 必須在後端 CORS_ORIGINS 內
#     （預設含 8777/8778；8777 常被 kif2c 佔用，故預設 8778）。
```

## 常見踩坑

| 症狀 | 原因 | 解法 |
|------|------|------|
| 請求被瀏覽器擋、console 報 Mixed Content | Pages 是 https，後端網址卻是 `http://` | 線上一律用 https（`ppdock.biobug.ai`）；`http://localhost` 只用於本機離線測試 |
| CORS error | 後端未放行 Pages 來源 | `ppdock-api.service` 的 `CORS_ORIGINS` 要含 `https://jong-liu.github.io`（見 DEPLOY_NAMED_TUNNEL.md） |
| 送單後一直 pending | 後端未接到引擎 venv | 照 `../ENGINES_SETUP.md` 裝 `.venv-engine` / `.venv-rosetta` |
| 公開網址連不上 | 隧道／後端服務沒起來 | `systemctl --user status ppdock-api ppdock-tunnel`；見 DEPLOY_NAMED_TUNNEL.md |
