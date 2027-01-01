package com.example.smartmed;

import com.example.smartmed.model.InvolvedMed;
import com.example.smartmed.model.MultiPacketEnrollResponse;
import com.example.smartmed.model.PairingCodeResponse;
import com.example.smartmed.model.SafetyAlert;
import com.example.smartmed.model.SafetyReport;
import com.example.smartmed.model.TodaySchedule;
import com.example.smartmed.widget.SmartMedWidgetFormatter;
import com.google.gson.Gson;

import org.junit.Test;

import java.util.Arrays;
import java.util.Collections;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

public class SmartMedWidgetAndModelsTest {

    private final Gson gson = new Gson();

    @Test
    public void widgetFormatter_handlesNullScheduleGracefully() {
        SmartMedWidgetFormatter.WidgetState st = SmartMedWidgetFormatter.format("", null, "2026-12-27");
        assertEquals("智藥管家｜今日用藥", st.headerText);
        assertEquals("尚未建立今日用藥", st.progressText);
        assertEquals("morning", st.nextSlotKey);
        assertFalse(st.allDone);
        assertFalse(st.hasSchedule);
        assertEquals("開啟智藥管家", st.actionText);
    }

    @Test
    public void widgetFormatter_picksNextIncompleteSlotAndResetsStaleDate() {
        TodaySchedule sched = new TodaySchedule();
        sched.date = "2026-12-26";

        TodaySchedule.ScheduleSlot morning = new TodaySchedule.ScheduleSlot();
        morning.slotKey = "morning";
        morning.labelZh = "早餐時段";
        morning.timeHhmm = "08:00";
        morning.status = "COMPLETED";
        morning.totalCount = 2;
        morning.takenCount = 2;
        TodaySchedule.SlotMedItem m1 = new TodaySchedule.SlotMedItem();
        m1.name = "血壓藥";
        TodaySchedule.SlotMedItem m2 = new TodaySchedule.SlotMedItem();
        m2.name = "胃藥";
        morning.meds = Arrays.asList(m1, m2);

        TodaySchedule.ScheduleSlot noon = new TodaySchedule.ScheduleSlot();
        noon.slotKey = "noon";
        noon.labelZh = "午餐時段";
        noon.timeHhmm = "12:30";
        noon.status = "DUE";
        noon.totalCount = 1;
        noon.takenCount = 0;
        TodaySchedule.SlotMedItem m3 = new TodaySchedule.SlotMedItem();
        m3.name = "消炎止痛藥";
        noon.meds = Collections.singletonList(m3);

        sched.slots = Arrays.asList(morning, noon);

        // Same day -> morning done, next is noon
        SmartMedWidgetFormatter.WidgetState sameDay = SmartMedWidgetFormatter.format("王阿公", sched, "2026-12-26");
        assertEquals("王阿公・今日用藥", sameDay.headerText);
        assertEquals("今日進度 1 / 2 時段", sameDay.progressText);
        assertEquals("下一餐：午餐時段 12:30", sameDay.nextSlotTitle);
        assertTrue(sameDay.nextSlotDetail.contains("消炎止痛藥"));
        assertEquals("noon", sameDay.nextSlotKey);
        assertFalse(sameDay.allDone);
        assertTrue(sameDay.hasSchedule);
        assertEquals("拍藥丸核對", sameDay.actionText);

        // Next day (stale cache) -> morning resets to uncompleted
        SmartMedWidgetFormatter.WidgetState nextDay = SmartMedWidgetFormatter.format("王阿公", sched, "2026-12-27");
        assertEquals("今日進度 0 / 2 時段", nextDay.progressText);
        assertEquals("morning", nextDay.nextSlotKey);
        assertTrue(nextDay.nextSlotDetail.contains("血壓藥"));

        // All completed
        noon.status = "COMPLETED";
        noon.takenCount = 1;
        SmartMedWidgetFormatter.WidgetState done = SmartMedWidgetFormatter.format("王阿公", sched, "2026-12-26");
        assertTrue(done.allDone);
        assertTrue(done.hasSchedule);
        assertEquals("查看今日用藥", done.actionText);
        assertEquals("今日已完成 2 / 2 時段", done.progressText);
    }

