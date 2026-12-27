package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

import java.util.ArrayList;
import java.util.List;

/**
 * 四層用藥安全警示單筆項目。
 */
public class SafetyAlert {
    @SerializedName("id")
    public String id;

    @SerializedName("layer")
    public String layer;

    @SerializedName("severity")
    public String severity;

    @SerializedName("title_zh")
    public String titleZh;

    @SerializedName("detail_zh")
    public String detailZh;

    @SerializedName("action_zh")
    public String actionZh;

    @SerializedName("pharmacist_script_zh")
    public String pharmacistScriptZh;

    @SerializedName("fall_risk")
    public boolean fallRisk;

    @SerializedName("anticholinergic")
    public boolean anticholinergic;

    @SerializedName("involved_meds")
    public List<InvolvedMed> involvedMeds = new ArrayList<>();

    @SerializedName("ingredients")
    public List<String> ingredients = new ArrayList<>();
}
