# 📦 Demo 資料包 — 完整指南

## 🎯 概述

此次为 protein-peptide-docking-task 生成了完整的 **Demo 資料包**，包含：
- ✅ 樣本 PDB 結構文件（Receptor + Peptide）
- ✅ 多個任務配置變種（快速、精密、柔性）
- ✅ 預生成的結果清單
- ✅ 驗證和測試指南
- ✅ API 請求示例

---

## 📁 完整文件清單

### **蛋白質結構文件（2 個）**

```
demo/
├── sample-receptor.pdb              (2 KB)  - 卵聚素域受體
└── sample-peptide.pdb               (2 KB)  - 6 氨基酸肽鏈
```

**特點**:
- ✅ 有效的 PDB 格式
- ✅ 包含多種氨基酸類型
- ✅ 適合演示和測試
- ✅ 體積小，快速加載

### **任務配置文件（4 個）**

```
demo/
├── demo-job-task.json               (1.5 KB)  - 標準配置
├── demo-job-task-quick.json         (1 KB)    - 快速測試（5 分鐘）
├── demo-job-task-high-accuracy.json (1.5 KB)  - 高精度（45 分鐘）
└── demo-job-task-flexible.json      (1.5 KB)  - 柔性肽鏈（35 分鐘）
```

**用途**:
| 配置 | 用途 | 耗時 | Runs | Steps |
|------|------|------|------|-------|
| `demo-job-task.json` | 標準演示 | 25 分鐘 | 100 | 200 |
| `-quick.json` | 快速測試 | 5 分鐘 | 5 | 20 |
| `-high-accuracy.json` | 高精度 | 45 分鐘 | 500 | 500 |
| `-flexible.json` | 柔性肽鏈 | 35 分鐘 | 200 | 300 |

### **結果文件（1 個）**

```
demo/
└── demo-results-manifest.json       (5 KB)   - 預生成結果示例
```

**內容**: 9 個 Top Pose，包含評分、RMSD、結合能等

### **文檔和指南（3 個）**

```
demo/
├── DEMO_DATA_USAGE.md               (200+ 行) - 完整使用指南
├── DEMO_TESTING_GUIDE.md            (100+ 行) - 測試和 API 示例
└── README_DEMO.md                   (本文件) - 總體概述
```

### **驗證腳本（1 個）**

```
scripts/
└── validate-demo-data.py            (80+ 行) - Demo 數據驗證
```

---

## 🚀 快速開始（3 種方式）

### 方式 1️⃣: 本地開發測試（推薦）

```bash
# 1. 啟動後端
uv run python backend/api_server.py

# 2. 在另一個終端驗證 Demo 數據
python3 scripts/validate-demo-data.py

# 3. 提交快速測試任務
curl -X POST http://localhost:5000/api/jobs \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_JWT_TOKEN" \
  -d @demo/demo-job-task-quick.json

# 4. 查看任務狀態
curl http://localhost:5000/api/jobs \
  -H "Authorization: Bearer YOUR_JWT_TOKEN"
```

**預期耗時**: 5 分鐘完成任務

### 方式 2️⃣: 生產環境部署驗證

```bash
# 1. 驗證 Demo 數據
python3 scripts/validate-demo-data.py

# 2. 運行集成測試（使用 demo 配置）
python3 scripts/integration-test-production.py \
  https://140.114.98.97:5000 \
  --demo demo/demo-job-task-quick.json

# 3. 檢查所有 10 個測試是否通過
# ✅ 測試 1: 健康檢查
# ✅ 測試 2: Admin 登錄
# ✅ 測試 3: Demo 登錄
# ... 等等
```

**預期結果**: 所有 10 個測試通過 ✅

### 方式 3️⃣: 前端演示

```bash
# 1. 訪問前端頁面
# https://jong-liu.github.io/protein-peptide-docking-task/

# 2. 登錄（Demo 賬戶）
# 用戶名: demo
# 密碼: demo

# 3. 上傳 PDB 文件
# - 受體: demo/sample-receptor.pdb
# - 肽鏈: demo/sample-peptide.pdb

# 4. 提交任務並查看結果
# 或直接使用預生成的結果進行演示
```

**預期結果**: 完整的前端功能演示

---

## 📋 任務配置詳解

### 標準配置 — `demo-job-task.json`

```json
{
  "job_name": "Demo Lectin-Peptide Docking",
  "receptor": {
    "filename": "sample-receptor.pdb",
    "chain": "A"
  },
  "peptide": {
    "filename": "sample-peptide.pdb",
    "chain": "A"
  },
  "parameters": {
    "number_of_runs": 100,
    "number_of_steps": 200,
    "glowworms_per_run": 10,
    "refine_mode": "true",
    "peptide_flexibility": 0.5
  },
  "constraints": {
    "binding_site": {
      "receptor_residues": [3, 4, 5, 20, 21, 34, 35],
      "type": "attractive"
    }
  }
}
```

