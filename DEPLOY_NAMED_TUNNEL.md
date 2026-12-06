# 常駐部署：cloudflared 具名隧道 + systemd

本文件記錄本專案**固定公開網址**的完整部署方式，讓換機器或重灌系統時可照步驟復原。

- **固定公開網址**：<https://ppdock.biobug.ai>
- **資料流**：GitHub Pages 前端（`https://jong-liu.github.io/protein-peptide-docking-task/`）
  → Cloudflare 邊緣 → cloudflared 具名隧道 → 本機後端 `http://localhost:5000`
  → 本機跑完 LightDock + FlexPepDock → 結果沿原路回傳前端顯示。
- **為什麼用具名隧道**：不需要公開 IP、不需開防火牆入站埠；網址固定（不像 quick tunnel
  每次換隨機網址）；本機服務主動對外建立隧道連線。

> ⚠️ **這些設定檔在 repo 外**（`~/.cloudflared/`、`~/.config/systemd/user/`），
> 且其中 `*.json`（隧道憑證）與 `cert.pem`（帳號憑證）是**機密，絕不可進 repo**。
> 本文件只記「如何重建」與「非機密範本」。

---

## 0. 前置需求

| 項目 | 說明 |
|------|------|
| Cloudflare 帳號 | 免費方案即可 |
| 網域（zone） | 本專案用 `biobug.ai`（在 Cloudflare Registrar 購入並託管 DNS） |
| `cloudflared` | 本機裝 `/usr/local/bin/cloudflared`（目前 `2026.9.3`） |
| 後端可跑 | `.venv`（Python 3.14）＋ `backend/api_server.py` 能在 `127.0.0.1:5000` 起來 |
| systemd user + linger | 服務開機自動起、登出不被殺 |

安裝 cloudflared（Linux amd64）：

```bash
curl -L -o /tmp/cloudflared \
  https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64
sudo install -m 0755 /tmp/cloudflared /usr/local/bin/cloudflared
cloudflared --version
```

---

## 1. 登入並建立具名隧道（一次性）

```bash
# (1) 瀏覽器授權，產生 ~/.cloudflared/cert.pem（帳號憑證，機密）
cloudflared tunnel login

# (2) 建立具名隧道，產生 ~/.cloudflared/<TUNNEL_ID>.json（隧道憑證，機密）
cloudflared tunnel create ppdock

# (3) 把子網域 CNAME 指向此隧道（在 Cloudflare DNS 自動建 proxied CNAME）
cloudflared tunnel route dns ppdock ppdock.biobug.ai

# 確認
cloudflared tunnel list
```

> 目前的隧道 id 為 `3a9ab94b-3121-4635-8852-b1e8cf824363`。
> 重建時會產生**新的 id**，記得同步更新下方 `config.yml` 的 `tunnel` 與 `credentials-file`。

---

## 2. `~/.cloudflared/config.yml`（非機密範本）

```yaml
tunnel: <TUNNEL_ID>
credentials-file: /home/<user>/.cloudflared/<TUNNEL_ID>.json

# QUIC/UDP 7844 在本主機被擋；強制 http2（走 TCP），否則隧道註冊不上
# （Cloudflare Error 1033）。這是本機必需，不是通用設定。
protocol: http2
no-autoupdate: true

ingress:
  - hostname: ppdock.biobug.ai
    service: http://localhost:5000
  - service: http_status:404
```

本機實際值：`tunnel: 3a9ab94b-3121-4635-8852-b1e8cf824363`，
`credentials-file: /home/jong/.cloudflared/3a9ab94b-3121-4635-8852-b1e8cf824363.json`。

---

## 3. systemd user 服務（兩個，常駐）

### 3a. `~/.config/systemd/user/ppdock-api.service` — 後端 Flask

```ini
[Unit]
Description=Protein-Peptide Docking API (Flask backend, :5000)
Documentation=https://github.com/jong-liu/protein-peptide-docking-task
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/home/jong/protein_peptide_docking_task
# CORS 必須放行 GitHub Pages 前端。設在這裡（而非只在 .env）以確保一定存在；
# app 的 load_dotenv() 不會覆蓋已設好的環境變數。
Environment=CORS_ORIGINS=https://jong-liu.github.io,http://localhost:8777,http://127.0.0.1:8777,http://localhost:8778,http://127.0.0.1:8778
ExecStart=/home/jong/protein_peptide_docking_task/.venv/bin/python /home/jong/protein_peptide_docking_task/backend/api_server.py
Restart=always
RestartSec=5
KillSignal=SIGTERM
TimeoutStopSec=30
SyslogIdentifier=ppdock-api

[Install]
WantedBy=default.target
```

