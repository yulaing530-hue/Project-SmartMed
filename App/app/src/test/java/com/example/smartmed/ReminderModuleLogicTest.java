package com.example.smartmed;

import com.example.smartmed.model.MedItem;
import com.example.smartmed.model.ReminderSlot;
import com.example.smartmed.reminder.ReminderModule;

import org.junit.Test;

import java.util.Arrays;
import java.util.Calendar;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

public class ReminderModuleLogicTest {

    @Test
    public void computeNextTriggerMillis_keepsTodayWhenInFutureAndNotCompleted() {
        long now = buildLocalMillis(2026, Calendar.DECEMBER, 27, 7, 30, 0);
        long expected = buildLocalMillis(2026, Calendar.DECEMBER, 27, 8, 0, 0);

        long actual = ReminderModule.computeNextTriggerMillis("08:00", false, now);
        assertEquals(expected, actual);
    }

    @Test
    public void computeNextTriggerMillis_advancesOneDayWhenPastOrEqualOrCompleted() {
        long now = buildLocalMillis(2026, Calendar.DECEMBER, 27, 10, 0, 0);
        long expectedTomorrowMorning = buildLocalMillis(2026, Calendar.DECEMBER, 28, 8, 0, 0);
        long expectedTomorrowNoon = buildLocalMillis(2026, Calendar.DECEMBER, 28, 12, 30, 0);

        assertEquals(expectedTomorrowMorning, ReminderModule.computeNextTriggerMillis("08:00", false, now));
        assertEquals(
                buildLocalMillis(2026, Calendar.DECEMBER, 28, 10, 0, 0),
                ReminderModule.computeNextTriggerMillis("10:00", false, now)
        );
        assertEquals(expectedTomorrowNoon, ReminderModule.computeNextTriggerMillis("12:30", true, now));
    }

    @Test
    public void computeNextTriggerMillis_handlesMalformedTimeGracefully() {
        long now = buildLocalMillis(2026, Calendar.DECEMBER, 27, 7, 0, 0);
        long expectedDefault = buildLocalMillis(2026, Calendar.DECEMBER, 27, 8, 0, 0);
        assertEquals(expectedDefault, ReminderModule.computeNextTriggerMillis("invalid", false, now));
        assertEquals(expectedDefault, ReminderModule.computeNextTriggerMillis(null, false, now));
    }

    @Test
    public void suggestTimes_handlesPrnZeroTimesAndScheduledFrequencies() {
        assertTrue(ReminderModule.suggestTimes(0, "PC").isEmpty());
        assertTrue(ReminderModule.suggestTimes(3, "PRN").isEmpty());
        assertTrue(ReminderModule.suggestTimes(2, "必要時").isEmpty());
        assertTrue(ReminderModule.suggestTimes(2, "不限").isEmpty());

        assertEquals(Collections.singletonList("21:30"), ReminderModule.suggestTimes(1, "HS"));
        assertEquals(Collections.singletonList("07:30"), ReminderModule.suggestTimes(1, "飯前"));
        assertEquals(Collections.singletonList("08:00"), ReminderModule.suggestTimes(1, "PC"));
        assertEquals(Arrays.asList("07:30", "17:30"), ReminderModule.suggestTimes(2, "AC"));
        assertEquals(Arrays.asList("08:00", "12:30", "18:00"), ReminderModule.suggestTimes(3, "PC"));
        assertEquals(Arrays.asList("08:00", "12:00", "17:00", "21:00"), ReminderModule.suggestTimes(4, "PC"));
    }

    @Test
    public void buildSlots_skipsPrnAndZeroTimesWithoutCrashing() {
        MedItem prnFlagMed = new MedItem();
        prnFlagMed.name = "退燒藥";
        prnFlagMed.timing = "PRN";
        prnFlagMed.isPrn = true;
        prnFlagMed.timesPerDay = 0;
        prnFlagMed.dosePerTime = 1.0;
        prnFlagMed.unit = "顆";

        MedItem zeroTimesMed = new MedItem();
        zeroTimesMed.name = "止痛備用藥";
        zeroTimesMed.timing = "PC";
        zeroTimesMed.isPrn = false;
        zeroTimesMed.timesPerDay = 0;
        zeroTimesMed.dosePerTime = 1.0;
        zeroTimesMed.unit = "顆";

        MedItem scheduledMed = new MedItem();
        scheduledMed.id = 77L;
        scheduledMed.prescriptionId = 12L;
        scheduledMed.name = "血壓藥";
        scheduledMed.timing = "AC";
        scheduledMed.isPrn = false;
        scheduledMed.timesPerDay = 2;
        scheduledMed.dosePerTime = 1.0;
        scheduledMed.unit = "顆";

        assertTrue(ReminderModule.buildSlots(null).isEmpty());
        assertTrue(ReminderModule.buildSlots(Arrays.asList(prnFlagMed, zeroTimesMed)).isEmpty());

        List<ReminderSlot> slots = ReminderModule.buildSlots(Arrays.asList(prnFlagMed, zeroTimesMed, scheduledMed));
        assertEquals(2, slots.size());
        assertEquals("07:30", slots.get(0).timeHhmm);
        assertEquals("17:30", slots.get(1).timeHhmm);
        assertEquals("飯前", slots.get(0).timing);
        assertEquals("血壓藥", slots.get(0).medName);
        assertEquals(77L, slots.get(0).medId);
    }

    private static long buildLocalMillis(int year, int month, int day, int hour, int minute, int second) {
        Calendar cal = Calendar.getInstance();
        cal.set(Calendar.YEAR, year);
        cal.set(Calendar.MONTH, month);
        cal.set(Calendar.DAY_OF_MONTH, day);
        cal.set(Calendar.HOUR_OF_DAY, hour);
        cal.set(Calendar.MINUTE, minute);
        cal.set(Calendar.SECOND, second);
        cal.set(Calendar.MILLISECOND, 0);
        return cal.getTimeInMillis();
    }
}
