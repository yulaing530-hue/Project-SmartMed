package com.example.smartmed.util;

import com.example.smartmed.model.InvolvedMed;
import com.example.smartmed.model.MedItem;
import com.example.smartmed.model.PrescriptionRecord;
import com.example.smartmed.model.SafetyAlert;
import com.example.smartmed.model.SafetyReport;
import com.example.smartmed.model.TodaySchedule;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * 危急與過敏藥警示統一判斷工具（純 Java、零 Android 依賴）。
 * 判斷邏輯對齊家屬 Web 端 PR #5 的 findCriticalAlert：
 * 1. 只比對 severity == CRITICAL。
 * 2. 以 involved_meds 藥名相等命中，或針對 L4_ALLERGY 以共同成分命中（避免同一份過敏警告只列第一種藥而漏標）。
 * 3. 多筆命中時優先回傳 L4_ALLERGY。
 */
public final class CriticalMedAlertHelper {

    public static final class CriticalMedMatch {
        public final String medName;
        public final String displayName;
        public final SafetyAlert alert;
        public final boolean isAllergy;
        public final boolean isTaken;

        public CriticalMedMatch(String medName,
                                String displayName,
                                SafetyAlert alert,
                                boolean isAllergy,
                                boolean isTaken) {
            this.medName = medName != null ? medName : "";
            this.displayName = displayName != null ? displayName : "";
            this.alert = alert;
            this.isAllergy = isAllergy;
            this.isTaken = isTaken;
        }
    }

    public static final class NotificationCopy {
        public final String title;
        public final String body;
        public final boolean hasCritical;
        public final boolean hasAllergy;

        public NotificationCopy(String title, String body, boolean hasCritical, boolean hasAllergy) {
            this.title = title;
            this.body = body;
            this.hasCritical = hasCritical;
            this.hasAllergy = hasAllergy;
        }
    }

    private CriticalMedAlertHelper() {
    }

    private static String norm(String s) {
        return s == null ? "" : s.trim().toLowerCase(Locale.ROOT);
    }

    public static boolean isAllergyAlert(SafetyAlert alert) {
        return alert != null && "L4_ALLERGY".equalsIgnoreCase(alert.layer == null ? "" : alert.layer.trim());
    }

    public static SafetyAlert findCriticalAlert(TodaySchedule.SlotMedItem med, SafetyReport report) {
        if (med == null) {
            return null;
        }
        return findCriticalAlert(med.name, med.ingredients, report);
    }

    public static SafetyAlert findCriticalAlert(MedItem med, SafetyReport report) {
        if (med == null) {
            return null;
        }
        return findCriticalAlert(med.name, med.ingredients, report);
    }

    public static SafetyAlert findCriticalAlert(String rawMedName, List<String> ingredients, SafetyReport report) {
        if (report == null || report.alerts == null || report.alerts.isEmpty()) {
            return null;
        }
        String targetName = norm(rawMedName);
        Set<String> targetIngs = new LinkedHashSet<>();
        if (ingredients != null) {
            for (String ing : ingredients) {
                String n = norm(ing);
                if (!n.isEmpty()) {
                    targetIngs.add(n);
                }
            }
        }

        SafetyAlert firstCritical = null;
        for (SafetyAlert alert : report.alerts) {
            if (alert == null || !"CRITICAL".equalsIgnoreCase(alert.severity == null ? "" : alert.severity.trim())) {
                continue;
            }
            boolean matched = false;
            if (!targetName.isEmpty() && alert.involvedMeds != null) {
                for (InvolvedMed im : alert.involvedMeds) {
                    if (im != null && targetName.equals(norm(im.medName))) {
                        matched = true;
                        break;
                    }
                }
            }
            if (!matched && isAllergyAlert(alert) && !targetIngs.isEmpty() && alert.ingredients != null) {
                for (String ing : alert.ingredients) {
                    String n = norm(ing);
                    if (!n.isEmpty() && targetIngs.contains(n)) {
                        matched = true;
                        break;
                    }
                }
            }
            if (matched) {
                if (isAllergyAlert(alert)) {
                    return alert;
                }
                if (firstCritical == null) {
                    firstCritical = alert;
                }
            }
        }
        return firstCritical;
    }

