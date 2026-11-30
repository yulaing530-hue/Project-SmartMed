package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

import java.util.ArrayList;
import java.util.List;

/**
 * POST /upload 完整回傳結構（對應 docs/api.md v0.2）。
 */
public class ScanResponse {
    @SerializedName("filename")
    public String filename;

    @SerializedName("meds")
    public List<MedItem> meds = new ArrayList<>();

    @SerializedName("duplicates")
    public List<DuplicateAlert> duplicates = new ArrayList<>();

    @SerializedName("warning")
    public String warning;

    @SerializedName("notice")
    public String notice;

    @SerializedName("names_found")
    public List<String> namesFound = new ArrayList<>();
}
