package com.example.smartmed;

import android.content.Intent;
import android.os.Bundle;
import android.text.Editable;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.view.LayoutInflater;
import android.view.View;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.TextView;
import android.widget.Toast;

import androidx.appcompat.app.AlertDialog;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.DuplicateAlert;
import com.example.smartmed.model.InvolvedMed;
import com.example.smartmed.model.LasaPair;
import com.example.smartmed.model.MedItem;
import com.example.smartmed.model.PrescriptionCreateRequest;
import com.example.smartmed.model.SafetyAlert;
import com.example.smartmed.model.SafetyReport;
import com.example.smartmed.model.ScanResponse;
import com.example.smartmed.model.SplitPackNote;
import com.example.smartmed.network.SmartMedApiClient;
import com.example.smartmed.reminder.ReminderModule;
import com.example.smartmed.util.DisplayTextSanitizer;
import com.example.smartmed.util.PrescriptionDateHelper;
import com.example.smartmed.util.TimingMapper;
import com.example.smartmed.util.TtsHelper;
import com.google.gson.Gson;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.UUID;

/**
 * 藥單辨識結果確認與編修頁面：即時試算四層安全警示、院所與日期編修、嚴重過敏二次確認與雲端儲存。
 */
public class ScanResultActivity extends BaseActivity {

    public static final String EXTRA_SCAN_RESPONSE_JSON = "extra_scan_response_json";
    public static final String EXTRA_MANUAL_MODE = "extra_manual_mode";
    private static final String DEFAULT_NOTICE = "成分比對僅供參考，是否重複或有交互作用，請詢問醫師或藥師。";

    private final List<MedItem> medsList = new ArrayList<>();
    private final List<DuplicateAlert> duplicatesList = new ArrayList<>();
    private final List<LasaPair> lasaPairs = new ArrayList<>();
    private SafetyReport safetyReport;
    private String clinicNhiId;
    private String noticeText = DEFAULT_NOTICE;
    private String warningText = null;

    private AppPrefs appPrefs;
    private SmartMedApiClient apiClient;
    private MedCardAdapter adapter;
    private TtsHelper ttsHelper;
    private final Gson gson = new Gson();

    private boolean isSaving = false;
    private boolean isPreviewingSafety = false;
    private boolean startTodayIfPast = true;
    private boolean suppressStartTodayCheck = false;
    private String pendingSaveIdempotencyKey = null;
    private String pendingSavePayloadSignature = null;

