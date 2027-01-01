package com.example.smartmed;

import android.Manifest;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.CountDownTimer;
import android.provider.Settings;
import android.text.InputType;
import android.text.TextUtils;
import android.view.View;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.widget.SwitchCompat;
import androidx.core.app.ActivityCompat;

import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.BugReportRequest;
import com.example.smartmed.model.BugReportResponse;
import com.example.smartmed.model.HealthStatus;
import com.example.smartmed.model.LoadPersonaResponse;
import com.example.smartmed.model.PairingCodeResponse;
import com.example.smartmed.model.ProfileDto;
import com.example.smartmed.network.SmartMedApiClient;
import com.example.smartmed.reminder.ReminderModule;
import com.example.smartmed.util.CrashReportStore;
import com.example.smartmed.util.DisplayTextSanitizer;
import com.example.smartmed.widget.SmartMedWidgetProvider;

import java.util.Locale;

/**
 * 設定與家人照護頁面（字體與高對比、API 36 安全通知、六位數配對碼、七欄位同步與雲端連線測試）。
 */
public class SettingsFamilyActivity extends BaseActivity {

    private AppPrefs appPrefs;
    private SmartMedApiClient apiClient;

    private Button btnFontStandard, btnFontLarge, btnFontXlarge;
    private Button btnGeneratePairingCode, btnTestConnection, btnSharePairingLink;
    private TextView tvCaregiverInfo, tvConnectionStatus, tvPairingCode, tvPairingCountdown;
    private ImageView ivPairingQr;
    private LinearLayout layoutPairingResult;
    private EditText etServerUrl;
    private SwitchCompat switchVoiceReminder, switchDoseNotifications, switchHighContrast, switchCaregiverNotify, switchCompress;

    private CountDownTimer pairingTimer;
    private String rawPairingCode = "";
    private String rawPairingUrl = "";
    private boolean pendingTestNotificationAfterGrant = false;
    private boolean isGeneratingPairingCode = false;
    private boolean suppressNotificationToggle = false;

