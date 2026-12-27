# 智藥管家 SmartMed 2.0（Project-SmartMed）

高齡者跨院智慧用藥安全系統：整合 **2D 藥單 OCR 與個資自動遮蔽**、**4 層確定性臨床安全引擎**、**Closed-Set 三階段藥丸外觀核對**，以及 **Android 長輩端／家屬即時照護儀表板**。

| 項目 | 實測指標 |
| --- | --- |
| 臨床知識庫（`data/drugs.db`） | **66,594+** 筆 TFDA 藥證（22,561 活躍）· **6,486+** 筆外觀紀錄 · **12** 張資料表 |
| 雙層藥物交互作用（DDI） | **63,144** 條（Tier 1 中文精選 **33** 條優先 ＋ Tier 2 DDInter 2.0 **63,111** 條，零重複告警） |
| 運行時資料庫（`data/smartmed_app.db`） | **9** 張資料表（與唯讀臨床庫完全分離） |
| 後端 API（FastAPI） | **28** 支端點 ＋ SSE 即時事件推播（見 [docs/api.md](docs/api.md)） |
| 藥丸偵測／分割模型（`YOLO11s-seg ONNX`） | `box mAP50 = 96.1%` · `mask mAP50 = 95.0%` · `hard_neg_fpr = 0.0%` |
| 藥丸外觀向量模型（`DINOv2-small LoRA`） | ePillID unseen Top-1 `41.6% → 76.9%`（Sub-center ArcFace） |
| 自動化測試（離線模式） | **48 / 48** Python 單元測試 ＋ **28 / 28** Android JVM 測試 ＋ **10 / 10** Hub Worker 測試 |

---

## 核心能力

### 1. 2D 藥單 OCR 與隱私防護
- 以 `RapidOCR` 還原表格 2D 座標並支援傾斜矯正，正確解析分數劑量（如 `1/2 錠`）、`BID/TID/QID/HS/PRN` 與飯前／飯後；無法確定配對的列誠實標記給使用者確認。
- 原圖僅於記憶體處理且不落盤，自動遮蔽台灣身分證字號、居留證、手機與姓名等個資。

### 2. 4 層確定性臨床安全引擎
所有警示皆對應明確臨床規則與藥師諮詢建議，不依賴會產生幻覺的自由生成分數：
- **過敏類別交叉攔截**：依主成分與藥理類別（如盤尼西林、NSAIDs、磺胺類）判斷確定過敏與交叉提醒。
- **跨院時間窗重複用藥與肝毒上限**：追蹤不同醫療院所仍在服用的同成分／同類別藥品，並攔截 `PARACETAMOL` 跨院每日總量超過 `3,000 mg` 的肝毒風險。
- **雙層 DDI 交互作用檢查**：Tier 1 精選 33 條中文高危規則永遠優先於 Tier 2 DDInter 2.0（63,111 條），避免重複跳窗。
- **AGS 2023 Beers Criteria 與抗膽鹼負荷（ACB）**：針對 ≥65 歲長輩標示跌倒／嗜睡等高齡不當用藥風險，並排除不屬禁忌的緩釋劑型。

### 3. Closed-Set 個人藥丸三階段混合核對
不做「全台上萬種盲猜」，改以當餐已確認藥單做 **K 選 K 封閉集合核對**：
1. **偵測分割**：`YOLO11s-seg ONNX`（缺權重時自動降級 OpenCV）框出每顆藥丸並支援 A5 ArUco 核對墊（±0.35 mm）。
2. **外觀向量與匈牙利指派**：`DINOv2-small LoRA`（RGB 128 雙域灰底正規化）搭配顆次級匈牙利最佳指派與 Split Conformal Guard（誤通過率 ≤ α）。
3. **刻字輔助核對（選配）**：2×2 拼圖本地 `PP-OCRv6` 刻字比對＋翻面再拍引導（另支援選配 VLM），低信心誠實拒答。
4. **放大對照證據**：回傳標註預覽圖、每顆藥丸截圖與官方參考圖並排，方便長輩與照顧者複核。

### 4. 雙端即時照護閉環
- **Android 長輩端（`App/`）**：台灣撕頁農民曆高齡介面、G5-B C3 品牌圖示、`PillVerifyActivity`（6 種白話判定與國語語音朗讀）、完整 v2 API 整合、離線服藥佇列自動回補（`POST /api/v2/adherence/sync`）與 API 36 安全通知。
- **家屬即時戰情室（`server/web/`）**：正式版「藥房索引櫃」設計（3 視圖），6 位數配對碼免帳密連線，透過 SSE 即時同步服藥與風險事件。

### 5. 5 層消融評測與正式部署文件
- **API 參考手冊（28 支端點）**：[docs/api.md](docs/api.md)
- **正式 HTTPS 部署與連線穩定指南**：[docs/deployment.md](docs/deployment.md)
- **5 層消融與 Split Conformal 校準腳本**：

