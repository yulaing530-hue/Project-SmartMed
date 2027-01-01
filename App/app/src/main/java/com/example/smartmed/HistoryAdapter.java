package com.example.smartmed;

import android.text.TextUtils;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.recyclerview.widget.RecyclerView;

import com.example.smartmed.model.MedItem;
import com.example.smartmed.model.PrescriptionRecord;
import com.example.smartmed.model.ReminderSlot;
import com.example.smartmed.model.SafetyAlert;
import com.example.smartmed.model.SafetyReport;
import com.example.smartmed.model.TodaySchedule;
import com.example.smartmed.util.CriticalMedAlertHelper;
import com.example.smartmed.util.DisplayTextSanitizer;
import com.example.smartmed.util.PrescriptionDateHelper;
import com.example.smartmed.util.TimingMapper;

import java.util.ArrayList;
import java.util.List;

/**
 * 支援「我的藥箱」與「今日用藥提醒」兩種模式的高齡友善卡片轉接器。
 */
public class HistoryAdapter extends RecyclerView.Adapter<HistoryAdapter.HistoryViewHolder> {

    public interface OnActionListener {
        void onSpeak(String text);
        void onArchiveRecord(PrescriptionRecord record);
        void onReactivateRecord(PrescriptionRecord record);
        void onEditNickname(PrescriptionRecord record);
    }

    private static final int MODE_RECORDS = 0;
    private static final int MODE_TODAY_SLOTS = 1;
    private static final int MODE_FALLBACK_REMINDERS = 2;

    private int mode = MODE_RECORDS;
    private long deletingRecordId = -1L;
    private long reactivatingRecordId = -1L;
    private final List<PrescriptionRecord> records = new ArrayList<>();
    private final List<TodaySchedule.ScheduleSlot> todaySlots = new ArrayList<>();
    private final List<ReminderSlot> fallbackSlots = new ArrayList<>();
    private final OnActionListener actionListener;
    private SafetyReport safetyReport;

    public HistoryAdapter(OnActionListener actionListener) {
        this.actionListener = actionListener;
    }

    public void setSafetyReport(SafetyReport safetyReport) {
        this.safetyReport = safetyReport;
        notifyDataSetChanged();
    }

    public void setDeletingRecordId(long recordId) {
        this.deletingRecordId = recordId;
        notifyDataSetChanged();
    }

    public void setReactivatingRecordId(long recordId) {
        this.reactivatingRecordId = recordId;
        notifyDataSetChanged();
    }

    public void showRecords(List<PrescriptionRecord> newRecords) {
        this.mode = MODE_RECORDS;
        this.records.clear();
        if (newRecords != null) {
            this.records.addAll(newRecords);
        }
        notifyDataSetChanged();
    }

    public void showTodayScheduleSlots(List<TodaySchedule.ScheduleSlot> slots) {
        this.mode = MODE_TODAY_SLOTS;
        this.todaySlots.clear();
        if (slots != null) {
            this.todaySlots.addAll(slots);
        }
        notifyDataSetChanged();
    }

    public void showFallbackReminders(List<ReminderSlot> newSlots) {
        this.mode = MODE_FALLBACK_REMINDERS;
        this.fallbackSlots.clear();
        if (newSlots != null) {
            this.fallbackSlots.addAll(newSlots);
        }
        notifyDataSetChanged();
    }

