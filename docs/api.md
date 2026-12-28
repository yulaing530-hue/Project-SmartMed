# SmartMed 2.0 API 參考手冊（完整 39 支端點）

對應程式：[server/main.py](../server/main.py)。伺服器預設時區為 `Asia/Taipei`，版本 `2.0.0`。  
啟動後可直接瀏覽互動式 OpenAPI 文件：`/docs`。

---

## 1. 連線位址與認證方式

| 情境 | Base URL |
| --- | --- |
| 電腦本機開發 | `http://127.0.0.1:8000` |
| Android 模擬器連本機後端 | `http://10.0.2.2:8000` |
| 同區網實機測試 | `http://<電腦區網 IP>:8000`（啟動加 `--host 0.0.0.0`） |
| 正式環境（HTTPS） | 見 [docs/deployment.md](deployment.md)（Cloudflare Tunnel / Cloud Run） |

### 認證標頭與冪等契約

- **長輩端（Android App）v2 API**：所有請求統一攜帶：
  - `X-Device-Id: <UUID>`
  - `X-Device-Secret: <secret>`（首次呼叫 `POST /api/v2/auth/device` 簽發；**只有新 `device_id` 會回傳一次 `device_secret`**，之後回傳 `null` 時請勿覆寫本機金鑰）
- **家屬端（Web 戰情室）v2 API**：先透過 `POST /api/v2/caregiver/pair` 兌換 6 位數配對碼取得 `caregiver_token`（24 小時有效，同步寫入 `HttpOnly` Cookie `smartmed_caregiver_token`（`Path=/api/v2/caregiver`、`SameSite=Lax`），亦支援 `Authorization: Bearer <token>`）。
- **處方建立冪等標頭（`Idempotency-Key`）**：
  - `POST /api/v2/prescriptions` 支援選填 `Idempotency-Key`（最長 128 字元，效期 24 小時，依 `(device_id, endpoint, idempotency_key)` 隔離儲存於 `idempotency_keys` 表）。
  - 弱網重試時，若相同金鑰且請求內容（`SHA-256`）一致，後端直接重播原本的 HTTP `201` 回應並附上標頭 `X-Idempotent-Replayed: true`，不重複寫入資料庫。
  - 若相同金鑰被重複用於不同處方內容，後端拒絕並回傳 HTTP `422` 與錯誤碼 `IDEMPOTENCY_KEY_REUSED`。
- **錯誤格式（`ApiError`）**：

```json
{
  "error": {
    "code": "INVALID_DEVICE_SECRET",
    "message_zh": "裝置憑證無效，請重新註冊。",
    "details": {}
  }
}
```

- **影像上傳限制**：所有 multipart 上傳欄位名皆為 `file`（多包建檔為 `files`），單檔僅接受 `<= 10 MB` 的 JPG / PNG / WEBP（驗證 magic bytes）；不符回傳 HTTP `413` / `415`。

---

## 2. 端點總覽（共 39 支）

### A. 頁面與舊版相容端點（4 支）

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `GET` | `/` | 伺服器運作狀態與版本 JSON（含 `dashboard: "/dashboard/"`；家屬 Web 正式版戰情室掛載於靜態路徑 `/dashboard/`） |
| `GET` | `/dashboard` | 導向 `/dashboard/`（HTTP `307`，`include_in_schema=False`） |
| `POST` | `/upload` | v0.2 相容藥單上傳辨識（僅保留向後相容） |
| `GET` | `/history` | v0.2 相容辨識歷史查詢 |

### B. 系統健康檢查（1 支）

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `GET` | `/api/v2/health` | 回傳 `status`、`version`、`timezone`、`server_time`、`kb_drugs_count`、`kb_integrity_ok`、`kb_sources` 與 `any_source_stale` |

