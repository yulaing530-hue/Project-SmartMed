package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

/**
 * 安全警示涉及的藥品項目。
 */
public class InvolvedMed {
    @SerializedName("prescription_id")
    public Long prescriptionId;

    @SerializedName("hospital_name")
    public String hospitalName;

    @SerializedName("med_name")
    public String medName;

    @SerializedName("visit_date")
    public String visitDate;

    @SerializedName("is_draft")
    public boolean isDraft;
}
