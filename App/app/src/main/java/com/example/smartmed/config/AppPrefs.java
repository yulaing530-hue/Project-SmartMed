package com.example.smartmed.config;

import android.content.Context;
import android.content.SharedPreferences;

/**
 * 應用程式偏好設定與連線設定（伺服器位址、壓縮開關、長輩基本資料）。
 */
public final class AppPrefs {

    private static final String PREF_NAME = "smartmed_prefs";
    private static final String KEY_SERVER_URL = "server_url";
    private static final String KEY_COMPRESS_ENABLED = "compress_enabled";
    private static final String KEY_ELDER_NAME = "elder_name";
    private static final String KEY_ELDER_NOTES = "elder_notes";

    public static final String DEFAULT_SERVER_URL = "https://situated-plaster-copartner.ngrok-free.dev";
    public static final String EMULATOR_SERVER_URL = "http://10.0.2.2:8000";

    private final SharedPreferences prefs;

    public AppPrefs(Context context) {
        this.prefs = context.getApplicationContext()
                .getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE);
    }

    public String getServerUrl() {
        String raw = prefs.getString(KEY_SERVER_URL, DEFAULT_SERVER_URL);
        return normalizeBaseUrl(raw);
    }

    public void setServerUrl(String url) {
        prefs.edit().putString(KEY_SERVER_URL, normalizeBaseUrl(url)).apply();
    }

    public boolean isCompressEnabled() {
        return prefs.getBoolean(KEY_COMPRESS_ENABLED, true);
    }

    public void setCompressEnabled(boolean enabled) {
        prefs.edit().putBoolean(KEY_COMPRESS_ENABLED, enabled).apply();
    }

    public String getElderName() {
        return prefs.getString(KEY_ELDER_NAME, "");
    }

    public void setElderName(String name) {
        prefs.edit().putString(KEY_ELDER_NAME, name == null ? "" : name.trim()).apply();
    }

    public String getElderNotes() {
        return prefs.getString(KEY_ELDER_NOTES, "");
    }

    public void setElderNotes(String notes) {
        prefs.edit().putString(KEY_ELDER_NOTES, notes == null ? "" : notes.trim()).apply();
    }

    public static String normalizeBaseUrl(String raw) {
        if (raw == null) {
            return DEFAULT_SERVER_URL;
        }
        String trimmed = raw.trim();
        while (trimmed.endsWith("/")) {
            trimmed = trimmed.substring(0, trimmed.length() - 1);
        }
        return trimmed.isEmpty() ? DEFAULT_SERVER_URL : trimmed;
    }
}
