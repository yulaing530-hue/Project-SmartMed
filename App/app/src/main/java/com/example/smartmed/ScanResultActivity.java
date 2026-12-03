package com.example.smartmed;

import android.content.Intent;
import android.os.Bundle;
import android.text.TextUtils;
import android.view.LayoutInflater;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.TextView;
import android.widget.Toast;

import androidx.appcompat.app.AlertDialog;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.DuplicateAlert;
import com.example.smartmed.model.MedItem;
import com.example.smartmed.model.ScanResponse;
import com.example.smartmed.network.SmartMedApiClient;
import com.example.smartmed.reminder.ReminderModule;
import com.example.smartmed.util.TtsHelper;
import com.google.gson.Gson;

import java.util.ArrayList;
import java.util.List;

/**
 * 藥單辨識結果確認與修改頁面（高齡友善大字體卡片 + 語音朗讀 + 手動新增/修改/刪除）。
 */
public class ScanResultActivity extends BaseActivity {

    public static final String EXTRA_SCAN_RESPONSE_JSON = "extra_scan_response_json";
    private static final String DEFAULT_NOTICE = "成分比對僅供參考，是否重複或有交互作用，請詢問醫師或藥師。";

    private final List<MedItem> medsList = new ArrayList<>();
    private final List<DuplicateAlert> duplicatesList = new ArrayList<>();
    private String noticeText = DEFAULT_NOTICE;
    private String warningText = null;

    private MedCardAdapter adapter;
    private TtsHelper ttsHelper;

