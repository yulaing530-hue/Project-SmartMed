package com.example.smartmed;

import android.content.Intent;
import android.content.res.ColorStateList;
import android.net.Uri;
import android.os.Bundle;
import android.text.InputType;
import android.text.TextUtils;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.widget.SwitchCompat;

import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.network.SmartMedApiClient;

/**
 * 設定與家人照護頁面（整合字體、語音提醒、家人聯絡與伺服器連線設定）。
 */
public class SettingsFamilyActivity extends BaseActivity {

    private AppPrefs appPrefs;
    private SmartMedApiClient apiClient;

    private Button btnFontStandard, btnFontLarge, btnFontXlarge;
    private TextView tvCaregiverInfo, tvConnectionStatus;
    private EditText etServerUrl;
    private SwitchCompat switchVoiceReminder, switchHighContrast, switchCaregiverNotify, switchCompress;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_settings_family);

        appPrefs = new AppPrefs(this);
        apiClient = new SmartMedApiClient();

        Button btnBack = findViewById(R.id.btn_settings_back);
        btnFontStandard = findViewById(R.id.btn_font_standard);
        btnFontLarge = findViewById(R.id.btn_font_large);
        btnFontXlarge = findViewById(R.id.btn_font_xlarge);
        switchVoiceReminder = findViewById(R.id.switch_voice_reminder);
        switchHighContrast = findViewById(R.id.switch_high_contrast);

        tvCaregiverInfo = findViewById(R.id.tv_caregiver_info);
        switchCaregiverNotify = findViewById(R.id.switch_caregiver_notify);
        Button btnEditCaregiver = findViewById(R.id.btn_edit_caregiver);
        Button btnOpenProfile = findViewById(R.id.btn_open_patient_profile);
        Button btnCallEmergency = findViewById(R.id.btn_call_emergency);

        etServerUrl = findViewById(R.id.et_server_url);
        Button btnEmulator = findViewById(R.id.btn_preset_emulator);
        Button btnNgrok = findViewById(R.id.btn_preset_ngrok);
        Button btnTest = findViewById(R.id.btn_test_connection);
        tvConnectionStatus = findViewById(R.id.tv_connection_status);
        switchCompress = findViewById(R.id.switch_compress);
        Button btnSaveServer = findViewById(R.id.btn_save_server_settings);

        btnBack.setOnClickListener(v -> finish());

        btnFontStandard.setOnClickListener(v -> selectFontScale(AppPrefs.FONT_STANDARD));
        btnFontLarge.setOnClickListener(v -> selectFontScale(AppPrefs.FONT_LARGE));
        btnFontXlarge.setOnClickListener(v -> selectFontScale(AppPrefs.FONT_XLARGE));

        switchVoiceReminder.setChecked(appPrefs.isVoiceReminderEnabled());
        switchVoiceReminder.setOnCheckedChangeListener((buttonView, isChecked) ->
                appPrefs.setVoiceReminderEnabled(isChecked));

        switchHighContrast.setChecked(appPrefs.isHighContrastEnabled());
        switchHighContrast.setOnCheckedChangeListener((buttonView, isChecked) -> {
            if (isChecked != appPrefs.isHighContrastEnabled()) {
                appPrefs.setHighContrastEnabled(isChecked);
                recreate();
            }
        });

        switchCaregiverNotify.setChecked(appPrefs.isCaregiverNotifyEnabled());
        switchCaregiverNotify.setOnCheckedChangeListener((buttonView, isChecked) ->
                appPrefs.setCaregiverNotifyEnabled(isChecked));

        btnEditCaregiver.setOnClickListener(v -> showCaregiverDialog());
        btnOpenProfile.setOnClickListener(v ->
                startActivity(new Intent(this, AddPatientActivity.class)));
        btnCallEmergency.setOnClickListener(v -> dialEmergencyContact());

        etServerUrl.setText(appPrefs.getServerUrl());
        switchCompress.setChecked(appPrefs.isCompressEnabled());

        btnEmulator.setOnClickListener(v -> etServerUrl.setText(AppPrefs.EMULATOR_SERVER_URL));
        btnNgrok.setOnClickListener(v -> etServerUrl.setText(AppPrefs.DEFAULT_SERVER_URL));
        btnTest.setOnClickListener(v -> testServerConnection());
        btnSaveServer.setOnClickListener(v -> {
            appPrefs.setServerUrl(etServerUrl.getText().toString());
            appPrefs.setCompressEnabled(switchCompress.isChecked());
            Toast.makeText(this, "伺服器與上傳設定已儲存", Toast.LENGTH_SHORT).show();
        });

        updateFontButtonsUI(appPrefs.getFontScaleLevel());
        refreshCaregiverInfo();
    }

    private void selectFontScale(String level) {
        if (level.equals(appPrefs.getFontScaleLevel())) {
            return;
        }
        appPrefs.setFontScaleLevel(level);
        updateFontButtonsUI(level);
        Toast.makeText(this, "字體大小已套用", Toast.LENGTH_SHORT).show();
        recreate();
    }

    private void updateFontButtonsUI(String activeLevel) {
        styleFontButton(btnFontStandard, AppPrefs.FONT_STANDARD.equals(activeLevel));
        styleFontButton(btnFontLarge, AppPrefs.FONT_LARGE.equals(activeLevel));
        styleFontButton(btnFontXlarge, AppPrefs.FONT_XLARGE.equals(activeLevel));
    }

    private void styleFontButton(Button btn, boolean active) {
        int bgColor = getColor(active ? R.color.primary_teal : R.color.primary_teal_light);
        int textColor = getColor(active ? R.color.white : R.color.primary_teal);
        btn.setBackgroundTintList(ColorStateList.valueOf(bgColor));
        btn.setTextColor(textColor);
    }

    private void refreshCaregiverInfo() {
        String name = appPrefs.getCaregiverName();
        String phone = appPrefs.getCaregiverPhone();
        String pharmacist = appPrefs.getPharmacistPhone();

        if (TextUtils.isEmpty(name) && TextUtils.isEmpty(phone)) {
            tvCaregiverInfo.setText("尚未設定緊急聯絡人（點下方按鈕立即設定）");
            return;
        }
        StringBuilder sb = new StringBuilder();
        sb.append("緊急聯絡人：").append(TextUtils.isEmpty(name) ? "家人" : name);
        if (!TextUtils.isEmpty(phone)) {
            sb.append("（").append(phone).append("）");
        }
        if (!TextUtils.isEmpty(pharmacist)) {
            sb.append("\n諮詢藥師電話：").append(pharmacist);
        }
        tvCaregiverInfo.setText(sb.toString());
    }

    private void showCaregiverDialog() {
        LinearLayout container = new LinearLayout(this);
        container.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) (20 * getResources().getDisplayMetrics().density);
        container.setPadding(pad, pad, pad, 0);

        EditText etName = new EditText(this);
        etName.setHint("家人稱呼（例如：大女兒 小美）");
        etName.setTextSize(18f);
        etName.setText(appPrefs.getCaregiverName());

        EditText etPhone = new EditText(this);
        etPhone.setHint("家人手機號碼（例如：0912345678）");
        etPhone.setInputType(InputType.TYPE_CLASS_PHONE);
        etPhone.setTextSize(18f);
        etPhone.setText(appPrefs.getCaregiverPhone());

        EditText etPharmacist = new EditText(this);
        etPharmacist.setHint("藥師諮詢電話（選填）");
        etPharmacist.setInputType(InputType.TYPE_CLASS_PHONE);
        etPharmacist.setTextSize(18f);
        etPharmacist.setText(appPrefs.getPharmacistPhone());

        container.addView(etName);
        container.addView(etPhone);
        container.addView(etPharmacist);

        new AlertDialog.Builder(this)
                .setTitle("設定家人與藥師聯絡電話")
                .setView(container)
                .setPositiveButton("儲存", (d, w) -> {
                    appPrefs.setCaregiverName(etName.getText().toString());
                    appPrefs.setCaregiverPhone(etPhone.getText().toString());
                    appPrefs.setPharmacistPhone(etPharmacist.getText().toString());
                    refreshCaregiverInfo();
                    Toast.makeText(this, "聯絡資料已儲存", Toast.LENGTH_SHORT).show();
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void dialEmergencyContact() {
        String phone = appPrefs.getCaregiverPhone();
        if (TextUtils.isEmpty(phone)) {
            Toast.makeText(this, "請先設定緊急聯絡人電話", Toast.LENGTH_SHORT).show();
            showCaregiverDialog();
            return;
        }
        startActivity(new Intent(Intent.ACTION_DIAL, Uri.parse("tel:" + phone)));
    }

    private void testServerConnection() {
        tvConnectionStatus.setVisibility(View.VISIBLE);
        tvConnectionStatus.setText("連線測試中...");
        tvConnectionStatus.setTextColor(getColor(R.color.text_secondary));
        apiClient.testConnection(etServerUrl.getText().toString(), new SmartMedApiClient.SimpleCallback() {
            @Override
            public void onSuccess(String message) {
                tvConnectionStatus.setText("連線成功：" + message);
                tvConnectionStatus.setTextColor(getColor(R.color.success_green));
            }

            @Override
            public void onError(String error) {
                tvConnectionStatus.setText("連線失敗：" + error);
                tvConnectionStatus.setTextColor(getColor(R.color.danger_red));
            }
        });
    }
}
