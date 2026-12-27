package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

import java.util.ArrayList;
import java.util.List;

/**
 * 藥品外觀描述資訊。
 */
public class AppearanceInfo {
    @SerializedName("color")
    public String color;

    @SerializedName("color_zh")
    public String colorZh;

    @SerializedName("shape")
    public String shape;

    @SerializedName("shape_zh")
    public String shapeZh;

    @SerializedName("size_text")
    public String sizeText;

    @SerializedName("imprint_1")
    public String imprint1;

    @SerializedName("imprint_2")
    public String imprint2;

    @SerializedName("image_url")
    public String imageUrl;

    @SerializedName("image_urls")
    public List<String> imageUrls = new ArrayList<>();
}
