package com.example.smartmed.reminder;

import android.Manifest;
import android.app.AlarmManager;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;

import androidx.core.app.NotificationCompat;
import androidx.core.content.ContextCompat;

import com.example.smartmed.MainActivity;
import com.example.smartmed.R;
import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.MedItem;
import com.example.smartmed.model.ReminderSlot;
import com.example.smartmed.model.SafetyReport;
import com.example.smartmed.model.TodaySchedule;
import com.example.smartmed.util.CriticalMedAlertHelper;
import com.example.smartmed.util.TimingMapper;
import com.example.smartmed.widget.SmartMedWidgetProvider;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Calendar;
import java.util.Collections;
import java.util.Comparator;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/**
 * 用藥提醒模組：
 * 1. 依「一天幾次＋服用時機」推算早/中/晚/睡前建議用藥時間。
 * 2. 維護本機安全用藥提醒通知通道與非精確鬧鐘排程（無需特殊精確鬧鐘權限）。
 */
public final class ReminderModule {

    public static final String CHANNEL_ID = "smartmed_dose_reminders";
    public static final String CHANNEL_NAME = "用藥時間提醒";
    private static final int TEST_NOTIFICATION_ID = 2001;

    private static final String[] SLOT_KEYS = {"morning", "noon", "evening", "bedtime"};
    private static final int[] SLOT_REQUEST_CODES = {1001, 1002, 1003, 1004};

    private static final List<ReminderSlot> previewSlots = new ArrayList<>();

    private ReminderModule() {
    }

    public static List<String> suggestTimes(int timesPerDay, String timing) {
        if (TimingMapper.isPrn(timing, false, timesPerDay)) {
            return Collections.emptyList();
        }
        String apiTiming = TimingMapper.toApiTiming(timing);
        if (timesPerDay == 1) {
            if (TimingMapper.API_HS.equals(apiTiming)) {
                return Collections.singletonList("21:30");
            }
            return Collections.singletonList(TimingMapper.API_AC.equals(apiTiming) ? "07:30" : "08:00");
        }
        if (timesPerDay == 2) {
            return TimingMapper.API_AC.equals(apiTiming)
                    ? Arrays.asList("07:30", "17:30")
                    : Arrays.asList("08:00", "18:00");
        }
        if (timesPerDay == 3) {
            return TimingMapper.API_AC.equals(apiTiming)
                    ? Arrays.asList("07:30", "11:30", "17:30")
                    : Arrays.asList("08:00", "12:30", "18:00");
        }
        return Arrays.asList("08:00", "12:00", "17:00", "21:00");
    }

    public static List<ReminderSlot> buildSlots(List<MedItem> meds) {
        List<ReminderSlot> slots = new ArrayList<>();
        if (meds == null || meds.isEmpty()) {
            return slots;
        }
        long tempId = 1;
        for (MedItem med : meds) {
            if (med == null || med.isPrnEffective()) {
                continue;
            }
            String displayTiming = med.getSafeTiming();
            List<String> times = suggestTimes(med.timesPerDay, displayTiming);
            String doseText = "每次 " + MedItem.formatNumber(med.dosePerTime) + " " + med.getSafeUnit();
            for (String time : times) {
                ReminderSlot slot = new ReminderSlot();
                slot.id = tempId++;
                slot.medId = med.id != null ? med.id : 0L;
                slot.prescriptionId = med.prescriptionId != null ? med.prescriptionId : 0L;
                slot.medName = med.name != null && !med.name.isEmpty() ? med.name : "未命名藥品";
                slot.doseText = doseText;
                slot.timing = displayTiming;
                slot.timeHhmm = time;
                slot.enabled = true;
                slots.add(slot);
            }
        }
        slots.sort(Comparator.comparing(s -> s.timeHhmm));
        return slots;
    }

    public static void setPreviewSlotsFromMeds(List<MedItem> meds) {
        previewSlots.clear();
        previewSlots.addAll(buildSlots(meds));
    }

    public static List<ReminderSlot> getPreviewSlots() {
        return new ArrayList<>(previewSlots);
    }

    public static List<String> checkLocalInteractions(List<MedItem> meds) {
        return Collections.emptyList();
    }

