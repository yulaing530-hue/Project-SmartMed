package com.example.smartmed.util;

import android.content.Context;
import android.content.SharedPreferences;

import java.io.PrintWriter;
import java.io.StringWriter;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/**
 * 暫存尚未回報的閃退紀錄與最近一次操作錯誤摘要，協助測試人員一鍵回報。
 */
public final class CrashReportStore {

    private static final String PREF_NAME = "smartmed_crash_store";
    private static final String KEY_PENDING_CRASH = "pending_crash_log";
    private static final String KEY_PENDING_TIME = "pending_crash_time";
    private static final String KEY_LAST_ERROR = "last_api_error";
    private static final int MAX_LOG_CHARS = 3000;

    private CrashReportStore() {
    }

    public static void savePendingCrash(Context context, Throwable throwable) {
        if (context == null || throwable == null) {
            return;
        }
        savePendingCrash(context.getApplicationContext().getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE),
                formatThrowable(throwable),
                nowText());
    }

    public static void savePendingCrash(SharedPreferences prefs, String stackTrace, String timeText) {
        if (prefs == null) {
            return;
        }
        String trimmed = truncate(stackTrace, MAX_LOG_CHARS);
        if (trimmed.isEmpty()) {
            return;
        }
        prefs.edit()
                .putString(KEY_PENDING_CRASH, trimmed)
                .putString(KEY_PENDING_TIME, timeText == null ? "" : timeText.trim())
                .commit();
    }

    public static String getPendingCrash(Context context) {
        if (context == null) {
            return "";
        }
        return getPendingCrash(context.getApplicationContext().getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE));
    }

    public static String getPendingCrash(SharedPreferences prefs) {
        if (prefs == null) {
            return "";
        }
        return prefs.getString(KEY_PENDING_CRASH, "");
    }

    public static String getPendingCrashTime(Context context) {
        if (context == null) {
            return "";
        }
        return context.getApplicationContext()
                .getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE)
                .getString(KEY_PENDING_TIME, "");
    }

    public static void clearPendingCrash(Context context) {
        if (context == null) {
            return;
        }
        clearPendingCrash(context.getApplicationContext().getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE));
    }

    public static void clearPendingCrash(SharedPreferences prefs) {
        if (prefs == null) {
            return;
        }
        prefs.edit()
                .remove(KEY_PENDING_CRASH)
                .remove(KEY_PENDING_TIME)
                .apply();
    }

    public static void recordLastError(Context context, String contextLabel, String message) {
        if (context == null) {
            return;
        }
        recordLastError(context.getApplicationContext().getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE),
                contextLabel,
                message);
    }

    public static void recordLastError(SharedPreferences prefs, String contextLabel, String message) {
        if (prefs == null) {
            return;
        }
        String msg = message == null ? "" : message.trim();
        if (msg.isEmpty()) {
            return;
        }
        String label = (contextLabel == null || contextLabel.trim().isEmpty()) ? "操作" : contextLabel.trim();
        String combined = "[" + nowText() + "] " + label + "：" + msg;
        prefs.edit().putString(KEY_LAST_ERROR, truncate(combined, MAX_LOG_CHARS)).apply();
    }

    public static String getLastError(Context context) {
        if (context == null) {
            return "";
        }
        return getLastError(context.getApplicationContext().getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE));
    }

    public static String getLastError(SharedPreferences prefs) {
        if (prefs == null) {
            return "";
        }
        return prefs.getString(KEY_LAST_ERROR, "");
    }

    public static String truncate(String raw, int maxChars) {
        if (raw == null) {
            return "";
        }
        String trimmed = raw.trim();
        if (trimmed.length() <= maxChars) {
            return trimmed;
        }
        return trimmed.substring(0, maxChars) + "...(truncated)";
    }

    private static String formatThrowable(Throwable throwable) {
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        throwable.printStackTrace(pw);
        pw.flush();
        return sw.toString();
    }

    private static String nowText() {
        return new SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(new Date());
    }
}
