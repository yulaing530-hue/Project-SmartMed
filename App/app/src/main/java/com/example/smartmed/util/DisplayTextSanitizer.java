package com.example.smartmed.util;

import java.util.Collections;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Pattern;

/**
 * 終端使用者顯示文字淨化與 Base64 Data URI 解碼工具。
 * 集中所有臨床縮寫與工程詞彙轉換規則，確保長輩介面僅呈現平白台灣繁體中文。
 */
public final class DisplayTextSanitizer {

    private static final Map<String, String> ALLERGY_LABEL_ZH;
    private static final Map<String, String> LAYER_LABEL_ZH;
    private static final Map<String, String> SEVERITY_LABEL_ZH;
    private static final Map<String, String> VERDICT_LABEL_ZH;
    private static final Map<String, String> CONFORMAL_LABEL_ZH;

    private static final Pattern P_LEVEL_CRIT = Pattern.compile("安全等級[：:]\\s*CRITICAL", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_LEVEL_HIGH = Pattern.compile("安全等級[：:]\\s*HIGH", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_LEVEL_MOD = Pattern.compile("安全等級[：:]\\s*MODERATE", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_LEVEL_CLEAR = Pattern.compile("安全等級[：:]\\s*(?:CLEAR|SAFE)", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_MODERATE_PAREN = Pattern.compile("Moderate\\s*[（(]\\s*中度\\s*[）)]", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_MAJOR_PAREN = Pattern.compile("Major\\s*[（(]\\s*(?:嚴重|重度)\\s*[）)]", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_MINOR_PAREN = Pattern.compile("Minor\\s*[（(]\\s*輕度\\s*[）)]", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_DDINTER_FULL = Pattern.compile("國際藥物交互作用資料庫\\s*DDInter(?:\\s*2\\.0)?", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_DDINTER = Pattern.compile("\\bDDInter(?:\\s*2\\.0)?\\b", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_NSAID_PAREN = Pattern.compile("非類固醇消炎止痛藥\\s*[（(]\\s*NSAIDs?\\s*[）)]", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_BZD_PAREN = Pattern.compile("苯二氮平類\\s*[（(]\\s*BZD\\s*[）)]", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_LASA_PAREN = Pattern.compile("外觀雙胞胎\\s*[（(]\\s*LASA\\s*[）)]", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_LASA_RAW_PAREN = Pattern.compile("\\(\\s*LASA\\s*\\)", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_LASA_WORD = Pattern.compile("\\bLASA\\b", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_Z_DRUG = Pattern.compile("\\bZ-drug\\s*", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_ACB_TOTAL = Pattern.compile("\\bACB\\s*總分", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_ACB_WORD = Pattern.compile("\\bACB\\b", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_NSAID_WORD = Pattern.compile("\\bNSAIDs?\\b", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_BZD_WORD = Pattern.compile("\\bBZD\\b", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_PENICILLIN = Pattern.compile("\\bPENICILLIN\\b");
    private static final Pattern P_CEPH = Pattern.compile("\\bCEPHALOSPORIN\\b");
    private static final Pattern P_SULFA = Pattern.compile("\\bSULFA\\b");
    private static final Pattern P_ASPIRIN = Pattern.compile("\\bASPIRIN\\b");
    private static final Pattern P_CRITICAL = Pattern.compile("\\bCRITICAL\\b");
    private static final Pattern P_HIGH = Pattern.compile("\\bHIGH\\b");
    private static final Pattern P_MODERATE = Pattern.compile("\\bMODERATE\\b");
    private static final Pattern P_CLEAR = Pattern.compile("\\b(?:CLEAR|SAFE)\\b");
    private static final Pattern P_TAKEN = Pattern.compile("\\bTAKEN\\b");
    private static final Pattern P_SKIPPED = Pattern.compile("\\bSKIPPED\\b");
    private static final Pattern P_DEMO_ZH = Pattern.compile("啟動\\s*Demo\\s*戰情室", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_DEMO_WORD = Pattern.compile("\\bDemo\\b", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_DEVICE_HEADER = Pattern.compile("X-Device-(?:Id|Secret)", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_LAYER_CODE = Pattern.compile("\\bL[1-4]_[A-Z_]+\\b");
    private static final Pattern P_OVERALL_LEVEL = Pattern.compile("\\boverall_level\\b", Pattern.CASE_INSENSITIVE);
    private static final Pattern P_ENG_TERMS = Pattern.compile(
            "\\b(?:YOLO\\w*|DINOv2|ONNX|Conformal|ArUco|SSE|OCR|Watershed|CIELAB|SQLite)\\b",
            Pattern.CASE_INSENSITIVE
    );
    private static final Pattern P_MULTI_SPACE = Pattern.compile(" {2,}");

    private static final int[] B64_INV = new int[256];

    static {
        Map<String, String> allergy = new HashMap<>();
        allergy.put("PENICILLIN", "盤尼西林");
        allergy.put("NSAID", "消炎止痛藥");
        allergy.put("ASPIRIN", "阿斯匹靈");
        allergy.put("SULFA", "磺胺類");
        allergy.put("CEPHALOSPORIN", "頭孢菌素類");
        allergy.put("AMOXICILLIN", "安莫西林（盤尼西林類）");
        allergy.put("DICLOFENAC", "雙氯芬酸（消炎止痛藥）");
        allergy.put("IBUPROFEN", "布洛芬（消炎止痛藥）");
        allergy.put("NAPROXEN", "那普洛仙（消炎止痛藥）");
        allergy.put("PARACETAMOL", "乙醯胺酚");
        ALLERGY_LABEL_ZH = Collections.unmodifiableMap(allergy);

        Map<String, String> layer = new HashMap<>();
        layer.put("L4_ALLERGY", "個人過敏阻擋");
        layer.put("L1_DUPLICATE", "跨院重複用藥");
        layer.put("L1_DOSE", "每日劑量提醒");
        layer.put("L1_MAX_DOSE", "每日劑量提醒");
        layer.put("L1_CLASS_DUP", "同類藥品重複");
        layer.put("L1_DUPLICATE_THERAPY", "同類藥品重複");
        layer.put("L2_DDI", "藥物交互作用");
        layer.put("L3_BEERS", "高齡慎用提醒");
        layer.put("L3_ACB", "嗜睡與跌倒風險");
        layer.put("L3_ELDERLY", "高齡用藥提醒");
        LAYER_LABEL_ZH = Collections.unmodifiableMap(layer);

        Map<String, String> severity = new HashMap<>();
        severity.put("CRITICAL", "危急");
        severity.put("HIGH", "高風險");
        severity.put("MODERATE", "注意");
        severity.put("CLEAR", "正常");
        severity.put("SAFE", "正常");
        SEVERITY_LABEL_ZH = Collections.unmodifiableMap(severity);

        Map<String, String> verdict = new HashMap<>();
        verdict.put("MATCH", "核對符合");
        verdict.put("COUNT_MISMATCH", "顆數不符");
        verdict.put("LOOKALIKE_CONFIRM_IMPRINT", "外觀相似請核對刻字");
        verdict.put("LOOKALIKE_FLIP_TO_VERIFY", "請翻面再拍一次");
        verdict.put("LOW_CONFIDENCE_RETRY", "影像不夠清楚，請重拍");
        verdict.put("NO_ACTIVE_SLOT", "此時段尚未排藥");
        VERDICT_LABEL_ZH = Collections.unmodifiableMap(verdict);

        Map<String, String> conformal = new HashMap<>();
        conformal.put("GREEN", "已確認");
        conformal.put("YELLOW", "請對照刻字");
        conformal.put("RED", "未在藥箱中");
        CONFORMAL_LABEL_ZH = Collections.unmodifiableMap(conformal);

        for (int i = 0; i < B64_INV.length; i++) {
            B64_INV[i] = -1;
        }
        String alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
        for (int i = 0; i < alphabet.length(); i++) {
            B64_INV[alphabet.charAt(i)] = i;
        }
        B64_INV['-'] = 62;
        B64_INV['_'] = 63;
    }

    private DisplayTextSanitizer() {
    }

    public static String sanitize(String raw) {
        if (raw == null) {
            return "";
        }
        String s = raw;
        s = P_LEVEL_CRIT.matcher(s).replaceAll("安全等級：危急");
        s = P_LEVEL_HIGH.matcher(s).replaceAll("安全等級：高風險");
        s = P_LEVEL_MOD.matcher(s).replaceAll("安全等級：注意");
        s = P_LEVEL_CLEAR.matcher(s).replaceAll("安全等級：正常");
        s = P_MODERATE_PAREN.matcher(s).replaceAll("中度");
        s = P_MAJOR_PAREN.matcher(s).replaceAll("重度");
        s = P_MINOR_PAREN.matcher(s).replaceAll("輕度");
        s = P_DDINTER_FULL.matcher(s).replaceAll("國際藥物交互作用資料庫");
        s = P_DDINTER.matcher(s).replaceAll("藥物交互作用資料庫");
        s = P_NSAID_PAREN.matcher(s).replaceAll("非類固醇消炎止痛藥");
        s = P_BZD_PAREN.matcher(s).replaceAll("苯二氮平類");
        s = P_LASA_PAREN.matcher(s).replaceAll("外觀雙胞胎");
        s = P_LASA_RAW_PAREN.matcher(s).replaceAll("");
        s = P_LASA_WORD.matcher(s).replaceAll("外觀相似藥物");
        s = P_Z_DRUG.matcher(s).replaceAll("非苯二氮平類");
        s = P_ACB_TOTAL.matcher(s).replaceAll("抗膽鹼總分");
        s = P_ACB_WORD.matcher(s).replaceAll("抗膽鹼負荷");
        s = P_NSAID_WORD.matcher(s).replaceAll("非類固醇消炎止痛藥");
        s = P_BZD_WORD.matcher(s).replaceAll("苯二氮平類");
        s = P_PENICILLIN.matcher(s).replaceAll("盤尼西林");
        s = P_CEPH.matcher(s).replaceAll("頭孢菌素類");
        s = P_SULFA.matcher(s).replaceAll("磺胺類");
        s = P_ASPIRIN.matcher(s).replaceAll("阿斯匹靈");
        s = P_CRITICAL.matcher(s).replaceAll("危急");
        s = P_HIGH.matcher(s).replaceAll("高風險");
        s = P_MODERATE.matcher(s).replaceAll("注意");
        s = P_CLEAR.matcher(s).replaceAll("正常");
        s = P_TAKEN.matcher(s).replaceAll("已服藥");
        s = P_SKIPPED.matcher(s).replaceAll("略過");
        s = P_DEMO_ZH.matcher(s).replaceAll("體驗展示案例");
        s = P_DEMO_WORD.matcher(s).replaceAll("展示案例");
        s = P_DEVICE_HEADER.matcher(s).replaceAll("裝置識別資訊");
        s = P_OVERALL_LEVEL.matcher(s).replaceAll("整體安全等級");
        s = P_LAYER_CODE.matcher(s).replaceAll("");
        s = P_ENG_TERMS.matcher(s).replaceAll("");
        s = P_MULTI_SPACE.matcher(s).replaceAll(" ");
        return s.trim();
    }

    public static String formatAllergyZh(String tag) {
        if (tag == null) {
            return "";
        }
        String trimmed = tag.trim();
        if (trimmed.isEmpty()) {
            return "";
        }
        String mapped = ALLERGY_LABEL_ZH.get(trimmed.toUpperCase(Locale.ROOT));
        return mapped != null ? mapped : sanitize(trimmed);
    }

    public static String formatLayerZh(String layer) {
        if (layer == null || layer.trim().isEmpty()) {
            return "";
        }
        String key = layer.trim();
        String mapped = LAYER_LABEL_ZH.get(key);
        if (mapped != null) {
            return mapped;
        }
        String up = key.toUpperCase(Locale.ROOT);
        if (up.contains("ALLERGY")) {
            return "個人過敏阻擋";
        }
        if (up.contains("DDI")) {
            return "藥物交互作用";
        }
        if (up.contains("DUPLICATE") || up.contains("DOSE")) {
            return "跨院重複與劑量";
        }
        if (up.contains("BEERS") || up.contains("ACB") || up.contains("FALL")) {
            return "高齡慎用提醒";
        }
        return "";
    }

    public static String formatSeverityZh(String severity) {
        if (severity == null || severity.trim().isEmpty()) {
            return "注意";
        }
        String mapped = SEVERITY_LABEL_ZH.get(severity.trim().toUpperCase(Locale.ROOT));
        return mapped != null ? mapped : "注意";
    }

    public static String formatVerdictZh(String verdict) {
        if (verdict == null || verdict.trim().isEmpty()) {
            return "請重新核對";
        }
        String mapped = VERDICT_LABEL_ZH.get(verdict.trim().toUpperCase(Locale.ROOT));
        return mapped != null ? mapped : "請重新核對";
    }

    public static String formatConformalLevelZh(String level) {
        if (level == null || level.trim().isEmpty()) {
            return "未在藥箱中";
        }
        String mapped = CONFORMAL_LABEL_ZH.get(level.trim().toUpperCase(Locale.ROOT));
        return mapped != null ? mapped : "未在藥箱中";
    }

    public static String stripDataUriPrefix(String raw) {
        if (raw == null) {
            return "";
        }
        String trimmed = raw.trim();
        if (trimmed.isEmpty()) {
            return "";
        }
        if (trimmed.regionMatches(true, 0, "data:", 0, 5)) {
            int commaIdx = trimmed.indexOf(',');
            if (commaIdx >= 0) {
                return trimmed.substring(commaIdx + 1).trim();
            }
            return "";
        }
        return trimmed;
    }

    /**
     * 安全解碼伺服器回傳的 Base64 圖片字串（會先剝除 Data URI 前綴，失敗時回傳 null 而不拋例外）。
     */
    public static byte[] decodeBase64Image(String raw) {
        String payload = stripDataUriPrefix(raw);
        if (payload.isEmpty()) {
            return null;
        }
        try {
            return decodeBase64Pure(payload);
        } catch (IllegalArgumentException e) {
            return null;
        }
    }

    private static byte[] decodeBase64Pure(String input) {
        int len = input.length();
        char[] cleaned = new char[len];
        int cLen = 0;
        for (int i = 0; i < len; i++) {
            char ch = input.charAt(i);
            if (!Character.isWhitespace(ch)) {
                cleaned[cLen++] = ch;
            }
        }
        if (cLen == 0) {
            return new byte[0];
        }
        while (cLen % 4 != 0) {
            if (cLen >= cleaned.length) {
                char[] expanded = new char[cLen + 4];
                System.arraycopy(cleaned, 0, expanded, 0, cLen);
                cleaned = expanded;
            }
            cleaned[cLen++] = '=';
        }
        int pad = 0;
        if (cLen >= 1 && cleaned[cLen - 1] == '=') {
            pad++;
        }
        if (cLen >= 2 && cleaned[cLen - 2] == '=') {
            pad++;
        }
        int outLen = (cLen / 4) * 3 - pad;
        if (outLen < 0) {
            throw new IllegalArgumentException("Invalid base64 padding");
        }
        byte[] out = new byte[outLen];
        int outIdx = 0;
        for (int i = 0; i < cLen; i += 4) {
            int v0 = decodeChar(cleaned[i]);
            int v1 = decodeChar(cleaned[i + 1]);
            if (v0 < 0 || v1 < 0) {
                throw new IllegalArgumentException("Invalid base64 character");
            }
            char c2 = cleaned[i + 2];
            char c3 = cleaned[i + 3];
            int v2 = c2 == '=' ? 0 : decodeChar(c2);
            int v3 = c3 == '=' ? 0 : decodeChar(c3);
            if ((c2 != '=' && v2 < 0) || (c3 != '=' && v3 < 0)) {
                throw new IllegalArgumentException("Invalid base64 character");
            }
            int triple = (v0 << 18) | (v1 << 12) | (v2 << 6) | v3;
            out[outIdx++] = (byte) ((triple >> 16) & 0xFF);
            if (c2 != '=' && outIdx < outLen) {
                out[outIdx++] = (byte) ((triple >> 8) & 0xFF);
            }
            if (c3 != '=' && outIdx < outLen) {
                out[outIdx++] = (byte) (triple & 0xFF);
            }
        }
        return out;
    }

    private static int decodeChar(char ch) {
        if (ch >= 256) {
            return -1;
        }
        return B64_INV[ch];
    }
}
