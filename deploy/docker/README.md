# 🐳 Docker Deployment Guide

Protein-Peptide Docking Platform 的容器化部署方式。

---

## 📋 Overview

本目錄包含：
- `Dockerfile` — 多階段構建（builder + runtime），優化 image 大小
- `docker-compose.yml` — 完整堆疊編排（API + 可選 Nginx reverse proxy）
- `nginx.conf` — Nginx 反向代理配置（速率限制、安全頭、HTTPS）
- `README.md` — 本檔案

---

## 🚀 快速開始（Docker Compose）

### 1️⃣ 準備環境檔案

```bash
cd deploy/docker

# 建立 .env 檔案
cat > .env <<EOF
JWT_SECRET=your-super-secret-key-change-in-production
GH_TOKEN=your-github-token
CORS_ORIGINS=http://localhost:3000,http://localhost
API_PORT=5000
EOF
```

### 2️⃣ 啟動服務

```bash
# 只啟動 API（無 reverse proxy）
docker-compose up -d docking-api

# 或啟動完整堆疊（API + Nginx）
docker-compose --profile with-proxy up -d
```

### 3️⃣ 驗證

```bash
# 檢查服務狀態
docker-compose ps

# 檢查 API 健康狀態
curl http://localhost:5000/api/health

# 查看日誌
docker-compose logs -f docking-api
```

### 4️⃣ 停止服務

```bash
docker-compose down

# 同時清除所有資料
docker-compose down -v
```

---

## 📦 Docker 映像資訊

### Image Details

| 項目 | 值 |
|------|-----|
| **Base** | `python:3.12-slim` |
| **Build Stages** | 2 (builder + runtime) |
| **Final Size** | ~150-200 MB |
| **Non-root User** | `docking-api` |
| **Healthcheck** | ✅ Enabled (30s interval) |
| **Entrypoint** | `python backend/api_server.py` |

### 構建時間 & 大小

```bash
# Build image
docker build -t docking-api:latest deploy/docker/

# 查看映像大小
docker images docking-api:latest

# 預計大小：150-200 MB（相比 ubuntu 基礎大幅減小）
```

---

## 🔧 Volumes & Data Persistence

docker-compose.yml 定義 4 個命名 volumes：

| Volume | 路徑 | 用途 |
|--------|------|------|
| `docking-jobs` | `/data/jobs` | 任務 JSON 存儲 |
| `docking-results` | `/data/results` | 結果 (manifest, PDB, CSV) |
| `docking-users` | `/data/users` | 用戶帳號資料庫 |
| `docking-logs` | `/data/logs` | 應用程式日誌 |

### 備份資料

```bash
# 備份所有 volumes
docker run --rm \
  -v docking-jobs:/data-jobs \
  -v docking-results:/data-results \
  -v docking-users:/data-users \
  -v docking-logs:/data-logs \
  -v $(pwd)/backup:/backup \
  alpine tar czf /backup/docking-data-$(date +%Y%m%d).tar.gz \
    -C / data-jobs data-results data-users data-logs
```

---

## 🌐 Reverse Proxy Setup (Nginx)

預設情況下，API 只在容器內部監聽。要公開存取，使用 Nginx reverse proxy：

### 啟用 Nginx

```bash
# 使用 with-proxy profile 啟動
docker-compose --profile with-proxy up -d
```

**配置**：
- 監聽端口：80（HTTP）/ 443（HTTPS）
- 上游伺服器：`docking-api:5000`
- 速率限制：
  - 一般 API：10 req/s
  - 認證端點：5 req/min
- 安全頭：防 XSS、CSRF、點擊劫持

### 設定 HTTPS

1. **放置 SSL 憑證**：
   ```bash
   mkdir -p deploy/docker/ssl
   cp /path/to/cert.pem deploy/docker/ssl/
   cp /path/to/key.pem deploy/docker/ssl/
   ```

2. **編輯 `nginx.conf`** 取消註解：
   ```nginx
   ssl_certificate /etc/nginx/ssl/cert.pem;
   ssl_certificate_key /etc/nginx/ssl/key.pem;
   ```

3. **重啟 Nginx**：
   ```bash
   docker-compose restart reverse-proxy
   ```

---

## 🔐 環境變數

在 `.env` 或 `docker-compose.yml` 設定：

