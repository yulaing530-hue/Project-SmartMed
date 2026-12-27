package com.example.smartmed.util;

import java.util.Locale;

/**
 * 服用時機與時段標籤雙向對照工具（API 代碼 <-> 台灣繁體中文顯示）。
 */
public final class TimingMapper {

    public static final String API_AC = "AC";
    public static final String API_PC = "PC";
    public static final String API_HS = "HS";
    public static final String API_PRN = "PRN";

    public static final String DISPLAY_AC = "飯前";
    public static final String DISPLAY_PC = "飯後";
    public static final String DISPLAY_HS = "睡前";
    public static final String DISPLAY_PRN = "必要時";

    private TimingMapper() {
    }

    public static String toApiTiming(String raw) {
        if (raw == null) {
            return API_PC;
        }
        String trimmed = raw.trim();
        if (trimmed.isEmpty()) {
            return API_PC;
        }
        String upper = trimmed.toUpperCase(Locale.ROOT);
        if (API_AC.equals(upper) || DISPLAY_AC.equals(trimmed)) {
            return API_AC;
        }
        if (API_HS.equals(upper) || DISPLAY_HS.equals(trimmed)) {
            return API_HS;
        }
        if (API_PRN.equals(upper) || DISPLAY_PRN.equals(trimmed) || "不限".equals(trimmed)) {
            return API_PRN;
        }
        if (API_PC.equals(upper) || DISPLAY_PC.equals(trimmed)) {
            return API_PC;
        }
        return API_PC;
    }

    public static boolean isPrn(String timing, boolean isPrnFlag, int timesPerDay) {
        if (isPrnFlag || timesPerDay <= 0) {
            return true;
        }
        if (timing == null) {
            return false;
        }
        String trimmed = timing.trim();
        return API_PRN.equalsIgnoreCase(trimmed)
                || DISPLAY_PRN.equals(trimmed)
                || "不限".equals(trimmed);
    }

    public static String toDisplayTiming(String timing, boolean isPrnFlag) {
        if (isPrnFlag) {
            return DISPLAY_PRN;
        }
        String api = toApiTiming(timing);
        if (API_AC.equals(api)) {
            return DISPLAY_AC;
        }
        if (API_HS.equals(api)) {
            return DISPLAY_HS;
        }
        if (API_PRN.equals(api)) {
            return DISPLAY_PRN;
        }
        return DISPLAY_PC;
    }

    public static String formatTimesPerDayZh(int timesPerDay, String timing, boolean isPrnFlag) {
        if (isPrn(timing, isPrnFlag, timesPerDay)) {
            return "必要時服用";
        }
        return "一天 " + timesPerDay + " 次";
    }

    public static String slotKeyToLabelZh(String slotKey) {
        if (slotKey == null) {
            return "用藥時段";
        }
        switch (slotKey.trim().toLowerCase(Locale.ROOT)) {
            case "morning":
                return "早餐時段";
            case "noon":
                return "午餐時段";
            case "evening":
                return "晚餐時段";
            case "bedtime":
                return "睡前時段";
            default:
                return "用藥時段";
        }
    }

    public static String slotKeyToShortLabelZh(String slotKey) {
        if (slotKey == null) {
            return "用藥";
        }
        switch (slotKey.trim().toLowerCase(Locale.ROOT)) {
            case "morning":
                return "早餐";
            case "noon":
                return "午餐";
            case "evening":
                return "晚餐";
            case "bedtime":
                return "睡前";
            default:
                return "用藥";
        }
    }

    public static String slotStatusToZh(String status) {
        if (status == null) {
            return "待確認";
        }
        switch (status.trim().toUpperCase(Locale.ROOT)) {
            case "COMPLETED":
                return "已完成";
            case "DUE":
                return "待確認";
            case "PARTIAL":
                return "部分完成";
            case "UPCOMING":
                return "未到時間";
            case "EMPTY":
                return "無排藥";
            case "TAKEN":
                return "已服藥";
            case "SKIPPED":
                return "已略過";
            case "PENDING":
                return "待服藥";
            default:
                return "待確認";
        }
    }
}
