# 📋 Demo 資料使用指南

## 概述

此 `demo/` 目录包含了完整的示例数据，用于：
- ✅ 本地开发和测试
- ✅ 集成测试验证前后端连接
- ✅ 前端演示和功能展示
- ✅ 新用户快速上手

---

## 📁 文件清单

### **蛋白质结构文件**

| 文件 | 类型 | 用途 | 大小 |
|------|------|------|------|
| `sample-receptor.pdb` | PDB | 受体（蛋白）- 卵聚素域 | ~2 KB |
| `sample-peptide.pdb` | PDB | 肽链（配体）- 6 氨基酸 | ~2 KB |

### **任务配置文件**

| 文件 | 类型 | 用途 | 说明 |
|------|------|------|------|
| `demo-job-task.json` | JSON | 对接任务配置 | 包含完整的参数和约束 |
| `demo-results-manifest.json` | JSON | 预生成的结果示例 | 模拟完成的对接结果 |
| `demo-job-task-*.json` | JSON | 变种任务配置 | 不同参数的测试场景 |

### **使用指南**

| 文件 | 用途 |
|------|------|
| `DEMO_DATA_USAGE.md` | 本文件 - 使用指南 |
| `DEMO_API_REQUESTS.md` | API 请求示例（curl + Python） |
| `DEMO_FRONTEND_EXAMPLES.md` | 前端集成示例 |

---

## 🧬 PDB 文件详解

### `sample-receptor.pdb`

**特征**:
- 6 个氨基酸残基（ALA, SER, ASP, TRP, HIS, GLY）
- 链 ID: A
- 包含各种侧链类型（极性、非极性、芳香族、带电）
- 适合演示蛋白质结构和对接

**使用场景**:
```bash
# 查看结构
pymol demo/sample-receptor.pdb

# 或转换格式
obabel sample-receptor.pdb -O sample-receptor.mol2

# 验证 PDB 格式
python3 -c "
from Bio import PDB
parser = PDB.PDBParser()
structure = parser.get_structure('receptor', 'demo/sample-receptor.pdb')
print(f'Chains: {list(structure[0].get_chains())}')
print(f'Residues: {len(list(structure[0].get_residues()))}')
"
```

### `sample-peptide.pdb`

**特征**:
- 6 个氨基酸残基（LEU, ASP, SER, THR, ARG, GLY）
- 链 ID: A
- 包含各种二级结构倾向
- 适合演示柔性肽链对接

**使用场景**:
```bash
# 查看结构
pymol demo/sample-peptide.pdb

# 计算结构特性
python3 -c "
from Bio import PDB
parser = PDB.PDBParser()
structure = parser.get_structure('peptide', 'demo/sample-peptide.pdb')
for residue in structure[0]['A']:
    print(f'{residue.id[1]}: {residue.get_resname()}')
"
```

---

## 📊 任务配置详解

### `demo-job-task.json` 结构

```json
{
  "job_name": "Demo Lectin-Peptide Docking",
  
  // 输入文件
  "receptor": {
    "filename": "sample-receptor.pdb",
    "type": "pdb",
    "chain": "A"
  },
  "peptide": {
    "filename": "sample-peptide.pdb",
    "type": "pdb",
    "chain": "A"
  },
  
  // 对接参数
  "parameters": {
    "docking_algorithm": "lightdock",
    "number_of_runs": 100,           // 增加此值获得更多采样
    "number_of_steps": 200,
    "glowworms_per_run": 10,
    "refine_mode": "true",           // 启用 FlexPepDock 精化
    "peptide_flexibility": 0.5       // 肽链柔性参数
  },
  
  // 结合位点约束
  "constraints": {
    "binding_site": {
      "receptor_residues": [3, 4, 5, 20, 21, 34, 35],
      "type": "attractive"
    }
  },
  
  // 后处理
  "post_processing": {
    "clustering_method": "rmsd",
    "clustering_threshold": 2.5,
    "top_poses": 9                   // 返回前 9 个位置
  }
}
```

---

## 🔄 使用场景

### 场景 1️⃣: 本地开发测试

**目标**: 快速验证后端 API 功能

```bash
# 1. 启动后端
uv run python backend/api_server.py

# 2. 在另一个终端测试 API
curl -X POST http://localhost:5000/api/jobs \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_JWT_TOKEN" \
  -d @demo/demo-job-task.json

# 3. 查看提交的任务
curl http://localhost:5000/api/jobs \
  -H "Authorization: Bearer YOUR_JWT_TOKEN"
```

### 场景 2️⃣: 集成测试验证

**目标**: 验证前后端连接

```bash
# 运行集成测试脚本（使用 demo 数据）
python3 scripts/integration-test-production.py \
  https://140.114.98.97:5000 \
  --demo-data demo/demo-job-task.json

# 或使用 Bash 版本
bash scripts/integration-test-production.sh \
  https://140.114.98.97:5000
```

### 场景 3️⃣: 前端演示

**目标**: 展示前端功能

```bash
# 1. 访问前端
# https://jong-liu.github.io/protein-peptide-docking-task/

# 2. 登录（使用 demo 账户）
# 用户名: demo
# 密码: demo_password

# 3. 在提交表单中选择 demo 文件
# 或直接上传 demo/sample-*.pdb

# 4. 查看预生成的结果
# 结果会显示在 Jobs 列表中
```

### 场景 4️⃣: 新用户入门

**目标**: 帮助新用户快速理解系统

