# 智藥管家 Team & AI Sync Hub 2.0 使用手冊

這份手冊專門給 **專題組員** 與 **維護者** 看，3 分鐘學會怎麼在網頁同步進度、人工驗收、留下 AI 交接記憶，以及讓每個人的 AI 工具自動抓到專案最新狀態。

---

## 快速入口總表

| 用途 | 網址 / 位置 | 需要口令？ |
| --- | --- | --- |
| **正式即時平台**（Cloudflare Workers + D1） | https://smartmed-hub.yoyo-labs.workers.dev/ | 檢視免口令；編輯／確認需口令 |
| **遠端 MCP 2.0 Server**（給組員 AI 直連） | `https://smartmed-hub.yoyo-labs.workers.dev/mcp` | 查詢免口令；提交／交接需口令 |
| 完整 AI 上下文（即時動態產生） | https://smartmed-hub.yoyo-labs.workers.dev/llms-full.txt | 免口令 |
| 分軌道低流量 AI 上下文（4 軌） | `https://smartmed-hub.yoyo-labs.workers.dev/llms-track/<track>.txt` | 免口令 |
| 精簡 AI 索引（即時動態產生） | https://smartmed-hub.yoyo-labs.workers.dev/llms.txt | 免口令 |
| 機器可讀狀態 JSON | https://smartmed-hub.yoyo-labs.workers.dev/project-state.json | 免口令 |
| 分角色開工 Prompt 範本 | https://smartmed-hub.yoyo-labs.workers.dev/sync-prompt.md | 免口令 |
| 靜態備援網址（Firebase Hosting） | https://smartmed-team-hub.web.app/ | 唯讀靜態快照 |

> `<track>` 可填：`ai-vision`、`backend-data`、`web-clinical`、`android-app`。  
> 團隊編輯口令（`TEAM_PIN`）僅存於 Cloudflare Worker Secret，請私訊維護者索取，**嚴禁貼進 Git 或公開群組**。

---

## 一、組員網頁日常操作（免碰 Git／JSON）

### 1. 設定成員身分與快速導覽
- 點右上角 **「成員身分」** 設定自己的名字與主要軌道（記在瀏覽器中），之後「只看我的軌道」、「我來認領」、「人工確認完成」與交接紀錄都會自動帶入。
- 按 **`Ctrl+K`（Mac 為 `⌘K`）** 開啟全域快速搜尋面板，可瞬間跳轉任務、複製 API 路徑、查資料表或執行快捷動作。
- 線上模式每 20 秒自動背景偵測雲端版本，其他組員更新進度或完成驗收時會自動同步。

### 2. 解鎖編輯（只需要輸一次）
1. 點右上角的 **「解鎖團隊編輯」** 按鈕。
2. 輸入維護者提供的團隊口令 → 按 **「驗證並解鎖」**。

### 3. 看板檢視、任務抽屜與人工確認閘門
- 可切換 **「看板分欄」**（待開始／進行中／待人工確認／已人工確認完成）與 **「精簡卡片」**。
- 點任意任務卡片會開啟右側 **任務詳情抽屜**，可編輯標題、軌道、負責人、優先級、檔案、驗收標準、備註，或直接刪除誤建任務。
- 任務狀態流轉受三層強制鎖定（前端／REST API／MCP）：

```text
待開始 (todo) → 進行中 (in_progress) → 待人工確認 (pending_review) → 已人工確認完成 (done)
                                              │
                                              └─ 退回修改（填原因）→ 進行中 (in_progress)
```

- **一般下拉選單與 AI 工具都無法直接選「已完成」**。
- 進入「待人工確認」後，由真人組員於抽屜內核對驗收標準：通過則點 **「人工確認完成」**；需補強則點 **「退回修改」** 並填原因，系統會自動記進備註與團隊動態。

### 4. AI 交接記憶、共享資源與架構決策
- **AI 與組員交接記憶**：收工時記一筆（做了什麼、改了哪些檔、測試結果、下一步、卡點），或由 AI 透過 MCP `post_handoff` 寫入，會自動出現在網頁、`llms-full.txt` 與分軌道上下文。
- **共享資源庫**：可直接於網頁新增／移除連結、常用指令與路徑（連結僅允許 `http://` / `https://`）。
- **團隊決策（ADR）**：可直接鎖定新決策並即時同步給所有組員與 AI。
- **架構圖與資料庫**：除了 6 張可縮放／下載 SVG 的互動架構圖，也內建可搜尋的 **雙資料庫結構速查**（`drugs.db` 12 表 + `smartmed_app.db` 9 表）。

---

## 二、讓你的 AI 自動同步（3 種方式任選）

### 方式 1（最推薦）：掛載遠端 MCP 2.0 Server
打開平台 **「AI 與 MCP 同步中心」** 可直接切換 **Cursor / Claude Code 指令 / Antigravity / 通用 JSON** 一鍵複製，也能點 **「測試連線」** 即時驗證端點延遲與工具清單。

Claude Code 一行指令：
```bash
claude mcp add --transport http smartmed-team-hub https://smartmed-hub.yoyo-labs.workers.dev/mcp --header "Authorization: Bearer <TEAM_PIN>"
```

