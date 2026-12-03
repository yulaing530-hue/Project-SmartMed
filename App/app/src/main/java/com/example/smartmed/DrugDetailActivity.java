package com.example.smartmed;

import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.text.TextUtils;
import android.widget.Button;
import android.widget.TextView;
import android.widget.Toast;

import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.MedItem;
import com.example.smartmed.reminder.ReminderModule;
import com.example.smartmed.util.TtsHelper;
import com.google.gson.Gson;

import java.util.List;

/**
 * 藥品詳情與交互作用警示頁面（高對比長輩友善設計）。
 */
public class DrugDetailActivity extends BaseActivity {

    public static final String EXTRA_MED_ITEM_JSON = "extra_med_item_json";
    public static final String EXTRA_DUPLICATE_WARNING = "extra_duplicate_warning";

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
        TextView tvWarningBody = findViewById(R.id.tv_detail_warning_body);
        TextView tvDosage = findViewById(R.id.tv_detail_dosage);
        TextView tvTimes = findViewById(R.id.tv_detail_times);
        TextView tvTotal = findViewById(R.id.tv_detail_total);

        String json = getIntent().getStringExtra(EXTRA_MED_ITEM_JSON);
        String duplicateWarning = getIntent().getStringExtra(EXTRA_DUPLICATE_WARNING);
        MedItem item = !TextUtils.isEmpty(json) ? new Gson().fromJson(json, MedItem.class) : null;

        if (item == null) {
            item = new MedItem();
            item.name = "未命名藥品";
        }

        String safeName = !TextUtils.isEmpty(item.name) ? item.name : "未命名藥品";
        String unit = item.getSafeUnit();
        String timing = item.getSafeTiming();

        tvName.setText(safeName);
        if (item.isLowConfidence()) {
            tvBadge.setText("⚠️ 成分待確認・請核對藥袋");
            tvBadge.setBackgroundResource(R.drawable.bg_banner_warn);
            tvBadge.setTextColor(getColor(R.color.warn_orange));
        } else {
            tvBadge.setText("✓ 已比對主成分");
            tvBadge.setBackgroundResource(R.drawable.bg_banner_teal);
            tvBadge.setTextColor(getColor(R.color.primary_teal));
        }

        tvIngredients.setText("主成分：" + item.getIngredientsText());

        String dosageText = "每次 " + MedItem.formatNumber(item.dosePerTime) + " " + unit
                + "・一天 " + item.timesPerDay + " 次（" + timing + "）";
        tvDosage.setText(dosageText);

        List<String> suggestedTimes = ReminderModule.suggestTimes(item.timesPerDay, timing);
        if (suggestedTimes.isEmpty()) {
            tvTimes.setText("建議提醒時間：請依藥袋或醫師指示");
        } else {
            tvTimes.setText("建議提醒時間：" + String.join("、", suggestedTimes));
        }

        tvTotal.setText("共 " + item.days + " 天・總計 " + MedItem.formatNumber(item.total) + " " + unit);

        StringBuilder warningBuilder = new StringBuilder();
        if (!TextUtils.isEmpty(item.interactionWarning)) {
            warningBuilder.append(item.interactionWarning.trim());
        }
        if (!TextUtils.isEmpty(duplicateWarning)) {
            if (warningBuilder.length() > 0) {
                warningBuilder.append("\n\n");
            }
            warningBuilder.append(duplicateWarning.trim());
        }
        if (warningBuilder.length() == 0) {
            warningBuilder.append("1. 請搭配溫開水服藥，避免與葡萄柚汁、柚子或酒精同時食用。\n")
                    .append("2. 若同時服用多種慢性病藥或保健食品，建議間隔或先詢問藥師。");
        }
        String warningText = warningBuilder.toString();
        tvWarningBody.setText(warningText);

        speechSummary = safeName + "。" + dosageText + "。主成分為" + item.getIngredientsText()
                + "。重要提醒：" + warningText;

        btnBack.setOnClickListener(v -> finish());
        btnSpeak.setOnClickListener(v -> ttsHelper.speak(speechSummary));
        btnCallPharmacist.setOnClickListener(v -> dialPharmacistOrCaregiver());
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
        Intent dialIntent = new Intent(Intent.ACTION_DIAL, Uri.parse("tel:" + phone));
        startActivity(dialIntent);
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (ttsHelper != null) {
            ttsHelper.shutdown();
        }
    }
}
