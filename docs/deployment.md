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
- 運行時使用者庫：`data/smartmed_app.db`（9 張表，服務啟動時自動初始化）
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
- `Cache-Control: no-cache`
- 每 **15 秒** 發送 heartbeat 維持連線不斷線
- 每台長輩裝置上限 **10** 條同時 SSE 連線

---

## 3. 方案 B：Google Cloud Run 容器化部署

適合需要全託管、自動 TLS 憑證與零維運開關機的部署情境。

- **健康檢查路徑**：`GET /api/v2/health`（確認 `kb_integrity_ok == true`）
- **模型策略**：於映像檔建置階段或啟動腳本執行 `python tools/download_models.py --check`（避免每次請求冷下載 123 MB）
- **記憶體建議**：至少 `2 GiB`（同時載入 `RapidOCR`、`YOLO11s-seg ONNX` 與 `DINOv2-small ONNX`）
- **資料持久化注意**：Cloud Run 檔案系統為暫時性，`data/smartmed_app.db` **不應單獨放在容器本地磁碟**；正式多用戶長期部署請掛載 Cloud Storage FUSE / 持久磁碟或遷移至託管資料庫，並維持 `data/drugs.db` 唯讀打包。
- **單實例提醒**：目前 SSE 訂閱狀態保存在單一程序記憶體（`server/events.py`），若使用 SQLite + 記憶體內 SSE，請固定 `--max-instances=1`（或導入 Redis Pub/Sub 後再水平擴展）。

---

## 4. Android 長輩端正式版連線穩定設計

1. **HTTPS 網域設定**：
   - App 預設不寫死未驗證網域，於「設定與家人 → 雲端服務位址」輸入正式 `https://` 位址並點「測試連線」（打 `GET /api/v2/health`）。
   - 正式打包 Release 版前，建議在 `AndroidManifest.xml` 移除 `android:usesCleartextTraffic="true"` 或透過 `res/xml/network_security_config.xml` 僅允許開發機區網明文 HTTP、正式網域強制 HTTPS。
2. **裝置憑證隔離與自癒**：
   - `AppPrefs` 依 Base URL 的 SHA-256 隔離儲存 `(device_id, device_secret)`、當日排程快取與離線服藥佇列，避免切換伺服器造成憑證混用。
   - 首次啟動單飛序列化完成 `POST /api/v2/auth/device` 後才發送其他 v2 請求；遇 HTTP `401` 自動輪換 `device_id` 重試一次。
3. **離線服藥佇列與復線回補**：
   - 弱網或斷線時標記服藥會寫入本機佇列（帶 `prescription_med_id`、`scheduled_date`、`slot_key`、`status`、`verified_by_pill_check`、`recorded_at`）。
   - 透過 `ConnectivityManager.NetworkCallback` 與 `MainActivity.onResume()` 在恢復連線時自動呼叫 `POST /api/v2/adherence/sync` 補傳，後端採冪等去重不重複記帳。

---

## 5. 家屬 Web 戰情室連線穩定與重連

- 瀏覽器以 `EventSource` 訂閱 `/api/v2/caregiver/events`，斷線時自動指數退避重連，重連成功後重新拉取 `GET /api/v2/caregiver/overview` 對齊最新狀態。
- 家屬配對碼採 6 位數、15 分鐘 TTL、單碼最多嘗試 5 次與 IP 速率限制（15 分鐘最多 5 次失敗）。

---

## 6. 正式上線前安全檢核表

- [ ] 全線改走 HTTPS（無公開明文 `http://` 端點）
- [ ] 已確認 `GET /api/v2/health` 回傳 `kb_integrity_ok: true` 且 `any_source_stale: false`
- [ ] 未將 `data/smartmed_app.db`、真實藥單／藥丸照片、個資、API 金鑰或 `TEAM_PIN` 提交進 Git
- [ ] 已透過 `python tools/download_models.py --check` 確認本機／容器 ONNX 模型完整
- [ ] 已於 Android 實機確認 `POST_NOTIFICATIONS` 權限與 `smartmed_dose_reminders` 通知通道正常運作
- [ ] 所有終端使用者介面（Android / Web）皆無模型名、演算法術語、英文內部狀態碼與除錯資訊
