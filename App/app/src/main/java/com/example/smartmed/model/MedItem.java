package com.example.smartmed.model;

import com.example.smartmed.util.TimingMapper;
import com.google.gson.annotations.SerializedName;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * 單一藥品資料模型（相容既有欄位與雲端第二版完整欄位）。
 */
public class MedItem {
    @SerializedName("id")
    public Long id;

    @SerializedName("prescription_id")
    public Long prescriptionId;

    @SerializedName("hospital_name")
    public String hospitalName;

    @SerializedName("clinic_nhi_id")
    public String clinicNhiId;

    @SerializedName("visit_date")
    public String visitDate;

    @SerializedName("name")
    public String name;

    @SerializedName("name_zh")
    public String nameZh;

    @SerializedName("purpose_zh")
    public String purposeZh;

    @SerializedName("nickname")
    public String nickname;

    @SerializedName("display_name")
    public String displayName;

    @SerializedName("nhi_code")
    public String nhiCode;

    @SerializedName("license_no")
    public String licenseNo;

    @SerializedName("dosage_form")
    public String dosageForm;

    @SerializedName("strength_mg")
    public Double strengthMg;

    @SerializedName("visual_hint")
    public String visualHint;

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

    @SerializedName("timing")
    public String timing = TimingMapper.API_PC;

    @SerializedName("is_prn")
    public boolean isPrn;

    @SerializedName("start_date")
    public String startDate;

    @SerializedName("end_date")
    public String endDate;

    @SerializedName("needs_review")
    public boolean needsReview;

    @SerializedName("is_split_pack_candidate")
    public boolean isSplitPackCandidate;

    @SerializedName("appearance")
    public AppearanceInfo appearance;

    @SerializedName("interaction_warning")
    public String interactionWarning;

    public boolean isLowConfidence() {
        return ingredients == null || ingredients.isEmpty() || match == null || match.confidence < 0.8;
    }

    public boolean isPrnEffective() {
        return TimingMapper.isPrn(timing, isPrn, timesPerDay);
    }

    public void recalculateTotal() {
        if (isPrnEffective()) {
            if (this.total <= 0) {
                double baseDose = dosePerTime > 0 ? dosePerTime : 1.0;
                int safeDays = days > 0 ? days : 1;
                this.total = Math.round(Math.max(1.0, baseDose * safeDays) * 10.0) / 10.0;
            }
            return;
        }
        this.total = Math.round(dosePerTime * timesPerDay * days * 10.0) / 10.0;
    }

    public String getSafeUnit() {
        if (unit == null || unit.trim().isEmpty() || "null".equalsIgnoreCase(unit.trim())) {
            return "份";
        }
        return unit.trim();
    }

    public String getSafeTiming() {
        return TimingMapper.toDisplayTiming(timing, isPrn);
    }

    public String getApiTiming() {
        return isPrn ? TimingMapper.API_PRN : TimingMapper.toApiTiming(timing);
    }

    public String getIngredientsText() {
        if (ingredients == null || ingredients.isEmpty()) {
            return "尚未比對到成分";
        }
        return String.join("、", ingredients);
    }

    public String getPrimaryDisplayName() {
        String[] candidates = {nickname, displayName, nameZh, name};
        for (String c : candidates) {
            if (c != null && !c.trim().isEmpty()) {
                return c.trim();
            }
        }
        return "未命名藥品";
    }

    public String getPurposeTag() {
        return (purposeZh != null && !purposeZh.trim().isEmpty()) ? purposeZh.trim() : "";
    }

    public boolean hasDistinctOriginalName() {
        if (name == null || name.trim().isEmpty()) {
            return false;
        }
        return !name.trim().equals(getPrimaryDisplayName());
    }

    public static String formatNumber(double value) {
        if (Math.abs(value - Math.rint(value)) < 1e-6) {
            return String.valueOf((long) Math.rint(value));
        }
        return String.format(Locale.US, "%.2f", value).replaceAll("0+$", "").replaceAll("\\.$", "");
    }
}
