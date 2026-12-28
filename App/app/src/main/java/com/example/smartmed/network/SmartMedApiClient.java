package com.example.smartmed.network;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;

import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.AdherenceSlotRequest;
import com.example.smartmed.model.AdherenceSyncItem;
import com.example.smartmed.model.BugReportRequest;
import com.example.smartmed.model.BugReportResponse;
import com.example.smartmed.model.HealthStatus;
import com.example.smartmed.model.LasaPair;
import com.example.smartmed.model.LoadPersonaResponse;
import com.example.smartmed.model.MedItem;
import com.example.smartmed.model.MultiPacketEnrollResponse;
import com.example.smartmed.model.PairingCodeResponse;
import com.example.smartmed.model.PillVerifyResponse;
import com.example.smartmed.model.PrescriptionCreateRequest;
import com.example.smartmed.model.PrescriptionRecord;
import com.example.smartmed.model.ProfileDto;
import com.example.smartmed.model.SafetyReport;
import com.example.smartmed.model.ScanResponse;
import com.example.smartmed.model.TodaySchedule;
import com.example.smartmed.util.CrashReportStore;
import com.example.smartmed.util.DisplayTextSanitizer;
import com.google.gson.Gson;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.google.gson.annotations.SerializedName;

import java.io.File;
import java.io.IOException;
import java.net.ConnectException;
import java.net.SocketTimeoutException;
import java.net.UnknownHostException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import okhttp3.HttpUrl;
import okhttp3.MediaType;
import okhttp3.MultipartBody;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;
import okhttp3.ResponseBody;

/**
 * 負責與雲端第二版服務溝通的網路層（含裝置憑證序列化註冊、依位址隔離與單次重試自癒）。
 */
public class SmartMedApiClient {

    public interface SimpleCallback {
        void onSuccess(String message);
        void onError(String error);
    }

    public interface HealthCallback {
        void onSuccess(HealthStatus health);
        void onError(String error);
    }

    public interface AuthCallback {
        void onSuccess(AuthDeviceResponse response);
        void onError(String error);
    }

    public interface ProfileCallback {
        void onSuccess(ProfileDto profile);
        void onError(String error);
    }

    public interface PairingCallback {
        void onSuccess(PairingCodeResponse response);
        void onError(String error);
    }

    public interface ScanCallback {
        void onSuccess(ScanResponse response);
        void onError(String error);
    }

    public interface UploadCallback {
        void onSuccess(ScanResponse response);
        void onError(String error);
    }

    public interface PreviewSafetyCallback {
        void onSuccess(PreviewSafetyResponse response);
        void onError(String error);
    }

    public interface CreatePrescriptionCallback {
        void onSuccess(CreatePrescriptionResponse response);
        void onCriticalConflict(SafetyReport safetyReport, String message);
        void onError(String error);
    }

    public interface ReactivateCallback {
        void onSuccess(ReactivateResponse response);
        void onError(String error);
    }

    public static class ReactivateResponse {
        @SerializedName("prescription_id")
        public long prescriptionId;

        @SerializedName("start_date")
        public String startDate;

        @SerializedName("today_schedule")
        public TodaySchedule todaySchedule;

        @SerializedName("safety_report")
        public SafetyReport safetyReport;

        @SerializedName("message_zh")
        public String messageZh;
    }

    public interface UpdateNicknameCallback {
        void onSuccess(UpdateNicknameResponse response);
        void onError(String error);
    }

    public static class UpdateNicknameResponse {
        @SerializedName("med_id")
        public long medId;

        @SerializedName("nickname")
        public String nickname;

        @SerializedName("name_zh")
        public String nameZh;

        @SerializedName("display_name")
        public String displayName;

        @SerializedName("today_schedule")
        public TodaySchedule todaySchedule;

        @SerializedName("message_zh")
        public String messageZh;
    }

    public interface HistoryCallback {
        void onSuccess(List<PrescriptionRecord> records);
        void onError(String error);
    }

    public interface TodayScheduleCallback {
        void onSuccess(TodayScheduleResponse response);
        void onError(String error);
    }

    public interface ScheduleCallback {
        void onSuccess(TodaySchedule schedule);
        void onError(String error);
    }

    public interface PillVerifyCallback {
        void onSuccess(PillVerifyResponse response);
        void onError(String error);
    }

    public interface MultiPacketEnrollCallback {
        void onSuccess(MultiPacketEnrollResponse response);
        void onError(String error);
    }

    public interface LoadPersonaCallback {
        void onSuccess(LoadPersonaResponse response);
        void onError(String error);
    }

    public interface BugReportCallback {
        void onSuccess(BugReportResponse response);
        void onError(String error);
    }

    public static class AuthDeviceResponse {
        @SerializedName("profile")
        public ProfileDto profile;

        @SerializedName("device_secret")
        public String deviceSecret;
    }

    public static class PreviewSafetyResponse {
        @SerializedName("meds")
        public List<MedItem> meds = new ArrayList<>();

        @SerializedName("safety_report")
        public SafetyReport safetyReport;

        @SerializedName("lasa_pairs")
        public List<LasaPair> lasaPairs = new ArrayList<>();
    }

    public static class CreatePrescriptionResponse {
        @SerializedName("prescription_id")
        public long prescriptionId;

        @SerializedName("created_at")
        public String createdAt;

        @SerializedName("meds")
        public List<MedItem> meds = new ArrayList<>();

        @SerializedName("safety_report")
        public SafetyReport safetyReport;

        @SerializedName("today_schedule")
        public TodaySchedule todaySchedule;
    }

    public static class TodayScheduleResponse {
        @SerializedName("profile")
        public ProfileDto profile;

        @SerializedName("schedule")
        public TodaySchedule schedule;

        @SerializedName("safety_report")
        public SafetyReport safetyReport;
    }

    private static class ProfileEnvelope {
        @SerializedName("profile")
        ProfileDto profile;
    }

    private static class PrescriptionsEnvelope {
        @SerializedName("prescriptions")
        List<PrescriptionRecord> prescriptions;
    }

    private static class ScheduleEnvelope {
        @SerializedName("schedule")
        TodaySchedule schedule;
    }

    private static class AdherenceSyncPayload {
        @SerializedName("items")
        final List<AdherenceSyncItem> items;

