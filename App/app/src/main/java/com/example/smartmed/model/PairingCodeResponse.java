package com.example.smartmed.model;

import com.google.gson.annotations.SerializedName;

/**
 * 家人六位數配對碼回應資料。
 */
public class PairingCodeResponse {
    @SerializedName("pairing_code")
    public String pairingCode;

    @SerializedName("expires_at")
    public String expiresAt;

    @SerializedName("dashboard_path")
    public String dashboardPath;

    @SerializedName("pair_url")
    public String pairUrl;

    @SerializedName("qr_png_base64")
    public String qrPngBase64;
}
