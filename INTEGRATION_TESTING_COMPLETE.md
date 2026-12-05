# 前后端集成测试指南
## Protein-Peptide Docking Platform

> **目的**: 验证完整的前端（GitHub Pages）→ 后端（140.114.98.97）连接  
> **测试场景**: 健康检查、认证、权限控制、Job 提交、CORS 等  
> **自动化**: ✅ Bash 脚本 + Python 脚本

---

## 🎯 测试覆盖范围

| 测试 | 场景 | 验证项 |
|------|------|--------|
| **1️⃣ 健康检查** | GET /api/health | 后端服务运行状态 |
| **2️⃣ 管理员登录** | POST /api/login | JWT Token 生成（admin 权限） |
| **3️⃣ 演示用户登录** | POST /api/login | JWT Token 生成（user 权限） |
| **4️⃣ 获取 Jobs 列表** | GET /api/jobs + Bearer Token | 认证和授权正常工作 |
| **5️⃣ 无认证返回 401** | GET /api/jobs (无 Token) | 安全验证 |
| **6️⃣ Admin 用户列表** | GET /api/admin/users + Admin Token | 权限控制工作 |
| **7️⃣ Demo 访问拒绝** | GET /api/admin/users + Demo Token | 返回 403 Forbidden |
| **8️⃣ CORS 头验证** | OPTIONS 请求 | 跨域资源共享配置 |
| **9️⃣ 前端可访问性** | GET GitHub Pages | 前端正常部署 |
| **🔟 完整工作流** | 创建 Job + 查询状态 | 端到端工作流 |

---

## 📋 前置条件

### 后端运行
```bash
# 确保后端正在运行
# 本地运行
python backend/api_server.py

# 或通过 systemd（生产）
sudo systemctl status docking-api
```

### 前端部署
```bash
# 确保前端已部署到 GitHub Pages
# https://jong-liu.github.io/protein-peptide-docking-task
```

### 依赖
```bash
# Python 脚本需要 requests 库
pip install requests

# Bash 脚本需要 curl（通常已安装）
which curl
```

---

## 🚀 运行测试

### 方法 1️⃣: Python 脚本（推荐）

**优点**: 更可靠、更详细的输出、易于维护

**运行**:
```bash
# 本地测试（localhost）
python3 scripts/integration-test-production.py http://localhost:5000

# 或生产服务器
python3 scripts/integration-test-production.py https://140.114.98.97:5000

# 显示详细输出
python3 scripts/integration-test-production.py https://140.114.98.97:5000 2>&1 | tee test-results.log
```

**输出示例**:
```
🚀 开始前后端集成测试
API 基地址: https://140.114.98.97:5000
测试时间: 2026-12-05 23:00:00

============================================================
测试 1️⃣: 健康检查
============================================================

ℹ️  INFO: GET https://140.114.98.97:5000/api/health
ℹ️  INFO: HTTP 状态码: 200
✅ PASS: 健康检查成功

...

📊 测试摘要:
  总计: 10
  通过: 10
  失败: 0
════════════════════════════════════════════════════════
✅ 所有测试通过！前后端连接正常
```

### 方法 2️⃣: Bash 脚本

**优点**: 无依赖、快速检查

**运行**:
```bash
# 授予执行权限
chmod +x scripts/integration-test-production.sh

# 本地测试
bash scripts/integration-test-production.sh http://localhost:5000

# 生产服务器
bash scripts/integration-test-production.sh https://140.114.98.97:5000
```

**输出示例**:
```
════════════════════════════════════════════════════════
测试 1️⃣: 健康检查
════════════════════════════════════════════════════════

目标: GET /api/health
API: https://140.114.98.97:5000/api/health
响应: {"status":"ok","version":"1.0.0"}
HTTP 状态码: 200
✅ PASS: 健康检查成功
```

---

## 📊 测试场景详解

### 场景 1️⃣: 健康检查
```bash
GET /api/health
```
**验证内容**:
- 后端服务是否运行
- Nginx 反向代理是否工作
- SSL/TLS 连接是否正常

**期望结果**:
- HTTP 200 OK
- 返回 `{"status":"ok","version":"1.0.0"}`

---

### 场景 2️⃣ & 3️⃣: 登录测试
```bash
POST /api/login
{
  "username": "admin",
  "password": "pcLyuadmin2026"
}
```

**验证内容**:
- 用户认证是否正常
- JWT Token 生成是否正确
- 密码哈希是否安全

**期望结果**:
- HTTP 200 OK
- 返回 JWT Token
- 包含用户信息 (username, role)

---

### 场景 4️⃣: 认证的 API 访问
```bash
GET /api/jobs
Authorization: Bearer <token>
```

