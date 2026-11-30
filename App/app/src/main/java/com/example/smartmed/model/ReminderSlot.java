package com.example.smartmed.model;

/**
 * 預留給組員 D（用藥提醒邏輯與通知排程）的提醒時段資料模型。
 */
public class ReminderSlot {
    public long id;
    public long prescriptionId;
    public String medName;
    public String doseText;
    public String timing;
    public String timeHhmm;
    public boolean enabled;
}
