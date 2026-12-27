package com.example.smartmed.reminder;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.UserManager;

import com.example.smartmed.widget.SmartMedWidgetProvider;

/**
 * 手機重新開機、更新版本或時區／時間變更時，自動重生本機用藥提醒鬧鐘並更新桌面小工具。
 */
public class BootCompletedReceiver extends BroadcastReceiver {

    @Override
    public void onReceive(Context context, Intent intent) {
        if (context == null || intent == null) {
            return;
        }
        String action = intent.getAction();
        if (Intent.ACTION_BOOT_COMPLETED.equals(action)
                || Intent.ACTION_MY_PACKAGE_REPLACED.equals(action)
                || Intent.ACTION_TIME_CHANGED.equals(action)
                || Intent.ACTION_TIMEZONE_CHANGED.equals(action)) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                UserManager um = (UserManager) context.getSystemService(Context.USER_SERVICE);
                if (um != null && !um.isUserUnlocked()) {
                    return;
                }
            }
            try {
                ReminderModule.rescheduleFromCachedSchedule(context);
                SmartMedWidgetProvider.updateAllWidgets(context);
            } catch (IllegalStateException ignored) {
                // Direct Boot 尚未解鎖憑證加密儲存區時略過，待使用者解鎖後收到 BOOT_COMPLETED 再重生
            }
        }
    }
}
