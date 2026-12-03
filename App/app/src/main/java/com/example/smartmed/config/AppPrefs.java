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
    private static final String KEY_FONT_SCALE_LEVEL = "font_scale_level";
    private static final String KEY_VOICE_REMINDER_ENABLED = "voice_reminder_enabled";
    private static final String KEY_HIGH_CONTRAST_ENABLED = "high_contrast_enabled";
    private static final String KEY_CAREGIVER_NAME = "caregiver_name";
    private static final String KEY_CAREGIVER_PHONE = "caregiver_phone";
    private static final String KEY_CAREGIVER_NOTIFY_ENABLED = "caregiver_notify_enabled";
    private static final String KEY_PHARMACIST_PHONE = "pharmacist_phone";

    public static final String FONT_STANDARD = "standard";
    public static final String FONT_LARGE = "large";
    public static final String FONT_XLARGE = "xlarge";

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

    public String getFontScaleLevel() {
        return prefs.getString(KEY_FONT_SCALE_LEVEL, FONT_LARGE);
    }

    public void setFontScaleLevel(String level) {
        prefs.edit().putString(KEY_FONT_SCALE_LEVEL, level == null ? FONT_LARGE : level).apply();
    }

    public boolean isVoiceReminderEnabled() {
        return prefs.getBoolean(KEY_VOICE_REMINDER_ENABLED, true);
    }

    public void setVoiceReminderEnabled(boolean enabled) {
        prefs.edit().putBoolean(KEY_VOICE_REMINDER_ENABLED, enabled).apply();
    }

    public boolean isHighContrastEnabled() {
        return prefs.getBoolean(KEY_HIGH_CONTRAST_ENABLED, true);
    }

    public void setHighContrastEnabled(boolean enabled) {
        prefs.edit().putBoolean(KEY_HIGH_CONTRAST_ENABLED, enabled).apply();
    }

    public String getCaregiverName() {
        return prefs.getString(KEY_CAREGIVER_NAME, "");
    }

    public void setCaregiverName(String name) {
        prefs.edit().putString(KEY_CAREGIVER_NAME, name == null ? "" : name.trim()).apply();
    }

    public String getCaregiverPhone() {
        return prefs.getString(KEY_CAREGIVER_PHONE, "");
    }

    public void setCaregiverPhone(String phone) {
        prefs.edit().putString(KEY_CAREGIVER_PHONE, phone == null ? "" : phone.trim()).apply();
    }

    public boolean isCaregiverNotifyEnabled() {
        return prefs.getBoolean(KEY_CAREGIVER_NOTIFY_ENABLED, true);
    }

    public void setCaregiverNotifyEnabled(boolean enabled) {
        prefs.edit().putBoolean(KEY_CAREGIVER_NOTIFY_ENABLED, enabled).apply();
    }

    public String getPharmacistPhone() {
        return prefs.getString(KEY_PHARMACIST_PHONE, "");
    }

    public void setPharmacistPhone(String phone) {
        prefs.edit().putString(KEY_PHARMACIST_PHONE, phone == null ? "" : phone.trim()).apply();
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

    public static float resolveFontScale(String level) {
        if (FONT_STANDARD.equals(level)) {
            return 0.90f;
        }
        if (FONT_XLARGE.equals(level)) {
            return 1.18f;
        }
        return 1.00f;
    }

    public static float getFontScaleMultiplier(Context context) {
        return resolveFontScale(getFontScaleLevel(context));
    }

    public static String getFontScaleLevel(Context context) {
        return context.getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE)
                .getString(KEY_FONT_SCALE_LEVEL, FONT_LARGE);
    }

    public static boolean isHighContrastEnabled(Context context) {
        return context.getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE)
                .getBoolean(KEY_HIGH_CONTRAST_ENABLED, true);
    }
}
