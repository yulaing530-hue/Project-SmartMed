package com.example.smartmed;

import android.Manifest;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.MediaStore;
import android.text.TextUtils;
import android.view.View;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.annotation.NonNull;
import androidx.appcompat.app.AlertDialog;
import androidx.core.content.ContextCompat;
import androidx.core.content.FileProvider;

import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.AdherenceSlotRequest;
import com.example.smartmed.model.AdherenceSyncItem;
import com.example.smartmed.model.BugReportRequest;
import com.example.smartmed.model.BugReportResponse;
import com.example.smartmed.model.MedItem;
import com.example.smartmed.model.ProfileDto;
import com.example.smartmed.model.ReminderSlot;
import com.example.smartmed.model.SafetyAlert;
import com.example.smartmed.model.SafetyReport;
import com.example.smartmed.model.ScanResponse;
import com.example.smartmed.model.TodaySchedule;
import com.example.smartmed.network.SmartMedApiClient;
import com.example.smartmed.reminder.ReminderModule;
import com.example.smartmed.util.CrashReportStore;
import com.example.smartmed.util.CriticalMedAlertHelper;
import com.example.smartmed.util.DisplayTextSanitizer;
import com.example.smartmed.util.ImagePreprocessor;
import com.example.smartmed.util.TimingMapper;
import com.example.smartmed.util.TtsHelper;
import com.google.gson.Gson;

import java.io.File;
import java.io.IOException;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * 智藥管家首頁（台灣日曆頁無障礙介面＋今日用藥排程＋離線同步與統一拍藥丸核對入口）。
 */
public class MainActivity extends BaseActivity {

    private File rawPhotoFile;
    private File readyUploadFile;
    private String readyUploadMimeType = "image/jpeg";
    private boolean readyUploadIsTemp = false;

    private AppPrefs appPrefs;
    private SmartMedApiClient apiClient;
    private TtsHelper ttsHelper;
    private final Gson gson = new Gson();
    private final ExecutorService imageExecutor = Executors.newSingleThreadExecutor();

    private TodaySchedule currentSchedule;
    private SafetyReport currentSafetyReport;
    private boolean isUploadingScan = false;
    private boolean isMarkingTaken = false;
    private boolean isSyncingOffline = false;
    private boolean isCrashDialogShowing = false;

    private ConnectivityManager connectivityManager;
    private ConnectivityManager.NetworkCallback networkCallback;
    private boolean networkCallbackRegistered = false;

    private TextView tvAlmanacDay, tvTitle, tvElderGreeting, tvBlurWarning, tvUploadingStatus;
    private TextView tvTodayDate, tvTodayProgress, tvNextMedSummary, tvHomeSafetyBanner;
    private LinearLayout layoutHomeButtons, layoutPreview, layoutUploading;
    private ImageView ivPreview;
    private Button btnScanPrescription, btnHistory, btnCheckPills, btnConfirm, btnRetake, btnSettings;
    private Button btnHomeSpeak, btnMarkTaken, btnNavHome, btnNavScan, btnNavMeds, btnNavSettings;

    private final ActivityResultLauncher<String> notificationPermissionLauncher = registerForActivityResult(
            new ActivityResultContracts.RequestPermission(),
            granted -> {
                appPrefs.setAskedNotificationPermission(true);
                if (granted) {
                    ReminderModule.ensureNotificationChannel(this);
                    if (currentSchedule != null) {
                        ReminderModule.scheduleSlotReminders(this, currentSchedule);
                    }
                }
            }
    );

    private final ActivityResultLauncher<Intent> cameraLauncher = registerForActivityResult(
            new ActivityResultContracts.StartActivityForResult(),
            result -> {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                if (result.getResultCode() == RESULT_OK && rawPhotoFile != null && rawPhotoFile.exists()) {
                    prepareSelectedImage(rawPhotoFile);
                } else {
                    ImagePreprocessor.safeDelete(rawPhotoFile);
                    rawPhotoFile = null;
                    Toast.makeText(this, "已取消拍照", Toast.LENGTH_SHORT).show();
                }
            }
    );

    private final ActivityResultLauncher<String> galleryLauncher = registerForActivityResult(
            new ActivityResultContracts.GetContent(),
            uri -> {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                if (uri != null) {
                    copyGalleryAndPrepare(uri);
                } else {
                    Toast.makeText(this, "尚未選取相片", Toast.LENGTH_SHORT).show();
                }
            }
    );

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        appPrefs = new AppPrefs(this);
        apiClient = new SmartMedApiClient(this);
        ttsHelper = new TtsHelper(this);

