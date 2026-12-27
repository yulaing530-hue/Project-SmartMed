package com.example.smartmed;

import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.provider.MediaStore;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.core.content.FileProvider;

import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.MultiPacketEnrollResponse;
import com.example.smartmed.network.SmartMedApiClient;
import com.example.smartmed.util.DisplayTextSanitizer;
import com.example.smartmed.util.ImagePreprocessor;

import java.io.File;
import java.io.IOException;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * 連拍多包自動建檔頁面（2 至 4 包不同時段藥包），接通 POST /api/v2/pills/multi-packet-enroll。
 */
public class MultiPacketEnrollActivity extends BaseActivity {

    private static final String[] SLOT_ORDER = {"morning", "noon", "evening", "bedtime"};

    private static final class SelectedPhoto {
        final File file;
        final String mimeType;
        final boolean isTemp;

        SelectedPhoto(File file, String mimeType, boolean isTemp) {
            this.file = file;
            this.mimeType = mimeType;
            this.isTemp = isTemp;
        }
    }

    private AppPrefs appPrefs;
    private SmartMedApiClient apiClient;
    private final ExecutorService imageExecutor = Executors.newSingleThreadExecutor();

    private final Map<String, SelectedPhoto> selectedBySlot = new LinkedHashMap<>();
    private final Map<String, TextView> statusViews = new LinkedHashMap<>();
    private String pendingSlotKey = "morning";
    private File pendingCameraFile;
    private boolean isSubmitting = false;

    private Button btnSubmit;
    private LinearLayout layoutResult;
    private TextView tvResultSummary, tvResultDetails;

