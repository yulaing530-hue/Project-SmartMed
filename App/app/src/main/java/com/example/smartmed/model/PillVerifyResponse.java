package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

import java.util.ArrayList;
import java.util.List;

/**
 * 拍藥丸核對回應資料模型。
 */
public class PillVerifyResponse {
    @SerializedName("verdict")
    public String verdict;

    @SerializedName("slot_key")
    public String slotKey;

    @SerializedName("expected_count")
    public int expectedCount;

    @SerializedName("expected_whole_count")
    public int expectedWholeCount;

    @SerializedName("expected_half_count")
    public int expectedHalfCount;

    @SerializedName("detected_count")
    public int detectedCount;

    @SerializedName("detected_whole_count")
    public int detectedWholeCount;

    @SerializedName("detected_half_count")
    public int detectedHalfCount;

    @SerializedName("has_split_tablet")
    public boolean hasSplitTablet;

    @SerializedName("summary_zh")
    public String summaryZh;

    @SerializedName("tts_script")
    public String ttsScript;

    @SerializedName("annotated_preview_base64")
    public String annotatedPreviewBase64;

    @SerializedName("expected_pills")
    public List<ExpectedPill> expectedPills = new ArrayList<>();

    @SerializedName("detected_pills")
    public List<DetectedPill> detectedPills = new ArrayList<>();

    @SerializedName("missing_pills")
    public List<MissingPill> missingPills = new ArrayList<>();

    @SerializedName("lasa_pairs")
    public List<LasaPair> lasaPairs = new ArrayList<>();

    public static class ExpectedPill {
        @SerializedName("med_id")
        public long medId;

        @SerializedName("name")
        public String name;

        @SerializedName("dose_text")
        public String doseText;

        @SerializedName("expected_pieces")
        public int expectedPieces;

        @SerializedName("is_split")
        public boolean isSplit;

        @SerializedName("color_zh")
        public String colorZh;

        @SerializedName("shape_zh")
        public String shapeZh;

        @SerializedName("imprint")
        public String imprint;

        @SerializedName("has_personal_ref")
        public boolean hasPersonalRef;
    }

    public static class DetectedPill {
        @SerializedName("index")
        public int index;

        @SerializedName("crop_base64")
        public String cropBase64;

        @SerializedName("matched_label")
        public String matchedLabel;

        @SerializedName("in_current_slot")
        public boolean inCurrentSlot;

        @SerializedName("slot_note_zh")
        public String slotNoteZh;

        @SerializedName("color_zh")
        public String colorZh;

        @SerializedName("shape_zh")
        public String shapeZh;

        @SerializedName("is_half_candidate")
        public boolean isHalfCandidate;

        @SerializedName("measured_mm")
        public Double measuredMm;

        @SerializedName("imprint_detected")
        public String imprintDetected;

        @SerializedName("match_reason")
        public String matchReason;

        @SerializedName("conformal_level")
        public String conformalLevel;

        @SerializedName("flip_to_verify")
        public boolean flipToVerify;

        @SerializedName("ref_image_url")
        public String refImageUrl;
    }

    public static class MissingPill {
        @SerializedName("med_id")
        public long medId;

        @SerializedName("name")
        public String name;

        @SerializedName("missing_count")
        public int missingCount;

        @SerializedName("missing_whole")
        public int missingWhole;

        @SerializedName("missing_half")
        public int missingHalf;

        @SerializedName("color_zh")
        public String colorZh;

        @SerializedName("shape_zh")
        public String shapeZh;

        @SerializedName("imprint")
        public String imprint;
    }
}