        AdherenceSyncPayload(List<AdherenceSyncItem> items) {
            this.items = items;
        }
    }

    public interface CredentialStore {
        String getOrCreateDeviceId(String normalizedUrl);
        String getDeviceSecret(String normalizedUrl);
        void setDeviceSecret(String normalizedUrl, String secret);
        void resetDeviceCredentials(String normalizedUrl);
    }

    private static final class AppPrefsCredentialStore implements CredentialStore {
        private final AppPrefs appPrefs;

        AppPrefsCredentialStore(AppPrefs appPrefs) {
            this.appPrefs = appPrefs;
        }

        @Override
        public String getOrCreateDeviceId(String normalizedUrl) {
            return appPrefs.getOrCreateDeviceId(normalizedUrl);
        }

        @Override
        public String getDeviceSecret(String normalizedUrl) {
            return appPrefs.getDeviceSecret(normalizedUrl);
        }

        @Override
        public void setDeviceSecret(String normalizedUrl, String secret) {
            appPrefs.setDeviceSecret(normalizedUrl, secret);
        }

        @Override
        public void resetDeviceCredentials(String normalizedUrl) {
            appPrefs.resetDeviceCredentials(normalizedUrl);
        }
    }

    private static final class InMemoryCredentialStore implements CredentialStore {
        private final Map<String, String> ids = new HashMap<>();
        private final Map<String, String> secrets = new HashMap<>();

        @Override
        public synchronized String getOrCreateDeviceId(String normalizedUrl) {
            String key = AppPrefs.normalizeBaseUrl(normalizedUrl);
            String existing = ids.get(key);
            if (existing != null && !existing.isEmpty()) {
                return existing;
            }
            String created = UUID.randomUUID().toString();
            ids.put(key, created);
            return created;
        }

        @Override
        public synchronized String getDeviceSecret(String normalizedUrl) {
            String key = AppPrefs.normalizeBaseUrl(normalizedUrl);
            String s = secrets.get(key);
            return s != null ? s : "";
        }

        @Override
        public synchronized void setDeviceSecret(String normalizedUrl, String secret) {
            if (secret == null || secret.trim().isEmpty()) {
                return;
            }
            secrets.put(AppPrefs.normalizeBaseUrl(normalizedUrl), secret.trim());
        }

        @Override
        public synchronized void resetDeviceCredentials(String normalizedUrl) {
            String key = AppPrefs.normalizeBaseUrl(normalizedUrl);
            ids.remove(key);
            secrets.remove(key);
        }
    }

    private interface RequestFactory {
        Request build(String urlSnapshot, String deviceId, String deviceSecret);
    }

    private interface ErrorDispatcher {
        void onError(String message);
    }

    private interface ResponseHandler {
        void handle(int code, String bodyStr) throws ApiClientException;
    }

    private static final class ApiClientException extends Exception {
        final String userMessage;

        ApiClientException(String userMessage) {
            super(userMessage);
            this.userMessage = userMessage;
        }
    }

    private static final String HDR_DEVICE_ID = "X-" + "Device-Id";
    private static final String HDR_DEVICE_SECRET = "X-" + "Device-Secret";
    private static final String HDR_IDEMPOTENCY_KEY = "Idempotency-Key";
    private static final MediaType MEDIA_TYPE_JSON = MediaType.parse("application/json; charset=utf-8");
    private static final MediaType MEDIA_TYPE_JPEG = MediaType.parse("image/jpeg");

    private static final String MSG_INVALID_URL = "尚未設定連線位址，請先到「設定家人」輸入雲端服務位址並測試連線。";
    private static final String MSG_FILE_MISSING = "找不到要上傳的相片檔案，請重新拍攝或選取。";
    private static final String MSG_TIMEOUT = "連線等待逾時，請稍後再試一次。";
    private static final String MSG_UNREACHABLE = "目前無法連上雲端服務，請檢查網路連線或服務位址。";
    private static final String MSG_NETWORK_UNSTABLE = "目前網路連線不穩定，請稍後再試一次。";
    private static final String MSG_PARSE_ERROR = "雲端回應資料格式異常，請稍後再試一次。";

    private final OkHttpClient client;
    private final Gson gson;
    private final Handler mainHandler;
    private final ExecutorService apiExecutor;
    private final CredentialStore credentialStore;
    private final Context appContext;
    private final ConcurrentHashMap<String, Object> urlLocks = new ConcurrentHashMap<>();

    public SmartMedApiClient() {
        this(null, new InMemoryCredentialStore(), createDefaultClient(), Executors.newCachedThreadPool(), true);
    }

    public SmartMedApiClient(Context context) {
        this(context != null ? context.getApplicationContext() : null,
                new AppPrefsCredentialStore(new AppPrefs(context)),
                createDefaultClient(),
                Executors.newCachedThreadPool(),
                true);
    }

    public SmartMedApiClient(AppPrefs appPrefs) {
        this(null, new AppPrefsCredentialStore(appPrefs), createDefaultClient(), Executors.newCachedThreadPool(), true);
    }

    public SmartMedApiClient(CredentialStore credentialStore, OkHttpClient client, ExecutorService executor, boolean postToMainLooper) {
        this(null, credentialStore, client, executor, postToMainLooper);
    }

    private SmartMedApiClient(Context appContext, CredentialStore credentialStore, OkHttpClient client, ExecutorService executor, boolean postToMainLooper) {
        this.appContext = appContext;
        this.credentialStore = credentialStore != null ? credentialStore : new InMemoryCredentialStore();
        this.client = client != null ? client : createDefaultClient();
        this.apiExecutor = executor != null ? executor : Executors.newCachedThreadPool();
        this.gson = new Gson();
        Looper mainLooper = postToMainLooper ? Looper.getMainLooper() : null;
        this.mainHandler = mainLooper != null ? new Handler(mainLooper) : null;
    }

    private static OkHttpClient createDefaultClient() {
        return new OkHttpClient.Builder()
                .connectTimeout(15, TimeUnit.SECONDS)
                .writeTimeout(45, TimeUnit.SECONDS)
                .readTimeout(90, TimeUnit.SECONDS)
                .build();
    }

    private Object lockForUrl(String urlSnapshot) {
        return urlLocks.computeIfAbsent(urlSnapshot, k -> new Object());
    }

