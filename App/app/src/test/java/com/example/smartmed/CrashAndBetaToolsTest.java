package com.example.smartmed;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.BugReportRequest;
import com.example.smartmed.model.BugReportResponse;
import com.example.smartmed.model.LoadPersonaResponse;
import com.example.smartmed.util.CrashReportStore;
import com.google.gson.Gson;

import org.junit.Test;

public class CrashAndBetaToolsTest {

    private final Gson gson = new Gson();

    @Test
    public void crashTruncateHandlesNullShortAndLong() {
        assertEquals("", CrashReportStore.truncate(null, 20));
        assertEquals("short error", CrashReportStore.truncate("  short error  ", 20));
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < 100; i++) {
            sb.append("x");
        }
        String out = CrashReportStore.truncate(sb.toString(), 32);
        assertTrue(out.startsWith("xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"));
        assertTrue(out.endsWith("...(truncated)"));
    }

    @Test
    public void bugReportRequestAndResponseSerializeRoundTrip() {
        BugReportRequest req = new BugReportRequest();
        req.reporterName = "組員 A";
        req.category = "ocr";
        req.screenName = "ScanResultActivity";
        req.description = "藥名辨識多一個空白";
        req.appVersion = "2.0.0";
        req.deviceModel = "Pixel 8";
        req.androidSdk = "15";
        req.serverUrl = "https://example.run.app";
        req.logExcerpt = "trace line";

        String json = gson.toJson(req);
        assertTrue(json.contains("\"reporter_name\":\"組員 A\""));
        assertTrue(json.contains("\"app_version\":\"2.0.0\""));
        assertTrue(json.contains("\"log_excerpt\":\"trace line\""));

        BugReportResponse resp = gson.fromJson(
                "{\"ok\":true,\"report_id\":42,\"created_at\":\"2026-12-28T14:00:00+08:00\",\"message_zh\":\"已收到您的回報（單號 #42）。\"}",
                BugReportResponse.class
        );
        assertNotNull(resp);
        assertTrue(resp.ok);
        assertEquals(42L, resp.reportId);
        assertEquals("已收到您的回報（單號 #42）。", resp.messageZh);
    }

    @Test
    public void loadPersonaResponseParsesSuccessfully() {
        String sample = "{"
                + "\"ok\":true,"
                + "\"persona\":\"wang_conflict\","
                + "\"message_zh\":\"已切換至王阿公測試帳號\","
                + "\"profile\":{\"elder_name\":\"王阿公（測試帳號）\",\"age\":72,\"allergies\":[\"PENICILLIN\"]},"
                + "\"today_schedule\":{\"total_scheduled\":5,\"taken_count\":2},"
                + "\"safety_report\":{\"overall_level\":\"CRITICAL\",\"alerts\":[]}"
                + "}";
        LoadPersonaResponse res = gson.fromJson(sample, LoadPersonaResponse.class);
        assertNotNull(res);
        assertTrue(res.ok);
        assertEquals("wang_conflict", res.persona);
        assertNotNull(res.profile);
        assertEquals("王阿公（測試帳號）", res.profile.elderName);
        assertNotNull(res.todaySchedule);
        assertNotNull(res.safetyReport);
        assertEquals("CRITICAL", res.safetyReport.overallLevel);
    }

    @Test
    public void defaultServerUrlIsHttps() {
        assertNotNull(AppPrefs.DEFAULT_SERVER_URL);
        assertFalse(AppPrefs.DEFAULT_SERVER_URL.isEmpty());
        assertTrue("DEFAULT_SERVER_URL must use HTTPS: " + AppPrefs.DEFAULT_SERVER_URL,
                AppPrefs.DEFAULT_SERVER_URL.startsWith("https://"));
        assertFalse(AppPrefs.DEFAULT_SERVER_URL.endsWith("/"));
    }

    @Test
    public void caregiverDashboardUrlHelpersEnforceSameOrigin() {
        String base = "https://smartmed-api-319339701573.asia-east1.run.app";
        assertEquals(base + "/dashboard/", CaregiverDashboardActivity.buildDashboardUrl(base + "///"));
        assertEquals("", CaregiverDashboardActivity.buildDashboardUrl(""));
        assertEquals("", CaregiverDashboardActivity.buildDashboardUrl("ftp://example.com"));

        assertTrue(CaregiverDashboardActivity.isSameOriginUrl(base, base + "/dashboard/"));
        assertTrue(CaregiverDashboardActivity.isSameOriginUrl(base, base + ":443/api/v2/health"));
        assertFalse(CaregiverDashboardActivity.isSameOriginUrl(base, "http://smartmed-api-319339701573.asia-east1.run.app/dashboard/"));
        assertFalse(CaregiverDashboardActivity.isSameOriginUrl(base, "https://evil.example.com/dashboard/"));
        assertFalse(CaregiverDashboardActivity.isSameOriginUrl(base, "tel:0912345678"));
    }
}