提供 **11 支工具 + 6 個資源 + 3 個內建 Prompt**：
- 唯讀查詢（免口令）：`get_project_overview`、`list_tasks`、`get_role_context`、`get_api_routes`、`get_db_schema`、`check_file_conflicts`、`list_handoffs`
- 寫入協作（需口令）：`claim_task`、`submit_task_update`（**嚴禁 `done`，完工限填 `pending_review`**）、`post_handoff`、`add_resource`
- 資源：`smartmed://llms-full`、`smartmed://project-state`、`smartmed://track/{ai-vision|backend-data|web-clinical|android-app}`
- 內建 Prompt：`start_work`、`handoff_summary`、`human_review_checklist`

### 方式 2（免設定、網頁版 AI 通用）
- 貼上自己軌道的精簡網址（省 token）：`https://smartmed-hub.yoyo-labs.workers.dev/llms-track/<track>.txt`
- 或在 **「AI 與 MCP 同步中心」** 選軌道 → **「複製這份 Prompt」**（會自動帶入最新交接紀錄與檔案碰撞提醒）。

### 方式 3（本機開專案自動生效）
`git pull` 後，支援 [AGENTS.md](../AGENTS.md) 的 AI 工具會自動讀取團隊守則、禁區、分軌道路徑與 MCP 端點。

---

## 三、維護者指令（PowerShell）

### 1. 升級 D1 資料表與部署新版 Worker（若首次升級至 2.0）
> 註：新版 Worker 具備零停機相容機制，即使尚未手動跑 `0002_boost.sql` 也不會報錯，但仍建議正式套用 migration 建立索引。

```powershell
# 套用 D1 migration 0002（於 workers/smartmed-hub）
npx wrangler d1 execute smartmed-hub-db --remote --file=./workers/smartmed-hub/migrations/0002_boost.sql

# 部署新版 Worker
npx wrangler deploy workers/smartmed-hub/src/index.js --name smartmed-hub
```

### 2. 雙向同步（本機 ↔ Cloudflare D1）

```powershell
# (A) 從雲端 D1 拉回最新人工確認狀態、資源、決策與 AI 交接紀錄（免口令）
python tools/sync_hub.py --pull https://smartmed-hub.yoyo-labs.workers.dev

# (B) 推送本機程式碼指標、新版 hub/index.html 與新任務至雲端 D1（不覆蓋雲端既有任務狀態）
$env:SMARTMED_HUB_PIN = "<團隊口令>"
python tools/sync_hub.py --base-url https://smartmed-hub.yoyo-labs.workers.dev/ --push https://smartmed-hub.yoyo-labs.workers.dev
```

### 3. 執行自動化測試

```powershell
# Python 後端與同步器離線測試
$env:SMARTMED_ENABLE_DINOV2='0'; $env:SMARTMED_ENABLE_VLM='0'; python -m unittest discover -s tests -q

# Cloudflare Worker + D1 + MCP 2.0 測試（Node 24 內建 SQLite，免外部依賴）
node --test workers/smartmed-hub/test/worker.test.mjs
```

---

## 四、自動化同步與 Discord 即時通知設定（一次性）

Hub 2.1 以 **Cloudflare D1** 為任務狀態與交接的單一真相中心，並由 **GitHub Actions** 自動同步所有分支的程式碼變動與 PR 動態（零手動 `--push`）：

1. **GitHub Actions 自動推播到雲端 Hub**
   - 到 GitHub Repo **Settings → Secrets and variables → Actions → New repository secret**
   - 名稱：`SMARTMED_HUB_PIN`
   - 值：團隊口令（與 Cloudflare Worker Secret `TEAM_PIN` 相同）
   - 設定完成後：
     - 推送到任意分支 → 自動呼叫 `POST /api/git-event` 記錄推送者、變更規模、Commit 清單、異動檔案、撞檔提醒與 AI 交接紀錄
     - 開啟／重開／合併 PR → 自動記錄 PR 動態
     - 推送到 `main`（全組唯一主幹分支；大改動開短分支 PR 測過即合並刪除）→ 額外自動更新雲端快照（API、資料表、測試數與網頁介面）且保留所有已人工確認的任務狀態

2. **Discord 頻道即時通知**
   - 在 Discord 頻道「編輯頻道 → 整合 → Webhooks → 新增 Webhook」複製 Webhook 網址
   - 設定進 Cloudflare Worker Secret `DISCORD_WEBHOOK_URL`（勿貼進 Git 或公開群組）
   - 驗證通知連線：

```powershell
$env:SMARTMED_HUB_PIN = "<團隊口令>"
Invoke-RestMethod -Method Post -Uri "https://smartmed-hub.yoyo-labs.workers.dev/api/integrations/discord/test" -Headers @{ "X-Team-Pin" = $env:SMARTMED_HUB_PIN } -ContentType "application/json" -Body '{"actor":"測試"}'
```

> 網頁上方也會依 `GET /api/health` 的 `discord_configured` 顯示「Discord 通知：已連線 / 未設定」（絕不會外洩 Webhook 網址）。