    private void post(Runnable r) {
        if (mainHandler != null) {
            mainHandler.post(r);
        } else {
            r.run();
        }
    }

    public void checkHealth(String baseUrl, HealthCallback callback) {
        final String urlSnapshot = AppPrefs.normalizeBaseUrl(baseUrl);
        if (!AppPrefs.isValidHttpUrl(urlSnapshot)) {
            post(() -> {
                if (callback != null) callback.onError(MSG_INVALID_URL);
            });
            return;
        }
        apiExecutor.execute(() -> {
            Request request = new Request.Builder()
                    .url(urlSnapshot + "/api/v2/health")
                    .get()
                    .build();
            try (Response response = client.newCall(request).execute();
                 ResponseBody body = response.body()) {
                String bodyStr = body != null ? body.string() : "";
                if (!response.isSuccessful()) {
                    String err = extractErrorMessage(response.code(), bodyStr);
                    post(() -> {
                        if (callback != null) callback.onError(err);
                    });
                    return;
                }
                HealthStatus parsed = gson.fromJson(bodyStr, HealthStatus.class);
                if (parsed == null) {
                    post(() -> {
                        if (callback != null) callback.onError(MSG_PARSE_ERROR);
                    });
                    return;
                }
                post(() -> {
                    if (callback != null) callback.onSuccess(parsed);
                });
            } catch (IOException e) {
                String err = mapNetworkException(e);
                post(() -> {
                    if (callback != null) callback.onError(err);
                });
            } catch (Exception e) {
                post(() -> {
                    if (callback != null) callback.onError(MSG_PARSE_ERROR);
                });
            }
        });
    }

    public void ensureDeviceRegistered(String baseUrl, AuthCallback callback) {
        final String urlSnapshot = AppPrefs.normalizeBaseUrl(baseUrl);
        if (!AppPrefs.isValidHttpUrl(urlSnapshot)) {
            post(() -> {
                if (callback != null) callback.onError(MSG_INVALID_URL);
            });
            return;
        }
        apiExecutor.execute(() -> {
            try {
                AuthDeviceResponse res = ensureDeviceRegisteredSync(urlSnapshot, true);
                post(() -> {
                    if (callback != null) callback.onSuccess(res);
                });
            } catch (IOException e) {
                String err = mapNetworkException(e);
                post(() -> {
                    if (callback != null) callback.onError(err);
                });
            } catch (ApiClientException e) {
                post(() -> {
                    if (callback != null) callback.onError(e.userMessage);
                });
            } catch (Exception e) {
                post(() -> {
                    if (callback != null) callback.onError(MSG_NETWORK_UNSTABLE);
                });
            }
        });
    }

    public void getProfile(String baseUrl, ProfileCallback callback) {
        executeAuthenticated(
                baseUrl,
                (urlSnapshot, deviceId, deviceSecret) -> withDeviceHeaders(new Request.Builder()
                        .url(urlSnapshot + "/api/v2/profile")
                        .get(), deviceId, deviceSecret).build(),
                (code, bodyStr) -> {
                    if (code < 200 || code >= 300) {
                        throw new ApiClientException(extractErrorMessage(code, bodyStr));
                    }
                    ProfileEnvelope env = gson.fromJson(bodyStr, ProfileEnvelope.class);
                    if (env == null || env.profile == null) {
                        throw new ApiClientException(MSG_PARSE_ERROR);
                    }
                    post(() -> {
                        if (callback != null) callback.onSuccess(env.profile);
                    });
                },
                msg -> post(() -> {
                    if (callback != null) callback.onError(msg);
                })
        );
    }

    public void updateProfile(String baseUrl, ProfileDto profile, ProfileCallback callback) {
        ProfileDto safeProfile = profile != null ? profile : new ProfileDto();
        String payloadJson = gson.toJson(safeProfile);
        executeAuthenticated(
                baseUrl,
                (urlSnapshot, deviceId, deviceSecret) -> withDeviceHeaders(new Request.Builder()
                        .url(urlSnapshot + "/api/v2/profile")
                        .put(RequestBody.create(payloadJson, MEDIA_TYPE_JSON)), deviceId, deviceSecret).build(),
                (code, bodyStr) -> {
                    if (code < 200 || code >= 300) {
                        throw new ApiClientException(extractErrorMessage(code, bodyStr));
                    }
                    ProfileEnvelope env = gson.fromJson(bodyStr, ProfileEnvelope.class);
                    if (env == null || env.profile == null) {
                        throw new ApiClientException(MSG_PARSE_ERROR);
                    }
                    post(() -> {
                        if (callback != null) callback.onSuccess(env.profile);
                    });
                },
                msg -> post(() -> {
                    if (callback != null) callback.onError(msg);
                })
        );
    }

    public void createPairingCode(String baseUrl, PairingCallback callback) {
        executeAuthenticated(
                baseUrl,
                (urlSnapshot, deviceId, deviceSecret) -> withDeviceHeaders(new Request.Builder()
                        .url(urlSnapshot + "/api/v2/pairing/code")
                        .post(RequestBody.create(new byte[0], null)), deviceId, deviceSecret).build(),
                (code, bodyStr) -> {
                    if (code < 200 || code >= 300) {
                        throw new ApiClientException(extractErrorMessage(code, bodyStr));
                    }
                    PairingCodeResponse parsed = gson.fromJson(bodyStr, PairingCodeResponse.class);
                    if (parsed == null || parsed.pairingCode == null || parsed.pairingCode.trim().isEmpty()) {
                        throw new ApiClientException(MSG_PARSE_ERROR);
                    }
                    post(() -> {
                        if (callback != null) callback.onSuccess(parsed);
                    });
                },
                msg -> post(() -> {
                    if (callback != null) callback.onError(msg);
                })
        );
    }

