package com.example.smartmed.config;

import android.content.Context;
import android.content.SharedPreferences;

import com.example.smartmed.model.AdherenceSyncItem;
import com.example.smartmed.model.ProfileDto;
import com.example.smartmed.model.SafetyReport;
import com.example.smartmed.model.TodaySchedule;
import com.google.gson.Gson;
import com.google.gson.reflect.TypeToken;

import java.lang.reflect.Type;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

import okhttp3.HttpUrl;

/**
 * 應用程式偏好設定、連線憑證隔離、長輩個人資料七欄位與離線快取管理。
 */
public final class AppPrefs {

    private static final String PREF_NAME = "smartmed_prefs";
    private static final String KEY_SERVER_URL = "server_url";
    private static final String KEY_COMPRESS_ENABLED = "compress_enabled";
    private static final String KEY_ELDER_NAME = "elder_name";
    private static final String KEY_ELDER_AGE = "elder_age";
    private static final String KEY_ELDER_GENDER = "elder_gender";
    private static final String KEY_ELDER_ALLERGIES_JSON = "elder_allergies_json";
    private static final String KEY_ELDER_NOTES = "elder_notes";
    private static final String KEY_FONT_SCALE_LEVEL = "font_scale_level";
    private static final String KEY_VOICE_REMINDER_ENABLED = "voice_reminder_enabled";
    private static final String KEY_HIGH_CONTRAST_ENABLED = "high_contrast_enabled";
    private static final String KEY_CAREGIVER_NAME = "caregiver_name";
    private static final String KEY_CAREGIVER_PHONE = "caregiver_phone";
    private static final String KEY_CAREGIVER_NOTIFY_ENABLED = "caregiver_notify_enabled";
    private static final String KEY_PHARMACIST_PHONE = "pharmacist_phone";
    private static final String KEY_DOSE_REMINDER_ENABLED = "dose_reminder_enabled";
    private static final String KEY_ASKED_NOTIFICATION_PERMISSION = "asked_notification_permission";

    private static final String KEY_PREFIX_DEVICE_ID = "device_id_";
    private static final String KEY_PREFIX_DEVICE_SECRET = "device_secret_";
    private static final String KEY_PREFIX_SCHEDULE_JSON = "cached_schedule_json_";
    private static final String KEY_PREFIX_SCHEDULE_DATE = "cached_schedule_date_";
    private static final String KEY_PREFIX_SAFETY_JSON = "cached_safety_report_json_";
    private static final String KEY_PREFIX_ADHERENCE_QUEUE = "offline_adherence_queue_json_";

    public static final String FONT_STANDARD = "standard";
    public static final String FONT_LARGE = "large";
    public static final String FONT_XLARGE = "xlarge";

    public static final String DEFAULT_SERVER_URL = "https://smartmed-api-319339701573.asia-east1.run.app";

    private static final Type STRING_LIST_TYPE = new TypeToken<List<String>>() {}.getType();
    private static final Type ADHERENCE_LIST_TYPE = new TypeToken<List<AdherenceSyncItem>>() {}.getType();

    private final SharedPreferences prefs;
    private final Gson gson = new Gson();

