# 藥單辨識與雲端用藥系統 API 規格提案（v0.3）

> 對象：專案組長（王品翔）、後端 / 資料庫 / 提醒組員（B、D）  
> 基準：延伸自現有 `docs/api.md`（v0.2），已對齊目前 Android App 實作的 DTO 欄位。

---

## 1. 為什麼需要從 v0.2 升級到 v0.3？

目前 `v0.2` 的 `POST /upload` 在 OCR 辨識完就直接寫入本地 `meds.db`，會有三個問題：
1. **髒資料入庫**：OCR 辨識可能有誤（例如 `warning != null`），還沒給長輩在 App 上確認修改就存起來，之後提醒與跨藥單比對都會跟著錯。
2. **無使用者隔離**：無法區分不同長輩的藥單。
3. **跨藥單比對 & 提醒缺資料**：目前沒存 `timing`（飯前/飯後/睡前）與用藥起訖日，無法判斷「還在吃」的藥之間有沒有重複成分或交互作用。

### v0.3 核心流程（兩段式）
1. `POST /upload`：**只辨識、不入庫**，原圖處理完直接丟棄（保護個資），回傳草稿 JSON 給 App。
2. App 端（`ScanResultActivity`）：長輩 / 家屬人工確認、修改藥名與劑量、點選 `timing`（飯前/飯後/睡前/不限）。
3. `POST /prescriptions`：**正式入庫**（寫入 Supabase PostgreSQL），同時做「跨藥單重複成分」與「交互作用」檢查，並回傳建議提醒時段。

---

## 2. 免帳密高齡友善身分識別

高齡者不易記憶帳號密碼，建議採用「裝置匿名憑證（Device Token）」：
- App 首次開啟產生一組 UUID，呼叫 `POST /auth/device` 取得 `user_id`（或直接由後端依 Header 首次自動建檔）。
- 之後每次請求帶入 Header：
  ```
  X-Device-Id: <App 產生的 UUID>
  ```
  （正式上線可改為 `Authorization: Bearer <JWT>`，App 端只要改網路層 Header 即可無痛切換。）

---

## 3. API 端點規格

### 3.1 健康檢查（維持不變）
- `GET /` → `{"message": "伺服器運作中"}`

### 3.2 上傳藥單辨識（改為無狀態草稿）
- `POST /upload`
- 格式：`multipart/form-data`，欄位 `file`
- 行為：RapidOCR + 本地唯讀 `data/drugs.db` 比對成分，**不寫入使用者資料庫、不保留圖片**。
- 回應格式：完全相容 `v0.2`（`filename`, `meds[]`, `duplicates[]`, `warning`, `notice`, `names_found`）。

### 3.3 正式儲存確認後的藥單（新增）
- `POST /prescriptions`
- Header：`X-Device-Id: <uuid>`

#### Request JSON（直接對應 App `MedItem` 與 `DuplicateAlert`）
```json
{
  "notice": "成分比對僅供參考，是否重複或有交互作用，請詢問醫師或藥師。",
  "start_date": "2026-11-30",
  "meds": [
    {
      "name": "AMOXICILLIN 500",
      "dose_per_time": 1,
      "unit": "粒",
      "times_per_day": 3,
      "days": 3,
      "total": 9,
      "timing": "飯後",
      "ingredients": ["AMOXICILLIN"],
      "match": { "how": "品名含 AMOXICILLIN", "licenses": 26, "confidence": 0.92 }
    }
  ]
}
```

#### Response JSON（HTTP 201 / 200）
```json
{
  "prescription_id": 105,
  "created_at": "2026-11-30T22:15:00+08:00",
  "cross_duplicates": [
    {
      "ingredient": "DICLOFENAC",
      "meds": ["VOREN（本次）", "CATAFLAM（2026-11-28 藥單）"]
    }
  ],
  "interactions": [
    {
      "severity": "moderate",
      "ingredients": ["DICLOFENAC", "ASPIRIN"],
      "message": "可能增加腸胃道出血風險，請詢問醫師或藥師。"
    }
  ],
  "reminders": [
    {
      "med_name": "AMOXICILLIN 500",
      "dose_text": "每次 1 粒",
      "timing": "飯後",
      "time_hhmm": "08:00",
      "enabled": true
    }
  ]
}
```

