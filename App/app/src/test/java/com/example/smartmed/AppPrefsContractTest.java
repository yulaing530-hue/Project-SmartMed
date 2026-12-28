package com.example.smartmed;

import android.content.SharedPreferences;

import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.AdherenceSyncItem;
import com.example.smartmed.model.ProfileDto;
import com.example.smartmed.model.SafetyReport;
import com.example.smartmed.model.TodaySchedule;

import org.junit.Test;

import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

public class AppPrefsContractTest {

    @Test
    public void defaultServerUrlAndNormalization_followSpec() {
        assertEquals("https://smartmed-api-319339701573.asia-east1.run.app", AppPrefs.DEFAULT_SERVER_URL);

        assertEquals("", AppPrefs.normalizeBaseUrl(null));
        assertEquals("", AppPrefs.normalizeBaseUrl("   "));
        assertEquals("https://example.com", AppPrefs.normalizeBaseUrl("  https://example.com///  "));
        assertEquals("http://192.168.1.5:8000", AppPrefs.normalizeBaseUrl("http://192.168.1.5:8000/"));

        assertFalse(AppPrefs.isValidHttpUrl(null));
        assertFalse(AppPrefs.isValidHttpUrl(""));
        assertFalse(AppPrefs.isValidHttpUrl("   "));
        assertFalse(AppPrefs.isValidHttpUrl("ftp://example.com"));
        assertFalse(AppPrefs.isValidHttpUrl("example.com"));
        assertFalse(AppPrefs.isValidHttpUrl("http://"));
        assertFalse(AppPrefs.isValidHttpUrl("https:///path"));

        assertTrue(AppPrefs.isValidHttpUrl("http://192.168.0.10:8000"));
        assertTrue(AppPrefs.isValidHttpUrl("https://smartmed.example.com/"));
    }

    @Test
    public void credentialsCacheAndOfflineQueue_areIsolatedPerBaseUrl() {
        AppPrefs prefs = new AppPrefs(new InMemorySharedPreferences());
        assertEquals(AppPrefs.DEFAULT_SERVER_URL, prefs.getServerUrl());
        assertTrue(prefs.isDoseReminderEnabled());
        assertFalse(prefs.hasAskedNotificationPermission());

        String urlA = "https://a.smartmed.test/";
        String urlB = "https://b.smartmed.test";

        String idA = prefs.getOrCreateDeviceId(urlA);
        String idANormalized = prefs.getOrCreateDeviceId("https://a.smartmed.test");
        String idB = prefs.getOrCreateDeviceId(urlB);
        assertEquals(idA, idANormalized);
        assertNotEquals(idA, idB);

        prefs.setDeviceSecret(urlA, "secret-a");
        prefs.setDeviceSecret(urlA, null);
        prefs.setDeviceSecret(urlA, "   ");
        assertEquals("secret-a", prefs.getDeviceSecret("https://a.smartmed.test"));
        assertEquals("", prefs.getDeviceSecret(urlB));

        prefs.resetDeviceCredentials(urlA);
        assertEquals("", prefs.getDeviceSecret(urlA));
        assertNotEquals(idA, prefs.getOrCreateDeviceId(urlA));

        TodaySchedule schedA = new TodaySchedule();
        schedA.date = "2026-12-27";
        schedA.totalScheduled = 3;
        prefs.saveCachedSchedule(urlA, schedA);
        assertNotNull(prefs.getCachedSchedule(urlA));
        assertNull(prefs.getCachedSchedule(urlB));

        SafetyReport reportA = new SafetyReport();
        reportA.overallLevel = "MODERATE";
        prefs.saveCachedSafetyReport(urlA, reportA);
        assertNotNull(prefs.getCachedSafetyReport(urlA));
        assertNull(prefs.getCachedSafetyReport(urlB));

        AdherenceSyncItem skipped = new AdherenceSyncItem(
                101L, "2026-12-27", "morning", "SKIPPED", false, "2026-12-27T08:00:00Z"
        );
        AdherenceSyncItem takenChecked = new AdherenceSyncItem(
                101L, "2026-12-27", "morning", "TAKEN", true, "2026-12-27T08:05:00Z"
        );
        AdherenceSyncItem skippedLater = new AdherenceSyncItem(
                101L, "2026-12-27", "morning", "SKIPPED", false, "2026-12-27T08:10:00Z"
        );
        prefs.enqueueOfflineAdherence(urlA, Collections.singletonList(skipped));
        prefs.enqueueOfflineAdherence(urlA, Arrays.asList(takenChecked, skippedLater));

        List<AdherenceSyncItem> queueA = prefs.getOfflineAdherenceQueue(urlA);
        assertEquals(1, queueA.size());
        assertEquals("TAKEN", queueA.get(0).status);
        assertTrue(queueA.get(0).verifiedByPillCheck);
        assertTrue(prefs.getOfflineAdherenceQueue(urlB).isEmpty());

        prefs.clearOfflineAdherenceQueue(urlA);
        assertTrue(prefs.getOfflineAdherenceQueue(urlA).isEmpty());
    }

