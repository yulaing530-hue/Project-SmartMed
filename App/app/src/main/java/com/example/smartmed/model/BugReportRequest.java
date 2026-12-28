package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

/**
 * 測試錯誤與閃退回報請求。
 */
public class BugReportRequest {

    @SerializedName("reporter_name")
    public String reporterName = "";

    @SerializedName("category")
    public String category = "other";

    @SerializedName("screen_name")
    public String screenName = "";

    @SerializedName("description")
    public String description = "";

    @SerializedName("app_version")
    public String appVersion = "";

    @SerializedName("device_model")
    public String deviceModel = "";

    @SerializedName("android_sdk")
    public String androidSdk = "";

    @SerializedName("server_url")
    public String serverUrl = "";

    @SerializedName("log_excerpt")
    public String logExcerpt = "";
}