> 後端的 `JWT_SECRET`、帳號密碼等機密放在 `backend/.env`（已 gitignore，**絕不進 repo**）。
> `.env` 由 app 的 `load_dotenv()` 載入；`load_dotenv` **不覆蓋**已設好的環境變數，
> 所以上面 systemd 的 `Environment=CORS_ORIGINS` 會勝出。

### 3b. `~/.config/systemd/user/ppdock-tunnel.service` — cloudflared 隧道

```ini
[Unit]
Description=ppdock cloudflared named tunnel -> ppdock.biobug.ai (localhost:5000)
Documentation=https://github.com/jong-liu/protein-peptide-docking-task
After=network-online.target ppdock-api.service
Wants=network-online.target ppdock-api.service

[Service]
Type=simple
# 使用 ~/.cloudflared/config.yml（tunnel id、credentials-file、protocol: http2、
# ingress ppdock.biobug.ai -> http://localhost:5000）。
ExecStart=/usr/local/bin/cloudflared tunnel run ppdock
Restart=always
RestartSec=5
SyslogIdentifier=ppdock-tunnel

[Install]
WantedBy=default.target
```

---

## 4. 啟用（一次性）

```bash
# 讓 user 服務在登出／重開機後仍續跑
sudo loginctl enable-linger "$USER"

systemctl --user daemon-reload
systemctl --user enable --now ppdock-api.service
systemctl --user enable --now ppdock-tunnel.service

# 確認
systemctl --user is-active ppdock-api.service ppdock-tunnel.service   # 兩個都該是 active
loginctl show-user "$USER" -p Linger                                  # Linger=yes
```

---

## 5. 驗證

```bash
# 後端本機健康檢查
curl -s http://localhost:5000/api/health

# 公開網址健康檢查（走 Cloudflare + 隧道）
curl -s https://ppdock.biobug.ai/api/health

# CORS preflight（模擬 GitHub Pages 前端）
curl -s -o /dev/null -w "%{http_code}\n" -X OPTIONS \
  -H "Origin: https://jong-liu.github.io" \
  -H "Access-Control-Request-Method: POST" \
  https://ppdock.biobug.ai/api/login
```

全綠後，從 Pages 前端登入 → 上傳 → 送 job 應能端對端跑完。

---

## 6. 日常操作

```bash
# 看狀態 / 日誌
systemctl --user status ppdock-api.service ppdock-tunnel.service
journalctl --user -u ppdock-api.service -f
journalctl --user -u ppdock-tunnel.service -f

# 改程式後重啟後端
systemctl --user restart ppdock-api.service

# 改 config.yml 後重啟隧道
systemctl --user restart ppdock-tunnel.service
```

---

## 7. 踩坑筆記（重建時會遇到）

| 症狀 | 原因 | 解法 |
|------|------|------|
| 隧道起不來、Cloudflare **Error 1033** | 本主機 QUIC/UDP 7844 被擋 | `config.yml` 加 `protocol: http2`（走 TCP） |
| 新網址 TLS 握手失敗（alert 552） | 全新 zone 的 Universal SSL 邊緣憑證還在簽發（約數分鐘～15 分） | 等它簽好；非設定錯誤 |
| 本機 `curl https://ppdock.biobug.ai` 不通，但 1.1.1.1 查得到 | 本機 resolver 對新 CNAME 有負快取 | 用 `curl --resolve ppdock.biobug.ai:443:<CF_IP>` 測，或等快取過期 |
| 快速試隧道時 `cloudflared` 回 **429** | 短時間反覆建/刪 quick tunnel 觸發限流 | 拉開重試間隔；具名隧道不受此影響 |

---

## 8. ⚠️ 共用機器注意（不要誤動別的專案）

本機另有兩個獨立專案的對外服務，**勿停、勿改、勿刪**：

- **kif2c**：`kif2c-api.service` / `kif2c-tunnel.service`（:8000）
- **PL-Dock**：`ngrok.service` → :8443（ngrok 免費單端點已被它佔用，故本專案才改用 cloudflared）

操作時務必帶上 `ppdock-` 前綴的服務名，避免用 `pkill` / 廣域比對誤殺同類程序。

---

## 9. 機密清單（永不進 repo）

- `~/.cloudflared/cert.pem`（Cloudflare 帳號憑證）
- `~/.cloudflared/<TUNNEL_ID>.json`（隧道憑證）
- `backend/.env`（`JWT_SECRET`、帳號密碼）

`~/.cloudflared/config.yml` 本身不含機密（僅指向上述檔案路徑），可照第 2 節範本重建。