```bash
# 1. 查看 demo 文件
ls -lh demo/

# 2. 阅读文件格式
cat demo/sample-receptor.pdb | head -20
cat demo/demo-job-task.json | python3 -m json.tool

# 3. 运行示例对接（本地模拟）
python3 scripts/demo-runner.py \
  --receptor demo/sample-receptor.pdb \
  --peptide demo/sample-peptide.pdb \
  --config demo/demo-job-task.json
```

---

## 📋 任务变种库

### 变种 1: 快速对接（开发测试用）

```bash
demo/demo-job-task-quick.json
# 更少的 runs 和 steps，快速完成
```

### 变种 2: 高精度对接

```bash
demo/demo-job-task-high-accuracy.json
# 更多的 runs，更严格的聚类阈值
```

### 变种 3: 灵活肽链对接

```bash
demo/demo-job-task-flexible.json
# 高柔性系数，适合内在无序区
```

---

## 🔐 安全性和隐私

### 生产部署中的考虑

⚠️ **重要**: Demo 数据仅用于开发和测试

```bash
# 生产环境中应该：
# ✅ 使用真实的用户提交数据
# ✅ 实施适当的访问控制
# ✅ 加密敏感的结构信息
# ✅ 维护审计日志

# 不应该：
# ❌ 在生产中暴露 demo 数据的位置
# ❌ 使用 demo 账户进行真实计算
# ❌ 允许直接访问 demo 文件
```

---

## 🧪 验证和质量控制

### 验证 PDB 文件

```bash
# 检查格式
grep "^ATOM" demo/sample-receptor.pdb | wc -l

# 检查链
grep "^ATOM" demo/sample-receptor.pdb | awk '{print $5}' | sort -u

# 检查坐标范围
grep "^ATOM" demo/sample-receptor.pdb | awk '{print $6, $7, $8}' | sort
```

### 验证 JSON 配置

```bash
# 检查 JSON 格式
python3 -m json.tool demo/demo-job-task.json > /dev/null && echo "✅ Valid JSON"

# 验证必需字段
python3 -c "
import json
with open('demo/demo-job-task.json') as f:
    data = json.load(f)
    required = ['receptor', 'peptide', 'parameters']
    for key in required:
        print(f'{key}: {\"✅\" if key in data else \"❌\"}')"
```

---

## 📝 修改和扩展

### 创建自定义任务变种

```bash
# 1. 复制基础配置
cp demo/demo-job-task.json demo/demo-job-task-custom.json

# 2. 编辑参数
nano demo/demo-job-task-custom.json

# 3. 验证
python3 -m json.tool demo/demo-job-task-custom.json
```

### 添加新的 PDB 文件

```bash
# 1. 获取 PDB 文件（从 PDB 数据库）
# https://www.rcsb.org/

# 2. 转换格式（如需要）
# 使用 BioPython, PyMOL 或 OpenBabel

# 3. 验证和清理
python3 -c "
from Bio import PDB
parser = PDB.PDBParser()
structure = parser.get_structure('protein', 'your_file.pdb')
# 检查结构
"

# 4. 放入 demo/ 目录
mv your_file.pdb demo/
```

---

## 🎯 常见用途和命令快速参考

| 用途 | 命令 |
|------|------|
| 查看 PDB 结构 | `pymol demo/sample-receptor.pdb` |
| 验证 PDB 格式 | `python3 scripts/validate-pdb.py demo/sample-receptor.pdb` |
| 检查 JSON 配置 | `python3 -m json.tool demo/demo-job-task.json` |
| 提交任务 | `curl -X POST ... -d @demo/demo-job-task.json` |
| 运行集成测试 | `python3 scripts/integration-test-production.py ... --demo` |
| 生成报告 | `python3 scripts/generate-demo-report.py` |

---

## 📊 预期结果

### 任务提交

```json
{
  "job_id": "demo-20261205-001",
  "status": "submitted",
  "job_name": "Demo Lectin-Peptide Docking",
  "submitted_at": "2026-12-05T10:00:00Z"
}
```

### 任务完成

```json
{
  "job_id": "demo-20261205-001",
  "status": "completed",
  "top_poses": 9,
  "best_score": 93.73,
  "runtime_seconds": 2730,
  "top_pose_rmsd": 1.23
}
```

---

## 🆘 故障排除

| 问题 | 原因 | 解决方案 |
|------|------|--------|
| `FileNotFoundError` | PDB 文件不存在 | 确保文件在 `demo/` 目录中 |
| `json.JSONDecodeError` | JSON 格式错误 | 用 `python3 -m json.tool` 验证 |
| `400 Bad Request` | 参数无效 | 检查 JSON schema 是否匹配 |
| `401 Unauthorized` | JWT token 过期 | 重新登录获取新 token |
| `413 Payload Too Large` | 文件过大 | 使用较小的 PDB 文件 |

---

## 📚 相关文档

- [项目 README](../README.md)
- [API 文档](../API_DOCUMENTATION.md)
- [部署指南](../DEPLOYMENT_PRODUCTION.md)
- [集成测试指南](../INTEGRATION_TESTING_COMPLETE.md)
- [前端使用手册](../frontend/README.md)

---

## ✅ 检查清单

在使用 Demo 数据之前：

- [ ] PDB 文件存在且格式正确
- [ ] JSON 配置文件有效
- [ ] 后端 API 已启动
- [ ] JWT token 已获取
- [ ] CORS 配置允许请求
- [ ] 文件权限正确

---

**生成日期**: 2026-12-05  
**版本**: 1.0  
**状态**: ✅ 生产就绪