    @NonNull
    @Override
    public HistoryViewHolder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
        View v = LayoutInflater.from(parent.getContext()).inflate(R.layout.item_history_card, parent, false);
        return new HistoryViewHolder(v);
    }

    @Override
    public void onBindViewHolder(@NonNull HistoryViewHolder holder, int position) {
        if (mode == MODE_RECORDS) {
            bindRecordCard(holder, records.get(position));
        } else if (mode == MODE_TODAY_SLOTS) {
            bindTodaySlotCard(holder, todaySlots.get(position));
        } else {
            bindFallbackSlotCard(holder, fallbackSlots.get(position));
        }
    }

    private void bindRecordCard(HistoryViewHolder holder, PrescriptionRecord rec) {
        String hospital = !TextUtils.isEmpty(rec.hospitalName) ? rec.hospitalName.trim() : "雲端處方藥單";
        String datePart = !TextUtils.isEmpty(rec.visitDate)
                ? rec.visitDate.trim()
                : (!TextUtils.isEmpty(rec.createdAt) ? rec.createdAt.replace("T", " ") : "");
        String title = !datePart.isEmpty() ? (hospital + "（" + datePart + "）") : hospital;
        holder.tvTitle.setText(title);
        boolean expired = PrescriptionDateHelper.isRecordExpired(rec, PrescriptionDateHelper.todayIso());
        List<CriticalMedAlertHelper.CriticalMedMatch> recCritical =
                CriticalMedAlertHelper.findRecordCriticalMeds(rec, safetyReport);
        if (!recCritical.isEmpty()) {
            holder.tvStatusBadge.setVisibility(View.VISIBLE);
            holder.tvStatusBadge.setText(CriticalMedAlertHelper.formatSlotBadgeWarning(recCritical));
            holder.tvStatusBadge.setBackgroundResource(R.drawable.bg_banner_danger);
            holder.tvStatusBadge.setTextColor(holder.itemView.getContext().getColor(R.color.danger_red));
        } else if (expired) {
            holder.tvStatusBadge.setVisibility(View.VISIBLE);
            holder.tvStatusBadge.setText("已過期");
            holder.tvStatusBadge.setBackgroundResource(R.drawable.bg_banner_warn);
            holder.tvStatusBadge.setTextColor(holder.itemView.getContext().getColor(R.color.warn_orange));
        } else {
            holder.tvStatusBadge.setVisibility(View.GONE);
        }

        StringBuilder body = new StringBuilder();
        String recWarnPrefix = CriticalMedAlertHelper.buildRecordSpeechWarningPrefix(rec, safetyReport);
        StringBuilder speech = new StringBuilder();
        if (!recWarnPrefix.isEmpty()) {
            speech.append(recWarnPrefix);
        }
        speech.append(hospital).append("，這筆藥單共有 ");
        if (rec.meds == null || rec.meds.isEmpty()) {
            body.append("（此紀錄未包含藥品明細）");
            speech.append("零種藥。");
        } else {
            speech.append(rec.meds.size()).append(" 種藥。");
            for (int i = 0; i < rec.meds.size(); i++) {
                MedItem m = rec.meds.get(i);
                String primaryName = m.getPrimaryDisplayName();
                String purpose = m.getPurposeTag();
                String unit = m.getSafeUnit();
                String timingZh = m.getSafeTiming();
                String timesZh = TimingMapper.formatTimesPerDayZh(m.timesPerDay, m.timing, m.isPrn);
                if (i > 0) body.append("\n\n");
                body.append("• ").append(primaryName)
                        .append("\n  每次 ").append(MedItem.formatNumber(m.dosePerTime)).append(" ").append(unit)
                        .append("・").append(timesZh)
                        .append("（").append(timingZh).append("）")
                        .append("・共 ").append(m.days).append(" 天");
                if (!purpose.isEmpty()) {
                    body.append("\n  用途：").append(purpose);
                } else if (m.hasDistinctOriginalName()) {
                    body.append("\n  藥袋原名：").append(m.name.trim());
                }
                SafetyAlert critAlert = CriticalMedAlertHelper.findCriticalAlert(m, safetyReport);
                if (critAlert != null) {
                    body.append("\n  【警告】").append(CriticalMedAlertHelper.formatMedWarningTag(critAlert, false));
                }

                speech.append(primaryName);
                if (!purpose.isEmpty()) {
                    speech.append("，用途是").append(purpose);
                }
                speech.append("，").append(timingZh)
                        .append("，每次 ").append(MedItem.formatNumber(m.dosePerTime)).append(" ").append(unit)
                        .append("，").append(timesZh).append("。");
            }
        }
        holder.tvBody.setText(body.toString());
        String speechText = speech.toString();
        holder.btnSpeak.setOnClickListener(v -> actionListener.onSpeak(speechText));

        boolean hasMeds = rec.meds != null && !rec.meds.isEmpty();
        if (hasMeds) {
            holder.btnNickname.setVisibility(View.VISIBLE);
            holder.btnNickname.setEnabled(deletingRecordId != rec.id && reactivatingRecordId != rec.id);
            holder.btnNickname.setOnClickListener(v -> actionListener.onEditNickname(rec));
        } else {
            holder.btnNickname.setVisibility(View.GONE);
        }

        if (expired) {
            boolean reactivating = reactivatingRecordId == rec.id;
            holder.btnReactivate.setVisibility(View.VISIBLE);
            holder.btnReactivate.setEnabled(!reactivating && deletingRecordId != rec.id);
            holder.btnReactivate.setText(reactivating ? "啟用中..." : "從今天重新啟用");
            holder.btnReactivate.setOnClickListener(v -> actionListener.onReactivateRecord(rec));
        } else {
            holder.btnReactivate.setVisibility(View.GONE);
        }

        holder.btnArchive.setVisibility(View.VISIBLE);
        boolean deleting = deletingRecordId == rec.id;
        holder.btnArchive.setEnabled(!deleting && reactivatingRecordId != rec.id);
        holder.btnArchive.setText(deleting ? "封存中..." : "封存移除");
        holder.btnArchive.setOnClickListener(v -> actionListener.onArchiveRecord(rec));
    }

    private void bindTodaySlotCard(HistoryViewHolder holder, TodaySchedule.ScheduleSlot slot) {
        String slotLabelZh = !TextUtils.isEmpty(slot.labelZh)
                ? slot.labelZh.trim()
                : TimingMapper.slotKeyToLabelZh(slot.slotKey);
        String timeStr = !TextUtils.isEmpty(slot.timeHhmm) ? slot.timeHhmm.trim() : "";
        holder.tvTitle.setText(!timeStr.isEmpty() ? (timeStr + "・" + slotLabelZh) : slotLabelZh);
        holder.btnNickname.setVisibility(View.GONE);
        holder.btnReactivate.setVisibility(View.GONE);
        holder.btnArchive.setVisibility(View.GONE);

        String statusZh = TimingMapper.slotStatusToZh(slot.status);
        List<CriticalMedAlertHelper.CriticalMedMatch> slotCritical =
                CriticalMedAlertHelper.findSlotCriticalMeds(slot, safetyReport);
        holder.tvStatusBadge.setVisibility(View.VISIBLE);
        if (!slotCritical.isEmpty()) {
            holder.tvStatusBadge.setText(CriticalMedAlertHelper.formatSlotBadgeWarning(slotCritical));
            holder.tvStatusBadge.setBackgroundResource(R.drawable.bg_banner_danger);
            holder.tvStatusBadge.setTextColor(holder.itemView.getContext().getColor(R.color.danger_red));
        } else {
            holder.tvStatusBadge.setText(statusZh);
            if ("COMPLETED".equalsIgnoreCase(slot.status)) {
                holder.tvStatusBadge.setBackgroundResource(R.drawable.bg_banner_teal);
                holder.tvStatusBadge.setTextColor(holder.itemView.getContext().getColor(R.color.success_green));
            } else if ("EMPTY".equalsIgnoreCase(slot.status) || "UPCOMING".equalsIgnoreCase(slot.status)) {
                holder.tvStatusBadge.setBackgroundResource(R.drawable.bg_banner_teal);
                holder.tvStatusBadge.setTextColor(holder.itemView.getContext().getColor(R.color.text_secondary));
            } else {
                holder.tvStatusBadge.setBackgroundResource(R.drawable.bg_banner_warn);
                holder.tvStatusBadge.setTextColor(holder.itemView.getContext().getColor(R.color.warn_orange));
            }
        }

        StringBuilder body = new StringBuilder();
        String slotWarnPrefix = CriticalMedAlertHelper.buildSpeechWarningPrefix(slot, safetyReport);
        StringBuilder speech = new StringBuilder();
        if (!slotWarnPrefix.isEmpty()) {
            speech.append(slotWarnPrefix);
        }
        speech.append(slotLabelZh).append("，").append(statusZh).append("。");
        if (slot.meds == null || slot.meds.isEmpty()) {
            body.append("本時段未排定藥品");
            speech.append("本時段未排定藥品。");
        } else {
            for (int i = 0; i < slot.meds.size(); i++) {
                TodaySchedule.SlotMedItem m = slot.meds.get(i);
                if (m == null) continue;
                if (body.length() > 0) body.append("\n\n");
                String medName = m.getPrimaryDisplayName();
                String purpose = m.getPurposeTag();
                String medStatusZh = TimingMapper.slotStatusToZh(m.status);
                String displayTiming = TimingMapper.toDisplayTiming(m.timing, false);
                body.append("• ").append(medName);
                if (!purpose.isEmpty()) {
                    body.append("（").append(purpose).append("）");
                }
                body.append("\n  每次 ").append(MedItem.formatNumber(m.dosePerTime))
                        .append(" ").append(m.getSafeUnit())
                        .append("（").append(displayTiming).append("）・")
                        .append(medStatusZh);
                if (m.verifiedByPillCheck) {
                    body.append("・已完成藥丸核對");
                }
                SafetyAlert critAlert = CriticalMedAlertHelper.findCriticalAlert(m, safetyReport);
                if (critAlert != null) {
                    boolean taken = "TAKEN".equalsIgnoreCase(m.status);
                    body.append("\n  【警告】").append(CriticalMedAlertHelper.formatMedWarningTag(critAlert, taken));
                }
                speech.append(medName);
                if (!purpose.isEmpty()) {
                    speech.append("，").append(purpose);
                }
                speech.append("，每次 ").append(MedItem.formatNumber(m.dosePerTime))
                        .append(" ").append(m.getSafeUnit()).append("，").append(displayTiming).append("。");
            }
        }
        holder.tvBody.setText(body.toString());
        String speechText = speech.toString();
        holder.btnSpeak.setOnClickListener(v -> actionListener.onSpeak(speechText));
    }

    private void bindFallbackSlotCard(HistoryViewHolder holder, ReminderSlot slot) {
        String displayTiming = TimingMapper.toDisplayTiming(slot.timing, false);
        String slotLabelZh = !TextUtils.isEmpty(slot.slotKey)
                ? TimingMapper.slotKeyToLabelZh(slot.slotKey)
                : "用藥提醒";
        holder.tvTitle.setText(slot.timeHhmm + "・" + slotLabelZh + "（" + displayTiming + "）");
        holder.tvStatusBadge.setVisibility(View.VISIBLE);
        holder.tvStatusBadge.setText(TimingMapper.slotStatusToZh(slot.status));
        holder.tvStatusBadge.setBackgroundResource(R.drawable.bg_banner_warn);
        holder.tvStatusBadge.setTextColor(holder.itemView.getContext().getColor(R.color.warn_orange));
        holder.btnNickname.setVisibility(View.GONE);
        holder.btnReactivate.setVisibility(View.GONE);
        holder.btnArchive.setVisibility(View.GONE);

        String bodyText = "藥品：" + slot.medName + "\n用量：" + slot.doseText;
        holder.tvBody.setText(bodyText);
        String speechText = slot.timeHhmm + "，" + displayTiming + "服用 " + slot.medName + "，" + slot.doseText;
        holder.btnSpeak.setOnClickListener(v -> actionListener.onSpeak(speechText));
    }

    @Override
    public int getItemCount() {
        if (mode == MODE_RECORDS) {
            return records.size();
        }
        if (mode == MODE_TODAY_SLOTS) {
            return todaySlots.size();
        }
        return fallbackSlots.size();
    }

    static class HistoryViewHolder extends RecyclerView.ViewHolder {
        final TextView tvTitle, tvStatusBadge, tvBody;
        final Button btnSpeak, btnNickname, btnReactivate, btnArchive;

        HistoryViewHolder(@NonNull View itemView) {
            super(itemView);
            tvTitle = itemView.findViewById(R.id.tv_history_title);
            tvStatusBadge = itemView.findViewById(R.id.tv_history_status_badge);
            tvBody = itemView.findViewById(R.id.tv_history_body);
            btnSpeak = itemView.findViewById(R.id.btn_history_speak);
            btnNickname = itemView.findViewById(R.id.btn_history_nickname);
            btnReactivate = itemView.findViewById(R.id.btn_history_reactivate);
            btnArchive = itemView.findViewById(R.id.btn_history_archive);
        }
    }
}
