# SmartMed 2.0 API 參考手冊（完整 28 支端點）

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

### 認證標頭

- **長輩端（Android App）v2 API**：所有請求統一攜帶：
  - `X-Device-Id: <UUID>`
  - `X-Device-Secret: <secret>`（首次呼叫 `POST /api/v2/auth/device` 簽發；**只有新 `device_id` 會回傳一次 `device_secret`**，之後回傳 `null` 時請勿覆寫本機金鑰）
- **家屬端（Web 戰情室）v2 API**：先透過 `POST /api/v2/caregiver/pair` 兌換 6 位數配對碼取得 `caregiver_token`（24 小時有效，亦支援 `HttpOnly` Cookie 或 `Authorization: Bearer <token>`）。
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

- **影像上傳限制**：所有 multipart 上傳欄位名皆為 `file`，僅接受 `<= 10 MB` 的 JPG / PNG / WEBP（驗證 magic bytes）；不符回傳 HTTP `413` / `415`。

---

## 2. 端點總覽（共 28 支）

### A. 頁面與舊版相容端點（4 支）

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `GET` | `/` | 家屬 Web 正式版戰情室「藥房索引櫃」（`server/web/index.html`） |
| `GET` | `/dashboard` | 舊版儀表板導向入口（`include_in_schema=False`） |
| `POST` | `/upload` | v0.2 相容藥單上傳辨識（僅保留向後相容） |
| `GET` | `/history` | v0.2 相容辨識歷史查詢 |

### B. 系統健康檢查（1 支）

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `GET` | `/api/v2/health` | 回傳 `status`、`version`、`timezone`、`server_time`、`kb_drugs_count`、`kb_integrity_ok`、`kb_sources` 與 `any_source_stale` |

### C. 長輩裝置註冊、檔案與親情配對（4 支）

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `POST` | `/api/v2/auth/device` | 註冊或驗證長輩裝置（`X-Device-Id` / `X-Device-Secret`），新裝置回傳一次性 `device_secret` 與 `profile` |
| `GET` | `/api/v2/profile` | 取得長輩 7 欄位個人與過敏檔案 |
| `PUT` | `/api/v2/profile` | 更新全部 7 欄位（`elder_name`、`age`、`gender`、`allergies`、`caregiver_name`、`caregiver_phone`、`pharmacist_phone`）；**未傳欄位會重設為空值，前端一律送完整 7 欄位** |
| `POST` | `/api/v2/pairing/code` | 產生 6 位數家屬配對碼（有效期 15 分鐘，最多嘗試 5 次） |

### D. 處方掃描、四層安全檢查與封存（7 支）

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `POST` | `/api/v2/prescriptions/scan` | 上傳藥單照片進行 2D OCR 與個資遮蔽，回傳解析藥品、初版 `safety_report` 與 `lasa_pairs`（原圖僅在記憶體處理，不落盤） |
| `POST` | `/api/v2/prescriptions/preview-safety` | 供使用者編修藥品清單時即時試算 4 層臨床安全報告（L1 重複成分／肝毒上限、L2 雙層 DDI、L3 Beers + ACB、L4 個人過敏交叉攔截） |
| `POST` | `/api/v2/prescriptions` | 儲存確認處方（成功 HTTP `201`，回傳 `prescription`、`today_schedule`、`safety_report`）。**若命中 L4 危急過敏且未帶 `acknowledge_critical_alerts: true`，回傳 HTTP `409 Conflict` 與完整阻擋警示** |
| `GET` | `/api/v2/prescriptions` | 查詢處方清單（支援 `?include_archived=false|true`） |
| `DELETE` | `/api/v2/prescriptions/{prescription_id}` | 軟刪除／封存指定處方（並同步更新家屬端 SSE） |
| `POST` | `/api/v2/clinic-memory` | 儲存診所別名／自訂藥品記憶，提升回診辨識穩定度 |
| `POST` | `/api/v2/prescriptions/meds/{med_id}/reference-pill` | 上傳或更新單顆藥品的個人參考外觀圖 |

