package com.example.smartmed;

import android.os.Bundle;
import android.text.InputFilter;
import android.text.InputType;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import androidx.appcompat.app.AlertDialog;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.PrescriptionRecord;
import com.example.smartmed.model.ReminderSlot;
import com.example.smartmed.model.SafetyReport;
import com.example.smartmed.model.TodaySchedule;
import com.example.smartmed.network.SmartMedApiClient;
import com.example.smartmed.reminder.ReminderModule;
import com.example.smartmed.util.DisplayTextSanitizer;
import com.example.smartmed.util.TtsHelper;
import com.example.smartmed.widget.SmartMedWidgetProvider;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/**
 * 我的用藥紀錄頁面：
 * 1. 我的藥箱分頁：查詢目前進行中的雲端處方箋，支援封存移除。
 * 2. 今日用藥提醒分頁：顯示今日各時段排藥與服藥進度，支援離線快取備援。
 */
public class HistoryActivity extends BaseActivity {

    public static final String EXTRA_OPEN_REMINDER_TAB = "extra_open_reminder_tab";

    private AppPrefs appPrefs;
    private SmartMedApiClient apiClient;
    private TtsHelper ttsHelper;
    private HistoryAdapter adapter;

    private final List<PrescriptionRecord> cachedCloudRecords = new ArrayList<>();
    private TodaySchedule cachedTodaySchedule;
    private SafetyReport cachedSafetyReport;
    private boolean isReminderTab = false;
    private long deletingPrescriptionId = -1L;
    private long reactivatingPrescriptionId = -1L;