    @Test
    public void pairingCodeAndMultiPacketResponses_deserializeCleanly() {
        String pairJson = "{"
                + "\"pairing_code\":\"482915\","
                + "\"expires_at\":\"2026-12-27T12:15:00+08:00\","
                + "\"dashboard_path\":\"/dashboard/\","
                + "\"pair_url\":\"https://care.smartmed.tw/dashboard/?pair=482915\","
                + "\"qr_png_base64\":\"data:image/png;base64,iVBORw0KGgo=\""
                + "}";
        PairingCodeResponse pr = gson.fromJson(pairJson, PairingCodeResponse.class);
        assertNotNull(pr);
        assertEquals("482915", pr.pairingCode);
        assertEquals("https://care.smartmed.tw/dashboard/?pair=482915", pr.pairUrl);
        assertTrue(pr.qrPngBase64.startsWith("data:image/png;base64,"));

        String mpJson = "{"
                + "\"summary_zh\":\"已分析 2 包藥袋，成功自動配對 2 種藥品外觀。\","
                + "\"saved_count\":2,"
                + "\"assignments\":[{"
                + "  \"cluster_id\":1,"
                + "  \"med_id\":10,"
                + "  \"med_name\":\"VOREN 25MG\","
                + "  \"confidence_level\":\"HIGH\","
                + "  \"fingerprint\":{\"color_zh\":\"黃色\",\"shape_zh\":\"圓形\",\"measured_mm\":7.8}"
                + "}],"
                + "\"unmatched_clusters\":[]"
                + "}";
        MultiPacketEnrollResponse mpr = gson.fromJson(mpJson, MultiPacketEnrollResponse.class);
        assertNotNull(mpr);
        assertEquals(2, mpr.savedCount);
        assertEquals(1, mpr.assignments.size());
        assertEquals("VOREN 25MG", mpr.assignments.get(0).medName);
        assertEquals("黃色", mpr.assignments.get(0).fingerprint.colorZh);
        assertEquals(Double.valueOf(7.8), mpr.assignments.get(0).fingerprint.measuredMm);
    }

    @Test
    public void widgetFormatter_flagsCriticalAllergyEvenWhenBeyondTopThree() {
        TodaySchedule sched = new TodaySchedule();
        sched.date = "2026-12-27";
        TodaySchedule.ScheduleSlot evening = new TodaySchedule.ScheduleSlot();
        evening.slotKey = "evening";
        evening.labelZh = "晚餐時段";
        evening.timeHhmm = "18:00";
        evening.status = "DUE";
        TodaySchedule.SlotMedItem m1 = new TodaySchedule.SlotMedItem();
        m1.name = "A";
        TodaySchedule.SlotMedItem m2 = new TodaySchedule.SlotMedItem();
        m2.name = "B";
        TodaySchedule.SlotMedItem m3 = new TodaySchedule.SlotMedItem();
        m3.name = "C";
        TodaySchedule.SlotMedItem amox = new TodaySchedule.SlotMedItem();
        amox.name = "AMOXICILLIN 500";
        amox.nameZh = "阿莫西林膠囊";
        amox.ingredients = Collections.singletonList("AMOXICILLIN");
        evening.meds = Arrays.asList(m1, m2, m3, amox);
        evening.totalCount = 4;
        sched.slots = Collections.singletonList(evening);

        SafetyReport report = new SafetyReport();
        SafetyAlert alert = new SafetyAlert();
        alert.layer = "L4_ALLERGY";
        alert.severity = "CRITICAL";
        InvolvedMed im = new InvolvedMed();
        im.medName = "AMOXICILLIN_OTHER";
        alert.involvedMeds = Collections.singletonList(im);
        alert.ingredients = Collections.singletonList("AMOXICILLIN");
        report.alerts = Collections.singletonList(alert);

        SmartMedWidgetFormatter.WidgetState st =
                SmartMedWidgetFormatter.format("王阿公", sched, report, "2026-12-27");
        assertTrue(st.hasCriticalAlert);
        assertTrue(st.nextSlotTitle.contains("先不要吃"));
        assertTrue(st.nextSlotDetail.contains("阿莫西林膠囊"));
        assertEquals("先問藥師／查看警示", st.actionText);
    }
}
