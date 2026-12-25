# Project SmartMed 2.0 系統重構計畫書（組員討論版）

> **專案名稱**：Project-SmartMed（智藥管家 2.0）——高齡者臨床級智慧用藥與雙端照護系統  
> **文件目的**：供專題組員對齊架構方向、介面契約、分工邊界與評審口試策略，確認後即進入實作。

---

## 一、為什麼我們需要從 v0.2 升級成 SmartMed 2.0？

目前專案已經跑通「拍照 → RapidOCR → 查 `drugs.db` → 顯示卡片」的基本雛形，但如果直接拿現況去口試，評審 30 秒內就會點破 5 個致命硬傷：

| # | 現況痛點（程式碼實證） | 評審一定會電的問題 |
|---|---|---|
| **1** | **OCR 劑量錯位風險**（`server/main.py` 用 `zip(names, doses)` 照 Y 軸硬配；`1/2 錠` 會抓成 `2 錠`） | 「藥單歪拍或漏一行，A 藥配到 B 藥的劑量怎麼辦？醫療系統可以這樣錯位嗎？」 |
| **2** | **三個「預留中」假功能**（確認儲存寫「雲端 API 預留中」、吃藥前拍藥丸跳「預留功能」、提醒排程放記憶體重開就歸零） | 「所以你們的藥單修改完其實沒存？吃藥前檢查還沒做？那跟純 OCR 工具差在哪？」 |
| **3** | **藥證資料庫缺檔與鹽類漏接**（Git 無 `drugs.db` 開箱就失效；`CLOPIDOGREL HYDROGEN` 鹽類未去淨、`ACETYLSALICYLIC ACID` 沒對應 `ASPIRIN`） | 「你的交互作用跟阿斯匹靈過敏為什麼漏抓？」 |
| **4** | **藥物外觀辨識無法應對全台上萬種相似藥丸**（根目錄僅放通用 COCO `yolov8n.onnx`） | 「台灣幾百種藥都是白色圓錠、同成分有 20 家藥廠長不同，你們怎麼辨識？資料哪裡來？」 |
| **5** | **缺乏「家人／藥師照護閉環」**（設定頁有填家人電話，但家人完全看不到長輩吃了沒、有沒有跨院重複領藥） | 「獨居長輩漏吃或跨院吃重藥，家人怎麼即時知道？」 |

---

## 二、SmartMed 2.0 五大評審殺手級亮點

我們不走「套一個雲端 LLM API 包裝」的廉價路線，而是主打醫療現場最看重的 **「100% 本地離線確定性架構：零個資出網、零 LLM 幻覺、毫秒級可追溯臨床證據」**。

### 亮點 1：2D 空間矯正 OCR 引擎（徹底消滅錯位與 4 倍過量 Bug）
- **自動傾斜矯正（Deskew）**：依文字框斜率旋轉座標後再分列，手機歪拍 10° 也不會跨行錯配。
- **中英雙語＋分數優先解析**：修正 `1/2 錠`、`半顆`、`BID/TID/QID/HS/PRN` 與飯前／飯後抽取；無法確定配對的列誠實標註 `needs_review` 給長輩確認，絕不盲配。
- **零個資留存**：原圖只在記憶體處理完立刻丟棄；自動遮蔽台灣身分證字號、新舊居留證、手機與病歷號。

### 亮點 2：四層確定性臨床安全引擎（專題核心技術壁壘）
所有警示皆對應明確臨床來源與「藥師諮詢建議話術」，完全不用沒實證的 0–100 假分數：
- **L4 個人過敏史類別攔截（`CRITICAL` 紅燈阻擋）**：支援類別展開（盤尼西林過敏攔 `AMOXICILLIN/PIPERACILLIN`；NSAID 過敏攔 `DICLOFENAC/IBUPROFEN`），並精準區分確定過敏與交叉提醒（如 `SULFA → CELECOXIB`）；未二次確認前直接回 `409 Conflict` 擋下。
- **L1 跨院時間窗重複 + 同類別重複 + 肝毒上限**：依台灣時區日期區間抓出「A 醫院與 B 診所還在吃」的同成分藥、同類別重複（如 `DICLOFENAC + IBUPROFEN` 雙 NSAID、`ACEI + ARB`），以及高齡最危險的 **`PARACETAMOL` 跨院每日總量 > 3,000 mg 肝毒警訊**。
- **L2 藥物-藥物交互作用（DDI）**：內建 30+ 條台灣高齡慢病高危交互作用（如 `NSAIDs + Aspirin/Warfarin` 出血、`ACEI/ARB + 保鉀利尿劑` 高血鉀）。
- **L3 AGS 2023 Beers Criteria 高齡不當用藥 + 累積抗膽鹼負荷（ACB ≥ 3）**：針對 ≥65 歲長輩抓出嗜睡／跌倒風險（例如我們測試藥單裡的 `MEQUITAZINE`！），並正確排除不屬 Beers 禁忌的緩釋劑型（如 `NIFEDIPINE OROS/SR/XR`）。

