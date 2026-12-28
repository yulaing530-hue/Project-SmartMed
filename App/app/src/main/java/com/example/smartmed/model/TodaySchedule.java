package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

import java.util.ArrayList;
import java.util.List;

/**
 * 今日用藥排程與各時段服藥狀態。
 */
public class TodaySchedule {
    @SerializedName("date")
    public String date;

    @SerializedName("current_slot_key")
    public String currentSlotKey;

    @SerializedName("total_scheduled")
    public int totalScheduled;

    @SerializedName("taken_count")
    public int takenCount;

    @SerializedName("adherence_pct")
    public int adherencePct;

    @SerializedName("slots")
    public List<ScheduleSlot> slots = new ArrayList<>();

    @SerializedName("prn_meds")
    public List<MedItem> prnMeds = new ArrayList<>();

    public ScheduleSlot findSlot(String slotKey) {
        if (slotKey == null || slots == null) {
            return null;
        }
        for (ScheduleSlot s : slots) {
            if (slotKey.equalsIgnoreCase(s.slotKey)) {
                return s;
            }
        }
        return null;
    }

    /**
     * 當跨日離線開啟本機快取排程時，重置服藥進度與各時段狀態為指定日期的新排程。
     */
    public static TodaySchedule resetForDate(TodaySchedule source, String todayDate) {
        if (source == null || todayDate == null || todayDate.trim().isEmpty()) {
            return null;
        }
        String normalizedDate = todayDate.trim();
        if (normalizedDate.equals(source.date)) {
            return source;
        }

        TodaySchedule copy = new TodaySchedule();
        copy.date = normalizedDate;
        copy.takenCount = 0;
        copy.adherencePct = 0;
        copy.prnMeds = source.prnMeds != null ? new ArrayList<>(source.prnMeds) : new ArrayList<>();
        copy.slots = new ArrayList<>();

        int totalScheduled = 0;
        String firstNonEmptySlotKey = null;

        if (source.slots != null) {
            for (ScheduleSlot s : source.slots) {
                if (s == null) {
                    continue;
                }
                ScheduleSlot slotCopy = new ScheduleSlot();
                slotCopy.slotKey = s.slotKey;
                slotCopy.labelZh = s.labelZh;
                slotCopy.timeHhmm = s.timeHhmm;
                slotCopy.takenCount = 0;
                slotCopy.meds = new ArrayList<>();

                if (s.meds != null) {
                    for (SlotMedItem m : s.meds) {
                        if (m == null) {
                            continue;
                        }
                        SlotMedItem medCopy = new SlotMedItem();
                        medCopy.medId = m.medId;
                        medCopy.prescriptionId = m.prescriptionId;
                        medCopy.hospitalName = m.hospitalName;
                        medCopy.name = m.name;
                        medCopy.nameZh = m.nameZh;
                        medCopy.purposeZh = m.purposeZh;
                        medCopy.nickname = m.nickname;
                        medCopy.displayName = m.displayName;
                        medCopy.dosePerTime = m.dosePerTime;
                        medCopy.unit = m.unit;
                        medCopy.timing = m.timing;
                        medCopy.ingredients = m.ingredients != null
                                ? new ArrayList<>(m.ingredients)
                                : new ArrayList<>();
                        medCopy.appearance = m.appearance;
                        medCopy.visualHint = m.visualHint;
                        medCopy.status = "PENDING";
                        medCopy.verifiedByPillCheck = false;
                        medCopy.recordedAt = null;
                        slotCopy.meds.add(medCopy);
                    }
                }

                slotCopy.totalCount = slotCopy.meds.size();
                totalScheduled += slotCopy.totalCount;
                if (!slotCopy.meds.isEmpty()) {
                    slotCopy.status = "DUE";
                    if (firstNonEmptySlotKey == null && slotCopy.slotKey != null && !slotCopy.slotKey.trim().isEmpty()) {
                        firstNonEmptySlotKey = slotCopy.slotKey;
                    }
                } else {
                    slotCopy.status = "EMPTY";
                }
                copy.slots.add(slotCopy);
            }
        }

        copy.totalScheduled = totalScheduled;
        copy.currentSlotKey = firstNonEmptySlotKey != null ? firstNonEmptySlotKey : "morning";
        return copy;
    }

    public static class ScheduleSlot {
        @SerializedName("slot_key")
        public String slotKey;

        @SerializedName("label_zh")
        public String labelZh;

        @SerializedName("time_hhmm")
        public String timeHhmm;

        @SerializedName("status")
        public String status;

        @SerializedName("total_count")
        public int totalCount;

        @SerializedName("taken_count")
        public int takenCount;

        @SerializedName("meds")
        public List<SlotMedItem> meds = new ArrayList<>();
    }

    public static class SlotMedItem {
        @SerializedName("med_id")
        public long medId;

        @SerializedName("prescription_id")
        public long prescriptionId;

        @SerializedName("hospital_name")
        public String hospitalName;

        @SerializedName("name")
        public String name;

        @SerializedName("name_zh")
        public String nameZh;

        @SerializedName("purpose_zh")
        public String purposeZh;

        @SerializedName("nickname")
        public String nickname;

        @SerializedName("display_name")
        public String displayName;

        @SerializedName("dose_per_time")
        public double dosePerTime;

        @SerializedName("unit")
        public String unit;

        @SerializedName("timing")
        public String timing;

        @SerializedName("ingredients")
        public List<String> ingredients = new ArrayList<>();

        @SerializedName("appearance")
        public AppearanceInfo appearance;

        @SerializedName("visual_hint")
        public String visualHint;

        @SerializedName("status")
        public String status;

        @SerializedName("verified_by_pill_check")
        public boolean verifiedByPillCheck;

        @SerializedName("recorded_at")
        public String recordedAt;

        public String getSafeUnit() {
            if (unit == null || unit.trim().isEmpty() || "null".equalsIgnoreCase(unit.trim())) {
                return "份";
            }
            return unit.trim();
        }

        public String getPrimaryDisplayName() {
            String[] candidates = {nickname, displayName, nameZh, name};
            for (String c : candidates) {
                if (c != null && !c.trim().isEmpty()) {
                    return c.trim();
                }
            }
            return "未命名藥品";
        }

        public String getPurposeTag() {
            return (purposeZh != null && !purposeZh.trim().isEmpty()) ? purposeZh.trim() : "";
        }
    }
}
