# 🎯 生产部署 — 快速参考卡（打印版）

---

## 📋 一页纸快速部署

### 准备阶段
```bash
# 生成 JWT_SECRET（32+ 字符）
python3 -c "import secrets; print(secrets.token_hex(32))"

# 生成密码（用于 ADMIN 和 DEMO）
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

---

### 后端部署（15 分钟）

**SSH 进入服务器**
```bash
ssh user@140.114.98.97
cd /opt/docking
```

**配置环境**
```bash
# 复制配置文件
sudo cp backend/.env.production backend/.env

# 编辑配置（修改 JWT_SECRET 和密码）
sudo nano backend/.env
```

**生成 SSL 证书**
```bash
sudo mkdir -p /etc/nginx/ssl
cd /etc/nginx/ssl
sudo openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout docking-api.key -out docking-api.crt \
  -subj "/C=TW/ST=Taiwan/L=Taipei/O=Lab/CN=140.114.98.97"
```

**配置 Nginx**
```bash
sudo cp /opt/docking/deploy/nginx.conf.production /etc/nginx/sites-available/docking-api
sudo ln -s /etc/nginx/sites-available/docking-api /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

**启动 Flask**
```bash
sudo systemctl enable docking-api
sudo systemctl start docking-api
sudo systemctl status docking-api
```

**验证后端**
```bash
curl -k https://localhost/api/health
```

---

### 前端部署（3 分钟）

**本地机器**
```bash
# 复制生产配置
cp frontend/app.js.production frontend/app.js

# 验证 API 端点正确
grep DEFAULT_API_BASE frontend/app.js

# 推送到 GitHub
git add frontend/app.js
git commit -m "deploy: production API endpoint"
git push origin main
```

**验证部署**
```bash
# 等待 1-2 分钟，GitHub Actions 自动部署
# 访问: https://jong-liu.github.io/protein-peptide-docking-task
```

---

### 测试验证（5 分钟）

```bash
# 安装测试依赖
pip install requests

# 运行集成测试
python3 scripts/integration-test-production.py https://140.114.98.97:5000

# 期望输出：✅ 所有测试通过！前后端连接正常
```

---

## 🔧 故障排除快速表

| 症状 | 原因 | 修复 |
|------|------|------|
| Connection refused | 后端未运行 | `sudo systemctl restart docking-api` |
| 502 Bad Gateway | Nginx 未正确配置 | `sudo nginx -t` |
| 401 登录失败 | 密码错误 | 检查 `.env` 中的密码 |
| 403 权限拒绝 | 权限不足 | 确认用户 role 是否为 "admin" |
| CORS 错误 | CORS 配置错误 | 检查 `CORS_ORIGINS` 在 `.env` 中 |
| SSL 证书错误 | 自签名证书（正常） | 脚本已忽略，或 `curl -k` |

---

## ✅ 核心验证点（8 项）

```bash
# 1. 健康检查
curl -k https://140.114.98.97/api/health

# 2. Admin 登录
TOKEN=$(curl -s -k -X POST https://140.114.98.97/api/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"PASSWORD"}' | \
  grep -o '"token":"[^"]*' | cut -d'"' -f4)
echo "Token: $TOKEN"

# 3. 获取 Jobs 列表
curl -k -H "Authorization: Bearer $TOKEN" \
  https://140.114.98.97/api/jobs

# 4. 无认证应返回 401
curl -k https://140.114.98.97/api/jobs
# 应返回 401 Unauthorized

# 5. Admin 用户列表
curl -k -H "Authorization: Bearer $TOKEN" \
  https://140.114.98.97/api/admin/users

# 6. Demo 用户被拒
curl -k -H "Authorization: Bearer $DEMO_TOKEN" \
  https://140.114.98.97/api/admin/users
# 应返回 403 Forbidden

# 7. 前端可访问
curl -s https://jong-liu.github.io/protein-peptide-docking-task | \
  grep -c "app.js"

# 8. 完整工作流
curl -s -k -X POST https://140.114.98.97/api/jobs \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"receptor":{"filename":"test.pdb","type":"pdb"},...}'
```

---

## 📝 关键变量

| 变量 | 值 |
|------|-----|
| **API 基地址** | `https://140.114.98.97:5000` |
| **前端** | `https://jong-liu.github.io/protein-peptide-docking-task` |
| **Admin 账户** | `admin` / `pcLyuadmin2026` (需修改) |
| **Demo 账户** | `demo` / `pcLyudemo2026` (需修改) |
| **JWT_SECRET** | 生成的 32+ 字符随机值 |

---

## 🚀 部署命令清单

```bash
# 后端
ssh user@140.114.98.97
cd /opt/docking
sudo cp backend/.env.production backend/.env
sudo nano backend/.env  # 修改
sudo openssl req -x509 -nodes -days 365 -newkey rsa:2048 -keyout /etc/nginx/ssl/docking-api.key -out /etc/nginx/ssl/docking-api.crt -subj "/C=TW/ST=Taiwan/L=Taipei/O=Lab/CN=140.114.98.97"
sudo cp deploy/nginx.conf.production /etc/nginx/sites-available/docking-api
sudo ln -s /etc/nginx/sites-available/docking-api /etc/nginx/sites-enabled/
sudo systemctl reload nginx
sudo systemctl enable docking-api && sudo systemctl start docking-api

# 前端
cp frontend/app.js.production frontend/app.js
git add frontend/app.js && git commit -m "deploy: production" && git push

# 测试
pip install requests
python3 scripts/integration-test-production.py https://140.114.98.97:5000
```

---

## ⏱️ 预计耗时

| 步骤 | 耗时 |
|------|------|
| 准备 | 3 分钟 |
| 后端 | 15 分钟 |
| 前端 | 3 分钟 |
| 测试 | 5 分钟 |
| **总计** | **26-30 分钟** |

---

## 📌 记住

- ✅ 所有文件都已生成，无需手写
- ✅ 修改三个地方: `.env` 密钥、前端 API 端点、生成 SSL 证书
- ✅ 十个自动化测试会验证一切
- ✅ 所有测试通过 = 准备好部署

---

## 📚 详细文档

| 文件 | 用途 |
|------|------|
| `START_PRODUCTION_DEPLOYMENT.md` | 完整入门指南（5 min） |
| `DEPLOYMENT_QUICKSTART.md` | 快速命令参考 |
| `DEPLOYMENT_PRODUCTION.md` | 详细步骤（150+ 行） |
| `TESTING_QUICKSTART.md` | 测试快速检查 |
| `INTEGRATION_TESTING_COMPLETE.md` | 完整测试文档 |

---

**状态**: ✅ 完全准备就绪  
**预部署**: ✅ 所有配置已生成  
**自动化**: ✅ 10 个测试场景  
**生成日期**: 2026-12-05  
**下一步**: 按上面的步骤部署