### 亮點 3：反傳統「Closed-Set 個人藥丸核對＋LASA 雙胞胎防呆」
正面回答評審最愛問的「上萬種藥長得一樣怎麼認？資料從哪來？」：
1. **問題暴力降維（15,000 → 3～8）**：不做全台灣 15,000 選 1，而是利用長輩已確認的現役藥箱，做成 **K 選 K 封閉集合核對（Closed-Set Verification）**。
2. **台灣官方合法資料三件套**：
   - **TFDA `InfoId=36`**（全部藥品許可證，每週更新）＋ **TFDA `InfoId=42`**（藥品外觀：形狀、顏色、刻痕、正反面刻字 `標註一/二`、官方外觀圖檔連結，每 7 日更新）。
   - **健保署「健保用藥品項檔」**：若藥袋掃到 **10 碼健保代碼** → 1 對 1 鎖定唯一藥廠的 `許可證字號` → 直接帶出 `InfoId=42` 官方外觀與刻字！
3. **首次開袋「One-Shot 個人本尊建檔」**：若診所藥單無健保碼（同成分有 20 家藥廠長不同），剛開袋確定藥名時拍 1 顆「本尊照」，後端抽 CIELAB 色彩直方圖＋形狀長寬比＋相對面積存為個人指紋——**免重訓模型、醫院換廠也不會壞**。
4. **吃藥前視覺防呆 + LASA 雙胞胎預警**：
   - 吃藥前拍桌上藥丸 → OpenCV CIELAB 光照均勻化 + Watershed **先精準數顆數**（擋掉最高頻的多拿／漏拿），並畫出高對比編號框線；背景過亂時誠實回 `LOW_CONFIDENCE_RETRY` 絕不亂猜通過。
   - 若長輩自己藥箱內剛好有兩顆極似白圓錠，主動跳出 **LASA（Look-Alike）雙胞胎警示**：「外觀極度相似，純看外表無法區分，請勿裸藥混裝，核對時請優先看正面刻字！」

### 亮點 4：展場降維打擊——雙螢幕「家屬與社區藥師即時戰情室（`/dashboard/`）」
- **零建置、同源掛載**：直接由 FastAPI 提供（免 Node.js、免額外伺服器、免 CORS）。
- **免帳密親情配對**：長輩手機產生 **6 位數 15 分鐘有效配對碼**，家屬輸入後透過 `HttpOnly SameSite` Cookie 建立 **SSE 即時連線**（支援多人同時監看）。
- **現場同步震撼效果**：手機一按「確認藥單」或「我已服藥」→ 投影幕戰情室 **< 0.5 秒即時更新**：四層臨床安全雷達、**CSS Grid 跨院用藥日期重疊條**、今日 4 時段服藥燈號與即時事件流；另附「一鍵評審 Demo 抽屜」，考場 Wi-Fi 或相機突發狀況也能穩穩展示。

### 亮點 5：高齡臨床級 Android App（去 Emoji 化＋真持久化＋安全鬧鐘）
- 拔掉滿畫面廉價 Emoji，全面換上高辨識度 **Material Vector Drawables** 與真正的 **Material 3 雙主題（標準／WCAG AAA 高對比）**，修補 `BaseActivity` 讓系統大字倍率（`font_scale=1.3`）完整生效、不裁切。
- 刪除舊版 `AddPatientActivity` 不該收的「身分證號／病歷號」，改存**年齡**與**過敏多選晶片**並同步雲端。
- 補齊 `DoseAlarmScheduler`（完整相容 Android 12–16 `targetSdk 36`，絕不因 `SCHEDULE_EXACT_ALARM` 閃退）與「5 秒測試用藥提醒」按鈕。

