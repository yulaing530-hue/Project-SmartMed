package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

import java.util.ArrayList;
import java.util.List;

/**
 * 雲端儲存的處方藥單紀錄。
 */
public class PrescriptionRecord {
    @SerializedName("id")
    public long id;

    @SerializedName("hospital_name")
    public String hospitalName;

    @SerializedName("clinic_nhi_id")
    public String clinicNhiId;

    @SerializedName("department")
    public String department;

    @SerializedName("visit_date")
    public String visitDate;

    @SerializedName("start_date")
    public String startDate;

    @SerializedName("deleted_at")
    public String deletedAt;

    @SerializedName("created_at")
    public String createdAt;

    @SerializedName("meds")
    public List<MedItem> meds = new ArrayList<>();

    @SerializedName("duplicates")
    public List<DuplicateAlert> duplicates = new ArrayList<>();

    @SerializedName("notice")
    public String notice;
}