    public void scanPrescription(String baseUrl, File imageFile, String mimeType, ScanCallback callback) {
        if (imageFile == null || !imageFile.exists()) {
            post(() -> {
                if (callback != null) callback.onError(MSG_FILE_MISSING);
            });
            return;
        }
        MediaType mediaType = parseImageMediaType(mimeType);
        executeAuthenticated(
                baseUrl,
                (urlSnapshot, deviceId, deviceSecret) -> {
                    RequestBody fileBody = RequestBody.create(imageFile, mediaType);
                    RequestBody body = new MultipartBody.Builder()
                            .setType(MultipartBody.FORM)
                            .addFormDataPart("file", imageFile.getName(), fileBody)
                            .build();
                    return withDeviceHeaders(new Request.Builder()
                            .url(urlSnapshot + "/api/v2/prescriptions/scan")
                            .post(body), deviceId, deviceSecret).build();
                },
                (code, bodyStr) -> {
                    if (code < 200 || code >= 300) {
                        throw new ApiClientException(extractErrorMessage(code, bodyStr));
                    }
                    ScanResponse parsed = gson.fromJson(bodyStr, ScanResponse.class);
                    if (parsed == null) {
                        throw new ApiClientException(MSG_PARSE_ERROR);
                    }
                    post(() -> {
                        if (callback != null) callback.onSuccess(parsed);
                    });
                },
                msg -> post(() -> {
                    if (callback != null) callback.onError(msg);
                })
        );
    }

    public void previewPrescriptionSafety(String baseUrl, PrescriptionCreateRequest request, PreviewSafetyCallback callback) {
        PrescriptionCreateRequest safeReq = request != null ? request : new PrescriptionCreateRequest();
        String payloadJson = gson.toJson(safeReq);
        executeAuthenticated(
                baseUrl,
                (urlSnapshot, deviceId, deviceSecret) -> withDeviceHeaders(new Request.Builder()
                        .url(urlSnapshot + "/api/v2/prescriptions/preview-safety")
                        .post(RequestBody.create(payloadJson, MEDIA_TYPE_JSON)), deviceId, deviceSecret).build(),
                (code, bodyStr) -> {
                    if (code < 200 || code >= 300) {
                        throw new ApiClientException(extractErrorMessage(code, bodyStr));
                    }
                    PreviewSafetyResponse parsed = gson.fromJson(bodyStr, PreviewSafetyResponse.class);
                    if (parsed == null) {
                        throw new ApiClientException(MSG_PARSE_ERROR);
                    }
                    post(() -> {
                        if (callback != null) callback.onSuccess(parsed);
                    });
                },
                msg -> post(() -> {
                    if (callback != null) callback.onError(msg);
                })
        );
    }

    public void createPrescription(String baseUrl, PrescriptionCreateRequest request, CreatePrescriptionCallback callback) {
        createPrescription(baseUrl, request, UUID.randomUUID().toString(), callback);
    }

    public void createPrescription(
            String baseUrl,
            PrescriptionCreateRequest request,
            String idempotencyKey,
            CreatePrescriptionCallback callback
    ) {
        PrescriptionCreateRequest safeReq = request != null ? request : new PrescriptionCreateRequest();
        String payloadJson = gson.toJson(safeReq);
        final String idemKey = (idempotencyKey != null && !idempotencyKey.trim().isEmpty())
                ? idempotencyKey.trim()
                : UUID.randomUUID().toString();
        executeAuthenticated(
                baseUrl,
                (urlSnapshot, deviceId, deviceSecret) -> withDeviceHeaders(new Request.Builder()
                        .url(urlSnapshot + "/api/v2/prescriptions")
                        .header(HDR_IDEMPOTENCY_KEY, idemKey)
                        .post(RequestBody.create(payloadJson, MEDIA_TYPE_JSON)), deviceId, deviceSecret).build(),
                (code, bodyStr) -> {
                    if (code == 409) {
                        SafetyReport report = extractConflictSafetyReport(bodyStr);
                        String message = extractErrorMessage(409, bodyStr);
                        post(() -> {
                            if (callback != null) callback.onCriticalConflict(report, message);
                        });
                        return;
                    }
                    if (code < 200 || code >= 300) {
                        throw new ApiClientException(extractErrorMessage(code, bodyStr));
                    }
                    CreatePrescriptionResponse parsed = gson.fromJson(bodyStr, CreatePrescriptionResponse.class);
                    if (parsed == null) {
                        throw new ApiClientException(MSG_PARSE_ERROR);
                    }
                    post(() -> {
                        if (callback != null) callback.onSuccess(parsed);
                    });
                },
                msg -> post(() -> {
                    if (callback != null) callback.onError(msg);
                })
        );
    }

    public void listPrescriptions(String baseUrl, boolean includeArchived, HistoryCallback callback) {
        executeAuthenticated(
                baseUrl,
                (urlSnapshot, deviceId, deviceSecret) -> {
                    HttpUrl parsed = HttpUrl.parse(urlSnapshot + "/api/v2/prescriptions");
                    if (parsed == null) {
                        throw new IllegalStateException(MSG_INVALID_URL);
                    }
                    HttpUrl url = parsed.newBuilder()
                            .addQueryParameter("include_archived", includeArchived ? "true" : "false")
                            .build();
                    return withDeviceHeaders(new Request.Builder()
                            .url(url)
                            .get(), deviceId, deviceSecret).build();
                },
                (code, bodyStr) -> {
                    if (code < 200 || code >= 300) {
                        throw new ApiClientException(extractErrorMessage(code, bodyStr));
                    }
                    PrescriptionsEnvelope env = gson.fromJson(bodyStr, PrescriptionsEnvelope.class);
                    List<PrescriptionRecord> records = (env != null && env.prescriptions != null)
                            ? env.prescriptions
                            : new ArrayList<>();
                    post(() -> {
                        if (callback != null) callback.onSuccess(records);
                    });
                },
                msg -> post(() -> {
                    if (callback != null) callback.onError(msg);
                })
        );
    }

    public void deletePrescription(String baseUrl, long prescriptionId, SimpleCallback callback) {
        executeAuthenticated(
                baseUrl,
                (urlSnapshot, deviceId, deviceSecret) -> withDeviceHeaders(new Request.Builder()
                        .url(urlSnapshot + "/api/v2/prescriptions/" + prescriptionId)
                        .delete(), deviceId, deviceSecret).build(),
                (code, bodyStr) -> {
                    if (code < 200 || code >= 300) {
                        throw new ApiClientException(extractErrorMessage(code, bodyStr));
                    }
                    post(() -> {
                        if (callback != null) callback.onSuccess("已封存移除該筆處方紀錄。");
                    });
                },
                msg -> post(() -> {
                    if (callback != null) callback.onError(msg);
                })
        );
    }

