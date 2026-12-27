# SmartMed 2.0 正式環境 HTTPS 部署與連線穩定指南

本文件說明如何將 SmartMed 2.0 後端安全部署至正式 HTTPS 位址，並確保 **Android 長輩端** 與 **家屬 Web 戰情室** 在跨網路、弱網與斷線重連情境下的連線穩定度。

---

## 1. 部署前準備

### 1.1 下載並校驗 ONNX 模型權重

模型檔不進 Git，統一存放於 Google Drive `SmartMed_Models`。乾淨 clone 後執行：

```powershell
python tools/download_models.py
python tools/download_models.py --check
```

確認兩個檔案皆通過 SHA-256 校驗：
- `models/pill_detector_seg.onnx`（38.7 MB）
- `models/pill_embedder.onnx`（84.7 MB）

### 1.2 建立／確認雙 SQLite 資料庫

- 唯讀臨床庫：`data/drugs.db`（12 張表）
- 運行時使用者庫：`data/smartmed_app.db`（11 張表，服務啟動時自動初始化與安全遷移欄位）
- 上線前先跑離線測試：

```powershell
$env:SMARTMED_ENABLE_DINOV2='0'; $env:SMARTMED_ENABLE_VLM='0'; $env:SMARTMED_ENABLE_LOCAL_IMPRINT='0'
python -m unittest discover -s tests -q
```

---

## 2. 方案 A（推薦）：本機／校內 GPU 主機 + Cloudflare Tunnel

適合有現成桌機／RTX 顯卡主機且不想申請公網固定 IP 或開放路由器連接埠的場景。

1. 啟動 FastAPI（啟用 proxy headers 讓真實來源 IP 正確傳入速率限制器）：

   ```powershell
   python -m uvicorn server.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips='127.0.0.1'
   ```

2. 安裝並建立 `cloudflared` 具名隧道（自動提供正式 HTTPS 憑證與 HTTP/2）：

   ```powershell
   cloudflared tunnel login
   cloudflared tunnel create smartmed-api
   cloudflared tunnel route dns smartmed-api api.your-domain.com
   ```

3. 設定 `config.yml`（指向本機 `127.0.0.1:8000`）：

   ```yaml
   tunnel: smartmed-api
   credentials-file: C:\Users\<user>\.cloudflared\<TUNNEL_ID>.json
   ingress:
     - hostname: api.your-domain.com
       service: http://127.0.0.1:8000
       originRequest:
         httpHostHeader: api.your-domain.com
         noTLSVerify: false
     - service: http_status:404
   ```

4. 啟動隧道並確認健康探針與 SSE：

   ```powershell
   cloudflared tunnel run smartmed-api
   Invoke-RestMethod -Uri 'https://api.your-domain.com/api/v2/health'
   ```

### SSE 串流防緩衝檢核

`GET /api/v2/caregiver/events` 已內建：
- `X-Accel-Buffering: no`（避免反向代理緩衝 SSE 事件）
- `Cache-Control: no-cache, no-transform`
- 支援 `Last-Event-ID` 補播斷線期間最多 50 筆漏接事件
- 每 **15 秒** 發送 heartbeat 維持連線不斷線
- 每台長輩裝置上限 **10** 條同時 SSE 連線

---

## 3. 方案 B：Docker 與 Google Cloud Run 容器化部署

適合需要全託管、自動 TLS 憑證與零維運開關機的部署情境。專案已提供 [`server/Dockerfile`](../server/Dockerfile) 與根目錄 [`.dockerignore`](../.dockerignore)：

- **容器建置與 `.dockerignore` 保護**：
  - 於專案根目錄執行 `docker build -f server/Dockerfile -t smartmed-api:2.0 .`。
  - `.dockerignore` 已排除 `.git`、`App`、`Project-SmartMed`、`docs`、`tests`、`tools`、虛擬環境、測試圖片（`*.jpg`/`*.png`）、`data/*.csv`、`data/smartmed_app.db*` 與 SQLite WAL/SHM 暫存檔，避免映像檔膨脹或誤將本機使用者資料庫打入容器。
- **臨床知識庫 `data/drugs.db` 打包策略**：
  - `server/Dockerfile` 使用 `COPY data/seed_clinical_kb.json data/drugs.d[b] ./data/`，會將建置機上的唯讀臨床庫 `data/drugs.db` 一併打包進映像檔；若建置環境尚未建立完整 `drugs.db`，則以 `seed_clinical_kb.json` 降級啟動。**正式上線建置前請先執行 `python tools/bootstrap_kb.py --download-all` 確保完整 `data/drugs.db` 存在**。
