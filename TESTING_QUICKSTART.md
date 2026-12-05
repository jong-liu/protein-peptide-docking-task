# 🚀 集成测试 — 快速检查（5 分钟）

> 验证前后端连接是否正常工作

---

## 📋 一键快速测试

### 方法 1️⃣: Python 脚本（推荐）

```bash
# 1. 安装依赖（首次）
pip install requests

# 2. 运行测试（本地）
python3 scripts/integration-test-production.py http://localhost:5000

# 或生产服务器
python3 scripts/integration-test-production.py https://140.114.98.97:5000
```

**预期输出**:
```
✅ PASS: 健康检查成功
✅ PASS: 管理员登录成功
✅ PASS: 演示用户登录成功
✅ PASS: 获取 Jobs 列表成功
...
✅ 所有测试通过！前后端连接正常
```

---

### 方法 2️⃣: Bash 脚本（无依赖）

```bash
# 授予执行权限
chmod +x scripts/integration-test-production.sh

# 运行测试
bash scripts/integration-test-production.sh https://140.114.98.97:5000
```

---

### 方法 3️⃣: 手动 curl 测试（1 分钟）

```bash
# 1. 健康检查
curl -k https://140.114.98.97:5000/api/health

# 2. 登录（获取 Token）
TOKEN=$(curl -s -k -X POST https://140.114.98.97:5000/api/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"pcLyuadmin2026"}' | grep -o '"token":"[^"]*' | cut -d'"' -f4)

echo "Token: $TOKEN"

# 3. 获取 Jobs（使用 Token）
curl -k -H "Authorization: Bearer $TOKEN" https://140.114.98.97:5000/api/jobs

# 4. 验证前端
curl -s https://jong-liu.github.io/protein-peptide-docking-task | grep -c "app.js"
```

---

## ✅ 核心验证点（3 分钟）

| 验证项 | 命令 | 期望 |
|--------|------|------|
| **后端运行** | `curl -k https://140.114.98.97:5000/api/health` | HTTP 200 + `{"status":"ok"}` |
| **Admin 登录** | `curl -k -X POST ... /api/login` | HTTP 200 + JWT token |
| **Demo 登录** | 同上（demo/密码） | HTTP 200 + JWT token |
| **认证工作** | `curl -k -H "Authorization: Bearer ..." /api/jobs` | HTTP 200 + jobs 列表 |
| **权限控制** | `curl -k /api/jobs` (无 token) | HTTP 401 |
| **Admin 权限** | `curl -k -H "Authorization: ..." /api/admin/users` | HTTP 200 |
| **Demo 被拒** | `curl -k -H "Authorization: Bearer demo_token" /api/admin/users` | HTTP 403 |
| **前端可访问** | `curl https://jong-liu.github.io/protein-peptide-docking-task` | HTTP 200 |

---

## 🔧 故障排除（3 分钟）

| 症状 | 原因 | 修复 |
|------|------|------|
| `Connection refused` | 后端未运行 | `sudo systemctl start docking-api` |
| `SSL certificate problem` | 自签名证书（正常） | 脚本已忽略，或使用 `curl -k` |
| `{"error": "Invalid credentials"}` | 密码错误 | 检查 `ADMIN_PASSWORD` / `DEMO_PASSWORD` |
| HTTP 401 (login) | 用户不存在 | 重初始化：删除 users.json，重启服务 |
| HTTP 403 (admin) | 权限不足 | 确认用户 role 是否为 "admin" |
| CORS error | CORS 配置错误 | 检查 `.env` 的 `CORS_ORIGINS` |
| `502 Bad Gateway` | Nginx 配置错误 | 运行 `sudo nginx -t` |

---

## 📊 测试结果解读

### ✅ 全部通过
```
📊 测试摘要:
  总计: 10
  通过: 10
  失败: 0
✅ 所有测试通过！前后端连接正常
```
→ **可以部署**

### ⚠️ 部分失败
```
📊 测试摘要:
  总计: 10
  通过: 7
  失败: 3
❌ 有 3 个测试失败
```
→ **需要调试**（参考故障排除表）

---

## 🎯 部署前检查清单

```
后端
─ [ ] 服务运行: sudo systemctl status docking-api
─ [ ] 健康检查: curl -k https://140.114.98.97/api/health ✅ 200
─ [ ] 登录成功: admin 和 demo 都能登录 ✅
─ [ ] Jobs 列表: 认证后能获取 ✅
─ [ ] 权限控制: demo 被拒访问 /api/admin/users ✅

前端
─ [ ] 页面可访问: https://jong-liu.github.io/... ✅ 200
─ [ ] 包含 app.js ✅
─ [ ] API 端点正确: const DEFAULT_API_BASE = "https://140.114.98.97:5000"

集成
─ [ ] 能从前端登录 ✅
─ [ ] 能从前端查看 Jobs ✅
─ [ ] 能从前端提交 Job ✅
─ [ ] 整个工作流通畅 ✅
```

---

## 📞 快速诊断

```bash
# 一键诊断脚本（生成诊断报告）
echo "=== 系统信息 ===" && uname -a && echo
echo "=== Python ===" && python3 --version && echo
echo "=== 后端状态 ===" && sudo systemctl status docking-api --no-pager && echo
echo "=== Nginx 状态 ===" && sudo systemctl status nginx --no-pager && echo
echo "=== 端口检查 ===" && sudo ss -tlnp | grep -E "(80|443|5000)" && echo
echo "=== 健康检查 ===" && curl -s -k https://localhost/api/health && echo
echo "=== 日志 ===" && sudo journalctl -u docking-api -n 10 --no-pager
```

---

## 🚀 我应该怎么做？

### 场景 1: 刚部署完（或准备部署）
1. 阅读此文档（本文件）— **现在**
2. 运行 Python 脚本 — **1 分钟**
3. 检查所有测试是否通过 — **2 分钟**

### 场景 2: 有测试失败
1. 记下失败的测试名称
2. 参考"故障排除"表找到原因
3. 执行修复命令
4. 重新运行测试

### 场景 3: 准备上线前
1. 运行完整测试（Python 脚本）
2. 生成测试报告：`python3 ... 2>&1 | tee test-report.txt`
3. 检查所有项通过
4. 存档报告作为部署记录

---

## ⏱️ 预计耗时

| 操作 | 耗时 |
|------|------|
| 安装 requests | 30 秒 |
| 运行全部测试 | 1-2 分钟 |
| 解读结果 | 30 秒 |
| 修复单个问题 | 2-5 分钟 |
| **总计（成功路径）** | **3-5 分钟** |
| **总计（有问题）** | **5-15 分钟** |

---

## 📌 记住这些密钥

```bash
# 管理员账户
admin / pcLyuadmin2026

# 演示账户
demo / pcLyudemo2026

# API 基地址
https://140.114.98.97:5000

# 前端
https://jong-liu.github.io/protein-peptide-docking-task
```

---

**下一步**: 
- 所有测试通过？→ 可以部署 ✅
- 有测试失败？→ 参考完整指南 [INTEGRATION_TESTING_COMPLETE.md](INTEGRATION_TESTING_COMPLETE.md)

---

**生成**: 2026-12-05  
**耗时**: 5 分钟  
**难度**: ⭐ 简单
