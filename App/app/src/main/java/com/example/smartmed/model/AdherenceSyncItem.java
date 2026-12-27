package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

/**
 * 離線服藥紀錄同步項目（需明確對應藥品識別編號）。
 */
public class AdherenceSyncItem {
    @SerializedName("prescription_med_id")
    public long prescriptionMedId;

    @SerializedName("scheduled_date")
    public String scheduledDate;

    @SerializedName("slot_key")
    public String slotKey;

    @SerializedName("status")
    public String status;

    @SerializedName("verified_by_pill_check")
    public boolean verifiedByPillCheck;

    @SerializedName("recorded_at")
    public String recordedAt;

    public AdherenceSyncItem() {
    }

    public AdherenceSyncItem(long prescriptionMedId, String scheduledDate, String slotKey,
                             String status, boolean verifiedByPillCheck, String recordedAt) {
        this.prescriptionMedId = prescriptionMedId;
        this.scheduledDate = scheduledDate;
        this.slotKey = slotKey;
        this.status = status;
        this.verifiedByPillCheck = verifiedByPillCheck;
        this.recordedAt = recordedAt;
    }

    public static AdherenceSyncItem fromSlotMed(TodaySchedule.SlotMedItem slotMed,
                                              String scheduledDate,
                                              String slotKey,
                                              String status,
                                              boolean verifiedByPillCheck,
                                              String recordedAt) {
        long medId = slotMed != null ? slotMed.medId : 0L;
        return new AdherenceSyncItem(medId, scheduledDate, slotKey, status, verifiedByPillCheck, recordedAt);
    }
}