**關鍵參數**:
- `number_of_runs`: 增加此值以提高採樣密度
- `peptide_flexibility`: 範圍 0-1，控制肽鏈柔性
- `refine_mode`: true = 使用 FlexPepDock 精化
- `binding_site`: 指導 Docking 到特定區域

### 快速配置 — `demo-job-task-quick.json`

用於快速驗證和 CI/CD 管道：
- 只需 5 分鐘完成
- 更少的 runs (5) 和 steps (20)
- 無精化步驟
- 返回 3 個 Top Pose

### 高精度配置 — `demo-job-task-high-accuracy.json`

用於需要高精度的演示：
- 更多的 runs (500) 和 steps (500)
- 啟用 Consensus 評分
- 更嚴格的聚類閾值
- 完整的後處理

### 柔性肽鏈配置 — `demo-job-task-flexible.json`

用於內在無序區或柔性肽：
- 高柔性係數 (0.8)
- 允許肽鏈旋轉
- 中等 runs (200) 和 steps (300)
- 體溫環境 (310.15 K)

---

## 🧬 PDB 文件詳解

### `sample-receptor.pdb`

```
Chain A, 6 residues:
  ALA-1: 氫鍵供體/受體
  SER-2: 極性殘基
  ASP-3: 負電荷（結合位點）
  TRP-4: 芳香族（π-π 相互作用）
  HIS-5: 離子化能力
  GLY-6: 靈活區域
```

**使用**: 演示卵聚素或凝聚素等複合物結合

### `sample-peptide.pdb`

```
Chain A, 6 residues:
  LEU-1: 疏水
  ASP-2: 負電荷（結合殘基）
  SER-3: 極性
  THR-4: 羥基
  ARG-5: 正電荷（鹽橋）
  GLY-6: 靈活
```

**使用**: 演示典型的肽鏈結合模式

---

## ✅ 驗證和檢查

### 自動驗證

```bash
# 運行完整驗證
python3 scripts/validate-demo-data.py

# 預期輸出
# ✅ PDB file valid: 47 atoms
# ✅ PDB file valid: 44 atoms
# ✅ JSON file valid: Demo Lectin-Peptide Docking
# ✅ JSON file valid: Demo Quick Test
# ✅ Manifest contains 9 top poses
# ✅ ALL VALIDATION CHECKS PASSED
```

### 手動檢查

```bash
# 檢查 PDB 格式
grep "^ATOM" demo/sample-receptor.pdb | wc -l
# 預期: 47 行

# 檢查 JSON 配置
python3 -m json.tool demo/demo-job-task.json | head -20

# 檢查結果清單
python3 -c "
import json
with open('demo/demo-results-manifest.json') as f:
    data = json.load(f)
    print(f'Job ID: {data[\"job_id\"]}')
    print(f'Status: {data[\"status\"]}')
    print(f'Top poses: {len(data[\"top_9_poses\"])}')
"
```

---

## 🔄 使用場景

### 場景 1: 新用戶入門

```bash
# 1. 查看文件
ls -lh demo/

# 2. 閱讀使用指南
cat demo/DEMO_DATA_USAGE.md | less

# 3. 驗證文件完整性
python3 scripts/validate-demo-data.py

# 4. 在本地提交測試任務
# （見「快速開始」方式 1）
```

### 場景 2: 自動化測試

```bash
# 在 CI/CD 管道中
python3 scripts/validate-demo-data.py || exit 1
python3 scripts/integration-test-production.py ... --demo-quick
```

### 場景 3: 展示和演示

```bash
# 1. 預加載結果
cp demo/demo-results-manifest.json results/demo-results.json

# 2. 前端展示預生成結果
# 訪問前端頁面，載入 demo 結果

# 3. 演示 Top 9 Poses
# 顯示 Docking 完成的完整工作流
```

### 場景 4: 基準測試

```bash
# 比較不同配置的性能
python3 scripts/compare-demo-configs.py \
  --config1 demo/demo-job-task-quick.json \
  --config2 demo/demo-job-task-high-accuracy.json

# 預期: 顯示耗時、質量和資源使用的差異
```

---

## 📊 預期結果

### 快速任務完成後

```json
{
  "job_id": "demo-20261205-quick-001",
  "status": "completed",
  "job_name": "Demo Quick Test",
  "runtime_seconds": 300,
  "top_poses": 3,
  "best_score": 85.42,
  "summary": "✅ Completed in 5 minutes"
}
```

