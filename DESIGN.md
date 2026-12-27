# SmartMed 2.0 — 台灣日曆頁設計系統 (DESIGN.md)

## Overview

**智藥管家（SmartMed 2.0）** 互動原型（`prototype/index.html`）採用 **「台灣日曆頁（Taiwan Daily Almanac）」** 視覺世界：以台灣長輩天天接觸的傳統大字撕頁日曆為骨架，搭配朱紅日曆頁頭、暖白紙底、墨黑實線框與安心綠「已服藥」印章，達到零學習門檻與 WCAG AAA 閱讀清晰度。

## Color Tokens

| Role | Token | Hex | Usage |
| :--- | :--- | :--- | :--- |
| Paper Ground | `--paper` | `#FAF6EE` | 護眼暖紙底色（高對比模式切換為 `#FFFFFF`） |
| Surface | `--surface` | `#FFFFFF` | 藥品卡片、快捷按鈕、底部導覽列 |
| Ink Primary | `--ink` | `#1A1A1A` | 主標題、藥名、實線邊框（高對比模式 `#000000`） |
| Ink Muted | `--ink-muted` | `#453F37` | 副標與服藥時機說明（高對比模式 `#000000`） |
| Almanac Vermilion | `--vermilion` | `#B8292F` | 日曆頁頭、顆數框線、L4 個人過敏紅燈阻擋 |
| Vermilion Deep | `--vermilion-deep` | `#7F1D1D` | 頁頭底線、高風險按鈕邊框 |
| Seal Green | `--seal-green` | `#14633A` | 「蓋章標記已服藥」主按鈕、「已服藥」印章 |
| Caution Orange | `--caution` | `#9A3412` | L1 跨院重複用藥與劑量上限警示 |
| Warning Amber | `--amber` | `#92400E` | L2 藥物交互作用、辨識待確認欄位 |
| Info Cobalt | `--cobalt` | `#1E40AF` | L3 高齡跌倒與嗜睡提醒 |

## Typography

- **Primary UI**: `Noto Sans TC`（`500` / `700` / `900`）
- **Tabular Numerals & Codes**: `JetBrains Mono`（`600` / `700`，啟用 `font-variant-numeric: tabular-nums`），專用於超大日期 `20`、時間 `08:00`、顆數 `1 顆`、藥丸刻字 `NORVASC 5`、6 位數配對碼 `482 915`。
- **Font Scaling (`body.large-font`)**: `--font-scale: 1.22` 等比放大全站字級，並自動將雙欄快捷按鈕（`.quick-bar`）轉為單欄垂直堆疊，藥名與警示零省略號截斷。

## Layout, Borders & Accessibility

- **Mobile Viewport**: `390px` 單欄基準，左右留白 `20px`，元件垂直間距 `16px`。
- **Touch Targets**: 所有主要按鈕高度 `56px`–`60px`，次要／開關控制項不低於 `48px`。
- **Full Ink Borders**: 卡片採 `2px solid var(--border-ink)`（高對比模式升級為 `3px solid #000000`），不使用單側彩色裝飾條，不巢狀包卡。
- **Icons**: 統一使用 `2.2px`–`2.6px` 圓角描邊 inline SVG，零 Emoji。
- **Safety & Progressive Disclosure**: L4 過敏紅燈阻擋強制置頂並以低權重虛線按鈕＋二次確認彈窗隔離覆寫動作；藥丸核對頁採標註照片優先；語音朗讀條按需浮現；6 位數配對碼預設收合、點擊才展開與倒數。

---

## 家屬 Web 儀表板 — 藥房索引櫃設計系統（`server/web/`）

家屬端正式版儀表板（`/dashboard/`）採用 **「藥房索引櫃（Apothecary Index Cabinet）」** 視覺世界（`seed:9b2de76bf3285d3f`），在保持台灣人情味的同時，與長輩撕頁日曆端區隔出清晰的遠端照護操作視角。

### Color Tokens（家屬 Web 端）

| Role | Token | Hex | Usage |
| :--- | :--- | :--- | :--- |
| Workspace Ground | `--bg` | `#F6F2E9` | 溫潤宣紙工作區底色 |
| Sheet Surface | `--surface` | `#FFFFFF` | 藥品卡片、警示明細與輸入表單 |
| Tinted Surface | `--surface-tint` | `#FBF9F4` | 折疊工具區與未排藥抽屜底色 |
| Herbal-Ink Rail | `--rail-bg` | `#20312B` | 左側 `252px` 固定導覽欄 |
| Ink Primary | `--ink` | `#1E2421` | 主要文字與標題 |
| Ink Muted | `--ink-muted` | `#555E59` | 副標、時間軸標籤與次要說明 |
| Action Herbal Teal | `--action` | `#1D5B4C` | 唯一主行動色（按鈕、進度條、啟用頁籤） |
| Vermilion Alert | `--danger` | `#B63B2E` | 危急／高風險過敏與跨院衝突 |
| Amber Pending | `--warn` | `#9A5B13` | 待確認時段、翻面核對刻字提醒 |
| Paper Border | `--border` | `#DFD7C6` | 完整四邊細框（不使用單側彩色裝飾條） |

