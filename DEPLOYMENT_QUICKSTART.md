# 生产部署快速参考 — 5 分钟速查

## 🚀 三步快速部署

### 步骤 1️⃣：后端（140.114.98.97）

```bash
# SSH 连接到服务器
ssh user@140.114.98.97

# 下载项目（首次）
cd /opt && sudo git clone https://github.com/jong-liu/protein-peptide-docking-task.git docking
cd docking

# 或更新现有项目
sudo git pull origin main

# 创建虚拟环境并安装依赖
python3.11 -m venv venv
source venv/bin/activate
pip install -r backend/requirements.txt

# 配置生产环境变量
sudo cp backend/.env.production backend/.env
sudo nano backend/.env  # 修改 JWT_SECRET 和密码

# 生成 SSL 证书（自签名，快速）
sudo mkdir -p /etc/nginx/ssl
cd /etc/nginx/ssl
sudo openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout docking-api.key -out docking-api.crt \
  -subj "/C=TW/ST=Taiwan/L=Taipei/O=Lab/CN=140.114.98.97"

# 配置 Nginx
sudo cp deploy/nginx.conf.production /etc/nginx/sites-available/docking-api
sudo ln -s /etc/nginx/sites-available/docking-api /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx

# 启动 Flask 服务（方式 A：systemd）
sudo tee /etc/systemd/system/docking-api.service > /dev/null << 'EOF'
[Unit]
Description=Protein-Peptide Docking API
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=/opt/docking
Environment="PATH=/opt/docking/venv/bin"
ExecStart=/opt/docking/venv/bin/python backend/api_server.py
Restart=on-failure
RestartSec=10s

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable docking-api
sudo systemctl start docking-api

# 或方式 B：直接运行（临时测试）
source venv/bin/activate
python backend/api_server.py

# 验证服务运行
curl http://localhost:5000/api/health
curl -k https://localhost/api/health
```

**⏱️ 预计耗时**：10-15 分钟

---

### 步骤 2️⃣：前端（GitHub）

```bash
# 在本地机器上
cd /path/to/protein_peptide_docking_task

# 切换到生产配置
cp frontend/app.js.production frontend/app.js

# 验证 API 端点
grep "DEFAULT_API_BASE" frontend/app.js
# 应该输出：const DEFAULT_API_BASE = "https://140.114.98.97:5000";

# 提交并推送
git add frontend/app.js
git commit -m "deploy: update API endpoint to production (140.114.98.97)"
git push origin main

# 检查 GitHub Actions 部署状态
# https://github.com/jong-liu/protein-peptide-docking-task/actions
```

**⏱️ 预计耗时**：2 分钟

---

### 步骤 3️⃣：测试连接

```bash
# 从外部机器测试
curl -k https://140.114.98.97/api/health

# 登录测试
curl -k -X POST https://140.114.98.97/api/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"YourAdminPassword2026"}'

# 打开浏览器访问
# https://jong-liu.github.io/protein-peptide-docking-task
```

**⏱️ 预计耗时**：1 分钟

---

## 📂 配置文件位置

| 文件 | 位置 | 用途 |
|------|------|------|
| 后端环境配置 | `backend/.env.production` | 复制到 `backend/.env` |
| Nginx 配置 | `deploy/nginx.conf.production` | 复制到 `/etc/nginx/sites-available/docking-api` |
| 前端配置 | `frontend/app.js.production` | 复制到 `frontend/app.js` |
| 部署指南 | `DEPLOYMENT_PRODUCTION.md` | 详细步骤（本文件） |

---

## 🔑 生成安全的 JWT_SECRET

```bash
# 在服务器上运行
python3 -c "import secrets; print(secrets.token_hex(32))"

# 输出示例
# a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6q7r8s9t0u1v2w3x4y5z6a7b8c9d0e1f2g3

# 复制到 backend/.env 的 JWT_SECRET
JWT_SECRET=a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6q7r8s9t0u1v2w3x4y5z6a7b8c9d0e1f2g3
```

---

## 🔐 生成强密码

```bash
# 生成 32 字符随机密码
python3 -c "import secrets; print(secrets.token_urlsafe(32))"

# 输出示例
# X1_Y2-Z3-aBcD4-eFgHiJkLmNoPqRsTuVwXyZ

# 用于 ADMIN_PASSWORD 和 DEMO_PASSWORD
ADMIN_PASSWORD=X1_Y2-Z3-aBcD4-eFgHiJkLmNoPqRsTuVwXyZ
DEMO_PASSWORD=AbCdEfGhIjKlMnOpQrStUvWxYz1234567890
```

---

## 🧪 常见命令

