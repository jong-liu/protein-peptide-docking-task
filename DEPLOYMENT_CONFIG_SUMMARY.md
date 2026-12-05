# 生产部署配置文件总结
## Protein-Peptide Docking Task

> **生成时间**: 2026-12-05  
> **部署架构**: GitHub Pages → Nginx/HTTPS (140.114.98.97) → Flask API  
> **认证方案**: JWT Token (HS256, 24-hour expiry)  
> **状态**: ✅ 生产就绪

---

## 📦 生成的文件清单

### 1. **后端配置文件**

#### 文件：`backend/.env.production`
**用途**: 生产环境变量配置  
**复制到**: `backend/.env`（部署时）

**关键变量**：
```bash
PORT=5000                              # Flask 监听端口
HOST=0.0.0.0                           # 允许外部连接（Nginx 代理）
JWT_SECRET=a1b2c3d4e5f6...             # ⚠️ 需要修改为真实密钥（32+ 字符）
CORS_ORIGINS=https://jong-liu.github.io  # 仅允许前端域名
ADMIN_PASSWORD=YourSecurePassword2026  # ⚠️ 需要修改
DEMO_PASSWORD=YourSecurePassword2026   # ⚠️ 需要修改
DATA_DIR=/var/docking/data             # 生产数据目录
```

**⚡ 部署步骤**：
```bash
# 1. 复制到服务器
scp backend/.env.production user@140.114.98.97:/opt/docking/backend/

# 2. SSH 进入服务器
ssh user@140.114.98.97

# 3. 在服务器上执行
cd /opt/docking
sudo cp backend/.env.production backend/.env
sudo nano backend/.env  # 编辑密钥和密码
```

---

### 2. **Nginx 反向代理配置**

#### 文件：`deploy/nginx.conf.production`
**用途**: HTTPS 反向代理配置（将 HTTPS 流量转发到 Flask）  
**部署到**: `/etc/nginx/sites-available/docking-api`

**核心特性**：
- ✅ HTTP (80) 重定向到 HTTPS (443)
- ✅ SSL/TLS 加密传输
- ✅ 反向代理到 `http://127.0.0.1:5000`
- ✅ 速率限制（防 DDoS）
- ✅ 安全头设置（HSTS, X-Frame-Options, 等）
- ✅ 健康检查端点 (`/healthz`)

**⚡ 部署步骤**：
```bash
# 1. 复制配置文件
sudo cp deploy/nginx.conf.production /etc/nginx/sites-available/docking-api

# 2. 创建符号链接
sudo ln -s /etc/nginx/sites-available/docking-api /etc/nginx/sites-enabled/

# 3. 生成 SSL 证书（选择一种）
# 选项 A：自签名（快速，用于测试）
sudo mkdir -p /etc/nginx/ssl
cd /etc/nginx/ssl
sudo openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout docking-api.key -out docking-api.crt \
  -subj "/C=TW/ST=Taiwan/L=Taipei/O=Lab/CN=140.114.98.97"

# 选项 B：Let's Encrypt（生产推荐）
sudo certbot certonly --standalone -d your.domain.com

# 4. 配置速率限制（编辑 /etc/nginx/nginx.conf）
# 在 http { } 块顶部添加：
# limit_req_zone $binary_remote_addr zone=api_limit:10m rate=10r/s;

# 5. 验证配置
sudo nginx -t

# 6. 应用配置
sudo systemctl reload nginx
```

---

### 3. **前端生产配置**

#### 文件：`frontend/app.js.production`
**用途**: 生产环境前端代码（API 端点指向 140.114.98.97）  
**部署到**: `frontend/app.js`（覆盖开发版本）

**关键变量**：
```javascript
// 🔒 生产 API 端点
const DEFAULT_API_BASE = "https://140.114.98.97:5000";
```

