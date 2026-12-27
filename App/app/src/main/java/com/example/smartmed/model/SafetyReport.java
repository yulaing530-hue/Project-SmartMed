package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

import java.util.ArrayList;
import java.util.List;

/**
 * 四層用藥安全評估報告。
 */
public class SafetyReport {
    @SerializedName("overall_level")
    public String overallLevel;

    @SerializedName("counts")
    public SafetyCounts counts;

    @SerializedName("total_acb_score")
    public int totalAcbScore;

    @SerializedName("has_fall_risk")
    public boolean hasFallRisk;

    @SerializedName("elder_mode_active")
    public boolean elderModeActive;

    @SerializedName("alerts")
    public List<SafetyAlert> alerts = new ArrayList<>();

    @SerializedName("split_pack_notes")
    public List<SplitPackNote> splitPackNotes = new ArrayList<>();

    @SerializedName("tts_summary_zh")
    public String ttsSummaryZh;

    @SerializedName("disclaimer_zh")
    public String disclaimerZh;

    public static class SafetyCounts {
        @SerializedName("critical")
        public int critical;

        @SerializedName("high")
        public int high;

        @SerializedName("moderate")
        public int moderate;
    }
}
