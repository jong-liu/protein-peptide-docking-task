# 🚀 生产部署快速开始

> **状态**: ✅ 配置文件已生成，可立即部署  
> **架构**: GitHub Pages → Nginx HTTPS → Flask API (140.114.98.97)  
> **认证**: JWT Token  
> **预计时间**: 20-25 分钟  

---

## 📌 部署前的准备工作

### ✅ 检查清单

- [ ] 对 140.114.98.97 有 SSH 访问权限
- [ ] 服务器已安装 Python 3.11+
- [ ] 服务器已安装 Nginx
- [ ] GitHub 账户和项目访问权限
- [ ] 防火墙允许 HTTP (80) 和 HTTPS (443)

---

## 🎯 三个核心步骤

### 1️⃣ 后端配置（10-15 分钟）

**生成的配置文件**：
- ✅ `backend/.env.production` — 环境变量模板
- ✅ `deploy/nginx.conf.production` — Nginx HTTPS 配置

**快速部署**：
```bash
# 在你的本地机器上
scp backend/.env.production user@140.114.98.97:/opt/docking/backend/
scp deploy/nginx.conf.production user@140.114.98.97:/opt/docking/deploy/

# SSH 进入服务器
ssh user@140.114.98.97

# 在服务器上执行
cd /opt/docking
sudo cp backend/.env.production backend/.env

# 编辑 .env 文件（修改 JWT_SECRET 和密码）
sudo nano backend/.env

# 安装依赖
source venv/bin/activate
pip install -r backend/requirements.txt

# 生成 SSL 证书（自签名，用于测试）
sudo mkdir -p /etc/nginx/ssl
cd /etc/nginx/ssl
sudo openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout docking-api.key -out docking-api.crt \
  -subj "/C=TW/ST=Taiwan/L=Taipei/O=Lab/CN=140.114.98.97"

# 配置 Nginx
sudo cp /opt/docking/deploy/nginx.conf.production /etc/nginx/sites-available/docking-api
sudo ln -s /etc/nginx/sites-available/docking-api /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx

# 启动 Flask 服务（使用 systemd）
sudo systemctl enable docking-api
sudo systemctl start docking-api

# 验证
curl -k https://localhost/api/health
```

### 2️⃣ 前端配置（2 分钟）

**生成的配置文件**：
- ✅ `frontend/app.js.production` — 生产版本前端代码

**快速部署**：
```bash
# 在本地机器上
cp frontend/app.js.production frontend/app.js

# 验证 API 端点
grep "DEFAULT_API_BASE" frontend/app.js
# 应该输出：const DEFAULT_API_BASE = "https://140.114.98.97:5000";

# 提交到 GitHub
git add frontend/app.js
git commit -m "deploy: production API endpoint (140.114.98.97)"
git push origin main

# 等待 GitHub Actions 完成（1-2 分钟）
# 验证: https://jong-liu.github.io/protein-peptide-docking-task
```

### 3️⃣ 验证部署（2 分钟）

```bash
# 从外部测试（你的本地机器）
curl -k https://140.114.98.97/api/health

# 登录测试
curl -k -X POST https://140.114.98.97/api/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"YourAdminPassword2026"}'

# 打开浏览器访问
# https://jong-liu.github.io/protein-peptide-docking-task
# 登录，确认能提交任务
```

---

## 📂 配置文件说明

| 文件 | 位置 | 说明 |
|------|------|------|
| **后端环境配置** | `backend/.env.production` | 复制到 `backend/.env`，修改 JWT_SECRET 和密码 |
| **Nginx 配置** | `deploy/nginx.conf.production` | 复制到 `/etc/nginx/sites-available/docking-api` |
| **前端代码** | `frontend/app.js.production` | 复制到 `frontend/app.js` 并推送到 GitHub |
| **完整指南** | `DEPLOYMENT_PRODUCTION.md` | 详细的 150+ 行部署指南 |
| **快速参考** | `DEPLOYMENT_QUICKSTART.md` | 5 分钟速查表和常用命令 |

---

## 🔑 重要密钥生成

### 生成 JWT_SECRET（32+ 字符）

```bash
# 在服务器上运行
python3 -c "import secrets; print(secrets.token_hex(32))"

# 结果示例
# a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6q7r8s9t0u1v2w3x4y5z6a7b8c9d0e1f2g3

# 复制到 backend/.env 的 JWT_SECRET
```

### 生成强密码