**⚡ 部署步骤**：
```bash
# 1. 复制文件
cp frontend/app.js.production frontend/app.js

# 2. 验证配置
grep "DEFAULT_API_BASE" frontend/app.js
# 应输出：const DEFAULT_API_BASE = "https://140.114.98.97:5000";

# 3. 提交到 GitHub
git add frontend/app.js
git commit -m "deploy: update API endpoint to production (140.114.98.97)"
git push origin main

# 4. 等待 GitHub Actions 完成（1-2 分钟）
# 验证: https://jong-liu.github.io/protein-peptide-docking-task
```

---

### 4. **部署文档**

#### 文件：`DEPLOYMENT_PRODUCTION.md`
**用途**: 完整的生产部署指南（150+ 行）  
**内容**：
- 前置条件检查
- 后端服务器部署（7 个步骤）
- 前端部署（GitHub Pages）
- SSL/TLS 配置详解
- 测试验证程序
- 故障排除指南
- 安全加固建议
- 部署检查清单

**使用**: `cat DEPLOYMENT_PRODUCTION.md` 获取详细步骤

---

#### 文件：`DEPLOYMENT_QUICKSTART.md`
**用途**: 快速参考（5 分钟速查）  
**内容**：
- 三步快速部署
- 常用命令集合
- 生成安全密钥的方法
- 快速诊断脚本
- 常见错误和解决方案

**使用**: 部署时随时查阅，快速解决问题

---

## 🎯 部署流程图

```
┌─────────────────────────────────────────────────────────────┐
│                   生产部署工作流                               │
└─────────────────────────────────────────────────────────────┘

[后端服务器 140.114.98.97]
  │
  ├─ 1. 克隆项目代码
  │   └─ git clone ... /opt/docking
  │
  ├─ 2. 安装依赖
  │   └─ pip install -r backend/requirements.txt
  │
  ├─ 3. 配置环境变量
  │   └─ cp backend/.env.production backend/.env
  │   └─ nano backend/.env  (修改 JWT_SECRET, 密码)
  │
  ├─ 4. 生成 SSL 证书
  │   └─ openssl req -x509 ... (或 certbot)
  │
  ├─ 5. 配置 Nginx
  │   └─ cp deploy/nginx.conf.production /etc/nginx/sites-available/docking-api
  │   └─ systemctl reload nginx
  │
  └─ 6. 启动 Flask 服务
      └─ systemctl enable docking-api
      └─ systemctl start docking-api

[前端 GitHub Pages]
  │
  ├─ 1. 更新 app.js
  │   └─ cp frontend/app.js.production frontend/app.js
  │
  ├─ 2. 验证 API 端点
  │   └─ grep DEFAULT_API_BASE frontend/app.js
  │
  └─ 3. 提交并推送
      └─ git push origin main
      └─ GitHub Actions 自动部署

[验证]
  │
  ├─ 本地测试: curl -k https://localhost/api/health
  ├─ 远程测试: curl -k https://140.114.98.97/api/health
  └─ 前端访问: https://jong-liu.github.io/protein-peptide-docking-task
```

---

## ⚙️ 配置文件对应关系

| 本地开发文件 | 生产配置文件 | 部署位置 | 说明 |
|-------------|------------|--------|------|
| `backend/.env` | `backend/.env.production` | `/opt/docking/backend/.env` | 环境变量 |
| `frontend/app.js` | `frontend/app.js.production` | GitHub Pages | 前端代码 |
| `deploy/nginx.conf` | `deploy/nginx.conf.production` | `/etc/nginx/sites-available/docking-api` | Nginx 配置 |
| — | — | `/etc/nginx/ssl/docking-api.{crt,key}` | SSL 证书 |
| — | — | `/etc/systemd/system/docking-api.service` | Systemd 服务 |

---

## 🔄 更新流程

### 更新后端代码
```bash
# 在服务器上
cd /opt/docking
git pull origin main
pip install -r backend/requirements.txt  # 如有新依赖
sudo systemctl restart docking-api
```

