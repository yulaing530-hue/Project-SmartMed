package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

/**
 * 標記單一時段服藥狀態請求資料。
 */
public class AdherenceSlotRequest {
    @SerializedName("slot_key")
    public String slotKey;

    @SerializedName("scheduled_date")
    public String scheduledDate;

    @SerializedName("status")
    public String status = "TAKEN";

    @SerializedName("med_id")
    public Long medId;

    @SerializedName("verified_by_pill_check")
    public boolean verifiedByPillCheck;
}
