package com.example.smartmed;

import android.annotation.SuppressLint;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Bundle;
import android.print.PrintAttributes;
import android.print.PrintDocumentAdapter;
import android.print.PrintManager;
import android.text.TextUtils;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.Toast;

import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;

import com.example.smartmed.config.AppPrefs;

import java.util.Locale;

/**
 * 內嵌家屬照護總覽頁面（共用意圖鎖定同源網址、保留登入 Cookie、支援選圖上傳與原生 A4 列印匯出）。
 */
public class CaregiverDashboardActivity extends BaseActivity {

    private WebView webView;
    private ProgressBar progressBar;
    private LinearLayout layoutError;
    private String baseServerUrl = "";
    private String dashboardUrl = "";
    private ValueCallback<Uri[]> filePathCallback;

    private final ActivityResultLauncher<Intent> fileChooserLauncher = registerForActivityResult(
            new ActivityResultContracts.StartActivityForResult(),
            result -> {
                if (filePathCallback == null) {
                    return;
                }
                Uri[] results = null;
                if (result.getResultCode() == RESULT_OK && result.getData() != null) {
                    Uri dataUri = result.getData().getData();
                    if (dataUri != null) {
                        results = new Uri[]{dataUri};
                    } else if (result.getData().getClipData() != null) {
                        int count = result.getData().getClipData().getItemCount();
                        results = new Uri[count];
                        for (int i = 0; i < count; i++) {
                            results[i] = result.getData().getClipData().getItemAt(i).getUri();
                        }
                    }
                }
                filePathCallback.onReceiveValue(results);
                filePathCallback = null;
            }
    );

    public static String buildDashboardUrl(String baseUrl) {
        String normalized = AppPrefs.normalizeBaseUrl(baseUrl);
        if (!AppPrefs.isValidHttpUrl(normalized)) {
            return "";
        }
        return normalized + "/dashboard/";
    }

    public static boolean isSameOriginUrl(String baseUrl, String targetUrl) {
        String normBase = AppPrefs.normalizeBaseUrl(baseUrl);
        if (!AppPrefs.isValidHttpUrl(normBase) || targetUrl == null || targetUrl.trim().isEmpty()) {
            return false;
        }
        try {
            java.net.URI b = new java.net.URI(normBase);
            java.net.URI t = new java.net.URI(targetUrl.trim());
            if (b.getScheme() == null || t.getScheme() == null || b.getHost() == null || t.getHost() == null) {
                return false;
            }
            String bScheme = b.getScheme().toLowerCase(Locale.US);
            String tScheme = t.getScheme().toLowerCase(Locale.US);
            if (!bScheme.equals(tScheme)) {
                return false;
            }
            if (!b.getHost().equalsIgnoreCase(t.getHost())) {
                return false;
            }
            return effectivePort(bScheme, b.getPort()) == effectivePort(tScheme, t.getPort());
        } catch (Exception e) {
            return false;
        }
    }

    private static int effectivePort(String scheme, int port) {
        if (port > 0) {
            return port;
        }
        return "https".equals(scheme) ? 443 : 80;
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_caregiver_dashboard);

        AppPrefs appPrefs = new AppPrefs(this);
        baseServerUrl = appPrefs.getServerUrl();
        dashboardUrl = buildDashboardUrl(baseServerUrl);

        Button btnBack = findViewById(R.id.btn_caregiver_back);
        Button btnRefresh = findViewById(R.id.btn_caregiver_refresh);
        Button btnRetry = findViewById(R.id.btn_caregiver_retry);
        progressBar = findViewById(R.id.progress_caregiver_web);
        layoutError = findViewById(R.id.layout_caregiver_error);
        webView = findViewById(R.id.web_caregiver_dashboard);

