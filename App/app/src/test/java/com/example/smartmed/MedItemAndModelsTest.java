package com.example.smartmed;

import com.example.smartmed.model.AdherenceSyncItem;
import com.example.smartmed.model.MedItem;
import com.example.smartmed.model.PillVerifyResponse;
import com.example.smartmed.model.PrescriptionCreateRequest;
import com.example.smartmed.model.ProfileDto;
import com.example.smartmed.model.SafetyReport;
import com.example.smartmed.model.TodaySchedule;
import com.google.gson.Gson;

import org.junit.Test;

import java.util.Collections;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNotSame;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;

public class MedItemAndModelsTest {

    private final Gson gson = new Gson();

    @Test
    public void recalculateTotal_recalculatesScheduledMedsAndPreservesPrnTotal() {
        MedItem scheduled = new MedItem();
        scheduled.timing = "PC";
        scheduled.isPrn = false;
        scheduled.dosePerTime = 1.5;
        scheduled.timesPerDay = 3;
        scheduled.days = 7;
        scheduled.total = 0;
        scheduled.recalculateTotal();
        assertEquals(31.5, scheduled.total, 0.001);

        MedItem prnByFlag = new MedItem();
        prnByFlag.timing = "PRN";
        prnByFlag.isPrn = true;
        prnByFlag.dosePerTime = 1.0;
        prnByFlag.timesPerDay = 0;
        prnByFlag.days = 7;
        prnByFlag.total = 12.0;
        prnByFlag.recalculateTotal();
        assertEquals(12.0, prnByFlag.total, 0.001);

        MedItem prnByZeroTimes = new MedItem();
        prnByZeroTimes.timing = "PC";
        prnByZeroTimes.isPrn = false;
        prnByZeroTimes.dosePerTime = 2.0;
        prnByZeroTimes.timesPerDay = 0;
        prnByZeroTimes.days = 5;
        prnByZeroTimes.total = 8.0;
        prnByZeroTimes.recalculateTotal();
        assertEquals(8.0, prnByZeroTimes.total, 0.001);

        MedItem prnWithoutInitialTotal = new MedItem();
        prnWithoutInitialTotal.timing = "必要時";
        prnWithoutInitialTotal.isPrn = false;
        prnWithoutInitialTotal.dosePerTime = 1.0;
        prnWithoutInitialTotal.timesPerDay = 0;
        prnWithoutInitialTotal.days = 5;
        prnWithoutInitialTotal.total = 0.0;
        prnWithoutInitialTotal.recalculateTotal();
        assertEquals(5.0, prnWithoutInitialTotal.total, 0.001);
    }

    @Test
    public void prescriptionCreateRequest_preservesV2MetadataAndPrnTiming() {
        MedItem med = new MedItem();
        med.name = "普拿疼膜衣錠";
        med.nhiCode = "AC12345678";
        med.licenseNo = "衛署藥製字第012345號";
        med.visualHint = "白色圓形刻字500";
        med.dosePerTime = 1.0;
        med.unit = "顆";
        med.timesPerDay = 0;
        med.days = 5;
        med.total = 10.0;
        med.timing = "必要時";
        med.isPrn = true;
        med.strengthMg = 500.0;
        med.startDate = "2026-12-27";
        med.endDate = "2026-12-31";

        PrescriptionCreateRequest req = PrescriptionCreateRequest.fromMedItems(
                "臺大醫院", "0101010101", "2026-12-27", "2026-12-27",
                "家醫科", "飯後備用", false, Collections.singletonList(med)
        );
        assertEquals(1, req.meds.size());
        PrescriptionCreateRequest.DraftMedInput draft = req.meds.get(0);
        assertEquals("AC12345678", draft.nhiCode);
        assertEquals("衛署藥製字第012345號", draft.licenseNo);
        assertEquals("白色圓形刻字500", draft.visualHint);
        assertEquals("PRN", draft.timing);
        assertTrue(draft.isPrn);
        assertEquals(0, draft.timesPerDay);
        assertEquals(Double.valueOf(500.0), draft.strengthMg);
        assertEquals(Double.valueOf(10.0), draft.total);
    }

