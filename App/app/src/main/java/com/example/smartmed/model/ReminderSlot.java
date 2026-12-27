package com.example.smartmed.model;

/**
 * 每日用藥提醒時段資料模型。
 */
public class ReminderSlot {
    public long id;
    public long prescriptionId;
    public long medId;
    public String slotKey;
    public String status;
    public String medName;
    public String doseText;
    public String timing;
    public String timeHhmm;
    public boolean enabled;
    public boolean verifiedByPillCheck;
}
