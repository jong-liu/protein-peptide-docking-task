# Production Deployment Guide
## Protein-Peptide Docking Task

> **架构**：GitHub Pages (前端) → Nginx/HTTPS (反向代理) → Flask API (5000) → 计算后端
> **服务器**：140.114.98.97 | **认证**：JWT Token (HS256) | **前端**：https://jong-liu.github.io/protein-peptide-docking-task

---

## 📋 目录

1. [前置条件](#前置条件)
2. [后端服务器部署（140.114.98.97）](#后端服务器部署)
3. [前端部署（GitHub Pages）](#前端部署github-pages)
4. [SSL/TLS 配置](#ssltls-配置)
5. [测试验证](#测试验证)
6. [故障排除](#故障排除)
7. [安全加固](#安全加固)

---

## 前置条件

### 后端服务器（140.114.98.97）
- [ ] Python 3.11+ 已安装
- [ ] pip / uv 包管理器
- [ ] Nginx 已安装
- [ ] 防火墙规则：允许 HTTP (80) 和 HTTPS (443)
- [ ] sudo 权限

### 前端（GitHub Pages）
- [ ] GitHub 账户
- [ ] 项目已 fork 或 push 到 GitHub
- [ ] GitHub Pages 已启用

---

## 后端服务器部署

### 1️⃣ 连接到服务器

```bash
ssh user@140.114.98.97
# 或通过堡垒机
ssh -J jumphost@gateway user@140.114.98.97
```

### 2️⃣ 克隆/更新项目代码

```bash
cd /opt
sudo git clone https://github.com/jong-liu/protein-peptide-docking-task.git docking
cd docking
```

如果已存在，更新代码：
```bash
cd /opt/docking
sudo git pull origin main
```

### 3️⃣ 安装依赖

```bash
# 创建虚拟环境
cd /opt/docking
python3.11 -m venv venv
source venv/bin/activate

# 安装依赖
pip install --upgrade pip
pip install -r backend/requirements.txt
```

### 4️⃣ 配置环境变量

**复制生产配置**：
```bash
sudo cp backend/.env.production backend/.env
```

**编辑配置文件**（使用 nano/vim）：
```bash
sudo nano backend/.env
```

**修改以下内容**：
```bash
# 1. 更改 JWT_SECRET（使用真正的随机密钥）
JWT_SECRET=$(python3 -c "import secrets; print(secrets.token_hex(32))")
echo "Generated JWT_SECRET: $JWT_SECRET"

# 2. 更改管理员密码
ADMIN_PASSWORD=YourStrongAdminPassword2026

# 3. 更改演示用户密码
DEMO_PASSWORD=YourStrongDemoPassword2026

# 4. 配置数据目录
DATA_DIR=/var/docking/data
JOBS_DIR=/var/docking/jobs
RESULTS_DIR=/var/docking/results
LOGS_DIR=/var/docking/logs
```

**创建数据目录**：
```bash
sudo mkdir -p /var/docking/{data,jobs,results,logs}
sudo chown $USER:$USER /var/docking
chmod 755 /var/docking/*
```

### 5️⃣ 配置 Nginx（HTTPS 反向代理）

**A. 生成 SSL 证书**（选择一种）

**选项 1：自签名证书（开发/测试）**
```bash
sudo mkdir -p /etc/nginx/ssl
cd /etc/nginx/ssl

# 生成 2048-bit RSA 私钥和自签名证书（365天有效）
sudo openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout docking-api.key \
  -out docking-api.crt \
  -subj "/C=TW/ST=Taiwan/L=Taipei/O=Lab/CN=140.114.98.97"

sudo chmod 600 docking-api.key
sudo chmod 644 docking-api.crt
```

**选项 2：Let's Encrypt（生产推荐）**
```bash
# 安装 certbot
sudo apt update && sudo apt install -y certbot python3-certbot-nginx

# 获取证书（使用 IP 需要 DNS 配置，或使用 DNS-01 challenge）
# 如果只有 IP，使用自签名或配置反向 DNS
sudo certbot certonly --standalone -d your.domain.com
```

**B. 配置 Nginx**

```bash
# 复制 nginx 配置
sudo cp deploy/nginx.conf.production /etc/nginx/sites-available/docking-api

# 创建符号链接
sudo ln -s /etc/nginx/sites-available/docking-api /etc/nginx/sites-enabled/

# 移除默认配置（如果存在）
sudo rm -f /etc/nginx/sites-enabled/default

# 检查配置语法
sudo nginx -t

# 应用配置
sudo systemctl reload nginx
```

**C. 配置 nginx.conf 顶部的速率限制**

编辑 `/etc/nginx/nginx.conf`，在 `http { }` 块顶部添加：
```nginx
http {
    # ... existing config ...

    # Rate limiting
    limit_req_zone $binary_remote_addr zone=api_limit:10m rate=10r/s;

    # ... rest of config ...
}
```

验证并重新加载：
```bash
sudo nginx -t
sudo systemctl reload nginx
```

### 6️⃣ 创建 Systemd 服务文件

```bash
sudo tee /etc/systemd/system/docking-api.service > /dev/null <<EOF
[Unit]
Description=Protein-Peptide Docking API Server
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=/opt/docking
Environment="PATH=/opt/docking/venv/bin"
ExecStart=/opt/docking/venv/bin/python backend/api_server.py

Restart=on-failure
RestartSec=10s

# Security
ProtectSystem=strict
ProtectHome=yes
NoNewPrivileges=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
EOF

# 重新加载服务定义
sudo systemctl daemon-reload

# 启用开机自启
sudo systemctl enable docking-api

# 启动服务
sudo systemctl start docking-api

# 检查状态
sudo systemctl status docking-api
```

### 7️⃣ 验证后端运行

```bash
# 检查服务状态
sudo systemctl status docking-api

# 查看日志
sudo journalctl -u docking-api -f

# 本地健康检查
curl http://localhost:5000/api/health

# 通过 Nginx 测试（本地）
curl -k https://localhost/api/health

# 测试登录
curl -k -X POST https://localhost/api/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"YourStrongAdminPassword2026"}'
```

---

## 前端部署（GitHub Pages）

### 1️⃣ 更新前端配置

**复制生产版本 app.js**：
```bash
cd /path/to/protein_peptide_docking_task
cp frontend/app.js.production frontend/app.js
```

**验证 app.js 中的 API 端点**：
```javascript
// 确保这一行指向生产服务器：
const DEFAULT_API_BASE = "https://140.114.98.97:5000";
```

### 2️⃣ 提交到 GitHub

```bash
cd protein_peptide_docking_task

# 添加所有文件
git add frontend/app.js

# 提交
git commit -m "chore: update API endpoint to production (140.114.98.97)"

# 推送到 main 分支
git push origin main
```

### 3️⃣ 验证 GitHub Pages 部署

GitHub Actions 会自动部署。检查状态：
1. 访问 https://github.com/jong-liu/protein-peptide-docking-task
2. 点击 **Actions** 标签
3. 确认最新 workflow 已完成 ✅

前端现在应该在以下位置可用：
```
https://jong-liu.github.io/protein-peptide-docking-task
```

---

## SSL/TLS 配置

### 证书类型对比

| 证书类型 | 有效期 | 成本 | 浏览器警告 | 适用场景 |
|---------|--------|------|-----------|---------|
| 自签名 | 365 天 | 免费 | ⚠️ 有 | 开发/测试/内网 |
| Let's Encrypt | 90 天 | 免费 | ✅ 无 | 生产（推荐）|
| 商业 CA | 1-3 年 | ¥$$$ | ✅ 无 | 企业级 |

### 更新证书

**Let's Encrypt 自动更新**（如果使用）：
```bash
# Certbot 会自动续期
sudo systemctl enable certbot.timer
sudo systemctl start certbot.timer

# 手动续期
sudo certbot renew
```

**自签名证书更新（满 1 年后）**：
```bash
# 生成新证书，覆盖旧文件
sudo openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout /etc/nginx/ssl/docking-api.key \
  -out /etc/nginx/ssl/docking-api.crt
```

---

## 测试验证

### ✅ 本地测试（在服务器上）

```bash
# 1. 健康检查
curl -k https://localhost/api/health

# 2. 登录测试
curl -k -X POST https://localhost/api/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"YourPassword"}'

# 3. 获取 Jobs 列表（需要 token）
TOKEN="your_jwt_token_here"
curl -k https://localhost/api/jobs \
  -H "Authorization: Bearer $TOKEN"
```

### ✅ 远程测试（从外部）

```bash
# 从你的本地机器测试
curl -k https://140.114.98.97/api/health

# 登录
curl -k -X POST https://140.114.98.97/api/login \
  -H "Content-Type: application/json" \
  -d '{"username":"demo","password":"YourPassword"}'
```

### ✅ 前端集成测试

1. 打开浏览器：https://jong-liu.github.io/protein-peptide-docking-task
2. 看到登录界面
3. 在设置中确认 API 端点：`https://140.114.98.97:5000`
4. 使用 `demo` / `YourPassword` 登录
5. 应该能看到 Jobs 界面

---

## 故障排除

### 🔴 问题：Nginx 返回 502 Bad Gateway

**原因**：Flask 服务未运行或端口错误

**解决**：
```bash
# 检查服务状态
sudo systemctl status docking-api

# 查看日志
sudo journalctl -u docking-api -n 50

# 重启服务
sudo systemctl restart docking-api

# 检查 Flask 是否监听 5000
sudo netstat -tlnp | grep 5000
# 或
sudo ss -tlnp | grep 5000
```

### 🔴 问题：CORS 错误（前端无法连接）

**原因**：`.env` 中的 `CORS_ORIGINS` 配置不正确

**解决**：
```bash
# 检查 .env 中的 CORS_ORIGINS
grep CORS_ORIGINS backend/.env

# 应该包含前端域名：
# CORS_ORIGINS=https://jong-liu.github.io,https://jong-liu.github.io/protein-peptide-docking-task

# 重启服务生效
sudo systemctl restart docking-api
```

### 🔴 问题：SSL 证书过期警告

**原因**：证书已过期

**解决**：
```bash
# 检查证书有效期
sudo openssl x509 -in /etc/nginx/ssl/docking-api.crt -noout -dates

# 更新证书（见前面的证书更新部分）
```

### 🔴 问题：用户无法登录

**原因**：用户未被批准或密码错误

**解决**：
```bash
# 以管理员身份登录检查用户列表
curl -k -X GET https://140.114.98.97/api/admin/users \
  -H "Authorization: Bearer <admin_token>"

# 批准待审批用户
curl -k -X POST https://140.114.98.97/api/admin/users/<username>/approve \
  -H "Authorization: Bearer <admin_token>"
```

---

## 安全加固

### 🔒 防火墙配置（UFW）

```bash
# 启用防火墙
sudo ufw enable

# 允许 SSH
sudo ufw allow 22/tcp

# 允许 HTTP 和 HTTPS
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp

# 拒绝其他所有外部流量
sudo ufw default deny incoming
sudo ufw default allow outgoing

# 检查状态
sudo ufw status
```

### 🔒 更改默认密码

部署后**立即**更改所有默认凭证：

```bash
# 1. 更改系统用户密码
passwd

# 2. 更改 admin 和 demo 账户密码
# 通过 Admin 界面或直接更新 backend/.env
nano backend/.env

# 更改后重启服务
sudo systemctl restart docking-api
```

### 🔒 启用日志轮转

```bash
sudo tee /etc/logrotate.d/docking-api > /dev/null <<EOF
/var/docking/logs/*.log {
    daily
    rotate 14
    compress
    delaycompress
    notifempty
    create 0640 $USER $USER
    sharedscripts
}
EOF
```

### 🔒 监控和告警

```bash
# 安装监控工具（可选）
sudo apt install htop iotop nethogs

# 实时监控 Flask 进程
sudo systemctl status docking-api --no-pager

# 检查磁盘空间
df -h /var/docking

# 检查内存使用
free -h
```

---

## 📊 生产部署检查清单

- [ ] Python 3.11+ 已安装
- [ ] 虚拟环境已创建并激活
- [ ] 依赖已安装 (`pip install -r backend/requirements.txt`)
- [ ] `.env` 文件已配置（JWT_SECRET、密码已更改）
- [ ] 数据目录已创建（`/var/docking/*`）
- [ ] SSL 证书已生成（自签名或 Let's Encrypt）
- [ ] Nginx 已配置并正在运行
- [ ] Flask 服务已通过 systemd 启动并自启动
- [ ] 本地健康检查成功 (`curl http://localhost:5000/api/health`)
- [ ] 远程健康检查成功 (`curl -k https://140.114.98.97/api/health`)
- [ ] 前端已更新为生产配置 (`DEFAULT_API_BASE = "https://140.114.98.97:5000"`)
- [ ] 前端已推送到 GitHub 和 GitHub Pages
- [ ] 前端可访问：https://jong-liu.github.io/protein-peptide-docking-task
- [ ] 登录测试成功（使用 admin 和 demo 账户）
- [ ] 防火墙已配置（允许 22, 80, 443）
- [ ] 日志轮转已启用
- [ ] 备份计划已制定（特别是 `/var/docking` 目录）

---

## 📞 支持

如有问题，请查看日志：

```bash
# API 日志
sudo journalctl -u docking-api -f

# Nginx 访问日志
sudo tail -f /var/log/nginx/docking-api-access.log

# Nginx 错误日志
sudo tail -f /var/log/nginx/docking-api-error.log

# 应用日志
tail -f /var/docking/logs/*.log
```

---

**最后更新**：2026-12-05  
**状态**：✅ 生产就绪