    private TextView tvWarningBanner, tvDuplicatesBanner, tvEmptyMeds, tvNotice;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_scan_result);

        ttsHelper = new TtsHelper(this);

        Button btnBack = findViewById(R.id.btn_back);
        Button btnSpeakAll = findViewById(R.id.btn_speak_all);
        Button btnAddMed = findViewById(R.id.btn_add_med);
        Button btnSave = findViewById(R.id.btn_save_prescription);
        tvWarningBanner = findViewById(R.id.tv_warning_banner);
        tvDuplicatesBanner = findViewById(R.id.tv_duplicates_banner);
        tvEmptyMeds = findViewById(R.id.tv_empty_meds);
        tvNotice = findViewById(R.id.tv_notice);
        RecyclerView rvMeds = findViewById(R.id.rv_meds);

        parseIntentData();

        adapter = new MedCardAdapter(medsList, new MedCardAdapter.OnMedActionListener() {
            @Override
            public void onEdit(int position) {
                showEditMedDialog(position);
            }

            @Override
            public void onDelete(int position) {
                confirmDeleteMed(position);
            }

            @Override
            public void onSpeak(MedItem item) {
                ttsHelper.speak(buildSingleMedSpeech(item));
            }

            @Override
            public void onTimingChanged(int position, String newTiming) {
                // 已即時更新在 MedItem 上
            }

            @Override
            public void onViewDetail(MedItem item) {
                openDrugDetail(item);
            }
        });

        rvMeds.setLayoutManager(new LinearLayoutManager(this));
        rvMeds.setAdapter(adapter);

        bindBanners();

        btnBack.setOnClickListener(v -> finish());
        btnSpeakAll.setOnClickListener(v -> ttsHelper.speak(buildFullSpeechSummary()));
        btnAddMed.setOnClickListener(v -> showEditMedDialog(-1));
        btnSave.setOnClickListener(v -> savePrescriptionAndGoHistory());
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (ttsHelper != null) {
            ttsHelper.shutdown();
        }
    }

    private void parseIntentData() {
        String json = getIntent().getStringExtra(EXTRA_SCAN_RESPONSE_JSON);
        if (TextUtils.isEmpty(json)) {
            return;
        }
        ScanResponse response = new Gson().fromJson(json, ScanResponse.class);
        if (response == null) {
            return;
        }
        if (response.meds != null) {
            for (MedItem item : response.meds) {
                if (item.timing == null || item.timing.trim().isEmpty()) {
                    item.timing = "飯後";
                }
                medsList.add(item);
            }
        }
        if (response.duplicates != null) {
            duplicatesList.addAll(response.duplicates);
        }
        warningText = response.warning;
        if (!TextUtils.isEmpty(response.notice)) {
            noticeText = response.notice;
        }
    }

    private void bindBanners() {
        if (!TextUtils.isEmpty(warningText) && !"null".equalsIgnoreCase(warningText)) {
            tvWarningBanner.setVisibility(View.VISIBLE);
            tvWarningBanner.setText("⚠️ 辨識可能有誤，請對照紙本藥單確認：\n" + warningText);
        } else {
            tvWarningBanner.setVisibility(View.GONE);
        }

        if (!duplicatesList.isEmpty()) {
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < duplicatesList.size(); i++) {
                DuplicateAlert dup = duplicatesList.get(i);
                if (i > 0) sb.append("\n");
                String medsJoined = dup.meds != null ? String.join("、", dup.meds) : "";
                sb.append("⚠️ 可能含有重複成分：")
                        .append(dup.ingredient)
                        .append("（").append(medsJoined).append("），請詢問醫師或藥師。");
            }
            tvDuplicatesBanner.setVisibility(View.VISIBLE);
            tvDuplicatesBanner.setText(sb.toString());
        } else {
            tvDuplicatesBanner.setVisibility(View.GONE);
        }

        tvNotice.setText(noticeText);
        tvEmptyMeds.setVisibility(medsList.isEmpty() ? View.VISIBLE : View.GONE);
    }

    private void openDrugDetail(MedItem item) {
        StringBuilder dupText = new StringBuilder();
        if (item != null && item.name != null && !duplicatesList.isEmpty()) {
            for (DuplicateAlert dup : duplicatesList) {
                if (dup.meds != null && dup.meds.contains(item.name)) {
                    if (dupText.length() > 0) {
                        dupText.append("\n");
                    }
                    dupText.append("⚠️ 可能含有重複成分：")
                            .append(dup.ingredient)
                            .append("（").append(String.join("、", dup.meds)).append("）");
                }
            }
        }
        Intent intent = new Intent(this, DrugDetailActivity.class);
        intent.putExtra(DrugDetailActivity.EXTRA_MED_ITEM_JSON, new Gson().toJson(item));
        intent.putExtra(DrugDetailActivity.EXTRA_DUPLICATE_WARNING, dupText.toString());
        startActivity(intent);
    }

    private void confirmDeleteMed(int position) {
        MedItem target = medsList.get(position);
        String name = target.name != null ? target.name : "這顆藥品";
        new AlertDialog.Builder(this)
                .setTitle("確認刪除")
                .setMessage("確定要刪除「" + name + "」嗎？")
                .setPositiveButton("刪除", (d, w) -> {
                    medsList.remove(position);
                    adapter.notifyItemRemoved(position);
                    tvEmptyMeds.setVisibility(medsList.isEmpty() ? View.VISIBLE : View.GONE);
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void showEditMedDialog(int position) {
        boolean isNew = position < 0;
        MedItem editing = isNew ? new MedItem() : medsList.get(position);

        View view = LayoutInflater.from(this).inflate(R.layout.dialog_edit_med, null);
        EditText etName = view.findViewById(R.id.et_med_name);
        EditText etDose = view.findViewById(R.id.et_dose_per_time);
        EditText etUnit = view.findViewById(R.id.et_unit);
        EditText etTimes = view.findViewById(R.id.et_times_per_day);
        EditText etDays = view.findViewById(R.id.et_days);
        RadioGroup rgTiming = view.findViewById(R.id.rg_timing);
        RadioButton rbBefore = view.findViewById(R.id.rb_before_meal);
        RadioButton rbAfter = view.findViewById(R.id.rb_after_meal);
        RadioButton rbBedtime = view.findViewById(R.id.rb_bedtime);
        RadioButton rbAnytime = view.findViewById(R.id.rb_anytime);

        if (!isNew) {
            etName.setText(editing.name);
            etDose.setText(MedItem.formatNumber(editing.dosePerTime));
            etUnit.setText(editing.unit != null ? editing.unit : "");
            etTimes.setText(String.valueOf(editing.timesPerDay));
            etDays.setText(String.valueOf(editing.days));
        } else {
            etDose.setText("1");
            etUnit.setText("錠");
            etTimes.setText("3");
            etDays.setText("3");
        }

        String curTiming = editing.getSafeTiming();
        if ("飯前".equals(curTiming)) {
            rbBefore.setChecked(true);
        } else if ("睡前".equals(curTiming)) {
            rbBedtime.setChecked(true);
        } else if ("不限".equals(curTiming)) {
            rbAnytime.setChecked(true);
        } else {
            rbAfter.setChecked(true);
        }

        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle(isNew ? "手動新增藥品" : "修改藥品資料")
                .setView(view)
                .setPositiveButton("儲存", null)
                .setNegativeButton("取消", null)
                .create();

        dialog.setOnShowListener(d -> {
            Button positive = dialog.getButton(AlertDialog.BUTTON_POSITIVE);
            positive.setOnClickListener(v -> {
                String name = etName.getText().toString().trim();
                if (name.isEmpty()) {
                    etName.setError("請輸入藥品名稱");
                    return;
                }
                double dose;
                int times;
                int days;
                try {
                    dose = Double.parseDouble(etDose.getText().toString().trim());
                    times = Integer.parseInt(etTimes.getText().toString().trim());
                    days = Integer.parseInt(etDays.getText().toString().trim());
                    if (dose <= 0 || times <= 0 || days <= 0) {
                        Toast.makeText(this, "用量、次數與天數需大於 0", Toast.LENGTH_SHORT).show();
                        return;
                    }
                } catch (NumberFormatException e) {
                    Toast.makeText(this, "請輸入正確的數字", Toast.LENGTH_SHORT).show();
                    return;
                }

                String unit = etUnit.getText().toString().trim();
                String selectedTiming = "飯後";
                int checkedId = rgTiming.getCheckedRadioButtonId();
                if (checkedId == R.id.rb_before_meal) {
                    selectedTiming = "飯前";
                } else if (checkedId == R.id.rb_bedtime) {
                    selectedTiming = "睡前";
                } else if (checkedId == R.id.rb_anytime) {
                    selectedTiming = "不限";
                }

                editing.name = name;
                editing.dosePerTime = dose;
                editing.unit = unit.isEmpty() ? null : unit;
                editing.timesPerDay = times;
                editing.days = days;
                editing.timing = selectedTiming;
                editing.recalculateTotal();

                if (isNew) {
                    medsList.add(editing);
                    adapter.notifyItemInserted(medsList.size() - 1);
                } else {
                    adapter.notifyItemChanged(position);
                }
                tvEmptyMeds.setVisibility(medsList.isEmpty() ? View.VISIBLE : View.GONE);
                dialog.dismiss();
            });
        });

        dialog.show();
    }

    private void savePrescriptionAndGoHistory() {
        if (medsList.isEmpty()) {
            Toast.makeText(this, "目前沒有藥品可確認，請先新增或重新拍照", Toast.LENGTH_LONG).show();
            return;
        }
        // 預留給組員 D：依確認後的藥單先在記憶體產生早中晚提醒預覽
        ReminderModule.setPreviewSlotsFromMeds(medsList);

        AppPrefs prefs = new AppPrefs(this);
        new SmartMedApiClient().submitConfirmedPrescription(
                prefs.getServerUrl(),
                medsList,
                new SmartMedApiClient.SimpleCallback() {
                    @Override
                    public void onSuccess(String message) {
                        Toast.makeText(ScanResultActivity.this, message, Toast.LENGTH_SHORT).show();
                        Intent intent = new Intent(ScanResultActivity.this, HistoryActivity.class);
                        intent.putExtra(HistoryActivity.EXTRA_OPEN_REMINDER_TAB, true);
                        startActivity(intent);
                        finish();
                    }

                    @Override
                    public void onError(String error) {
                        Toast.makeText(ScanResultActivity.this, error, Toast.LENGTH_LONG).show();
                    }
                });
    }

    private String buildSingleMedSpeech(MedItem item) {
        String name = item.name != null ? item.name : "藥品";
        String unit = item.getSafeUnit();
        StringBuilder sb = new StringBuilder();
        sb.append(name)
                .append("，").append(item.getSafeTiming())
                .append("，每次 ").append(MedItem.formatNumber(item.dosePerTime)).append(" ").append(unit)
                .append("，一天 ").append(item.timesPerDay).append(" 次")
                .append("，共 ").append(item.days).append(" 天。");
        if (item.isLowConfidence()) {
            sb.append("注意，這顆藥成分不確定，請詢問藥師。");
        }
        return sb.toString();
    }

    private String buildFullSpeechSummary() {
        if (medsList.isEmpty()) {
            return "目前沒有辨識到任何藥品，請對照紙本藥單或重新拍照。";
        }
        StringBuilder sb = new StringBuilder();
        sb.append("這張藥單共有 ").append(medsList.size()).append(" 種藥。");
        if (!TextUtils.isEmpty(warningText) && !"null".equalsIgnoreCase(warningText)) {
            sb.append("注意，系統偵測到藥名和劑量數量可能不一致，請您對照紙本藥單。");
        }
        if (!duplicatesList.isEmpty()) {
            sb.append("提醒您，這張藥單可能含有重複成分，請詢問醫師或藥師。");
        }
        for (int i = 0; i < medsList.size(); i++) {
            sb.append("第 ").append(i + 1).append(" 種，").append(buildSingleMedSpeech(medsList.get(i)));
        }
        return sb.toString();
    }
}