### Typography, Layout & Accessibility

- **Font**: `Noto Sans TC`（`400` / `500` / `700` / `900`）搭配 `JetBrains Mono`（`600` / `700` 專用於時段時間、實測尺寸 `mm` 與 6 位數親情配對碼），所有數據與時間全面啟用 `font-variant-numeric: tabular-nums`。
- **Shell & 3-Cabinet Navigation**: 桌機左側 `256px` 深墨青 sticky 索引欄（`overflow-x: clip` 維持捲動固定），收斂為三個職責明確的分頁：
  1. **家屬照護總覽（預設首頁）**：未配對時呈現兩欄式配對引導桌（含 6 位數防呆輸入與 429 頻率限制倒數）；配對後呈現今日進度與最高風險摘要卡、**共用水平時間軸節點的「今日四時段抽屜」**（顯示逐項服藥勾選與已核對標記，必要時備用藥獨立收列於下方）、可篩選與漸進折疊的安全提醒（含一鍵複製「問藥師話術」與相似外觀藥丸提醒）、帶「今天」垂直基準線的跨院重疊時間軸、進行中處方一覽、緊急與藥局聯絡（`tel:` 直撥）及近期動態。
  2. **用藥與藥丸核對（第二分頁）**：頂部清楚區分「目前操作本機藥箱」與「遠端監看對象」；左側步驟 1 支援藥單拍照預覽／手動建立處方、可編修院所與就醫日、安全警示置頂與增刪藥品明細；右側步驟 2 整合自動選取當前時段、Stage 3 翻面提醒與快速重拍、白話可信度燈號（已確認／請對照刻字／未在藥箱中）、實測毫米、漏拿藥品清單與放大燈箱；「連拍多包自動建檔（2–4 包）」與「下載列印核對墊」收合於 `<details>`。
  3. **藥箱與長輩設定（第三分頁）**：完整管理長輩稱呼、年齡、性別、常見與自訂過敏藥物、家屬與藥局聯絡電話、即時倒數 15 分鐘 6 位數親情配對碼，以及依院所分組的進行中／已封存處方管理（軟刪除確認彈窗、單顆外觀建檔、同診所慣用外觀記憶）。
- **Production Reliability & Copy Hygiene**: `localStorage` 持久化本機憑證、即時連線支援指數退避＋抖動重連、瀏覽器離線／復線與分頁切換自動同步、憑證過期（401）自動中止無效重連並導回配對頁、前端圖片大小／格式預檢與防連點載入狀態；全介面零 Emoji、零工程術語、零英文狀態碼、桌機 `1440×900` 與手機 `390×844` 零水平溢位。

---

## Brand Mark（品牌標誌｜G5-B C3 深墨細框高對比定稿）

智藥管家正式品牌標誌採用 **「G5-B：積木模組日曆 × 膠囊雙眼」** 幾何極簡設計，並於 **C3 深墨細框高對比配色** 定稿：

- **雙重視覺隱喻**：遠看是台灣撕頁日曆（朱紅頂條、雙裝訂長孔、右下捲頁折角）與 45° 斜放雙節膠囊；細看浮現友善 AI 護理機器人管家（直立膠囊雙眼、分離頭身、胸口藥丸徽章）。
- **幾何留縫模數（`viewBox="0 0 120 120"`）**：頂部橫縫 `5.0px`、右下斜切縫 `4.95px`（`x + y = 183` / `190`）、膠囊中縫 `5.0px`；藥丸視覺重心 `(57.5, 74)`。
- **C3 高對比色票映射**：外底 `#F4EDE0`（App Icon / Discord 頭像）、朱紅頂條 `#B8292F`、純白紙身與雙眼 `#FFFFFF`（紙身細框 `#20312B`, `2.6px`）、折角三角 `#C7B89E`（細框 `#20312B`, `2.2px`）、飽滿安心綠半膠囊 `#0F5230`、中草本綠半膠囊 `#3E8E68`。
- **正式資產清單（`assets/brand/`）**：
  - `smartmed-mark.svg`：主標誌純向量檔（`120×120`）
  - `smartmed-favicon.svg`：16px / 32px 小尺寸專用微調 Favicon（`32×32`）
  - `smartmed-mark-mono.svg`：單色剪影版（`currentColor`，供列印與主題圖示）
  - `smartmed-mark-1024.png` / `smartmed-mark-512.png`：透明底高解析 PNG
  - `smartmed-discord-avatar-512.png`：暖紙底圓形裁切安全留白版（Discord Webhook 頭像）
- **跨端套用規範**：Android Adaptive Icon（`108dp`，前景 `scale="0.59"` 居中安全圓並提供 Material You `ic_launcher_monochrome.xml`）；Web 儀表板與原型統一採用 `smartmed-favicon.svg`；Discord 團隊推播透過 Hub Worker `/brand/avatar.png` 動態指定 `avatar_url` 與 `embed.footer.icon_url`。
