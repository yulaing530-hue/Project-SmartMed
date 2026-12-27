package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

import java.util.ArrayList;
import java.util.List;

/**
 * 台灣診所拆包服藥說明項目。
 */
public class SplitPackNote {
    @SerializedName("ingredient")
    public String ingredient;

    @SerializedName("meds")
    public List<String> meds = new ArrayList<>();

    @SerializedName("note_zh")
    public String noteZh;
}
