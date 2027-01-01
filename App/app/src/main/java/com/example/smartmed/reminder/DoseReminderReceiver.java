package com.example.smartmed.reminder;

import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

import androidx.core.app.NotificationCompat;

import com.example.smartmed.MainActivity;
import com.example.smartmed.R;
import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.SafetyReport;
import com.example.smartmed.model.TodaySchedule;
import com.example.smartmed.util.CriticalMedAlertHelper;
import com.example.smartmed.util.TimingMapper;
import com.example.smartmed.widget.SmartMedWidgetProvider;

/**
 * 接收用藥提醒排程廣播，顯示高齡友善的高優先權吃藥通知（含危急過敏藥優先警告）。
 */
public class DoseReminderReceiver extends BroadcastReceiver {

    public static final String EXTRA_SLOT_KEY = "extra_slot_key";
    public static final String EXTRA_SLOT_LABEL = "extra_slot_label";
    public static final String EXTRA_TIME_HHMM = "extra_time_hhmm";
    public static final String EXTRA_MED_SUMMARY = "extra_med_summary";
    public static final String EXTRA_NOTIFICATION_TITLE = "extra_notification_title";
    public static final String EXTRA_HAS_CRITICAL = "extra_has_critical";
    public static final String EXTRA_NOTIFICATION_ID = "extra_notification_id";

    @Override
    public void onReceive(Context context, Intent intent) {
        if (context == null || intent == null) {
            return;
        }
        AppPrefs prefs = new AppPrefs(context);
        if (!prefs.isDoseReminderEnabled()) {
            return;
        }

        String slotKey = intent.getStringExtra(EXTRA_SLOT_KEY);
        String slotLabel = intent.getStringExtra(EXTRA_SLOT_LABEL);
        String timeHhmm = intent.getStringExtra(EXTRA_TIME_HHMM);
        if (slotLabel == null || slotLabel.trim().isEmpty()) {
            slotLabel = TimingMapper.slotKeyToLabelZh(slotKey);
        }
        String notificationTitle = intent.getStringExtra(EXTRA_NOTIFICATION_TITLE);
        String medSummary = intent.getStringExtra(EXTRA_MED_SUMMARY);
        boolean hasCritical = intent.getBooleanExtra(EXTRA_HAS_CRITICAL, false);

        // 觸發當下優先以最新快取排程＋安全報告重組文案，確保過敏藥警示永遠即時且不被省略
        String serverUrl = prefs.getServerUrl();
        TodaySchedule cachedSchedule = prefs.getCachedSchedule(serverUrl);
        SafetyReport cachedSafety = prefs.getCachedSafetyReport(serverUrl);
        if (cachedSchedule != null && slotKey != null) {
            TodaySchedule.ScheduleSlot latestSlot = cachedSchedule.findSlot(slotKey);
            if (latestSlot != null && latestSlot.meds != null && !latestSlot.meds.isEmpty()) {
                CriticalMedAlertHelper.NotificationCopy copy =
                        CriticalMedAlertHelper.buildNotificationCopy(latestSlot, slotLabel, cachedSafety);
                notificationTitle = copy.title;
                medSummary = copy.body;
                hasCritical = copy.hasCritical;
            }
        }

        if (notificationTitle == null || notificationTitle.trim().isEmpty()) {
            notificationTitle = hasCritical
                    ? ("用藥警告（先不要吃，先問藥師）：" + slotLabel)
                    : ("該吃藥囉：" + slotLabel);
        }
        if (medSummary == null || medSummary.trim().isEmpty()) {
            medSummary = "請記得核對藥包後依醫囑按時服藥，並搭配溫開水。";
        }
        int notificationId = intent.getIntExtra(EXTRA_NOTIFICATION_ID, 1001);

        // 先自動續排隔日同時段提醒並刷新桌面小工具，避免通知權限短暫關閉導致次日鬧鐘斷鏈
        ReminderModule.rescheduleSingleSlotForNextDay(
                context, slotKey, slotLabel, timeHhmm, notificationTitle, medSummary, hasCritical, notificationId
        );
        SmartMedWidgetProvider.updateAllWidgets(context);

        if (!ReminderModule.hasNotificationPermission(context)) {
            return;
        }
        ReminderModule.ensureNotificationChannel(context);

        Intent openAppIntent = new Intent(context, MainActivity.class);
        openAppIntent.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent contentIntent = PendingIntent.getActivity(
                context,
                notificationId,
                openAppIntent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );

        NotificationCompat.Builder builder = new NotificationCompat.Builder(context, ReminderModule.CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_almanac_pill)
                .setContentTitle(notificationTitle)
                .setContentText(medSummary)
                .setStyle(new NotificationCompat.BigTextStyle().bigText(medSummary))
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setCategory(hasCritical ? NotificationCompat.CATEGORY_ALARM : NotificationCompat.CATEGORY_REMINDER)
                .setAutoCancel(true)
                .setContentIntent(contentIntent);

        NotificationManager nm = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm != null) {
            nm.notify(notificationId, builder.build());
        }
    }
}