```powershell
# 執行合成 3 案例 5 層消融自檢
$env:SMARTMED_ENABLE_DINOV2='0'; $env:SMARTMED_ENABLE_VLM='0'; $env:SMARTMED_ENABLE_LOCAL_IMPRINT='0'
python tools/eval_pill_verify.py --demo-self-check --ablation

# 使用真實標註集執行 5 層消融並匯出 Markdown / CSV
python tools/eval_pill_verify.py --gt path\to\gt.json --ablation --export-md docs\ablation.md --export-csv docs\ablation.csv

# Split Conformal 校準並輸出閾值檔
python tools/eval_pill_verify.py --calib-gt path\to\calib.json --gt path\to\blind.json --calibrate --alpha 0.02
```

---

## 系統架構總覽

```mermaid
flowchart TD
    subgraph CLIENTS["使用端 Clients"]
        AND["Android 長輩端 (App/)"]
        WEB["家屬 Web 儀表板原型 (server/web/)"]
    end

    subgraph API["FastAPI 後端 (server/)"]
        MAIN["server/main.py (26 支端點)"]
        SSE["server/events.py (SSE 即時推播)"]
    end

    subgraph VISION["視覺與 AI 辨識管線 (server/vision/)"]
        OCR["prescription_ocr.py (RapidOCR 2D + 個資遮蔽)"]
        PV["pill_verify.py (YOLO11s ONNX -> DINOv2 -> 選配 VLM)"]
    end

    subgraph CLINICAL["4 層臨床安全引擎 (server/clinical/)"]
        SAFE["normalization.py · kb.py · safety_engine.py"]
    end

    subgraph DATA["雙 SQLite 與模型權重"]
        DRUGDB[("data/drugs.db (唯讀臨床庫, 12 表)")]
        APPDB[("data/smartmed_app.db (運行時庫, 9 表)")]
        MODEL["models/pill_detector.onnx (mAP50=93.2%)"]
    end

    AND -->|"HTTP / JSON"| MAIN
    WEB -->|"HTTP + SSE"| MAIN
    MAIN --> SSE
    MAIN --> OCR
    MAIN --> PV
    MAIN --> SAFE
    PV --> MODEL
    OCR --> SAFE
    SAFE --> DRUGDB
    MAIN --> APPDB
```

完整 7 張架構圖與 45 筆檔案速查表請見 **[docs/architecture.md](docs/architecture.md)**。

---

## 團隊協作與 AI 同步中樞（Team & AI Sync Hub 2.0）

為方便全組與各組員的 AI 代理同步最新進度、決策與資源，專案內建 **Cloudflare Workers + D1 + 遠端 MCP 2.0 Server**：

- **即時協作平台**：https://smartmed-hub.yoyo-labs.workers.dev/
  - 支援 **看板分欄＋右側任務抽屜**、**檔案衝突雷達**、**AI 交接記憶**、**成員身分與 `Ctrl+K` 全域搜尋**、**20 秒背景版本同步**與**雙資料庫結構速查**。
  - 任務須經人工填入確認人才能標為已完成（`pending_review` → `done` 強制閘門，前端／REST API／MCP 三層鎖死；支援「退回修改」填原因）。
  - 網頁異動即時寫入 Cloudflare D1，寫入操作受 Worker Secret `TEAM_PIN` 保護；檢視進度與 AI 查詢免口令。
- **動態 AI 同步端點**（每次請求從 D1 即時產生）：
  - 完整上下文：https://smartmed-hub.yoyo-labs.workers.dev/llms-full.txt
  - 分軌道省流量版：`https://smartmed-hub.yoyo-labs.workers.dev/llms-track/<ai-vision|backend-data|web-clinical|android-app>.txt`
  - 精簡索引：https://smartmed-hub.yoyo-labs.workers.dev/llms.txt
  - 狀態 JSON：https://smartmed-hub.yoyo-labs.workers.dev/project-state.json
  - 開工 Prompt：https://smartmed-hub.yoyo-labs.workers.dev/sync-prompt.md
- **靜態備援（Firebase Hosting）**：https://smartmed-team-hub.web.app/
- **使用手冊**：[hub/README.md](hub/README.md)（組員操作、人工確認閘門、MCP 2.0 掛載與 FAQ）
- **遠端 MCP 2.0 Server**（**11 支工具 + 6 個資源 + 3 個內建 Prompt**，貼進 Cursor / Claude Code / Antigravity MCP 設定）：

```json
{
  "mcpServers": {
    "smartmed-team-hub": {
      "url": "https://smartmed-hub.yoyo-labs.workers.dev/mcp",
      "headers": {
        "Authorization": "Bearer <TEAM_PIN（唯讀查詢可省略）>"
      }
    }
  }
}
```

> 根目錄 [AGENTS.md](AGENTS.md) 由 `tools/sync_hub.py` 自動同步，支援 `AGENTS.md` 的 AI 工具開啟本專案即會自動遵守團隊規範與禁區。

