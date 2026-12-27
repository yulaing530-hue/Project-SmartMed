package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

/**
 * 藥品成分比對的可信度資訊。
 */
public class MatchInfo {
    @SerializedName("how")
    public String how;

    @SerializedName("licenses")
    public int licenses;

    @SerializedName("confidence")
    public double confidence;
}