    public void reactivatePrescription(String baseUrl, long prescriptionId, ReactivateCallback callback) {
        executeAuthenticated(
                baseUrl,
                (urlSnapshot, deviceId, deviceSecret) -> withDeviceHeaders(new Request.Builder()
                        .url(urlSnapshot + "/api/v2/prescriptions/" + prescriptionId + "/reactivate")
                        .post(RequestBody.create("{}", MEDIA_TYPE_JSON)), deviceId, deviceSecret).build(),
                (code, bodyStr) -> {
                    if (code < 200 || code >= 300) {
                        throw new ApiClientException(extractErrorMessage(code, bodyStr));
                    }
                    ReactivateResponse parsed = gson.fromJson(bodyStr, ReactivateResponse.class);
                    if (parsed == null) {
                        throw new ApiClientException(MSG_PARSE_ERROR);
                    }
                    post(() -> {
                        if (callback != null) callback.onSuccess(parsed);
                    });
                },
                msg -> post(() -> {
                    if (callback != null) callback.onError(msg);
                })
        );
    }

    public void updateMedNickname(String baseUrl, long medId, String nickname, UpdateNicknameCallback callback) {
        String safeNick = nickname != null ? nickname.trim() : "";
        JsonObject payload = new JsonObject();
        payload.addProperty("nickname", safeNick);
        String payloadJson = gson.toJson(payload);
        executeAuthenticated(
                baseUrl,
                (urlSnapshot, deviceId, deviceSecret) -> withDeviceHeaders(new Request.Builder()
                        .url(urlSnapshot + "/api/v2/prescriptions/meds/" + medId + "/nickname")
                        .patch(RequestBody.create(payloadJson, MEDIA_TYPE_JSON)), deviceId, deviceSecret).build(),
                (code, bodyStr) -> {
                    if (code < 200 || code >= 300) {
                        throw new ApiClientException(extractErrorMessage(code, bodyStr));
                    }
                    UpdateNicknameResponse parsed = gson.fromJson(bodyStr, UpdateNicknameResponse.class);
                    if (parsed == null) {
                        throw new ApiClientException(MSG_PARSE_ERROR);
                    }
                    post(() -> {
                        if (callback != null) callback.onSuccess(parsed);
                    });
                },
                msg -> post(() -> {
                    if (callback != null) callback.onError(msg);
                })
        );
    }

    public void getTodaySchedule(String baseUrl, String dateOrNull, TodayScheduleCallback callback) {
        executeAuthenticated(
                baseUrl,
                (urlSnapshot, deviceId, deviceSecret) -> {
                    HttpUrl parsed = HttpUrl.parse(urlSnapshot + "/api/v2/schedule/today");
                    if (parsed == null) {
                        throw new IllegalStateException(MSG_INVALID_URL);
                    }
                    HttpUrl.Builder ub = parsed.newBuilder();
                    if (dateOrNull != null && !dateOrNull.trim().isEmpty()) {
                        ub.addQueryParameter("date", dateOrNull.trim());
                    }
                    return withDeviceHeaders(new Request.Builder()
                            .url(ub.build())
                            .get(), deviceId, deviceSecret).build();
                },
                (code, bodyStr) -> {
                    if (code < 200 || code >= 300) {
                        throw new ApiClientException(extractErrorMessage(code, bodyStr));
                    }
                    TodayScheduleResponse parsed = gson.fromJson(bodyStr, TodayScheduleResponse.class);
                    if (parsed == null || parsed.schedule == null) {
                        throw new ApiClientException(MSG_PARSE_ERROR);
                    }
                    post(() -> {
                        if (callback != null) callback.onSuccess(parsed);
                    });
                },
                msg -> post(() -> {
                    if (callback != null) callback.onError(msg);
                })
        );
    }

    public void markAdherenceSlot(String baseUrl, AdherenceSlotRequest request, ScheduleCallback callback) {
        AdherenceSlotRequest safeReq = request != null ? request : new AdherenceSlotRequest();
        String payloadJson = gson.toJson(safeReq);
        executeAuthenticated(
                baseUrl,
                (urlSnapshot, deviceId, deviceSecret) -> withDeviceHeaders(new Request.Builder()
                        .url(urlSnapshot + "/api/v2/adherence/slot")
                        .post(RequestBody.create(payloadJson, MEDIA_TYPE_JSON)), deviceId, deviceSecret).build(),
                (code, bodyStr) -> {
                    if (code < 200 || code >= 300) {
                        throw new ApiClientException(extractErrorMessage(code, bodyStr));
                    }
                    ScheduleEnvelope env = gson.fromJson(bodyStr, ScheduleEnvelope.class);
                    if (env == null || env.schedule == null) {
                        throw new ApiClientException(MSG_PARSE_ERROR);
                    }
                    post(() -> {
                        if (callback != null) callback.onSuccess(env.schedule);
                    });
                },
                msg -> post(() -> {
                    if (callback != null) callback.onError(msg);
                })
        );
    }

    public void syncAdherence(String baseUrl, List<AdherenceSyncItem> items, ScheduleCallback callback) {
        List<AdherenceSyncItem> safeItems = items != null ? items : Collections.emptyList();
        String payloadJson = gson.toJson(new AdherenceSyncPayload(safeItems));
        executeAuthenticated(
                baseUrl,
                (urlSnapshot, deviceId, deviceSecret) -> withDeviceHeaders(new Request.Builder()
                        .url(urlSnapshot + "/api/v2/adherence/sync")
                        .post(RequestBody.create(payloadJson, MEDIA_TYPE_JSON)), deviceId, deviceSecret).build(),
                (code, bodyStr) -> {
                    if (code < 200 || code >= 300) {
                        throw new ApiClientException(extractErrorMessage(code, bodyStr));
                    }
                    ScheduleEnvelope env = gson.fromJson(bodyStr, ScheduleEnvelope.class);
                    if (env == null || env.schedule == null) {
                        throw new ApiClientException(MSG_PARSE_ERROR);
                    }
                    post(() -> {
                        if (callback != null) callback.onSuccess(env.schedule);
                    });
                },
                msg -> post(() -> {
                    if (callback != null) callback.onError(msg);
                })
        );
    }

