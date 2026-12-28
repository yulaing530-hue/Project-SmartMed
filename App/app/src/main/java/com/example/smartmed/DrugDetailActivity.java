package com.example.smartmed;

import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.text.TextUtils;
import android.view.View;
import android.widget.Button;
import android.widget.TextView;
import android.widget.Toast;

import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.MedItem;
import com.example.smartmed.model.SafetyAlert;
import com.example.smartmed.reminder.ReminderModule;
import com.example.smartmed.util.DisplayTextSanitizer;
import com.example.smartmed.util.TimingMapper;
import com.example.smartmed.util.TtsHelper;
import com.google.gson.Gson;
import com.google.gson.reflect.TypeToken;

import java.lang.reflect.Type;
import java.util.ArrayList;
import java.util.List;

/**
 * 藥品詳情與用藥安全警示頁面（高對比長輩友善設計）。
 */
public class DrugDetailActivity extends BaseActivity {

    public static final String EXTRA_MED_ITEM_JSON = "extra_med_item_json";
    public static final String EXTRA_DUPLICATE_WARNING = "extra_duplicate_warning";
    public static final String EXTRA_SAFETY_ALERTS_JSON = "extra_safety_alerts_json";

    private static final Type SAFETY_ALERT_LIST_TYPE = new TypeToken<List<SafetyAlert>>() {}.getType();