- **動態 `${PORT}` `HEALTHCHECK` 與單實例啟動**：
  - `server/Dockerfile` 內建動態 `${PORT}` 健康探針（每 30 秒呼叫 `http://127.0.0.1:${PORT:-8000}/api/v2/health`，超時 5 秒、啟動緩衝 20 秒、重試 3 次），直接相容 Cloud Run 注入的 `PORT` 環境變數；正式驗收請同時確認 `kb_integrity_ok == true` 且 `kb_drugs_count` 對應完整 TFDA 庫（非僅種子資料）。
  - 啟動命令固定 `--workers 1 --proxy-headers --forwarded-allow-ips='*'`，確保 SQLite WAL 與記憶體內 SSE（`server/events.py`）狀態一致；Cloud Run 請固定 `--max-instances=1`（展示環境可加 `--min-instances=1` 避免冷啟動；若需水平擴展，應先將 `smartmed_app.db` 遷移至 Postgres 並導入 Redis Pub/Sub）。
- **模型策略**：`.dockerignore` 預設同時排除 `tools/` 與大型 `*.onnx`，因此預設映像檔不含 ONNX 權重（缺檔時自動降級 OpenCV 備援）。若需於容器啟用完整 `YOLO11s-seg` + `DINOv2-small`，請先於**主機或 CI 環境**執行 `python tools/download_models.py && python tools/download_models.py --check` 下載並校驗權重，再以唯讀磁碟掛載至容器 `/app/models`（例如 `-v ./models:/app/models:ro`，或透過 `SMARTMED_PILL_ONNX_PATH` / `SMARTMED_EMBEDDER_ONNX_PATH` 指定掛載路徑）。
- **記憶體建議**：至少 `2 GiB`（同時載入 `RapidOCR`、`YOLO11s-seg ONNX` 與 `DINOv2-small ONNX`）。
- **資料持久化注意**：Cloud Run 檔案系統為暫時性，`data/smartmed_app.db` **不應單獨放在容器本地磁碟**；正式多用戶長期部署請將持久磁碟／Cloud Storage FUSE 掛載至獨立目錄（如 `/mnt/data`）並設定環境變數 `SMARTMED_APP_DB_PATH=/mnt/data/smartmed_app.db`（避免直接掛載覆蓋 `/app/data` 而遮蔽映像檔內唯讀打包的 `data/drugs.db`），或遷移至託管資料庫。

---

## 4. Android 長輩端（2.0.0）正式版連線穩定設計

1. **HTTPS 網域與 Release / Debug 分離之 `network_security_config.xml`**：
   - `App/app/build.gradle` 已定版 `versionCode 2` / `versionName "2.0.0"`，並於 `AndroidManifest.xml` 掛載 `android:networkSecurityConfig="@xml/network_security_config"`（不全域開啟 `usesCleartextTraffic`）。
   - **正式版（`App/app/src/main/res/xml/network_security_config.xml`）**：預設 `cleartextTrafficPermitted="false"` 強制走 HTTPS，僅例外開放 `localhost`、`127.0.0.1`、`10.0.2.2` 本機除錯位址。
   - **開發版（`App/app/src/debug/res/xml/network_security_config.xml`）**：由 Debug Build Variant 自動覆蓋為允許區網明文 HTTP，方便同 Wi-Fi 實機聯調；打包 `assembleRelease` 時自動套用正式版嚴格 HTTPS 規則。
   - App 預設不寫死未驗證網域，於「設定與家人 → 雲端服務位址」輸入正式 `https://` 位址並點「測試連線」（打 `GET /api/v2/health`）。
2. **裝置憑證隔離與自癒**：
   - `AppPrefs` 依 Base URL 的 SHA-256 隔離儲存 `(device_id, device_secret)`、當日排程快取與離線服藥佇列，避免切換伺服器造成憑證混用。
   - 首次啟動單飛序列化完成 `POST /api/v2/auth/device` 後才發送其他 v2 請求；遇 HTTP `401` 自動輪換 `device_id` 重試一次。