    public void verifyPills(String baseUrl, File imageFile, String mimeType,
                            String slotKey, String localDate, PillVerifyCallback callback) {
        if (imageFile == null || !imageFile.exists()) {
            post(() -> {
                if (callback != null) callback.onError(MSG_FILE_MISSING);
            });
            return;
        }
        MediaType mediaType = parseImageMediaType(mimeType);
        executeAuthenticated(
                baseUrl,
                (urlSnapshot, deviceId, deviceSecret) -> {
                    RequestBody fileBody = RequestBody.create(imageFile, mediaType);
                    MultipartBody.Builder mb = new MultipartBody.Builder()
                            .setType(MultipartBody.FORM)
                            .addFormDataPart("file", imageFile.getName(), fileBody);
                    if (slotKey != null && !slotKey.trim().isEmpty()) {
                        mb.addFormDataPart("slot_key", slotKey.trim());
                    }
                    if (localDate != null && !localDate.trim().isEmpty()) {
                        mb.addFormDataPart("local_date", localDate.trim());
                    }
                    return withDeviceHeaders(new Request.Builder()
                            .url(urlSnapshot + "/api/v2/pills/verify")
                            .post(mb.build()), deviceId, deviceSecret).build();
                },
                (code, bodyStr) -> {
                    if (code < 200 || code >= 300) {
                        throw new ApiClientException(extractErrorMessage(code, bodyStr));
                    }
                    PillVerifyResponse parsed = gson.fromJson(bodyStr, PillVerifyResponse.class);
                    if (parsed == null) {
                        throw new ApiClientException(MSG_PARSE_ERROR);
                    }
                    post(() -> {
                        if (callback != null) callback.onSuccess(parsed);
                    });
                },
                msg -> post(() -> {
                    if (callback != null) callback.onError(msg);
                })
        );
    }

    public void multiPacketEnroll(String baseUrl,
                                  List<File> files,
                                  List<String> mimeTypes,
                                  List<String> slotKeys,
                                  String localDate,
                                  boolean autoSave,
                                  MultiPacketEnrollCallback callback) {
        if (files == null || slotKeys == null || files.size() < 2 || files.size() > 4 || files.size() != slotKeys.size()) {
            post(() -> {
                if (callback != null) callback.onError("請選取 2 至 4 包不同時段的藥包照片。");
            });
            return;
        }
        for (File f : files) {
            if (f == null || !f.exists()) {
                post(() -> {
                    if (callback != null) callback.onError(MSG_FILE_MISSING);
                });
                return;
            }
        }
        final String joinedSlots = String.join(",", slotKeys);
        executeAuthenticated(
                baseUrl,
                (urlSnapshot, deviceId, secret) -> {
                    MultipartBody.Builder mb = new MultipartBody.Builder().setType(MultipartBody.FORM);
                    for (int i = 0; i < files.size(); i++) {
                        File f = files.get(i);
                        String mime = (mimeTypes != null && i < mimeTypes.size()) ? mimeTypes.get(i) : "image/jpeg";
                        MediaType mt = parseImageMediaType(mime);
                        mb.addFormDataPart("files", f.getName(), RequestBody.create(f, mt));
                    }
                    mb.addFormDataPart("slot_keys", joinedSlots);
                    mb.addFormDataPart("auto_save", autoSave ? "true" : "false");
                    if (localDate != null && !localDate.trim().isEmpty()) {
                        mb.addFormDataPart("local_date", localDate.trim());
                    }
                    return withDeviceHeaders(
                            new Request.Builder()
                                    .url(urlSnapshot + "/api/v2/pills/multi-packet-enroll")
                                    .post(mb.build()),
                            deviceId,
                            secret
                    ).build();
                },
                (code, bodyStr) -> {
                    if (code < 200 || code >= 300) {
                        throw new ApiClientException(extractErrorMessage(code, bodyStr));
                    }
                    MultiPacketEnrollResponse parsed = gson.fromJson(bodyStr, MultiPacketEnrollResponse.class);
                    if (parsed == null) {
                        throw new ApiClientException(MSG_PARSE_ERROR);
                    }
                    post(() -> {
                        if (callback != null) callback.onSuccess(parsed);
                    });
                },
                error -> post(() -> {
                    if (callback != null) callback.onError(error);
                })
        );
    }

    // ---------- 舊版介面相容橋接（待各頁面升級完成後可視需要移除） ----------

    public void testConnection(String baseUrl, SimpleCallback callback) {
        checkHealth(baseUrl, new HealthCallback() {
            @Override
            public void onSuccess(HealthStatus health) {
                if (callback == null) return;
                String msg = health.kbIntegrityOk
                        ? "連線正常，已完成用藥知識庫準備（共 " + health.kbDrugsCount + " 筆資料）。"
                        : "連線正常，雲端服務運作中。";
                callback.onSuccess(msg);
            }

            @Override
            public void onError(String error) {
                if (callback != null) callback.onError(error);
            }
        });
    }

    public void uploadPrescription(String baseUrl, File imageFile, UploadCallback callback) {
        scanPrescription(baseUrl, imageFile, "image/jpeg", new ScanCallback() {
            @Override
            public void onSuccess(ScanResponse response) {
                if (callback != null) callback.onSuccess(response);
            }

            @Override
            public void onError(String error) {
                if (callback != null) callback.onError(error);
            }
        });
    }

    public void fetchHistory(String baseUrl, HistoryCallback callback) {
        listPrescriptions(baseUrl, false, callback);
    }

    public void submitConfirmedPrescription(String baseUrl, List<MedItem> meds, SimpleCallback callback) {
        PrescriptionCreateRequest req = PrescriptionCreateRequest.fromMedItems(
                "診所藥單", null, null, null, "", "", false, meds
        );
        createPrescription(baseUrl, req, new CreatePrescriptionCallback() {
            @Override
            public void onSuccess(CreatePrescriptionResponse response) {
                if (callback != null) callback.onSuccess("已將藥單安全存入雲端藥箱。");
            }

            @Override
            public void onCriticalConflict(SafetyReport safetyReport, String message) {
                if (callback != null) callback.onError(message);
            }

            @Override
            public void onError(String error) {
                if (callback != null) callback.onError(error);
            }
        });
    }

    // ---------- 核心驗證、單一註冊鎖與 401 自癒流程 ----------

