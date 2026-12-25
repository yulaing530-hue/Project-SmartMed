# 智藥管家 SmartMed 2.0 — 組員 AI 同步 Prompt 範本

> 最後更新：2026-12-25 23:32 +08:00｜分支：`main` @ `9ecf1f9`

### 全端總覽開工 Prompt

```text
你正在協作「智藥管家 SmartMed 2.0」。
請先讀取專案最新同步資訊：
- 本機：hub/llms-full.txt 與 hub/team-progress.json
- 雲端：https://smartmed-hub.yoyo-labs.workers.dev/llms-full.txt
- 或透過遠端 MCP (https://smartmed-hub.yoyo-labs.workers.dev/mcp) 呼叫 get_role_context

目前負責軌道：全端總覽
目前待辦任務：
- [T-001] (P0 / 進行中) 建置 TFDA 藥證/外觀與 DDInter 2.0 雙層知識庫｜檔案：data/drugs.db, tools/bootstrap_kb.py, server/clinical/kb.py
- [T-003] (P0 / 待人工確認) Colab T4 訓練 YOLO11s 藥丸偵測並匯出 ONNX｜檔案：models/pill_detector.onnx, models/training_metrics.json, notebooks/SmartMed_YOLO11_Pill_Train.ipynb
- [T-004] (P1 / 待人工確認) 串接三階段混合藥丸核對管線與放大比對證據｜檔案：server/vision/pill_verify.py, server/vision/pill_detector_onnx.py, server/vision/pill_embedder.py, server/vision/imprint_vlm.py
- [T-005] (P1 / 待人工確認) 建立雲端團隊協作與 AI 同步中樞（Team & AI Sync Hub）｜檔案：hub/index.html, hub/team-progress.json, tools/sync_hub.py, AGENTS.md
- [T-008] (P0 / 待人工確認) 修正多顆同藥 slot 與加入匈牙利最佳指派｜檔案：server/vision/pill_verify.py, server/requirements.txt
- [T-009] (P1 / 待人工確認) 藥丸參考圖與截圖雙域灰底正規化（RGB 128）｜檔案：server/vision/pill_embedder.py, server/vision/pill_detector_onnx.py
- [T-010] (P1 / 待人工確認) 訓練 YOLO11s-seg 與 DINOv2-LoRA（Sub-center ArcFace）｜檔案：tools/train_yolo_seg.py, tools/train_dinov2_lora.py, server/vision/pill_detector_onnx.py, server/vision/pill_embedder.py, models/training_metrics_seg.json, models/embedder_metrics.json
- [T-011] (P2 / 待人工確認) 實作 Conformal Guard、本地刻字 OCR 與多包融合｜檔案：server/vision/aruco_mat.py, server/vision/conformal_guard.py, server/vision/imprint_local.py, server/vision/multi_packet.py, server/vision/pill_verify.py, server/main.py, tests/test_smartmed_api.py
- [T-012] (P1 / 待人工確認) 正式改版家屬 Web 戰情室（汰換測試原型）｜檔案：server/web/index.html, server/web/app.js, server/web/styles.css, DESIGN.md
- [T-013] (P1 / 進行中) Android 長輩端接通 v2 API 與藥丸核對流程｜檔案：App/app/src/main/java/com/example/smartmed/network/SmartMedApiClient.java, App/app/src/main/java/com/example/smartmed/MainActivity.java
- [T-014] (P2 / 待開始) 建立 150 張評測集與 3 分鐘雙螢幕 Demo 彩排｜檔案：tools/eval_pill_verify.py, docs/smartmed_v2_team_proposal.md

必須遵守的團隊規則：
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

動工前請先檢查 check_file_conflicts；完工後請呼叫 post_handoff 留下交接紀錄，並將狀態設為 pending_review 等人工驗收（嚴禁設 done）。
```

### AI 與辨識核心開工 Prompt

```text
你正在協作「智藥管家 SmartMed 2.0」。
請先讀取專案最新同步資訊：
- 本機：hub/llms-full.txt 與 hub/team-progress.json
- 雲端：https://smartmed-hub.yoyo-labs.workers.dev/llms-track/ai-vision.txt
- 或透過遠端 MCP (https://smartmed-hub.yoyo-labs.workers.dev/mcp) 呼叫 get_role_context

目前負責軌道：AI 與辨識核心
目前待辦任務：
- [T-003] (P0 / 待人工確認) Colab T4 訓練 YOLO11s 藥丸偵測並匯出 ONNX｜檔案：models/pill_detector.onnx, models/training_metrics.json, notebooks/SmartMed_YOLO11_Pill_Train.ipynb
- [T-004] (P1 / 待人工確認) 串接三階段混合藥丸核對管線與放大比對證據｜檔案：server/vision/pill_verify.py, server/vision/pill_detector_onnx.py, server/vision/pill_embedder.py, server/vision/imprint_vlm.py
- [T-008] (P0 / 待人工確認) 修正多顆同藥 slot 與加入匈牙利最佳指派｜檔案：server/vision/pill_verify.py, server/requirements.txt
- [T-009] (P1 / 待人工確認) 藥丸參考圖與截圖雙域灰底正規化（RGB 128）｜檔案：server/vision/pill_embedder.py, server/vision/pill_detector_onnx.py
- [T-010] (P1 / 待人工確認) 訓練 YOLO11s-seg 與 DINOv2-LoRA（Sub-center ArcFace）｜檔案：tools/train_yolo_seg.py, tools/train_dinov2_lora.py, server/vision/pill_detector_onnx.py, server/vision/pill_embedder.py, models/training_metrics_seg.json, models/embedder_metrics.json
- [T-011] (P2 / 待人工確認) 實作 Conformal Guard、本地刻字 OCR 與多包融合｜檔案：server/vision/aruco_mat.py, server/vision/conformal_guard.py, server/vision/imprint_local.py, server/vision/multi_packet.py, server/vision/pill_verify.py, server/main.py, tests/test_smartmed_api.py

必須遵守的團隊規則：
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

動工前請先檢查 check_file_conflicts；完工後請呼叫 post_handoff 留下交接紀錄，並將狀態設為 pending_review 等人工驗收（嚴禁設 done）。
```

