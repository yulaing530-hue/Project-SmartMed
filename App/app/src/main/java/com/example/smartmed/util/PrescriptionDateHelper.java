package com.example.smartmed.util;

import com.example.smartmed.model.MedItem;
import com.example.smartmed.model.PrescriptionRecord;

import java.text.SimpleDateFormat;
import java.util.Calendar;
import java.util.Date;
import java.util.GregorianCalendar;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;

/**
 * 處方日期判斷與「改從今天起算」純 Java 輔助工具（相容 minSdk 24，不使用 java.time）。
 */
public final class PrescriptionDateHelper {

    private static final long MS_PER_DAY = 86400000L;
    private static final TimeZone UTC = TimeZone.getTimeZone("UTC");

    private PrescriptionDateHelper() {
    }

    public static String todayIso() {
        return new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date());
    }

    public static Long parseIsoEpochDay(String raw) {
        if (raw == null) {
            return null;
        }
        String trimmed = raw.trim();
        if (trimmed.length() < 10) {
            return null;
        }
        String datePart = trimmed.substring(0, 10);
        if (datePart.charAt(4) != '-' || datePart.charAt(7) != '-') {
            return null;
        }
        try {
            int year = Integer.parseInt(datePart.substring(0, 4));
            int month = Integer.parseInt(datePart.substring(5, 7));
            int day = Integer.parseInt(datePart.substring(8, 10));
            if (month < 1 || month > 12 || day < 1 || day > 31) {
                return null;
            }
            Calendar cal = new GregorianCalendar(UTC);
            cal.setLenient(false);
            cal.clear();
            cal.set(year, month - 1, day, 0, 0, 0);
            long ms = cal.getTimeInMillis();
            return ms / MS_PER_DAY;
        } catch (IllegalArgumentException e) {
            return null;
        }
    }

    public static String normalizeIsoDate(String raw, String fallback) {
        if (parseIsoEpochDay(raw) != null) {
            return raw.trim().substring(0, 10);
        }
        return fallback != null ? fallback : todayIso();
    }

    public static boolean isPrescriptionExpired(String visitDate, List<MedItem> meds, String todayStr) {
        Long visitDay = parseIsoEpochDay(visitDate);
        Long todayDay = parseIsoEpochDay(todayStr);
        if (visitDay == null || todayDay == null) {
            return false;
        }
        int maxDays = 3;
        if (meds != null && !meds.isEmpty()) {
            maxDays = 1;
            for (MedItem m : meds) {
                if (m != null) {
                    int d = m.days > 0 ? m.days : 3;
                    if (d > maxDays) {
                        maxDays = d;
                    }
                }
            }
        }
        long endDay = visitDay + (maxDays - 1);
        return endDay < todayDay;
    }

    public static boolean isRecordExpired(PrescriptionRecord record, String todayStr) {
        if (record == null) {
            return false;
        }
        Long todayDay = parseIsoEpochDay(todayStr);
        if (todayDay == null) {
            return false;
        }
        String fallbackStart = (record.startDate != null && !record.startDate.trim().isEmpty())
                ? record.startDate
                : record.visitDate;
        if (record.meds == null || record.meds.isEmpty()) {
            Long startDay = parseIsoEpochDay(fallbackStart);
            return startDay != null && (startDay + 2) < todayDay;
        }
        boolean foundAnyDate = false;
        for (MedItem m : record.meds) {
            if (m == null) {
                continue;
            }
            Long endDay = parseIsoEpochDay(m.endDate);
            if (endDay == null) {
                String medStart = (m.startDate != null && !m.startDate.trim().isEmpty())
                        ? m.startDate
                        : fallbackStart;
                Long startDay = parseIsoEpochDay(medStart);
                if (startDay != null) {
                    int days = m.days > 0 ? m.days : 3;
                    endDay = startDay + (days - 1);
                }
            }
            if (endDay != null) {
                foundAnyDate = true;
                if (endDay >= todayDay) {
                    return false;
                }
            }
        }
        return foundAnyDate;
    }

    public static String resolveEffectiveStartDate(
            String visitDate,
            List<MedItem> meds,
            String todayStr,
            boolean startFromTodayIfExpired
    ) {
        String safeToday = parseIsoEpochDay(todayStr) != null ? todayStr.trim().substring(0, 10) : todayIso();
        String normalizedVisit = normalizeIsoDate(visitDate, safeToday);
        if (startFromTodayIfExpired && isPrescriptionExpired(normalizedVisit, meds, safeToday)) {
            return safeToday;
        }
        return normalizedVisit;
    }
}
