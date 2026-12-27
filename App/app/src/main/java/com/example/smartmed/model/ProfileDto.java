package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

import java.util.ArrayList;
import java.util.List;

/**
 * 長輩基本資料與家屬、藥師聯絡資料（對應七欄位資料契約）。
 */
public class ProfileDto {
    @SerializedName("device_id")
    public String deviceId;

    @SerializedName("elder_name")
    public String elderName = "";

    @SerializedName("age")
    public Integer age;

    @SerializedName("gender")
    public String gender = "";

    @SerializedName("allergies")
    public List<String> allergies = new ArrayList<>();

    @SerializedName("caregiver_name")
    public String caregiverName = "";

    @SerializedName("caregiver_phone")
    public String caregiverPhone = "";

    @SerializedName("pharmacist_phone")
    public String pharmacistPhone = "";

    @SerializedName("updated_at")
    public String updatedAt;
}