### C. 長輩裝置註冊、檔案、主動通知與親情配對（5 支）

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `POST` | `/api/v2/auth/device` | 註冊或驗證長輩裝置（`X-Device-Id` / `X-Device-Secret`），新裝置回傳一次性 `device_secret` 與 `profile` |
| `GET` | `/api/v2/profile` | 取得長輩個人檔案（含 7 個基本與聯絡欄位，以及 `webhook_configured`、`webhook_masked` 遮罩狀態，不回傳原始 Webhook 網址） |
| `PUT` | `/api/v2/profile` | 更新長輩 7 個基本與聯絡欄位（`elder_name`、`age`、`gender`、`allergies`、`caregiver_name`、`caregiver_phone`、`pharmacist_phone`）及選填 `caregiver_webhook_url`（須為公開 `https://` 網址，受 SSRF 檢查；**未傳或為 `null` 時保留既有 Webhook 設定不覆寫**，傳入 `""` 可清除；其餘 7 欄位未傳會重設為空值，前端應送完整欄位） |
| `POST` | `/api/v2/profile/webhook/test` | 長輩端測試家屬主動通知連線（須傳 JSON Body，如 `{}` 或 `{"webhook_url": "https://..."}`；未傳 `webhook_url` 則使用已存設定或環境變數 `SMARTMED_CAREGIVER_WEBHOOK_URL`）；未設定或網址不合法回傳 `400`（`WEBHOOK_NOT_CONFIGURED` / `INVALID_WEBHOOK_URL`），發送前另作 DNS 重綁檢查並停用重新導向，外部發送失敗回傳 `502`（`WEBHOOK_DELIVERY_FAILED`） |
| `POST` | `/api/v2/pairing/code` | 產生 6 位數家屬配對碼（有效期 15 分鐘，最多嘗試 5 次），同時回傳可直接掃碼配對的 `pair_url`（`<base>/dashboard/?pair=<6位碼>`）與純 Python 編碼之 `qr_png_base64`（`data:image/png;base64,...`） |

### D. 處方掃描、四層安全檢查與封存（9 支）

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `POST` | `/api/v2/prescriptions/scan` | 上傳藥單照片進行 2D OCR 與個資遮蔽，回傳解析藥品、初版 `safety_report` 與 `lasa_pairs`（原圖僅在記憶體處理，不落盤；若辨識出的就醫日期已過期，安全評估會改從今日起算以保留跨院重疊比對，回傳之 `visit_date` 維持原藥單日期） |
| `POST` | `/api/v2/prescriptions/preview-safety` | 供使用者編修藥品清單時即時試算 4 層臨床安全報告（L1 重複成分／肝毒上限、L2 雙層 DDI、L3 Beers + ACB、L4 個人過敏交叉攔截） |
| `POST` | `/api/v2/prescriptions` | 儲存確認處方（成功 HTTP `201`，回傳 `prescription_id`、`meds`、`today_schedule`、`safety_report`）。支援 `Idempotency-Key` 標頭（同 key 同內容重播 `201` 並附 `X-Idempotent-Replayed: true`；同 key 不同內容回傳 `422 IDEMPOTENCY_KEY_REUSED`）。**若命中 L4 危急過敏且未帶 `acknowledge_critical_alerts: true`，回傳 HTTP `409 Conflict` 與完整阻擋警示**；命中 `CRITICAL` / `HIGH` 風險時會非同步推播家屬 Webhook |
| `GET` | `/api/v2/prescriptions` | 查詢處方清單（支援 `?include_archived=false|true`） |
| `DELETE` | `/api/v2/prescriptions/{prescription_id}` | 軟刪除／封存指定處方（並同步更新家屬端 SSE） |
| `POST` | `/api/v2/prescriptions/{prescription_id}/reactivate` | 將已儲存的過期處方改從今日起算（同步更新所有藥品 `start_date` / `end_date`），重新產生 `today_schedule` 與 `safety_report` 並推播 SSE（供舊藥袋實機測試與重新啟用處方使用） |
| `POST` | `/api/v2/clinic-memory` | 儲存診所別名／自訂藥品記憶，提升回診辨識穩定度 |
| `POST` | `/api/v2/prescriptions/meds/{med_id}/reference-pill` | 上傳或更新單顆藥品的個人參考外觀圖 |
| `PATCH` | `/api/v2/prescriptions/meds/{med_id}/nickname` | 長輩端設定或清除單顆藥品的自訂稱呼（`nickname`，最長 30 字，傳空字串可恢復預設中文短藥名），即時重算 `today_schedule` 與推播 SSE |