    private void executeAuthenticated(String baseUrl,
                                      RequestFactory factory,
                                      ResponseHandler handler,
                                      ErrorDispatcher errorDispatcher) {
        final String urlSnapshot = AppPrefs.normalizeBaseUrl(baseUrl);
        if (!AppPrefs.isValidHttpUrl(urlSnapshot)) {
            errorDispatcher.onError(MSG_INVALID_URL);
            return;
        }

        apiExecutor.execute(() -> {
            try {
                if (credentialStore.getDeviceSecret(urlSnapshot).isEmpty()) {
                    ensureDeviceRegisteredSync(urlSnapshot, false);
                }

                for (int attempt = 0; attempt < 2; attempt++) {
                    final String usedDeviceId;
                    final String usedSecret;
                    synchronized (lockForUrl(urlSnapshot)) {
                        usedDeviceId = credentialStore.getOrCreateDeviceId(urlSnapshot);
                        usedSecret = credentialStore.getDeviceSecret(urlSnapshot);
                    }

                    Request request = factory.build(urlSnapshot, usedDeviceId, usedSecret);
                    try (Response response = client.newCall(request).execute();
                         ResponseBody body = response.body()) {
                        int code = response.code();
                        String bodyStr = body != null ? body.string() : "";

                        if (code == 401 && attempt == 0) {
                            synchronized (lockForUrl(urlSnapshot)) {
                                String curId = credentialStore.getOrCreateDeviceId(urlSnapshot);
                                String curSecret = credentialStore.getDeviceSecret(urlSnapshot);
                                if (usedDeviceId.equals(curId) && usedSecret.equals(curSecret)) {
                                    credentialStore.resetDeviceCredentials(urlSnapshot);
                                }
                                ensureDeviceRegisteredSync(urlSnapshot, true);
                            }
                            continue;
                        }

                        handler.handle(code, bodyStr);
                        return;
                    }
                }
            } catch (IOException e) {
                String msg = mapNetworkException(e);
                if (appContext != null) {
                    CrashReportStore.recordLastError(appContext, "網路連線", msg);
                }
                errorDispatcher.onError(msg);
            } catch (ApiClientException e) {
                if (appContext != null) {
                    CrashReportStore.recordLastError(appContext, "雲端回應", e.userMessage);
                }
                errorDispatcher.onError(e.userMessage);
            } catch (Exception e) {
                if (appContext != null) {
                    CrashReportStore.recordLastError(appContext, "系統操作", MSG_NETWORK_UNSTABLE);
                }
                errorDispatcher.onError(MSG_NETWORK_UNSTABLE);
            }
        });
    }

    private AuthDeviceResponse ensureDeviceRegisteredSync(String urlSnapshot, boolean forceCall)
            throws IOException, ApiClientException {
        synchronized (lockForUrl(urlSnapshot)) {
            String existingSecret = credentialStore.getDeviceSecret(urlSnapshot);
            if (!forceCall && !existingSecret.isEmpty()) {
                AuthDeviceResponse cached = new AuthDeviceResponse();
                cached.deviceSecret = existingSecret;
                return cached;
            }

            AuthDeviceResponse first = executeAuthDeviceRequest(urlSnapshot);
            if (first.deviceSecret != null && !first.deviceSecret.trim().isEmpty()) {
                credentialStore.setDeviceSecret(urlSnapshot, first.deviceSecret.trim());
                return first;
            }

            // 後端回傳空憑證時絕不覆寫既有憑證；若本地亦無憑證則重新生成識別碼再註冊一次
            if (credentialStore.getDeviceSecret(urlSnapshot).isEmpty()) {
                credentialStore.resetDeviceCredentials(urlSnapshot);
                AuthDeviceResponse second = executeAuthDeviceRequest(urlSnapshot);
                if (second.deviceSecret != null && !second.deviceSecret.trim().isEmpty()) {
                    credentialStore.setDeviceSecret(urlSnapshot, second.deviceSecret.trim());
                }
                if (credentialStore.getDeviceSecret(urlSnapshot).isEmpty()) {
                    throw new ApiClientException("裝置驗證未通過，請稍後再試一次。");
                }
                return second;
            }

            return first;
        }
    }

    private AuthDeviceResponse executeAuthDeviceRequest(String urlSnapshot)
            throws IOException, ApiClientException {
        for (int attempt = 0; attempt < 2; attempt++) {
            String deviceId = credentialStore.getOrCreateDeviceId(urlSnapshot);
            String secret = credentialStore.getDeviceSecret(urlSnapshot);

            Request.Builder rb = new Request.Builder()
                    .url(urlSnapshot + "/api/v2/auth/device")
                    .header(HDR_DEVICE_ID, deviceId)
                    .post(RequestBody.create(new byte[0], null));
            if (!secret.isEmpty()) {
                rb.header(HDR_DEVICE_SECRET, secret);
            }

            try (Response response = client.newCall(rb.build()).execute();
                 ResponseBody body = response.body()) {
                int code = response.code();
                String bodyStr = body != null ? body.string() : "";
                if (code == 401 && attempt == 0) {
                    credentialStore.resetDeviceCredentials(urlSnapshot);
                    continue;
                }
                if (!response.isSuccessful()) {
                    throw new ApiClientException(extractErrorMessage(code, bodyStr));
                }
                AuthDeviceResponse parsed = gson.fromJson(bodyStr, AuthDeviceResponse.class);
                if (parsed == null) {
                    throw new ApiClientException(MSG_PARSE_ERROR);
                }
                return parsed;
            }
        }
        throw new ApiClientException("裝置驗證未通過，請稍後再試一次。");
    }

    public void loadTestPersona(String baseUrl, String persona, LoadPersonaCallback callback) {
        Map<String, String> payload = new HashMap<>();
        payload.put("persona", persona != null ? persona.trim() : "wang_conflict");
        String payloadJson = gson.toJson(payload);
        executeAuthenticated(
                baseUrl,
                (urlSnapshot, deviceId, deviceSecret) -> withDeviceHeaders(new Request.Builder()
                        .url(urlSnapshot + "/api/v2/demo/load-persona")
                        .post(RequestBody.create(payloadJson, MEDIA_TYPE_JSON)), deviceId, deviceSecret).build(),
                (code, bodyStr) -> {
                    if (code < 200 || code >= 300) {
                        throw new ApiClientException(extractErrorMessage(code, bodyStr));
                    }
                    LoadPersonaResponse parsed = gson.fromJson(bodyStr, LoadPersonaResponse.class);
                    if (parsed == null) {
                        throw new ApiClientException(MSG_PARSE_ERROR);
                    }
                    post(() -> {
                        if (callback != null) callback.onSuccess(parsed);
                    });
                },
                msg -> post(() -> {
                    if (callback != null) callback.onError(msg);
                })
        );
    }