| 變數 | 預設值 | 說明 |
|------|--------|------|
| `JWT_SECRET` | `change-me-in-production` | JWT 簽章祕密（至少 32 字元） |
| `GH_TOKEN` | `` | GitHub 個人存取令牌 |
| `CORS_ORIGINS` | `http://localhost:3000` | 允許的 CORS 來源（逗號分隔） |
| `API_PORT` | `5000` | 主機端口映射 |
| `PROXY_PORT` | `80` | Nginx HTTP 端口 |
| `PROXY_SSL_PORT` | `443` | Nginx HTTPS 端口 |

---

## 📊 多容器架構

```
┌─────────────────────────────────────┐
│   Docker Compose Network            │
│   (docking-network)                 │
├─────────────────────────────────────┤
│                                     │
│  ┌─────────────────────────────┐   │
│  │  Nginx Reverse Proxy        │   │
│  │  (reverse-proxy container)  │   │
│  │  Port: 80, 443             │   │
│  └────────────┬────────────────┘   │
│               │                     │
│               ↓                     │
│  ┌─────────────────────────────┐   │
│  │  Flask API Server           │   │
│  │  (docking-api container)    │   │
│  │  Port: 5000 (internal only) │   │
│  │  ├─ auth.py                 │   │
│  │  ├─ jobs_manager.py         │   │
│  │  └─ pipeline_runner.py      │   │
│  └─────────────┬───────────────┘   │
│                │                     │
│      ┌─────────┼─────────┐          │
│      ↓         ↓         ↓          │
│  ┌────────┐ ┌──────┐ ┌──────┐      │
│  │ Jobs   │ │Results│ │Users │ Logs│
│  │Volume  │ │Volume │ │Volume │Vol │
│  └────────┘ └──────┘ └──────┘      │
│                                     │
└─────────────────────────────────────┘
```

---

## 🔍 Troubleshooting

### 容器無法啟動

```bash
# 查看完整錯誤
docker-compose logs docking-api

# 檢查環境變數
docker-compose config | grep -A 20 "environment:"
```

### "Connection refused" (Nginx → API)

```bash
# 驗證網路連接性
docker-compose exec docking-api curl http://localhost:5000/api/health

# 檢查 DNS
docker-compose exec reverse-proxy nslookup docking-api
```

### "Permission denied" on volumes

```bash
# 重新設定權限
docker-compose down
docker volume prune  # 謹慎使用 — 會刪除所有未使用 volume
docker-compose up -d
```

### 內存不足

```bash
# 限制容器內存
# 編輯 docker-compose.yml：
# deploy:
#   resources:
#     limits:
#       memory: 2G
#     reservations:
#       memory: 1G
```

---

## 📈 生產部署檢查清單

- [ ] `JWT_SECRET` 已設定為強隨機密碼
- [ ] `GH_TOKEN` 已設定有效
- [ ] `CORS_ORIGINS` 限制為已知網域
- [ ] SSL/HTTPS 已配置
- [ ] 備份策略就位
- [ ] 日誌監控已設定
- [ ] 資源限制已設定（內存、CPU）
- [ ] 健康檢查確認正常
- [ ] Firewall 規則已設定

---

## 🔄 更新與維護

### 更新應用程式碼

```bash
# 拉取最新代碼
git pull origin main

# 重新構建 image
docker-compose build --no-cache docking-api

# 重啟服務
docker-compose up -d
```

### 檢查容器狀態

```bash
# 實時監控
docker stats docking-api reverse-proxy

# 檢查日誌
docker-compose logs -f --tail=100
```

### 清理資源

```bash
# 移除未使用 image
docker image prune -a

# 移除未使用 volumes（謹慎）
docker volume prune

# 移除停止的容器
docker container prune
```

---

## 📚 進階用法

### 本機開發（無 Nginx）

```bash
docker-compose up -d docking-api
# 訪問 http://localhost:5000/api/health
```

### 生產部署（含 Nginx + SSL）

```bash
# 1. 準備 SSL 憑證
mkdir -p deploy/docker/ssl
cp /path/to/cert.pem deploy/docker/ssl/
cp /path/to/key.pem deploy/docker/ssl/

# 2. 編輯 nginx.conf 取消註解 SSL 設定

# 3. 啟動完整堆疊
docker-compose --profile with-proxy up -d
```

### 自定義 Network

```bash
# 使用外部 network（與其他容器共享）
docker network create shared-network

# 編輯 docker-compose.yml：
# networks:
#   docking-network:
#     external: true
#     name: shared-network
```

---

## 📞 Support

- **Repository**: https://github.com/jong-liu/protein-peptide-docking-task
- **Issues**: https://github.com/jong-liu/protein-peptide-docking-task/issues
- **Docker Hub**: (future)
