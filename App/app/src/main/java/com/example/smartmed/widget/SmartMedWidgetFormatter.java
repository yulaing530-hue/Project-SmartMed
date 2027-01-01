package com.example.smartmed.widget;

import com.example.smartmed.model.SafetyReport;
import com.example.smartmed.model.TodaySchedule;
import com.example.smartmed.util.CriticalMedAlertHelper;
import com.example.smartmed.util.TimingMapper;

import java.util.ArrayList;
import java.util.List;

/**
 * 純邏輯桌面小工具文案排版器（便於 JVM 單元測試，不依賴 Android Framework）。
 */
public final class SmartMedWidgetFormatter {

    public static final class WidgetState {
        public final String headerText;
        public final String progressText;
        public final String nextSlotTitle;
        public final String nextSlotDetail;
        public final String nextSlotKey;
        public final boolean allDone;
        public final boolean hasSchedule;
        public final String actionText;
        public final boolean hasCriticalAlert;

        public WidgetState(String headerText,
                           String progressText,
                           String nextSlotTitle,
                           String nextSlotDetail,
                           String nextSlotKey,
                           boolean allDone,
                           boolean hasSchedule,
                           String actionText) {
            this(headerText, progressText, nextSlotTitle, nextSlotDetail, nextSlotKey, allDone, hasSchedule, actionText, false);
        }

        public WidgetState(String headerText,
                           String progressText,
                           String nextSlotTitle,
                           String nextSlotDetail,
                           String nextSlotKey,
                           boolean allDone,
                           boolean hasSchedule,
                           String actionText,
                           boolean hasCriticalAlert) {
            this.headerText = headerText;
            this.progressText = progressText;
            this.nextSlotTitle = nextSlotTitle;
            this.nextSlotDetail = nextSlotDetail;
            this.nextSlotKey = nextSlotKey;
            this.allDone = allDone;
            this.hasSchedule = hasSchedule;
            this.actionText = actionText;
            this.hasCriticalAlert = hasCriticalAlert;
        }
    }

    private SmartMedWidgetFormatter() {
    }

    public static WidgetState format(String elderName, TodaySchedule cachedSchedule, String todayDateStr) {
        return format(elderName, cachedSchedule, null, todayDateStr);
    }

    public static WidgetState format(String elderName,
                                     TodaySchedule cachedSchedule,
                                     SafetyReport safetyReport,
                                     String todayDateStr) {
        String cleanName = elderName != null ? elderName.trim() : "";
        String header = cleanName.isEmpty() ? "智藥管家｜今日用藥" : (cleanName + "・今日用藥");

        if (cachedSchedule == null || cachedSchedule.slots == null || cachedSchedule.slots.isEmpty()) {
            return new WidgetState(
                    header,
                    "尚未建立今日用藥",
                    "點此開啟智藥管家",
                    "掃描藥單後即可顯示每日四時段用藥提醒",
                    "morning",
                    false,
                    false,
                    "開啟智藥管家",
                    false
            );
        }

        TodaySchedule effective = (todayDateStr != null && !todayDateStr.equals(cachedSchedule.date))
                ? TodaySchedule.resetForDate(cachedSchedule, todayDateStr)
                : cachedSchedule;

        int activeSlots = 0;
        int doneSlots = 0;
        TodaySchedule.ScheduleSlot nextSlot = null;

        for (TodaySchedule.ScheduleSlot slot : effective.slots) {
            if (slot == null || slot.totalCount <= 0 || "EMPTY".equalsIgnoreCase(slot.status)) {
                continue;
            }
            activeSlots++;
            if ("COMPLETED".equalsIgnoreCase(slot.status)) {
                doneSlots++;
            } else if (nextSlot == null) {
                nextSlot = slot;
            }
        }

        if (activeSlots == 0) {
            return new WidgetState(
                    header,
                    "今日無固定服藥排程",
                    "目前無需定時服藥",
                    "如有新處方請點此拍照建檔",
                    "morning",
                    false,
                    false,
                    "開啟智藥管家",
                    false
            );
        }

        if (nextSlot == null) {
            return new WidgetState(
                    header,
                    "今日已完成 " + doneSlots + " / " + activeSlots + " 時段",
                    "今天應服藥品已全部完成",
                    "請多喝溫開水，明天繼續保持好習慣",
                    "morning",
                    true,
                    true,
                    "查看今日用藥",
                    false
            );
        }

        String slotLabel = (nextSlot.labelZh != null && !nextSlot.labelZh.trim().isEmpty())
                ? nextSlot.labelZh.trim()
                : TimingMapper.slotKeyToLabelZh(nextSlot.slotKey);
        String timeStr = nextSlot.timeHhmm != null ? nextSlot.timeHhmm.trim() : "";

        List<CriticalMedAlertHelper.CriticalMedMatch> criticalMatches =
                CriticalMedAlertHelper.findSlotCriticalMeds(nextSlot, safetyReport);
        if (!criticalMatches.isEmpty()) {
            boolean hasAllergy = CriticalMedAlertHelper.hasAnyAllergy(criticalMatches);
            List<String> critNames = CriticalMedAlertHelper.uniqueDisplayNames(criticalMatches);
            String nextTitle = (hasAllergy ? "【先不要吃】" : "【先問藥師】")
                    + slotLabel + (timeStr.isEmpty() ? "" : (" " + timeStr))
                    + (hasAllergy ? "・含過敏藥" : "・危急提醒");
            String detail = (hasAllergy ? "含過敏藥：" : "危急提醒：")
                    + String.join("、", critNames)
                    + "。先不要吃，先問藥師！";
            return new WidgetState(
                    header,
                    "今日進度 " + doneSlots + " / " + activeSlots + " 時段",
                    nextTitle,
                    detail,
                    nextSlot.slotKey != null ? nextSlot.slotKey : "morning",
                    false,
                    true,
                    "先問藥師／查看警示",
                    true
            );
        }

        String nextTitle = "下一餐：" + slotLabel + (timeStr.isEmpty() ? "" : (" " + timeStr));

        List<String> names = new ArrayList<>();
        if (nextSlot.meds != null) {
            for (TodaySchedule.SlotMedItem med : nextSlot.meds) {
                if (med != null) {
                    String label = med.getPrimaryDisplayName();
                    if (!label.isEmpty() && !"未命名藥品".equals(label)) {
                        names.add(label);
                    }
                }
                if (names.size() >= 3) {
                    break;
                }
            }
        }
        String detail;
        if (names.isEmpty()) {
            detail = "本時段應服 " + nextSlot.totalCount + " 種藥品";
        } else if (nextSlot.totalCount > names.size()) {
            detail = "應服 " + nextSlot.totalCount + " 種：" + String.join("、", names) + " 等";
        } else {
            detail = "應服：" + String.join("、", names);
        }

        return new WidgetState(
                header,
                "今日進度 " + doneSlots + " / " + activeSlots + " 時段",
                nextTitle,
                detail,
                nextSlot.slotKey != null ? nextSlot.slotKey : "morning",
                false,
                true,
                "拍藥丸核對",
                false
        );
    }
}