    @Test
    public void todayScheduleAndSyncItem_mapMedIdToPrescriptionMedId() {
        String json = "{"
                + "\"date\":\"2026-12-27\","
                + "\"current_slot_key\":\"morning\","
                + "\"total_scheduled\":2,"
                + "\"taken_count\":1,"
                + "\"adherence_pct\":50,"
                + "\"slots\":[{"
                + "  \"slot_key\":\"morning\","
                + "  \"label_zh\":\"早餐時段\","
                + "  \"time_hhmm\":\"08:00\","
                + "  \"status\":\"PARTIAL\","
                + "  \"total_count\":2,"
                + "  \"taken_count\":1,"
                + "  \"meds\":[{"
                + "    \"med_id\":9042,"
                + "    \"prescription_id\":301,"
                + "    \"hospital_name\":\"長庚診所\","
                + "    \"name\":\"脈優錠\","
                + "    \"dose_per_time\":1.0,"
                + "    \"unit\":\"顆\","
                + "    \"timing\":\"PC\","
                + "    \"ingredients\":[\"AMLODIPINE\"],"
                + "    \"visual_hint\":\"白色八角形\","
                + "    \"status\":\"PENDING\","
                + "    \"verified_by_pill_check\":false"
                + "  }]"
                + "}],"
                + "\"prn_meds\":[{\"id\":9050,\"name\":\"止痛錠\",\"timing\":\"PRN\",\"is_prn\":true,\"times_per_day\":0,\"days\":3,\"total\":6}]"
                + "}";

        TodaySchedule schedule = gson.fromJson(json, TodaySchedule.class);
        assertNotNull(schedule);
        assertEquals("2026-12-27", schedule.date);
        assertEquals("morning", schedule.currentSlotKey);
        assertEquals(50, schedule.adherencePct);
        TodaySchedule.ScheduleSlot slot = schedule.findSlot("morning");
        assertNotNull(slot);
        assertEquals(1, slot.meds.size());
        TodaySchedule.SlotMedItem slotMed = slot.meds.get(0);
        assertEquals(9042L, slotMed.medId);
        assertEquals("脈優錠", slotMed.name);

        AdherenceSyncItem syncItem = AdherenceSyncItem.fromSlotMed(
                slotMed, schedule.date, slot.slotKey, "TAKEN", true, "2026-12-27T08:05:00+08:00"
        );
        String syncJson = gson.toJson(syncItem);
        assertTrue(syncJson.contains("\"prescription_med_id\":9042"));
        assertTrue(syncJson.contains("\"verified_by_pill_check\":true"));
        assertEquals(1, schedule.prnMeds.size());
        assertTrue(schedule.prnMeds.get(0).isPrnEffective());
    }

    @Test
    public void pillVerifyResponse_parsesAllSixVerdictsAndNestedFields() {
        String[] verdicts = {
                "MATCH",
                "COUNT_MISMATCH",
                "LOOKALIKE_FLIP_TO_VERIFY",
                "LOOKALIKE_CONFIRM_IMPRINT",
                "LOW_CONFIDENCE_RETRY",
                "NO_ACTIVE_SLOT"
        };
        for (String v : verdicts) {
            String json = "{\"verdict\":\"" + v + "\",\"slot_key\":\"morning\"}";
            PillVerifyResponse parsed = gson.fromJson(json, PillVerifyResponse.class);
            assertEquals(v, parsed.verdict);
        }

        String fullJson = "{"
                + "\"verdict\":\"LOOKALIKE_FLIP_TO_VERIFY\","
                + "\"slot_key\":\"morning\","
                + "\"expected_count\":3,"
                + "\"expected_whole_count\":2,"
                + "\"expected_half_count\":1,"
                + "\"detected_count\":2,"
                + "\"detected_whole_count\":1,"
                + "\"detected_half_count\":1,"
                + "\"has_split_tablet\":true,"
                + "\"summary_zh\":\"尚少 1 顆，有 1 顆請翻面再拍一次\","
                + "\"tts_script\":\"請翻面再拍一次\","
                + "\"annotated_preview_base64\":\"data:image/jpeg;base64,SGVsbG8=\","
                + "\"detected_pills\":[{"
                + "  \"index\":1,"
                + "  \"crop_base64\":\"data:image/jpeg;base64,SGVsbG8=\","
                + "  \"matched_label\":\"降血壓錠\","
                + "  \"in_current_slot\":true,"
                + "  \"is_half_candidate\":true,"
                + "  \"measured_mm\":7.45,"
                + "  \"imprint_detected\":\"PF 10\","
                + "  \"conformal_level\":\"YELLOW\","
                + "  \"flip_to_verify\":true"
                + "}],"
                + "\"missing_pills\":[{"
                + "  \"med_id\":101,"
                + "  \"name\":\"保護胃錠\","
                + "  \"missing_count\":1,"
                + "  \"missing_whole\":1,"
                + "  \"missing_half\":0,"
                + "  \"color_zh\":\"白色\","
                + "  \"shape_zh\":\"橢圓形\","
                + "  \"imprint\":\"G20\""
                + "}],"
                + "\"lasa_pairs\":[{"
                + "  \"med_a\":\"A藥\","
                + "  \"med_b\":\"B藥\","
                + "  \"shared_desc\":\"白色圓形\","
                + "  \"distance\":0.12,"
                + "  \"warning_zh\":\"兩藥外觀相似請確認刻字\""
                + "}]"
                + "}";

        PillVerifyResponse res = gson.fromJson(fullJson, PillVerifyResponse.class);
        assertEquals("LOOKALIKE_FLIP_TO_VERIFY", res.verdict);
        assertTrue(res.hasSplitTablet);
        assertEquals(2, res.expectedWholeCount);
        assertEquals(1, res.expectedHalfCount);
        assertEquals(1, res.detectedPills.size());
        assertTrue(res.detectedPills.get(0).flipToVerify);
        assertEquals(Double.valueOf(7.45), res.detectedPills.get(0).measuredMm);
        assertEquals("PF 10", res.detectedPills.get(0).imprintDetected);
        assertEquals(1, res.missingPills.size());
        assertEquals("保護胃錠", res.missingPills.get(0).name);
        assertEquals(1, res.lasaPairs.size());
        assertEquals("兩藥外觀相似請確認刻字", res.lasaPairs.get(0).warningZh);
    }

