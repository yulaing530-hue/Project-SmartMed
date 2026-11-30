package com.example.smartmed.network;

import android.os.Handler;
import android.os.Looper;

import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.MedItem;
import com.example.smartmed.model.PrescriptionRecord;
import com.example.smartmed.model.ScanResponse;
import com.google.gson.Gson;
import com.google.gson.reflect.TypeToken;

import java.io.File;
import java.io.IOException;
import java.lang.reflect.Type;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;

import okhttp3.Call;
import okhttp3.Callback;
import okhttp3.MediaType;
import okhttp3.MultipartBody;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;
import okhttp3.ResponseBody;

/**
 * 負責與雲端 FastAPI 伺服器溝通的網路層（OkHttp + Gson）。
 */
public class SmartMedApiClient {

    public interface SimpleCallback {
        void onSuccess(String message);
        void onError(String error);
    }

    public interface UploadCallback {
        void onSuccess(ScanResponse response);
        void onError(String error);
    }

    public interface HistoryCallback {
        void onSuccess(List<PrescriptionRecord> records);
        void onError(String error);
    }

    private static final MediaType MEDIA_TYPE_JPEG = MediaType.parse("image/jpeg");

    private final OkHttpClient client;
    private final Gson gson;
    private final Handler mainHandler;

    public SmartMedApiClient() {
        this.client = new OkHttpClient.Builder()
                .connectTimeout(15, TimeUnit.SECONDS)
                .writeTimeout(30, TimeUnit.SECONDS)
                .readTimeout(60, TimeUnit.SECONDS)
                .build();
        this.gson = new Gson();
        this.mainHandler = new Handler(Looper.getMainLooper());
    }

    public void testConnection(String baseUrl, SimpleCallback callback) {
        String normalized = AppPrefs.normalizeBaseUrl(baseUrl);
        Request request = new Request.Builder()
                .url(normalized + "/")
                .header("ngrok-skip-browser-warning", "true")
                .get()
                .build();

        client.newCall(request).enqueue(new Callback() {
            @Override
            public void onFailure(Call call, IOException e) {
                mainHandler.post(() -> callback.onError("連線失敗：" + e.getMessage()));
            }

            @Override
            public void onResponse(Call call, Response response) {
                try (ResponseBody body = response.body()) {
                    if (!response.isSuccessful()) {
                        int code = response.code();
                        mainHandler.post(() -> callback.onError("伺服器回應錯誤 (" + code + ")"));
                        return;
                    }
                    String text = body != null ? body.string() : "";
                    mainHandler.post(() -> callback.onSuccess("連線成功：" + text));
                } catch (Exception e) {
                    mainHandler.post(() -> callback.onError("讀取回應失敗：" + e.getMessage()));
                }
            }
        });
    }

    public void uploadPrescription(String baseUrl, File imageFile, UploadCallback callback) {
        if (imageFile == null || !imageFile.exists()) {
            mainHandler.post(() -> callback.onError("找不到要上傳的相片檔案"));
            return;
        }

        String normalized = AppPrefs.normalizeBaseUrl(baseUrl);
        RequestBody fileBody = RequestBody.create(imageFile, MEDIA_TYPE_JPEG);
        RequestBody requestBody = new MultipartBody.Builder()
                .setType(MultipartBody.FORM)
                .addFormDataPart("file", imageFile.getName(), fileBody)
                .build();

        Request request = new Request.Builder()
                .url(normalized + "/upload")
                .header("ngrok-skip-browser-warning", "true")
                .post(requestBody)
                .build();

        client.newCall(request).enqueue(new Callback() {
            @Override
            public void onFailure(Call call, IOException e) {
                mainHandler.post(() -> callback.onError("無法連上伺服器，請檢查網路或伺服器網址。\n(" + e.getMessage() + ")"));
            }

            @Override
            public void onResponse(Call call, Response response) {
                try (ResponseBody body = response.body()) {
                    String jsonStr = body != null ? body.string() : "";
                    if (!response.isSuccessful()) {
                        int code = response.code();
                        mainHandler.post(() -> callback.onError("辨識服務發生錯誤 (HTTP " + code + ")"));
                        return;
                    }
                    ScanResponse parsed = gson.fromJson(jsonStr, ScanResponse.class);
                    if (parsed == null) {
                        mainHandler.post(() -> callback.onError("伺服器回傳格式異常"));
                        return;
                    }
                    mainHandler.post(() -> callback.onSuccess(parsed));
                } catch (Exception e) {
                    mainHandler.post(() -> callback.onError("解析辨識結果失敗：" + e.getMessage()));
                }
            }
        });
    }

    public void fetchHistory(String baseUrl, HistoryCallback callback) {
        String normalized = AppPrefs.normalizeBaseUrl(baseUrl);
        Request request = new Request.Builder()
                .url(normalized + "/history")
                .header("ngrok-skip-browser-warning", "true")
                .get()
                .build();

        client.newCall(request).enqueue(new Callback() {
            @Override
            public void onFailure(Call call, IOException e) {
                mainHandler.post(() -> callback.onError("無法取得雲端紀錄：" + e.getMessage()));
            }

            @Override
            public void onResponse(Call call, Response response) {
                try (ResponseBody body = response.body()) {
                    String jsonStr = body != null ? body.string() : "[]";
                    if (!response.isSuccessful()) {
                        int code = response.code();
                        mainHandler.post(() -> callback.onError("讀取雲端紀錄失敗 (HTTP " + code + ")"));
                        return;
                    }
                    Type listType = new TypeToken<List<PrescriptionRecord>>() {}.getType();
                    List<PrescriptionRecord> records = gson.fromJson(jsonStr, listType);
                    mainHandler.post(() -> callback.onSuccess(records != null ? records : new ArrayList<>()));
                } catch (Exception e) {
                    mainHandler.post(() -> callback.onError("解析雲端紀錄失敗：" + e.getMessage()));
                }
            }
        });
    }

    /**
     * 預留介面：待後端新增「儲存使用者確認／修正後藥單」的雲端 API（例如 POST /prescriptions）後，
     * 直接在這裡發送 gson.toJson(meds) 上雲，App 不需要任何本地資料庫。
     */
    public void submitConfirmedPrescription(String baseUrl, List<MedItem> meds, SimpleCallback callback) {
        mainHandler.post(() -> callback.onSuccess("已確認藥單內容（雲端儲存 API 預留中）"));
    }
}