---

## 三、系統架構總覽

```mermaid
flowchart LR
    Elder["長輩 Android App\n(今日時段軸 / 藥單掃描 / 本尊建檔 / 藥丸核對 / TTS)"]
    Web["家屬與藥師戰情室 (/dashboard/)\n(6碼配對 / 四層安全雷達 / 跨院重疊條 / SSE 即時流)"]

    subgraph API["FastAPI 後端 (server/ 單 Worker + Async Threadpool)"]
        OCR["2D 空間矯正 OCR\n(Deskew / 分數 / 健保10碼 / PII遮蔽)"]
        PILL["Closed-Set 藥丸引擎\n(OpenCV Watershed / 本尊比對 / LASA)"]
        SAFE["四層臨床安全引擎\n(L4過敏 / L1跨院重複與肝毒 / L2 DDI / L3 Beers+ACB)"]
        SSE["SSE 即時廣播\n(audit_events 補發 / 15s 心跳)"]
    end

    KB[("data/drugs.db 唯讀知識庫\nTFDA 36 & 42 + 健保碼 + DDI + Beers + 過敏類")]
    DB[("data/smartmed_app.db 運作庫\nSQLite WAL (單機/單實例展示)\n未來多實例可外移 Postgres + Redis")]

    Elder -->|"REST JSON (X-Device-Id + Secret)"| API
    API -->|"SSE + HttpOnly Cookie"| Web
    OCR --> SAFE
    PILL --> SSE
    SAFE --> KB
    SAFE --> DB
    SSE --> DB
```

> **部署誠實說明**：唯讀 `drugs.db` 直接包入容器零延遲；運作庫採 SQLite WAL + 記憶體 SSE，適合本機展示或 Cloud Run `--max-instances=1` 單實例部署（冷啟動可一鍵載入 Demo 種子），正式商業化多實例水平擴展時再將運作表與事件流外移至 Supabase/PostgreSQL + Redis。

---

## 四、建議組員分工與介面契約

沿用現有團隊專長切分四條平行軌道，以鎖定版 REST/JSON Schema 為交界，彼此不互相卡關：

| 負責角色 | 負責模組 | 具體交付物 | 驗收指標 |
|---|---|---|---|
| **組長／AI 與後端核心** | 知識庫、2D OCR、OpenCV 藥丸引擎 | `server/clinical/normalization.py`、`kb.py`、`tools/bootstrap_kb.py`、`data/seed_clinical_kb.json`、`server/vision/prescription_ocr.py`、`pill_verify.py` | 0 條孤兒臨床規則；10° 歪拍與 `1/2 錠` 單元測試全過；OpenCV 合成圖計數與拒答測試全過 |
| **後端與資料庫組員（B）** | SQLite WAL 運作庫、v2 API、認證安全、SSE | `server/db.py`、`schemas.py`、`events.py`、`demo_seed.py`、`main.py`（含 v0.2 相容隔離）、`Dockerfile` + `.dockerignore` | `unittest` 全過；併發 4 上傳不鎖庫不卡 SSE；配對錯碼限速 `429`；軟刪除保留歷史 |
| **臨床安全與提醒組員（D）** | 四層安全規則庫校對、Android 提醒與戰情室 Web | 校對 `seed_clinical_kb.json`（DDI / Beers / ACB / 過敏類 / 藥師話術）、`server/web/` 戰情室、`DoseAlarmScheduler` | 4 層警示精準觸發且無假陽性；Web 無 XSS 且 SSE 2 秒內即時更新；API 36 測試通知必響無閃退 |
| **Android App 組員** | 高齡無障礙 UI 與 v2 串接 | Vector Drawables、Material 3 雙主題、`SmartMedApiClient` Singleton、`MainActivity`、`ScanResultActivity`、`PillVerifyActivity`、`AddPatientActivity`、`SettingsFamilyActivity` | `./gradlew testDebugUnitTest assembleDebug` 過；AVD `font_scale=1.3` 截圖無裁切零 Emoji |

---

## 五、開發排程（4 階段里程碑）