```bash
# 在任何机器上运行
python3 -c "import secrets; print(secrets.token_urlsafe(32))"

# 结果示例
# X1_Y2-Z3-aBcD4-eFgHiJkLmNoPqRsTuVwXyZ

# 用于 ADMIN_PASSWORD 和 DEMO_PASSWORD
```

---

## 🆘 快速诊断

```bash
# 1. 检查后端状态
sudo systemctl status docking-api

# 2. 查看实时日志
sudo journalctl -u docking-api -f

# 3. 本地测试
curl -k https://localhost/api/health

# 4. 检查 Nginx
sudo nginx -t
sudo systemctl status nginx

# 5. 查看端口占用
sudo ss -tlnp | grep -E "(80|443|5000)"

# 6. 完整诊断（见 DEPLOYMENT_QUICKSTART.md）
```

---

## 📚 详细文档

需要更多信息？查看以下文档：

| 文档 | 用途 |
|------|------|
| `DEPLOYMENT_PRODUCTION.md` | 完整的分步部署指南（150+ 行） |
| `DEPLOYMENT_QUICKSTART.md` | 快速参考和常用命令（5 分钟速查） |
| `DEPLOYMENT_CONFIG_SUMMARY.md` | 配置文件详解和部署流程图 |

**快速访问**：
```bash
# 打开完整指南
less DEPLOYMENT_PRODUCTION.md

# 打开快速参考
less DEPLOYMENT_QUICKSTART.md

# 打开配置总结
less DEPLOYMENT_CONFIG_SUMMARY.md
```

---

## ✅ 部署检查清单

```
后端配置
─ [ ] SSH 连接到 140.114.98.97
─ [ ] 克隆/更新项目代码
─ [ ] 创建虚拟环境并安装依赖
─ [ ] 复制 backend/.env.production 到 backend/.env
─ [ ] 生成 JWT_SECRET（32+ 字符）
─ [ ] 修改管理员和演示账户密码
─ [ ] 创建数据目录 (/var/docking/*)
─ [ ] 生成 SSL 证书（openssl 或 certbot）

Nginx 配置
─ [ ] 复制 nginx.conf.production 到 /etc/nginx/sites-available/docking-api
─ [ ] 创建符号链接到 sites-enabled/
─ [ ] 验证配置 (sudo nginx -t)
─ [ ] 添加 limit_req_zone 到 nginx.conf
─ [ ] 重新加载 Nginx (sudo systemctl reload nginx)

Flask 服务
─ [ ] 创建/更新 systemd 服务文件
─ [ ] 启用开机自启
─ [ ] 启动服务
─ [ ] 验证服务运行

前端配置
─ [ ] 复制 app.js.production 到 frontend/app.js
─ [ ] 验证 DEFAULT_API_BASE 正确
─ [ ] 提交到 GitHub
─ [ ] 等待 GitHub Actions 完成

验证
─ [ ] 本地健康检查成功
─ [ ] 远程健康检查成功
─ [ ] 前端页面加载成功
─ [ ] 登录测试成功

安全
─ [ ] 防火墙已配置
─ [ ] 所有默认密码已更改
─ [ ] 日志轮转已启用
```

---

## 🚨 万一出错

**症状**: Nginx 返回 502  
**原因**: Flask 服务未运行  
**修复**: `sudo systemctl restart docking-api`

**症状**: CORS 错误  
**原因**: CORS_ORIGINS 配置不正确  
**修复**: 编辑 `.env` 确保包含 GitHub Pages 域名，然后重启服务

**症状**: SSL 证书不受信任  
**原因**: 自签名证书（正常）  
**处理**: 点击"高级"并信任证书，或使用 Let's Encrypt

**症状**: 登录失败  
**原因**: 密码或用户不存在  
**修复**: 删除 `users.json`，重启服务让 API 重新初始化账户

---

## 📞 下一步

1. **阅读快速参考**: `less DEPLOYMENT_QUICKSTART.md`
2. **按步骤部署**: 参考上面的三个核心步骤
3. **验证部署**: 运行验证命令
4. **遇到问题**: 查看 `DEPLOYMENT_PRODUCTION.md` 的故障排除部分

---

**状态**: ✅ 配置文件已准备，可立即部署  
**预计耗时**: 20-25 分钟  
**难度**: ⭐⭐ 中等

---

**更新**: 2026-12-05  
**下一版本**: Phase 8（可选：GitHub OAuth 集成）
