package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

/**
 * 雲端服務健康檢查回應資料。
 */
public class HealthStatus {
    @SerializedName("status")
    public String status;

    @SerializedName("version")
    public String version;

    @SerializedName("timezone")
    public String timezone;

    @SerializedName("server_time")
    public String serverTime;

    @SerializedName("kb_drugs_count")
    public int kbDrugsCount;

    @SerializedName("kb_integrity_ok")
    public boolean kbIntegrityOk;
}
