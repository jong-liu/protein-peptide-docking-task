# 🧪 集成测试专用任务包

此目录包含针对集成测试的特殊任务配置。这些文件用于自动化测试前后端连接。

---

## 快速任务（快速完成）

```json
{
  "job_name": "Demo Quick Docking Test",
  "description": "Fast docking test for CI/CD pipeline",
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
  "parameters": {
    "docking_algorithm": "lightdock",
    "number_of_runs": 10,
    "number_of_steps": 50,
    "glowworms_per_run": 5
  },
  "post_processing": {
    "clustering_method": "rmsd",
    "clustering_threshold": 2.5,
    "top_poses": 3
  }
}
```

---

## API 请求示例

### 使用 curl

```bash
# 1. 登录获取 token
TOKEN=$(curl -s -X POST http://localhost:5000/api/login \
  -H "Content-Type: application/json" \
  -d '{"username":"demo","password":"demo"}' | \
  grep -o '"token":"[^"]*' | cut -d'"' -f4)

# 2. 提交任务
JOB_ID=$(curl -s -X POST http://localhost:5000/api/jobs \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d @demo/demo-job-task.json | \
  grep -o '"job_id":"[^"]*' | cut -d'"' -f4)

# 3. 查询任务状态
curl -s http://localhost:5000/api/jobs/$JOB_ID \
  -H "Authorization: Bearer $TOKEN" | python3 -m json.tool

# 4. 获取结果
curl -s http://localhost:5000/api/results/$JOB_ID \
  -H "Authorization: Bearer $TOKEN" | python3 -m json.tool
```

### 使用 Python

```python
import requests
import json

# API 基地址
BASE_URL = "http://localhost:5000"

# 1. 登录
response = requests.post(f"{BASE_URL}/api/login", json={
    "username": "demo",
    "password": "demo"
})
token = response.json()["token"]
headers = {"Authorization": f"Bearer {token}"}

# 2. 加载任务配置
with open("demo/demo-job-task.json") as f:
    job_config = json.load(f)

# 3. 提交任务
response = requests.post(f"{BASE_URL}/api/jobs", 
    json=job_config, 
    headers=headers
)
job_id = response.json()["job_id"]
print(f"✅ Job submitted: {job_id}")

# 4. 轮询任务状态
import time
for i in range(60):  # 最多等待 60 秒
    response = requests.get(f"{BASE_URL}/api/jobs/{job_id}", 
        headers=headers
    )
    status = response.json()["status"]
    print(f"Status: {status}")
    
    if status == "completed":
        # 5. 获取结果
        response = requests.get(f"{BASE_URL}/api/results/{job_id}", 
            headers=headers
        )
        results = response.json()
        print(f"✅ Results: {results['top_poses']} poses generated")
        break
    
    time.sleep(1)
```

---

## 验证检查清单

```bash
# 1️⃣ 检查后端 API
curl http://localhost:5000/api/health

# 2️⃣ 检查登录
curl -X POST http://localhost:5000/api/login \
  -H "Content-Type: application/json" \
  -d '{"username":"demo","password":"demo"}'

# 3️⃣ 检查 PDB 文件
wc -l demo/sample-*.pdb

# 4️⃣ 检查 JSON 配置
python3 -m json.tool demo/demo-job-task.json

# 5️⃣ 检查前端
curl -s https://jong-liu.github.io/protein-peptide-docking-task/ | grep -c "job"
```

---

**状态**: ✅ 准备好用于测试