```bash
# 检查服务状态
sudo systemctl status docking-api

# 查看实时日志
sudo journalctl -u docking-api -f

# 重启服务
sudo systemctl restart docking-api

# 检查 Nginx 状态
sudo systemctl status nginx

# 检查端口占用
sudo ss -tlnp | grep 5000

# 测试 Nginx 配置
sudo nginx -t

# 重新加载 Nginx（不中断连接）
sudo systemctl reload nginx

# 查看 SSL 证书信息
sudo openssl x509 -in /etc/nginx/ssl/docking-api.crt -noout -text

# 检查证书有效期
sudo openssl x509 -in /etc/nginx/ssl/docking-api.crt -noout -dates
```

---

## 🆘 快速诊断

```bash
# 诊断脚本
echo "=== 系统信息 ==="
uname -a
python3 --version

echo -e "\n=== 服务状态 ==="
sudo systemctl status docking-api --no-pager
sudo systemctl status nginx --no-pager

echo -e "\n=== 端口检查 ==="
sudo ss -tlnp | grep -E ":(80|443|5000)"

echo -e "\n=== 本地测试 ==="
curl -s http://localhost:5000/api/health | python3 -m json.tool
curl -sk https://localhost/api/health | python3 -m json.tool

echo -e "\n=== 磁盘和内存 ==="
df -h /var/docking
free -h

echo -e "\n=== 最近错误 ==="
sudo journalctl -u docking-api -n 10 --no-pager
```

---

## 📋 部署清单

```
准备阶段
─ [ ] 获取服务器访问权限（SSH）
─ [ ] 确认 Python 3.11+ 已安装
─ [ ] 确认 Nginx 已安装

后端配置
─ [ ] 克隆/更新项目代码
─ [ ] 创建虚拟环境
─ [ ] 安装依赖 (requirements.txt)
─ [ ] 生成 JWT_SECRET（32+ 字符）
─ [ ] 修改管理员密码
─ [ ] 创建数据目录 (/var/docking/*)
─ [ ] 生成 SSL 证书 (/etc/nginx/ssl/*)

Nginx 配置
─ [ ] 复制 nginx.conf.production 到 /etc/nginx/sites-available/
─ [ ] 创建符号链接到 sites-enabled/
─ [ ] 验证配置 (nginx -t)
─ [ ] 添加 limit_req_zone 到 nginx.conf

Flask 服务
─ [ ] 创建 systemd 服务文件
─ [ ] 启用开机自启 (systemctl enable)
─ [ ] 启动服务 (systemctl start)
─ [ ] 验证运行状态

前端配置
─ [ ] 复制 app.js.production 到 frontend/app.js
─ [ ] 验证 DEFAULT_API_BASE 正确
─ [ ] 提交到 GitHub (git push)
─ [ ] 检查 GitHub Actions 完成

验证和测试
─ [ ] 本地健康检查成功 (curl http://localhost:5000/api/health)
─ [ ] HTTPS 本地测试成功 (curl -k https://localhost/api/health)
─ [ ] 远程健康检查成功 (curl -k https://140.114.98.97/api/health)
─ [ ] 前端页面加载 (https://jong-liu.github.io/protein-peptide-docking-task)
─ [ ] 登录测试成功

安全加固
─ [ ] 防火墙启用并正确配置
─ [ ] 更改所有默认密码
─ [ ] 启用日志轮转
─ [ ] 计划备份策略
```

---

## 🚨 万一出错

**症状**: Nginx 返回 502  
**原因**: Flask 未运行  
**修复**:  
```bash
sudo systemctl restart docking-api
sudo journalctl -u docking-api -n 20
```

**症状**: CORS 错误（前端连接失败）  
**原因**: CORS_ORIGINS 配置不对  
**修复**:  
```bash
# 确保 backend/.env 包含：
# CORS_ORIGINS=https://jong-liu.github.io
# 然后重启
sudo systemctl restart docking-api
```

**症状**: SSL 证书不受信任警告  
**原因**: 自签名证书（正常）  
**处理**: 添加到浏览器信任列表，或替换为 Let's Encrypt

**症状**: 登录返回 401  
**原因**: 密码或用户不存在  
**修复**:  
```bash
# 重新初始化用户（删除 users.json）
rm backend/data/users.json
sudo systemctl restart docking-api
# API 会自动创建新的 admin 和 demo 账户
```

---

## 📞 获取帮助

```bash
# 查看完整部署指南
cat DEPLOYMENT_PRODUCTION.md

# 实时日志
sudo journalctl -u docking-api -f

# 应用日志
tail -f /var/docking/logs/*.log

# Nginx 日志
sudo tail -f /var/log/nginx/docking-api-*.log
```

---

**最后更新**: 2026-12-05  
**预计部署时间**: 15-20 分钟  
**难度级别**: ⭐⭐ 中等