    private final ActivityResultLauncher<Intent> cameraLauncher = registerForActivityResult(
            new ActivityResultContracts.StartActivityForResult(),
            result -> {
                if (isFinishing() || isDestroyed()) {
                    return;
                }
                if (result.getResultCode() == RESULT_OK && pendingCameraFile != null && pendingCameraFile.exists()) {
                    File captured = pendingCameraFile;
                    pendingCameraFile = null;
                    preparePhotoForSlot(pendingSlotKey, captured);
                } else {
                    ImagePreprocessor.safeDelete(pendingCameraFile);
                    pendingCameraFile = null;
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
                    copyGalleryForSlot(pendingSlotKey, uri);
                } else {
                    Toast.makeText(this, "尚未選取相片", Toast.LENGTH_SHORT).show();
                }
            }
    );

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_multi_packet_enroll);

        appPrefs = new AppPrefs(this);
        apiClient = new SmartMedApiClient(this);

        findViewById(R.id.btn_mp_back).setOnClickListener(v -> finish());

        statusViews.put("morning", findViewById(R.id.tv_mp_status_morning));
        statusViews.put("noon", findViewById(R.id.tv_mp_status_noon));
        statusViews.put("evening", findViewById(R.id.tv_mp_status_evening));
        statusViews.put("bedtime", findViewById(R.id.tv_mp_status_bedtime));

        bindSlotButtons("morning", R.id.btn_mp_cam_morning, R.id.btn_mp_gal_morning);
        bindSlotButtons("noon", R.id.btn_mp_cam_noon, R.id.btn_mp_gal_noon);
        bindSlotButtons("evening", R.id.btn_mp_cam_evening, R.id.btn_mp_gal_evening);
        bindSlotButtons("bedtime", R.id.btn_mp_cam_bedtime, R.id.btn_mp_gal_bedtime);

        btnSubmit = findViewById(R.id.btn_mp_submit);
        Button btnClear = findViewById(R.id.btn_mp_clear);
        layoutResult = findViewById(R.id.layout_mp_result);
        tvResultSummary = findViewById(R.id.tv_mp_result_summary);
        tvResultDetails = findViewById(R.id.tv_mp_result_details);

        btnSubmit.setOnClickListener(v -> submitMultiPacketEnroll());
        btnClear.setOnClickListener(v -> {
            if (!isSubmitting) {
                clearAllSelected();
                layoutResult.setVisibility(View.GONE);
            }
        });
    }

    private void bindSlotButtons(String slotKey, int camId, int galId) {
        findViewById(camId).setOnClickListener(v -> {
            if (!isSubmitting) {
                pendingSlotKey = slotKey;
                openCamera();
            }
        });
        findViewById(galId).setOnClickListener(v -> {
            if (!isSubmitting) {
                pendingSlotKey = slotKey;
                galleryLauncher.launch("image/*");
            }
        });
    }

    private void openCamera() {
        try {
            ImagePreprocessor.safeDelete(pendingCameraFile);
            pendingCameraFile = File.createTempFile("mp_packet_", ".jpg", getCacheDir());
            Uri photoUri = FileProvider.getUriForFile(
                    this,
                    getPackageName() + ".fileprovider",
                    pendingCameraFile
            );
            Intent intent = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
            intent.putExtra(MediaStore.EXTRA_OUTPUT, photoUri);
            intent.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
            cameraLauncher.launch(intent);
        } catch (IOException | IllegalArgumentException e) {
            ImagePreprocessor.safeDelete(pendingCameraFile);
            pendingCameraFile = null;
            Toast.makeText(this, "無法建立拍照暫存檔，請改由相簿選取。", Toast.LENGTH_LONG).show();
        } catch (android.content.ActivityNotFoundException e) {
            ImagePreprocessor.safeDelete(pendingCameraFile);
            pendingCameraFile = null;
            Toast.makeText(this, "找不到相機程式，請改由相簿選取。", Toast.LENGTH_LONG).show();
        }
    }

    private void copyGalleryForSlot(String slotKey, Uri uri) {
        setSlotStatus(slotKey, "相片處理中...", false);
        imageExecutor.execute(() -> {
            try {
                File copied = ImagePreprocessor.copyUriToCache(this, uri);
                preparePhotoOnWorker(slotKey, copied);
            } catch (Exception e) {
                runOnUiThread(() -> {
                    if (!isFinishing() && !isDestroyed()) {
                        setSlotStatus(slotKey, "讀取相片失敗，請重新選取", false);
                    }
                });
            }
        });
    }

    private void preparePhotoForSlot(String slotKey, File rawFile) {
        setSlotStatus(slotKey, "相片處理中...", false);
        imageExecutor.execute(() -> preparePhotoOnWorker(slotKey, rawFile));
    }

    private void preparePhotoOnWorker(String slotKey, File rawFile) {
        try {
            ImagePreprocessor.ProcessedImage prepared = ImagePreprocessor.prepareForUpload(
                    this, rawFile, appPrefs.isCompressEnabled()
            );
            if (prepared.file != null && !prepared.file.equals(rawFile)) {
                ImagePreprocessor.safeDelete(rawFile);
            }
            runOnUiThread(() -> {
                if (isFinishing() || isDestroyed()) {
                    ImagePreprocessor.safeDelete(prepared.file);
                    return;
                }
                SelectedPhoto prev = selectedBySlot.put(
                        slotKey, new SelectedPhoto(prepared.file, prepared.mimeType, true)
                );
                if (prev != null && prev.isTemp && prev.file != null && !prev.file.equals(prepared.file)) {
                    ImagePreprocessor.safeDelete(prev.file);
                }
                setSlotStatus(slotKey, "已選取藥包照片（準備就緒）", true);
            });
        } catch (Exception e) {
            ImagePreprocessor.safeDelete(rawFile);
            runOnUiThread(() -> {
                if (!isFinishing() && !isDestroyed()) {
                    setSlotStatus(slotKey, "相片處理失敗，請重新拍攝", false);
                }
            });
        }
    }

    private void setSlotStatus(String slotKey, String text, boolean ready) {
        TextView tv = statusViews.get(slotKey);
        if (tv != null) {
            tv.setText(text);
            tv.setTextColor(getColor(ready ? R.color.success_green : R.color.text_secondary));
        }
    }

    private void submitMultiPacketEnroll() {
        if (isSubmitting) {
            return;
        }
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            Toast.makeText(this, "請先到「設定與家人」輸入並儲存雲端服務位址。", Toast.LENGTH_LONG).show();
            return;
        }
        List<File> files = new ArrayList<>();
        List<String> mimes = new ArrayList<>();
        List<String> slotKeys = new ArrayList<>();
        for (String sk : SLOT_ORDER) {
            SelectedPhoto sp = selectedBySlot.get(sk);
            if (sp != null && sp.file != null && sp.file.exists()) {
                files.add(sp.file);
                mimes.add(sp.mimeType);
                slotKeys.add(sk);
            }
        }
        if (files.size() < 2) {
            Toast.makeText(this, "請至少選取 2 個不同時段的藥包照片。", Toast.LENGTH_LONG).show();
            return;
        }

        isSubmitting = true;
        btnSubmit.setEnabled(false);
        btnSubmit.setText("正在分析多包藥丸外觀...");

        String todayStr = new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date());
        apiClient.multiPacketEnroll(
                serverUrl, files, mimes, slotKeys, todayStr, true,
                new SmartMedApiClient.MultiPacketEnrollCallback() {
                    @Override
                    public void onSuccess(MultiPacketEnrollResponse response) {
                        if (isFinishing() || isDestroyed()) {
                            return;
                        }
                        isSubmitting = false;
                        btnSubmit.setEnabled(true);
                        btnSubmit.setText("開始多包自動建檔");
                        renderResult(response);
                    }

                    @Override
                    public void onError(String error) {
                        if (isFinishing() || isDestroyed()) {
                            return;
                        }
                        isSubmitting = false;
                        btnSubmit.setEnabled(true);
                        btnSubmit.setText("開始多包自動建檔");
                        Toast.makeText(
                                MultiPacketEnrollActivity.this,
                                DisplayTextSanitizer.sanitize(error),
                                Toast.LENGTH_LONG
                        ).show();
                    }
                }
        );
    }

    private void renderResult(MultiPacketEnrollResponse response) {
        layoutResult.setVisibility(View.VISIBLE);
        String summary = response.summaryZh != null && !response.summaryZh.trim().isEmpty()
                ? DisplayTextSanitizer.sanitize(response.summaryZh)
                : ("已完成多包外觀建檔，共儲存 " + response.savedCount + " 種藥品。");
        tvResultSummary.setText(summary);

        StringBuilder sb = new StringBuilder();
        if (response.assignments != null && !response.assignments.isEmpty()) {
            for (MultiPacketEnrollResponse.Assignment a : response.assignments) {
                if (a == null) continue;
                String confZh = "HIGH".equalsIgnoreCase(a.confidenceLevel)
                        ? "高信心"
                        : ("MEDIUM".equalsIgnoreCase(a.confidenceLevel) ? "待確認" : "建議補拍");
                String desc = "";
                if (a.fingerprint != null) {
                    String color = a.fingerprint.colorZh != null ? a.fingerprint.colorZh : "";
                    String shape = a.fingerprint.shapeZh != null ? a.fingerprint.shapeZh : "";
                    desc = color + shape;
                    if (a.fingerprint.measuredMm != null && a.fingerprint.measuredMm > 0) {
                        desc += String.format(Locale.US, "（約 %.1f mm）", a.fingerprint.measuredMm);
                    }
                }
                sb.append("• ").append(a.medName != null ? a.medName : "藥品");
                if (!desc.isEmpty()) {
                    sb.append("：").append(desc);
                }
                sb.append("［").append(confZh).append("］\n");
            }
        }
        if (response.unmatchedClusters != null && !response.unmatchedClusters.isEmpty()) {
            sb.append("\n另有 ").append(response.unmatchedClusters.size())
                    .append(" 類藥丸尚未配對到目前藥單，請確認是否為備用藥。");
        }
        tvResultDetails.setText(sb.toString().trim());
        Toast.makeText(this, "多包藥丸外觀建檔已完成。", Toast.LENGTH_SHORT).show();
    }

    private void clearAllSelected() {
        for (SelectedPhoto sp : selectedBySlot.values()) {
            if (sp != null && sp.isTemp) {
                ImagePreprocessor.safeDelete(sp.file);
            }
        }
        selectedBySlot.clear();
        for (String sk : SLOT_ORDER) {
            setSlotStatus(sk, "尚未選取照片", false);
        }
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        clearAllSelected();
        ImagePreprocessor.safeDelete(pendingCameraFile);
        pendingCameraFile = null;
        imageExecutor.shutdownNow();
    }
}