    private TtsHelper ttsHelper;
    private AppPrefs appPrefs;
    private String speechSummary = "";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_drug_detail);

        appPrefs = new AppPrefs(this);
        ttsHelper = new TtsHelper(this);

        Button btnBack = findViewById(R.id.btn_detail_back);
        Button btnSpeak = findViewById(R.id.btn_detail_speak);
        Button btnCallPharmacist = findViewById(R.id.btn_call_pharmacist);

        TextView tvName = findViewById(R.id.tv_detail_name);
        TextView tvBadge = findViewById(R.id.tv_detail_badge);
        TextView tvIngredients = findViewById(R.id.tv_detail_ingredients);
        TextView tvAppearance = findViewById(R.id.tv_detail_appearance);
        TextView tvWarningBody = findViewById(R.id.tv_detail_warning_body);
        TextView tvDosage = findViewById(R.id.tv_detail_dosage);
        TextView tvTimes = findViewById(R.id.tv_detail_times);
        TextView tvTotal = findViewById(R.id.tv_detail_total);

        Gson gson = new Gson();
        String json = getIntent().getStringExtra(EXTRA_MED_ITEM_JSON);
        String duplicateWarning = getIntent().getStringExtra(EXTRA_DUPLICATE_WARNING);
        String safetyAlertsJson = getIntent().getStringExtra(EXTRA_SAFETY_ALERTS_JSON);

        MedItem item = !TextUtils.isEmpty(json) ? gson.fromJson(json, MedItem.class) : null;
        if (item == null) {
            item = new MedItem();
            item.name = "未命名藥品";
        }

        List<SafetyAlert> safetyAlerts = null;
        if (!TextUtils.isEmpty(safetyAlertsJson)) {
            try {
                safetyAlerts = gson.fromJson(safetyAlertsJson, SAFETY_ALERT_LIST_TYPE);
            } catch (Exception ignored) {
            }
        }

        String safeName = item.getPrimaryDisplayName();
        String purpose = item.getPurposeTag();
        String unit = item.getSafeUnit();
        String displayTiming = TimingMapper.toDisplayTiming(item.timing, item.isPrn);
        boolean isPrn = item.isPrnEffective();

        tvName.setText(safeName);
        if (item.isLowConfidence()) {
            tvBadge.setText("成分待確認・請核對藥袋");
            tvBadge.setBackgroundResource(R.drawable.bg_banner_warn);
            tvBadge.setTextColor(getColor(R.color.warn_orange));
        } else {
            tvBadge.setText("已比對藥品資訊");
            tvBadge.setBackgroundResource(R.drawable.bg_banner_teal);
            tvBadge.setTextColor(getColor(R.color.primary_teal));
        }

        StringBuilder metaBuilder = new StringBuilder();
        if (!purpose.isEmpty()) {
            metaBuilder.append("用途：").append(purpose).append("\n");
        }
        if (item.hasDistinctOriginalName()) {
            metaBuilder.append("藥袋原名：").append(item.name.trim()).append("\n");
        }
        metaBuilder.append("主成分（供醫師藥師核對）：").append(DisplayTextSanitizer.sanitize(item.getIngredientsText()));
        tvIngredients.setText(metaBuilder.toString());

        String appearanceText = buildAppearanceText(item);
        if (!appearanceText.isEmpty()) {
            tvAppearance.setVisibility(View.VISIBLE);
            tvAppearance.setText("藥丸外觀：" + appearanceText);
        } else {
            tvAppearance.setVisibility(View.GONE);
        }

        String dosageText;
        if (isPrn) {
            dosageText = "每次 " + MedItem.formatNumber(item.dosePerTime) + " " + unit + "・必要時服用";
            tvTimes.setText("建議提醒時間：必要時依醫囑服用");
        } else {
            dosageText = "每次 " + MedItem.formatNumber(item.dosePerTime) + " " + unit
                    + "・" + TimingMapper.formatTimesPerDayZh(item.timesPerDay, item.timing, item.isPrn)
                    + "（" + displayTiming + "）";
            List<String> suggestedTimes = ReminderModule.suggestTimes(item.timesPerDay, displayTiming);
            if (suggestedTimes.isEmpty()) {
                tvTimes.setText("建議提醒時間：請依藥袋或醫師指示");
            } else {
                tvTimes.setText("建議提醒時間：" + String.join("、", suggestedTimes));
            }
        }
        tvDosage.setText(dosageText);
        tvTotal.setText("共 " + item.days + " 天・總計 " + MedItem.formatNumber(item.total) + " " + unit);

        StringBuilder warningBuilder = new StringBuilder();
        if (safetyAlerts != null && !safetyAlerts.isEmpty()) {
            for (SafetyAlert alert : safetyAlerts) {
                if (alert == null) continue;
                if (warningBuilder.length() > 0) warningBuilder.append("\n\n");
                String layerZh = DisplayTextSanitizer.formatLayerZh(alert.layer);
                String sevZh = DisplayTextSanitizer.formatSeverityZh(alert.severity);
                warningBuilder.append("[").append(sevZh).append("] ");
                if (!layerZh.isEmpty()) {
                    warningBuilder.append(layerZh).append("：");
                }
                warningBuilder.append(DisplayTextSanitizer.sanitize(alert.titleZh));
                String detail = DisplayTextSanitizer.sanitize(alert.detailZh);
                if (!detail.isEmpty()) {
                    warningBuilder.append("\n").append(detail);
                }
                String action = DisplayTextSanitizer.sanitize(alert.actionZh);
                if (!action.isEmpty()) {
                    warningBuilder.append("\n建議：").append(action);
                }
            }
        }
        if (!TextUtils.isEmpty(item.interactionWarning)) {
            if (warningBuilder.length() > 0) warningBuilder.append("\n\n");
            warningBuilder.append(DisplayTextSanitizer.sanitize(item.interactionWarning.trim()));
        }
        if (!TextUtils.isEmpty(duplicateWarning)) {
            if (warningBuilder.length() > 0) warningBuilder.append("\n\n");
            warningBuilder.append(DisplayTextSanitizer.sanitize(duplicateWarning.trim()));
        }
        if (warningBuilder.length() == 0) {
            warningBuilder.append("1. 請搭配溫開水服藥，避免與葡萄柚汁、柚子或酒精同時食用。\n")
                    .append("2. 若同時服用多種慢性病藥或保健食品，建議間隔或先詢問藥師。");
        }
        String warningText = warningBuilder.toString();
        tvWarningBody.setText(warningText);

        speechSummary = safeName
                + (!purpose.isEmpty() ? ("，用途是" + purpose) : "")
                + "。" + dosageText
                + "。重要提醒：" + warningText;

        btnBack.setOnClickListener(v -> finish());
        btnSpeak.setOnClickListener(v -> ttsHelper.speak(speechSummary));
        btnCallPharmacist.setOnClickListener(v -> dialPharmacistOrCaregiver());
    }

    private static String buildAppearanceText(MedItem item) {
        List<String> parts = new ArrayList<>();
        if (item.appearance != null) {
            if (!TextUtils.isEmpty(item.appearance.colorZh)) parts.add(item.appearance.colorZh);
            if (!TextUtils.isEmpty(item.appearance.shapeZh)) parts.add(item.appearance.shapeZh);
            if (!TextUtils.isEmpty(item.appearance.imprint1)) parts.add("刻字 " + item.appearance.imprint1);
        }
        if (parts.isEmpty() && !TextUtils.isEmpty(item.visualHint)) {
            parts.add(DisplayTextSanitizer.sanitize(item.visualHint));
        }
        return String.join("・", parts);
    }

    private void dialPharmacistOrCaregiver() {
        String phone = appPrefs.getPharmacistPhone();
        if (TextUtils.isEmpty(phone)) {
            phone = appPrefs.getCaregiverPhone();
        }
        if (TextUtils.isEmpty(phone)) {
            Toast.makeText(this, "尚未設定藥師或家人聯絡電話，請先至設定頁填寫", Toast.LENGTH_LONG).show();
            startActivity(new Intent(this, SettingsFamilyActivity.class));
            return;
        }
        startActivity(new Intent(Intent.ACTION_DIAL, Uri.parse("tel:" + phone)));
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (ttsHelper != null) {
            ttsHelper.shutdown();
        }
    }
}
