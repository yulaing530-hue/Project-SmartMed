# SmartMed 2.0 — 台灣日曆頁設計系統 (App/DESIGN.md)

## Overview

**智藥管家（SmartMed 2.0）** 原生 Android App 採用 **「台灣日曆頁（Taiwan Daily Almanac）」** 設計系統：以台灣長輩天天接觸的傳統大字撕頁日曆為骨架，搭配朱紅日曆頁頭、暖白紙底、墨黑實線框與安心綠「已服藥」印章，達到零學習門檻與 WCAG AAA 閱讀清晰度。

## Color Tokens (`res/values/colors.xml`)

| Role | Resource Name | Hex | Usage |
| :--- | :--- | :--- | :--- |
| Paper Ground | `bg_surface` | `#FAF6EE` | 護眼暖紙底色（高對比模式切換為 `#FFFFFF`） |
| Surface | `card_white` | `#FFFFFF` | 藥品卡片、快捷按鈕、底部導覽列 |
| Surface Tint | `surface_tint` | `#F3EDE0` | 次要資訊區塊與輸入提示底色 |
| Ink Primary | `text_primary` / `card_stroke` | `#1A1A1A` | 主標題、藥名、實線邊框（高對比模式 `#000000`） |
| Ink Muted | `text_secondary` / `neutral_gray` | `#453F37` | 副標與服藥時機說明 |
| Almanac Vermilion | `almanac_vermilion` / `danger_red` | `#B8292F` | 日曆頁頭、顆數框線、L4 個人過敏紅燈阻擋 |
| Vermilion Deep | `almanac_vermilion_deep` | `#7F1D1D` | 頁頭 `4dp` 底線、狀態列與高風險邊框 |
| Seal Green | `success_green` | `#14633A` | 「蓋章標記已服藥」主按鈕、「已服藥」印章 |
| Warning Amber | `warn_orange` / `warn_amber_bg` | `#92400E` / `#FEF3C7` | 辨識待確認、重複／交互作用警示 |
| Caution Orange | `caution_orange` / `caution_bg` | `#9A3412` / `#FFEDD5` | 跨院重複用藥與劑量上限警示 |
| Info Cobalt | `info_cobalt` / `info_cobalt_bg` | `#1E40AF` / `#DBEAFE` | 高齡跌倒與嗜睡提醒 |

## Layout, Icons & Accessibility

- **Zero Emoji**：全 App 移除 Emoji，統一使用 `2.2dp` 圓角描邊 Android Vector Drawables（`ic_almanac_*.xml`）。
- **Full Ink Borders**：卡片採 `2dp` `#1A1A1A` 實線邊框，頁頭下方固定 `4dp` `#7F1D1D` 壓線，底部導覽列上方 `3dp` `#1A1A1A` 分隔線。
- **Touch Targets & Anti-Misclick**：主要按鈕 `56dp`–`64dp`；刪除／覆寫等破壞性按鈕採低權重外框並以留白隔離。
- **High-Contrast & Font Scaling**：`Theme.SmartMed.HighContrast` 提供純白底＋純黑字，`BaseActivity` 支援字體倍率切換且藥名／劑量不截斷。