    public static List<CriticalMedMatch> findSlotCriticalMeds(TodaySchedule.ScheduleSlot slot, SafetyReport report) {
        List<CriticalMedMatch> matches = new ArrayList<>();
        if (slot == null || slot.meds == null || slot.meds.isEmpty() || report == null) {
            return matches;
        }
        for (TodaySchedule.SlotMedItem med : slot.meds) {
            if (med == null) {
                continue;
            }
            SafetyAlert alert = findCriticalAlert(med, report);
            if (alert != null) {
                boolean taken = "TAKEN".equalsIgnoreCase(med.status);
                matches.add(new CriticalMedMatch(
                        med.name,
                        med.getPrimaryDisplayName(),
                        alert,
                        isAllergyAlert(alert),
                        taken
                ));
            }
        }
        return matches;
    }

    public static List<CriticalMedMatch> findUnattendedCriticalMeds(TodaySchedule.ScheduleSlot slot, SafetyReport report) {
        List<CriticalMedMatch> out = new ArrayList<>();
        for (CriticalMedMatch m : findSlotCriticalMeds(slot, report)) {
            if (!m.isTaken) {
                out.add(m);
            }
        }
        return out;
    }

    public static List<CriticalMedMatch> findRecordCriticalMeds(PrescriptionRecord record, SafetyReport report) {
        List<CriticalMedMatch> matches = new ArrayList<>();
        if (record == null || record.meds == null || record.meds.isEmpty() || report == null) {
            return matches;
        }
        for (MedItem med : record.meds) {
            if (med == null) {
                continue;
            }
            SafetyAlert alert = findCriticalAlert(med, report);
            if (alert != null) {
                matches.add(new CriticalMedMatch(
                        med.name,
                        med.getPrimaryDisplayName(),
                        alert,
                        isAllergyAlert(alert),
                        false
                ));
            }
        }
        return matches;
    }

    public static boolean hasAnyAllergy(List<CriticalMedMatch> matches) {
        if (matches == null) {
            return false;
        }
        for (CriticalMedMatch m : matches) {
            if (m != null && m.isAllergy) {
                return true;
            }
        }
        return false;
    }

    public static boolean hasAnyReportCritical(SafetyReport report) {
        if (report == null || report.alerts == null) {
            return false;
        }
        for (SafetyAlert a : report.alerts) {
            if (a != null && "CRITICAL".equalsIgnoreCase(a.severity == null ? "" : a.severity.trim())) {
                return true;
            }
        }
        return false;
    }

    public static String formatMedWarningTag(SafetyAlert alert, boolean isTaken) {
        if (isAllergyAlert(alert)) {
            return isTaken ? "過敏藥已服用，請立即聯絡醫師或藥師" : "過敏藥，先不要吃，先問藥師";
        }
        return isTaken ? "有危急用藥提醒，請聯絡藥師" : "有危急用藥提醒，先問藥師";
    }

    public static String formatSlotBadgeWarning(List<CriticalMedMatch> matches) {
        if (matches == null || matches.isEmpty()) {
            return "";
        }
        return hasAnyAllergy(matches) ? "含過敏藥・先問藥師" : "危急提醒・先問藥師";
    }

    public static List<String> uniqueDisplayNames(List<CriticalMedMatch> matches) {
        Set<String> names = new LinkedHashSet<>();
        if (matches != null) {
            for (CriticalMedMatch m : matches) {
                if (m != null && !m.displayName.trim().isEmpty()) {
                    names.add(m.displayName.trim());
                }
            }
        }
        return new ArrayList<>(names);
    }

