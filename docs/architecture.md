# 智藥管家（SmartMed 2.0）系統架構圖表

> 更新日期：2026-12-28  
> 本文所有目錄、API 端點、資料庫欄位與筆數皆直接對應本機原始碼與 SQLite 實測結果。  
> 若需互動式分頁瀏覽、關鍵字搜尋與狀態篩選，請直接雙擊開啟 [architecture.html](architecture.html)。

---

## 目錄

1. [圖 1：系統全景分層架構](#圖-1系統全景分層架構)
2. [圖 2：核心業務資料流時序圖](#圖-2核心業務資料流時序圖)
3. [圖 3：33 支 FastAPI 端點分類地圖](#圖-333-支-fastapi-端點分類地圖)
4. [圖 4：雙 SQLite 資料庫 ER 關聯圖](#圖-4雙-sqlite-資料庫-er-關聯圖)
5. [圖 5：雙端前端架構圖](#圖-5雙端前端架構圖)
6. [圖 6：模組完成度與演進路線](#圖-6模組完成度與演進路線)
7. [檔案速查索引表](#檔案速查索引表)

---

## 圖 1：系統全景分層架構

全專案拆分為 **7 大分類**：使用端、後端 API 與事件層、視覺與 AI 辨識管線、4 層確定性臨床安全引擎、雙 SQLite 資料庫與模型權重、資料工程／Hub／CI 與測試、文件與遺留區。

```mermaid
flowchart TD
    subgraph CLIENTS["1. 使用端 Clients"]
        AND["Android 長輩端 v2.0.0 (App/) — 8 個 Activity · 桌面小工具 · 開機鬧鐘重生 · TTS"]
        WEB["家屬 Web 正式版「藥房索引櫃」(server/web/) — A4 看診總表 · QR 配對 · 展示劇本"]
        PROTO["靜態互動設計原型 (prototype/index.html)"]
    end

    subgraph API["2. 後端 API 與即時事件層 (server/)"]
        MAIN["server/main.py (FastAPI, 33 支端點 · 冪等鍵支援)"]
        EVT["server/events.py (SSE 即時推播) · notifications.py (Webhook SSRF 防護) · qr_code.py"]
        CORE["server/db.py · schemas.py · config.py · demo_seed.py"]
    end

    subgraph VISION["3. 視覺與 AI 辨識管線 (server/vision/)"]
        OCR["prescription_ocr.py (RapidOCR 2D + 劑量守恆校正 + PII 遮蔽)"]
        PV["pill_verify.py (五層消融可開關藥丸核對管線)"]
        DET["pill_detector_onnx.py (YOLO11s-seg ONNX + OpenCV fallback)"]
        EMB["pill_embedder.py (DINOv2-small ONNX + pill_cache)"]
        GUARD["aruco_mat.py · conformal_guard.py · imprint_local.py · multi_packet.py"]
        VLM["imprint_vlm.py (選配 Gemini 2.5 Flash 刻字核對)"]
    end

    subgraph CLINICAL["4. 4 層確定性臨床安全引擎 (server/clinical/)"]
        NORM["normalization.py (劑量 / 頻次 / 成分正規化)"]
        KB["kb.py (TFDA 藥證與外觀查詢)"]
        SAFE["safety_engine.py (重複用藥 / 雙層 DDI / 過敏 / Beers)"]
    end

    subgraph DATA["5. 雙 SQLite 資料庫與模型權重"]
        DRUGDB[("data/drugs.db (54.5 MB, 12 張表)")]
        APPDB[("data/smartmed_app.db (11 張表: 含 alert_dispatches 與 idempotency_keys)")]
        CACHE[("data/pill_cache/ (TFDA 參考圖快取)")]
        MODEL["models/pill_detector_seg.onnx + pill_embedder.onnx (Google Drive 自動下載)"]
    end

    subgraph MLOPS["6. 資料工程 / 雲端 Hub / CI 與測試"]
        TOOLS["tools/ (bootstrap_kb · import_drugs · eval_pill_verify · download_models · sync_hub)"]
        NB["notebooks/SmartMed_YOLO11_Pill_Train.ipynb"]
        HUB["workers/smartmed-hub/ (Cloudflare D1 + MCP 2.0 + 中文 Discord 推播 v2.2.2)"]
        TESTS["tests/ (65 Python) · App/test (31 Android) · Hub (10 Worker) + GitHub Actions CI"]
    end

    subgraph DOCS["7. 文件與遺留區"]
        ACTIVE_DOC["PRODUCT.md · DESIGN.md · AGENTS.md · docs/api.md · docs/deployment.md"]
        LEGACY["遺留區: Project-SmartMed/ · meds.db · yolov8n.* · test_pill.jpg"]
    end

    AND -->|"HTTP / JSON (HTTPS 強制 / 開發明文分離)"| MAIN
    WEB -->|"HTTP + SSE"| MAIN
    MAIN --> EVT
    MAIN --> CORE
    MAIN --> OCR
    MAIN --> PV
    MAIN --> SAFE
    PV --> DET
    PV --> EMB
    PV --> GUARD
    PV --> VLM
    DET --> MODEL
    EMB --> MODEL
    EMB --> CACHE
    OCR --> KB
    SAFE --> NORM
    SAFE --> KB
    KB --> DRUGDB
    CORE --> APPDB
    TOOLS --> DRUGDB
    TOOLS --> HUB
    NB -.->|"Colab T4 訓練匯出"| MODEL
    TESTS -.->|"驗證 API、App 與 Hub"| MAIN
    ACTIVE_DOC -.->|"規格與部署定義"| MAIN
```

---

## 圖 2：核心業務資料流時序圖

拆解兩條最核心的使用者流程：**藥單掃描與跨院安全審核（Flow A）**，以及**吃藥前整包藥丸核對（Flow B）**。

```mermaid
sequenceDiagram
    autonumber
    actor Elder as 長輩 / 照顧者
    participant Client as Android App v2.0 / 家屬 Web
    participant API as FastAPI (server/main.py)
    participant OCR as prescription_ocr.py
    participant PV as pill_verify.py
    participant Safety as safety_engine.py + kb.py
    participant DB as SQLite (drugs.db / smartmed_app.db)
    participant Notify as events.py (SSE) + notifications.py (Webhook)
    actor Family as 家屬端

    rect rgb(240, 253, 250)
        Note over Elder,Family: Flow A — 藥單掃描與 4 層跨院安全審核
        Elder->>Client: 拍藥單上傳
        Client->>API: "POST /api/v2/prescriptions/scan"
        API->>OCR: RapidOCR 2D 座標解析 + 劑量守恆 + PII 遮蔽
        OCR->>Safety: 查詢 TFDA 藥證與外觀候選
        Safety->>DB: "查 drugs.db (66,610 藥證 / 63,111 DDInter / 33 精選 DDI)"
        Safety-->>API: 4 層檢查結果 (重複用藥 / DDI / 過敏 / Beers)
        API-->>Client: 回傳草稿與風險警示
        Elder->>Client: 確認後儲存 (帶 Idempotency-Key 防重複寫入)
        Client->>API: "POST /api/v2/prescriptions (409 危急過敏攔截)"
        API->>DB: "寫入 smartmed_app.db (prescriptions + meds + idempotency_keys)"
        API->>Notify: 發布即時事件並於高風險時觸發 Webhook
        Notify-->>Family: "SSE + Webhook 主動推播"
    end

    rect rgb(239, 246, 255)
        Note over Elder,Family: Flow B — 吃藥前整包藥丸五層核對與漏服提醒
        Elder->>Client: 把當餐藥丸倒在深色桌面或核對墊拍照
        Client->>API: "POST /api/v2/pills/verify"
        API->>PV: 依該時段應服清單啟動核對
        PV->>PV: "ArUco 校正 + YOLO11s-seg + 匈牙利指派"
        PV->>DB: 讀取 TFDA 參考外觀與個人本尊設定
        PV->>PV: "DINOv2-small + Conformal Guard (+ 選配刻字核對)"
        PV-->>API: 標註框、每顆放大截圖 (crop_base64) 與 6 種結論
        API-->>Client: 顯示核對結果與放大核對證據
        Elder->>Client: 記錄服藥完成
        Client->>API: "POST /api/v2/adherence/slot (或排程檢查 check-overdue)"
        API->>DB: "寫入 adherence_logs + audit_events + alert_dispatches"
        API->>Notify: 通知家屬已完成服藥核對或逾期未服
        Notify-->>Family: "SSE + Webhook 主動推播"
    end
```

---

## 圖 3：33 支 FastAPI 端點分類地圖

`server/main.py` 實測共 **33 支端點**，按業務領域分為 **7 群**：

```mermaid
flowchart LR
    API["server/main.py (共 33 支端點)"]

    subgraph G1["頁面與舊版相容 (4)"]
        R1["GET /dashboard"]
        R2["GET /"]
        R3["POST /upload"]
        R4["GET /history"]
    end

    subgraph G2["系統、認證與配對通知 (6)"]
        R5["GET /api/v2/health"]
        R6["POST /api/v2/auth/device"]
        R7["GET /api/v2/profile"]
        R8["PUT /api/v2/profile"]
        R9["POST /api/v2/profile/webhook/test"]
        R10["POST /api/v2/pairing/code"]
    end

    subgraph G3["藥單掃描與管理 (5)"]
        R11["POST /api/v2/prescriptions/scan"]
        R12["POST /api/v2/prescriptions/preview-safety"]
        R13["POST /api/v2/prescriptions"]
        R14["GET /api/v2/prescriptions"]
        R15["DELETE /api/v2/prescriptions/{prescription_id}"]
    end

    subgraph G4["診所記憶與藥丸核對 (5)"]
        R16["POST /api/v2/clinic-memory"]
        R17["POST /api/v2/prescriptions/meds/{med_id}/reference-pill"]
        R18["GET /api/v2/pills/aruco-mat.png"]
        R19["POST /api/v2/pills/multi-packet-enroll"]
        R20["POST /api/v2/pills/verify"]
    end

    subgraph G5["排程、依從與漏服檢查 (4)"]
        R21["GET /api/v2/schedule/today"]
        R22["POST /api/v2/adherence/slot"]
        R23["POST /api/v2/adherence/check-overdue"]
        R24["POST /api/v2/adherence/sync"]
    end

    subgraph G6["家屬協作、通知與串流 (7)"]
        R25["POST /api/v2/caregiver/pair"]
        R26["POST /api/v2/caregiver/follow-device"]
        R27["GET /api/v2/caregiver/overview"]
        R28["GET /api/v2/caregiver/events"]
        R29["PUT /api/v2/caregiver/webhook"]
        R30["POST /api/v2/caregiver/webhook/test"]
        R31["POST /api/v2/caregiver/check-overdue"]
    end

    subgraph G7["Demo 展示輔助 (2)"]
        R32["POST /api/v2/demo/seed"]
        R33["POST /api/v2/demo/simulate"]
    end

    API --> G1
    API --> G2
    API --> G3
    API --> G4
    API --> G5
    API --> G6
    API --> G7
```

---

## 圖 4：雙 SQLite 資料庫 ER 關聯圖

採用「**唯讀臨床知識庫**＋**運行時使用者資料庫**」分離設計，方便獨立更新 TFDA／DDInter 2.0 而不影響長輩用藥紀錄。

### 4A：`data/drugs.db` — 靜態臨床知識庫（54.5 MB，12 張表）

```mermaid
erDiagram
    drugs ||--o{ drug_ingredients : "含成分"
    ingredients ||--o{ drug_ingredients : "被引用"
    ingredients ||--|| ingredient_base : "正規化基底"
    drugs ||--o| drug_appearances : "外觀資訊"
    drugs ||--o{ nhi_drug_map : "健保碼對應"
    ingredient_base ||--o{ ingredient_classes : "藥理分類"
    ingredient_base ||--o{ allergy_classes : "過敏群組"
    ingredient_base ||--o| beers_criteria : "Beers 評估"
    ingredient_base ||--o{ ddi_external : "DDInter 外源規則"
    ingredient_classes ||--o{ ddi_rules : "Tier 1 精選規則"

    drugs {
        TEXT license_no PK "66,610 筆 (活躍 22,561)"
        TEXT name_zh
        TEXT name_en
        TEXT name_en_norm
        TEXT dosage_form
        TEXT category
        TEXT indication
        TEXT ingredients_raw
        INTEGER is_cancelled
    }
    drug_ingredients {
        TEXT license_no PK "122,708 筆"
        INTEGER ingredient_id PK
    }
    ingredients {
        INTEGER id PK "6,265 筆"
        TEXT name
    }
    ingredient_base {
        TEXT name PK "6,265 筆"
        TEXT base
    }
    drug_appearances {
        TEXT license_no PK "6,558 筆"
        TEXT shape
        TEXT color
        TEXT special_form
        TEXT score_mark
        TEXT size_text
        TEXT imprint_1
        TEXT imprint_2
        TEXT image_url
    }
    nhi_drug_map {
        TEXT nhi_code PK "80 筆"
        TEXT license_no
    }
    ingredient_classes {
        TEXT ingredient_base PK "33 筆"
        TEXT drug_class PK
        TEXT class_label_zh
    }
    allergy_classes {
        TEXT allergy_tag PK "14 筆"
        TEXT ingredient_base PK
        TEXT match_type
        TEXT severity
        TEXT class_label_zh
    }
    beers_criteria {
        TEXT ingredient_base PK "26 筆"
        TEXT risk_category
        TEXT severity
        INTEGER fall_risk
        INTEGER acb_score
        INTEGER is_beers_avoid
    }
    ddi_rules {
        INTEGER id PK "33 筆 (Tier 1 優先)"
        TEXT entity_a
        TEXT entity_b
        TEXT entity_type
        TEXT severity
        TEXT title_zh
        TEXT mechanism_zh
        TEXT action_zh
    }
    ddi_external {
        TEXT ing_a PK "63,111 筆 (Tier 2 DDInter 2.0)"
        TEXT ing_b PK
        TEXT severity
        TEXT raw_level
        TEXT source_name
    }
    kb_metadata {
        TEXT source_key PK "5 筆 (版本與 SHA-256)"
        TEXT source_name
        TEXT version_tag
        TEXT sha256
        INTEGER record_count
        TEXT fetched_at
    }
```

### 4B：`data/smartmed_app.db` — 運行時 App 資料（11 張表）

```mermaid
erDiagram
    users ||--o{ prescriptions : "擁有處方"
    prescriptions ||--o{ prescription_meds : "包含藥品"
    users ||--o{ adherence_logs : "服藥紀錄"
    prescription_meds ||--o{ adherence_logs : "核對目標"
    users ||--o{ clinic_drug_memory : "診所藥證記憶"
    users ||--o{ caregiver_sessions : "家屬連線"
    users ||--o{ pairing_codes : "配對碼"
    users ||--o{ alert_dispatches : "通知去重"
    users ||--o{ idempotency_keys : "冪等鍵快取"

    users {
        TEXT device_id PK "長輩裝置 UUID"
        TEXT device_secret_hash
        TEXT elder_name
        INTEGER age
        TEXT gender
        TEXT allergies_json
        TEXT caregiver_name
        TEXT caregiver_phone
        TEXT pharmacist_phone
        TEXT caregiver_webhook_url
    }
    prescriptions {
        INTEGER id PK "20 筆"
        TEXT device_id FK
        TEXT hospital_name
        TEXT clinic_nhi_id
        TEXT department
        TEXT visit_date
        TEXT start_date
        TEXT deleted_at
    }
    prescription_meds {
        INTEGER id PK "152 筆"
        INTEGER prescription_id FK
        TEXT name
        TEXT nhi_code "跨庫對應 drugs.db"
        TEXT license_no "跨庫對應 drugs.db"
        REAL strength_mg
        REAL dose_per_time
        INTEGER times_per_day
        INTEGER days
        TEXT reference_pill_json
        TEXT risk_summary_json
    }
    adherence_logs {
        INTEGER id PK "9 筆"
        TEXT device_id FK
        INTEGER prescription_med_id FK
        TEXT scheduled_date
        TEXT slot_key
        TEXT status
        INTEGER verified_by_pill_check
    }
    clinic_drug_memory {
        TEXT device_id PK "36 筆"
        TEXT clinic_nhi_id PK
        TEXT drug_key PK
        TEXT license_no
    }
    caregiver_sessions {
        INTEGER id PK "6 筆"
        TEXT device_id FK
        TEXT token_hash
        TEXT expires_at
        TEXT revoked_at
    }
    pairing_codes {
        TEXT code_hash PK "0 筆"
        TEXT device_id FK
        TEXT expires_at
        INTEGER failed_attempts
        TEXT consumed_at
    }
    audit_events {
        INTEGER id PK "40 筆"
        TEXT device_id
        TEXT event_type
        TEXT payload_json
    }
    legacy_scans {
        INTEGER id PK
        TEXT device_id
        TEXT meds_json
    }
    alert_dispatches {
        TEXT device_id PK,FK
        TEXT dedup_key PK
        TEXT dispatched_at
    }
    idempotency_keys {
        TEXT device_id PK,FK
        TEXT endpoint PK
        TEXT idempotency_key PK
        TEXT request_hash
        INTEGER status_code
        TEXT response_json
        TEXT created_at
        TEXT expires_at
    }
```

---

## 圖 5：雙端前端架構圖

完整呈現 **Android 長輩端 v2.0.0 頁面跳轉（依真實 Intent 解析）**、共用基礎設施與 Model，以及 **Web 家屬端正式版「藥房索引櫃」**與**靜態設計原型**的區隔。

```mermaid
flowchart LR
    subgraph AND_UI["Android 長輩端頁面 (App/, 8 個 Activity 皆繼承 BaseActivity)"]
        BASE["BaseActivity"]
        MAIN_A["MainActivity (首頁)"]
        SCAN_A["ScanResultActivity (掃描結果)"]
        DRUG_A["DrugDetailActivity (藥品詳情)"]
        HIST_A["HistoryActivity (歷史紀錄)"]
        SET_A["SettingsFamilyActivity (家屬與 QR 配對)"]
        ADD_A["AddPatientActivity (長輩資料)"]
        VERIFY_A["PillVerifyActivity (拍藥丸核對)"]
        MULTI_A["MultiPacketEnrollActivity (多包自動建檔)"]
    end

    subgraph AND_INFRA["Android 核心模組與 Model"]
        CLIENT["network/SmartMedApiClient (v2 + 409 處理)"]
        REM["reminder/ReminderModule · DoseReminderReceiver · BootCompletedReceiver"]
        WIDGET["widget/SmartMedWidgetProvider · SmartMedWidgetFormatter (桌面大字小工具)"]
        UTIL["util/TtsHelper · ImagePreprocessor · TimingMapper · DisplayTextSanitizer"]
        PREFS["config/AppPrefs · res/xml/network_security_config (正式 HTTPS / 開發區網分離)"]
        MODELS["model/: ScanResponse · PrescriptionRecord · MedItem · PillVerifyResponse · MultiPacketEnrollResponse · PairingCodeResponse"]
        ADAPT["Adapter: MedCardAdapter · HistoryAdapter"]
    end

    subgraph WEB_UI["Web 家屬端與靜態原型"]
        SWEB["server/web/ (正式版「藥房索引櫃」— A4 列印 · QR 配對 · Webhook · 展示劇本)"]
        PROTO["prototype/index.html — 靜態互動設計原型"]
    end

    MAIN_A --> SCAN_A
    MAIN_A --> HIST_A
    MAIN_A --> SET_A
    MAIN_A --> VERIFY_A
    VERIFY_A --> MULTI_A
    SCAN_A --> DRUG_A
    SCAN_A --> HIST_A
    DRUG_A --> SET_A
    SET_A --> ADD_A

    AND_UI -.->|"繼承"| BASE
    AND_UI --> CLIENT
    AND_UI --> REM
    AND_UI --> WIDGET
    AND_UI --> UTIL
    AND_UI --> PREFS
    AND_UI --> ADAPT
    CLIENT --> MODELS
    SWEB -->|"HTTP + SSE"| BACKEND["FastAPI server/main.py"]
    CLIENT -->|"HTTP / JSON"| BACKEND
```

---

## 圖 6：模組完成度與演進路線

清楚區隔目前「已開發完成並通過自動化測試（待人工驗收）」、「後續驗收與實測」、「靜態設計稿」與「歷史遺留區」。

```mermaid
flowchart LR
    subgraph DONE["已開發完成並通過測試 (Pill-Graph 2.0 Stage 1–4)"]
        D1["Stage 1–3 核心: 雙層 DDI · 10 碼健保碼 · YOLO11s-seg + DINOv2 · Conformal Guard · 多包融合 · ArUco 墊"]
        D2["Stage 4 Web 正式版: 藥房索引櫃 · A4 看診總表 · QR 配對 · Webhook 主動通知 · 展示劇本"]
        D3["Stage 4 Android v2.0.0: 8 Activity · 桌面小工具 · 開機鬧鐘重生 · 多包自動建檔 · HTTPS 安全設定"]
        D4["團隊協作與 CI: Cloudflare Hub v2.2.2 + 中文 Discord 推播 + GitHub Actions (65 Python / 31 Android / 10 Hub)"]
    end

    subgraph NEXT["後續驗收、實測與部署"]
        N1["人工驗收確認 (Cloud Hub 10 項待人工確認)"]
        N2["實體手機實測 + 真實藥丸小樣本校準 (conformal_calibration.json)"]
        N3["正式 HTTPS 雲端部署 (Cloud Run / Cloudflare Tunnel)"]
        N4["口試簡報定稿"]
    end

    subgraph LEGACY_ST["歷史遺留 (避免誤改)"]
        L1["Project-SmartMed/ (早期 MVP)"]
        L2["根目錄 meds.db · yolov8n.pt · yolov8n.onnx · test_pill.jpg"]
    end

    D1 --> D2 --> D3 --> D4
    D4 --> N1
    D4 --> N2
    D4 --> N3
    N2 --> N4
```

---

## 檔案速查索引表

| 分類 | 路徑 | 職責 | 狀態 |
| --- | --- | --- | --- |
| 使用端（Android） | `App/` | 長輩端 Android v2.0.0（8 個 Activity、桌面大字小工具、開機鬧鐘重生、多包建檔、QR 配對、語音播報、正式/開發網路安全分離） | 已開發完成（待實機驗收） |
| 使用端（Web） | `server/web/index.html`、`server/web/app.js`、`server/web/styles.css` | 家屬 Web 正式版「藥房索引櫃」（A4 看診用藥總表列印、QR 配對、Webhook 主動通知、A5 核對墊下載、四步驟展示劇本） | 已開發完成（待人工驗收） |
| 使用端（設計稿） | `prototype/index.html` | 靜態互動設計原型 | 原型 |
| 後端 API | `server/main.py` | FastAPI 入口，33 支 API 端點與頁面路由（含 `Idempotency-Key` 支援） | 已開發完成 |
| 後端基礎設施 | `server/db.py`、`server/schemas.py`、`server/config.py`、`server/events.py`、`server/notifications.py`、`server/qr_code.py`、`server/demo_seed.py`、`server/Dockerfile`、`.dockerignore` | SQLite 存取（11 表）、Pydantic schema、SSE 推播、SSRF 防護 Webhook 推播、純 Python QR 編碼、Demo 種子與容器化（動態 `${PORT}` HEALTHCHECK） | 已開發完成 |
| 視覺辨識 | `server/vision/prescription_ocr.py` | RapidOCR 2D 座標藥單解析、劑量守恆校正與 PII 自動遮蔽 | 已開發完成 |
| 視覺辨識 | `server/vision/pill_verify.py`、`server/vision/aruco_mat.py`、`server/vision/conformal_guard.py`、`server/vision/imprint_local.py`、`server/vision/multi_packet.py` | 整包藥丸核對主流程（五層消融可開關、ArUco 校正、Conformal Guard、本地刻字與多包融合） | 已開發完成 |
| 視覺辨識 | `server/vision/pill_detector_onnx.py` | YOLO11s-seg ONNX 偵測器（無權重時自動降級 OpenCV） | 已開發完成 |
| 視覺辨識 | `server/vision/pill_embedder.py` | DINOv2-small ONNX 向量比對與 TFDA 參考圖快取 | 已開發完成 |
| 視覺辨識 | `server/vision/imprint_vlm.py` | 選配 Gemini 2.5 Flash 刻字核對 | 已開發完成 |
| 臨床引擎 | `server/clinical/normalization.py`、`server/clinical/kb.py`、`server/clinical/safety_engine.py` | 劑量正規化、TFDA 藥證查詢與 4 層確定性安全檢查（重複用藥、雙層 DDI、過敏、Beers） | 已開發完成 |
| 資料庫 | `data/drugs.db` | 靜態臨床知識庫（54.5 MB，12 張表） | 已完成 |
| 資料庫 | `data/smartmed_app.db` | 運行時 App 資料（11 張表，含 `alert_dispatches` 與 `idempotency_keys`） | 已開發完成 |
| 模型權重 | `models/pill_detector_seg.onnx`、`models/pill_embedder.onnx`、`models/training_metrics.json` | ONNX 權重存放 Google Drive，可用 `tools/download_models.py` 下載與校驗 | 已完成 |
| 雲端協作 Hub | `workers/smartmed-hub/`、`hub/`、`tools/sync_hub.py` | Cloudflare Workers + D1 + MCP 2.0 + 中文 Discord 推播（`v2.2.2`） | 已上線 |
| 資料工程與評測 | `tools/bootstrap_kb.py`、`tools/import_drugs.py`、`tools/eval_pill_verify.py`、`tools/download_models.py`、`notebooks/SmartMed_YOLO11_Pill_Train.ipynb` | TFDA / DDInter 2.0 匯入、模型下載校驗、五層消融評測與 Colab T4 訓練筆記本 | 已開發完成 |
| 自動化測試與 CI | `tests/test_smartmed_api.py`、`tests/test_ocr_and_security.py`、`tests/test_boost_features.py`、`tests/test_eval_harness.py`、`App/app/src/test/`、`workers/smartmed-hub/test/worker.test.mjs`、`.github/workflows/ci.yml` | 65 項 Python 離線測試 + 31 項 Android JVM 測試 + 10 項 Hub Worker 測試 | 全數通過 |
| 產品與部署文件 | `PRODUCT.md`、`DESIGN.md`、`App/DESIGN.md`、`AGENTS.md`、`README.md`、`docs/api.md`、`docs/deployment.md`、`docs/architecture.md` | 產品定位、視覺系統、AI 協作守則、33 支 API 手冊、HTTPS 部署指南與架構圖 | 已同步 |
| 歷史遺留 | `Project-SmartMed/`、`meds.db`、`yolov8n.pt`、`yolov8n.onnx`、`test_pill.jpg` | 早期 MVP 與舊版測試素材（請勿與主專案混改） | 遺留 |