    private EditText etHospitalName, etVisitDate;
    private LinearLayout layoutPastDateNotice;
    private CheckBox cbStartFromToday;
    private TextView tvWarningBanner, tvSafetyReportBanner, tvSplitPackBanner, tvLookalikeBanner;
    private TextView tvDuplicatesBanner, tvEmptyMeds, tvNotice;
    private Button btnRecheckSafety, btnSave;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_scan_result);

        appPrefs = new AppPrefs(this);
        apiClient = new SmartMedApiClient(this);
        ttsHelper = new TtsHelper(this);

        Button btnBack = findViewById(R.id.btn_back);
        Button btnSpeakAll = findViewById(R.id.btn_speak_all);
        Button btnAddMed = findViewById(R.id.btn_add_med);
        btnRecheckSafety = findViewById(R.id.btn_recheck_safety);
        btnSave = findViewById(R.id.btn_save_prescription);

        etHospitalName = findViewById(R.id.et_hospital_name);
        etVisitDate = findViewById(R.id.et_visit_date);
        layoutPastDateNotice = findViewById(R.id.layout_past_date_notice);
        cbStartFromToday = findViewById(R.id.cb_start_from_today);
        tvWarningBanner = findViewById(R.id.tv_warning_banner);
        tvSafetyReportBanner = findViewById(R.id.tv_safety_report_banner);
        tvSplitPackBanner = findViewById(R.id.tv_split_pack_banner);
        tvLookalikeBanner = findViewById(R.id.tv_lookalike_banner);
        tvDuplicatesBanner = findViewById(R.id.tv_duplicates_banner);
        tvEmptyMeds = findViewById(R.id.tv_empty_meds);
        tvNotice = findViewById(R.id.tv_notice);
        RecyclerView rvMeds = findViewById(R.id.rv_meds);

        parseIntentData();

        cbStartFromToday.setOnCheckedChangeListener((buttonView, isChecked) -> {
            if (suppressStartTodayCheck) {
                return;
            }
            startTodayIfPast = isChecked;
            refreshSafetyPreview(false);
        });
        etVisitDate.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {}

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {}

            @Override
            public void afterTextChanged(Editable s) {
                updatePastDateNotice(false);
            }
        });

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
            public void onTimingChanged(int position, String newApiTiming) {
                refreshSafetyPreview(false);
            }

            @Override
            public void onViewDetail(MedItem item) {
                openDrugDetail(item);
            }
        });

        rvMeds.setLayoutManager(new LinearLayoutManager(this));
        rvMeds.setAdapter(adapter);

        bindBanners();
        updatePastDateNotice(true);

        btnBack.setOnClickListener(v -> finish());
        btnSpeakAll.setOnClickListener(v -> ttsHelper.speak(buildFullSpeechSummary()));
        btnAddMed.setOnClickListener(v -> showEditMedDialog(-1));
        btnRecheckSafety.setOnClickListener(v -> refreshSafetyPreview(true));
        btnSave.setOnClickListener(v -> savePrescriptionWithAck(false));

        if (getIntent().getBooleanExtra(EXTRA_MANUAL_MODE, false) && medsList.isEmpty()) {
            etHospitalName.post(() -> {
                if (!isFinishing() && !isDestroyed()) {
                    showEditMedDialog(-1);
                }
            });
        }
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (ttsHelper != null) {
            ttsHelper.shutdown();
        }
    }

    private void parseIntentData() {
        String todayStr = new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date());
        String json = getIntent().getStringExtra(EXTRA_SCAN_RESPONSE_JSON);
        if (TextUtils.isEmpty(json)) {
            etVisitDate.setText(todayStr);
            return;
        }
        ScanResponse response = gson.fromJson(json, ScanResponse.class);
        if (response == null) {
            etVisitDate.setText(todayStr);
            return;
        }
        clinicNhiId = response.clinicNhiId;
        etHospitalName.setText(!TextUtils.isEmpty(response.hospitalName) ? response.hospitalName : "");
        etVisitDate.setText(!TextUtils.isEmpty(response.visitDate) ? response.visitDate : todayStr);

        if (response.meds != null) {
            for (MedItem item : response.meds) {
                if (item == null) {
                    continue;
                }
                if (item.isPrnEffective()) {
                    item.isPrn = true;
                    item.timing = TimingMapper.API_PRN;
                } else {
                    item.timing = TimingMapper.toApiTiming(item.timing);
                }
                medsList.add(item);
            }
        }
        if (response.duplicates != null) {
            duplicatesList.addAll(response.duplicates);
        }
        if (response.lasaPairs != null) {
            lasaPairs.addAll(response.lasaPairs);
        }
        safetyReport = response.safetyReport;
        warningText = response.warning;
        if (!TextUtils.isEmpty(response.notice)) {
            noticeText = DisplayTextSanitizer.sanitize(response.notice);
        }
    }

    private void bindBanners() {
        if (!TextUtils.isEmpty(warningText) && !"null".equalsIgnoreCase(warningText)) {
            tvWarningBanner.setVisibility(View.VISIBLE);
            tvWarningBanner.setText("辨識可能有誤，請對照紙本藥單確認：\n"
                    + DisplayTextSanitizer.sanitize(warningText));
        } else {
            tvWarningBanner.setVisibility(View.GONE);
        }

        // 四層安全警示（依 CRITICAL -> HIGH -> MODERATE 排序並白話淨化）
        if (safetyReport != null && safetyReport.alerts != null && !safetyReport.alerts.isEmpty()) {
            List<SafetyAlert> sorted = new ArrayList<>();
            for (SafetyAlert alert : safetyReport.alerts) {
                if (alert != null) {
                    sorted.add(alert);
                }
            }
            sorted.sort(Comparator.comparingInt(a -> severityRank(a.severity)));

            StringBuilder sb = new StringBuilder();
            sb.append("用藥安全提醒（目前等級：")
                    .append(DisplayTextSanitizer.formatSeverityZh(safetyReport.overallLevel))
                    .append("）");
            for (SafetyAlert alert : sorted) {
                if (alert == null) continue;
                String layerZh = DisplayTextSanitizer.formatLayerZh(alert.layer);
                String sevZh = DisplayTextSanitizer.formatSeverityZh(alert.severity);
                String title = DisplayTextSanitizer.sanitize(alert.titleZh);
                String detail = DisplayTextSanitizer.sanitize(alert.detailZh);
                String action = DisplayTextSanitizer.sanitize(alert.actionZh);

                sb.append("\n\n• [").append(sevZh).append("] ");
                if (!layerZh.isEmpty()) {
                    sb.append(layerZh).append("：");
                }
                sb.append(title);
                if (!detail.isEmpty()) {
                    sb.append("\n  ").append(detail);
                }
                if (!action.isEmpty()) {
                    sb.append("\n  建議：").append(action);
                }
            }
            tvSafetyReportBanner.setText(sb.toString());
            if ("CRITICAL".equalsIgnoreCase(safetyReport.overallLevel)
                    || (safetyReport.counts != null && safetyReport.counts.critical > 0)) {
                tvSafetyReportBanner.setBackgroundResource(R.drawable.bg_banner_danger);
                tvSafetyReportBanner.setTextColor(getColor(R.color.danger_red));
            } else {
                tvSafetyReportBanner.setBackgroundResource(R.drawable.bg_banner_warn);
                tvSafetyReportBanner.setTextColor(getColor(R.color.warn_orange));
            }
            tvSafetyReportBanner.setVisibility(View.VISIBLE);
        } else {
            tvSafetyReportBanner.setVisibility(View.GONE);
        }

        // 拆包說明
        if (safetyReport != null && safetyReport.splitPackNotes != null && !safetyReport.splitPackNotes.isEmpty()) {
            StringBuilder sp = new StringBuilder("診所拆包服藥提醒：");
            for (SplitPackNote note : safetyReport.splitPackNotes) {
                if (note == null) continue;
                String line = DisplayTextSanitizer.sanitize(note.noteZh);
                if (!line.isEmpty()) {
                    sp.append("\n• ").append(line);
                }
            }
            tvSplitPackBanner.setText(sp.toString());
            tvSplitPackBanner.setVisibility(View.VISIBLE);
        } else {
            tvSplitPackBanner.setVisibility(View.GONE);
        }

        // 外觀相似提醒
        if (!lasaPairs.isEmpty()) {
            StringBuilder lp = new StringBuilder("外觀相似藥品提醒：");
            for (LasaPair pair : lasaPairs) {
                if (pair == null) continue;
                lp.append("\n• ");
                if (!TextUtils.isEmpty(pair.warningZh)) {
                    lp.append(DisplayTextSanitizer.sanitize(pair.warningZh));
                } else {
                    lp.append(pair.medA).append(" 與 ").append(pair.medB).append(" 外觀相近，請留意刻字。");
                }
            }
            tvLookalikeBanner.setText(lp.toString());
            tvLookalikeBanner.setVisibility(View.VISIBLE);
        } else {
            tvLookalikeBanner.setVisibility(View.GONE);
        }

        // 若無四層安全報告但有同單重複成分
        if ((safetyReport == null || safetyReport.alerts == null || safetyReport.alerts.isEmpty())
                && !duplicatesList.isEmpty()) {
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < duplicatesList.size(); i++) {
                DuplicateAlert dup = duplicatesList.get(i);
                if (i > 0) sb.append("\n");
                String medsJoined = dup.meds != null ? String.join("、", dup.meds) : "";
                sb.append("可能含有重複成分：")
                        .append(DisplayTextSanitizer.sanitize(dup.ingredient))
                        .append("（").append(medsJoined).append("），請詢問醫師或藥師。");
            }
            tvDuplicatesBanner.setVisibility(View.VISIBLE);
            tvDuplicatesBanner.setText(sb.toString());
        } else {
            tvDuplicatesBanner.setVisibility(View.GONE);
        }

        if (safetyReport != null && !TextUtils.isEmpty(safetyReport.disclaimerZh)) {
            tvNotice.setText(DisplayTextSanitizer.sanitize(safetyReport.disclaimerZh));
        } else {
            tvNotice.setText(noticeText);
        }
        tvEmptyMeds.setVisibility(medsList.isEmpty() ? View.VISIBLE : View.GONE);
    }

    private static int severityRank(String severity) {
        if ("CRITICAL".equalsIgnoreCase(severity)) return 0;
        if ("HIGH".equalsIgnoreCase(severity)) return 1;
        if ("MODERATE".equalsIgnoreCase(severity)) return 2;
        return 3;
    }

    private void openDrugDetail(MedItem item) {
        StringBuilder dupText = new StringBuilder();
        if (item != null && item.name != null && !duplicatesList.isEmpty()) {
            for (DuplicateAlert dup : duplicatesList) {
                if (dup.meds != null && dup.meds.contains(item.name)) {
                    if (dupText.length() > 0) {
                        dupText.append("\n");
                    }
                    dupText.append("可能含有重複成分：")
                            .append(DisplayTextSanitizer.sanitize(dup.ingredient))
                            .append("（").append(String.join("、", dup.meds)).append("）");
                }
            }
        }

        List<SafetyAlert> relevantAlerts = new ArrayList<>();
        if (safetyReport != null && safetyReport.alerts != null && item != null) {
            for (SafetyAlert alert : safetyReport.alerts) {
                if (alert == null) continue;
                boolean matchesMed = false;
                if (alert.involvedMeds != null) {
                    for (InvolvedMed im : alert.involvedMeds) {
                        if (im != null && !TextUtils.isEmpty(im.medName)
                                && !TextUtils.isEmpty(item.name)
                                && im.medName.equalsIgnoreCase(item.name)) {
                            matchesMed = true;
                            break;
                        }
                    }
                }
                if (matchesMed || (alert.involvedMeds == null || alert.involvedMeds.isEmpty())) {
                    relevantAlerts.add(alert);
                }
            }
        }

        Intent intent = new Intent(this, DrugDetailActivity.class);
        intent.putExtra(DrugDetailActivity.EXTRA_MED_ITEM_JSON, gson.toJson(item));
        intent.putExtra(DrugDetailActivity.EXTRA_DUPLICATE_WARNING, dupText.toString());
        if (!relevantAlerts.isEmpty()) {
            intent.putExtra(DrugDetailActivity.EXTRA_SAFETY_ALERTS_JSON, gson.toJson(relevantAlerts));
        }
        startActivity(intent);
    }

    private void confirmDeleteMed(int position) {
        if (position < 0 || position >= medsList.size()) {
            return;
        }
        MedItem target = medsList.get(position);
        String name = target.name != null ? target.name : "這顆藥品";
        new AlertDialog.Builder(this)
                .setTitle("確認刪除")
                .setMessage("確定要刪除「" + name + "」嗎？")
                .setPositiveButton("刪除", (d, w) -> {
                    medsList.remove(position);
                    adapter.notifyItemRemoved(position);
                    tvEmptyMeds.setVisibility(medsList.isEmpty() ? View.VISIBLE : View.GONE);
                    updatePastDateNotice(false);
                    refreshSafetyPreview(false);
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void showEditMedDialog(int position) {
        boolean isNew = position < 0;
        MedItem editing = isNew ? new MedItem() : medsList.get(position);

        View view = LayoutInflater.from(this).inflate(R.layout.dialog_edit_med, null);
        EditText etName = view.findViewById(R.id.et_med_name);
        EditText etNickname = view.findViewById(R.id.et_med_nickname);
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
            etNickname.setText(editing.nickname != null ? editing.nickname : "");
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
        if (TimingMapper.DISPLAY_AC.equals(curTiming)) {
            rbBefore.setChecked(true);
        } else if (TimingMapper.DISPLAY_HS.equals(curTiming)) {
            rbBedtime.setChecked(true);
        } else if (TimingMapper.DISPLAY_PRN.equals(curTiming)) {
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

                String apiTiming = TimingMapper.API_PC;
                boolean isPrn = false;
                int checkedId = rgTiming.getCheckedRadioButtonId();
                if (checkedId == R.id.rb_before_meal) {
                    apiTiming = TimingMapper.API_AC;
                } else if (checkedId == R.id.rb_bedtime) {
                    apiTiming = TimingMapper.API_HS;
                } else if (checkedId == R.id.rb_anytime) {
                    apiTiming = TimingMapper.API_PRN;
                    isPrn = true;
                }

                double dose;
                int times;
                int days;
                try {
                    dose = Double.parseDouble(etDose.getText().toString().trim());
                    times = Integer.parseInt(etTimes.getText().toString().trim());
                    days = Integer.parseInt(etDays.getText().toString().trim());
                } catch (NumberFormatException e) {
                    Toast.makeText(this, "用量、次數與天數請輸入正確的數字", Toast.LENGTH_SHORT).show();
                    return;
                }

                if (dose <= 0) {
                    etDose.setError("每次用量需大於 0");
                    return;
                }
                if (days < 1 || days > 180) {
                    etDays.setError("天數需介於 1 至 180 天");
                    return;
                }
                if (isPrn) {
                    if (times < 0 || times > 12) {
                        etTimes.setError("每日次數需介於 0 至 12 次");
                        return;
                    }
                } else {
                    if (times < 1 || times > 12) {
                        etTimes.setError("每日次數需介於 1 至 12 次（若為需要才吃請選「必要時」）");
                        return;
                    }
                }

                String unit = etUnit.getText().toString().trim();
                String nickname = etNickname.getText().toString().trim();
                editing.name = name;
                editing.nickname = nickname;
                editing.displayName = !nickname.isEmpty() ? nickname : null;
                editing.dosePerTime = dose;
                editing.unit = unit.isEmpty() ? null : unit;
                editing.timesPerDay = times;
                editing.days = days;
                editing.timing = apiTiming;
                editing.isPrn = isPrn;
                editing.recalculateTotal();

                if (isNew) {
                    medsList.add(editing);
                    adapter.notifyItemInserted(medsList.size() - 1);
                } else {
                    adapter.notifyItemChanged(position);
                }
                tvEmptyMeds.setVisibility(medsList.isEmpty() ? View.VISIBLE : View.GONE);
                dialog.dismiss();
                updatePastDateNotice(false);
                refreshSafetyPreview(false);
            });
        });

        dialog.show();
    }

    private void updatePastDateNotice(boolean resetDefault) {
        if (layoutPastDateNotice == null || cbStartFromToday == null) {
            return;
        }
        String visitDate = etVisitDate.getText().toString().trim();
        String todayStr = PrescriptionDateHelper.todayIso();
        boolean wasVisible = layoutPastDateNotice.getVisibility() == View.VISIBLE;
        if (PrescriptionDateHelper.isPrescriptionExpired(visitDate, medsList, todayStr)) {
            if (resetDefault || !wasVisible) {
                startTodayIfPast = true;
            }
            String shownDate = PrescriptionDateHelper.normalizeIsoDate(visitDate, visitDate);
            suppressStartTodayCheck = true;
            cbStartFromToday.setChecked(startTodayIfPast);
            cbStartFromToday.setText("這張藥單日期已過（" + shownDate + "），改從今天起算以排入今日服藥與核對");
            suppressStartTodayCheck = false;
            layoutPastDateNotice.setVisibility(View.VISIBLE);
        } else {
            startTodayIfPast = false;
            layoutPastDateNotice.setVisibility(View.GONE);
        }
    }

    private PrescriptionCreateRequest buildPrescriptionRequest(boolean acknowledgeCriticalAlerts) {
        String hospital = etHospitalName.getText().toString().trim();
        if (hospital.isEmpty()) {
            hospital = "本次藥單";
        }
        String todayStr = PrescriptionDateHelper.todayIso();
        String visitDate = etVisitDate.getText().toString().trim();
        if (visitDate.isEmpty()) {
            visitDate = todayStr;
        }
        String effectiveStartDate = PrescriptionDateHelper.resolveEffectiveStartDate(
                visitDate, medsList, todayStr, startTodayIfPast
        );
        return PrescriptionCreateRequest.fromMedItems(
                hospital,
                clinicNhiId,
                visitDate,
                effectiveStartDate,
                "",
                noticeText,
                acknowledgeCriticalAlerts,
                medsList
        );
    }

    private boolean validateAllMedsBeforeSubmit() {
        if (medsList.isEmpty()) {
            Toast.makeText(this, "目前沒有藥品可檢查，請先新增或重新拍照。", Toast.LENGTH_LONG).show();
            return false;
        }
        for (int i = 0; i < medsList.size(); i++) {
            MedItem m = medsList.get(i);
            String label = !TextUtils.isEmpty(m.name) ? m.name : ("第 " + (i + 1) + " 顆藥品");
            if (m.dosePerTime <= 0) {
                Toast.makeText(this, label + " 的每次用量需大於 0。", Toast.LENGTH_LONG).show();
                return false;
            }
            if (m.days < 1 || m.days > 180) {
                Toast.makeText(this, label + " 的天數需介於 1 至 180 天。", Toast.LENGTH_LONG).show();
                return false;
            }
            boolean isPrn = m.isPrnEffective();
            if (isPrn) {
                if (m.timesPerDay < 0 || m.timesPerDay > 12) {
                    Toast.makeText(this, label + " 的每日次數需介於 0 至 12 次。", Toast.LENGTH_LONG).show();
                    return false;
                }
            } else {
                if (m.timesPerDay < 1 || m.timesPerDay > 12) {
                    Toast.makeText(this, label + " 的每日次數需介於 1 至 12 次。", Toast.LENGTH_LONG).show();
                    return false;
                }
            }
        }
        return true;
    }

    private void refreshSafetyPreview(boolean showToastOnSuccess) {
        if (medsList.isEmpty() || isPreviewingSafety) {
            bindBanners();
            return;
        }
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            if (showToastOnSuccess) {
                Toast.makeText(this, "尚未設定雲端服務位址，暫時無法試算用藥安全。", Toast.LENGTH_SHORT).show();
            }
            return;
        }
        if (!validateAllMedsBeforeSubmit()) {
            return;
        }

        isPreviewingSafety = true;
        btnRecheckSafety.setEnabled(false);
        btnRecheckSafety.setText("安全檢查中...");

        PrescriptionCreateRequest req = buildPrescriptionRequest(false);
        apiClient.previewPrescriptionSafety(serverUrl, req, new SmartMedApiClient.PreviewSafetyCallback() {
            @Override
            public void onSuccess(SmartMedApiClient.PreviewSafetyResponse response) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                isPreviewingSafety = false;
                btnRecheckSafety.setEnabled(true);
                btnRecheckSafety.setText("重新檢查安全");

                if (response != null) {
                    if (response.meds != null && !response.meds.isEmpty()) {
                        medsList.clear();
                        medsList.addAll(response.meds);
                        adapter.notifyDataSetChanged();
                    }
                    if (response.safetyReport != null) {
                        safetyReport = response.safetyReport;
                    }
                    lasaPairs.clear();
                    if (response.lasaPairs != null) {
                        lasaPairs.addAll(response.lasaPairs);
                    }
                    bindBanners();
                    if (showToastOnSuccess) {
                        Toast.makeText(ScanResultActivity.this, "已更新用藥安全檢查結果。", Toast.LENGTH_SHORT).show();
                    }
                }
            }

            @Override
            public void onError(String error) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                isPreviewingSafety = false;
                btnRecheckSafety.setEnabled(true);
                btnRecheckSafety.setText("重新檢查安全");
                if (showToastOnSuccess) {
                    Toast.makeText(ScanResultActivity.this, DisplayTextSanitizer.sanitize(error), Toast.LENGTH_LONG).show();
                }
            }
        });
    }

    private void savePrescriptionWithAck(boolean acknowledgeCriticalAlerts) {
        if (isSaving || !validateAllMedsBeforeSubmit()) {
            return;
        }

        ReminderModule.setPreviewSlotsFromMeds(medsList);
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            Toast.makeText(this, "尚未設定雲端服務位址，請先到「設定家人」輸入位址並測試連線。", Toast.LENGTH_LONG).show();
            return;
        }

        isSaving = true;
        btnSave.setEnabled(false);
        btnSave.setText("儲存中，請稍候...");

        final boolean savedFromToday = PrescriptionDateHelper.isPrescriptionExpired(
                etVisitDate.getText().toString().trim(),
                medsList,
                PrescriptionDateHelper.todayIso()
        ) && startTodayIfPast;
        PrescriptionCreateRequest req = buildPrescriptionRequest(acknowledgeCriticalAlerts);
        String payloadSig = gson.toJson(req);
        if (pendingSaveIdempotencyKey == null || !payloadSig.equals(pendingSavePayloadSignature)) {
            pendingSaveIdempotencyKey = UUID.randomUUID().toString();
            pendingSavePayloadSignature = payloadSig;
        }
        apiClient.createPrescription(serverUrl, req, pendingSaveIdempotencyKey, new SmartMedApiClient.CreatePrescriptionCallback() {
            @Override
            public void onSuccess(SmartMedApiClient.CreatePrescriptionResponse response) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                isSaving = false;
                pendingSaveIdempotencyKey = null;
                pendingSavePayloadSignature = null;
                btnSave.setEnabled(true);
                btnSave.setText("確認沒錯，儲存到用藥紀錄");

                if (response != null) {
                    if (response.todaySchedule != null) {
                        appPrefs.saveCachedSchedule(serverUrl, response.todaySchedule);
                        ReminderModule.scheduleSlotReminders(ScanResultActivity.this, response.todaySchedule);
                    }
                    if (response.safetyReport != null) {
                        appPrefs.saveCachedSafetyReport(serverUrl, response.safetyReport);
                    }
                }
                Toast.makeText(
                        ScanResultActivity.this,
                        savedFromToday ? "已改從今天起算並存入我的藥箱！" : "已安全存入我的藥箱！",
                        Toast.LENGTH_SHORT
                ).show();
                Intent intent = new Intent(ScanResultActivity.this, HistoryActivity.class);
                intent.putExtra(HistoryActivity.EXTRA_OPEN_REMINDER_TAB, true);
                startActivity(intent);
                finish();
            }

            @Override
            public void onCriticalConflict(SafetyReport conflictReport, String message) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                isSaving = false;
                btnSave.setEnabled(true);
                btnSave.setText("確認沒錯，儲存到用藥紀錄");

                if (conflictReport != null) {
                    safetyReport = conflictReport;
                    bindBanners();
                }
                showCriticalAllergyDialog(conflictReport, message);
            }

            @Override
            public void onError(String error) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                isSaving = false;
                btnSave.setEnabled(true);
                btnSave.setText("確認沒錯，儲存到用藥紀錄");
                Toast.makeText(ScanResultActivity.this, DisplayTextSanitizer.sanitize(error), Toast.LENGTH_LONG).show();
            }
        });
    }

    private void showCriticalAllergyDialog(SafetyReport conflictReport, String fallbackMessage) {
        StringBuilder msg = new StringBuilder();
        msg.append("系統發現這張藥單可能與您登記的過敏體質相衝突，建議先暫停服藥並向開立醫師或藥師確認：\n");

        List<SafetyAlert> criticalAlerts = new ArrayList<>();
        int otherAlertCount = 0;
        if (conflictReport != null && conflictReport.alerts != null) {
            for (SafetyAlert alert : conflictReport.alerts) {
                if (alert == null) continue;
                boolean isCritical = "CRITICAL".equalsIgnoreCase(alert.severity)
                        || "L4_ALLERGY".equalsIgnoreCase(alert.layer);
                if (isCritical) {
                    criticalAlerts.add(alert);
                } else {
                    otherAlertCount++;
                }
            }
        }

        if (!criticalAlerts.isEmpty()) {
            for (SafetyAlert alert : criticalAlerts) {
                msg.append("\n• ").append(DisplayTextSanitizer.sanitize(alert.titleZh));
                String detail = DisplayTextSanitizer.sanitize(alert.detailZh);
                if (!detail.isEmpty()) {
                    msg.append("\n  ").append(detail);
                }
            }
        } else if (conflictReport != null && conflictReport.alerts != null && !conflictReport.alerts.isEmpty()) {
            SafetyAlert first = conflictReport.alerts.get(0);
            if (first != null) {
                msg.append("\n• ").append(DisplayTextSanitizer.sanitize(first.titleZh));
                String detail = DisplayTextSanitizer.sanitize(first.detailZh);
                if (!detail.isEmpty()) {
                    msg.append("\n  ").append(detail);
                }
                otherAlertCount = Math.max(0, conflictReport.alerts.size() - 1);
            }
        } else if (!TextUtils.isEmpty(fallbackMessage)) {
            msg.append("\n• ").append(DisplayTextSanitizer.sanitize(fallbackMessage));
        }

        if (otherAlertCount > 0) {
            msg.append("\n\n（另有 ").append(otherAlertCount).append(" 項交互作用或高齡提醒，可返回結果頁查看）");
        }

        int padH = Math.round(24 * getResources().getDisplayMetrics().density);
        int padV = Math.round(12 * getResources().getDisplayMetrics().density);
        android.widget.ScrollView scrollView = new android.widget.ScrollView(this);
        scrollView.setFillViewport(false);
        TextView bodyView = new TextView(this);
        bodyView.setText(msg.toString());
        bodyView.setTextSize(17f);
        bodyView.setTextColor(getColor(R.color.text_primary));
        bodyView.setLineSpacing(4f * getResources().getDisplayMetrics().density, 1f);
        bodyView.setPadding(padH, padV, padH, padV);
        scrollView.addView(bodyView);

        new AlertDialog.Builder(this)
                .setTitle("請先與醫師或藥師確認")
                .setView(scrollView)
                .setNegativeButton("先不儲存，返回檢查", null)
                .setPositiveButton("已向醫師確認，仍要儲存", (d, w) -> savePrescriptionWithAck(true))
                .setCancelable(false)
                .show();
    }

    private String buildSingleMedSpeech(MedItem item) {
        String name = item.getPrimaryDisplayName();
        String purpose = item.getPurposeTag();
        String unit = item.getSafeUnit();
        String timesPart = TimingMapper.formatTimesPerDayZh(item.timesPerDay, item.timing, item.isPrn);
        StringBuilder sb = new StringBuilder();
        sb.append(name);
        if (!purpose.isEmpty()) {
            sb.append("，用途是").append(purpose);
        }
        sb.append("，").append(item.getSafeTiming())
                .append("，每次 ").append(MedItem.formatNumber(item.dosePerTime)).append(" ").append(unit)
                .append("，").append(timesPart)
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
        if (safetyReport != null && !TextUtils.isEmpty(safetyReport.ttsSummaryZh)) {
            sb.append(DisplayTextSanitizer.sanitize(safetyReport.ttsSummaryZh)).append("。");
        } else {
            if (!TextUtils.isEmpty(warningText) && !"null".equalsIgnoreCase(warningText)) {
                sb.append("注意，系統偵測到藥名和劑量數量可能不一致，請您對照紙本藥單。");
            }
            if (!duplicatesList.isEmpty()) {
                sb.append("提醒您，這張藥單可能含有重複成分，請詢問醫師或藥師。");
            }
        }
        for (int i = 0; i < medsList.size(); i++) {
            sb.append("第 ").append(i + 1).append(" 種，").append(buildSingleMedSpeech(medsList.get(i)));
        }
        return sb.toString();
    }
}
