package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

import java.util.ArrayList;
import java.util.List;

/**
 * 雲端 /history 回傳的藥單紀錄（對應 docs/api.md v0.2）。
 */
public class PrescriptionRecord {
    @SerializedName("id")
    public long id;

    @SerializedName("created_at")
    public String createdAt;

    @SerializedName("meds")
    public List<MedItem> meds = new ArrayList<>();

    public List<DuplicateAlert> duplicates = new ArrayList<>();
    public String notice;
}
