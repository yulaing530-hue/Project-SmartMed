package com.example.smartmed;

import android.content.Intent;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Bundle;
import android.provider.MediaStore;
import android.view.View;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AlertDialog;
import androidx.core.content.FileProvider;

import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.ReminderSlot;
import com.example.smartmed.model.ScanResponse;
import com.example.smartmed.network.SmartMedApiClient;
import com.example.smartmed.reminder.ReminderModule;
import com.example.smartmed.util.ImagePreprocessor;
import com.example.smartmed.util.TtsHelper;
import com.google.gson.Gson;

import java.io.File;
import java.io.IOException;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends BaseActivity {

    private static final int MODE_PRESCRIPTION = 1;
    private static final int MODE_PILL_CHECK = 2;

    private int currentMode = MODE_PRESCRIPTION;
    private File rawPhotoFile;
    private File readyUploadFile;
    private boolean readyUploadIsTemp = false;

    private AppPrefs appPrefs;
    private SmartMedApiClient apiClient;
    private TtsHelper ttsHelper;
    private final Gson gson = new Gson();
    private final ExecutorService imageExecutor = Executors.newSingleThreadExecutor();
    private int takenCountToday = 0;

    private TextView tvAlmanacDay, tvTitle, tvElderGreeting, tvBlurWarning, tvUploadingStatus;
    private TextView tvTodayDate, tvTodayProgress, tvNextMedSummary;
    private LinearLayout layoutHomeButtons, layoutPreview, layoutUploading;
    private ImageView ivPreview;
    private Button btnScanPrescription, btnHistory, btnCheckPills, btnConfirm, btnRetake, btnSettings;
    private Button btnHomeSpeak, btnMarkTaken, btnNavHome, btnNavScan, btnNavMeds, btnNavSettings;

    private final ActivityResultLauncher<Intent> cameraLauncher = registerForActivityResult(
            new ActivityResultContracts.StartActivityForResult(),
            result -> {
                if (result.getResultCode() == RESULT_OK && rawPhotoFile != null && rawPhotoFile.exists()) {
                    processSelectedImage(rawPhotoFile);
                } else {
                    ImagePreprocessor.safeDelete(rawPhotoFile);
                    rawPhotoFile = null;
                    Toast.makeText(this, "取消拍照", Toast.LENGTH_SHORT).show();
                }
            }
    );

    private final ActivityResultLauncher<String> galleryLauncher = registerForActivityResult(
            new ActivityResultContracts.GetContent(),
            uri -> {
                if (uri != null) {
                    copyGalleryAndProcess(uri);
                } else {
                    Toast.makeText(this, "未選取照片", Toast.LENGTH_SHORT).show();
                }
            }
    );

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        appPrefs = new AppPrefs(this);
        apiClient = new SmartMedApiClient();
        ttsHelper = new TtsHelper(this);

        tvAlmanacDay = findViewById(R.id.tv_almanac_day);
        tvTitle = findViewById(R.id.tv_title);
        tvElderGreeting = findViewById(R.id.tv_elder_greeting);
        tvBlurWarning = findViewById(R.id.tv_blur_warning);
        tvUploadingStatus = findViewById(R.id.tv_uploading_status);
        tvTodayDate = findViewById(R.id.tv_today_date);
        tvTodayProgress = findViewById(R.id.tv_today_progress);
        tvNextMedSummary = findViewById(R.id.tv_next_med_summary);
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
            currentMode = MODE_PRESCRIPTION;
            showPhotoSourceChooser();
        });

        btnHistory.setOnClickListener(v -> {
            Intent intent = new Intent(MainActivity.this, HistoryActivity.class);
            startActivity(intent);
        });

        btnCheckPills.setOnClickListener(v -> {
            currentMode = MODE_PILL_CHECK;
            showPhotoSourceChooser();
        });

        btnSettings.setOnClickListener(v ->
                startActivity(new Intent(MainActivity.this, SettingsFamilyActivity.class)));

        btnNavHome.setOnClickListener(v -> resetToHome());
        btnNavScan.setOnClickListener(v -> {
            currentMode = MODE_PRESCRIPTION;
            showPhotoSourceChooser();
        });
        btnNavMeds.setOnClickListener(v ->
                startActivity(new Intent(MainActivity.this, HistoryActivity.class)));
        btnNavSettings.setOnClickListener(v ->
                startActivity(new Intent(MainActivity.this, SettingsFamilyActivity.class)));

        btnHomeSpeak.setOnClickListener(v -> speakTodaySummary());
        btnMarkTaken.setOnClickListener(v -> markNextDoseTaken());

        btnRetake.setOnClickListener(v -> {
            cleanupTempFiles();
            showPhotoSourceChooser();
        });

        btnConfirm.setOnClickListener(v -> {
            if (currentMode == MODE_PILL_CHECK) {
                showPillCheckReservedDialog();
                return;
            }
            if (readyUploadFile != null && readyUploadFile.exists()) {
                startPrescriptionUpload(readyUploadFile);
            } else {
                Toast.makeText(this, "找不到照片，請重新拍攝", Toast.LENGTH_SHORT).show();
                resetToHome();
            }
        });

        refreshGreeting();
        refreshTodayCard();
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshGreeting();
        refreshTodayCard();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        cleanupTempFiles();
        imageExecutor.shutdownNow();
        if (ttsHelper != null) {
            ttsHelper.shutdown();
        }
    }

    private void refreshTodayCard() {
        if (tvAlmanacDay != null) {
            tvAlmanacDay.setText(new SimpleDateFormat("d", Locale.TAIWAN).format(new Date()));
        }
        String dateLabel = new SimpleDateFormat("M月d日 EEEE", Locale.TAIWAN).format(new Date());
        tvTodayDate.setText("今日用藥｜" + dateLabel);

        List<ReminderSlot> slots = ReminderModule.getPreviewSlots();
        if (slots.isEmpty()) {
            tvTodayProgress.setText("今日進度：尚未建立排程");
            tvNextMedSummary.setText("請先點下方「掃描藥單」建立今日用藥提醒。");
            return;
        }

        int totalSlots = slots.size();
        int done = Math.min(takenCountToday, totalSlots);
        tvTodayProgress.setText("今日服藥進度：已完成 " + done + " / " + totalSlots + " 次");

        if (done >= totalSlots) {
            tvNextMedSummary.setText("今日排程已全數服用完成，請記得多喝溫開水！");
        } else {
            ReminderSlot next = slots.get(done);
            tvNextMedSummary.setText("現在該吃｜" + next.timeHhmm + "（" + next.timing + "）\n"
                    + next.medName + "・" + next.doseText);
        }
    }

    private void markNextDoseTaken() {
        List<ReminderSlot> slots = ReminderModule.getPreviewSlots();
        if (slots.isEmpty()) {
            Toast.makeText(this, "尚未建立用藥排程，請先掃描藥單", Toast.LENGTH_SHORT).show();
            return;
        }
        if (takenCountToday < slots.size()) {
            takenCountToday++;
        }
        refreshTodayCard();
        Toast.makeText(this, "已記錄本次服藥", Toast.LENGTH_SHORT).show();
        if (appPrefs.isVoiceReminderEnabled() && ttsHelper != null) {
            ttsHelper.speak("太棒了，已記錄本次服藥");
        }
    }

    private void speakTodaySummary() {
        if (ttsHelper == null) {
            return;
        }
        String text = tvElderGreeting.getText() + "。"
                + tvTodayProgress.getText() + "。"
                + tvNextMedSummary.getText();
        ttsHelper.speak(text);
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
        String title = currentMode == MODE_PILL_CHECK ? "吃藥前檢查：選擇照片來源" : "掃描藥單：選擇照片來源";
        String[] options = {"立即拍照", "從手機相簿選取"};
        new AlertDialog.Builder(this)
                .setTitle(title)
                .setItems(options, (dialog, which) -> {
                    if (which == 0) {
                        openCamera();
                    } else {
                        galleryLauncher.launch("image/*");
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
            Toast.makeText(this, "建立暫存檔失敗", Toast.LENGTH_SHORT).show();
        } catch (android.content.ActivityNotFoundException e) {
            Toast.makeText(this, "找不到相機應用程式", Toast.LENGTH_LONG).show();
        }
    }

    private void copyGalleryAndProcess(Uri uri) {
        setPreviewLoadingState(true, "正在讀取相片並檢查清晰度...");
        imageExecutor.execute(() -> {
            try {
                cleanupTempFiles();
                rawPhotoFile = ImagePreprocessor.copyUriToCache(this, uri);
                runOnUiThread(() -> processSelectedImage(rawPhotoFile));
            } catch (Exception e) {
                runOnUiThread(() -> {
                    Toast.makeText(this, "讀取相片失敗：" + e.getMessage(), Toast.LENGTH_LONG).show();
                    resetToHome();
                });
            }
        });
    }

    private void processSelectedImage(File sourceFile) {
        setPreviewLoadingState(true, "正在檢查照片方向與清晰度...");
        boolean compressEnabled = appPrefs.isCompressEnabled();
        imageExecutor.execute(() -> {
            try {
                ImagePreprocessor.ProcessedImage processed =
                        ImagePreprocessor.prepareForUpload(this, sourceFile, compressEnabled);
                Bitmap previewBmp = ImagePreprocessor.decodeSampledBitmap(
                        processed.file.getAbsolutePath(), 1200, 1200);

                runOnUiThread(() -> {
                    if (isFinishing() || isDestroyed()) {
                        return;
                    }
                    readyUploadFile = processed.file;
                    readyUploadIsTemp = processed.isGeneratedTempFile;

                    setPreviewLoadingState(false, "");
                    if (previewBmp != null) {
                        ivPreview.setImageBitmap(previewBmp);
                    }
                    tvBlurWarning.setVisibility(processed.isBlurry ? View.VISIBLE : View.GONE);
                    layoutHomeButtons.setVisibility(View.GONE);
                    layoutPreview.setVisibility(View.VISIBLE);

                    if (currentMode == MODE_PILL_CHECK) {
                        tvTitle.setText("確認藥丸照片");
                        btnConfirm.setText("檢查藥丸（預留）");
                    } else {
                        tvTitle.setText("請確認藥單是否清楚");
                        btnConfirm.setText("確認送出辨識");
                    }
                });
            } catch (Exception e) {
                runOnUiThread(() -> {
                    Toast.makeText(this, "影像處理失敗：" + e.getMessage(), Toast.LENGTH_LONG).show();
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
        btnConfirm.setEnabled(!loading);
        btnRetake.setEnabled(!loading);
        btnConfirm.setText(loading ? "處理中，請稍候..." : "確認送出辨識");
    }

    private void startPrescriptionUpload(File uploadFile) {
        setPreviewLoadingState(true, "正在上傳並辨識藥單，請稍候...");
        String serverUrl = appPrefs.getServerUrl();
        apiClient.uploadPrescription(serverUrl, uploadFile, new SmartMedApiClient.UploadCallback() {
            @Override
            public void onSuccess(ScanResponse response) {
                cleanupTempFiles();
                resetToHome();

                Intent intent = new Intent(MainActivity.this, ScanResultActivity.class);
                intent.putExtra(ScanResultActivity.EXTRA_SCAN_RESPONSE_JSON, gson.toJson(response));
                startActivity(intent);
            }

            @Override
            public void onError(String error) {
                setPreviewLoadingState(false, "");
                new AlertDialog.Builder(MainActivity.this)
                        .setTitle("辨識失敗")
                        .setMessage(error + "\n\n提示：可點右上角「設定」檢查伺服器網址與測試連線。")
                        .setPositiveButton("再試一次", null)
                        .setNegativeButton("回首頁", (d, w) -> {
                            cleanupTempFiles();
                            resetToHome();
                        })
                        .show();
            }
        });
    }

    private void showPillCheckReservedDialog() {
        new AlertDialog.Builder(this)
                .setTitle("吃藥前檢查（預留功能）")
                .setMessage("目前已成功拍攝並檢查藥丸照片。\n\n此功能待後端藥丸辨識模型 API 整合後，即可比對桌上藥丸與您儲存的藥單是否一致；為避免誤送到處方箋文字辨識，暫不送出上傳。")
                .setPositiveButton("回到首頁", (d, w) -> {
                    cleanupTempFiles();
                    resetToHome();
                })
                .setCancelable(false)
                .show();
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
        readyUploadIsTemp = false;
        rawPhotoFile = null;
    }
}
