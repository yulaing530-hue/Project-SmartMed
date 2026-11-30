package com.example.smartmed.reminder;

import com.example.smartmed.model.MedItem;
import com.example.smartmed.model.ReminderSlot;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;

/**
 * 預留給組員 D（提醒與交互作用）的模組介面（純記憶體／雲端導向，無本地資料庫）。
 * 目前提供：
 * 1. 依「一天幾次 + 服用時機」推算早/中/晚/睡前建議用藥時間。
 * 2. 暫存本次確認藥單的提醒預覽清單供 UI 展示，待雲端提醒 API 與推播排程接上後即可替換。
 * 3. 交互作用檢查掛勾。
 */
public final class ReminderModule {

    private static final List<ReminderSlot> previewSlots = new ArrayList<>();

    private ReminderModule() {
    }

    public static List<String> suggestTimes(int timesPerDay, String timing) {
        String safeTiming = timing == null ? "" : timing.trim();
        if (timesPerDay <= 0) {
            return Collections.emptyList();
        }
        if (timesPerDay == 1) {
            if ("睡前".equals(safeTiming)) {
                return Collections.singletonList("21:30");
            }
            return Collections.singletonList("飯前".equals(safeTiming) ? "07:30" : "08:00");
        }
        if (timesPerDay == 2) {
            return "飯前".equals(safeTiming)
                    ? Arrays.asList("07:30", "17:30")
                    : Arrays.asList("08:00", "18:00");
        }
        if (timesPerDay == 3) {
            return "飯前".equals(safeTiming)
                    ? Arrays.asList("07:30", "11:30", "17:30")
                    : Arrays.asList("08:00", "12:30", "18:00");
        }
        return Arrays.asList("08:00", "12:00", "17:00", "21:00");
    }

    public static List<ReminderSlot> buildSlots(List<MedItem> meds) {
        List<ReminderSlot> slots = new ArrayList<>();
        if (meds == null || meds.isEmpty()) {
            return slots;
        }
        long tempId = 1;
        for (MedItem med : meds) {
            String timing = med.getSafeTiming();
            List<String> times = suggestTimes(med.timesPerDay, timing);
            String doseText = "每次 " + MedItem.formatNumber(med.dosePerTime) + " " + med.getSafeUnit();
            for (String time : times) {
                ReminderSlot slot = new ReminderSlot();
                slot.id = tempId++;
                slot.medName = med.name != null && !med.name.isEmpty() ? med.name : "未命名藥品";
                slot.doseText = doseText;
                slot.timing = timing;
                slot.timeHhmm = time;
                slot.enabled = true;
                slots.add(slot);
            }
        }
        slots.sort(Comparator.comparing(s -> s.timeHhmm));
        return slots;
    }

    public static void setPreviewSlotsFromMeds(List<MedItem> meds) {
        previewSlots.clear();
        previewSlots.addAll(buildSlots(meds));
    }

    public static List<ReminderSlot> getPreviewSlots() {
        return new ArrayList<>(previewSlots);
    }

    public static List<String> checkLocalInteractions(List<MedItem> meds) {
        // TODO(組員 D): 改由雲端交互作用 API 回傳結果後整合到介面警示
        return Collections.emptyList();
    }
}
