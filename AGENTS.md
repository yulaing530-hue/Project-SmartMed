# AGENTS.md — 智藥管家 SmartMed 2.0 團隊 AI 共同守則

> 本檔由 `tools/sync_hub.py` 自動同步產生（最後更新：2027-01-01 12:03 +08:00）。
> 所有使用 Cursor / Claude Code / Codex / Antigravity / Copilot 的組員，AI 啟動後請一律先遵守本檔。

## 開工必讀（雲端 Hub 為單一真相來源）

1. **任務狀態、人工驗收與交接紀錄一律以雲端 Hub（Cloudflare D1）為單一真相**：開工先讀 `https://smartmed-hub.yoyo-labs.workers.dev/mcp`（`get_role_context` / `check_file_conflicts`）或 `https://smartmed-hub.yoyo-labs.workers.dev/llms-track/<track>.txt`；完工透過 MCP `submit_task_update`（限填 `pending_review`）與 `post_handoff` 直接回報至雲端 Hub，不再手改本機 `hub/team-progress.json` 當任務狀態真相。
2. 程式碼事實（API、DB、測試數、commit 與各分支異動檔案）由 GitHub Actions 自動推上雲端 Hub（含 Discord 即時通知與撞檔提醒）。
3. 完整上下文包：`https://smartmed-hub.yoyo-labs.workers.dev/llms-full.txt`（離線備援：`hub/llms-full.txt`）｜架構圖：`docs/architecture.md`
4. 分軌道低 token 上下文：`hub/llms-track/<track>.txt`（`ai-vision` / `backend-data` / `web-clinical` / `android-app`）

## 專案關鍵現況

- 階段：Pill-Graph 2.0 Stage 4 交叉驗收與 Beta 實測期（Cloud Run HTTPS + 家屬 PWA + Android v2.0.4 上線，6/14 已人工確認，T-004 / T-008 / T-010 / T-013 已完成修正並重新部署，待組員複測）
- 實測指標：39 支 API｜23 張資料表｜63,144 條 DDI 規則｜YOLO11s mAP50 = 93.2%｜79 項測試
- 已人工確認任務：6 / 14（43%）· 4 項待人工確認

## 硬性規範與禁區

- 雲端 Hub（Cloudflare D1 / 遠端 MCP）為任務狀態、人工驗收與交接的單一真相來源：開工先讀 https://smartmed-hub.yoyo-labs.workers.dev/mcp 或對應軌道 llms-track/<track>.txt；完工直接透過 MCP submit_task_update（限填 pending_review）與 post_handoff 回報，不再手改本機 hub/team-progress.json 當任務狀態真相。
- 全組統一以 main 為主幹分支（取消個人常駐分支）；小修改測完可直接推 main，大功能或核心檔案開短分支 PR 測過當天合進 main 並刪除。
- 程式碼事實（API、DB、測試數、commit 與各分支異動檔案）由 GitHub Actions 自動推上雲端 Hub（並觸發撞檔檢查與 Discord 即時通知）。
- 禁止修改遺留區：Project-SmartMed/、根目錄 meds.db、yolov8n.pt、yolov8n.onnx、test_pill.jpg。
- 禁止將任何真實藥單、藥丸照片、個資或 API 金鑰提交進 Git 儲存庫。
- 修改 App/ 前先跑 git status / git diff App/，保留組員既有 UI 與排版調整。
- 修改後端或視覺程式後，必跑離線測試：SMARTMED_ENABLE_DINOV2=0 SMARTMED_ENABLE_VLM=0 python -m unittest discover -s tests -q。
- 所有對終端使用者的介面文案一律使用台灣繁體中文，嚴禁出現模型名、演算法術語或內部英文狀態碼。
- AI 完成開發後只能將任務狀態設為 pending_review（待人工確認），嚴禁自行設為 done 或 human_verified: true；所有任務一律須經人工驗收確認後才顯示已完成。
- ONNX 模型檔（models/pill_detector_seg.onnx 38.7 MB、models/pill_embedder.onnx 84.7 MB）不進 Git，統一存放於 Google Drive SmartMed_Models（https://drive.google.com/drive/folders/1rD8ZAa-BQxGztoBNEqMMTIM71oldHtDY）；乾淨 clone 後請先執行 python tools/download_models.py（或用 --check / --manifest 查驗），缺模型時系統會自動退回 OpenCV 備援辨識。

## 已鎖定架構決策（ADR）

- **ADR-01 雙 SQLite 資料庫分離**：靜態唯讀臨床庫 data/drugs.db（12 表）與運行時使用者庫 data/smartmed_app.db（11 表）完全分離。
- **ADR-02 Closed-Set 個人藥箱核對＋三階段混合辨識**：不做全台 15,000 選 1，而是依當餐藥單做 K 選 K 核對（YOLO11s ONNX → DINOv2-small → 選配 VLM），低信心誠實拒答。
- **ADR-03 雙層 DDI 規則優先序（零重複告警）**：Tier 1 精選 33 條中文高危規則永遠優先於 Tier 2 DDInter 2.0 63,111 條外源規則。
- **ADR-04 終端 UI 嚴禁暴露工程術語**：所有給長輩與家屬看的 App / Web 介面不得出現模型名、演算法名詞（如 ONNX、YOLO11、DINOv2、SSE、2D OCR）或資料庫欄位。
- **ADR-05 server/web/ 定位為測試原型模板**：server/web/ 已於 Stage 4 依 DESIGN.md 重構為正式版「藥房索引櫃」家屬 Web 儀表板與 PWA，取代早期測試原型。

## 常用命令（PowerShell）

```powershell
# 從 Google Drive 下載並校驗 ONNX 模型（乾淨 clone 後先跑）
python tools/download_models.py

# 檢查本機模型完整性（--manifest 可輸出 JSON 清單給 AI）
python tools/download_models.py --check

# 執行離線單元測試
$env:SMARTMED_ENABLE_DINOV2='0'; $env:SMARTMED_ENABLE_VLM='0'; $env:SMARTMED_ENABLE_LOCAL_IMPRINT='0'; python -m unittest discover -s tests -q

# 從 Cloudflare D1 拉回最新人工確認狀態與交接紀錄
python tools/sync_hub.py --pull https://smartmed-hub.yoyo-labs.workers.dev

# 更新本地進度、API、資料庫或架構後重新同步
python tools/sync_hub.py
```