    @Test
    public void safetyReportAndProfileDto_roundTripCorrectly() {
        String safetyJson = "{"
                + "\"overall_level\":\"HIGH\","
                + "\"counts\":{\"critical\":0,\"high\":1,\"moderate\":1},"
                + "\"total_acb_score\":3,"
                + "\"has_fall_risk\":true,"
                + "\"elder_mode_active\":true,"
                + "\"alerts\":[{"
                + "  \"id\":\"a1\","
                + "  \"layer\":\"L3_ACB\","
                + "  \"severity\":\"HIGH\","
                + "  \"title_zh\":\"嗜睡與跌倒風險\","
                + "  \"detail_zh\":\"合計抗膽鹼負荷偏高\","
                + "  \"action_zh\":\"起身請放慢動作\","
                + "  \"pharmacist_script_zh\":\"請問藥師是否可調整\","
                + "  \"fall_risk\":true,"
                + "  \"anticholinergic\":true,"
                + "  \"involved_meds\":[{\"prescription_id\":10,\"hospital_name\":\"仁愛診所\",\"med_name\":\"抗敏錠\",\"visit_date\":\"2026-12-27\",\"is_draft\":false}],"
                + "  \"ingredients\":[\"CHLORPHENIRAMINE\"]"
                + "}],"
                + "\"split_pack_notes\":[{\"ingredient\":\"METFORMIN\",\"meds\":[\"早包\",\"晚包\"],\"note_zh\":\"已分散於不同藥包\"}],"
                + "\"tts_summary_zh\":\"請留意頭暈跌倒風險\","
                + "\"disclaimer_zh\":\"僅供用藥輔助提醒\""
                + "}";

        SafetyReport report = gson.fromJson(safetyJson, SafetyReport.class);
        assertEquals("HIGH", report.overallLevel);
        assertEquals(3, report.totalAcbScore);
        assertTrue(report.hasFallRisk);
        assertEquals(1, report.counts.high);
        assertEquals(1, report.alerts.size());
        assertEquals("仁愛診所", report.alerts.get(0).involvedMeds.get(0).hospitalName);
        assertEquals(1, report.splitPackNotes.size());

        ProfileDto profile = new ProfileDto();
        profile.deviceId = "dev-1";
        profile.elderName = "陳阿公";
        profile.age = null;
        profile.gender = "男";
        profile.allergies.add("PENICILLIN");
        profile.caregiverName = "陳小姐";
        profile.caregiverPhone = "0912345678";
        profile.pharmacistPhone = "0223456789";

        String profileJson = gson.toJson(profile);
        ProfileDto restored = gson.fromJson(profileJson, ProfileDto.class);
        assertEquals("陳阿公", restored.elderName);
        assertNull(restored.age);
        assertFalse(restored.allergies.isEmpty());
        assertEquals("0223456789", restored.pharmacistPhone);
    }

