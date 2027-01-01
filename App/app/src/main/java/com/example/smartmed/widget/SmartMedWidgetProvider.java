package com.example.smartmed.widget;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.UserManager;
import android.widget.RemoteViews;

import com.example.smartmed.MainActivity;
import com.example.smartmed.PillVerifyActivity;
import com.example.smartmed.R;
import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.SafetyReport;
import com.example.smartmed.model.TodaySchedule;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/**
 * 智藥管家桌面大字小工具：讓長輩不用打開 App 就能看清今日進度與下一餐應服藥品，
 * 並可一鍵跳轉至拍藥丸核對畫面。
 */
public class SmartMedWidgetProvider extends AppWidgetProvider {

    private static final int REQ_OPEN_HOME = 4101;
    private static final int REQ_OPEN_VERIFY = 4102;

    @Override
    public void onUpdate(Context context, AppWidgetManager appWidgetManager, int[] appWidgetIds) {
        if (context == null || appWidgetManager == null || appWidgetIds == null) {
            return;
        }
        for (int appWidgetId : appWidgetIds) {
            updateSingleWidget(context, appWidgetManager, appWidgetId);
        }
    }

    public static void updateAllWidgets(Context context) {
        if (context == null) {
            return;
        }
        Context appCtx = context.getApplicationContext();
        AppWidgetManager mgr = AppWidgetManager.getInstance(appCtx);
        if (mgr == null) {
            return;
        }
        ComponentName component = new ComponentName(appCtx, SmartMedWidgetProvider.class);
        int[] ids = mgr.getAppWidgetIds(component);
        if (ids == null || ids.length == 0) {
            return;
        }
        for (int id : ids) {
            updateSingleWidget(appCtx, mgr, id);
        }
    }

    private static void updateSingleWidget(Context context, AppWidgetManager mgr, int appWidgetId) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
            UserManager um = (UserManager) context.getSystemService(Context.USER_SERVICE);
            if (um != null && !um.isUserUnlocked()) {
                return;
            }
        }
        final SmartMedWidgetFormatter.WidgetState state;
        try {
            AppPrefs prefs = new AppPrefs(context);
            String serverUrl = prefs.getServerUrl();
            String todayStr = new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date());
            TodaySchedule cached = prefs.getCachedSchedule(serverUrl);
            SafetyReport safetyReport = prefs.getCachedSafetyReport(serverUrl);
            state = SmartMedWidgetFormatter.format(
                    prefs.getElderName(),
                    cached,
                    safetyReport,
                    todayStr
            );
        } catch (IllegalStateException ignored) {
            return;
        }

        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.widget_smartmed_today);
        views.setTextViewText(R.id.widget_header_title, state.headerText);
        views.setTextViewText(R.id.widget_progress_badge, state.progressText);
        views.setTextViewText(R.id.widget_next_slot_title, state.nextSlotTitle);
        views.setTextViewText(R.id.widget_next_slot_detail, state.nextSlotDetail);
        views.setTextViewText(R.id.widget_btn_verify, state.actionText);
        if (state.hasCriticalAlert) {
            views.setTextColor(R.id.widget_next_slot_title, context.getColor(R.color.danger_red));
            views.setTextColor(R.id.widget_next_slot_detail, context.getColor(R.color.danger_red));
            views.setInt(R.id.widget_btn_verify, "setBackgroundColor", context.getColor(R.color.danger_red));
        } else {
            views.setTextColor(R.id.widget_next_slot_title, context.getColor(R.color.text_primary));
            views.setTextColor(R.id.widget_next_slot_detail, context.getColor(R.color.text_secondary));
            views.setInt(R.id.widget_btn_verify, "setBackgroundColor", context.getColor(R.color.success_green));
        }

        Intent openHome = new Intent(context, MainActivity.class);
        openHome.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent homePending = PendingIntent.getActivity(
                context,
                REQ_OPEN_HOME,
                openHome,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );
        views.setOnClickPendingIntent(R.id.widget_root, homePending);

        if (state.hasSchedule && !state.allDone && !state.hasCriticalAlert) {
            Intent openVerify = new Intent(context, PillVerifyActivity.class);
            openVerify.putExtra(PillVerifyActivity.EXTRA_SLOT_KEY, state.nextSlotKey);
            openVerify.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            PendingIntent verifyPending = PendingIntent.getActivity(
                    context,
                    REQ_OPEN_VERIFY,
                    openVerify,
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
            );
            views.setOnClickPendingIntent(R.id.widget_btn_verify, verifyPending);
        } else {
            views.setOnClickPendingIntent(R.id.widget_btn_verify, homePending);
        }

        mgr.updateAppWidget(appWidgetId, views);
    }
}