3. **離線服藥佇列、開機鬧鐘重生與復線回補**：
   - 弱網或斷線時標記服藥會寫入本機佇列（帶 `prescription_med_id`、`scheduled_date`、`slot_key`、`status`、`verified_by_pill_check`、`recorded_at`），處方入庫亦支援 `Idempotency-Key` 避免弱網重試重複寫入。
   - 透過 `ConnectivityManager.NetworkCallback` 與 `MainActivity.onResume()` 在恢復連線時自動呼叫 `POST /api/v2/adherence/sync` 補傳，後端採冪等去重不重複記帳。
   - `BootCompletedReceiver` 監聽開機完成、App 更新與系統時間／時區異動事件（含 Direct Boot 鎖定狀態防護），自動重新註冊每日服藥鬧鐘與更新桌面大字小工具（`SmartMedWidgetProvider`）。

---

## 5. 家屬 Web 戰情室連線穩定、主動通知與漏服排程

- **SSE 斷線重連**：瀏覽器以 `EventSource` 訂閱 `/api/v2/caregiver/events`，斷線時自動指數退避重連，重連成功後重新拉取 `GET /api/v2/caregiver/overview` 對齊最新狀態。
- **QR Code 與配對安全**：`POST /api/v2/pairing/code` 同步回傳 6 位數配對碼、`pair_url` 與 `qr_png_base64`，家屬掃碼開啟 `/dashboard/?pair=<code>` 後會自動完成配對並清除網址列參數；配對碼維持 15 分鐘 TTL、單碼最多嘗試 5 次與 IP 速率限制（15 分鐘最多 5 次失敗）。
- **主動通知 Webhook（瀏覽器關閉時備援）**：
  - 家屬可於戰情室透過 `PUT /api/v2/caregiver/webhook` 綁定 Discord / Slack / 通用 HTTPS JSON Webhook（亦可設定伺服器環境變數 `SMARTMED_CAREGIVER_WEBHOOK_URL` 作為全域備援）。
  - 內建嚴格 SSRF 與 DNS 重綁防護，預設僅允許公開 `https://` 網址；僅於內網測試時可設 `SMARTMED_ALLOW_PRIVATE_WEBHOOK=1`，或設 `SMARTMED_ENABLE_WEBHOOKS=0` 全域停用推播。
- **上線後定時漏服檢查排程建議**：
  - 漏服提醒屬於時間驅動檢查，建議於正式環境搭配外部排程器（例如 **Google Cloud Scheduler**、**Linux Cron**、**Windows 工作排程器** 或 **Cloudflare Cron Trigger**），每 **15–30 分鐘** 定期呼叫：
    - 裝置／服務端長期排程（推薦）：`POST /api/v2/adherence/check-overdue`（攜帶對應裝置不逾期的 `X-Device-Id` / `X-Device-Secret`，Body 如 `{"grace_minutes": 30}`；雖然此端點亦接受家屬 `Authorization: Bearer <token>`，但家屬憑證僅 24 小時有效，不適合長期排程固定使用）
    - 家屬端手動／授權觸發：`POST /api/v2/caregiver/check-overdue`（攜帶家屬 Cookie 或 Bearer Token，Body 如 `{"grace_minutes": 30}`）
  - 後端透過 `alert_dispatches` 資料表對「同日同時段」做冪等去重，且已明確標記 `SKIPPED` 之藥品不視為漏服；排程重複執行不會對家屬洗版。

---

## 6. 正式上線前安全檢核表

- [ ] 全線改走 HTTPS（無公開明文 `http://` 端點），並確認 Android 正式版使用 `main/res/xml/network_security_config.xml`
- [ ] 已確認 `GET /api/v2/health` 回傳 `kb_integrity_ok: true`、`any_source_stale: false` 且 `kb_drugs_count` 為完整臨床庫筆數（容器部署前已先建置完整 `data/drugs.db`）
- [ ] 未將 `data/smartmed_app.db`、真實藥單／藥丸照片、個資、API 金鑰或 `TEAM_PIN` 提交進 Git 或打進 Docker 映像檔
- [ ] 已於主機／CI 透過 `python tools/download_models.py --check` 確認 ONNX 模型完整（容器部署時已唯讀掛載至 `/app/models` 或確認接受 OpenCV 備援）
- [ ] 若啟用家屬主動通知，已透過 `POST /api/v2/caregiver/webhook/test` 驗證送達並設定定期呼叫漏服檢查端點之排程
- [ ] 已於 Android 實機確認 `POST_NOTIFICATIONS` 權限、`smartmed_dose_reminders` 通知通道、重開機鬧鐘重生與桌面小工具正常運作
- [ ] 所有終端使用者介面（Android / Web）皆無模型名、演算法術語、英文內部狀態碼與除錯資訊