---

## 快速開始（Windows PowerShell）

### 1. 安裝後端依賴

```powershell
pip install -r server/requirements.txt
```

### 2. 重建臨床知識庫（`data/drugs.db`）

```powershell
python tools/bootstrap_kb.py --download-all
```

### 3. 取得藥丸偵測模型（選配，缺檔自動降級 OpenCV）

從團隊共享 Google Drive `SmartMed_Models` 下載 `pill_detector.onnx` 與 `training_metrics.json`，放到 `models/` 目錄下。訓練流程見 [notebooks/SmartMed_YOLO11_Pill_Train.ipynb](notebooks/SmartMed_YOLO11_Pill_Train.ipynb)。

### 4. 啟動後端 API 與 Web 測試原型

```powershell
uvicorn server.main:app --reload
```

啟動後瀏覽 `http://127.0.0.1:8000/dashboard/`（健康檢查：`GET /api/v2/health`）。

### 5. 執行離線自動化測試

```powershell
$env:SMARTMED_ENABLE_DINOV2 = "0"
$env:SMARTMED_ENABLE_VLM = "0"
python -m unittest discover -s tests -q
```

### 6. 同步本地掃描指標與網頁至雲端 D1

```powershell
$env:SMARTMED_HUB_PIN = "<團隊口令>"
python tools/sync_hub.py --base-url https://smartmed-hub.yoyo-labs.workers.dev/ --push https://smartmed-hub.yoyo-labs.workers.dev
```

（僅更新程式碼指標、`hub/` 頁面與補新任務，**不會覆蓋**雲端已人工確認的任務狀態。）

### 7. 建置 Android 長輩端 App

```powershell
cd App
.\gradlew assembleDebug
```

---

## 專案目錄結構

| 分類 | 路徑 | 說明 |
| --- | --- | --- |
| 使用端（Android） | `App/` | 長輩端 Android 專案（7 個 Activity、提醒、語音播報） |
| 使用端（Web 原型） | `server/web/` | 家屬 Web 戰情室測試原型／模板（Stage 4 正式重構） |
| 靜態設計原型 | `prototype/index.html` | 互動設計原型 |
| 後端 API 與事件 | `server/` | FastAPI 26 支端點、SSE 推播、雙庫存取與 Dockerfile |
| 視覺與 AI 辨識 | `server/vision/` | 2D 藥單 OCR、YOLO11s ONNX、DINOv2-small、選配 VLM |
| 臨床安全引擎 | `server/clinical/` | 成分正規化、TFDA 查詢、4 層安全檢查 |
| 資料庫與模型 | `data/`、`models/` | `drugs.db`、`smartmed_app.db`、`pill_detector.onnx` |
| 資料工程與測試 | `tools/`、`notebooks/`、`tests/` | 匯入腳本、Colab 訓練筆記、離線評測、30 項自動化測試 |
| 團隊協作平台 | `hub/`、`workers/smartmed-hub/` | 互動看板、`llms*.txt`、Cloudflare Worker 與 MCP Server |
| 文件與規格 | `PRODUCT.md`、`DESIGN.md`、`docs/` | 產品定位、視覺規範、API 文件與架構圖 |

> [!CAUTION]
> **開發禁區與隱私規範**
> - **請勿修改歷史遺留區**：`Project-SmartMed/`、根目錄 `meds.db`、`yolov8n.pt`、`yolov8n.onnx`、`test_pill.jpg`。
> - **禁止提交機敏資料**：任何真實藥單、藥丸照片、個資、API 金鑰或 `TEAM_PIN` 嚴禁 commit 進 Git。

---

## 相關文件索引

- [docs/architecture.md](docs/architecture.md) — 完整 7 張 Mermaid 架構圖與檔案速查表
- [docs/smartmed_v2_team_proposal.md](docs/smartmed_v2_team_proposal.md) — 系統重構計畫書、分工契約與 3 分鐘 Demo 腳本
- [docs/api.md](docs/api.md) — API 介面說明
- [PRODUCT.md](PRODUCT.md) — 產品定位與核心目標
- [DESIGN.md](DESIGN.md) / [App/DESIGN.md](App/DESIGN.md) — 視覺與無障礙設計規範
- [AGENTS.md](AGENTS.md) — 團隊 AI 共同開發守則

---

## 資料來源與免責聲明

- **臨床與外觀資料來源**：衛生福利部食品藥物管理署開放資料（TFDA `InfoId=36` 藥品許可證、`InfoId=42` 藥品外觀）、DDInter 2.0 國際交互作用資料庫、AGS 2023 Beers Criteria。
- **免責聲明**：本系統為大專院校專題研究與輔助核對工具，不構成醫療診斷或處方建議；任何停藥、換藥或劑量調整請一律諮詢醫師或藥師。