    public AppPrefs(Context context) {
        this.prefs = context.getApplicationContext()
                .getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE);
    }

    public AppPrefs(SharedPreferences prefs) {
        this.prefs = prefs;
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

    public Integer getElderAge() {
        int raw = prefs.getInt(KEY_ELDER_AGE, -1);
        return raw >= 0 ? raw : null;
    }

    public void setElderAge(Integer age) {
        int toStore = (age != null && age >= 0) ? age : -1;
        prefs.edit().putInt(KEY_ELDER_AGE, toStore).apply();
    }

    public String getElderGender() {
        return prefs.getString(KEY_ELDER_GENDER, "");
    }

    public void setElderGender(String gender) {
        prefs.edit().putString(KEY_ELDER_GENDER, gender == null ? "" : gender.trim()).apply();
    }

    public List<String> getAllergies() {
        String raw = prefs.getString(KEY_ELDER_ALLERGIES_JSON, "[]");
        try {
            List<String> parsed = gson.fromJson(raw, STRING_LIST_TYPE);
            return parsed != null ? new ArrayList<>(parsed) : new ArrayList<>();
        } catch (Exception e) {
            return new ArrayList<>();
        }
    }

    public void setAllergies(List<String> allergies) {
        Set<String> cleaned = new LinkedHashSet<>();
        if (allergies != null) {
            for (String item : allergies) {
                if (item != null && !item.trim().isEmpty()) {
                    cleaned.add(item.trim());
                }
            }
        }
        prefs.edit().putString(KEY_ELDER_ALLERGIES_JSON, gson.toJson(new ArrayList<>(cleaned))).apply();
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

    public boolean isDoseReminderEnabled() {
        return prefs.getBoolean(KEY_DOSE_REMINDER_ENABLED, true);
    }

    public void setDoseReminderEnabled(boolean enabled) {
        prefs.edit().putBoolean(KEY_DOSE_REMINDER_ENABLED, enabled).apply();
    }

    public boolean hasAskedNotificationPermission() {
        return prefs.getBoolean(KEY_ASKED_NOTIFICATION_PERMISSION, false);
    }

    public void setAskedNotificationPermission(boolean asked) {
        prefs.edit().putBoolean(KEY_ASKED_NOTIFICATION_PERMISSION, asked).apply();
    }

    /**
     * 組裝完整七欄位個人設定請求，避免跨頁儲存時覆寫既有欄位。
     */
    public ProfileDto buildProfileUpdateRequest() {
        ProfileDto dto = new ProfileDto();
        dto.elderName = getElderName();
        dto.age = getElderAge();
        dto.gender = getElderGender();
        dto.allergies = getAllergies();
        dto.caregiverName = getCaregiverName();
        dto.caregiverPhone = getCaregiverPhone();
        dto.pharmacistPhone = getPharmacistPhone();
        return dto;
    }

    public void applyProfile(ProfileDto profile) {
        if (profile == null) {
            return;
        }
        Set<String> cleanedAllergies = new LinkedHashSet<>();
        if (profile.allergies != null) {
            for (String item : profile.allergies) {
                if (item != null && !item.trim().isEmpty()) {
                    cleanedAllergies.add(item.trim());
                }
            }
        }
        prefs.edit()
                .putString(KEY_ELDER_NAME, profile.elderName == null ? "" : profile.elderName.trim())
                .putInt(KEY_ELDER_AGE, profile.age != null && profile.age >= 0 ? profile.age : -1)
                .putString(KEY_ELDER_GENDER, profile.gender == null ? "" : profile.gender.trim())
                .putString(KEY_ELDER_ALLERGIES_JSON, gson.toJson(new ArrayList<>(cleanedAllergies)))
                .putString(KEY_CAREGIVER_NAME, profile.caregiverName == null ? "" : profile.caregiverName.trim())
                .putString(KEY_CAREGIVER_PHONE, profile.caregiverPhone == null ? "" : profile.caregiverPhone.trim())
                .putString(KEY_PHARMACIST_PHONE, profile.pharmacistPhone == null ? "" : profile.pharmacistPhone.trim())
                .apply();
    }

    public String getOrCreateDeviceId(String baseUrl) {
        String suffix = urlKeySuffix(baseUrl);
        String key = KEY_PREFIX_DEVICE_ID + suffix;
        String existing = prefs.getString(key, "");
        if (existing != null && !existing.trim().isEmpty()) {
            return existing.trim();
        }
        String created = UUID.randomUUID().toString();
        prefs.edit().putString(key, created).apply();
        return created;
    }

    public String getDeviceSecret(String baseUrl) {
        String key = KEY_PREFIX_DEVICE_SECRET + urlKeySuffix(baseUrl);
        String val = prefs.getString(key, "");
        return val != null ? val : "";
    }

    public void setDeviceSecret(String baseUrl, String secret) {
        if (secret == null || secret.trim().isEmpty()) {
            return;
        }
        String key = KEY_PREFIX_DEVICE_SECRET + urlKeySuffix(baseUrl);
        prefs.edit().putString(key, secret.trim()).apply();
    }

    public void resetDeviceCredentials(String baseUrl) {
        String suffix = urlKeySuffix(baseUrl);
        prefs.edit()
                .remove(KEY_PREFIX_DEVICE_ID + suffix)
                .remove(KEY_PREFIX_DEVICE_SECRET + suffix)
                .apply();
    }

    public void saveCachedSchedule(String baseUrl, TodaySchedule schedule) {
        String suffix = urlKeySuffix(baseUrl);
        if (schedule == null) {
            prefs.edit()
                    .remove(KEY_PREFIX_SCHEDULE_JSON + suffix)
                    .remove(KEY_PREFIX_SCHEDULE_DATE + suffix)
                    .apply();
            return;
        }
        prefs.edit()
                .putString(KEY_PREFIX_SCHEDULE_JSON + suffix, gson.toJson(schedule))
                .putString(KEY_PREFIX_SCHEDULE_DATE + suffix, schedule.date != null ? schedule.date : "")
                .apply();
    }

    public TodaySchedule getCachedSchedule(String baseUrl) {
        String suffix = urlKeySuffix(baseUrl);
        String raw = prefs.getString(KEY_PREFIX_SCHEDULE_JSON + suffix, "");
        if (raw == null || raw.trim().isEmpty()) {
            return null;
        }
        try {
            return gson.fromJson(raw, TodaySchedule.class);
        } catch (Exception e) {
            return null;
        }
    }

    public String getCachedScheduleDate(String baseUrl) {
        return prefs.getString(KEY_PREFIX_SCHEDULE_DATE + urlKeySuffix(baseUrl), "");
    }

    public void saveCachedSafetyReport(String baseUrl, SafetyReport report) {
        String key = KEY_PREFIX_SAFETY_JSON + urlKeySuffix(baseUrl);
        if (report == null) {
            prefs.edit().remove(key).apply();
            return;
        }
        prefs.edit().putString(key, gson.toJson(report)).apply();
    }

    public SafetyReport getCachedSafetyReport(String baseUrl) {
        String raw = prefs.getString(KEY_PREFIX_SAFETY_JSON + urlKeySuffix(baseUrl), "");
        if (raw == null || raw.trim().isEmpty()) {
            return null;
        }
        try {
            return gson.fromJson(raw, SafetyReport.class);
        } catch (Exception e) {
            return null;
        }
    }

    public synchronized void enqueueOfflineAdherence(String baseUrl, List<AdherenceSyncItem> newItems) {
        if (newItems == null || newItems.isEmpty()) {
            return;
        }
        List<AdherenceSyncItem> current = getOfflineAdherenceQueue(baseUrl);
        Map<String, AdherenceSyncItem> merged = new LinkedHashMap<>();
        for (AdherenceSyncItem item : current) {
            putMonotonic(merged, item);
        }
        for (AdherenceSyncItem item : newItems) {
            putMonotonic(merged, item);
        }
        String key = KEY_PREFIX_ADHERENCE_QUEUE + urlKeySuffix(baseUrl);
        prefs.edit().putString(key, gson.toJson(new ArrayList<>(merged.values()))).apply();
    }

    private static void putMonotonic(Map<String, AdherenceSyncItem> map, AdherenceSyncItem incoming) {
        if (incoming == null || incoming.prescriptionMedId <= 0 || incoming.scheduledDate == null || incoming.slotKey == null) {
            return;
        }
        String dedupKey = incoming.prescriptionMedId + "|" + incoming.scheduledDate + "|" + incoming.slotKey;
        AdherenceSyncItem existing = map.get(dedupKey);
        if (existing == null) {
            AdherenceSyncItem copy = new AdherenceSyncItem(
                    incoming.prescriptionMedId,
                    incoming.scheduledDate,
                    incoming.slotKey,
                    normalizeAdherenceStatus(incoming.status),
                    incoming.verifiedByPillCheck,
                    incoming.recordedAt
            );
            map.put(dedupKey, copy);
            return;
        }
        String nextStatus = "TAKEN".equals(normalizeAdherenceStatus(existing.status))
                || "TAKEN".equals(normalizeAdherenceStatus(incoming.status))
                ? "TAKEN"
                : "SKIPPED";
        existing.status = nextStatus;
        existing.verifiedByPillCheck = existing.verifiedByPillCheck || incoming.verifiedByPillCheck;
        if (incoming.recordedAt != null && (existing.recordedAt == null || incoming.recordedAt.compareTo(existing.recordedAt) >= 0)) {
            existing.recordedAt = incoming.recordedAt;
        }
    }

    private static String normalizeAdherenceStatus(String status) {
        return "SKIPPED".equalsIgnoreCase(status) ? "SKIPPED" : "TAKEN";
    }

    public synchronized List<AdherenceSyncItem> getOfflineAdherenceQueue(String baseUrl) {
        String key = KEY_PREFIX_ADHERENCE_QUEUE + urlKeySuffix(baseUrl);
        String raw = prefs.getString(key, "[]");
        if (raw == null || raw.trim().isEmpty()) {
            return new ArrayList<>();
        }
        try {
            List<AdherenceSyncItem> list = gson.fromJson(raw, ADHERENCE_LIST_TYPE);
            return list != null ? new ArrayList<>(list) : new ArrayList<>();
        } catch (Exception e) {
            return new ArrayList<>();
        }
    }

    public synchronized void clearOfflineAdherenceQueue(String baseUrl) {
        String key = KEY_PREFIX_ADHERENCE_QUEUE + urlKeySuffix(baseUrl);
        prefs.edit().remove(key).apply();
    }

    public static String urlKeySuffix(String baseUrl) {
        String normalized = normalizeBaseUrl(baseUrl);
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] digest = md.digest(normalized.getBytes(StandardCharsets.UTF_8));
            StringBuilder hex = new StringBuilder(16);
            for (int i = 0; i < 8 && i < digest.length; i++) {
                hex.append(String.format(Locale.ROOT, "%02x", digest[i] & 0xFF));
            }
            return hex.toString();
        } catch (NoSuchAlgorithmException e) {
            return Integer.toHexString(normalized.hashCode());
        }
    }

    public static String normalizeBaseUrl(String raw) {
        if (raw == null) {
            return "";
        }
        String trimmed = raw.trim();
        while (trimmed.endsWith("/")) {
            trimmed = trimmed.substring(0, trimmed.length() - 1);
        }
        return trimmed;
    }

    public static boolean isValidHttpUrl(String raw) {
        String normalized = normalizeBaseUrl(raw);
        if (normalized.isEmpty()) {
            return false;
        }
        String lower = normalized.toLowerCase(Locale.ROOT);
        int schemeSepIdx;
        if (lower.startsWith("http://")) {
            schemeSepIdx = 7;
        } else if (lower.startsWith("https://")) {
            schemeSepIdx = 8;
        } else {
            return false;
        }
        if (normalized.length() <= schemeSepIdx || normalized.charAt(schemeSepIdx) == '/') {
            return false;
        }
        HttpUrl parsed = HttpUrl.parse(normalized);
        if (parsed == null) {
            return false;
        }
        String scheme = parsed.scheme();
        return ("http".equalsIgnoreCase(scheme) || "https".equalsIgnoreCase(scheme))
                && !parsed.host().isEmpty();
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
