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
