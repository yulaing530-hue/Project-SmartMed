package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

import java.util.ArrayList;
import java.util.List;

/**
 * 同張藥單內的重複成分警示（對應 docs/api.md v0.2 duplicates[]）。
 */
public class DuplicateAlert {
    @SerializedName("ingredient")
    public String ingredient;

    @SerializedName("meds")
    public List<String> meds = new ArrayList<>();
}
