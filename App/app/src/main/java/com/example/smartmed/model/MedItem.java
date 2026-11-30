package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * 單一藥品辨識結果（對應 docs/api.md v0.2 meds[]，並預留組員 D 提醒與交互作用欄位）。
 */
public class MedItem {
    @SerializedName("name")
    public String name;

    @SerializedName("dose_per_time")
    public double dosePerTime;

    @SerializedName("unit")
    public String unit;

    @SerializedName("times_per_day")
    public int timesPerDay;

    @SerializedName("days")
    public int days;

    @SerializedName("total")
    public double total;

    @SerializedName("ingredients")
    public List<String> ingredients = new ArrayList<>();

    @SerializedName("match")
    public MatchInfo match;

    // 預留給組員 D（用藥提醒與交互作用）的欄位
    @SerializedName("timing")
    public String timing = "飯後";

    @SerializedName("interaction_warning")
    public String interactionWarning;

    public boolean isLowConfidence() {
        return ingredients == null || ingredients.isEmpty() || match == null || match.confidence < 0.8;
    }

    public void recalculateTotal() {
        this.total = Math.round(dosePerTime * timesPerDay * days * 10.0) / 10.0;
    }

    public String getSafeUnit() {
        if (unit == null || unit.trim().isEmpty() || "null".equalsIgnoreCase(unit.trim())) {
            return "份";
        }
        return unit.trim();
    }

    public String getSafeTiming() {
        if (timing == null || timing.trim().isEmpty()) {
            return "飯後";
        }
        return timing.trim();
    }

    public String getIngredientsText() {
        if (ingredients == null || ingredients.isEmpty()) {
            return "尚未比對到成分";
        }
        return String.join("、", ingredients);
    }

    public static String formatNumber(double value) {
        if (Math.abs(value - Math.rint(value)) < 1e-6) {
            return String.valueOf((long) Math.rint(value));
        }
        return String.format(Locale.US, "%.2f", value).replaceAll("0+$", "").replaceAll("\\.$", "");
    }
}
