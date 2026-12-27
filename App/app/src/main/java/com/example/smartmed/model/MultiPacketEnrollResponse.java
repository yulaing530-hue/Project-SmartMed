package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

import java.util.ArrayList;
import java.util.List;

/**
 * 多包藥袋自動外觀建檔回應（對應 POST /api/v2/pills/multi-packet-enroll）。
 */
public class MultiPacketEnrollResponse {

    @SerializedName("summary_zh")
    public String summaryZh;

    @SerializedName("saved_count")
    public int savedCount;

    @SerializedName("assignments")
    public List<Assignment> assignments = new ArrayList<>();

    @SerializedName("unmatched_clusters")
    public List<UnmatchedCluster> unmatchedClusters = new ArrayList<>();

    public static class Assignment {
        @SerializedName("cluster_id")
        public int clusterId;

        @SerializedName("med_id")
        public Long medId;

        @SerializedName("med_name")
        public String medName;

        @SerializedName("confidence_level")
        public String confidenceLevel;

        @SerializedName("fingerprint")
        public Fingerprint fingerprint;
    }

    public static class Fingerprint {
        @SerializedName("color_zh")
        public String colorZh;

        @SerializedName("shape_zh")
        public String shapeZh;

        @SerializedName("measured_mm")
        public Double measuredMm;

        @SerializedName("thumbnail_base64")
        public String thumbnailBase64;
    }

    public static class UnmatchedCluster {
        @SerializedName("cluster_id")
        public int clusterId;

        @SerializedName("color_zh")
        public String colorZh;

        @SerializedName("shape_zh")
        public String shapeZh;
    }
}
