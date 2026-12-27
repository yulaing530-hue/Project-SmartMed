package com.example.smartmed;

import com.example.smartmed.util.TimingMapper;

import org.junit.Test;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

public class TimingMapperTest {

    @Test
    public void toApiTiming_mapsChineseAndApiCodesBidirectionally() {
        assertEquals("AC", TimingMapper.toApiTiming("飯前"));
        assertEquals("AC", TimingMapper.toApiTiming("AC"));
        assertEquals("AC", TimingMapper.toApiTiming(" ac "));

        assertEquals("PC", TimingMapper.toApiTiming("飯後"));
        assertEquals("PC", TimingMapper.toApiTiming("PC"));
        assertEquals("PC", TimingMapper.toApiTiming(" pc "));

        assertEquals("HS", TimingMapper.toApiTiming("睡前"));
        assertEquals("HS", TimingMapper.toApiTiming("HS"));
        assertEquals("HS", TimingMapper.toApiTiming(" hs "));

        assertEquals("PRN", TimingMapper.toApiTiming("必要時"));
        assertEquals("PRN", TimingMapper.toApiTiming("PRN"));
        assertEquals("PRN", TimingMapper.toApiTiming(" prn "));
        assertEquals("PRN", TimingMapper.toApiTiming("不限"));
    }

    @Test
    public void toApiTiming_defaultsNullBlankAndUnknownToPc() {
        assertEquals("PC", TimingMapper.toApiTiming(null));
        assertEquals("PC", TimingMapper.toApiTiming(""));
        assertEquals("PC", TimingMapper.toApiTiming("   "));
        assertEquals("PC", TimingMapper.toApiTiming("UNKNOWN"));
    }

    @Test
    public void toDisplayTiming_mapsCodesAndHonorsPrnFlag() {
        assertEquals("飯前", TimingMapper.toDisplayTiming("AC", false));
        assertEquals("飯後", TimingMapper.toDisplayTiming("PC", false));
        assertEquals("睡前", TimingMapper.toDisplayTiming("HS", false));
        assertEquals("必要時", TimingMapper.toDisplayTiming("PRN", false));
        assertEquals("必要時", TimingMapper.toDisplayTiming("不限", false));
        assertEquals("飯後", TimingMapper.toDisplayTiming(null, false));
        assertEquals("必要時", TimingMapper.toDisplayTiming("AC", true));
        assertEquals("必要時", TimingMapper.toDisplayTiming("PC", true));
    }

    @Test
    public void isPrn_detectsFlagTimingCompatAndZeroTimesPerDay() {
        assertTrue(TimingMapper.isPrn("PC", true, 3));
        assertTrue(TimingMapper.isPrn("PRN", false, 3));
        assertTrue(TimingMapper.isPrn("prn", false, 1));
        assertTrue(TimingMapper.isPrn("必要時", false, 2));
        assertTrue(TimingMapper.isPrn("不限", false, 2));
        assertTrue(TimingMapper.isPrn("PC", false, 0));
        assertTrue(TimingMapper.isPrn(null, false, 0));
        assertTrue(TimingMapper.isPrn("AC", false, -1));

        assertFalse(TimingMapper.isPrn("AC", false, 1));
        assertFalse(TimingMapper.isPrn("PC", false, 3));
        assertFalse(TimingMapper.isPrn("HS", false, 1));
        assertFalse(TimingMapper.isPrn(null, false, 2));
    }

    @Test
    public void slotKeyToLabelZh_mapsAllSlotsAndFallback() {
        assertEquals("早餐時段", TimingMapper.slotKeyToLabelZh("morning"));
        assertEquals("午餐時段", TimingMapper.slotKeyToLabelZh("noon"));
        assertEquals("晚餐時段", TimingMapper.slotKeyToLabelZh("evening"));
        assertEquals("睡前時段", TimingMapper.slotKeyToLabelZh("bedtime"));
        assertEquals("早餐時段", TimingMapper.slotKeyToLabelZh(" MORNING "));
        assertEquals("用藥時段", TimingMapper.slotKeyToLabelZh(null));
        assertEquals("用藥時段", TimingMapper.slotKeyToLabelZh("other"));

        assertEquals("早餐", TimingMapper.slotKeyToShortLabelZh("morning"));
        assertEquals("午餐", TimingMapper.slotKeyToShortLabelZh("noon"));
        assertEquals("晚餐", TimingMapper.slotKeyToShortLabelZh("evening"));
        assertEquals("睡前", TimingMapper.slotKeyToShortLabelZh("bedtime"));
        assertEquals("用藥", TimingMapper.slotKeyToShortLabelZh(null));
    }

    @Test
    public void slotStatusToZh_mapsAllStatusesInPlainChinese() {
        assertEquals("已完成", TimingMapper.slotStatusToZh("COMPLETED"));
        assertEquals("待確認", TimingMapper.slotStatusToZh("DUE"));
        assertEquals("部分完成", TimingMapper.slotStatusToZh("PARTIAL"));
        assertEquals("未到時間", TimingMapper.slotStatusToZh("UPCOMING"));
        assertEquals("無排藥", TimingMapper.slotStatusToZh("EMPTY"));
        assertEquals("已服藥", TimingMapper.slotStatusToZh("taken"));
        assertEquals("已略過", TimingMapper.slotStatusToZh("skipped"));
        assertEquals("待服藥", TimingMapper.slotStatusToZh("pending"));
        assertEquals("待確認", TimingMapper.slotStatusToZh(null));
        assertEquals("待確認", TimingMapper.slotStatusToZh("UNKNOWN"));
    }

    @Test
    public void formatTimesPerDayZh_handlesPrnAndScheduled() {
        assertEquals("必要時服用", TimingMapper.formatTimesPerDayZh(0, "PC", false));
        assertEquals("必要時服用", TimingMapper.formatTimesPerDayZh(3, "PRN", false));
        assertEquals("必要時服用", TimingMapper.formatTimesPerDayZh(2, "不限", false));
        assertEquals("必要時服用", TimingMapper.formatTimesPerDayZh(2, "AC", true));
        assertEquals("一天 1 次", TimingMapper.formatTimesPerDayZh(1, "HS", false));
        assertEquals("一天 3 次", TimingMapper.formatTimesPerDayZh(3, "PC", false));
    }
}
