package com.example.smartmed;

import com.example.smartmed.model.InvolvedMed;
import com.example.smartmed.model.SafetyAlert;
import com.example.smartmed.model.SafetyReport;
import com.example.smartmed.model.TodaySchedule;
import com.example.smartmed.util.CriticalMedAlertHelper;

import org.junit.Test;

import java.util.Arrays;
import java.util.Collections;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

public class CriticalMedAlertHelperTest {

    private static SafetyReport buildAllergyReport(String alertMedName, String ingredient) {
        SafetyReport report = new SafetyReport();
        SafetyAlert allergy = new SafetyAlert();
        allergy.layer = "L4_ALLERGY";
        allergy.severity = "CRITICAL";
        allergy.titleZh = "盤尼西林過敏警示";
        InvolvedMed im = new InvolvedMed();
        im.medName = alertMedName;
        allergy.involvedMeds = Collections.singletonList(im);
        allergy.ingredients = Collections.singletonList(ingredient);
        report.alerts = Collections.singletonList(allergy);
        report.overallLevel = "CRITICAL";
        return report;
    }

    private static TodaySchedule.SlotMedItem slotMed(String name, String nameZh, String ingredient, String status) {
        TodaySchedule.SlotMedItem m = new TodaySchedule.SlotMedItem();
        m.name = name;
        m.nameZh = nameZh;
        m.ingredients = ingredient != null ? Collections.singletonList(ingredient) : Collections.emptyList();
        m.status = status;
        return m;
    }

    @Test
    public void findCriticalAlert_matchesByIngredientAndPrioritizesAllergy() {
        SafetyReport report = new SafetyReport();
        SafetyAlert ddi = new SafetyAlert();
        ddi.layer = "L2_DDI";
        ddi.severity = "CRITICAL";
        InvolvedMed im1 = new InvolvedMed();
        im1.medName = "AMOXICILLIN 500";
        ddi.involvedMeds = Collections.singletonList(im1);

        SafetyAlert allergy = new SafetyAlert();
        allergy.layer = "L4_ALLERGY";
        allergy.severity = "CRITICAL";
        InvolvedMed im2 = new InvolvedMed();
        im2.medName = "FIRST_BRAND_AMOX";
        allergy.involvedMeds = Collections.singletonList(im2);
        allergy.ingredients = Collections.singletonList("AMOXICILLIN");

        SafetyAlert moderate = new SafetyAlert();
        moderate.layer = "L3_BEERS";
        moderate.severity = "MODERATE";
        InvolvedMed im3 = new InvolvedMed();
        im3.medName = "PRIMALAN";
        moderate.involvedMeds = Collections.singletonList(im3);

        report.alerts = Arrays.asList(ddi, allergy, moderate);

        // Even though AMOXICILLIN 500 hits DDI first, L4_ALLERGY matches by ingredient and must win
        SafetyAlert hit = CriticalMedAlertHelper.findCriticalAlert(
                slotMed("AMOXICILLIN 500", "阿莫西林膠囊", "AMOXICILLIN", "PENDING"),
                report
        );
        assertNotNull(hit);
        assertEquals("L4_ALLERGY", hit.layer);

        // Moderate alert must not trigger critical warning
        assertNull(CriticalMedAlertHelper.findCriticalAlert(
                slotMed("PRIMALAN", "普利敏錠", "MEQUITAZINE", "PENDING"),
                report
        ));
    }

    @Test
    public void buildNotificationCopy_neverOmitsAllergyMedBeyondTopThree() {
        SafetyReport report = buildAllergyReport("OTHER_AMOX", "AMOXICILLIN");
        TodaySchedule.ScheduleSlot slot = new TodaySchedule.ScheduleSlot();
        slot.slotKey = "evening";
        slot.labelZh = "晚餐時段";
        slot.meds = Arrays.asList(
                slotMed("MED1", "降壓藥甲", "AMLODIPINE", "PENDING"),
                slotMed("MED2", "胃藥乙", "FAMOTIDINE", "PENDING"),
                slotMed("MED3", "止痛藥丙", "PARACETAMOL", "PENDING"),
                slotMed("MED4", "抗過敏藥丁", "CETIRIZINE", "PENDING"),
                slotMed("AMOXICILLIN 500", "阿莫西林膠囊", "AMOXICILLIN", "PENDING")
        );
        slot.totalCount = slot.meds.size();

        CriticalMedAlertHelper.NotificationCopy copy =
                CriticalMedAlertHelper.buildNotificationCopy(slot, "晚餐時段", report);
        assertTrue(copy.hasCritical);
        assertTrue(copy.hasAllergy);
        assertFalse(copy.title.contains("該吃藥"));
        assertTrue(copy.title.contains("先不要吃，先問藥師"));
        assertTrue(copy.body.contains("阿莫西林膠囊"));
        assertTrue(copy.body.contains("先不要吃，先問藥師"));
    }

    @Test
    public void speechPrefixAndConfirmDialog_warnFirst() {
        SafetyReport report = buildAllergyReport("AMOXICILLIN 500", "AMOXICILLIN");
        TodaySchedule.ScheduleSlot slot = new TodaySchedule.ScheduleSlot();
        slot.slotKey = "evening";
        slot.labelZh = "晚餐時段";
        slot.meds = Arrays.asList(
                slotMed("MED1", "降壓藥", "AMLODIPINE", "PENDING"),
                slotMed("AMOXICILLIN 500", "阿莫西林膠囊", "AMOXICILLIN", "PENDING")
        );
        slot.totalCount = 2;

        String prefix = CriticalMedAlertHelper.buildSpeechWarningPrefix(slot, report);
        assertTrue(prefix.startsWith("注意！"));
        assertTrue(prefix.contains("阿莫西林膠囊"));
        assertTrue(prefix.contains("先不要吃，先問藥師"));

        String confirmMsg = CriticalMedAlertHelper.buildMarkTakenConfirmMessage(slot, report);
        assertTrue(confirmMsg.contains("阿莫西林膠囊"));
        assertTrue(confirmMsg.contains("先不要吃"));
        assertEquals("過敏藥已服用，請立即聯絡醫師或藥師",
                CriticalMedAlertHelper.formatMedWarningTag(report.alerts.get(0), true));
    }
}
