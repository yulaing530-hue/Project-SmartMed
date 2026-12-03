package com.example.smartmed;

import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.PrescriptionRecord;
import com.example.smartmed.model.ReminderSlot;
import com.example.smartmed.network.SmartMedApiClient;
import com.example.smartmed.reminder.ReminderModule;
import com.example.smartmed.util.TtsHelper;

import java.util.ArrayList;
import java.util.List;

/**
 * 我的用藥紀錄頁面：
 * 1. 雲端紀錄頁籤：向伺服器 GET /history 取得辨識紀錄（無本地資料庫）。
 * 2. 提醒預覽頁籤：展示預留給組員 D 的早/中/晚提醒時間介面。
 */
public class HistoryActivity extends BaseActivity {

    public static final String EXTRA_OPEN_REMINDER_TAB = "extra_open_reminder_tab";

    private AppPrefs appPrefs;
    private SmartMedApiClient apiClient;
    private TtsHelper ttsHelper;
    private HistoryAdapter adapter;

    private final List<PrescriptionRecord> cachedCloudRecords = new ArrayList<>();
    private boolean isReminderTab = false;

    private Button btnTabCloud, btnTabReminders;
    private TextView tvReservedNote, tvEmpty;
    private LinearLayout layoutLoading;
    private RecyclerView rvHistory;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_history);

        appPrefs = new AppPrefs(this);
        apiClient = new SmartMedApiClient();
        ttsHelper = new TtsHelper(this);

        Button btnBack = findViewById(R.id.btn_history_back);
        Button btnRefresh = findViewById(R.id.btn_history_refresh);
        btnTabCloud = findViewById(R.id.btn_tab_cloud_history);
        btnTabReminders = findViewById(R.id.btn_tab_reminders);
        tvReservedNote = findViewById(R.id.tv_reminder_reserved_note);
        tvEmpty = findViewById(R.id.tv_history_empty);
        layoutLoading = findViewById(R.id.layout_history_loading);
        rvHistory = findViewById(R.id.rv_history);

        adapter = new HistoryAdapter(text -> ttsHelper.speak(text));
        rvHistory.setLayoutManager(new LinearLayoutManager(this));
        rvHistory.setAdapter(adapter);

        isReminderTab = getIntent().getBooleanExtra(EXTRA_OPEN_REMINDER_TAB, false);

        btnBack.setOnClickListener(v -> finish());
        btnRefresh.setOnClickListener(v -> loadCloudHistory());
        btnTabCloud.setOnClickListener(v -> switchTab(false));
        btnTabReminders.setOnClickListener(v -> switchTab(true));

        updateTabStyles();
        loadCloudHistory();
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
            tvReservedNote.setVisibility(View.VISIBLE);
        } else {
            btnTabCloud.setBackgroundTintList(android.content.res.ColorStateList.valueOf(getColor(R.color.primary_teal)));
            btnTabCloud.setTextColor(getColor(R.color.white));
            btnTabReminders.setBackgroundTintList(android.content.res.ColorStateList.valueOf(getColor(R.color.primary_teal_light)));
            btnTabReminders.setTextColor(getColor(R.color.primary_teal));
            tvReservedNote.setVisibility(View.GONE);
        }
    }

    private void loadCloudHistory() {
        if (!isReminderTab) {
            layoutLoading.setVisibility(View.VISIBLE);
            tvEmpty.setVisibility(View.GONE);
        }
        apiClient.fetchHistory(appPrefs.getServerUrl(), new SmartMedApiClient.HistoryCallback() {
            @Override
            public void onSuccess(List<PrescriptionRecord> records) {
                layoutLoading.setVisibility(View.GONE);
                cachedCloudRecords.clear();
                if (records != null) {
                    cachedCloudRecords.addAll(records);
                }
                renderCurrentTab();
            }

            @Override
            public void onError(String error) {
                layoutLoading.setVisibility(View.GONE);
                if (!isReminderTab) {
                    adapter.showRecords(new ArrayList<>());
                    tvEmpty.setVisibility(View.VISIBLE);
                    tvEmpty.setText("⚠️ " + error + "\n\n請確認伺服器已啟動，或回首頁點「⚙️ 設定」檢查網址。");
                } else {
                    renderCurrentTab();
                }
            }
        });
    }

    private void renderCurrentTab() {
        if (!isReminderTab) {
            adapter.showRecords(cachedCloudRecords);
            if (cachedCloudRecords.isEmpty()) {
                tvEmpty.setVisibility(View.VISIBLE);
                tvEmpty.setText("雲端目前還沒有藥單紀錄，請先回首頁掃描一張藥單。");
            } else {
                tvEmpty.setVisibility(View.GONE);
            }
        } else {
            List<ReminderSlot> slots = ReminderModule.getPreviewSlots();
            if (slots.isEmpty() && !cachedCloudRecords.isEmpty()) {
                slots = ReminderModule.buildSlots(cachedCloudRecords.get(0).meds);
            }
            adapter.showReminders(slots);
            if (slots.isEmpty()) {
                tvEmpty.setVisibility(View.VISIBLE);
                tvEmpty.setText("尚未產生提醒時間，請先掃描並確認一張藥單。");
            } else {
                tvEmpty.setVisibility(View.GONE);
            }
        }
    }
}
