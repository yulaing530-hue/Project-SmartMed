package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

import java.util.ArrayList;
import java.util.List;

/**
 * 藥單辨識結果完整回傳結構。
 */
public class ScanResponse {
    @SerializedName("filename")
    public String filename;

    @SerializedName("hospital_name")
    public String hospitalName;

    @SerializedName("clinic_nhi_id")
    public String clinicNhiId;

    @SerializedName("visit_date")
    public String visitDate;

    @SerializedName("skew_angle_deg")
    public double skewAngleDeg;

    @SerializedName("meds")
    public List<MedItem> meds = new ArrayList<>();

    @SerializedName("duplicates")
    public List<DuplicateAlert> duplicates = new ArrayList<>();

    @SerializedName("warning")
    public String warning;

    @SerializedName("safety_report")
    public SafetyReport safetyReport;

    @SerializedName("lasa_pairs")
    public List<LasaPair> lasaPairs = new ArrayList<>();

    @SerializedName("notice")
    public String notice;

    @SerializedName("names_found")
    public List<String> namesFound = new ArrayList<>();
}