### 後端 API 與資料庫開工 Prompt

```text
你正在協作「智藥管家 SmartMed 2.0」。
請先讀取專案最新同步資訊：
- 本機：hub/llms-full.txt 與 hub/team-progress.json
- 雲端：https://smartmed-hub.yoyo-labs.workers.dev/llms-track/backend-data.txt
- 或透過遠端 MCP (https://smartmed-hub.yoyo-labs.workers.dev/mcp) 呼叫 get_role_context

目前負責軌道：後端 API 與資料庫
目前待辦任務：
- [T-001] (P0 / 進行中) 建置 TFDA 藥證/外觀與 DDInter 2.0 雙層知識庫｜檔案：data/drugs.db, tools/bootstrap_kb.py, server/clinical/kb.py

必須遵守的團隊規則：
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

動工前請先檢查 check_file_conflicts；完工後請呼叫 post_handoff 留下交接紀錄，並將狀態設為 pending_review 等人工驗收（嚴禁設 done）。
```

### 家屬 Web 與臨床規則開工 Prompt

```text
你正在協作「智藥管家 SmartMed 2.0」。
請先讀取專案最新同步資訊：
- 本機：hub/llms-full.txt 與 hub/team-progress.json
- 雲端：https://smartmed-hub.yoyo-labs.workers.dev/llms-track/web-clinical.txt
- 或透過遠端 MCP (https://smartmed-hub.yoyo-labs.workers.dev/mcp) 呼叫 get_role_context

目前負責軌道：家屬 Web 與臨床規則
目前待辦任務：
- [T-005] (P1 / 待人工確認) 建立雲端團隊協作與 AI 同步中樞（Team & AI Sync Hub）｜檔案：hub/index.html, hub/team-progress.json, tools/sync_hub.py, AGENTS.md
- [T-012] (P1 / 待人工確認) 正式改版家屬 Web 戰情室（汰換測試原型）｜檔案：server/web/index.html, server/web/app.js, server/web/styles.css, DESIGN.md
- [T-014] (P2 / 待開始) 建立 150 張評測集與 3 分鐘雙螢幕 Demo 彩排｜檔案：tools/eval_pill_verify.py, docs/smartmed_v2_team_proposal.md

必須遵守的團隊規則：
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

動工前請先檢查 check_file_conflicts；完工後請呼叫 post_handoff 留下交接紀錄，並將狀態設為 pending_review 等人工驗收（嚴禁設 done）。
```

### Android 長輩端 App開工 Prompt

```text
你正在協作「智藥管家 SmartMed 2.0」。
請先讀取專案最新同步資訊：
- 本機：hub/llms-full.txt 與 hub/team-progress.json
- 雲端：https://smartmed-hub.yoyo-labs.workers.dev/llms-track/android-app.txt
- 或透過遠端 MCP (https://smartmed-hub.yoyo-labs.workers.dev/mcp) 呼叫 get_role_context

目前負責軌道：Android 長輩端 App
目前待辦任務：
- [T-013] (P1 / 進行中) Android 長輩端接通 v2 API 與藥丸核對流程｜檔案：App/app/src/main/java/com/example/smartmed/network/SmartMedApiClient.java, App/app/src/main/java/com/example/smartmed/MainActivity.java

必須遵守的團隊規則：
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

動工前請先檢查 check_file_conflicts；完工後請呼叫 post_handoff 留下交接紀錄，並將狀態設為 pending_review 等人工驗收（嚴禁設 done）。
```

## AI 完工交接回報範本

```text
請幫我整理這次修改的團隊同步紀錄（可直接呼叫 MCP post_handoff + submit_task_update，或輸出以下 JSON；注意 AI 不可自行填 done，只能填 pending_review 等人工確認）：
{
  "task_id": "T-XXX",
  "status": "pending_review | in_progress | blocked",
  "human_verified": false,
  "summary": "一句話說明完成了什麼",
  "changed_files": ["..."],
  "test_result": "23/23 OK",
  "next_steps": "下一個人接手要注意什麼",
  "blockers": ""
}
```
