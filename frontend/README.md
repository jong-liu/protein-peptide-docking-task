# 前端輸入頁面

`index.html` + `app.js` + `style.css`，純靜態，無建置步驟。

## 本機啟動

```bash
# 1. 後端（127.0.0.1:5000）
.venv/bin/python backend/api_server.py

# 2. 前端靜態伺服器
cd frontend && python3 -m http.server 8778 --bind 127.0.0.1
```

開 <http://127.0.0.1:8778/index.html>，以 `backend/.env` 裡的 `DEMO_USERNAME` /
`DEMO_PASSWORD` 登入。

**port 必須在 `CORS_ORIGINS` 內。** `backend/.env` 目前允許 8777 與 8778；換 port
要同步修改，否則瀏覽器會擋下所有 API 請求（curl 不受影響，因為 CORS 只由瀏覽器
強制）。本機 8777 常被另一個專案（kif2c-binding-platform）占用，所以預設用 8778。

> ⚠️ 後端網址**已寫死**在 `app.js` 的 `DEFAULT_API_BASE`（`https://ppdock.biobug.ai`），
> 登入頁不再有「API Base」欄位。所以上面本機靜態頁預設會連**線上**後端，不是
> 本機 :5000。要對本機後端測試，暫時改 `DEFAULT_API_BASE` 為 `http://localhost:5000`
> （勿 commit）。部署與固定網址細節見 [`DEPLOY.md`](DEPLOY.md) 與
> [`../DEPLOY_NAMED_TUNNEL.md`](../DEPLOY_NAMED_TUNNEL.md)。

## 輸入方式

| 欄位 | 支援 | 說明 |
|---|---|---|
| Receptor | **僅 PDB**（上傳檔案或貼上內容） | 檔案優先於貼上內容 |
| Peptide | 序列 **或** PDB | 序列由伺服器以 PyRosetta 建延伸構型 |
| 結合位點 | 選填 | `A:152`、`A:120-140`、`A:152,A:156` |

Receptor 不支援序列輸入：pipeline 沒有結構預測步驟，無從把序列折疊成結構。
該模式在 UI 上已停用，後端也會以 400 明確拒絕。「批量 CSV」同樣停用——任務契約是
一個任務一條 peptide。

結合位點**不接受** `A:Y45` 這種帶殘基字母的寫法；殘基名由 pipeline 自結構查出。
前端會把範圍展開成逐一殘基再送出。

**Chain 自動偵測（上傳 PDB 時）**：chain 欄位的語意是「上傳檔裡哪條鏈是 receptor/
peptide」，必須真的存在於檔案，否則後端 `has_chain` 會拒收。前端在送出前會讀取上傳
PDB 的實際鏈：指定鏈存在就用；不存在但檔案只有一條鏈就自動改用該鏈並提示；多鏈
歧義則直接在前端報「可用的鏈：…」。序列模式不受影響（chain 是要建的目標鏈，預設 B）。

## 結構如何到伺服器

job 契約（`receptor.path`）指的是**伺服器端路徑**，而瀏覽器只有使用者本機的檔案。
因此流程是兩步：

1. `POST /api/upload`（multipart，需帶 token）→ 驗證是含 ATOM/HETATM 的 PDB，
   存到 `backend/data/uploads/<user_id>/<random>_<name>.pdb`，回傳該路徑
2. `POST /api/jobs`，`receptor.path` 填上一步回傳的路徑

送出時頁面會列出實際上傳的檔名與原子數，可據此核對。

**路徑是受限的。** `path` 是使用者可控的 JSON 而伺服器會直接開檔，所以只允許
`backend/data/uploads/` 與 repo 的 `demo/`；其餘一律 400。符號連結會先解析再
檢查，無法藉此跳出允許範圍。要指向其他位置（例如叢集共用儲存）請設
`ALLOWED_INPUT_ROOTS`（以 `os.pathsep` 分隔）。

## 注意事項

- **Refinement decoy 數**：預設 1，Rosetta 建議至少 200（每個約 3 CPU-分鐘）。
  低於 200 時 manifest 會帶「取樣不足」警告，該結果不應用於科學結論。
- **指定結合位點時 Swarms 欄位會被忽略**：LightDock 改以每個受限殘基配置 swarm。
- **最終報告分數已接真實值**：`Top9SelectionStage` 會把每個 pose join 到
  `flexpeptide/refinement_scores.json` 的 `total_score`，`ReportStage` 透傳
  `score`/`cluster_id`/`num_clusters` 到 `report/ranked_poses.csv`；無分數寫空白
  而非假 0.0。
