# 智藥管家（SmartMed 2.0）系統架構圖表

> 更新日期：2026-12-25  
> 本文所有目錄、API 端點、資料庫欄位與筆數皆直接對應本機原始碼與 SQLite 實測結果。  
> 若需互動式分頁瀏覽、關鍵字搜尋與狀態篩選，請直接雙擊開啟 [architecture.html](architecture.html)。

---

## 目錄

1. [圖 1：系統全景分層架構](#圖-1系統全景分層架構)
2. [圖 2：核心業務資料流時序圖](#圖-2核心業務資料流時序圖)
3. [圖 3：26 支 FastAPI 端點分類地圖](#圖-326-支-fastapi-端點分類地圖)
4. [圖 4：雙 SQLite 資料庫 ER 關聯圖](#圖-4雙-sqlite-資料庫-er-關聯圖)
5. [圖 5：雙端前端架構圖](#圖-5雙端前端架構圖)
6. [圖 6：模組完成度與演進路線](#圖-6模組完成度與演進路線)
7. [檔案速查索引表](#檔案速查索引表)

---

## 圖 1：系統全景分層架構

全專案拆分為 **7 大分類**：使用端、後端 API 與事件層、視覺與 AI 辨識管線、4 層確定性臨床安全引擎、雙 SQLite 資料庫與模型權重、資料工程與測試、文件與遺留區。

```mermaid
flowchart TD
    subgraph CLIENTS["1. 使用端 Clients"]
        AND["Android 長輩端 (App/) — 7 個 Activity + 提醒 / TTS"]
        WEB["家屬 Web 儀表板原型 (server/web/)"]
        PROTO["靜態互動設計原型 (prototype/index.html)"]
    end

    subgraph API["2. 後端 API 與即時事件層 (server/)"]
        MAIN["server/main.py (FastAPI, 26 個端點)"]
        EVT["server/events.py (SSE 即時推播)"]
        CORE["server/db.py · schemas.py · config.py · demo_seed.py"]
    end

    subgraph VISION["3. 視覺與 AI 辨識管線 (server/vision/)"]
        OCR["prescription_ocr.py (RapidOCR 2D + PII 自動遮蔽)"]
        PV["pill_verify.py (三階段藥丸核對串接)"]
        DET["pill_detector_onnx.py (YOLO11s ONNX + OpenCV fallback)"]
        EMB["pill_embedder.py (DINOv2-small + pill_cache)"]
        VLM["imprint_vlm.py (選配 Gemini 2.5 Flash 刻字核對)"]
    end

    subgraph CLINICAL["4. 4 層確定性臨床安全引擎 (server/clinical/)"]
        NORM["normalization.py (劑量 / 頻次 / 成分正規化)"]
        KB["kb.py (TFDA 藥證與外觀查詢)"]
        SAFE["safety_engine.py (重複用藥 / 雙層 DDI / 過敏 / Beers)"]
    end

    subgraph DATA["5. 雙 SQLite 資料庫與模型權重"]
        DRUGDB[("data/drugs.db (54.5 MB, 12 張表)")]
        APPDB[("data/smartmed_app.db (9 張表)")]
        CACHE[("data/pill_cache/ (TFDA 參考圖快取)")]
        MODEL["models/pill_detector.onnx (YOLO11s, mAP50=93.2%)"]
    end

    subgraph MLOPS["6. 資料工程 / 訓練 / 測試"]
        TOOLS["tools/ (bootstrap_kb · import_drugs · eval_pill_verify)"]
        NB["notebooks/SmartMed_YOLO11_Pill_Train.ipynb"]
        TESTS["tests/test_smartmed_api.py (23/23 通過)"]
    end

    subgraph DOCS["7. 文件與遺留區"]
        ACTIVE_DOC["PRODUCT.md · DESIGN.md · docs/api.md"]
        LEGACY["遺留區: Project-SmartMed/ · meds.db · yolov8n.*"]
    end

    AND -->|"HTTP / JSON"| MAIN
    WEB -->|"HTTP + SSE"| MAIN
    MAIN --> EVT
    MAIN --> CORE
    MAIN --> OCR
    MAIN --> PV
    MAIN --> SAFE
    PV --> DET
    PV --> EMB
    PV --> VLM
    DET --> MODEL
    EMB --> CACHE
    OCR --> KB
    SAFE --> NORM
    SAFE --> KB
    KB --> DRUGDB
    CORE --> APPDB
    TOOLS --> DRUGDB
    NB -.->|"Colab T4 訓練匯出"| MODEL
    TESTS -.->|"驗證 API 與引擎"| MAIN
    ACTIVE_DOC -.->|"規格定義"| MAIN
```

---

## 圖 2：核心業務資料流時序圖

拆解兩條最核心的使用者流程：**藥單掃描與跨院安全審核（Flow A）**，以及**吃藥前整包藥丸核對（Flow B）**。

```mermaid
sequenceDiagram
    autonumber
    actor Elder as 長輩 / 照顧者
    participant Client as Android App / Web 原型
    participant API as FastAPI (server/main.py)
    participant OCR as prescription_ocr.py
    participant PV as pill_verify.py
    participant Safety as safety_engine.py + kb.py
    participant DB as SQLite (drugs.db / smartmed_app.db)
    participant SSE as events.py (SSE)
    actor Family as 家屬端

    rect rgb(240, 253, 250)
        Note over Elder,Family: Flow A — 藥單掃描與 4 層跨院安全審核
        Elder->>Client: 拍藥單上傳
        Client->>API: "POST /api/v2/prescriptions/scan"
        API->>OCR: RapidOCR 2D 座標解析 + PII 自動遮蔽
        OCR->>Safety: 查詢 TFDA 藥證與外觀候選
        Safety->>DB: "查 drugs.db (66,610 藥證 / 63,111 DDInter / 33 精選 DDI)"
        Safety-->>API: 4 層檢查結果 (重複用藥 / DDI / 過敏 / Beers)
        API-->>Client: 回傳草稿與風險警示
        Elder->>Client: 確認後儲存
        Client->>API: "POST /api/v2/prescriptions"
        API->>DB: "寫入 smartmed_app.db (prescriptions + meds)"
        API->>SSE: 發布即時事件
        SSE-->>Family: "GET /api/v2/caregiver/events 即時更新"
    end

    rect rgb(239, 246, 255)
        Note over Elder,Family: Flow B — 吃藥前整包藥丸三階段核對
        Elder->>Client: 把當餐藥丸倒在深色桌面拍照
        Client->>API: "POST /api/v2/pills/verify"
        API->>PV: 依該時段應服清單啟動核對
        PV->>PV: "Stage 1: pill_detector_onnx.py (YOLO11s ONNX / OpenCV fallback)"
        PV->>DB: 讀取 TFDA 參考外觀與個人本尊設定
        PV->>PV: "Stage 2: pill_embedder.py (DINOv2-small + pill_cache)"
        PV->>PV: "Stage 3: imprint_vlm.py (選配 Gemini 2.5 Flash 刻字核對)"
        PV-->>API: 標註框、每顆放大截圖 (crop_base64) 與比對結果
        API-->>Client: 顯示核對結果與放大核對證據
        Elder->>Client: 記錄服藥完成
        Client->>API: "POST /api/v2/adherence/slot"
        API->>DB: "寫入 adherence_logs + audit_events"
        API->>SSE: 通知家屬已完成服藥核對
    end
```

---

## 圖 3：26 支 FastAPI 端點分類地圖

`server/main.py` 實測共 **26 個端點**，按業務領域分為 **7 群**：

```mermaid
flowchart LR
    API["server/main.py (共 26 支端點)"]

    subgraph G1["頁面與舊版相容 (4)"]
        R1["GET /dashboard"]
        R2["GET /"]
        R3["POST /upload"]
        R4["GET /history"]
    end

    subgraph G2["系統與裝置認證 (5)"]
        R5["GET /api/v2/health"]
        R6["POST /api/v2/auth/device"]
        R7["GET /api/v2/profile"]
        R8["PUT /api/v2/profile"]
        R9["POST /api/v2/pairing/code"]
    end

    subgraph G3["藥單掃描與管理 (5)"]
        R10["POST /api/v2/prescriptions/scan"]
        R11["POST /api/v2/prescriptions/preview-safety"]
        R12["POST /api/v2/prescriptions"]
        R13["GET /api/v2/prescriptions"]
        R14["DELETE /api/v2/prescriptions/{prescription_id}"]
    end

    subgraph G4["診所記憶與藥丸核對 (3)"]
        R15["POST /api/v2/clinic-memory"]
        R16["POST /api/v2/prescriptions/meds/{med_id}/reference-pill"]
        R17["POST /api/v2/pills/verify"]
    end

    subgraph G5["排程與用藥依從 (3)"]
        R18["GET /api/v2/schedule/today"]
        R19["POST /api/v2/adherence/slot"]
        R20["POST /api/v2/adherence/sync"]
    end

    subgraph G6["家屬協作與即時串流 (4)"]
        R21["POST /api/v2/caregiver/pair"]
        R22["POST /api/v2/caregiver/follow-device"]
        R23["GET /api/v2/caregiver/overview"]
        R24["GET /api/v2/caregiver/events"]
    end

    subgraph G7["Demo 展示輔助 (2)"]
        R25["POST /api/v2/demo/seed"]
        R26["POST /api/v2/demo/simulate"]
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

### 4B：`data/smartmed_app.db` — 運行時 App 資料（9 張表）

```mermaid
erDiagram
    users ||--o{ prescriptions : "擁有處方"
    prescriptions ||--o{ prescription_meds : "包含藥品"
    users ||--o{ adherence_logs : "服藥紀錄"
    prescription_meds ||--o{ adherence_logs : "核對目標"
    users ||--o{ clinic_drug_memory : "診所藥證記憶"
    users ||--o{ caregiver_sessions : "家屬連線"
    users ||--o{ pairing_codes : "配對碼"

    users {
        TEXT device_id PK "11 筆"
        TEXT device_secret_hash
        TEXT elder_name
        INTEGER age
        TEXT gender
        TEXT allergies_json
        TEXT caregiver_name
        TEXT caregiver_phone
        TEXT pharmacist_phone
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
        INTEGER id PK "0 筆"
        TEXT device_id
        TEXT meds_json
    }
```

---

## 圖 5：雙端前端架構圖

完整呈現 **Android 長輩端頁面跳轉（依真實 Intent 解析）**、共用基礎設施與 Model，以及 **Web 家屬端原型**與**靜態設計原型**的區隔。

```mermaid
flowchart LR
    subgraph AND_UI["Android 長輩端頁面 (App/, 皆繼承 BaseActivity)"]
        BASE["BaseActivity"]
        MAIN_A["MainActivity (首頁)"]
        SCAN_A["ScanResultActivity (掃描結果)"]
        DRUG_A["DrugDetailActivity (藥品詳情)"]
        HIST_A["HistoryActivity (歷史紀錄)"]
        SET_A["SettingsFamilyActivity (家屬與設定)"]
        ADD_A["AddPatientActivity (新增長輩)"]
    end

    subgraph AND_INFRA["Android 核心模組與 Model"]
        CLIENT["network/SmartMedApiClient"]
        REM["reminder/ReminderModule"]
        TTS["util/TtsHelper"]
        IMG["util/ImagePreprocessor"]
        PREFS["config/AppPrefs"]
        MODELS["model/: ScanResponse · PrescriptionRecord · MedItem · DuplicateAlert · MatchInfo · ReminderSlot"]
        ADAPT["Adapter: MedCardAdapter · HistoryAdapter"]
    end

    subgraph WEB_UI["Web 家屬端與靜態原型"]
        SWEB["server/web/ (index.html · app.js · styles.css) — 測試原型 / 模板"]
        PROTO["prototype/index.html — 靜態互動設計原型"]
    end

    MAIN_A --> SCAN_A
    MAIN_A --> HIST_A
    MAIN_A --> SET_A
    SCAN_A --> DRUG_A
    SCAN_A --> HIST_A
    DRUG_A --> SET_A
    SET_A --> ADD_A

    AND_UI -.->|"繼承"| BASE
    AND_UI --> CLIENT
    AND_UI --> REM
    AND_UI --> TTS
    AND_UI --> IMG
    AND_UI --> PREFS
    AND_UI --> ADAPT
    CLIENT --> MODELS
    SWEB -->|"HTTP + SSE"| BACKEND["FastAPI server/main.py"]
    CLIENT -->|"HTTP / JSON"| BACKEND
```

---

## 圖 6：模組完成度與演進路線

清楚區隔目前「已上線實測通過」、「僅為原型／模板」、「下一階段規劃（Pill-Graph 2.0）」與「歷史遺留區」。

```mermaid
flowchart LR
    subgraph DONE["已完成並通過驗證"]
        D1["臨床知識庫 drugs.db (TFDA + DDInter 2.0, 63,111 筆)"]
        D2["4 層安全引擎 + 2D 藥單 OCR + PII 遮蔽"]
        D3["混合式藥丸辨識管線 (YOLO11s ONNX + DINOv2 + VLM)"]
        D4["FastAPI 26 支端點 + SSE 即時推播 + 23 項測試 OK"]
    end

    subgraph PROTO_ST["原型 / 模板 (未定案)"]
        P1["server/web/ (家屬 Web 儀表板測試原型)"]
        P2["App/ (舊版 UI 尚未完整接通 v2 藥丸核對)"]
        P3["prototype/index.html (互動設計原型)"]
    end

    subgraph PLAN_ST["規劃中：SmartMed Pill-Graph 2.0"]
        S1["Stage 1 (P0 止血): 品牌查詢修正 · 10 碼健保碼解碼 · 匈牙利指派"]
        S2["Stage 2 (模型升級): YOLO11s-seg + DINOv2-LoRA"]
        S3["Stage 3 (安全保證): Conformal Guard · 本地刻字 OCR · 多包融合"]
        S4["Stage 4 (正式雙端): Web 儀表板 · Android 串接 · 150 張評測"]
    end

    subgraph LEGACY_ST["歷史遺留 (避免誤改)"]
        L1["Project-SmartMed/ (早期 MVP)"]
        L2["根目錄 meds.db · yolov8n.pt · yolov8n.onnx · test_pill.jpg"]
    end

    D1 --> S1
    D2 --> S1
    D3 --> S2
    S1 --> S2 --> S3 --> S4
    P1 -.->|"重構升級"| S4
    P2 -.->|"串接 v2 API"| S4
```

---

## 檔案速查索引表

| 分類 | 路徑 | 職責 | 狀態 |
| --- | --- | --- | --- |
| 使用端（Android） | `App/` | 長輩端 Android 專案（7 個 Activity、鬧鐘提醒、語音播報、圖片前處理） | 原型 / 待接通 v2 |
| 使用端（Web） | `server/web/index.html`、`server/web/app.js`、`server/web/styles.css` | 家屬 Web 儀表板與藥丸核對測試介面 | 原型 / 模板 |
| 使用端（設計稿） | `prototype/index.html` | 靜態互動設計原型 | 原型 |
| 後端 API | `server/main.py` | FastAPI 入口，26 支 API 端點與頁面路由 | 已完成 |
| 後端基礎設施 | `server/db.py`、`server/schemas.py`、`server/config.py`、`server/events.py`、`server/demo_seed.py`、`server/Dockerfile`、`server/requirements.txt` | SQLite 存取、Pydantic schema、環境設定、SSE 推播、Demo 種子與容器化 | 已完成 |
| 視覺辨識 | `server/vision/prescription_ocr.py` | RapidOCR 2D 座標藥單解析與 PII 自動遮蔽 | 已完成 |
| 視覺辨識 | `server/vision/pill_verify.py` | 整包藥丸核對主流程（串接三階段模型與放大證據） | 已完成 |
| 視覺辨識 | `server/vision/pill_detector_onnx.py` | YOLO11s ONNX 偵測器（無權重時自動降級 OpenCV） | 已完成 |
| 視覺辨識 | `server/vision/pill_embedder.py` | DINOv2-small 向量比對與 TFDA 參考圖快取 | 已完成 |
| 視覺辨識 | `server/vision/imprint_vlm.py` | 選配 Gemini 2.5 Flash 刻字核對 | 已完成 |
| 臨床引擎 | `server/clinical/normalization.py` | 劑量、頻次與成分正規化 | 已完成 |
| 臨床引擎 | `server/clinical/kb.py` | TFDA 藥證與外觀查詢比對層 | 已完成 |
| 臨床引擎 | `server/clinical/safety_engine.py` | 4 層確定性安全檢查（重複用藥、雙層 DDI、過敏、Beers） | 已完成 |
| 資料庫 | `data/drugs.db` | 靜態臨床知識庫（54.5 MB，12 張表） | 已完成 |
| 資料庫 | `data/smartmed_app.db` | 運行時 App 資料（9 張表） | 已完成 |
| 模型權重 | `models/pill_detector.onnx`、`models/training_metrics.json` | Colab T4 訓練的 YOLO11s ONNX 權重與指標（`mAP50=93.2%`） | 已完成 |
| 資料工程 | `tools/bootstrap_kb.py`、`tools/import_drugs.py`、`tools/add_base.py`、`tools/check_empty.py`、`tools/explore.py`、`data/seed_clinical_kb.json` | TFDA / DDInter 2.0 匯入、成分基底正規化與資料庫檢查 | 已完成 |
| 訓練與評測 | `notebooks/SmartMed_YOLO11_Pill_Train.ipynb`、`tools/eval_pill_verify.py` | Colab T4 訓練筆記本與離線 IoU/F1 評測工具 | 已完成 |
| 自動化測試 | `tests/test_smartmed_api.py` | API、臨床規則與混合式偵測管線測試（23/23 OK） | 已完成 |
| 產品與設計文件 | `PRODUCT.md`、`DESIGN.md`、`App/DESIGN.md`、`docs/api.md`、`docs/api_v0.3_proposal.md`、`docs/smartmed_v2_team_proposal.md` | 產品定位、視覺系統、API 文件與團隊提案 | 已完成 |
| 歷史遺留 | `Project-SmartMed/`、`meds.db`、`yolov8n.pt`、`yolov8n.onnx`、`test_pill.jpg` | 早期 MVP 與舊版測試素材（請勿與主專案混改） | 遺留 |