    private Button btnTabCloud, btnTabReminders;
    private TextView tvReminderNote, tvEmpty;
    private LinearLayout layoutLoading;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_history);

        appPrefs = new AppPrefs(this);
        apiClient = new SmartMedApiClient(this);
        ttsHelper = new TtsHelper(this);

        Button btnBack = findViewById(R.id.btn_history_back);
        Button btnRefresh = findViewById(R.id.btn_history_refresh);
        btnTabCloud = findViewById(R.id.btn_tab_cloud_history);
        btnTabReminders = findViewById(R.id.btn_tab_reminders);
        tvReminderNote = findViewById(R.id.tv_reminder_note);
        tvEmpty = findViewById(R.id.tv_history_empty);
        layoutLoading = findViewById(R.id.layout_history_loading);
        RecyclerView rvHistory = findViewById(R.id.rv_history);

        adapter = new HistoryAdapter(new HistoryAdapter.OnActionListener() {
            @Override
            public void onSpeak(String text) {
                ttsHelper.speak(text);
            }

            @Override
            public void onArchiveRecord(PrescriptionRecord record) {
                confirmArchiveRecord(record);
            }

            @Override
            public void onReactivateRecord(PrescriptionRecord record) {
                reactivateRecord(record);
            }

            @Override
            public void onEditNickname(PrescriptionRecord record) {
                openNicknamePicker(record);
            }
        });
        rvHistory.setLayoutManager(new LinearLayoutManager(this));
        rvHistory.setAdapter(adapter);

        isReminderTab = getIntent().getBooleanExtra(EXTRA_OPEN_REMINDER_TAB, false);
        cachedTodaySchedule = loadTodaySafeCachedSchedule(appPrefs.getServerUrl());
        cachedSafetyReport = appPrefs.getCachedSafetyReport(appPrefs.getServerUrl());
        adapter.setSafetyReport(cachedSafetyReport);

        btnBack.setOnClickListener(v -> finish());
        btnRefresh.setOnClickListener(v -> refreshAllData());
        btnTabCloud.setOnClickListener(v -> switchTab(false));
        btnTabReminders.setOnClickListener(v -> switchTab(true));

        updateTabStyles();
        refreshAllData();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (ttsHelper != null) {
            ttsHelper.shutdown();
        }
    }

    private void switchTab(boolean reminderTab) {
        this.isReminderTab = reminderTab;
        updateTabStyles();
        renderCurrentTab();
    }

    private void updateTabStyles() {
        if (isReminderTab) {
            btnTabReminders.setBackgroundTintList(android.content.res.ColorStateList.valueOf(getColor(R.color.primary_teal)));
            btnTabReminders.setTextColor(getColor(R.color.white));
            btnTabCloud.setBackgroundTintList(android.content.res.ColorStateList.valueOf(getColor(R.color.primary_teal_light)));
            btnTabCloud.setTextColor(getColor(R.color.primary_teal));
            tvReminderNote.setVisibility(View.VISIBLE);
        } else {
            btnTabCloud.setBackgroundTintList(android.content.res.ColorStateList.valueOf(getColor(R.color.primary_teal)));
            btnTabCloud.setTextColor(getColor(R.color.white));
            btnTabReminders.setBackgroundTintList(android.content.res.ColorStateList.valueOf(getColor(R.color.primary_teal_light)));
            btnTabReminders.setTextColor(getColor(R.color.primary_teal));
            tvReminderNote.setVisibility(View.GONE);
        }
    }

    private void refreshAllData() {
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            layoutLoading.setVisibility(View.GONE);
            cachedTodaySchedule = loadTodaySafeCachedSchedule(serverUrl);
            renderCurrentTab();
            if (!isReminderTab) {
                tvEmpty.setVisibility(View.VISIBLE);
                tvEmpty.setText("尚未設定雲端服務位址，請先至「設定家人」輸入位址並測試連線。");
            }
            return;
        }

        layoutLoading.setVisibility(View.VISIBLE);
        tvEmpty.setVisibility(View.GONE);

        apiClient.listPrescriptions(serverUrl, false, new SmartMedApiClient.HistoryCallback() {
            @Override
            public void onSuccess(List<PrescriptionRecord> records) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                layoutLoading.setVisibility(View.GONE);
                cachedCloudRecords.clear();
                if (records != null) {
                    cachedCloudRecords.addAll(records);
                }
                renderCurrentTab();
            }

            @Override
            public void onError(String error) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                layoutLoading.setVisibility(View.GONE);
                if (!isReminderTab) {
                    adapter.showRecords(new ArrayList<>());
                    tvEmpty.setVisibility(View.VISIBLE);
                    tvEmpty.setText(DisplayTextSanitizer.sanitize(error)
                            + "\n\n請確認網路連線正常，或回首頁點「設定」檢查連線位址。");
                } else {
                    renderCurrentTab();
                }
            }
        });

        apiClient.getTodaySchedule(serverUrl, null, new SmartMedApiClient.TodayScheduleCallback() {
            @Override
            public void onSuccess(SmartMedApiClient.TodayScheduleResponse response) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                if (response != null && response.safetyReport != null) {
                    cachedSafetyReport = response.safetyReport;
                    appPrefs.saveCachedSafetyReport(serverUrl, response.safetyReport);
                    adapter.setSafetyReport(cachedSafetyReport);
                }
                if (response != null && response.schedule != null) {
                    cachedTodaySchedule = response.schedule;
                    appPrefs.saveCachedSchedule(serverUrl, response.schedule);
                    ReminderModule.scheduleSlotReminders(HistoryActivity.this, response.schedule, cachedSafetyReport);
                    if (isReminderTab) {
                        renderCurrentTab();
                    }
                }
            }

            @Override
            public void onError(String error) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                cachedTodaySchedule = loadTodaySafeCachedSchedule(serverUrl);
                if (isReminderTab) {
                    renderCurrentTab();
                }
            }
        });
    }

    private TodaySchedule loadTodaySafeCachedSchedule(String serverUrl) {
        TodaySchedule cached = appPrefs.getCachedSchedule(serverUrl);
        if (cached == null) {
            return null;
        }
        String todayStr = new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date());
        return todayStr.equals(cached.date) ? cached : TodaySchedule.resetForDate(cached, todayStr);
    }

    private void openNicknamePicker(PrescriptionRecord record) {
        if (record == null || record.meds == null || record.meds.isEmpty()) {
            return;
        }
        if (record.meds.size() == 1) {
            showEditNicknameDialog(record.meds.get(0));
            return;
        }
        String[] labels = new String[record.meds.size()];
        for (int i = 0; i < record.meds.size(); i++) {
            com.example.smartmed.model.MedItem m = record.meds.get(i);
            String purpose = m.getPurposeTag();
            labels[i] = purpose.isEmpty()
                    ? m.getPrimaryDisplayName()
                    : (m.getPrimaryDisplayName() + "（" + purpose + "）");
        }
        new AlertDialog.Builder(this)
                .setTitle("選擇要改稱呼的藥品")
                .setItems(labels, (d, which) -> showEditNicknameDialog(record.meds.get(which)))
                .setNegativeButton("取消", null)
                .show();
    }

    private void showEditNicknameDialog(com.example.smartmed.model.MedItem med) {
        if (med == null || med.id == null || med.id <= 0) {
            Toast.makeText(this, "此藥品尚未儲存完成，暫無法修改稱呼。", Toast.LENGTH_SHORT).show();
            return;
        }
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            Toast.makeText(this, "尚未設定雲端服務位址，無法修改稱呼。", Toast.LENGTH_LONG).show();
            return;
        }
        LinearLayout container = new LinearLayout(this);
        container.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) (18 * getResources().getDisplayMetrics().density);
        container.setPadding(pad, pad / 2, pad, pad / 2);

        TextView hint = new TextView(this);
        String defaultName = (med.nameZh != null && !med.nameZh.trim().isEmpty())
                ? med.nameZh.trim()
                : (med.name != null ? med.name.trim() : "");
        hint.setText("原藥名：" + defaultName + "\n留空並儲存即可恢復預設中文藥名。");
        hint.setTextSize(16f);
        hint.setTextColor(getColor(R.color.text_secondary));
        container.addView(hint);

        EditText etNick = new EditText(this);
        etNick.setHint("例如：高血壓藥、飯後胃藥");
        etNick.setText(med.nickname != null ? med.nickname : "");
        etNick.setTextSize(19f);
        etNick.setInputType(InputType.TYPE_CLASS_TEXT);
        etNick.setFilters(new InputFilter[]{new InputFilter.LengthFilter(30)});
        container.addView(etNick);

        new AlertDialog.Builder(this)
                .setTitle("設定長輩慣用稱呼")
                .setView(container)
                .setPositiveButton("儲存稱呼", (d, w) -> {
                    String newNick = etNick.getText().toString().trim();
                    apiClient.updateMedNickname(serverUrl, med.id, newNick, new SmartMedApiClient.UpdateNicknameCallback() {
                        @Override
                        public void onSuccess(SmartMedApiClient.UpdateNicknameResponse response) {
                            if (isFinishing() || isDestroyed()) {
                                return;
                            }
                            if (response.todaySchedule != null) {
                                cachedTodaySchedule = response.todaySchedule;
                                appPrefs.saveCachedSchedule(serverUrl, response.todaySchedule);
                                ReminderModule.scheduleSlotReminders(HistoryActivity.this, response.todaySchedule);
                            }
                            SmartMedWidgetProvider.updateAllWidgets(HistoryActivity.this);
                            Toast.makeText(
                                    HistoryActivity.this,
                                    response.messageZh != null ? response.messageZh : "已更新藥品稱呼。",
                                    Toast.LENGTH_SHORT
                            ).show();
                            refreshAllData();
                        }

                        @Override
                        public void onError(String error) {
                            if (isFinishing() || isDestroyed()) {
                                return;
                            }
                            Toast.makeText(
                                    HistoryActivity.this,
                                    DisplayTextSanitizer.sanitize(error),
                                    Toast.LENGTH_LONG
                            ).show();
                        }
                    });
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void reactivateRecord(PrescriptionRecord record) {
        if (record == null || reactivatingPrescriptionId >= 0 || deletingPrescriptionId >= 0) {
            return;
        }
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            Toast.makeText(this, "尚未設定雲端服務位址，無法重新啟用處方。", Toast.LENGTH_LONG).show();
            return;
        }
        reactivatingPrescriptionId = record.id;
        adapter.setReactivatingRecordId(record.id);

        apiClient.reactivatePrescription(serverUrl, record.id, new SmartMedApiClient.ReactivateCallback() {
            @Override
            public void onSuccess(SmartMedApiClient.ReactivateResponse response) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                reactivatingPrescriptionId = -1L;
                adapter.setReactivatingRecordId(-1L);
                if (response.safetyReport != null) {
                    cachedSafetyReport = response.safetyReport;
                    appPrefs.saveCachedSafetyReport(serverUrl, response.safetyReport);
                    adapter.setSafetyReport(cachedSafetyReport);
                }
                if (response.todaySchedule != null) {
                    cachedTodaySchedule = response.todaySchedule;
                    appPrefs.saveCachedSchedule(serverUrl, response.todaySchedule);
                    ReminderModule.scheduleSlotReminders(HistoryActivity.this, response.todaySchedule, cachedSafetyReport);
                }
                SmartMedWidgetProvider.updateAllWidgets(HistoryActivity.this);
                String msg = (response.messageZh != null && !response.messageZh.trim().isEmpty())
                        ? response.messageZh
                        : "已改從今天起算並排入今日提醒。";
                Toast.makeText(HistoryActivity.this, msg, Toast.LENGTH_SHORT).show();
                refreshAllData();
            }

            @Override
            public void onError(String error) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                reactivatingPrescriptionId = -1L;
                adapter.setReactivatingRecordId(-1L);
                Toast.makeText(HistoryActivity.this, DisplayTextSanitizer.sanitize(error), Toast.LENGTH_LONG).show();
            }
        });
    }

    private void confirmArchiveRecord(PrescriptionRecord record) {
        if (record == null || deletingPrescriptionId >= 0) {
            return;
        }
        String label = record.hospitalName != null && !record.hospitalName.trim().isEmpty()
                ? record.hospitalName.trim()
                : ("處方紀錄 #" + record.id);
        new AlertDialog.Builder(this)
                .setTitle("確認封存移除")
                .setMessage("確定要將「" + label + "」從我的藥箱移除嗎？移除後將不再列入每日提醒。")
                .setPositiveButton("確定移除", (d, w) -> archiveRecord(record.id))
                .setNegativeButton("取消", null)
                .show();
    }

    private void archiveRecord(long prescriptionId) {
        if (deletingPrescriptionId >= 0) {
            return;
        }
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            Toast.makeText(this, "尚未設定雲端服務位址，無法移除紀錄。", Toast.LENGTH_LONG).show();
            return;
        }

        deletingPrescriptionId = prescriptionId;
        adapter.setDeletingRecordId(prescriptionId);

        apiClient.deletePrescription(serverUrl, prescriptionId, new SmartMedApiClient.SimpleCallback() {
            @Override
            public void onSuccess(String message) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                deletingPrescriptionId = -1L;
                adapter.setDeletingRecordId(-1L);
                appPrefs.saveCachedSchedule(serverUrl, null);
                SmartMedWidgetProvider.updateAllWidgets(HistoryActivity.this);
                Toast.makeText(HistoryActivity.this, message, Toast.LENGTH_SHORT).show();
                refreshAllData();
            }

            @Override
            public void onError(String error) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                deletingPrescriptionId = -1L;
                adapter.setDeletingRecordId(-1L);
                Toast.makeText(HistoryActivity.this, DisplayTextSanitizer.sanitize(error), Toast.LENGTH_LONG).show();
            }
        });
    }

    private void renderCurrentTab() {
        if (!isReminderTab) {
            adapter.showRecords(cachedCloudRecords);
            if (cachedCloudRecords.isEmpty()) {
                tvEmpty.setVisibility(View.VISIBLE);
                tvEmpty.setText("藥箱目前沒有使用中的處方紀錄，請先回首頁掃描一張藥單。");
            } else {
                tvEmpty.setVisibility(View.GONE);
            }
        } else {
            if (cachedTodaySchedule != null && cachedTodaySchedule.slots != null && !cachedTodaySchedule.slots.isEmpty()) {
                adapter.showTodayScheduleSlots(cachedTodaySchedule.slots);
                tvEmpty.setVisibility(View.GONE);
                return;
            }
            List<ReminderSlot> slots = ReminderModule.getPreviewSlots();
            if (slots.isEmpty() && !cachedCloudRecords.isEmpty()) {
                slots = ReminderModule.buildSlots(cachedCloudRecords.get(0).meds);
            }
            adapter.showFallbackReminders(slots);
            if (slots.isEmpty()) {
                tvEmpty.setVisibility(View.VISIBLE);
                tvEmpty.setText("尚未產生今日用藥提醒，請先掃描並儲存一張藥單。");
            } else {
                tvEmpty.setVisibility(View.GONE);
            }
        }
    }
}