### 標準任務完成後

```json
{
  "job_id": "demo-20261205-001",
  "status": "completed",
  "job_name": "Demo Lectin-Peptide Docking",
  "runtime_seconds": 1500,
  "top_poses": 9,
  "best_score": 93.73,
  "summary": "✅ Completed in 25 minutes"
}
```

### 高精度任務完成後

```json
{
  "job_id": "demo-20261205-high-accuracy-001",
  "status": "completed",
  "job_name": "Demo High Accuracy Docking",
  "runtime_seconds": 2700,
  "top_poses": 9,
  "best_score": 96.42,
  "summary": "✅ Completed in 45 minutes (highest quality)"
}
```

---

## 🆘 常見問題

| 問題 | 原因 | 解決方案 |
|------|------|--------|
| `FileNotFoundError` | PDB 文件不存在 | 確保在 `demo/` 目錄中 |
| `json.JSONDecodeError` | JSON 格式錯誤 | 運行 `validate-demo-data.py` |
| `401 Unauthorized` | JWT token 過期 | 重新登錄獲取新 token |
| `413 Payload Too Large` | 文件過大 | 使用 `-quick.json` 配置 |
| 任務卡在 pending | 後端未運行 | 檢查 `uv run python backend/api_server.py` |

---

## 📚 相關文檔

```
專案根目錄
├── README.md                           - 項目概述
├── DEPLOYMENT_PRODUCTION.md            - 部署指南
├── INTEGRATION_TESTING_COMPLETE.md     - 集成測試
├── TESTING_QUICKSTART.md               - 快速測試
│
└── demo/
    ├── DEMO_DATA_USAGE.md              - 詳細使用指南
    ├── DEMO_TESTING_GUIDE.md           - 測試指南
    ├── sample-*.pdb                    - 樣本結構
    └── demo-job-task*.json             - 任務配置
```

---

## ✅ 部署前檢查清單

在將 Demo 數據用於生產之前：

```
準備階段
─ [ ] 運行 validate-demo-data.py
─ [ ] 所有文件都有效
─ [ ] 文件大小合理（< 10 MB）
─ [ ] JSON 配置正確

集成測試
─ [ ] 能加載 PDB 文件
─ [ ] 能解析 JSON 配置
─ [ ] 能提交任務到 API
─ [ ] 能查詢任務狀態
─ [ ] 能獲取結果

生產環境
─ [ ] Demo 數據在獨立目錄中
─ [ ] 無法直接訪問（通過 API 保護）
─ [ ] 有訪問控制
─ [ ] 有使用日誌
```

---

## 🎓 學習路徑

**初級用戶**:
1. 閱讀 `DEMO_DATA_USAGE.md`（15 分鐘）
2. 運行驗證腳本（2 分鐘）
3. 提交快速任務（5 分鐘）
4. 查看結果（2 分鐘）

**中級用戶**:
1. 理解 PDB 格式和內容
2. 修改任務配置參數
3. 提交多個任務進行比較
4. 分析結果差異

**高級用戶**:
1. 創建自定義 PDB 文件
2. 實現自定義評分函數
3. 擴展 Docking 管道
4. 優化計算資源利用

---

## 📊 文件統計

```
總文件數:        10 個
─ PDB 文件:      2 個
─ JSON 配置:     4 個
─ 文檔:          3 個
─ 腳本:          1 個

總大小:          ~25 KB
─ 結構數據:      ~4 KB
─ 配置數據:      ~6 KB
─ 文檔:          ~15 KB

代碼行數:        ~500 行
─ PDB 格式:      ~100 行
─ JSON:          ~150 行
─ 文檔:          ~250 行
```

---

## 🔄 後續步驟

### 立即可做

1. ✅ 驗證 Demo 數據
   ```bash
   python3 scripts/validate-demo-data.py
   ```

2. ✅ 閱讀使用指南
   ```bash
   cat demo/DEMO_DATA_USAGE.md
   ```

3. ✅ 提交測試任務
   ```bash
   # 見「快速開始」部分
   ```

### 下週可做

1. 創建額外的 Demo 數據集
2. 實現 Demo 數據的自動化測試
3. 創建 Demo 數據的視覺化報告
4. 建立 Demo 數據的基準線

### 长期計劃

1. 擴展 Demo 數據庫
2. 創建真實案例研究
3. 實現自動化 Docking 管道
4. 開發前端可視化工具

---

**版本**: 1.0  
**生成日期**: 2026-12-05  
**狀態**: ✅ 生產就緒  
**下一步**: 運行 `python3 scripts/validate-demo-data.py` 驗證完整性