    @Test
    public void profileRoundTrip_preservesAllSevenFieldsWithoutOverwriting() {
        AppPrefs prefs = new AppPrefs(new InMemorySharedPreferences());
        ProfileDto incoming = new ProfileDto();
        incoming.elderName = "林奶奶";
        incoming.age = 78;
        incoming.gender = "女";
        incoming.allergies = Arrays.asList("PENICILLIN", " PENICILLIN ", "NSAID", "");
        incoming.caregiverName = "林先生";
        incoming.caregiverPhone = "0911222333";
        incoming.pharmacistPhone = "0288889999";

        prefs.applyProfile(incoming);
        ProfileDto outgoing = prefs.buildProfileUpdateRequest();
        assertEquals("林奶奶", outgoing.elderName);
        assertEquals(Integer.valueOf(78), outgoing.age);
        assertEquals("女", outgoing.gender);
        assertEquals(Arrays.asList("PENICILLIN", "NSAID"), outgoing.allergies);
        assertEquals("林先生", outgoing.caregiverName);
        assertEquals("0911222333", outgoing.caregiverPhone);
        assertEquals("0288889999", outgoing.pharmacistPhone);

        prefs.setElderAge(null);
        ProfileDto clearedAge = prefs.buildProfileUpdateRequest();
        assertNull(clearedAge.age);
        assertEquals("林先生", clearedAge.caregiverName);
    }

    private static final class InMemorySharedPreferences implements SharedPreferences {
        private final Map<String, Object> data = new HashMap<>();

        @Override
        public Map<String, ?> getAll() {
            return new HashMap<>(data);
        }

        @Override
        public String getString(String key, String defValue) {
            Object val = data.get(key);
            return val instanceof String ? (String) val : defValue;
        }

        @Override
        @SuppressWarnings("unchecked")
        public Set<String> getStringSet(String key, Set<String> defValues) {
            Object val = data.get(key);
            return val instanceof Set ? new HashSet<>((Set<String>) val) : defValues;
        }

        @Override
        public int getInt(String key, int defValue) {
            Object val = data.get(key);
            return val instanceof Integer ? (Integer) val : defValue;
        }

        @Override
        public long getLong(String key, long defValue) {
            Object val = data.get(key);
            return val instanceof Long ? (Long) val : defValue;
        }

        @Override
        public float getFloat(String key, float defValue) {
            Object val = data.get(key);
            return val instanceof Float ? (Float) val : defValue;
        }

        @Override
        public boolean getBoolean(String key, boolean defValue) {
            Object val = data.get(key);
            return val instanceof Boolean ? (Boolean) val : defValue;
        }

        @Override
        public boolean contains(String key) {
            return data.containsKey(key);
        }

        @Override
        public Editor edit() {
            return new InMemoryEditor(data);
        }

        @Override
        public void registerOnSharedPreferenceChangeListener(OnSharedPreferenceChangeListener listener) {
        }

        @Override
        public void unregisterOnSharedPreferenceChangeListener(OnSharedPreferenceChangeListener listener) {
        }
    }

    private static final class InMemoryEditor implements SharedPreferences.Editor {
        private final Map<String, Object> target;
        private final Map<String, Object> pending = new HashMap<>();
        private final Set<String> removals = new HashSet<>();
        private boolean clearAll = false;

        InMemoryEditor(Map<String, Object> target) {
            this.target = target;
        }

        @Override
        public SharedPreferences.Editor putString(String key, String value) {
            pending.put(key, value);
            removals.remove(key);
            return this;
        }

        @Override
        public SharedPreferences.Editor putStringSet(String key, Set<String> values) {
            pending.put(key, values == null ? null : new HashSet<>(values));
            removals.remove(key);
            return this;
        }

        @Override
        public SharedPreferences.Editor putInt(String key, int value) {
            pending.put(key, value);
            removals.remove(key);
            return this;
        }

        @Override
        public SharedPreferences.Editor putLong(String key, long value) {
            pending.put(key, value);
            removals.remove(key);
            return this;
        }

        @Override
        public SharedPreferences.Editor putFloat(String key, float value) {
            pending.put(key, value);
            removals.remove(key);
            return this;
        }

        @Override
        public SharedPreferences.Editor putBoolean(String key, boolean value) {
            pending.put(key, value);
            removals.remove(key);
            return this;
        }

        @Override
        public SharedPreferences.Editor remove(String key) {
            removals.add(key);
            pending.remove(key);
            return this;
        }

        @Override
        public SharedPreferences.Editor clear() {
            clearAll = true;
            pending.clear();
            removals.clear();
            return this;
        }

        @Override
        public boolean commit() {
            apply();
            return true;
        }

        @Override
        public void apply() {
            if (clearAll) {
                target.clear();
            }
            for (String k : removals) {
                target.remove(k);
            }
            for (Map.Entry<String, Object> e : pending.entrySet()) {
                if (e.getValue() == null) {
                    target.remove(e.getKey());
                } else {
                    target.put(e.getKey(), e.getValue());
                }
            }
        }
    }
}