| 階段 | 目標 | 必過驗收 Gate |
|---|---|---|
| **Phase 1：知識庫與後端引擎** | 完成 `seed_clinical_kb.json`、`bootstrap_kb.py`（支援 TFDA 36/42）、2D OCR、OpenCV Closed-Set 藥丸引擎、四層安全引擎、v2 API + SSE | `python -m unittest discover -s tests -v` 全數綠燈 |
| **Phase 2：即時戰情室 Web UI** | 完成零建置 `/dashboard/`（配對門檻、Demo 抽屜、四層安全雷達、CSS Grid 跨院重疊條、SSE 即時流） | 桌面 `1440×900` & 手機 `390×844` 零溢位、XSS 實測通過、SSE 2 秒內更新 |
| **Phase 3：Android App 全面升級** | 拔除所有「預留中」與 Emoji、串接 v2 API、完成 `PillVerifyActivity`（本尊建檔＋吃藥前核對）與安全通知 | Gradle 單元測試＋APK 編譯通過；`Pixel_10_Pro_XL` AVD `font_scale=1.3` 實測通過 |
| **Phase 4：文件與口試彩排** | 更新 `README.md`、`docs/api_v2.md`、整機冷啟動回歸測試與 3 分鐘雙螢幕彩排 | 清空 DB 冷啟動 `< 2s` 完成建庫並完整跑通 Demo 腳本 |

---

## 六、評審口試「3 分鐘雙螢幕震撼 Demo 腳本」

- **準備狀態**：投影幕開筆電 `/dashboard/` 戰情室；講者手持 Android 實機／模擬器。
- **0:00 – 0:30｜情境建立與親情配對**
  - 展示長輩端設定「72 歲王阿公、盤尼西林過敏」，一鍵產生 6 位數配對碼 → 投影幕輸入配對，秒連上線（展示 A 醫院既有慢病藥 `ASPIRIN` + `CATAFLAM`）。
- **0:30 – 1:45｜高潮一：掃描 B 診所藥單，一次引爆四層確定性臨床攔截**
  - 現場掃描 B 診所藥單（含 `AMOXICILLIN 500`、`VOREN`、`Primalan(mequitazine)`）。
  - 手機與投影幕同步亮出四層可追溯報告：**L4 盤尼西林過敏紅燈阻擋（409 二次確認）**、**L1 跨院重複 `DICLOFENAC`（投影幕甘特條畫出兩院重疊天數）**、**L2 `DICLOFENAC + ASPIRIN` 腸胃出血 DDI＋藥師話術**、**L3 AGS Beers 2023 高齡跌倒與抗膽鹼警示**，同時手機國語 TTS 自動大聲朗讀提醒。
- **1:45 – 2:30｜高潮二：吃藥前視覺防呆（Closed-Set + LASA）**
  - 點「吃藥前拍藥丸核對」→ 拍桌上多放 1 顆藥的照片 → OpenCV 畫出高對比編號框線立刻報警「**中午應吃 3 顆，偵測到 4 顆！**」，並展示若藥箱含兩顆白圓錠時的 **LASA 雙胞胎防呆提示**。
- **2:30 – 3:00｜高潮三：服藥閉環與即時同步**
  - 核對正確後手機點「✓ 標記本時段已服藥」＋展示 5 秒系統用藥提醒通知 → **投影幕戰情室 0.5 秒內即時亮綠燈更新今日服藥進度與 Live Care Feed**。

---

## 七、組內開會待確認清單（5 題拍板即開工）

1. **是否全員同意 100% 本地離線確定性路線**（不綁 Gemini 付費 API Key，主打零個資出網、零幻覺、斷網可 Demo）？
2. **外觀辨識資料來源拍板**：確定採用「TFDA `InfoId=36 + 42` + 健保 10 碼對應 + 無健保碼走開袋 One-Shot 本尊建檔 + LASA 雙胞胎防呆」四合一方案？
3. **分工認領確認**：確認第四節四條軌道各自認領人選，或是否由我們先一次性把 Phase 1–3 基礎骨架寫完再分頭微調？
4. **Demo 網路與部署模式**：口試當天預計用「筆電開區網熱點本機跑 `uvicorn`」還是「部署 Google Cloud Run 單實例（`--min-instances=1 --max-instances=1`）」？
5. **藥學規則審查**：是否有認識的藥師／指導老師可協助最終核對我們內建的 30 條 DDI 與 25 條 Beers 規則文案（口試時可加分標註「經藥學專家審閱」）？
