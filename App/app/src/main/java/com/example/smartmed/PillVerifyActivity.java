package com.example.smartmed;

import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.os.Bundle;
import android.provider.MediaStore;
import android.text.TextUtils;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.annotation.NonNull;
import androidx.appcompat.app.AlertDialog;
import androidx.core.content.FileProvider;
import androidx.core.widget.NestedScrollView;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.AdherenceSlotRequest;
import com.example.smartmed.model.AdherenceSyncItem;
import com.example.smartmed.model.LasaPair;
import com.example.smartmed.model.PillVerifyResponse;
import com.example.smartmed.model.SafetyAlert;
import com.example.smartmed.model.SafetyReport;
import com.example.smartmed.model.TodaySchedule;
import com.example.smartmed.network.SmartMedApiClient;
import com.example.smartmed.reminder.ReminderModule;
import com.example.smartmed.util.CriticalMedAlertHelper;
import com.example.smartmed.util.DisplayTextSanitizer;
import com.example.smartmed.util.ImagePreprocessor;
import com.example.smartmed.util.TimingMapper;
import com.example.smartmed.util.TtsHelper;
import com.google.android.material.button.MaterialButton;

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
 * 拍藥丸核對頁面：支援時段切換、拍照／相簿選取、六種核對結果顯示、翻面再拍與服藥標記。
 */
public class PillVerifyActivity extends BaseActivity {

    public static final String EXTRA_SLOT_KEY = "extra_slot_key";

    private AppPrefs appPrefs;
    private SmartMedApiClient apiClient;
    private TtsHelper ttsHelper;
    private final ExecutorService imageExecutor = Executors.newSingleThreadExecutor();

    private String selectedSlotKey = "morning";
    private TodaySchedule currentSchedule;
    private SafetyReport currentSafetyReport;
    private PillVerifyResponse latestResponse;
    private Bitmap latestAnnotatedBitmap;
    private File rawPhotoFile;
    private boolean isVerifying = false;
    private boolean isSubmittingAdherence = false;

    private MaterialButton btnSlotMorning, btnSlotNoon, btnSlotEvening, btnSlotBedtime;
    private MaterialButton btnCamera, btnGallery, btnFlipRetake, btnPrimaryAction, btnSecondaryAction;
    private NestedScrollView scrollVerifyBody;
    private TextView tvVerifyCriticalBanner, tvExpectedHeader, tvExpectedSummary;
    private LinearLayout layoutLoading, layoutResult, layoutVerdictBanner, layoutFlipBanner, layoutMissingPills, layoutBottomActions;
    private TextView tvLoadingStatus, tvVerdictTitle, tvVerdictCounts, tvVerdictSummary, tvFlipMessage;
    private TextView tvLookalikeBanner, tvMissingBody, tvDetectedHeader;
    private View cardAnnotatedPreview;
    private ImageView ivAnnotatedPreview;
    private DetectedPillAdapter pillAdapter;