    private final ActivityResultLauncher<String> notificationPermissionLauncher = registerForActivityResult(
            new ActivityResultContracts.RequestPermission(),
            granted -> {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                appPrefs.setAskedNotificationPermission(true);
                if (granted) {
                    appPrefs.setDoseReminderEnabled(true);
                    setNotificationSwitchCheckedSilently(true);
                    ReminderModule.ensureNotificationChannel(this);
                    ReminderModule.scheduleSlotReminders(this, appPrefs.getCachedSchedule(appPrefs.getServerUrl()));
                    if (pendingTestNotificationAfterGrant) {
                        pendingTestNotificationAfterGrant = false;
                        ReminderModule.sendTestNotification(this);
                        Toast.makeText(this, "已發送測試用藥提醒通知。", Toast.LENGTH_SHORT).show();
                    }
                } else {
                    pendingTestNotificationAfterGrant = false;
                    appPrefs.setDoseReminderEnabled(false);
                    setNotificationSwitchCheckedSilently(false);
                    boolean canAskAgain = Build.VERSION.SDK_INT >= 33
                            && ActivityCompat.shouldShowRequestPermissionRationale(
                                    this, Manifest.permission.POST_NOTIFICATIONS);
                    if (!canAskAgain) {
                        showOpenNotificationSettingsDialog();
                    } else {
                        Toast.makeText(this, "未開啟通知權限，暫時無法顯示吃藥提醒通知。", Toast.LENGTH_LONG).show();
                    }
                }
            }
    );

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_settings_family);

        appPrefs = new AppPrefs(this);
        apiClient = new SmartMedApiClient(this);

        Button btnBack = findViewById(R.id.btn_settings_back);
        btnFontStandard = findViewById(R.id.btn_font_standard);
        btnFontLarge = findViewById(R.id.btn_font_large);
        btnFontXlarge = findViewById(R.id.btn_font_xlarge);
        switchVoiceReminder = findViewById(R.id.switch_voice_reminder);
        switchDoseNotifications = findViewById(R.id.switch_dose_notifications);
        Button btnTestNotification = findViewById(R.id.btn_test_notification);
        switchHighContrast = findViewById(R.id.switch_high_contrast);

        tvCaregiverInfo = findViewById(R.id.tv_caregiver_info);
        switchCaregiverNotify = findViewById(R.id.switch_caregiver_notify);
        btnGeneratePairingCode = findViewById(R.id.btn_generate_pairing_code);
        layoutPairingResult = findViewById(R.id.layout_pairing_result);
        ivPairingQr = findViewById(R.id.iv_pairing_qr);
        tvPairingCode = findViewById(R.id.tv_pairing_code);
        tvPairingCountdown = findViewById(R.id.tv_pairing_countdown);
        Button btnCopyPairingCode = findViewById(R.id.btn_copy_pairing_code);
        btnSharePairingLink = findViewById(R.id.btn_share_pairing_link);
        Button btnEditCaregiver = findViewById(R.id.btn_edit_caregiver);
        Button btnOpenProfile = findViewById(R.id.btn_open_patient_profile);
        Button btnCallEmergency = findViewById(R.id.btn_call_emergency);

        etServerUrl = findViewById(R.id.et_server_url);
        btnTestConnection = findViewById(R.id.btn_test_connection);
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

        setNotificationSwitchCheckedSilently(
                appPrefs.isDoseReminderEnabled() && ReminderModule.hasNotificationPermission(this)
        );
        switchDoseNotifications.setOnCheckedChangeListener((buttonView, isChecked) -> {
            if (suppressNotificationToggle) {
                return;
            }
            if (isChecked) {
                if (ReminderModule.hasNotificationPermission(this)) {
                    appPrefs.setDoseReminderEnabled(true);
                    ReminderModule.ensureNotificationChannel(this);
                    ReminderModule.scheduleSlotReminders(this, appPrefs.getCachedSchedule(appPrefs.getServerUrl()));
                    Toast.makeText(this, "已開啟定時吃藥通知提醒", Toast.LENGTH_SHORT).show();
                } else {
                    requestNotificationPermissionWithFallback(false);
                }
            } else {
                appPrefs.setDoseReminderEnabled(false);
                ReminderModule.cancelAllSlotReminders(this);
                Toast.makeText(this, "已關閉定時吃藥通知提醒", Toast.LENGTH_SHORT).show();
            }
        });

        btnTestNotification.setOnClickListener(v -> handleTestNotification());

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

        btnGeneratePairingCode.setOnClickListener(v -> requestPairingCode());
        Button btnOpenCaregiverDashboard = findViewById(R.id.btn_open_caregiver_dashboard);
        btnOpenCaregiverDashboard.setOnClickListener(v -> {
            String url = appPrefs.getServerUrl();
            if (!AppPrefs.isValidHttpUrl(url)) {
                Toast.makeText(this, "請先設定並儲存有效的雲端服務位址。", Toast.LENGTH_LONG).show();
                return;
            }
            startActivity(new Intent(this, CaregiverDashboardActivity.class));
        });
        btnCopyPairingCode.setOnClickListener(v -> copyPairingCodeToClipboard());
        btnSharePairingLink.setOnClickListener(v -> sharePairingLink());
        btnEditCaregiver.setOnClickListener(v -> showCaregiverDialog());
        btnOpenProfile.setOnClickListener(v ->
                startActivity(new Intent(this, AddPatientActivity.class)));
        btnCallEmergency.setOnClickListener(v -> dialEmergencyContact());

        etServerUrl.setText(appPrefs.getServerUrl());
        switchCompress.setChecked(appPrefs.isCompressEnabled());

        btnTestConnection.setOnClickListener(v -> testServerConnection());
        Button btnLoadTestAccount = findViewById(R.id.btn_load_test_account);
        Button btnReportBug = findViewById(R.id.btn_report_bug);
        btnLoadTestAccount.setOnClickListener(v -> showTestAccountPickerDialog());
        btnReportBug.setOnClickListener(v -> showBugReportDialog());
        btnSaveServer.setOnClickListener(v -> {
            String rawUrl = etServerUrl.getText().toString();
            String normalized = AppPrefs.normalizeBaseUrl(rawUrl);
            if (!normalized.isEmpty() && !AppPrefs.isValidHttpUrl(normalized)) {
                etServerUrl.setError("請輸入完整的連線位址（須以 http:// 或 https:// 開頭）");
                return;
            }
            appPrefs.setServerUrl(normalized);
            appPrefs.setCompressEnabled(switchCompress.isChecked());
            etServerUrl.setText(normalized);
            Toast.makeText(this, "連線與上傳設定已儲存", Toast.LENGTH_SHORT).show();
            syncProfileFromCloud();
        });

        updateFontButtonsUI(appPrefs.getFontScaleLevel());
        refreshCaregiverInfo();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (appPrefs.isDoseReminderEnabled() && ReminderModule.hasNotificationPermission(this)) {
            setNotificationSwitchCheckedSilently(true);
        } else if (!ReminderModule.hasNotificationPermission(this) && Build.VERSION.SDK_INT >= 33) {
            setNotificationSwitchCheckedSilently(false);
        }
        syncProfileFromCloud();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (pairingTimer != null) {
            pairingTimer.cancel();
            pairingTimer = null;
        }
    }

    private void setNotificationSwitchCheckedSilently(boolean checked) {
        suppressNotificationToggle = true;
        switchDoseNotifications.setChecked(checked);
        suppressNotificationToggle = false;
    }

    private void handleTestNotification() {
        if (ReminderModule.hasNotificationPermission(this)) {
            boolean sent = ReminderModule.sendTestNotification(this);
            Toast.makeText(
                    this,
                    sent ? "已發送測試用藥提醒通知，請查看手機通知列。" : "目前無法發送測試通知。",
                    Toast.LENGTH_SHORT
            ).show();
        } else {
            requestNotificationPermissionWithFallback(true);
        }
    }

    private void requestNotificationPermissionWithFallback(boolean sendTestAfterGrant) {
        if (Build.VERSION.SDK_INT < 33) {
            ReminderModule.ensureNotificationChannel(this);
            if (sendTestAfterGrant) {
                ReminderModule.sendTestNotification(this);
            }
            return;
        }
        boolean shouldShowRationale = ActivityCompat.shouldShowRequestPermissionRationale(
                this, Manifest.permission.POST_NOTIFICATIONS);
        if (!appPrefs.hasAskedNotificationPermission() || shouldShowRationale) {
            pendingTestNotificationAfterGrant = sendTestAfterGrant;
            notificationPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS);
        } else {
            pendingTestNotificationAfterGrant = false;
            appPrefs.setDoseReminderEnabled(false);
            setNotificationSwitchCheckedSilently(false);
            showOpenNotificationSettingsDialog();
        }
    }

    private void showOpenNotificationSettingsDialog() {
        if (isFinishing() || isDestroyed()) {
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle("需要開啟手機通知權限")
                .setMessage("您先前已關閉本應用程式的通知權限，請到系統通知設定中開啟，才能準時收到吃藥提醒。")
                .setPositiveButton("前往系統設定開啟通知", (d, w) -> {
                    Intent intent = new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS);
                    intent.putExtra(Settings.EXTRA_APP_PACKAGE, getPackageName());
                    startActivity(intent);
                })
                .setNegativeButton("稍後再說", null)
                .show();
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

    private void syncProfileFromCloud() {
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            return;
        }
        apiClient.getProfile(serverUrl, new SmartMedApiClient.ProfileCallback() {
            @Override
            public void onSuccess(ProfileDto profile) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                appPrefs.applyProfile(profile);
                refreshCaregiverInfo();
            }

            @Override
            public void onError(String error) {
                // 保持本機設定即可
            }
        });
    }

    private void refreshCaregiverInfo() {
        String name = appPrefs.getCaregiverName();
        String phone = appPrefs.getCaregiverPhone();
        String pharmacist = appPrefs.getPharmacistPhone();

        if (TextUtils.isEmpty(name) && TextUtils.isEmpty(phone) && TextUtils.isEmpty(pharmacist)) {
            tvCaregiverInfo.setText("尚未設定緊急聯絡人（點下方按鈕立即設定）");
            return;
        }
        StringBuilder sb = new StringBuilder();
        if (!TextUtils.isEmpty(name) || !TextUtils.isEmpty(phone)) {
            sb.append("緊急聯絡人：").append(TextUtils.isEmpty(name) ? "家人" : name);
            if (!TextUtils.isEmpty(phone)) {
                sb.append("（").append(phone).append("）");
            }
        }
        if (!TextUtils.isEmpty(pharmacist)) {
            if (sb.length() > 0) sb.append("\n");
            sb.append("諮詢藥師電話：").append(pharmacist);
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

                    String serverUrl = appPrefs.getServerUrl();
                    if (AppPrefs.isValidHttpUrl(serverUrl)) {
                        apiClient.updateProfile(serverUrl, appPrefs.buildProfileUpdateRequest(),
                                new SmartMedApiClient.ProfileCallback() {
                                    @Override
                                    public void onSuccess(ProfileDto profile) {
                                        if (isFinishing() || isDestroyed()) {
                                            return;
                                        }
                                        appPrefs.applyProfile(profile);
                                        refreshCaregiverInfo();
                                        Toast.makeText(SettingsFamilyActivity.this, "聯絡資料已同步至雲端", Toast.LENGTH_SHORT).show();
                                    }

                                    @Override
                                    public void onError(String error) {
                                        if (isFinishing() || isDestroyed()) {
                                            return;
                                        }
                                        Toast.makeText(SettingsFamilyActivity.this,
                                                "聯絡資料已先存於本機（" + DisplayTextSanitizer.sanitize(error) + "）",
                                                Toast.LENGTH_LONG).show();
                                    }
                                });
                    } else {
                        Toast.makeText(this, "聯絡資料已儲存於本機", Toast.LENGTH_SHORT).show();
                    }
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void requestPairingCode() {
        if (isGeneratingPairingCode) {
            return;
        }
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            Toast.makeText(this, "請先在下方輸入並儲存雲端服務位址，再產生配對碼。", Toast.LENGTH_LONG).show();
            return;
        }

        isGeneratingPairingCode = true;
        btnGeneratePairingCode.setEnabled(false);
        btnGeneratePairingCode.setText("配對碼產生中...");

        apiClient.createPairingCode(serverUrl, new SmartMedApiClient.PairingCallback() {
            @Override
            public void onSuccess(PairingCodeResponse response) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                isGeneratingPairingCode = false;
                btnGeneratePairingCode.setEnabled(true);
                btnGeneratePairingCode.setText("重新產生家人配對碼");

                rawPairingCode = response.pairingCode != null ? response.pairingCode.trim() : "";
                rawPairingUrl = response.pairUrl != null ? response.pairUrl.trim() : "";
                if (rawPairingUrl.isEmpty() && !rawPairingCode.isEmpty()) {
                    rawPairingUrl = AppPrefs.normalizeBaseUrl(serverUrl) + "/dashboard/?pair=" + rawPairingCode;
                }
                String formatted = rawPairingCode.length() == 6
                        ? rawPairingCode.substring(0, 3) + " " + rawPairingCode.substring(3)
                        : rawPairingCode;
                tvPairingCode.setText(formatted);

                byte[] qrBytes = DisplayTextSanitizer.decodeBase64Image(response.qrPngBase64);
                Bitmap qrBmp = (qrBytes != null && qrBytes.length > 0)
                        ? BitmapFactory.decodeByteArray(qrBytes, 0, qrBytes.length)
                        : null;
                if (qrBmp != null) {
                    ivPairingQr.setImageBitmap(qrBmp);
                    ivPairingQr.setVisibility(View.VISIBLE);
                } else {
                    ivPairingQr.setVisibility(View.GONE);
                }
                btnSharePairingLink.setVisibility(TextUtils.isEmpty(rawPairingUrl) ? View.GONE : View.VISIBLE);

                layoutPairingResult.setVisibility(View.VISIBLE);
                startPairingCountdown(15 * 60 * 1000L);
            }

            @Override
            public void onError(String error) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                isGeneratingPairingCode = false;
                btnGeneratePairingCode.setEnabled(true);
                btnGeneratePairingCode.setText("產生家人配對碼");
                Toast.makeText(SettingsFamilyActivity.this, DisplayTextSanitizer.sanitize(error), Toast.LENGTH_LONG).show();
            }
        });
    }

    private void startPairingCountdown(long durationMillis) {
        if (pairingTimer != null) {
            pairingTimer.cancel();
        }
        pairingTimer = new CountDownTimer(durationMillis, 1000L) {
            @Override
            public void onTick(long millisUntilFinished) {
                if (isFinishing() || isDestroyed()) {
                    cancel();
                    return;
                }
                long totalSeconds = millisUntilFinished / 1000L;
                long mins = totalSeconds / 60L;
                long secs = totalSeconds % 60L;
                tvPairingCountdown.setText(String.format(Locale.US, "有效倒數：%02d:%02d", mins, secs));
            }

            @Override
            public void onFinish() {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                tvPairingCountdown.setText("配對碼已逾期，請重新產生。");
            }
        }.start();
    }

    private void copyPairingCodeToClipboard() {
        if (TextUtils.isEmpty(rawPairingCode)) {
            return;
        }
        ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
        if (cm != null) {
            cm.setPrimaryClip(ClipData.newPlainText("家人配對碼", rawPairingCode));
            Toast.makeText(this, "已複製六位數配對碼", Toast.LENGTH_SHORT).show();
        }
    }

    private void sharePairingLink() {
        if (TextUtils.isEmpty(rawPairingUrl)) {
            return;
        }
        String elderName = appPrefs.getElderName();
        String subject = TextUtils.isEmpty(elderName)
                ? "智藥管家家屬照護快速配對"
                : (elderName + " 的智藥管家家屬照護配對");
        String body = "點開下方連結即可免輸入配對碼，直接開啟家屬照護總覽（15 分鐘內有效）：\n"
                + rawPairingUrl
                + "\n或手動輸入 6 位數配對碼：" + rawPairingCode;
        Intent shareIntent = new Intent(Intent.ACTION_SEND);
        shareIntent.setType("text/plain");
        shareIntent.putExtra(Intent.EXTRA_SUBJECT, subject);
        shareIntent.putExtra(Intent.EXTRA_TEXT, body);
        startActivity(Intent.createChooser(shareIntent, "分享快速配對連結給家人"));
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
        String candidateUrl = etServerUrl.getText().toString();
        tvConnectionStatus.setVisibility(View.VISIBLE);
        tvConnectionStatus.setText("連線測試中...");
        tvConnectionStatus.setTextColor(getColor(R.color.text_secondary));
        btnTestConnection.setEnabled(false);

        apiClient.checkHealth(candidateUrl, new SmartMedApiClient.HealthCallback() {
            @Override
            public void onSuccess(HealthStatus health) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                btnTestConnection.setEnabled(true);
                String msg = health.kbIntegrityOk
                        ? "連線正常，已完成用藥知識庫準備（共 " + health.kbDrugsCount + " 筆資料）。"
                        : "連線正常，雲端服務運作中。";
                tvConnectionStatus.setText(msg);
                tvConnectionStatus.setTextColor(getColor(R.color.success_green));
            }

            @Override
            public void onError(String error) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                btnTestConnection.setEnabled(true);
                tvConnectionStatus.setText("連線失敗：" + DisplayTextSanitizer.sanitize(error));
                tvConnectionStatus.setTextColor(getColor(R.color.danger_red));
            }
        });
    }

    private void showTestAccountPickerDialog() {
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            Toast.makeText(this, "請先設定並儲存有效的雲端服務位址。", Toast.LENGTH_LONG).show();
            return;
        }
        String[] labels = new String[]{
                "王阿公（72歲・跨院衝突與過敏案例）",
                "林奶奶（68歲・單純慢箋穩定案例）",
                "重設為空白新帳號"
        };
        String[] keys = new String[]{
                "wang_conflict",
                "lin_steady",
                "reset_empty"
        };
        new AlertDialog.Builder(this)
                .setTitle("選擇要載入的測試帳號")
                .setItems(labels, (dialog, which) -> loadSelectedTestPersona(serverUrl, keys[which]))
                .setNegativeButton("取消", null)
                .show();
    }

    private void loadSelectedTestPersona(String serverUrl, String personaKey) {
        Toast.makeText(this, "正在載入測試資料...", Toast.LENGTH_SHORT).show();
        apiClient.loadTestPersona(serverUrl, personaKey, new SmartMedApiClient.LoadPersonaCallback() {
            @Override
            public void onSuccess(LoadPersonaResponse res) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                if (res.profile != null) {
                    appPrefs.applyProfile(res.profile);
                }
                appPrefs.saveCachedSchedule(serverUrl, res.todaySchedule);
                appPrefs.saveCachedSafetyReport(serverUrl, res.safetyReport);
                if (appPrefs.isDoseReminderEnabled() && ReminderModule.hasNotificationPermission(SettingsFamilyActivity.this)) {
                    ReminderModule.scheduleSlotReminders(SettingsFamilyActivity.this, res.todaySchedule);
                }
                SmartMedWidgetProvider.updateAllWidgets(SettingsFamilyActivity.this);
                refreshCaregiverInfo();
                String msg = !TextUtils.isEmpty(res.messageZh) ? res.messageZh : "已完成測試帳號切換。";
                Toast.makeText(SettingsFamilyActivity.this, msg, Toast.LENGTH_LONG).show();
            }

            @Override
            public void onError(String error) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                Toast.makeText(
                        SettingsFamilyActivity.this,
                        "載入失敗：" + DisplayTextSanitizer.sanitize(error),
                        Toast.LENGTH_LONG
                ).show();
            }
        });
    }

    private void showBugReportDialog() {
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            Toast.makeText(this, "請先設定並儲存有效的雲端服務位址。", Toast.LENGTH_LONG).show();
            return;
        }
        LinearLayout container = new LinearLayout(this);
        container.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) (18 * getResources().getDisplayMetrics().density);
        container.setPadding(pad, pad / 2, pad, pad / 2);

        TextView lblName = new TextView(this);
        lblName.setText("回報人稱呼（選填）");
        lblName.setTextSize(17f);
        container.addView(lblName);

        EditText etName = new EditText(this);
        etName.setHint("例如：組員小明");
        etName.setInputType(InputType.TYPE_CLASS_TEXT);
        etName.setText(appPrefs.getElderName());
        container.addView(etName);

        TextView lblCat = new TextView(this);
        lblCat.setText("問題分類");
        lblCat.setTextSize(17f);
        lblCat.setPadding(0, pad / 2, 0, 0);
        container.addView(lblCat);

        String[] catLabels = new String[]{
                "畫面排版異常",
                "藥單辨識錯誤",
                "藥丸核對異常",
                "連線或同步問題",
                "其他建議"
        };
        String[] catKeys = new String[]{
                "ui",
                "ocr",
                "pill_verify",
                "network",
                "other"
        };
        Spinner spCat = new Spinner(this);
        ArrayAdapter<String> adapter = new ArrayAdapter<>(this, android.R.layout.simple_spinner_item, catLabels);
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        spCat.setAdapter(adapter);
        container.addView(spCat);

        TextView lblDesc = new TextView(this);
        lblDesc.setText("請簡述遇到的狀況");
        lblDesc.setTextSize(17f);
        lblDesc.setPadding(0, pad / 2, 0, 0);
        container.addView(lblDesc);

        EditText etDesc = new EditText(this);
        etDesc.setHint("例如：在某個畫面按下按鈕沒有反應");
        etDesc.setMinLines(3);
        etDesc.setMaxLines(6);
        etDesc.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        container.addView(etDesc);

        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle("問題回報與意見回饋")
                .setView(container)
                .setPositiveButton("送出回報", null)
                .setNegativeButton("取消", null)
                .create();

        dialog.setOnShowListener(d -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String desc = etDesc.getText().toString().trim();
            String lastErr = CrashReportStore.getLastError(SettingsFamilyActivity.this);
            if (desc.isEmpty() && lastErr.isEmpty()) {
                etDesc.setError("請簡單填寫遇到的問題");
                return;
            }
            BugReportRequest req = new BugReportRequest();
            req.reporterName = etName.getText().toString().trim();
            int idx = Math.max(0, Math.min(spCat.getSelectedItemPosition(), catKeys.length - 1));
            req.category = catKeys[idx];
            req.screenName = "SettingsFamilyActivity";
            req.description = desc.isEmpty() ? "使用者透過設定頁手動送出錯誤紀錄" : desc;
            req.appVersion = "2.0.4";
            req.deviceModel = Build.MANUFACTURER + " " + Build.MODEL;
            req.androidSdk = Build.VERSION.RELEASE;
            req.serverUrl = serverUrl;
            req.logExcerpt = lastErr;

            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);
            apiClient.submitBugReport(serverUrl, req, new SmartMedApiClient.BugReportCallback() {
                @Override
                public void onSuccess(BugReportResponse response) {
                    if (isFinishing() || isDestroyed()) {
                        return;
                    }
                    dialog.dismiss();
                    Toast.makeText(SettingsFamilyActivity.this, response.messageZh, Toast.LENGTH_LONG).show();
                }

                @Override
                public void onError(String error) {
                    if (isFinishing() || isDestroyed()) {
                        return;
                    }
                    dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(true);
                    Toast.makeText(
                            SettingsFamilyActivity.this,
                            "回報失敗：" + DisplayTextSanitizer.sanitize(error),
                            Toast.LENGTH_LONG
                    ).show();
                }
            });
        }));
        dialog.show();
    }
}