    @Test
    public void todaySchedule_resetForDate_resetsCrossDayProgressAndPreservesSameDay() {
        assertNull(TodaySchedule.resetForDate(null, "2026-12-27"));

        String yesterdayJson = "{"
                + "\"date\":\"2026-12-26\","
                + "\"current_slot_key\":\"bedtime\","
                + "\"total_scheduled\":2,"
                + "\"taken_count\":2,"
                + "\"adherence_pct\":100,"
                + "\"slots\":["
                + "  {\"slot_key\":\"morning\",\"label_zh\":\"早餐時段\",\"time_hhmm\":\"08:00\",\"status\":\"EMPTY\",\"total_count\":0,\"taken_count\":0,\"meds\":[]},"
                + "  {\"slot_key\":\"noon\",\"label_zh\":\"午餐時段\",\"time_hhmm\":\"12:30\",\"status\":\"COMPLETED\",\"total_count\":1,\"taken_count\":1,\"meds\":[{\"med_id\":501,\"name\":\"降血糖錠\",\"status\":\"TAKEN\",\"verified_by_pill_check\":true,\"recorded_at\":\"2026-12-26T12:35:00+08:00\"}]},"
                + "  {\"slot_key\":\"bedtime\",\"label_zh\":\"睡前時段\",\"time_hhmm\":\"21:30\",\"status\":\"COMPLETED\",\"total_count\":1,\"taken_count\":1,\"meds\":[{\"med_id\":502,\"name\":\"助眠錠\",\"status\":\"TAKEN\",\"verified_by_pill_check\":false,\"recorded_at\":\"2026-12-26T21:32:00+08:00\"}]}"
                + "],"
                + "\"prn_meds\":[{\"id\":601,\"name\":\"備用止痛藥\",\"timing\":\"PRN\",\"is_prn\":true,\"times_per_day\":0,\"days\":3,\"total\":3}]"
                + "}";
        TodaySchedule yesterday = gson.fromJson(yesterdayJson, TodaySchedule.class);

        assertNull(TodaySchedule.resetForDate(yesterday, null));
        assertNull(TodaySchedule.resetForDate(yesterday, "   "));

        TodaySchedule sameDay = TodaySchedule.resetForDate(yesterday, "2026-12-26");
        assertSame(yesterday, sameDay);
        assertEquals(2, sameDay.takenCount);
        assertEquals(100, sameDay.adherencePct);

        TodaySchedule reset = TodaySchedule.resetForDate(yesterday, "2026-12-27");
        assertNotNull(reset);
        assertNotSame(yesterday, reset);
        assertEquals("2026-12-27", reset.date);
        assertEquals(2, reset.totalScheduled);
        assertEquals(0, reset.takenCount);
        assertEquals(0, reset.adherencePct);
        assertEquals("noon", reset.currentSlotKey);
        assertEquals(1, reset.prnMeds.size());

        TodaySchedule.ScheduleSlot morning = reset.findSlot("morning");
        TodaySchedule.ScheduleSlot noon = reset.findSlot("noon");
        TodaySchedule.ScheduleSlot bedtime = reset.findSlot("bedtime");
        assertNotNull(morning);
        assertNotNull(noon);
        assertNotNull(bedtime);

        assertEquals("EMPTY", morning.status);
        assertEquals(0, morning.takenCount);
        assertEquals(0, morning.totalCount);

        assertEquals("DUE", noon.status);
        assertEquals(0, noon.takenCount);
        assertEquals(1, noon.totalCount);
        assertEquals("PENDING", noon.meds.get(0).status);
        assertFalse(noon.meds.get(0).verifiedByPillCheck);
        assertNull(noon.meds.get(0).recordedAt);
        assertEquals(501L, noon.meds.get(0).medId);

        assertEquals("DUE", bedtime.status);
        assertEquals(0, bedtime.takenCount);
        assertEquals(1, bedtime.totalCount);
        assertEquals("PENDING", bedtime.meds.get(0).status);
        assertFalse(bedtime.meds.get(0).verifiedByPillCheck);
        assertNull(bedtime.meds.get(0).recordedAt);

        // 確認原始快取物件未被異動
        assertEquals("2026-12-26", yesterday.date);
        assertEquals(2, yesterday.takenCount);
        assertEquals("TAKEN", yesterday.findSlot("noon").meds.get(0).status);
    }
}