    private final ActivityResultLauncher<Intent> cameraLauncher = registerForActivityResult(
            new ActivityResultContracts.StartActivityForResult(),
            result -> {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                if (result.getResultCode() == RESULT_OK && rawPhotoFile != null && rawPhotoFile.exists()) {
                    handleSelectedPhoto(rawPhotoFile);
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
                    copyGalleryAndVerify(uri);
                } else {
                    Toast.makeText(this, "尚未選取相片", Toast.LENGTH_SHORT).show();
                }
            }
    );

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_pill_verify);

        appPrefs = new AppPrefs(this);
        apiClient = new SmartMedApiClient(this);
        ttsHelper = new TtsHelper(this);

        String extraSlot = getIntent().getStringExtra(EXTRA_SLOT_KEY);
        if (!TextUtils.isEmpty(extraSlot)) {
            selectedSlotKey = extraSlot.trim().toLowerCase(Locale.ROOT);
        }

        bindViews();
        loadInitialScheduleAndRender();
    }

    private void bindViews() {
        Button btnBack = findViewById(R.id.btn_verify_back);
        Button btnSpeak = findViewById(R.id.btn_verify_speak);
        scrollVerifyBody = findViewById(R.id.scroll_verify_body);
        btnSlotMorning = findViewById(R.id.btn_slot_morning);
        btnSlotNoon = findViewById(R.id.btn_slot_noon);
        btnSlotEvening = findViewById(R.id.btn_slot_evening);
        btnSlotBedtime = findViewById(R.id.btn_slot_bedtime);

        tvVerifyCriticalBanner = findViewById(R.id.tv_verify_critical_banner);
        tvExpectedHeader = findViewById(R.id.tv_expected_header);
        tvExpectedSummary = findViewById(R.id.tv_expected_summary);
        btnCamera = findViewById(R.id.btn_verify_camera);
        btnGallery = findViewById(R.id.btn_verify_gallery);

        layoutLoading = findViewById(R.id.layout_verify_loading);
        tvLoadingStatus = findViewById(R.id.tv_verify_loading_status);
        layoutResult = findViewById(R.id.layout_verify_result);
        layoutVerdictBanner = findViewById(R.id.layout_verdict_banner);
        tvVerdictTitle = findViewById(R.id.tv_verdict_title);
        tvVerdictCounts = findViewById(R.id.tv_verdict_counts);
        tvVerdictSummary = findViewById(R.id.tv_verdict_summary);

        layoutFlipBanner = findViewById(R.id.layout_flip_banner);
        tvFlipMessage = findViewById(R.id.tv_flip_message);
        btnFlipRetake = findViewById(R.id.btn_flip_retake);

        tvLookalikeBanner = findViewById(R.id.tv_lasa_banner);
        layoutMissingPills = findViewById(R.id.layout_missing_pills);
        tvMissingBody = findViewById(R.id.tv_missing_pills_body);
        cardAnnotatedPreview = findViewById(R.id.card_annotated_preview);
        ivAnnotatedPreview = findViewById(R.id.iv_annotated_preview);
        tvDetectedHeader = findViewById(R.id.tv_detected_list_header);

        RecyclerView rvPills = findViewById(R.id.rv_detected_pills);
        pillAdapter = new DetectedPillAdapter();
        rvPills.setLayoutManager(new LinearLayoutManager(this));
        rvPills.setAdapter(pillAdapter);

        layoutBottomActions = findViewById(R.id.layout_verify_bottom_actions);
        btnPrimaryAction = findViewById(R.id.btn_verify_primary_action);
        btnSecondaryAction = findViewById(R.id.btn_verify_secondary_action);

        btnBack.setOnClickListener(v -> finish());
        btnSpeak.setOnClickListener(v -> speakCurrentSummary());

        btnSlotMorning.setOnClickListener(v -> selectSlot("morning"));
        btnSlotNoon.setOnClickListener(v -> selectSlot("noon"));
        btnSlotEvening.setOnClickListener(v -> selectSlot("evening"));
        btnSlotBedtime.setOnClickListener(v -> selectSlot("bedtime"));

        btnCamera.setOnClickListener(v -> {
            if (!isVerifying) {
                openCamera();
            }
        });
        btnGallery.setOnClickListener(v -> {
            if (!isVerifying) {
                galleryLauncher.launch("image/*");
            }
        });
        View btnMultiEnroll = findViewById(R.id.btn_open_multi_packet_enroll);
        if (btnMultiEnroll != null) {
            btnMultiEnroll.setOnClickListener(v ->
                    startActivity(new Intent(this, MultiPacketEnrollActivity.class)));
        }
        btnFlipRetake.setOnClickListener(v -> {
            if (!isVerifying) {
                openCamera();
            }
        });

        ivAnnotatedPreview.setOnClickListener(v -> showZoomedPreviewDialog());
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshTodayScheduleFromCloud();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        ImagePreprocessor.safeDelete(rawPhotoFile);
        rawPhotoFile = null;
        imageExecutor.shutdownNow();
        if (ttsHelper != null) {
            ttsHelper.shutdown();
        }
    }

    private void loadInitialScheduleAndRender() {
        String serverUrl = appPrefs.getServerUrl();
        TodaySchedule cached = appPrefs.getCachedSchedule(serverUrl);
        currentSafetyReport = appPrefs.getCachedSafetyReport(serverUrl);
        String todayStr = new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date());
        currentSchedule = (cached != null)
                ? (todayStr.equals(cached.date) ? cached : TodaySchedule.resetForDate(cached, todayStr))
                : null;
        if (TextUtils.isEmpty(getIntent().getStringExtra(EXTRA_SLOT_KEY))
                && currentSchedule != null
                && !TextUtils.isEmpty(currentSchedule.currentSlotKey)) {
            selectedSlotKey = currentSchedule.currentSlotKey;
        }
        updateSlotSelectorUI();
        renderExpectedPills();
    }

    private void refreshTodayScheduleFromCloud() {
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            return;
        }
        apiClient.getTodaySchedule(serverUrl, null, new SmartMedApiClient.TodayScheduleCallback() {
            @Override
            public void onSuccess(SmartMedApiClient.TodayScheduleResponse response) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                if (response != null && response.safetyReport != null) {
                    currentSafetyReport = response.safetyReport;
                    appPrefs.saveCachedSafetyReport(serverUrl, response.safetyReport);
                }
                if (response != null && response.schedule != null) {
                    currentSchedule = response.schedule;
                    appPrefs.saveCachedSchedule(serverUrl, response.schedule);
                    ReminderModule.scheduleSlotReminders(PillVerifyActivity.this, response.schedule, currentSafetyReport);
                    renderExpectedPills();
                }
            }

            @Override
            public void onError(String error) {
                // 保持離線快取內容即可
            }
        });
    }

    private void selectSlot(String slotKey) {
        if (isVerifying) {
            return;
        }
        selectedSlotKey = slotKey;
        latestResponse = null;
        latestAnnotatedBitmap = null;
        layoutResult.setVisibility(View.GONE);
        layoutBottomActions.setVisibility(View.GONE);
        btnCamera.setVisibility(View.VISIBLE);
        btnGallery.setVisibility(View.VISIBLE);
        updateSlotSelectorUI();
        renderExpectedPills();
    }

    private void updateSlotSelectorUI() {
        styleSlotButton(btnSlotMorning, "morning".equals(selectedSlotKey));
        styleSlotButton(btnSlotNoon, "noon".equals(selectedSlotKey));
        styleSlotButton(btnSlotEvening, "evening".equals(selectedSlotKey));
        styleSlotButton(btnSlotBedtime, "bedtime".equals(selectedSlotKey));
    }

    private void styleSlotButton(MaterialButton btn, boolean selected) {
        int bg = getColor(selected ? R.color.almanac_vermilion : R.color.card_white);
        int fg = getColor(selected ? R.color.white : R.color.text_primary);
        btn.setBackgroundTintList(ColorStateList.valueOf(bg));
        btn.setTextColor(fg);
    }

    private void renderExpectedPills() {
        tvExpectedHeader.setText(TimingMapper.slotKeyToLabelZh(selectedSlotKey) + "應服藥品");
        if (currentSchedule == null) {
            if (tvVerifyCriticalBanner != null) {
                tvVerifyCriticalBanner.setVisibility(View.GONE);
            }
            tvExpectedSummary.setText("目前尚未取得本餐藥單，您仍可直接拍照核對藥丸。");
            return;
        }
        TodaySchedule.ScheduleSlot slot = currentSchedule.findSlot(selectedSlotKey);
        if (slot == null || slot.meds == null || slot.meds.isEmpty()) {
            if (tvVerifyCriticalBanner != null) {
                tvVerifyCriticalBanner.setVisibility(View.GONE);
            }
            tvExpectedSummary.setText("此時段目前沒有排定固定服藥項目；若要核對其他餐次，請點上方時段切換。");
            return;
        }
        List<CriticalMedAlertHelper.CriticalMedMatch> slotCritical =
                CriticalMedAlertHelper.findSlotCriticalMeds(slot, currentSafetyReport);
        if (tvVerifyCriticalBanner != null) {
            if (!slotCritical.isEmpty()) {
                boolean hasAllergy = CriticalMedAlertHelper.hasAnyAllergy(slotCritical);
                String names = String.join("、", CriticalMedAlertHelper.uniqueDisplayNames(slotCritical));
                tvVerifyCriticalBanner.setText(hasAllergy
                        ? ("本餐含過敏藥（" + names + "），先不要吃，先問藥師！")
                        : ("本餐有危急用藥提醒（" + names + "），請先問藥師再服用！"));
                tvVerifyCriticalBanner.setVisibility(View.VISIBLE);
            } else {
                tvVerifyCriticalBanner.setVisibility(View.GONE);
            }
        }
        StringBuilder sb = new StringBuilder();
        sb.append("共有 ").append(slot.totalCount).append(" 項藥品（目前狀態：")
                .append(TimingMapper.slotStatusToZh(slot.status)).append("）");
        for (TodaySchedule.SlotMedItem med : slot.meds) {
            String purpose = med.getPurposeTag();
            SafetyAlert critAlert = CriticalMedAlertHelper.findCriticalAlert(med, currentSafetyReport);
            boolean taken = "TAKEN".equalsIgnoreCase(med.status);
            sb.append("\n• ").append(med.getPrimaryDisplayName());
            if (!purpose.isEmpty()) {
                sb.append("（").append(purpose).append("）");
            }
            sb.append("：每次 ").append(com.example.smartmed.model.MedItem.formatNumber(med.dosePerTime))
                    .append(" ").append(med.getSafeUnit())
                    .append("（").append(TimingMapper.toDisplayTiming(med.timing, false)).append("）");
            String hint = buildAppearanceSummary(med);
            if (!hint.isEmpty()) {
                sb.append("\n  外觀：").append(hint);
            }
            if (critAlert != null) {
                sb.append("\n  【警告】").append(CriticalMedAlertHelper.formatMedWarningTag(critAlert, taken));
            }
        }
        tvExpectedSummary.setText(sb.toString());
    }

    private static String buildAppearanceSummary(TodaySchedule.SlotMedItem med) {
        List<String> parts = new ArrayList<>();
        if (med.appearance != null) {
            if (!TextUtils.isEmpty(med.appearance.colorZh)) {
                parts.add(med.appearance.colorZh);
            }
            if (!TextUtils.isEmpty(med.appearance.shapeZh)) {
                parts.add(med.appearance.shapeZh);
            }
            if (!TextUtils.isEmpty(med.appearance.imprint1)) {
                parts.add("刻字 " + med.appearance.imprint1);
            }
        }
        if (parts.isEmpty() && !TextUtils.isEmpty(med.visualHint)) {
            parts.add(DisplayTextSanitizer.sanitize(med.visualHint));
        }
        return String.join("・", parts);
    }

    private void openCamera() {
        Intent takePictureIntent = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
        try {
            ImagePreprocessor.safeDelete(rawPhotoFile);
            rawPhotoFile = File.createTempFile("smartmed_pill_", ".jpg", getCacheDir());
            Uri photoUri = FileProvider.getUriForFile(
                    this,
                    getPackageName() + ".fileprovider",
                    rawPhotoFile
            );
            takePictureIntent.putExtra(MediaStore.EXTRA_OUTPUT, photoUri);
            cameraLauncher.launch(takePictureIntent);
        } catch (IOException e) {
            Toast.makeText(this, "無法建立拍照暫存檔，請再試一次。", Toast.LENGTH_SHORT).show();
        } catch (android.content.ActivityNotFoundException e) {
            Toast.makeText(this, "找不到相機程式，請改用「從相簿選取」。", Toast.LENGTH_LONG).show();
        }
    }

    private void copyGalleryAndVerify(Uri uri) {
        setVerifyingState(true, "正在讀取相片...");
        imageExecutor.execute(() -> {
            try {
                ImagePreprocessor.safeDelete(rawPhotoFile);
                rawPhotoFile = ImagePreprocessor.copyUriToCache(this, uri);
                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) {
                        return;
                    }
                    handleSelectedPhoto(rawPhotoFile);
                });
            } catch (Exception e) {
                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) {
                        return;
                    }
                    setVerifyingState(false, "");
                    Toast.makeText(this, "讀取相片失敗，請改選其他照片。", Toast.LENGTH_LONG).show();
                });
            }
        });
    }

    private void handleSelectedPhoto(File sourceFile) {
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            setVerifyingState(false, "");
            Toast.makeText(this, "尚未設定連線位址，請先到「設定家人」輸入服務位址並測試連線。", Toast.LENGTH_LONG).show();
            return;
        }
        setVerifyingState(true, "正在整理相片並比對藥丸...");
        boolean compressEnabled = appPrefs.isCompressEnabled();
        imageExecutor.execute(() -> {
            ImagePreprocessor.ProcessedImage prepared = null;
            try {
                prepared = ImagePreprocessor.prepareForUpload(this, sourceFile, compressEnabled);
                final ImagePreprocessor.ProcessedImage finalPrepared = prepared;
                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) {
                        cleanupPreparedFile(finalPrepared);
                        return;
                    }
                    uploadForVerification(serverUrl, finalPrepared);
                });
            } catch (Exception e) {
                cleanupPreparedFile(prepared);
                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) {
                        return;
                    }
                    setVerifyingState(false, "");
                    Toast.makeText(this, "相片處理失敗，請重新拍攝清楚的照片。", Toast.LENGTH_LONG).show();
                });
            }
        });
    }

    private void uploadForVerification(String serverUrl, ImagePreprocessor.ProcessedImage prepared) {
        setVerifyingState(true, "正在核對桌上藥丸與本餐藥單，請稍候...");
        String todayStr = new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date());
        apiClient.verifyPills(
                serverUrl,
                prepared.file,
                prepared.mimeType,
                selectedSlotKey,
                todayStr,
                new SmartMedApiClient.PillVerifyCallback() {
                    @Override
                    public void onSuccess(PillVerifyResponse response) {
                        cleanupPreparedFile(prepared);
                        if (isFinishing() || isDestroyed()) {
                            return;
                        }
                        setVerifyingState(false, "");
                        latestResponse = response;
                        renderVerificationResult(response);
                        if (appPrefs.isVoiceReminderEnabled()) {
                            speakCurrentSummary();
                        }
                    }

                    @Override
                    public void onError(String error) {
                        cleanupPreparedFile(prepared);
                        if (isFinishing() || isDestroyed()) {
                            return;
                        }
                        setVerifyingState(false, "");
                        new AlertDialog.Builder(PillVerifyActivity.this)
                                .setTitle("藥丸核對失敗")
                                .setMessage(DisplayTextSanitizer.sanitize(error))
                                .setPositiveButton("重新拍一張", (d, w) -> openCamera())
                                .setNegativeButton("關閉", null)
                                .show();
                    }
                }
        );
    }

    private void cleanupPreparedFile(ImagePreprocessor.ProcessedImage prepared) {
        if (prepared != null && prepared.isGeneratedTempFile && !prepared.file.equals(rawPhotoFile)) {
            ImagePreprocessor.safeDelete(prepared.file);
        }
        ImagePreprocessor.safeDelete(rawPhotoFile);
        rawPhotoFile = null;
    }

    private void setVerifyingState(boolean verifying, String statusText) {
        isVerifying = verifying;
        layoutLoading.setVisibility(verifying ? View.VISIBLE : View.GONE);
        if (!TextUtils.isEmpty(statusText)) {
            tvLoadingStatus.setText(statusText);
        }
        btnCamera.setEnabled(!verifying);
        btnGallery.setEnabled(!verifying);
        btnFlipRetake.setEnabled(!verifying);
        btnSlotMorning.setEnabled(!verifying);
        btnSlotNoon.setEnabled(!verifying);
        btnSlotEvening.setEnabled(!verifying);
        btnSlotBedtime.setEnabled(!verifying);
    }

    private void renderVerificationResult(PillVerifyResponse res) {
        if (res == null) {
            return;
        }
        layoutResult.setVisibility(View.VISIBLE);

        String verdictKey = res.verdict != null ? res.verdict.trim().toUpperCase(Locale.ROOT) : "";
        String verdictTitle = DisplayTextSanitizer.formatVerdictZh(verdictKey);
        tvVerdictTitle.setText(verdictTitle);

        if ("MATCH".equals(verdictKey)) {
            layoutVerdictBanner.setBackgroundResource(R.drawable.bg_banner_teal);
            tvVerdictTitle.setTextColor(getColor(R.color.success_green));
        } else if ("LOW_CONFIDENCE_RETRY".equals(verdictKey) || "COUNT_MISMATCH".equals(verdictKey)) {
            layoutVerdictBanner.setBackgroundResource(R.drawable.bg_banner_danger);
            tvVerdictTitle.setTextColor(getColor(R.color.danger_red));
        } else {
            layoutVerdictBanner.setBackgroundResource(R.drawable.bg_banner_warn);
            tvVerdictTitle.setTextColor(getColor(R.color.warn_orange));
        }

        String countsLine = formatCountsLine(res);
        tvVerdictCounts.setText(countsLine);
        tvVerdictCounts.setVisibility(countsLine.isEmpty() ? View.GONE : View.VISIBLE);

        String summary = DisplayTextSanitizer.sanitize(res.summaryZh);
        if (summary.isEmpty()) {
            summary = verdictTitle;
        }
        tvVerdictSummary.setText(summary);

        // 翻面再拍引導
        List<Integer> flipIndexes = new ArrayList<>();
        if (res.detectedPills != null) {
            for (PillVerifyResponse.DetectedPill pill : res.detectedPills) {
                if (pill != null && pill.flipToVerify) {
                    flipIndexes.add(pill.index > 0 ? pill.index : flipIndexes.size() + 1);
                }
            }
        }
        if ("LOOKALIKE_FLIP_TO_VERIFY".equals(verdictKey) || !flipIndexes.isEmpty()) {
            layoutFlipBanner.setVisibility(View.VISIBLE);
            if (!flipIndexes.isEmpty()) {
                StringBuilder fb = new StringBuilder("請將第 ");
                for (int i = 0; i < flipIndexes.size(); i++) {
                    if (i > 0) fb.append("、");
                    fb.append("#").append(flipIndexes.get(i));
                }
                fb.append(" 顆藥丸翻面後再拍一張，好確認上面刻字。");
                tvFlipMessage.setText(fb.toString());
            } else {
                tvFlipMessage.setText("這幾顆藥丸外觀很像，請翻面露出刻字後再拍一張確認。");
            }
        } else {
            layoutFlipBanner.setVisibility(View.GONE);
        }

        // 外觀相似提醒
        if (res.lasaPairs != null && !res.lasaPairs.isEmpty()) {
            StringBuilder lb = new StringBuilder("外觀相似藥物提醒：");
            for (int i = 0; i < res.lasaPairs.size(); i++) {
                LasaPair pair = res.lasaPairs.get(i);
                if (pair == null) continue;
                lb.append("\n• ");
                if (!TextUtils.isEmpty(pair.warningZh)) {
                    lb.append(DisplayTextSanitizer.sanitize(pair.warningZh));
                } else {
                    lb.append(pair.medA).append(" 與 ").append(pair.medB).append(" 外觀相近，請留意刻字。");
                }
            }
            tvLookalikeBanner.setText(lb.toString());
            tvLookalikeBanner.setVisibility(View.VISIBLE);
        } else {
            tvLookalikeBanner.setVisibility(View.GONE);
        }

        // 漏拿藥品清單
        if (res.missingPills != null && !res.missingPills.isEmpty()) {
            StringBuilder mb = new StringBuilder();
            for (int i = 0; i < res.missingPills.size(); i++) {
                PillVerifyResponse.MissingPill mp = res.missingPills.get(i);
                if (mp == null) continue;
                if (i > 0) mb.append("\n");
                mb.append("• ").append(!TextUtils.isEmpty(mp.name) ? mp.name : "藥品")
                        .append("：少 ").append(mp.missingCount).append(" 份");
                if (mp.missingHalf > 0 || mp.missingWhole > 0) {
                    mb.append("（整顆 ").append(mp.missingWhole).append("、半顆 ").append(mp.missingHalf).append("）");
                }
                List<String> desc = new ArrayList<>();
                if (!TextUtils.isEmpty(mp.colorZh)) desc.add(mp.colorZh);
                if (!TextUtils.isEmpty(mp.shapeZh)) desc.add(mp.shapeZh);
                if (!TextUtils.isEmpty(mp.imprint)) desc.add("刻字 " + mp.imprint);
                if (!desc.isEmpty()) {
                    mb.append(" — ").append(String.join("・", desc));
                }
            }
            tvMissingBody.setText(mb.toString());
            layoutMissingPills.setVisibility(View.VISIBLE);
        } else {
            layoutMissingPills.setVisibility(View.GONE);
        }

        // 標註結果照片（安全剝除 Data URI 前綴）
        byte[] previewBytes = DisplayTextSanitizer.decodeBase64Image(res.annotatedPreviewBase64);
        if (previewBytes != null && previewBytes.length > 0) {
            Bitmap bmp = BitmapFactory.decodeByteArray(previewBytes, 0, previewBytes.length);
            if (bmp != null) {
                latestAnnotatedBitmap = bmp;
                ivAnnotatedPreview.setImageBitmap(bmp);
                cardAnnotatedPreview.setVisibility(View.VISIBLE);
            } else {
                latestAnnotatedBitmap = null;
                cardAnnotatedPreview.setVisibility(View.GONE);
            }
        } else {
            latestAnnotatedBitmap = null;
            cardAnnotatedPreview.setVisibility(View.GONE);
        }

        // 逐顆清單
        List<PillVerifyResponse.DetectedPill> detected = res.detectedPills != null
                ? res.detectedPills
                : new ArrayList<>();
        TodaySchedule.ScheduleSlot currentSlot = currentSchedule != null
                ? currentSchedule.findSlot(selectedSlotKey)
                : null;
        pillAdapter.submitList(detected, currentSlot, currentSafetyReport);
        tvDetectedHeader.setVisibility(detected.isEmpty() ? View.GONE : View.VISIBLE);

        configureBottomActions(verdictKey);
        btnCamera.setVisibility(View.GONE);
        btnGallery.setVisibility(View.GONE);
        if (scrollVerifyBody != null) {
            scrollVerifyBody.post(() -> {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                scrollVerifyBody.smoothScrollTo(0, layoutResult.getTop());
            });
        }
    }

    private String formatCountsLine(PillVerifyResponse res) {
        if (res.expectedCount == 0 && res.detectedCount == 0) {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        sb.append("本餐應服 ").append(res.expectedCount).append(" 顆");
        if (res.expectedHalfCount > 0) {
            sb.append("（整顆 ").append(res.expectedWholeCount)
                    .append(" + 半顆 ").append(res.expectedHalfCount).append("）");
        }
        sb.append(" ｜ 畫面偵測 ").append(res.detectedCount).append(" 顆");
        if (res.detectedHalfCount > 0) {
            sb.append("（整顆 ").append(res.detectedWholeCount)
                    .append(" + 半顆 ").append(res.detectedHalfCount).append("）");
        }
        return sb.toString();
    }

    private void promptRetakeSource() {
        if (isVerifying || isFinishing() || isDestroyed()) {
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle("選擇重拍照片來源")
                .setItems(new String[]{"立即拍照", "從相簿選取"}, (dialog, which) -> {
                    if (which == 0) {
                        openCamera();
                    } else {
                        galleryLauncher.launch("image/*");
                    }
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void configureBottomActions(String verdictKey) {
        layoutBottomActions.setVisibility(View.VISIBLE);
        if ("MATCH".equals(verdictKey)) {
            btnPrimaryAction.setVisibility(View.VISIBLE);
            btnPrimaryAction.setText("標記本時段已服藥");
            btnPrimaryAction.setBackgroundTintList(ColorStateList.valueOf(getColor(R.color.success_green)));
            btnPrimaryAction.setTextColor(getColor(R.color.white));
            btnPrimaryAction.setOnClickListener(v -> submitVerifiedAdherence());

            btnSecondaryAction.setVisibility(View.VISIBLE);
            btnSecondaryAction.setText("重新拍一張");
            btnSecondaryAction.setOnClickListener(v -> promptRetakeSource());
        } else if ("COUNT_MISMATCH".equals(verdictKey)
                || "LOOKALIKE_FLIP_TO_VERIFY".equals(verdictKey)
                || "LOOKALIKE_CONFIRM_IMPRINT".equals(verdictKey)) {
            btnPrimaryAction.setVisibility(View.VISIBLE);
            btnPrimaryAction.setText("重新拍照核對");
            btnPrimaryAction.setBackgroundTintList(ColorStateList.valueOf(getColor(R.color.almanac_vermilion)));
            btnPrimaryAction.setTextColor(getColor(R.color.white));
            btnPrimaryAction.setOnClickListener(v -> promptRetakeSource());

            btnSecondaryAction.setVisibility(View.VISIBLE);
            btnSecondaryAction.setText("我已自行確認，仍標記已服藥");
            btnSecondaryAction.setOnClickListener(v -> submitVerifiedAdherence());
        } else if ("NO_ACTIVE_SLOT".equals(verdictKey)) {
            btnPrimaryAction.setVisibility(View.VISIBLE);
            btnPrimaryAction.setText("改選其他時段再試");
            btnPrimaryAction.setBackgroundTintList(ColorStateList.valueOf(getColor(R.color.almanac_vermilion)));
            btnPrimaryAction.setTextColor(getColor(R.color.white));
            btnPrimaryAction.setOnClickListener(v -> Toast.makeText(
                    this, "請點頁面上方的早/中/晚/睡前時段按鈕切換。", Toast.LENGTH_SHORT).show());

            btnSecondaryAction.setVisibility(View.GONE);
        } else {
            // LOW_CONFIDENCE_RETRY 或其他需重拍狀況：隱藏標記服藥按鈕
            btnPrimaryAction.setVisibility(View.VISIBLE);
            btnPrimaryAction.setText("重新拍一張");
            btnPrimaryAction.setBackgroundTintList(ColorStateList.valueOf(getColor(R.color.almanac_vermilion)));
            btnPrimaryAction.setTextColor(getColor(R.color.white));
            btnPrimaryAction.setOnClickListener(v -> promptRetakeSource());

            btnSecondaryAction.setVisibility(View.GONE);
        }
    }

    private void submitVerifiedAdherence() {
        if (isSubmittingAdherence) {
            return;
        }
        TodaySchedule.ScheduleSlot slot = currentSchedule != null
                ? currentSchedule.findSlot(selectedSlotKey)
                : null;
        List<CriticalMedAlertHelper.CriticalMedMatch> criticalPending =
                CriticalMedAlertHelper.findUnattendedCriticalMeds(slot, currentSafetyReport);
        if (!criticalPending.isEmpty()) {
            boolean hasAllergy = CriticalMedAlertHelper.hasAnyAllergy(criticalPending);
            new AlertDialog.Builder(this)
                    .setTitle(hasAllergy ? "含過敏藥，先不要吃！" : "有危急用藥提醒，先問藥師！")
                    .setMessage(CriticalMedAlertHelper.buildMarkTakenConfirmMessage(slot, currentSafetyReport))
                    .setNegativeButton("先不要吃（取消）", null)
                    .setPositiveButton("我已詢問藥師，仍標記已服藥", (d, w) -> performSubmitVerifiedAdherence())
                    .show();
            return;
        }
        performSubmitVerifiedAdherence();
    }

    private void performSubmitVerifiedAdherence() {
        if (isSubmittingAdherence) {
            return;
        }
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            Toast.makeText(this, "尚未設定連線位址，無法儲存服藥紀錄。", Toast.LENGTH_LONG).show();
            return;
        }

        isSubmittingAdherence = true;
        btnPrimaryAction.setEnabled(false);
        btnSecondaryAction.setEnabled(false);

        String todayStr = new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date());
        AdherenceSlotRequest req = new AdherenceSlotRequest();
        req.slotKey = selectedSlotKey;
        req.scheduledDate = todayStr;
        req.status = "TAKEN";
        req.verifiedByPillCheck = true;

        apiClient.markAdherenceSlot(serverUrl, req, new SmartMedApiClient.ScheduleCallback() {
            @Override
            public void onSuccess(TodaySchedule schedule) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                isSubmittingAdherence = false;
                btnPrimaryAction.setEnabled(true);
                btnSecondaryAction.setEnabled(true);
                appPrefs.saveCachedSchedule(serverUrl, schedule);
                ReminderModule.scheduleSlotReminders(PillVerifyActivity.this, schedule, currentSafetyReport);
                Toast.makeText(PillVerifyActivity.this, "已完成核對並標記本時段已服藥！", Toast.LENGTH_SHORT).show();
                if (appPrefs.isVoiceReminderEnabled() && ttsHelper != null) {
                    ttsHelper.speak("核對完成，已為您標記本時段已服藥。");
                }
                finish();
            }

            @Override
            public void onError(String error) {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                isSubmittingAdherence = false;
                btnPrimaryAction.setEnabled(true);
                btnSecondaryAction.setEnabled(true);

                // 若為網路異常或離線，先寫入本機離線服藥佇列待復線同步
                boolean queuedOffline = enqueueCurrentSlotOffline(serverUrl, todayStr);
                if (queuedOffline) {
                    Toast.makeText(
                            PillVerifyActivity.this,
                            "目前網路不穩，已先記在本機，連線恢復後會自動同步。",
                            Toast.LENGTH_LONG
                    ).show();
                    finish();
                } else {
                    Toast.makeText(PillVerifyActivity.this, DisplayTextSanitizer.sanitize(error), Toast.LENGTH_LONG).show();
                }
            }
        });
    }

    private boolean enqueueCurrentSlotOffline(String serverUrl, String dateStr) {
        if (currentSchedule == null) {
            return false;
        }
        TodaySchedule.ScheduleSlot slot = currentSchedule.findSlot(selectedSlotKey);
        if (slot == null || slot.meds == null || slot.meds.isEmpty()) {
            return false;
        }
        String nowIso = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US).format(new Date());
        List<AdherenceSyncItem> items = new ArrayList<>();
        for (TodaySchedule.SlotMedItem med : slot.meds) {
            if (med == null || med.medId <= 0) {
                continue;
            }
            if (!"TAKEN".equalsIgnoreCase(med.status)) {
                items.add(AdherenceSyncItem.fromSlotMed(med, dateStr, selectedSlotKey, "TAKEN", true, nowIso));
                med.status = "TAKEN";
                med.verifiedByPillCheck = true;
            }
        }
        if (items.isEmpty()) {
            return false;
        }
        slot.status = "COMPLETED";
        slot.takenCount = slot.totalCount;
        currentSchedule.takenCount = Math.min(currentSchedule.totalScheduled, currentSchedule.takenCount + items.size());
        currentSchedule.adherencePct = currentSchedule.totalScheduled > 0
                ? Math.min(100, (int) Math.round(currentSchedule.takenCount * 100.0 / currentSchedule.totalScheduled))
                : 0;
        appPrefs.saveCachedSchedule(serverUrl, currentSchedule);
        appPrefs.enqueueOfflineAdherence(serverUrl, items);
        ReminderModule.scheduleSlotReminders(this, currentSchedule);
        return true;
    }

    private void showZoomedPreviewDialog() {
        if (latestAnnotatedBitmap == null || isFinishing() || isDestroyed()) {
            return;
        }
        ImageView zoomView = new ImageView(this);
        zoomView.setImageBitmap(latestAnnotatedBitmap);
        zoomView.setAdjustViewBounds(true);
        zoomView.setScaleType(ImageView.ScaleType.FIT_CENTER);
        new AlertDialog.Builder(this)
                .setTitle("核對畫面放大檢視")
                .setView(zoomView)
                .setPositiveButton("關閉", null)
                .show();
    }

    private void speakCurrentSummary() {
        if (ttsHelper == null) {
            return;
        }
        TodaySchedule.ScheduleSlot slot = currentSchedule != null
                ? currentSchedule.findSlot(selectedSlotKey)
                : null;
        String warningPrefix = CriticalMedAlertHelper.buildSpeechWarningPrefix(slot, currentSafetyReport);
        if (latestResponse != null) {
            String raw = !TextUtils.isEmpty(latestResponse.ttsScript)
                    ? latestResponse.ttsScript
                    : latestResponse.summaryZh;
            String cleaned = DisplayTextSanitizer.sanitize(raw);
            if (!cleaned.isEmpty()) {
                ttsHelper.speak(warningPrefix.isEmpty() ? cleaned : (warningPrefix + cleaned));
                return;
            }
        }
        String baseText = tvExpectedHeader.getText() + "。" + tvExpectedSummary.getText();
        ttsHelper.speak(warningPrefix.isEmpty() ? baseText : (warningPrefix + baseText));
    }

    private static final class DetectedPillAdapter extends RecyclerView.Adapter<DetectedPillAdapter.PillVH> {
        private final List<PillVerifyResponse.DetectedPill> items = new ArrayList<>();
        private TodaySchedule.ScheduleSlot currentSlot;
        private SafetyReport safetyReport;

        void submitList(List<PillVerifyResponse.DetectedPill> newItems,
                        TodaySchedule.ScheduleSlot slot,
                        SafetyReport report) {
            items.clear();
            if (newItems != null) {
                items.addAll(newItems);
            }
            this.currentSlot = slot;
            this.safetyReport = report;
            notifyDataSetChanged();
        }

        private SafetyAlert findAlertForMatchedLabel(String matchedLabel) {
            if (TextUtils.isEmpty(matchedLabel) || safetyReport == null) {
                return null;
            }
            String target = matchedLabel.trim();
            if (currentSlot != null && currentSlot.meds != null) {
                for (TodaySchedule.SlotMedItem med : currentSlot.meds) {
                    if (med == null) {
                        continue;
                    }
                    if (target.equalsIgnoreCase(med.getPrimaryDisplayName())
                            || (med.name != null && target.equalsIgnoreCase(med.name.trim()))) {
                        return CriticalMedAlertHelper.findCriticalAlert(med, safetyReport);
                    }
                }
            }
            return CriticalMedAlertHelper.findCriticalAlert(target, null, safetyReport);
        }

        @NonNull
        @Override
        public PillVH onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
            View v = LayoutInflater.from(parent.getContext())
                    .inflate(R.layout.item_detected_pill, parent, false);
            return new PillVH(v);
        }

        @Override
        public void onBindViewHolder(@NonNull PillVH holder, int position) {
            PillVerifyResponse.DetectedPill pill = items.get(position);
            int idx = pill.index > 0 ? pill.index : (position + 1);
            String label = !TextUtils.isEmpty(pill.matchedLabel)
                    ? pill.matchedLabel
                    : "未在藥箱中找到";
            holder.tvTitle.setText("#" + idx + " " + label);

            SafetyAlert critAlert = findAlertForMatchedLabel(pill.matchedLabel);
            if (critAlert != null) {
                holder.tvStatusBadge.setText(CriticalMedAlertHelper.isAllergyAlert(critAlert) ? "過敏藥・勿服" : "危急提醒");
                holder.tvStatusBadge.setBackgroundResource(R.drawable.bg_banner_danger);
                holder.tvStatusBadge.setTextColor(holder.itemView.getContext().getColor(R.color.danger_red));
            } else {
                String levelZh = DisplayTextSanitizer.formatConformalLevelZh(pill.conformalLevel);
                holder.tvStatusBadge.setText(levelZh);
                String levelKey = pill.conformalLevel != null
                        ? pill.conformalLevel.trim().toUpperCase(Locale.ROOT)
                        : "";
                if ("GREEN".equals(levelKey)) {
                    holder.tvStatusBadge.setBackgroundResource(R.drawable.bg_banner_teal);
                    holder.tvStatusBadge.setTextColor(holder.itemView.getContext().getColor(R.color.success_green));
                } else if ("YELLOW".equals(levelKey)) {
                    holder.tvStatusBadge.setBackgroundResource(R.drawable.bg_banner_warn);
                    holder.tvStatusBadge.setTextColor(holder.itemView.getContext().getColor(R.color.warn_orange));
                } else {
                    holder.tvStatusBadge.setBackgroundResource(R.drawable.bg_banner_danger);
                    holder.tvStatusBadge.setTextColor(holder.itemView.getContext().getColor(R.color.danger_red));
                }
            }

            if (pill.inCurrentSlot) {
                holder.tvSlotTag.setText("本餐應服");
                holder.tvSlotTag.setBackgroundResource(R.drawable.bg_banner_teal);
                holder.tvSlotTag.setTextColor(holder.itemView.getContext().getColor(R.color.success_green));
            } else {
                holder.tvSlotTag.setText("非本餐");
                holder.tvSlotTag.setBackgroundResource(R.drawable.bg_banner_warn);
                holder.tvSlotTag.setTextColor(holder.itemView.getContext().getColor(R.color.warn_orange));
            }

            List<String> metrics = new ArrayList<>();
            if (pill.isHalfCandidate) {
                metrics.add("半顆");
            }
            if (!TextUtils.isEmpty(pill.colorZh)) {
                metrics.add(pill.colorZh);
            }
            if (!TextUtils.isEmpty(pill.shapeZh)) {
                metrics.add(pill.shapeZh);
            }
            if (pill.measuredMm != null && pill.measuredMm > 0) {
                metrics.add(String.format(Locale.US, "約 %.1f 公釐", pill.measuredMm));
            }
            holder.tvMeasure.setText(String.join("・", metrics));

            if (!TextUtils.isEmpty(pill.imprintDetected)) {
                holder.tvImprint.setVisibility(View.VISIBLE);
                holder.tvImprint.setText("辨識刻字：" + pill.imprintDetected.trim());
            } else {
                holder.tvImprint.setVisibility(View.GONE);
            }

            StringBuilder reasonSb = new StringBuilder();
            if (critAlert != null) {
                reasonSb.append("【警告】").append(CriticalMedAlertHelper.formatMedWarningTag(critAlert, false));
            }
            if (!TextUtils.isEmpty(pill.slotNoteZh)) {
                if (reasonSb.length() > 0) reasonSb.append("；");
                reasonSb.append(DisplayTextSanitizer.sanitize(pill.slotNoteZh));
            }
            if (!TextUtils.isEmpty(pill.matchReason)) {
                if (reasonSb.length() > 0) reasonSb.append("；");
                reasonSb.append(DisplayTextSanitizer.sanitize(pill.matchReason));
            }
            holder.tvReason.setText(reasonSb.toString());
            holder.tvReason.setTextColor(holder.itemView.getContext().getColor(
                    critAlert != null ? R.color.danger_red : R.color.text_secondary
            ));
            holder.tvReason.setVisibility(reasonSb.length() > 0 ? View.VISIBLE : View.GONE);

            byte[] cropBytes = DisplayTextSanitizer.decodeBase64Image(pill.cropBase64);
            if (cropBytes != null && cropBytes.length > 0) {
                Bitmap cropBmp = BitmapFactory.decodeByteArray(cropBytes, 0, cropBytes.length);
                if (cropBmp != null) {
                    holder.ivCrop.setImageBitmap(cropBmp);
                } else {
                    holder.ivCrop.setImageResource(R.drawable.ic_almanac_pill);
                }
            } else {
                holder.ivCrop.setImageResource(R.drawable.ic_almanac_pill);
            }
        }

        @Override
        public int getItemCount() {
            return items.size();
        }

        static class PillVH extends RecyclerView.ViewHolder {
            final ImageView ivCrop;
            final TextView tvTitle, tvStatusBadge, tvSlotTag, tvMeasure, tvImprint, tvReason;

            PillVH(@NonNull View itemView) {
                super(itemView);
                ivCrop = itemView.findViewById(R.id.iv_pill_crop);
                tvTitle = itemView.findViewById(R.id.tv_pill_index_title);
                tvStatusBadge = itemView.findViewById(R.id.tv_pill_status_badge);
                tvSlotTag = itemView.findViewById(R.id.tv_pill_slot_tag);
                tvMeasure = itemView.findViewById(R.id.tv_pill_measure);
                tvImprint = itemView.findViewById(R.id.tv_pill_imprint);
                tvReason = itemView.findViewById(R.id.tv_pill_reason);
            }
        }
    }
}