**验证内容**:
- Bearer Token 是否被正确识别
- 认证是否正常工作
- 用户的 Jobs 列表是否能返回

**期望结果**:
- HTTP 200 OK
- 返回 Jobs 列表（可能为空）

---

### 场景 5️⃣: 未认证访问拒绝
```bash
GET /api/jobs
(无 Authorization 头)
```

**验证内容**:
- 是否强制要求认证
- 安全控制是否有效

**期望结果**:
- HTTP 401 Unauthorized

---

### 场景 6️⃣: Admin 权限访问
```bash
GET /api/admin/users
Authorization: Bearer <admin_token>
```

**验证内容**:
- Admin 权限是否被正确识别
- 管理功能是否可用

**期望结果**:
- HTTP 200 OK
- 返回所有用户列表

---

### 场景 7️⃣: 权限拒绝
```bash
GET /api/admin/users
Authorization: Bearer <demo_token>  # Demo 用户只有 user 权限
```

**验证内容**:
- 权限控制（RBAC）是否工作
- 非 Admin 用户是否被正确拒绝

**期望结果**:
- HTTP 403 Forbidden

---

### 场景 8️⃣: CORS 验证
```bash
OPTIONS /api/health
Origin: https://jong-liu.github.io
Access-Control-Request-Method: POST
```

**验证内容**:
- 跨域资源共享是否正确配置
- GitHub Pages 前端是否被允许

**期望结果**:
- 包含 `Access-Control-Allow-Origin: https://jong-liu.github.io`

---

### 场景 9️⃣: 前端可访问性
```bash
GET https://jong-liu.github.io/protein-peptide-docking-task
```

**验证内容**:
- GitHub Pages 是否正常工作
- 前端文件是否正确部署

**期望结果**:
- HTTP 200 OK
- HTML 包含关键元素（app.js, loginOverlay 等）

---

### 场景 🔟: 完整工作流
```bash
# 1. 创建 Job
POST /api/jobs
Authorization: Bearer <token>
{
  "receptor": {...},
  "peptide": {...},
  "binding_site": "A:1-50",
  ...
}

# 2. 获取 Job 状态
GET /api/jobs/<job_id>
Authorization: Bearer <token>
```

**验证内容**:
- Job 提交是否正常
- Job 状态查询是否工作
- 完整的端到端工作流是否通畅

**期望结果**:
- Job 创建返回 HTTP 200/201 和 job_id
- Job 状态查询返回 HTTP 200 和 job 信息

---

## 🔧 自定义测试

### 修改认证凭证

编辑脚本顶部的常量：
```python
# scripts/integration-test-production.py
ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "pcLyuadmin2026"  # 修改为实际密码

DEMO_USERNAME = "demo"
DEMO_PASSWORD = "pcLyudemo2026"    # 修改为实际密码
```

或通过环境变量：
```bash
export ADMIN_PASSWORD="YourActualPassword"
python3 scripts/integration-test-production.py
```

### 添加自定义测试

在 Python 脚本中添加新的测试方法：
```python
def test_11_custom_scenario(self):
    """测试 11: 自定义场景"""
    self.runner.header("测试 1️⃣1️⃣: 自定义场景")
    
    try:
        # 你的测试代码
        self.runner.success("测试成功")
    except Exception as e:
        self.runner.error(f"测试失败: {str(e)}")

# 在 run_all() 中调用
def run_all(self):
    # ... 其他测试 ...
    self.test_11_custom_scenario()
```

### 忽略 SSL 验证

脚本已默认忽略 SSL 验证（用于自签名证书）。如果需要严格验证：
```python
# Python 脚本
self.session.verify = True  # 改为 True

# Bash 脚本
# 移除 -k 标志
curl ... "$API_BASE/api/health"  # 不用 -k
```

---

## 📈 解读测试结果

### ✅ 所有测试通过

```
✅ 所有测试通过！前后端连接正常
```

**含义**: 
- 后端正常运行
- 前端可访问
- 认证和授权正确
- 完整工作流通畅
- **可以进行生产部署**

---

### ❌ 某些测试失败

**常见原因和解决方案**:

| 失败的测试 | 原因 | 解决方案 |
|-----------|------|--------|
| **健康检查失败** | 后端未运行 | 检查 Flask 服务和 Nginx |
| **登录失败** | 密码错误或用户不存在 | 验证用户和密码、重初始化 users.json |
| **获取 Jobs 失败** | CORS 配置错误 | 检查 backend/.env 的 CORS_ORIGINS |
| **Admin 访问被拒** | Token 过期或权限错误 | 重新登录或检查用户权限 |
| **前端不可访问** | GitHub Pages 未部署 | 检查 git push 和 Actions |
| **CORS 失败** | Nginx 未正确配置 | 检查 nginx.conf.production |

