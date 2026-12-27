package com.example.smartmed;

import com.example.smartmed.util.DisplayTextSanitizer;

import org.junit.Test;

import java.nio.charset.StandardCharsets;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;

public class DisplayTextSanitizerTest {

    @Test
    public void sanitize_replacesClinicalAndEngineeringTerms() {
        assertEquals("", DisplayTextSanitizer.sanitize(null));

        String acbParen = DisplayTextSanitizer.sanitize("此藥含抗膽鹼風險 (ACB=1)");
        assertFalse(acbParen.contains("ACB"));
        assertTrueContains(acbParen, "抗膽鹼負荷");

        String acbDrug = DisplayTextSanitizer.sanitize("高齡應避開強效 ACB 藥，ACB 總分過高");
        assertFalse(acbDrug.contains("ACB"));
        assertTrueContains(acbDrug, "抗膽鹼總分");

        String nsaid = DisplayTextSanitizer.sanitize("請避免併服 NSAID 與其他 NSAIDs，或 非類固醇消炎止痛藥（NSAIDs）");
        assertFalse(nsaid.contains("NSAID"));
        assertTrueContains(nsaid, "非類固醇消炎止痛藥");

        String bzd = DisplayTextSanitizer.sanitize("苯二氮平類（BZD）與 BZD 或 Z-drug 類安眠藥");
        assertFalse(bzd.contains("BZD"));
        assertFalse(bzd.toLowerCase().contains("z-drug"));
        assertTrueContains(bzd, "苯二氮平類");
        assertTrueContains(bzd, "非苯二氮平類");

        String lasa = DisplayTextSanitizer.sanitize("外觀雙胞胎 (LASA) 提醒：這組 LASA 容易拿錯");
        assertFalse(lasa.contains("LASA"));
        assertTrueContains(lasa, "外觀雙胞胎");
        assertTrueContains(lasa, "外觀相似藥物");

        String ddinter = DisplayTextSanitizer.sanitize("資料來源：DDInter 2.0 與 國際藥物交互作用資料庫 DDInter 2.0");
        assertFalse(ddinter.contains("DDInter"));
        assertTrueContains(ddinter, "藥物交互作用資料庫");
    }

    @Test
    public void sanitize_stripsVisionModelNamesHeadersAndRawStatuses() {
        String eng = DisplayTextSanitizer.sanitize(
                "偵測模型 YOLO11s 與 DINOv2 ONNX Conformal ArUco SSE OCR Watershed CIELAB SQLite"
        );
        String lower = eng.toLowerCase();
        assertFalse(lower.contains("yolo"));
        assertFalse(lower.contains("dinov2"));
        assertFalse(lower.contains("onnx"));
        assertFalse(lower.contains("conformal"));
        assertFalse(lower.contains("aruco"));
        assertFalse(lower.contains("sse"));
        assertFalse(lower.contains("ocr"));
        assertFalse(lower.contains("watershed"));
        assertFalse(lower.contains("cielab"));
        assertFalse(lower.contains("sqlite"));

        String headers = DisplayTextSanitizer.sanitize("請提供 X-Device-Id 與 X-Device-Secret，並檢查 overall_level");
        assertFalse(headers.contains("X-Device-Id"));
        assertFalse(headers.contains("X-Device-Secret"));
        assertFalse(headers.contains("overall_level"));
        assertTrueContains(headers, "裝置識別資訊");
        assertTrueContains(headers, "整體安全等級");

        String levels = DisplayTextSanitizer.sanitize(
                "安全等級：CRITICAL / 安全等級：HIGH / 安全等級：MODERATE / 安全等級：CLEAR；另有 CRITICAL HIGH MODERATE CLEAR"
        );
        assertFalse(levels.contains("CRITICAL"));
        assertFalse(levels.contains("HIGH"));
        assertFalse(levels.contains("MODERATE"));
        assertFalse(levels.contains("CLEAR"));
        assertTrueContains(levels, "危急");
        assertTrueContains(levels, "高風險");
        assertTrueContains(levels, "注意");
        assertTrueContains(levels, "正常");
    }

