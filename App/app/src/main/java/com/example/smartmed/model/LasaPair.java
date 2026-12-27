package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

/**
 * 外觀相似藥物提醒配對。
 */
public class LasaPair {
    @SerializedName("med_a")
    public String medA;

    @SerializedName("med_b")
    public String medB;

    @SerializedName("shared_desc")
    public String sharedDesc;

    @SerializedName("distance")
    public double distance;

    @SerializedName("warning_zh")
    public String warningZh;
}
