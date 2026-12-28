package com.example.smartmed.model;

import com.example.smartmed.util.TimingMapper;
import com.google.gson.annotations.SerializedName;

import java.util.ArrayList;
import java.util.List;

/**
 * 試算安全警示與建立處方箋請求資料。
 */
public class PrescriptionCreateRequest {
    @SerializedName("hospital_name")
    public String hospitalName = "本次藥單";

    @SerializedName("clinic_nhi_id")
    public String clinicNhiId;

    @SerializedName("visit_date")
    public String visitDate;

    @SerializedName("start_date")
    public String startDate;

    @SerializedName("department")
    public String department = "";

    @SerializedName("notice")
    public String notice = "";

    @SerializedName("acknowledge_critical_alerts")
    public boolean acknowledgeCriticalAlerts = false;

    @SerializedName("meds")
    public List<DraftMedInput> meds = new ArrayList<>();

    public static PrescriptionCreateRequest fromMedItems(
            String hospitalName,
            String clinicNhiId,
            String visitDate,
            String startDate,
            String department,
            String notice,
            boolean acknowledgeCriticalAlerts,
            List<MedItem> items
    ) {
        PrescriptionCreateRequest req = new PrescriptionCreateRequest();
        req.hospitalName = hospitalName != null && !hospitalName.trim().isEmpty() ? hospitalName.trim() : "本次藥單";
        req.clinicNhiId = clinicNhiId;
        req.visitDate = visitDate;
        req.startDate = startDate;
        req.department = department != null ? department : "";
        req.notice = notice != null ? notice : "";
        req.acknowledgeCriticalAlerts = acknowledgeCriticalAlerts;
        boolean overrideStartFromToday = req.startDate != null
                && !req.startDate.trim().isEmpty()
                && (req.visitDate == null || !req.startDate.trim().equals(req.visitDate.trim()));
        if (items != null) {
            for (MedItem item : items) {
                if (item != null) {
                    DraftMedInput d = DraftMedInput.fromMedItem(item);
                    if (overrideStartFromToday) {
                        d.startDate = null;
                        d.endDate = null;
                    }
                    req.meds.add(d);
                }
            }
        }
        return req;
    }

    public static class DraftMedInput {
        @SerializedName("name")
        public String name;

        @SerializedName("name_zh")
        public String nameZh = "";

        @SerializedName("purpose_zh")
        public String purposeZh = "";

        @SerializedName("nickname")
        public String nickname = "";

        @SerializedName("nhi_code")
        public String nhiCode;

        @SerializedName("license_no")
        public String licenseNo;

        @SerializedName("visual_hint")
        public String visualHint = "";

        @SerializedName("dose_per_time")
        public double dosePerTime = 1.0;

        @SerializedName("unit")
        public String unit;

        @SerializedName("times_per_day")
        public int timesPerDay = 3;

        @SerializedName("days")
        public int days = 3;

        @SerializedName("total")
        public Double total;

        @SerializedName("timing")
        public String timing = TimingMapper.API_PC;

        @SerializedName("is_prn")
        public boolean isPrn = false;

        @SerializedName("strength_mg")
        public Double strengthMg;

        @SerializedName("start_date")
        public String startDate;

        @SerializedName("end_date")
        public String endDate;

        public static DraftMedInput fromMedItem(MedItem item) {
            DraftMedInput d = new DraftMedInput();
            d.name = item.name != null ? item.name.trim() : "";
            d.nameZh = item.nameZh != null ? item.nameZh.trim() : "";
            d.purposeZh = item.purposeZh != null ? item.purposeZh.trim() : "";
            d.nickname = item.nickname != null ? item.nickname.trim() : "";
            d.nhiCode = item.nhiCode;
            d.licenseNo = item.licenseNo;
            d.visualHint = item.visualHint != null ? item.visualHint : "";
            d.dosePerTime = item.dosePerTime > 0 ? item.dosePerTime : 1.0;
            d.unit = item.unit;
            boolean prn = item.isPrnEffective();
            d.isPrn = prn;
            d.timing = prn ? TimingMapper.API_PRN : TimingMapper.toApiTiming(item.timing);
            d.timesPerDay = prn ? Math.max(0, item.timesPerDay) : Math.max(1, item.timesPerDay);
            d.days = Math.max(1, item.days);
            d.total = item.total > 0 ? item.total : null;
            d.strengthMg = item.strengthMg;
            d.startDate = item.startDate;
            d.endDate = item.endDate;
            return d;
        }
    }
}