### E. 藥丸核對、ArUco 校正墊與多包融合（3 支）

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `GET` | `/api/v2/pills/aruco-mat.png` | 輸出可列印的 A5 ArUco 尺規核對墊 PNG（用於透視校正與 ±0.35 mm 尺寸估算） |
| `POST` | `/api/v2/pills/multi-packet-enroll` | 上傳 2–4 包不同時段分裝藥照進行跨餐包因子圖聯合建檔，輔助解決同色白藥歧義 |
| `POST` | `/api/v2/pills/verify` | Closed-Set 個人藥丸核對（表單欄位：`file`、`slot_key`、`local_date`）；回傳標註預覽圖（`data:image/jpeg;base64,...`）、`detected_pills`、`missing_pills`、`lasa_pairs`、`aruco_mat`、`conformal_summary`、`tts_script` 與下列 6 種 `verdict`（異常判定會非同步推播家屬 Webhook） |

#### `POST /api/v2/pills/verify` 的 6 種 `verdict`

| `verdict` | 白話意義 | 建議前端行為 |
| --- | --- | --- |
| `MATCH` | 藥丸與本餐應服清單相符 | 顯示綠燈與「標記本時段已服藥」 |
| `COUNT_MISMATCH` | 顆數不符（多拿／少拿／疑似混入他餐藥） | 顯示紅燈、漏藥清單與重拍引導 |
| `LOOKALIKE_FLIP_TO_VERIFY` | 偵測到外觀高度相似藥丸，需翻面拍刻字 | 顯示黃燈與指定顆號 `#i` 翻面再拍提示 |
| `LOOKALIKE_CONFIRM_IMPRINT` | 候選藥品外觀雙胞胎，請人工對照正面刻字 | 顯示黃燈與刻字對照提醒 |
| `LOW_CONFIDENCE_RETRY` | 信心不足（光線／角度／遮擋／未知藥丸） | 誠實拒答，引導重拍 |
| `NO_ACTIVE_SLOT` | 該時段目前沒有排定固定藥品 | 引導切換其他餐次或先掃描藥單 |

> 前端解碼 `annotated_preview_base64` / `crop_base64` / `qr_png_base64` 前，**務必先剝除逗號前的 `data:image/...;base64,` 前綴**。

### F. 今日排程、漏服檢查與離線服藥同步（4 支）

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `GET` | `/api/v2/schedule/today` | 取得今日四時段（`morning` / `noon` / `evening` / `bedtime`）應服清單、進度百分比與 `current_slot_key` |
| `POST` | `/api/v2/adherence/slot` | 一次標記整個時段已服藥／略過（可帶 `verified_by_pill_check: true`；標記 `SKIPPED` 時會非同步推播家屬提醒） |
| `POST` | `/api/v2/adherence/check-overdue` | 檢查指定日期與時間是否仍有逾期未打卡（`PENDING`）之應服時段（已明確標記 `SKIPPED` 者不視為漏服）。支援已註冊長輩裝置標頭（`X-Device-Id` / `X-Device-Secret`）或家屬 `Authorization: Bearer <token>`（因 `HttpOnly` Cookie 限 `Path=/api/v2/caregiver`，瀏覽器 Cookie 情境請改呼 `/api/v2/caregiver/check-overdue`）；須傳 JSON Body（至少 `{}`），欄位：`grace_minutes`（預設 `30`，範圍 `0–720`）、選填 `target_date`（`YYYY-MM-DD`）與 `now_hhmm`（`HH:MM`），格式錯誤回傳 `400 INVALID_DATETIME`。同日同時段透過 `alert_dispatches` 去重，首次逾期時寫入 `dose_overdue` 事件、推播 SSE 並觸發家屬 Webhook，回傳 `overdue_slots`、`newly_notified_count`、`newly_notified` |
| `POST` | `/api/v2/adherence/sync` | 批次補傳 Android 離線服藥佇列（每筆含 `prescription_med_id`、`scheduled_date`、`slot_key`、`status`、`verified_by_pill_check`、`recorded_at`），冪等去重 |