    public static NotificationCopy buildNotificationCopy(TodaySchedule.ScheduleSlot slot,
                                                         String slotLabel,
                                                         SafetyReport report) {
        String safeSlotLabel = (slotLabel != null && !slotLabel.trim().isEmpty()) ? slotLabel.trim() : "用藥時段";
        if (slot == null || slot.meds == null || slot.meds.isEmpty()) {
            return new NotificationCopy(
                    "該吃藥囉：" + safeSlotLabel,
                    "本時段共有 " + (slot != null ? slot.totalCount : 0) + " 種藥品，請依藥袋指示服藥。",
                    false,
                    false
            );
        }

        List<CriticalMedMatch> criticalMatches = findSlotCriticalMeds(slot, report);
        if (!criticalMatches.isEmpty()) {
            boolean hasAllergy = hasAnyAllergy(criticalMatches);
            List<String> critNames = uniqueDisplayNames(criticalMatches);
            Set<String> critNameSet = new LinkedHashSet<>(critNames);

            List<String> otherNames = new ArrayList<>();
            for (TodaySchedule.SlotMedItem med : slot.meds) {
                if (med == null) {
                    continue;
                }
                String label = med.getPrimaryDisplayName();
                if (label.isEmpty() || "未命名藥品".equals(label) || critNameSet.contains(label)) {
                    continue;
                }
                if (!otherNames.contains(label)) {
                    otherNames.add(label);
                }
                if (otherNames.size() >= 2) {
                    break;
                }
            }

            String critJoined = String.join("、", critNames);
            String title = hasAllergy
                    ? ("用藥警告（先不要吃，先問藥師）：" + safeSlotLabel)
                    : ("危急用藥提醒（先問藥師）：" + safeSlotLabel);

            StringBuilder body = new StringBuilder();
            if (hasAllergy) {
                body.append("本時段含過敏藥：").append(critJoined).append("，先不要吃，先問藥師！");
            } else {
                body.append("本時段有危急提醒：").append(critJoined).append("，先不要吃，先問藥師！");
            }
            if (!otherNames.isEmpty()) {
                body.append(" 同餐另有：").append(String.join("、", otherNames));
                int listed = critNames.size() + otherNames.size();
                if (slot.totalCount > listed) {
                    body.append(" 等");
                }
                body.append("。");
            }
            return new NotificationCopy(title, body.toString(), true, hasAllergy);
        }

        List<String> names = new ArrayList<>();
        for (TodaySchedule.SlotMedItem med : slot.meds) {
            if (med != null) {
                String label = med.getPrimaryDisplayName();
                if (!label.isEmpty() && !"未命名藥品".equals(label)) {
                    names.add(label);
                }
            }
            if (names.size() >= 3) {
                break;
            }
        }
        String body;
        if (names.isEmpty()) {
            body = "本時段共有 " + slot.totalCount + " 種藥品，請依藥袋指示服藥。";
        } else if (slot.totalCount > names.size()) {
            body = "本時段應服 " + slot.totalCount + " 種藥品：" + String.join("、", names) + " 等，請核對後再服藥。";
        } else {
            body = "本時段應服：" + String.join("、", names) + "，請核對後搭配溫開水服藥。";
        }
        return new NotificationCopy("該吃藥囉：" + safeSlotLabel, body, false, false);
    }

    public static String buildSpeechWarningPrefix(TodaySchedule.ScheduleSlot slot, SafetyReport report) {
        List<CriticalMedMatch> matches = findSlotCriticalMeds(slot, report);
        if (!matches.isEmpty()) {
            String names = String.join("、", uniqueDisplayNames(matches));
            if (hasAnyAllergy(matches)) {
                return "注意！本餐含有過敏藥，" + names + "，先不要吃，先問藥師。";
            }
            return "注意！本餐含有危急用藥提醒，" + names + "，請先問藥師再服用。";
        }
        if (hasAnyReportCritical(report)) {
            return "提醒您，藥箱中有危急用藥警示，請先向藥師確認。";
        }
        return "";
    }

    public static String buildRecordSpeechWarningPrefix(PrescriptionRecord record, SafetyReport report) {
        List<CriticalMedMatch> matches = findRecordCriticalMeds(record, report);
        if (matches.isEmpty()) {
            return "";
        }
        String names = String.join("、", uniqueDisplayNames(matches));
        if (hasAnyAllergy(matches)) {
            return "注意！這張藥單含有過敏藥，" + names + "，先不要吃，先問藥師。";
        }
        return "注意！這張藥單含有危急用藥提醒，" + names + "，請先問藥師再服用。";
    }

    public static String buildMarkTakenConfirmMessage(TodaySchedule.ScheduleSlot slot, SafetyReport report) {
        List<CriticalMedMatch> matches = findUnattendedCriticalMeds(slot, report);
        if (matches.isEmpty()) {
            matches = findSlotCriticalMeds(slot, report);
        }
        String names = String.join("、", uniqueDisplayNames(matches));
        if (hasAnyAllergy(matches)) {
            return "本時段包含疑似過敏藥品：" + names
                    + "。\n\n建議先不要吃，先詢問醫師或藥師。\n若您已確認過且確實要記錄已服藥，請點「我已詢問藥師，仍標記已服藥」。";
        }
        return "本時段包含危急用藥提醒：" + names
                + "。\n\n建議先詢問醫師或藥師後再決定。\n若您已確認過且確實要記錄已服藥，請點「我已詢問藥師，仍標記已服藥」。";
    }
}
