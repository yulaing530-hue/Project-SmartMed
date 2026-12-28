package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

/**
 * 載入測試帳號情境回應。
 */
public class LoadPersonaResponse {

    @SerializedName("ok")
    public boolean ok;

    @SerializedName("persona")
    public String persona = "";

    @SerializedName("message_zh")
    public String messageZh = "";

    @SerializedName("profile")
    public ProfileDto profile;

    @SerializedName("today_schedule")
    public TodaySchedule todaySchedule;

    @SerializedName("safety_report")
    public SafetyReport safetyReport;
}