### G. 家屬即時戰情室、主動通知與 SSE 推播（8 支）

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `POST` | `/api/v2/caregiver/pair` | 以 6 位數 `pairing_code` 綁定長輩端，回傳 `caregiver_token` 與初始 `overview`（受 IP 速率限制） |
| `POST` | `/api/v2/caregiver/follow-device` | 在單機／管理員情境切換追蹤的長輩裝置 |
| `GET` | `/api/v2/caregiver/overview` | 取得家屬戰情室完整總覽（檔案、處方、四層警示、相似藥對、今日排程與知識庫新鮮度） |
| `GET` | `/api/v2/caregiver/events` | SSE 即時事件串流（`text/event-stream`，含 `X-Accel-Buffering: no`、`Cache-Control: no-cache, no-transform` 與 15 秒 heartbeat，支援 `Last-Event-ID` 補播最多 50 筆漏接事件；每台裝置上限 10 條連線） |
| `PUT` | `/api/v2/caregiver/webhook` | 家屬端（Cookie 或 Bearer 認證）設定或清除配對長輩的主動通知 Webhook 網址（`caregiver_webhook_url` 預設 `""`，傳入 `""` 或省略即清除；支援 Discord / Slack / 通用 HTTPS JSON，存檔時驗證網址與 SSRF 規則，發送前另作 DNS 重綁檢查並停用重新導向；不合法回傳 `400 INVALID_WEBHOOK_URL`），回傳更新後 `profile`（僅顯示遮罩 `webhook_masked`） |
| `POST` | `/api/v2/caregiver/webhook/test` | 家屬端（Cookie 或 Bearer 認證）發送主動通知連線測試（須傳 JSON Body，如 `{}` 或 `{"webhook_url": "https://..."}`；未傳 `webhook_url` 則測試已存設定或全域備援；回傳 `{"ok": true, "message_zh": "..."}`，錯誤碼同 `/api/v2/profile/webhook/test`） |
| `POST` | `/api/v2/caregiver/check-overdue` | 家屬端專屬漏服檢查端點（僅接受家屬 Cookie 或 Bearer 認證，配合 `HttpOnly` Cookie 的 `Path=/api/v2/caregiver` 範圍；須傳 JSON Body 如 `{}` 或 `{"grace_minutes": 30}`，去重行為與回傳結構同 `POST /api/v2/adherence/check-overdue`） |
| `PATCH` | `/api/v2/caregiver/meds/{med_id}/nickname` | 家屬端（Cookie 或 Bearer 認證）設定或清除配對長輩單顆藥品的自訂稱呼（結構與錯誤碼同 `PATCH /api/v2/prescriptions/meds/{med_id}/nickname`） |

### H. 展示、測試帳號與錯誤回報端點（5 支）

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `POST` | `/api/v2/demo/seed` | 建立內建展示用長輩檔案與處方資料 |
| `POST` | `/api/v2/demo/simulate` | 模擬服藥／異常事件推播至 SSE（供前端即時連線測試） |
| `POST` | `/api/v2/demo/load-persona` | 需帶 `X-Device-Id`／`X-Device-Secret`：依 `persona`（`wang_conflict` / `lin_steady` / `reset_empty`）將測試案例載入至呼叫者自己的獨立裝置（不影響其他組員、保留既有金鑰與 Webhook），回傳 `profile`、`today_schedule` 與 `safety_report` |
| `POST` | `/api/v2/feedback/report` | 測試人員錯誤／閃退回報（可選帶裝置憑證，無憑證或憑證錯誤則以 `anonymous` 寫入避免遺失閃退紀錄；`description` 與 `log_excerpt` 不可皆空，否則 `400 EMPTY_REPORT`）；若後端有設 `SMARTMED_BUG_WEBHOOK_URL` 會同步非阻塞轉發至 Discord/Slack |
| `GET` | `/api/v2/feedback/reports` | 查詢測試回報清單（支援 `limit`、`status`、`category` 篩選；若環境變數有設 `SMARTMED_ADMIN_TOKEN`，須帶 `X-Admin-Token` 或 `Authorization: Bearer`） |

---

## 3. 藥品 `timing` 枚舉契約

| API 值 | `is_prn` | 台灣繁中顯示 |
| --- | --- | --- |
| `AC` | `false` | 飯前 |
| `PC` | `false` | 飯後 |
| `HS` | `false` | 睡前 |
| `PRN` | `true`（`times_per_day` 可為 `0`） | 必要時 |

終端使用者介面（Android / Web）一律顯示台灣繁中，嚴禁直接暴露 `AC`/`PC`/`HS`/`PRN`、`MATCH`、`L4_ALLERGY`、`ACB`、`DDInter 2.0` 等工程或規則代碼。