        btnBack.setOnClickListener(v -> finish());
        btnRefresh.setOnClickListener(v -> reloadDashboard());
        btnRetry.setOnClickListener(v -> reloadDashboard());

        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                if (webView != null && webView.canGoBack()) {
                    webView.goBack();
                } else {
                    finish();
                }
            }
        });

        if (dashboardUrl.isEmpty()) {
            showErrorOverlay();
            Toast.makeText(this, "請先設定有效的雲端服務位址。", Toast.LENGTH_LONG).show();
            return;
        }

        configureWebView();
        loadDashboard();
    }

    @SuppressLint("SetJavaScriptEnabled")
    private void configureWebView() {
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(true);
        settings.setLoadWithOverviewMode(true);
        settings.setUseWideViewPort(true);
        settings.setBuiltInZoomControls(true);
        settings.setDisplayZoomControls(false);
        settings.setCacheMode(WebSettings.LOAD_DEFAULT);

        CookieManager cookieManager = CookieManager.getInstance();
        cookieManager.setAcceptCookie(true);
        cookieManager.setAcceptThirdPartyCookies(webView, false);

        webView.addJavascriptInterface(new AndroidPrintBridge(), "AndroidPrint");

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request != null ? request.getUrl() : null;
                if (uri == null) {
                    return false;
                }
                String urlStr = uri.toString();
                String scheme = uri.getScheme() != null ? uri.getScheme().toLowerCase(Locale.US) : "";
                if ("tel".equals(scheme)) {
                    try {
                        startActivity(new Intent(Intent.ACTION_DIAL, uri));
                    } catch (ActivityNotFoundException ignored) {
                        Toast.makeText(CaregiverDashboardActivity.this, "此裝置無法直接撥號。", Toast.LENGTH_SHORT).show();
                    }
                    return true;
                }
                if (("http".equals(scheme) || "https".equals(scheme)) && isSameOriginUrl(baseServerUrl, urlStr)) {
                    return false;
                }
                if ("http".equals(scheme) || "https".equals(scheme)) {
                    try {
                        startActivity(new Intent(Intent.ACTION_VIEW, uri));
                    } catch (ActivityNotFoundException ignored) {
                        Toast.makeText(CaregiverDashboardActivity.this, "找不到可開啟連結的應用程式。", Toast.LENGTH_SHORT).show();
                    }
                    return true;
                }
                return true;
            }

            @Override
            public void onPageStarted(WebView view, String url, Bitmap favicon) {
                super.onPageStarted(view, url, favicon);
                layoutError.setVisibility(View.GONE);
                webView.setVisibility(View.VISIBLE);
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                super.onReceivedError(view, request, error);
                if (request != null && request.isForMainFrame()) {
                    showErrorOverlay();
                }
            }
        });

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onProgressChanged(WebView view, int newProgress) {
                if (progressBar == null) {
                    return;
                }
                if (newProgress >= 100) {
                    progressBar.setVisibility(View.GONE);
                } else {
                    progressBar.setVisibility(View.VISIBLE);
                    progressBar.setProgress(newProgress);
                }
            }

            @Override
            public boolean onShowFileChooser(WebView webView,
                                             ValueCallback<Uri[]> filePathCallback,
                                             FileChooserParams fileChooserParams) {
                if (CaregiverDashboardActivity.this.filePathCallback != null) {
                    CaregiverDashboardActivity.this.filePathCallback.onReceiveValue(null);
                }
                CaregiverDashboardActivity.this.filePathCallback = filePathCallback;
                try {
                    Intent chooser = fileChooserParams != null
                            ? fileChooserParams.createIntent()
                            : new Intent(Intent.ACTION_GET_CONTENT).setType("image/*");
                    fileChooserLauncher.launch(chooser);
                    return true;
                } catch (ActivityNotFoundException e) {
                    CaregiverDashboardActivity.this.filePathCallback = null;
                    Toast.makeText(CaregiverDashboardActivity.this, "找不到可用的檔案選取工具。", Toast.LENGTH_SHORT).show();
                    return false;
                }
            }
        });
    }

    private void loadDashboard() {
        layoutError.setVisibility(View.GONE);
        webView.setVisibility(View.VISIBLE);
        webView.loadUrl(dashboardUrl);
    }

    private void reloadDashboard() {
        if (dashboardUrl.isEmpty()) {
            showErrorOverlay();
            return;
        }
        layoutError.setVisibility(View.GONE);
        webView.setVisibility(View.VISIBLE);
        String current = webView.getUrl();
        if (TextUtils.isEmpty(current) || !isSameOriginUrl(baseServerUrl, current)) {
            webView.loadUrl(dashboardUrl);
        } else {
            webView.reload();
        }
    }

    private void showErrorOverlay() {
        if (progressBar != null) {
            progressBar.setVisibility(View.GONE);
        }
        if (webView != null) {
            webView.setVisibility(View.GONE);
        }
        if (layoutError != null) {
            layoutError.setVisibility(View.VISIBLE);
        }
    }

    private class AndroidPrintBridge {
        @JavascriptInterface
        public void printPage(String jobName) {
            runOnUiThread(() -> {
                if (isFinishing() || isDestroyed() || webView == null) {
                    return;
                }
                PrintManager printManager = (PrintManager) getSystemService(Context.PRINT_SERVICE);
                if (printManager == null) {
                    Toast.makeText(CaregiverDashboardActivity.this, "此裝置暫不支援列印或存為文件。", Toast.LENGTH_SHORT).show();
                    return;
                }
                String safeName = TextUtils.isEmpty(jobName) ? "智藥管家-看診用藥總表" : jobName.trim();
                PrintDocumentAdapter adapter = webView.createPrintDocumentAdapter(safeName);
                PrintAttributes attrs = new PrintAttributes.Builder()
                        .setMediaSize(PrintAttributes.MediaSize.ISO_A4)
                        .setColorMode(PrintAttributes.COLOR_MODE_MONOCHROME)
                        .build();
                printManager.print(safeName, adapter, attrs);
            });
        }
    }

    @Override
    protected void onPause() {
        super.onPause();
        try {
            CookieManager.getInstance().flush();
        } catch (Exception ignored) {
        }
    }

    @Override
    protected void onDestroy() {
        if (filePathCallback != null) {
            filePathCallback.onReceiveValue(null);
            filePathCallback = null;
        }
        try {
            CookieManager.getInstance().flush();
        } catch (Exception ignored) {
        }
        if (webView != null) {
            webView.stopLoading();
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }
}