    public static boolean hasNotificationPermission(Context context) {
        if (context == null) {
            return false;
        }
        if (Build.VERSION.SDK_INT >= 33) {
            return ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS)
                    == PackageManager.PERMISSION_GRANTED;
        }
        return true;
    }

    public static void ensureNotificationChannel(Context context) {
        if (context == null || Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            return;
        }
        NotificationManager nm = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm == null) {
            return;
        }
        NotificationChannel existing = nm.getNotificationChannel(CHANNEL_ID);
        if (existing != null) {
            return;
        }
        NotificationChannel channel = new NotificationChannel(
                CHANNEL_ID,
                CHANNEL_NAME,
                NotificationManager.IMPORTANCE_HIGH
        );
        channel.setDescription("定時提醒長輩按時核對並服用藥品");
        channel.enableVibration(true);
        channel.enableLights(true);
        nm.createNotificationChannel(channel);
    }

    public static long computeNextTriggerMillis(String timeHhmm, boolean completed, long nowMillis) {
        int hour = 8;
        int minute = 0;
        if (timeHhmm != null && timeHhmm.contains(":")) {
            String[] parts = timeHhmm.trim().split(":");
            if (parts.length == 2) {
                try {
                    hour = Math.max(0, Math.min(23, Integer.parseInt(parts[0])));
                    minute = Math.max(0, Math.min(59, Integer.parseInt(parts[1])));
                } catch (NumberFormatException ignored) {
                }
            }
        }
        Calendar cal = Calendar.getInstance();
        cal.setTimeInMillis(nowMillis);
        cal.set(Calendar.HOUR_OF_DAY, hour);
        cal.set(Calendar.MINUTE, minute);
        cal.set(Calendar.SECOND, 0);
        cal.set(Calendar.MILLISECOND, 0);
        if (completed || cal.getTimeInMillis() <= nowMillis) {
            cal.add(Calendar.DAY_OF_YEAR, 1);
        }
        return cal.getTimeInMillis();
    }

    public static void cancelAllSlotReminders(Context context) {
        if (context == null) {
            return;
        }
        AlarmManager am = (AlarmManager) context.getSystemService(Context.ALARM_SERVICE);
        if (am == null) {
            return;
        }
        for (int i = 0; i < SLOT_KEYS.length; i++) {
            Intent intent = new Intent(context, DoseReminderReceiver.class);
            PendingIntent pi = PendingIntent.getBroadcast(
                    context,
                    SLOT_REQUEST_CODES[i],
                    intent,
                    PendingIntent.FLAG_NO_CREATE | PendingIntent.FLAG_IMMUTABLE
            );
            if (pi != null) {
                am.cancel(pi);
                pi.cancel();
            }
        }
    }

    public static void scheduleSlotReminders(Context context, TodaySchedule schedule) {
        if (context == null) {
            return;
        }
        AppPrefs prefs = new AppPrefs(context);
        SafetyReport safetyReport = prefs.getCachedSafetyReport(prefs.getServerUrl());
        scheduleSlotReminders(context, schedule, safetyReport);
    }

    public static void scheduleSlotReminders(Context context, TodaySchedule schedule, SafetyReport safetyReport) {
        if (context == null) {
            return;
        }
        SmartMedWidgetProvider.updateAllWidgets(context);
        cancelAllSlotReminders(context);
        AppPrefs prefs = new AppPrefs(context);
        if (!prefs.isDoseReminderEnabled() || schedule == null || schedule.slots == null) {
            return;
        }
        ensureNotificationChannel(context);

        AlarmManager am = (AlarmManager) context.getSystemService(Context.ALARM_SERVICE);
        if (am == null) {
            return;
        }

        long nowMillis = System.currentTimeMillis();
        for (TodaySchedule.ScheduleSlot slot : schedule.slots) {
            if (slot == null || slot.totalCount <= 0 || "EMPTY".equalsIgnoreCase(slot.status)) {
                continue;
            }
            int requestCode = requestCodeForSlot(slot.slotKey);
            boolean completed = "COMPLETED".equalsIgnoreCase(slot.status);
            long triggerAt = computeNextTriggerMillis(slot.timeHhmm, completed, nowMillis);

            String slotLabel = slot.labelZh != null && !slot.labelZh.trim().isEmpty()
                    ? slot.labelZh.trim()
                    : TimingMapper.slotKeyToLabelZh(slot.slotKey);
            CriticalMedAlertHelper.NotificationCopy copy =
                    CriticalMedAlertHelper.buildNotificationCopy(slot, slotLabel, safetyReport);

            Intent intent = new Intent(context, DoseReminderReceiver.class);
            intent.putExtra(DoseReminderReceiver.EXTRA_SLOT_KEY, slot.slotKey);
            intent.putExtra(DoseReminderReceiver.EXTRA_SLOT_LABEL, slotLabel);
            intent.putExtra(DoseReminderReceiver.EXTRA_TIME_HHMM, slot.timeHhmm);
            intent.putExtra(DoseReminderReceiver.EXTRA_MED_SUMMARY, copy.body);
            intent.putExtra(DoseReminderReceiver.EXTRA_NOTIFICATION_TITLE, copy.title);
            intent.putExtra(DoseReminderReceiver.EXTRA_HAS_CRITICAL, copy.hasCritical);
            intent.putExtra(DoseReminderReceiver.EXTRA_NOTIFICATION_ID, requestCode);

            PendingIntent pi = PendingIntent.getBroadcast(
                    context,
                    requestCode,
                    intent,
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
            );
            am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pi);
        }
    }

    /**
     * 從本機快取排程重建所有鬧鐘（供手機重開機、時區變更或版本更新後自動呼叫）。
     */
    public static void rescheduleFromCachedSchedule(Context context) {
        if (context == null) {
            return;
        }
        AppPrefs prefs = new AppPrefs(context);
        if (!prefs.isDoseReminderEnabled()) {
            cancelAllSlotReminders(context);
            return;
        }
        TodaySchedule cached = prefs.getCachedSchedule(prefs.getServerUrl());
        if (cached == null) {
            return;
        }
        String todayStr = new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date());
        TodaySchedule effective = todayStr.equals(cached.date)
                ? cached
                : TodaySchedule.resetForDate(cached, todayStr);
        SafetyReport safetyReport = prefs.getCachedSafetyReport(prefs.getServerUrl());
        scheduleSlotReminders(context, effective, safetyReport);
    }

    /**
     * 當單一時段鬧鐘響起後，自動預約隔日同時段提醒，避免長輩未開 App 時次日失靈。
     */
    public static void rescheduleSingleSlotForNextDay(Context context,
                                                      String slotKey,
                                                      String slotLabel,
                                                      String timeHhmm,
                                                      String medSummary,
                                                      int notificationId) {
        rescheduleSingleSlotForNextDay(context, slotKey, slotLabel, timeHhmm, null, medSummary, false, notificationId);
    }

    public static void rescheduleSingleSlotForNextDay(Context context,
                                                      String slotKey,
                                                      String slotLabel,
                                                      String timeHhmm,
                                                      String notificationTitle,
                                                      String medSummary,
                                                      boolean hasCritical,
                                                      int notificationId) {
        if (context == null) {
            return;
        }
        AppPrefs prefs = new AppPrefs(context);
        if (!prefs.isDoseReminderEnabled()) {
            return;
        }
        AlarmManager am = (AlarmManager) context.getSystemService(Context.ALARM_SERVICE);
        if (am == null) {
            return;
        }
        int requestCode = notificationId > 0 ? notificationId : requestCodeForSlot(slotKey);
        long nextTriggerAt = computeNextTriggerMillis(timeHhmm, true, System.currentTimeMillis());

        Intent intent = new Intent(context, DoseReminderReceiver.class);
        intent.putExtra(DoseReminderReceiver.EXTRA_SLOT_KEY, slotKey);
        intent.putExtra(DoseReminderReceiver.EXTRA_SLOT_LABEL, slotLabel);
        intent.putExtra(DoseReminderReceiver.EXTRA_TIME_HHMM, timeHhmm);
        intent.putExtra(DoseReminderReceiver.EXTRA_MED_SUMMARY, medSummary);
        if (notificationTitle != null) {
            intent.putExtra(DoseReminderReceiver.EXTRA_NOTIFICATION_TITLE, notificationTitle);
        }
        intent.putExtra(DoseReminderReceiver.EXTRA_HAS_CRITICAL, hasCritical);
        intent.putExtra(DoseReminderReceiver.EXTRA_NOTIFICATION_ID, requestCode);

        PendingIntent pi = PendingIntent.getBroadcast(
                context,
                requestCode,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );
        am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, nextTriggerAt, pi);
    }

    public static boolean sendTestNotification(Context context) {
        if (context == null || !hasNotificationPermission(context)) {
            return false;
        }
        ensureNotificationChannel(context);

        Intent openAppIntent = new Intent(context, MainActivity.class);
        openAppIntent.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent contentIntent = PendingIntent.getActivity(
                context,
                TEST_NOTIFICATION_ID,
                openAppIntent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );

        String body = "提醒通知設定完成，到了吃藥時間會這樣提醒您。";
        NotificationCompat.Builder builder = new NotificationCompat.Builder(context, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_almanac_pill)
                .setContentTitle("智藥管家提醒測試")
                .setContentText(body)
                .setStyle(new NotificationCompat.BigTextStyle().bigText(body))
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setCategory(NotificationCompat.CATEGORY_REMINDER)
                .setAutoCancel(true)
                .setContentIntent(contentIntent);

        NotificationManager nm = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm != null) {
            nm.notify(TEST_NOTIFICATION_ID, builder.build());
            return true;
        }
        return false;
    }

    private static int requestCodeForSlot(String slotKey) {
        if (slotKey != null) {
            for (int i = 0; i < SLOT_KEYS.length; i++) {
                if (SLOT_KEYS[i].equalsIgnoreCase(slotKey.trim())) {
                    return SLOT_REQUEST_CODES[i];
                }
            }
        }
        return 1005;
    }

    public static String buildSlotMedSummary(TodaySchedule.ScheduleSlot slot, SafetyReport safetyReport) {
        String slotLabel = (slot != null && slot.labelZh != null && !slot.labelZh.trim().isEmpty())
                ? slot.labelZh.trim()
                : TimingMapper.slotKeyToLabelZh(slot != null ? slot.slotKey : null);
        return CriticalMedAlertHelper.buildNotificationCopy(slot, slotLabel, safetyReport).body;
    }
}