### E. 藥丸核對、ArUco 校正墊與多包融合（3 支）

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `GET` | `/api/v2/pills/aruco-mat.png` | 輸出可列印的 A5 ArUco 尺規核對墊 PNG（用於透視校正與 ±0.35 mm 尺寸估算） |
| `POST` | `/api/v2/pills/multi-packet-enroll` | 上傳多包分裝藥照進行跨餐包因子圖聯合建檔，輔助解決同色白藥歧義 |
| `POST` | `/api/v2/pills/verify` | Closed-Set 個人藥丸核對（表單欄位：`file`、`slot_key`、`scheduled_date`）；回傳標註預覽圖（`data:image/jpeg;base64,...`）、`detected_pills`、`missing_pills`、`lasa_pairs`、`aruco_mat`、`conformal_summary`、`tts_script` 與下列 6 種 `verdict` |

#### `POST /api/v2/pills/verify` 的 6 種 `verdict`

| `verdict` | 白話意義 | 建議前端行為 |
| --- | --- | --- |
| `MATCH` | 藥丸與本餐應服清單相符 | 顯示綠燈與「標記本時段已服藥」 |
| `COUNT_MISMATCH` | 顆數不符（多拿／少拿／疑似混入他餐藥） | 顯示紅燈、漏藥清單與重拍引導 |
| `LOOKALIKE_FLIP_TO_VERIFY` | 偵測到外觀高度相似藥丸，需翻面拍刻字 | 顯示黃燈與指定顆號 `#i` 翻面再拍提示 |
| `LOOKALIKE_CONFIRM_IMPRINT` | 候選藥品外觀雙胞胎，請人工對照正面刻字 | 顯示黃燈與刻字對照提醒 |
| `LOW_CONFIDENCE_RETRY` | 信心不足（光線／角度／遮擋／未知藥丸） | 誠實拒答，引導重拍 |
| `NO_ACTIVE_SLOT` | 該時段目前沒有排定固定藥品 | 引導切換其他餐次或先掃描藥單 |

> 前端解碼 `annotated_preview_base64` / `crop_base64` 前，**務必先剝除逗號前的 `data:image/...;base64,` 前綴**。

### F. 今日排程與離線服藥同步（3 支）

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `GET` | `/api/v2/schedule/today` | 取得今日四時段（`morning` / `noon` / `evening` / `bedtime`）應服清單、進度百分比與 `current_slot_key` |
| `POST` | `/api/v2/adherence/slot` | 一次標記整個時段已服藥／略過（可帶 `verified_by_pill_check: true`） |
| `POST` | `/api/v2/adherence/sync` | 批次補傳 Android 離線服藥佇列（每筆含 `prescription_med_id`、`scheduled_date`、`slot_key`、`status`、`verified_by_pill_check`、`recorded_at`），冪等去重 |

### G. 家屬即時戰情室與 SSE 推播（4 支）

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `POST` | `/api/v2/caregiver/pair` | 以 6 位數 `pairing_code` 綁定長輩端，回傳 `caregiver_token` 與初始 `overview`（受 IP 速率限制） |
| `POST` | `/api/v2/caregiver/follow-device` | 在單機／管理員情境切換追蹤的長輩裝置 |
| `GET` | `/api/v2/caregiver/overview` | 取得家屬戰情室完整總覽（檔案、處方、四層警示、相似藥對、今日排程與知識庫新鮮度） |
| `GET` | `/api/v2/caregiver/events` | SSE 即時事件串流（`text/event-stream`，含 `X-Accel-Buffering: no` 與 15 秒 heartbeat；每台裝置上限 10 條連線） |

### H. 展示與測試輔助端點（2 支）

| 方法 | 路徑 | 說明 |
| --- | --- | --- |
| `POST` | `/api/v2/demo/seed` | 建立內建展示用長輩檔案與處方資料 |
| `POST` | `/api/v2/demo/simulate` | 模擬服藥／異常事件推播至 SSE（供前端即時連線測試） |

---

## 3. 藥品 `timing` 枚舉契約

| API 值 | `is_prn` | 台灣繁中顯示 |
| --- | --- | --- |
| `AC` | `false` | 飯前 |
| `PC` | `false` | 飯後 |
| `HS` | `false` | 睡前 |
| `PRN` | `true`（`times_per_day` 可為 `0`） | 必要時 |

終端使用者介面（Android / Web）一律顯示台灣繁中，嚴禁直接暴露 `AC`/`PC`/`HS`/`PRN`、`MATCH`、`L4_ALLERGY`、`ACB`、`DDInter 2.0` 等工程或規則代碼。
