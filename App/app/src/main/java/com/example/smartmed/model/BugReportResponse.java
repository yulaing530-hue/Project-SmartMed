package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

/**
 * 測試錯誤回報回應。
 */
public class BugReportResponse {

    @SerializedName("ok")
    public boolean ok;

    @SerializedName("report_id")
    public long reportId;

    @SerializedName("created_at")
    public String createdAt = "";

    @SerializedName("message_zh")
    public String messageZh = "";
}