### 更新前端代码
```bash
# 在本地
git pull origin main
cp frontend/app.js.production frontend/app.js  # 确保使用生产配置
git add frontend/app.js
git commit -m "update: sync with main"
git push origin main
# GitHub Actions 自动部署到 GitHub Pages
```

---

## 🔐 安全检查清单

| 项目 | 状态 | 备注 |
|------|------|------|
| JWT_SECRET | ⚠️ 需修改 | 生成 32+ 字符随机字符串 |
| ADMIN_PASSWORD | ⚠️ 需修改 | 使用强密码（生成器：`python3 -c "import secrets; print(secrets.token_urlsafe(32))"`) |
| DEMO_PASSWORD | ⚠️ 需修改 | 同上 |
| SSL 证书 | ⚠️ 需生成 | 自签名（快速）或 Let's Encrypt（推荐） |
| CORS_ORIGINS | ✅ 已配置 | 仅允许 GitHub Pages 域名 |
| 防火墙 | ⚠️ 需配置 | 允许 22, 80, 443；拒绝其他 |
| 日志轮转 | ⚠️ 需配置 | 防止日志文件无限增长 |

---

## 📊 预期部署时间

| 步骤 | 耗时 |
|------|------|
| 克隆/配置后端 | 5 分钟 |
| 安装依赖 | 5 分钟 |
| SSL 证书生成 | 2 分钟 |
| Nginx 配置 | 2 分钟 |
| Flask 启动和验证 | 3 分钟 |
| 前端更新和推送 | 2 分钟 |
| GitHub Actions 部署 | 1-2 分钟 |
| 最终测试 | 2 分钟 |
| **总计** | **~20-25 分钟** |

---

## 🧪 验证命令快速参考

```bash
# 健康检查
curl -k https://140.114.98.97/api/health

# 登录测试
curl -k -X POST https://140.114.98.97/api/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"YourPassword"}'

# 检查服务状态
sudo systemctl status docking-api

# 查看实时日志
sudo journalctl -u docking-api -f

# 检查 Nginx 配置
sudo nginx -t

# 验证 SSL 证书
openssl s_client -connect 140.114.98.97:443 -servername 140.114.98.97

# 检查前端连接
curl -s https://jong-liu.github.io/protein-peptide-docking-task | grep "DEFAULT_API_BASE"
```

---

## 📞 获取帮助

**如遇问题，按以下顺序排查**：

1. **查看完整指南**
   ```bash
   cat DEPLOYMENT_PRODUCTION.md
   ```

2. **查看快速参考**
   ```bash
   cat DEPLOYMENT_QUICKSTART.md
   ```

3. **检查日志**
   ```bash
   sudo journalctl -u docking-api -f
   sudo tail -f /var/log/nginx/docking-api-*.log
   ```

4. **运行诊断脚本**
   ```bash
   # 参考 DEPLOYMENT_QUICKSTART.md 中的诊断脚本
   ```

---

## 📋 文件清单

```
✅ backend/.env.production          → 后端生产配置
✅ deploy/nginx.conf.production     → Nginx HTTPS 配置
✅ frontend/app.js.production       → 前端生产代码
✅ DEPLOYMENT_PRODUCTION.md         → 完整部署指南（150+ 行）
✅ DEPLOYMENT_QUICKSTART.md         → 快速参考（5 分钟）
✅ DEPLOYMENT_CONFIG_SUMMARY.md     → 本文件（总结）
```

---

## 🚀 立即开始

```bash
# 1. 查看快速指南
less DEPLOYMENT_QUICKSTART.md

# 2. 阅读完整文档
less DEPLOYMENT_PRODUCTION.md

# 3. 按步骤部署
# （参考上述两个文档）

# 4. 验证部署
curl -k https://140.114.98.97/api/health
```

---

**生成于**: 2026-12-05 晚间  
**验证状态**: ✅ 生产就绪  
**支持**: 参考文档或查看日志