        tvAlmanacDay = findViewById(R.id.tv_almanac_day);
        tvTitle = findViewById(R.id.tv_title);
        tvElderGreeting = findViewById(R.id.tv_elder_greeting);
        tvBlurWarning = findViewById(R.id.tv_blur_warning);
        tvUploadingStatus = findViewById(R.id.tv_uploading_status);
        tvTodayDate = findViewById(R.id.tv_today_date);
        tvTodayProgress = findViewById(R.id.tv_today_progress);
        tvNextMedSummary = findViewById(R.id.tv_next_med_summary);
        tvHomeSafetyBanner = findViewById(R.id.tv_home_safety_banner);
        layoutHomeButtons = findViewById(R.id.layout_home_buttons);
        layoutPreview = findViewById(R.id.layout_preview);
        layoutUploading = findViewById(R.id.layout_uploading);
        ivPreview = findViewById(R.id.iv_preview);
        btnScanPrescription = findViewById(R.id.btn_scan_prescription);
        btnHistory = findViewById(R.id.btn_history);
        btnCheckPills = findViewById(R.id.btn_check_pills);
        btnConfirm = findViewById(R.id.btn_confirm);
        btnRetake = findViewById(R.id.btn_retake);
        btnSettings = findViewById(R.id.btn_settings);
        btnHomeSpeak = findViewById(R.id.btn_home_speak);
        btnMarkTaken = findViewById(R.id.btn_mark_taken);
        btnNavHome = findViewById(R.id.btn_nav_home);
        btnNavScan = findViewById(R.id.btn_nav_scan);
        btnNavMeds = findViewById(R.id.btn_nav_meds);
        btnNavSettings = findViewById(R.id.btn_nav_settings);

        btnScanPrescription.setOnClickListener(v -> {
            if (!isUploadingScan) {
                showPhotoSourceChooser();
            }
        });

        btnHistory.setOnClickListener(v ->
                startActivity(new Intent(MainActivity.this, HistoryActivity.class)));

        btnCheckPills.setOnClickListener(v -> launchPillVerify());

        btnSettings.setOnClickListener(v ->
                startActivity(new Intent(MainActivity.this, SettingsFamilyActivity.class)));

        btnNavHome.setOnClickListener(v -> {
            if (!isUploadingScan) {
                resetToHome();
            }
        });
        btnNavScan.setOnClickListener(v -> {
            if (!isUploadingScan) {
                showPhotoSourceChooser();
            }
        });
        btnNavMeds.setOnClickListener(v ->
                startActivity(new Intent(MainActivity.this, HistoryActivity.class)));
        btnNavSettings.setOnClickListener(v ->
                startActivity(new Intent(MainActivity.this, SettingsFamilyActivity.class)));

        btnHomeSpeak.setOnClickListener(v -> speakTodaySummary());
        btnMarkTaken.setOnClickListener(v -> markNextDoseTaken());
        tvHomeSafetyBanner.setOnClickListener(v ->
                startActivity(new Intent(MainActivity.this, HistoryActivity.class)));

        btnRetake.setOnClickListener(v -> {
            if (!isUploadingScan) {
                cleanupTempFiles();
                showPhotoSourceChooser();
            }
        });

        btnConfirm.setOnClickListener(v -> {
            if (isUploadingScan) {
                return;
            }
            if (readyUploadFile != null && readyUploadFile.exists()) {
                startPrescriptionUpload(readyUploadFile, readyUploadMimeType);
            } else {
                Toast.makeText(this, "找不到藥單相片，請重新拍攝。", Toast.LENGTH_SHORT).show();
                resetToHome();
            }
        });