    @Test
    public void formatAllergyLayerSeverityAndConformal_returnExpectedChinese() {
        assertEquals("盤尼西林", DisplayTextSanitizer.formatAllergyZh("PENICILLIN"));
        assertEquals("盤尼西林", DisplayTextSanitizer.formatAllergyZh("penicillin"));
        assertEquals("消炎止痛藥", DisplayTextSanitizer.formatAllergyZh("NSAID"));
        assertEquals("阿斯匹靈", DisplayTextSanitizer.formatAllergyZh("ASPIRIN"));
        assertEquals("磺胺類", DisplayTextSanitizer.formatAllergyZh("SULFA"));
        assertEquals("頭孢菌素類", DisplayTextSanitizer.formatAllergyZh("CEPHALOSPORIN"));
        assertEquals("花生", DisplayTextSanitizer.formatAllergyZh("花生"));
        assertEquals("", DisplayTextSanitizer.formatAllergyZh("  "));

        assertEquals("個人過敏阻擋", DisplayTextSanitizer.formatLayerZh("L4_ALLERGY"));
        assertEquals("跨院重複用藥", DisplayTextSanitizer.formatLayerZh("L1_DUPLICATE"));
        assertEquals("同類藥品重複", DisplayTextSanitizer.formatLayerZh("L1_CLASS_DUP"));
        assertEquals("每日劑量提醒", DisplayTextSanitizer.formatLayerZh("L1_MAX_DOSE"));
        assertEquals("藥物交互作用", DisplayTextSanitizer.formatLayerZh("L2_DDI"));
        assertEquals("高齡慎用提醒", DisplayTextSanitizer.formatLayerZh("L3_BEERS"));
        assertEquals("嗜睡與跌倒風險", DisplayTextSanitizer.formatLayerZh("L3_ACB"));
        assertEquals("", DisplayTextSanitizer.formatLayerZh(null));

        assertEquals("危急", DisplayTextSanitizer.formatSeverityZh("CRITICAL"));
        assertEquals("高風險", DisplayTextSanitizer.formatSeverityZh("high"));
        assertEquals("注意", DisplayTextSanitizer.formatSeverityZh("MODERATE"));
        assertEquals("正常", DisplayTextSanitizer.formatSeverityZh("CLEAR"));
        assertEquals("正常", DisplayTextSanitizer.formatSeverityZh("SAFE"));
        assertEquals("注意", DisplayTextSanitizer.formatSeverityZh(null));

        assertEquals("已確認", DisplayTextSanitizer.formatConformalLevelZh("GREEN"));
        assertEquals("請對照刻字", DisplayTextSanitizer.formatConformalLevelZh("YELLOW"));
        assertEquals("未在藥箱中", DisplayTextSanitizer.formatConformalLevelZh("RED"));
        assertEquals("未在藥箱中", DisplayTextSanitizer.formatConformalLevelZh(null));
    }

    @Test
    public void formatVerdictZh_coversAllSixVerdictsAndFallback() {
        assertEquals("核對符合", DisplayTextSanitizer.formatVerdictZh("MATCH"));
        assertEquals("顆數不符", DisplayTextSanitizer.formatVerdictZh("COUNT_MISMATCH"));
        assertEquals("請翻面再拍一次", DisplayTextSanitizer.formatVerdictZh("LOOKALIKE_FLIP_TO_VERIFY"));
        assertEquals("外觀相似請核對刻字", DisplayTextSanitizer.formatVerdictZh("LOOKALIKE_CONFIRM_IMPRINT"));
        assertEquals("影像不夠清楚，請重拍", DisplayTextSanitizer.formatVerdictZh("LOW_CONFIDENCE_RETRY"));
        assertEquals("此時段尚未排藥", DisplayTextSanitizer.formatVerdictZh("NO_ACTIVE_SLOT"));
        assertEquals("請重新核對", DisplayTextSanitizer.formatVerdictZh(null));
        assertEquals("請重新核對", DisplayTextSanitizer.formatVerdictZh("OTHER"));
    }

    @Test
    public void stripDataUriPrefixAndDecodeBase64Image_handleValidAndMalformedInputsSafely() {
        assertEquals("", DisplayTextSanitizer.stripDataUriPrefix(null));
        assertEquals("", DisplayTextSanitizer.stripDataUriPrefix("   "));
        assertEquals("SGVsbG8=", DisplayTextSanitizer.stripDataUriPrefix("data:image/jpeg;base64,SGVsbG8="));
        assertEquals("SGVsbG8=", DisplayTextSanitizer.stripDataUriPrefix("DATA:IMAGE/PNG;base64, SGVsbG8= "));
        assertEquals("", DisplayTextSanitizer.stripDataUriPrefix("data:image/jpeg;base64"));
        assertEquals("SGVsbG8=", DisplayTextSanitizer.stripDataUriPrefix("SGVsbG8="));

        byte[] rawDecoded = DisplayTextSanitizer.decodeBase64Image("SGVsbG8sIFNtYXJ0TWVkIQ==");
        assertNotNull(rawDecoded);
        assertArrayEquals("Hello, SmartMed!".getBytes(StandardCharsets.UTF_8), rawDecoded);

        byte[] uriDecoded = DisplayTextSanitizer.decodeBase64Image("data:image/jpeg;base64,U21hcnRNZWQK");
        assertNotNull(uriDecoded);
        assertArrayEquals("SmartMed\n".getBytes(StandardCharsets.UTF_8), uriDecoded);

        byte[] whitespaceDecoded = DisplayTextSanitizer.decodeBase64Image("data:image/png;base64,U21h\ncnRN\nZWQ=");
        assertNotNull(whitespaceDecoded);
        assertArrayEquals("SmartMed".getBytes(StandardCharsets.UTF_8), whitespaceDecoded);

        assertNull(DisplayTextSanitizer.decodeBase64Image(null));
        assertNull(DisplayTextSanitizer.decodeBase64Image(""));
        assertNull(DisplayTextSanitizer.decodeBase64Image("   "));
        assertNull(DisplayTextSanitizer.decodeBase64Image("data:image/jpeg;base64,"));
        assertNull(DisplayTextSanitizer.decodeBase64Image("data:image/jpeg;base64"));
        assertNull(DisplayTextSanitizer.decodeBase64Image("data:image/jpeg;base64,!!!not-valid-base64!!!"));
        assertNull(DisplayTextSanitizer.decodeBase64Image("@@@@"));
    }

    private static void assertTrueContains(String actual, String expectedSubstr) {
        if (actual == null || !actual.contains(expectedSubstr)) {
            throw new AssertionError("Expected [" + actual + "] to contain [" + expectedSubstr + "]");
        }
    }
}