### 3.4 查詢與刪除雲端藥單紀錄（取代舊 `/history`）
- `GET /prescriptions`（過渡期可保留 `/history` 作為相容別名）
  - Header：`X-Device-Id: <uuid>`
  - 回傳該使用者的已確認藥單陣列：`[{"id", "created_at", "meds": [...]}]`
- `DELETE /prescriptions/{id}`
  - Header：`X-Device-Id: <uuid>`
  - 刪除指定藥單及連帶的 `reminders`。

### 3.5 吃藥前拍藥丸檢查（預留給 YOLOv8）
- `POST /pills/check`
- 格式：`multipart/form-data`，欄位 `file` + Header `X-Device-Id`
- 回應（規劃）：辨識出的藥丸類別、比對使用者目前時段應服藥品，回傳 `matched[]`、`missing[]`、`extra[]`、`notice`。

### 3.6 回診提醒（預留給組員 D）
- `GET /appointments`、`POST /appointments`、`DELETE /appointments/{id}`
- 欄位：`clinic_name`, `department`, `visit_at`（ISO 8601）, `notes`。

---

## 4. 雲端資料庫設計（推薦：Supabase PostgreSQL）

建議採**雙軌儲存**：
- **唯讀知識庫（`drugs.db`、交互作用表）**：包進後端 Docker 容器內本地讀取，延遲 1–2ms 且不佔雲端 DB 空間。
- **動態使用者資料**：放 Supabase PostgreSQL（免費方案 500MB，支援 `JSONB` 與日期區間關聯查詢）。

```sql
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    device_id TEXT UNIQUE NOT NULL,
    name TEXT DEFAULT '',
    allergies TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE prescriptions (
    id BIGSERIAL PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    notice TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE prescription_meds (
    id BIGSERIAL PRIMARY KEY,
    prescription_id BIGINT NOT NULL REFERENCES prescriptions(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    dose_per_time NUMERIC(6,2) NOT NULL,
    unit TEXT,
    times_per_day INT NOT NULL,
    days INT NOT NULL,
    total NUMERIC(8,2) NOT NULL,
    timing TEXT DEFAULT '飯後',
    ingredients JSONB DEFAULT '[]'::jsonb,
    start_date DATE NOT NULL DEFAULT CURRENT_DATE,
    end_date DATE NOT NULL
);

CREATE TABLE reminders (
    id BIGSERIAL PRIMARY KEY,
    prescription_id BIGINT NOT NULL REFERENCES prescriptions(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    med_name TEXT NOT NULL,
    dose_text TEXT,
    timing TEXT,
    time_hhmm TEXT NOT NULL,
    enabled BOOLEAN DEFAULT true
);

CREATE TABLE appointments (
    id BIGSERIAL PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    clinic_name TEXT NOT NULL,
    department TEXT,
    visit_at TIMESTAMPTZ NOT NULL,
    notes TEXT
);
```

> 跨藥單比對核心查詢只要撈 `WHERE user_id = $1 AND end_date >= CURRENT_DATE`，就能精準只檢查「還在吃」的藥物。

---

## 5. 上雲部署建議（Google Cloud Run）

- **避免 512MB 免費方案**：`RapidOCR` + `onnxruntime`（未來加 `yolov8n.onnx`）載入記憶體約 600MB–1.2GB，512MB 容易 OOM。
- **推薦 Google Cloud Run**（搭配 `server/Dockerfile`）：
  - 記憶體設定 **`2Gi`**、CPU **`1` 或 `2`**。
  - 內建免費 **HTTPS** 正式網址，不再需要筆電跑 ngrok。
  - 專題口試 Demo 當天把 `min-instances` 設為 `1`，可完全消除冷啟動延遲；平時設為 `0` 幾乎零費用。

### 本機測試與建置指令（於專案根目錄執行）
```bash
docker build -f server/Dockerfile -t smartmed-api .
docker run --rm -p 8000:8000 smartmed-api
```