        initConnectivityObserver();
        loadCachedState();
        refreshGreeting();
        refreshTodayCard();
        requestNotificationPermissionIfNeeded();
    }

    @Override
    protected void onStart() {
        super.onStart();
        registerNetworkCallback();
    }

    @Override
    protected void onResume() {
        super.onResume();
        loadCachedState();
        refreshGreeting();
        refreshTodayCard();
        syncWithCloud();
        checkPendingCrashReport();
    }

    private void checkPendingCrashReport() {
        if (isCrashDialogShowing || isFinishing() || isDestroyed()) {
            return;
        }
        String crashLog = CrashReportStore.getPendingCrash(this);
        if (TextUtils.isEmpty(crashLog)) {
            return;
        }
        String crashTime = CrashReportStore.getPendingCrashTime(this);
        isCrashDialogShowing = true;
        new AlertDialog.Builder(this)
                .setTitle("上次使用時發生異常")
                .setMessage("系統已保留精簡錯誤紀錄"
                        + (TextUtils.isEmpty(crashTime) ? "" : "（" + crashTime + "）")
                        + "，是否一鍵回報給開發團隊協助修正？")
                .setCancelable(false)
                .setPositiveButton("一鍵回報", (d, w) -> {
                    isCrashDialogShowing = false;
                    BugReportRequest req = new BugReportRequest();
                    req.category = "crash";
                    req.screenName = "MainActivity";
                    req.description = "應用程式發生未預期閃退（一鍵自動回報）";
                    req.appVersion = "2.0.4";
                    req.deviceModel = Build.MANUFACTURER + " " + Build.MODEL;
                    req.androidSdk = Build.VERSION.RELEASE;
                    req.serverUrl = appPrefs.getServerUrl();
                    req.logExcerpt = crashLog;
                    CrashReportStore.clearPendingCrash(MainActivity.this);
                    apiClient.submitBugReport(appPrefs.getServerUrl(), req, new SmartMedApiClient.BugReportCallback() {
                        @Override
                        public void onSuccess(BugReportResponse response) {
                            if (isFinishing() || isDestroyed()) {
                                return;
                            }
                            Toast.makeText(MainActivity.this, response.messageZh, Toast.LENGTH_LONG).show();
                        }

                        @Override
                        public void onError(String error) {
                            if (isFinishing() || isDestroyed()) {
                                return;
                            }
                            Toast.makeText(MainActivity.this, "回報傳送失敗，稍後可於設定頁手動回報。", Toast.LENGTH_LONG).show();
                        }
                    });
                })
                .setNegativeButton("略過", (d, w) -> {
                    isCrashDialogShowing = false;
                    CrashReportStore.clearPendingCrash(MainActivity.this);
                })
                .show();
    }

    @Override
    protected void onStop() {
        super.onStop();
        unregisterNetworkCallback();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        unregisterNetworkCallback();
        cleanupTempFiles();
        imageExecutor.shutdownNow();
        if (ttsHelper != null) {
            ttsHelper.shutdown();
        }
    }

    private void initConnectivityObserver() {
        connectivityManager = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
        if (connectivityManager == null) {
            return;
        }
        networkCallback = new ConnectivityManager.NetworkCallback() {
            @Override
            public void onAvailable(@NonNull Network network) {
                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) {
                        return;
                    }
                    flushOfflineAdherenceQueue(true);
                });
            }
        };
    }

    private void registerNetworkCallback() {
        if (connectivityManager != null && networkCallback != null && !networkCallbackRegistered) {
            try {
                connectivityManager.registerDefaultNetworkCallback(networkCallback);
                networkCallbackRegistered = true;
            } catch (Exception ignored) {
            }
        }
    }

    private void unregisterNetworkCallback() {
        if (connectivityManager != null && networkCallback != null && networkCallbackRegistered) {
            try {
                connectivityManager.unregisterNetworkCallback(networkCallback);
            } catch (Exception ignored) {
            }
            networkCallbackRegistered = false;
        }
    }

    private void requestNotificationPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT >= 33
                && appPrefs.isDoseReminderEnabled()
                && !appPrefs.hasAskedNotificationPermission()
                && ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) {
            notificationPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS);
        } else if (ReminderModule.hasNotificationPermission(this)) {
            ReminderModule.ensureNotificationChannel(this);
        }
    }

    private void launchPillVerify() {
        String activeSlot = (currentSchedule != null && !TextUtils.isEmpty(currentSchedule.currentSlotKey))
                ? currentSchedule.currentSlotKey
                : "morning";
        Intent intent = new Intent(MainActivity.this, PillVerifyActivity.class);
        intent.putExtra(PillVerifyActivity.EXTRA_SLOT_KEY, activeSlot);
        startActivity(intent);
    }

    private void loadCachedState() {
        String serverUrl = appPrefs.getServerUrl();
        TodaySchedule cached = appPrefs.getCachedSchedule(serverUrl);
        String todayStr = new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date());
        currentSchedule = (cached != null)
                ? (todayStr.equals(cached.date) ? cached : TodaySchedule.resetForDate(cached, todayStr))
                : null;
        currentSafetyReport = appPrefs.getCachedSafetyReport(serverUrl);
    }

    private void syncWithCloud() {
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            return;
        }
        flushOfflineAdherenceQueue(false);

        apiClient.getProfile(serverUrl, new SmartMedApiClient.ProfileCallback() {
            @Override
            public void onSuccess(ProfileDto profile) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                appPrefs.applyProfile(profile);
                refreshGreeting();
            }

            @Override
            public void onError(String error) {
                // 離線或尚未設定完成時保留本地資料
            }
        });

        apiClient.getTodaySchedule(serverUrl, null, new SmartMedApiClient.TodayScheduleCallback() {
            @Override
            public void onSuccess(SmartMedApiClient.TodayScheduleResponse response) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                if (response != null) {
                    if (response.profile != null) {
                        appPrefs.applyProfile(response.profile);
                        refreshGreeting();
                    }
                    if (response.safetyReport != null) {
                        currentSafetyReport = response.safetyReport;
                        appPrefs.saveCachedSafetyReport(serverUrl, response.safetyReport);
                    }
                    if (response.schedule != null) {
                        currentSchedule = response.schedule;
                        appPrefs.saveCachedSchedule(serverUrl, response.schedule);
                        ReminderModule.scheduleSlotReminders(MainActivity.this, response.schedule, currentSafetyReport);
                    }
                    refreshTodayCard();
                }
            }

            @Override
            public void onError(String error) {
                // 保持本機快取排程顯示
            }
        });
    }

    private void flushOfflineAdherenceQueue(boolean alsoRefreshSchedule) {
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl) || isSyncingOffline) {
            return;
        }
        List<AdherenceSyncItem> pending = appPrefs.getOfflineAdherenceQueue(serverUrl);
        if (pending.isEmpty()) {
            return;
        }
        isSyncingOffline = true;
        apiClient.syncAdherence(serverUrl, pending, new SmartMedApiClient.ScheduleCallback() {
            @Override
            public void onSuccess(TodaySchedule schedule) {
                isSyncingOffline = false;
                appPrefs.clearOfflineAdherenceQueue(serverUrl);
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                if (schedule != null) {
                    currentSchedule = schedule;
                    appPrefs.saveCachedSchedule(serverUrl, schedule);
                    ReminderModule.scheduleSlotReminders(MainActivity.this, schedule);
                    refreshTodayCard();
                }
                if (alsoRefreshSchedule) {
                    Toast.makeText(MainActivity.this, "已將離線服藥紀錄同步至雲端。", Toast.LENGTH_SHORT).show();
                }
            }

            @Override
            public void onError(String error) {
                isSyncingOffline = false;
            }
        });
    }

    private void refreshTodayCard() {
        if (tvAlmanacDay != null) {
            tvAlmanacDay.setText(new SimpleDateFormat("d", Locale.TAIWAN).format(new Date()));
        }
        String dateLabel = new SimpleDateFormat("M月d日 EEEE", Locale.TAIWAN).format(new Date());
        tvTodayDate.setText("今日用藥｜" + dateLabel);

        renderSafetyStrip();

        if (currentSchedule != null && currentSchedule.totalScheduled > 0) {
            int total = currentSchedule.totalScheduled;
            int done = Math.min(currentSchedule.takenCount, total);
            tvTodayProgress.setText("今日服藥進度：已完成 " + done + " / " + total + " 份（"
                    + currentSchedule.adherencePct + "%）");
            if (done >= total) {
                tvTodayProgress.setBackgroundResource(R.drawable.bg_banner_teal);
                tvTodayProgress.setTextColor(getColor(R.color.success_green));
                tvNextMedSummary.setText("今日所有時段藥品已全數服用完成，請記得多喝溫開水！");
                return;
            }

            tvTodayProgress.setBackgroundResource(R.drawable.bg_banner_warn);
            tvTodayProgress.setTextColor(getColor(R.color.warn_orange));

            TodaySchedule.ScheduleSlot targetSlot = findActiveOrNextPendingSlot(currentSchedule);
            if (targetSlot != null && targetSlot.meds != null && !targetSlot.meds.isEmpty()) {
                String slotLabel = !TextUtils.isEmpty(targetSlot.labelZh)
                        ? targetSlot.labelZh
                        : TimingMapper.slotKeyToLabelZh(targetSlot.slotKey);
                List<CriticalMedAlertHelper.CriticalMedMatch> slotCritical =
                        CriticalMedAlertHelper.findSlotCriticalMeds(targetSlot, currentSafetyReport);
                StringBuilder sb = new StringBuilder();
                sb.append("本餐應服｜").append(targetSlot.timeHhmm).append(" ").append(slotLabel);
                if (!slotCritical.isEmpty()) {
                    sb.append("【").append(CriticalMedAlertHelper.formatSlotBadgeWarning(slotCritical)).append("】");
                }
                for (TodaySchedule.SlotMedItem med : targetSlot.meds) {
                    String statusZh = TimingMapper.slotStatusToZh(med.status);
                    String purpose = med.getPurposeTag();
                    SafetyAlert critAlert = CriticalMedAlertHelper.findCriticalAlert(med, currentSafetyReport);
                    boolean isTaken = "TAKEN".equalsIgnoreCase(med.status);
                    sb.append("\n• ").append(med.getPrimaryDisplayName()).append("（");
                    if (!purpose.isEmpty()) {
                        sb.append(purpose).append("・");
                    }
                    sb.append(MedItem.formatNumber(med.dosePerTime))
                            .append(" ").append(med.getSafeUnit()).append("・").append(statusZh).append("）");
                    if (critAlert != null) {
                        sb.append("\n  【警告】").append(CriticalMedAlertHelper.formatMedWarningTag(critAlert, isTaken));
                    }
                }
                tvNextMedSummary.setText(sb.toString());
                if (!slotCritical.isEmpty()) {
                    tvTodayProgress.setBackgroundResource(R.drawable.bg_banner_danger);
                    tvTodayProgress.setTextColor(getColor(R.color.danger_red));
                    tvNextMedSummary.setTextColor(getColor(R.color.danger_red));
                } else {
                    tvNextMedSummary.setTextColor(getColor(R.color.text_primary));
                }
            } else {
                tvNextMedSummary.setTextColor(getColor(R.color.text_primary));
                tvNextMedSummary.setText("今日尚有待服藥項目，請點「拍藥丸核對」或「我的藥箱」查看。");
            }
            return;
        }

        // 若尚未有雲端今日排程，查看記憶體預覽是否已有藥品
        List<ReminderSlot> previewSlots = ReminderModule.getPreviewSlots();
        if (previewSlots.isEmpty()) {
            tvTodayProgress.setBackgroundResource(R.drawable.bg_banner_warn);
            tvTodayProgress.setTextColor(getColor(R.color.warn_orange));
            tvTodayProgress.setText("今日進度：尚未建立排程");
            tvNextMedSummary.setText("請先點上方「掃描新藥袋」建立今日用藥提醒。");
        } else {
            tvTodayProgress.setBackgroundResource(R.drawable.bg_banner_warn);
            tvTodayProgress.setTextColor(getColor(R.color.warn_orange));
            tvTodayProgress.setText("今日共有 " + previewSlots.size() + " 次排定提醒");
            ReminderSlot next = previewSlots.get(0);
            tvNextMedSummary.setText("預估下次提醒｜" + next.timeHhmm + "（"
                    + TimingMapper.toDisplayTiming(next.timing, false) + "）\n"
                    + next.medName + "・" + next.doseText);
        }
    }

    private TodaySchedule.ScheduleSlot findActiveOrNextPendingSlot(TodaySchedule schedule) {
        TodaySchedule.ScheduleSlot active = schedule.findSlot(schedule.currentSlotKey);
        if (active != null && active.totalCount > 0 && !"COMPLETED".equalsIgnoreCase(active.status)) {
            return active;
        }
        if (schedule.slots != null) {
            for (TodaySchedule.ScheduleSlot s : schedule.slots) {
                if (s != null && s.totalCount > 0 && !"COMPLETED".equalsIgnoreCase(s.status)) {
                    return s;
                }
            }
        }
        return active;
    }

    private void renderSafetyStrip() {
        if (currentSafetyReport == null || currentSafetyReport.alerts == null || currentSafetyReport.alerts.isEmpty()) {
            tvHomeSafetyBanner.setVisibility(View.GONE);
            return;
        }
        SafetyAlert top = currentSafetyReport.alerts.get(0);
        String layerZh = DisplayTextSanitizer.formatLayerZh(top.layer);
        String title = DisplayTextSanitizer.sanitize(top.titleZh);
        int count = currentSafetyReport.alerts.size();
        String text = (layerZh.isEmpty() ? "用藥安全提醒" : layerZh)
                + "（共 " + count + " 項）：" + title;
        tvHomeSafetyBanner.setText(text);
        if ("CRITICAL".equalsIgnoreCase(currentSafetyReport.overallLevel)
                || "CRITICAL".equalsIgnoreCase(top.severity)) {
            tvHomeSafetyBanner.setBackgroundResource(R.drawable.bg_banner_danger);
            tvHomeSafetyBanner.setTextColor(getColor(R.color.danger_red));
        } else {
            tvHomeSafetyBanner.setBackgroundResource(R.drawable.bg_banner_warn);
            tvHomeSafetyBanner.setTextColor(getColor(R.color.warn_orange));
        }
        tvHomeSafetyBanner.setVisibility(View.VISIBLE);
    }

    private void markNextDoseTaken() {
        if (isMarkingTaken) {
            return;
        }
        if (currentSchedule == null || currentSchedule.totalScheduled == 0) {
            Toast.makeText(this, "目前尚未建立今日用藥排程，請先掃描藥單。", Toast.LENGTH_LONG).show();
            return;
        }
        if (currentSchedule.takenCount >= currentSchedule.totalScheduled) {
            Toast.makeText(this, "今日所有時段已全數服用完成！", Toast.LENGTH_SHORT).show();
            return;
        }

        TodaySchedule.ScheduleSlot targetSlot = findActiveOrNextPendingSlot(currentSchedule);
        final String slotKey = (targetSlot != null && !TextUtils.isEmpty(targetSlot.slotKey))
                ? targetSlot.slotKey
                : (!TextUtils.isEmpty(currentSchedule.currentSlotKey) ? currentSchedule.currentSlotKey : "morning");
        final String dateStr = !TextUtils.isEmpty(currentSchedule.date)
                ? currentSchedule.date
                : new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date());

        List<CriticalMedAlertHelper.CriticalMedMatch> criticalPending =
                CriticalMedAlertHelper.findUnattendedCriticalMeds(targetSlot, currentSafetyReport);
        if (!criticalPending.isEmpty()) {
            boolean hasAllergy = CriticalMedAlertHelper.hasAnyAllergy(criticalPending);
            new AlertDialog.Builder(this)
                    .setTitle(hasAllergy ? "含過敏藥，先不要吃！" : "有危急用藥提醒，先問藥師！")
                    .setMessage(CriticalMedAlertHelper.buildMarkTakenConfirmMessage(targetSlot, currentSafetyReport))
                    .setNegativeButton("先不要吃（取消）", null)
                    .setPositiveButton("我已詢問藥師，仍標記已服藥", (d, w) ->
                            performMarkNextDoseTaken(targetSlot, slotKey, dateStr))
                    .show();
            return;
        }
        performMarkNextDoseTaken(targetSlot, slotKey, dateStr);
    }

    private void performMarkNextDoseTaken(TodaySchedule.ScheduleSlot targetSlot,
                                          String slotKey,
                                          String dateStr) {

        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            recordSlotTakenOffline(serverUrl, targetSlot, slotKey, dateStr);
            return;
        }

        isMarkingTaken = true;
        btnMarkTaken.setEnabled(false);

        AdherenceSlotRequest req = new AdherenceSlotRequest();
        req.slotKey = slotKey;
        req.scheduledDate = dateStr;
        req.status = "TAKEN";
        req.verifiedByPillCheck = false;

        apiClient.markAdherenceSlot(serverUrl, req, new SmartMedApiClient.ScheduleCallback() {
            @Override
            public void onSuccess(TodaySchedule schedule) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                isMarkingTaken = false;
                btnMarkTaken.setEnabled(true);
                if (schedule != null) {
                    currentSchedule = schedule;
                    appPrefs.saveCachedSchedule(serverUrl, schedule);
                    ReminderModule.scheduleSlotReminders(MainActivity.this, schedule);
                }
                refreshTodayCard();
                Toast.makeText(MainActivity.this, "已蓋章記錄本次服藥", Toast.LENGTH_SHORT).show();
                if (appPrefs.isVoiceReminderEnabled() && ttsHelper != null) {
                    ttsHelper.speak("太棒了，已記錄本次服藥");
                }
            }

            @Override
            public void onError(String error) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                isMarkingTaken = false;
                btnMarkTaken.setEnabled(true);
                recordSlotTakenOffline(serverUrl, targetSlot, slotKey, dateStr);
            }
        });
    }

    private void recordSlotTakenOffline(String serverUrl, TodaySchedule.ScheduleSlot targetSlot,
                                        String slotKey, String dateStr) {
        if (targetSlot == null || targetSlot.meds == null || targetSlot.meds.isEmpty()) {
            Toast.makeText(this, "目前無法連線，請稍後再試一次。", Toast.LENGTH_LONG).show();
            return;
        }
        String nowIso = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US).format(new Date());
        List<AdherenceSyncItem> items = new ArrayList<>();
        for (TodaySchedule.SlotMedItem slotMed : targetSlot.meds) {
            if (slotMed == null || slotMed.medId <= 0) {
                continue;
            }
            if (!"TAKEN".equalsIgnoreCase(slotMed.status)) {
                items.add(AdherenceSyncItem.fromSlotMed(slotMed, dateStr, slotKey, "TAKEN", false, nowIso));
                slotMed.status = "TAKEN";
            }
        }
        if (items.isEmpty()) {
            Toast.makeText(this, "本時段藥品已標記完成。", Toast.LENGTH_SHORT).show();
            return;
        }
        targetSlot.takenCount = targetSlot.totalCount;
        targetSlot.status = "COMPLETED";
        currentSchedule.takenCount = Math.min(currentSchedule.totalScheduled, currentSchedule.takenCount + items.size());
        if (currentSchedule.totalScheduled > 0) {
            currentSchedule.adherencePct = (int) Math.round((currentSchedule.takenCount * 100.0) / currentSchedule.totalScheduled);
        }
        appPrefs.saveCachedSchedule(serverUrl, currentSchedule);
        appPrefs.enqueueOfflineAdherence(serverUrl, items);
        ReminderModule.scheduleSlotReminders(this, currentSchedule);
        refreshTodayCard();

        Toast.makeText(this, "已先記錄於本機，恢復連線後將自動同步。", Toast.LENGTH_LONG).show();
        if (appPrefs.isVoiceReminderEnabled() && ttsHelper != null) {
            ttsHelper.speak("已先記錄於本機，恢復連線後會自動同步。");
        }
    }

    private void speakTodaySummary() {
        if (ttsHelper == null) {
            return;
        }
        TodaySchedule.ScheduleSlot targetSlot = currentSchedule != null
                ? findActiveOrNextPendingSlot(currentSchedule)
                : null;
        String warningPrefix = CriticalMedAlertHelper.buildSpeechWarningPrefix(targetSlot, currentSafetyReport);
        StringBuilder sb = new StringBuilder();
        if (!warningPrefix.isEmpty()) {
            sb.append(warningPrefix);
        }
        sb.append(tvElderGreeting.getText()).append("。")
                .append(tvTodayProgress.getText()).append("。")
                .append(tvNextMedSummary.getText());
        ttsHelper.speak(sb.toString());
    }

    private void refreshGreeting() {
        String elderName = appPrefs.getElderName();
        if (elderName != null && !elderName.isEmpty()) {
            tvElderGreeting.setText(elderName + " 您好，祝您用藥平安");
        } else {
            tvElderGreeting.setText("大字體安心用藥助手");
        }
    }

    private void showPhotoSourceChooser() {
        String[] options = {"立即拍照", "從手機相簿選取", "手動輸入藥單（免拍照）"};
        new AlertDialog.Builder(this)
                .setTitle("掃描藥單：選擇方式")
                .setItems(options, (dialog, which) -> {
                    if (which == 0) {
                        openCamera();
                    } else if (which == 1) {
                        galleryLauncher.launch("image/*");
                    } else {
                        Intent manualIntent = new Intent(MainActivity.this, ScanResultActivity.class);
                        manualIntent.putExtra(ScanResultActivity.EXTRA_MANUAL_MODE, true);
                        startActivity(manualIntent);
                    }
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void openCamera() {
        Intent takePictureIntent = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
        try {
            cleanupTempFiles();
            rawPhotoFile = File.createTempFile("smartmed_cam_", ".jpg", getCacheDir());
            Uri photoUri = FileProvider.getUriForFile(
                    this,
                    getPackageName() + ".fileprovider",
                    rawPhotoFile);
            takePictureIntent.putExtra(MediaStore.EXTRA_OUTPUT, photoUri);
            cameraLauncher.launch(takePictureIntent);
        } catch (IOException e) {
            Toast.makeText(this, "無法建立拍照暫存檔，請再試一次。", Toast.LENGTH_SHORT).show();
        } catch (android.content.ActivityNotFoundException e) {
            Toast.makeText(this, "找不到相機應用程式", Toast.LENGTH_LONG).show();
        }
    }

    private void copyGalleryAndPrepare(Uri uri) {
        setPreviewLoadingState(true, "正在讀取相片並檢查清晰度...");
        imageExecutor.execute(() -> {
            try {
                cleanupTempFiles();
                rawPhotoFile = ImagePreprocessor.copyUriToCache(this, uri);
                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) {
                        return;
                    }
                    prepareSelectedImage(rawPhotoFile);
                });
            } catch (Exception e) {
                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) {
                        return;
                    }
                    Toast.makeText(this, "讀取相片失敗，請重新選取其他照片。", Toast.LENGTH_LONG).show();
                    resetToHome();
                });
            }
        });
    }

    private void prepareSelectedImage(File sourceFile) {
        setPreviewLoadingState(true, "正在檢查照片方向與清晰度...");
        boolean compressEnabled = appPrefs.isCompressEnabled();
        imageExecutor.execute(() -> {
            try {
                ImagePreprocessor.ProcessedImage resultImg =
                        ImagePreprocessor.prepareForUpload(this, sourceFile, compressEnabled);
                Bitmap previewBmp = ImagePreprocessor.decodeSampledBitmap(
                        resultImg.file.getAbsolutePath(), 1200, 1200);

                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) {
                        return;
                    }
                    readyUploadFile = resultImg.file;
                    readyUploadMimeType = resultImg.mimeType;
                    readyUploadIsTemp = resultImg.isGeneratedTempFile;

                    setPreviewLoadingState(false, "");
                    if (previewBmp != null) {
                        ivPreview.setImageBitmap(previewBmp);
                    }
                    tvBlurWarning.setVisibility(resultImg.isBlurry ? View.VISIBLE : View.GONE);
                    layoutHomeButtons.setVisibility(View.GONE);
                    layoutPreview.setVisibility(View.VISIBLE);
                    tvTitle.setText("請確認藥單是否清楚");
                    btnConfirm.setText("確認送出辨識");
                });
            } catch (Exception e) {
                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) {
                        return;
                    }
                    Toast.makeText(this, "相片處理失敗，請重新拍攝清楚的照片。", Toast.LENGTH_LONG).show();
                    resetToHome();
                });
            }
        });
    }

    private void setPreviewLoadingState(boolean loading, String statusText) {
        layoutHomeButtons.setVisibility(View.GONE);
        layoutPreview.setVisibility(View.VISIBLE);
        layoutUploading.setVisibility(loading ? View.VISIBLE : View.GONE);
        tvUploadingStatus.setText(statusText);
        btnConfirm.setEnabled(!loading && !isUploadingScan);
        btnRetake.setEnabled(!loading && !isUploadingScan);
        btnConfirm.setText(loading ? "處理中，請稍候..." : "確認送出辨識");
    }

    private void startPrescriptionUpload(File uploadFile, String mimeType) {
        if (isUploadingScan) {
            return;
        }
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            Toast.makeText(this, "尚未設定連線位址，請先到「設定家人」輸入服務位址並測試連線。", Toast.LENGTH_LONG).show();
            return;
        }

        isUploadingScan = true;
        setPreviewLoadingState(true, "正在上傳並辨識藥單，請稍候...");
        apiClient.scanPrescription(serverUrl, uploadFile, mimeType, new SmartMedApiClient.ScanCallback() {
            @Override
            public void onSuccess(ScanResponse response) {
                isUploadingScan = false;
                cleanupTempFiles();
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                resetToHome();
                Intent intent = new Intent(MainActivity.this, ScanResultActivity.class);
                intent.putExtra(ScanResultActivity.EXTRA_SCAN_RESPONSE_JSON, gson.toJson(response));
                startActivity(intent);
            }

            @Override
            public void onError(String error) {
                isUploadingScan = false;
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                setPreviewLoadingState(false, "");
                new AlertDialog.Builder(MainActivity.this)
                        .setTitle("辨識失敗")
                        .setMessage(DisplayTextSanitizer.sanitize(error)
                                + "\n\n提示：可點右上角「設定」檢查雲端服務位址並測試連線。")
                        .setPositiveButton("再試一次", null)
                        .setNegativeButton("回首頁", (d, w) -> {
                            cleanupTempFiles();
                            resetToHome();
                        })
                        .show();
            }
        });
    }

    private void resetToHome() {
        layoutPreview.setVisibility(View.GONE);
        layoutUploading.setVisibility(View.GONE);
        tvBlurWarning.setVisibility(View.GONE);
        layoutHomeButtons.setVisibility(View.VISIBLE);
        tvTitle.setText("智慧用藥小幫手");
        btnConfirm.setEnabled(true);
        btnRetake.setEnabled(true);
        btnConfirm.setText("確認送出辨識");
        ivPreview.setImageDrawable(null);
    }

    private void cleanupTempFiles() {
        if (readyUploadIsTemp && readyUploadFile != null && !readyUploadFile.equals(rawPhotoFile)) {
            ImagePreprocessor.safeDelete(readyUploadFile);
        }
        ImagePreprocessor.safeDelete(rawPhotoFile);
        readyUploadFile = null;
        readyUploadMimeType = "image/jpeg";
        readyUploadIsTemp = false;
        rawPhotoFile = null;
    }
}