---

## 🔍 调试步骤

如果测试失败，按以下顺序排查：

### 第 1 步: 检查后端
```bash
# SSH 进入服务器
ssh user@140.114.98.97

# 检查服务状态
sudo systemctl status docking-api

# 查看日志
sudo journalctl -u docking-api -f

# 本地测试
curl -k http://localhost:5000/api/health
```

### 第 2 步: 检查 Nginx
```bash
# 检查 Nginx 状态
sudo systemctl status nginx

# 验证配置
sudo nginx -t

# 查看错误日志
sudo tail -f /var/log/nginx/docking-api-error.log
```

### 第 3 步: 检查防火墙
```bash
# 检查端口是否开放
sudo ss -tlnp | grep -E "(80|443|5000)"

# 检查防火墙规则
sudo ufw status
```

### 第 4 步: 检查前端
```bash
# 验证前端部署
curl -s https://jong-liu.github.io/protein-peptide-docking-task | head -20

# 检查 GitHub Actions
# 访问: https://github.com/jong-liu/protein-peptide-docking-task/actions
```

### 第 5 步: 检查 .env 配置
```bash
# 查看实际配置
grep -E "JWT_SECRET|CORS_ORIGINS|ADMIN_PASSWORD" backend/.env

# 验证 JWT_SECRET 长度
grep JWT_SECRET backend/.env | cut -d= -f2 | wc -c  # 应该 > 32
```

---

## 📊 生成测试报告

### 保存输出到文件
```bash
# Python 脚本
python3 scripts/integration-test-production.py https://140.114.98.97:5000 2>&1 | tee test-report-$(date +%Y%m%d-%H%M%S).txt

# Bash 脚本
bash scripts/integration-test-production.sh https://140.114.98.97:5000 2>&1 | tee test-report-$(date +%Y%m%d-%H%M%S).txt
```

### 解析结果
```bash
# 计数通过和失败
grep -c "PASS" test-report-*.txt
grep -c "FAIL" test-report-*.txt

# 查看失败的测试
grep "FAIL" test-report-*.txt
```

---

## 🔄 持续集成（CI）

### GitHub Actions 集成

在 `.github/workflows/docking.yml` 中添加集成测试：
```yaml
- name: Run Integration Tests
  if: success()
  run: |
    python3 -m pip install requests
    python3 scripts/integration-test-production.py http://localhost:5000
```

### 本地 Git Hook

创建 `.git/hooks/post-push`：
```bash
#!/bin/bash
# 部署后自动运行测试
if [[ "$1" == "origin" ]]; then
    echo "运行集成测试..."
    python3 scripts/integration-test-production.py https://140.114.98.97:5000
fi
```

---

## ✅ 测试检查清单

```
前置条件
─ [ ] 后端正在运行（http://localhost:5000 或 https://140.114.98.97:5000）
─ [ ] 前端已部署到 GitHub Pages
─ [ ] Python 已安装（Python 3.7+）
─ [ ] requests 库已安装（pip install requests）

运行测试
─ [ ] 执行 Python 脚本：python3 scripts/integration-test-production.py
─ [ ] 或执行 Bash 脚本：bash scripts/integration-test-production.sh
─ [ ] 等待所有测试完成（1-2 分钟）

验证结果
─ [ ] 所有 10 个测试通过 ✅
─ [ ] 没有 ❌ FAIL 标记
─ [ ] 健康检查返回 200
─ [ ] 两个用户都能登录
─ [ ] Jobs 列表可访问
─ [ ] Admin 权限正确工作
─ [ ] CORS 配置正确
─ [ ] 前端页面可访问
─ [ ] 完整工作流通畅
```

---

## 📞 常见问题

**Q: 测试时出现 SSL 错误**  
A: 这是正常的（自签名证书）。脚本已配置忽略 SSL 验证。

**Q: 我的密码不是 pcLyuadmin2026**  
A: 修改脚本顶部的常量或使用环境变量。

**Q: 如何在 CI/CD 中运行测试**  
A: 在 GitHub Actions 中添加测试步骤（见上面的示例）。

**Q: 测试失败时怎么办**  
A: 按照"调试步骤"部分逐一排查。

---

## 📚 相关文档

- [DEPLOYMENT_PRODUCTION.md](DEPLOYMENT_PRODUCTION.md) — 完整部署指南
- [DEPLOYMENT_QUICKSTART.md](DEPLOYMENT_QUICKSTART.md) — 快速参考
- [backend/api_server.py](backend/api_server.py) — API 实现

---

**状态**: ✅ 生产就绪  
**更新**: 2026-12-05  
**支持**: 两种脚本语言（Bash 和 Python）
