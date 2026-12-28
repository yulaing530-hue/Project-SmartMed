package com.example.smartmed;

import com.example.smartmed.model.MedItem;
import com.example.smartmed.model.PrescriptionCreateRequest;
import com.example.smartmed.model.TodaySchedule;
import com.example.smartmed.widget.SmartMedWidgetFormatter;

import org.junit.Test;

import java.util.Collections;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

public class MedDisplayNameTest {

    @Test
    public void primaryDisplayNameFollowsPriorityOrder() {
        MedItem m = new MedItem();
        assertEquals("未命名藥品", m.getPrimaryDisplayName());

        m.name = "BOKEY 100MG";
        assertEquals("BOKEY 100MG", m.getPrimaryDisplayName());
        assertFalse(m.hasDistinctOriginalName());

        m.nameZh = "伯基腸溶微粒膠囊";
        assertEquals("伯基腸溶微粒膠囊", m.getPrimaryDisplayName());
        assertTrue(m.hasDistinctOriginalName());

        m.displayName = "伯基膠囊";
        assertEquals("伯基膠囊", m.getPrimaryDisplayName());

        m.nickname = "心臟那顆";
        assertEquals("心臟那顆", m.getPrimaryDisplayName());
        assertTrue(m.hasDistinctOriginalName());

        m.purposeZh = "預防血栓・護心";
        assertEquals("預防血栓・護心", m.getPurposeTag());
    }

    @Test
    public void todayScheduleResetAndWidgetPreserveChineseNameAndNickname() {
        TodaySchedule src = new TodaySchedule();
        src.date = "2026-12-27";
        TodaySchedule.ScheduleSlot slot = new TodaySchedule.ScheduleSlot();
        slot.slotKey = "morning";
        slot.labelZh = "早餐";
        slot.timeHhmm = "08:00";
        slot.status = "DUE";
        TodaySchedule.SlotMedItem med = new TodaySchedule.SlotMedItem();
        med.medId = 10L;
        med.name = "NORVASC TABLETS 5MG";
        med.nameZh = "脈優錠";
        med.purposeZh = "降血壓・護心";
        med.nickname = "早上血壓藥";
        med.displayName = "早上血壓藥";
        med.status = "PENDING";
        slot.meds = Collections.singletonList(med);
        slot.totalCount = 1;
        src.slots = Collections.singletonList(slot);
        src.totalScheduled = 1;

        TodaySchedule reset = TodaySchedule.resetForDate(src, "2026-12-28");
        TodaySchedule.SlotMedItem copied = reset.slots.get(0).meds.get(0);
        assertEquals("脈優錠", copied.nameZh);
        assertEquals("降血壓・護心", copied.purposeZh);
        assertEquals("早上血壓藥", copied.nickname);
        assertEquals("早上血壓藥", copied.getPrimaryDisplayName());

        SmartMedWidgetFormatter.WidgetState ws = SmartMedWidgetFormatter.format("王阿公", reset, "2026-12-28");
        assertTrue(ws.nextSlotDetail.contains("早上血壓藥"));
        assertFalse(ws.nextSlotDetail.contains("NORVASC"));
    }

    @Test
    public void createRequestForwardsNicknameAndChineseFields() {
        MedItem m = new MedItem();
        m.name = "VOREN 25 MG";
        m.nameZh = "非炎腸溶錠";
        m.purposeZh = "消炎止痛";
        m.nickname = "止痛那顆";
        m.days = 3;
        m.timesPerDay = 3;
        m.dosePerTime = 1.0;

        PrescriptionCreateRequest req = PrescriptionCreateRequest.fromMedItems(
                "診所", null, "2026-12-28", "2026-12-28", "", "", false, Collections.singletonList(m)
        );
        assertEquals("止痛那顆", req.meds.get(0).nickname);
        assertEquals("非炎腸溶錠", req.meds.get(0).nameZh);
        assertEquals("消炎止痛", req.meds.get(0).purposeZh);
    }
}