    public void submitBugReport(String baseUrl, BugReportRequest report, BugReportCallback callback) {
        final String urlSnapshot = AppPrefs.normalizeBaseUrl(baseUrl);
        if (urlSnapshot.isEmpty() || !AppPrefs.isValidHttpUrl(urlSnapshot)) {
            post(() -> {
                if (callback != null) callback.onError(MSG_INVALID_URL);
            });
            return;
        }
        final String payloadJson = gson.toJson(report != null ? report : new BugReportRequest());
        apiExecutor.execute(() -> {
            String deviceId = credentialStore.getOrCreateDeviceId(urlSnapshot);
            String deviceSecret = credentialStore.getDeviceSecret(urlSnapshot);
            Request req = withDeviceHeaders(new Request.Builder()
                    .url(urlSnapshot + "/api/v2/feedback/report")
                    .post(RequestBody.create(payloadJson, MEDIA_TYPE_JSON)), deviceId, deviceSecret).build();
            try (Response response = client.newCall(req).execute();
                 ResponseBody body = response.body()) {
                int code = response.code();
                String bodyStr = body != null ? body.string() : "";
                if (code < 200 || code >= 300) {
                    String err = extractErrorMessage(code, bodyStr);
                    post(() -> {
                        if (callback != null) callback.onError(err);
                    });
                    return;
                }
                BugReportResponse parsed = gson.fromJson(bodyStr, BugReportResponse.class);
                if (parsed == null) {
                    post(() -> {
                        if (callback != null) callback.onError(MSG_PARSE_ERROR);
                    });
                    return;
                }
                post(() -> {
                    if (callback != null) callback.onSuccess(parsed);
                });
            } catch (IOException e) {
                String err = mapNetworkException(e);
                post(() -> {
                    if (callback != null) callback.onError(err);
                });
            } catch (Exception e) {
                post(() -> {
                    if (callback != null) callback.onError(MSG_NETWORK_UNSTABLE);
                });
            }
        });
    }

    private static Request.Builder withDeviceHeaders(Request.Builder builder, String deviceId, String deviceSecret) {
        if (deviceId != null && !deviceId.isEmpty()) {
            builder.header(HDR_DEVICE_ID, deviceId);
        }
        if (deviceSecret != null && !deviceSecret.isEmpty()) {
            builder.header(HDR_DEVICE_SECRET, deviceSecret);
        }
        return builder;
    }

    private static MediaType parseImageMediaType(String mimeType) {
        if (mimeType != null) {
            String m = mimeType.trim();
            if ("image/png".equalsIgnoreCase(m) || "image/webp".equalsIgnoreCase(m) || "image/jpeg".equalsIgnoreCase(m)) {
                MediaType parsed = MediaType.parse(m);
                if (parsed != null) {
                    return parsed;
                }
            }
        }
        return MEDIA_TYPE_JPEG;
    }

    private SafetyReport extractConflictSafetyReport(String bodyStr) {
        if (bodyStr == null || bodyStr.trim().isEmpty()) {
            return null;
        }
        try {
            JsonObject root = JsonParser.parseString(bodyStr).getAsJsonObject();
            if (!root.has("error") || !root.get("error").isJsonObject()) {
                return null;
            }
            JsonObject err = root.getAsJsonObject("error");
            if (!err.has("details") || !err.get("details").isJsonObject()) {
                return null;
            }
            JsonObject details = err.getAsJsonObject("details");
            if (!details.has("safety_report") || !details.get("safety_report").isJsonObject()) {
                return null;
            }
            return gson.fromJson(details.get("safety_report"), SafetyReport.class);
        } catch (Exception e) {
            return null;
        }
    }

    private String extractErrorMessage(int statusCode, String bodyStr) {
        if (bodyStr != null && !bodyStr.trim().isEmpty()) {
            try {
                JsonElement rootEl = JsonParser.parseString(bodyStr);
                if (rootEl.isJsonObject()) {
                    JsonObject root = rootEl.getAsJsonObject();
                    if (root.has("error") && root.get("error").isJsonObject()) {
                        JsonObject errObj = root.getAsJsonObject("error");
                        if (errObj.has("message_zh") && !errObj.get("message_zh").isJsonNull()) {
                            String rawMsg = errObj.get("message_zh").getAsString();
                            String cleaned = DisplayTextSanitizer.sanitize(rawMsg);
                            if (!cleaned.isEmpty()) {
                                return cleaned;
                            }
                        }
                    }
                }
            } catch (Exception ignored) {
            }
        }
        return mapStatusFallback(statusCode);
    }

    private static String mapStatusFallback(int statusCode) {
        if (statusCode == 400 || statusCode == 422) {
            return "輸入的資料格式或數值範圍不正確，請檢查後再試。";
        }
        if (statusCode == 401) {
            return "裝置驗證未通過，請稍後再試一次。";
        }
        if (statusCode == 404) {
            return "找不到指定的用藥紀錄。";
        }
        if (statusCode == 409) {
            return "偵測到重要用藥安全提醒，請與醫師或藥師確認後再儲存。";
        }
        if (statusCode == 413) {
            return "相片檔案過大，請重新拍攝較清楚的照片。";
        }
        if (statusCode == 415) {
            return "不支援的圖片格式，請改用常見相片格式。";
        }
        if (statusCode >= 500) {
            return "雲端服務目前忙碌中，請稍後再試一次。";
        }
        return "目前連線不順暢，請稍後再試一次。";
    }

    private static String mapNetworkException(IOException e) {
        if (e instanceof SocketTimeoutException) {
            return MSG_TIMEOUT;
        }
        if (e instanceof UnknownHostException || e instanceof ConnectException) {
            return MSG_UNREACHABLE;
        }
        return MSG_NETWORK_UNSTABLE;
    }
}
