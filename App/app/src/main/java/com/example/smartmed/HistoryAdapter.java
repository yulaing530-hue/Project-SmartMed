package com.example.smartmed;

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

import java.util.ArrayList;
import java.util.List;

/**
 * 支援「雲端紀錄」與「提醒預覽（預留）」兩種模式的高齡友善卡片轉接器。
 */
public class HistoryAdapter extends RecyclerView.Adapter<HistoryAdapter.HistoryViewHolder> {

    public interface OnSpeakListener {
        void onSpeak(String text);
    }

    private boolean reminderMode = false;
    private final List<PrescriptionRecord> records = new ArrayList<>();
    private final List<ReminderSlot> slots = new ArrayList<>();
    private final OnSpeakListener speakListener;

    public HistoryAdapter(OnSpeakListener speakListener) {
        this.speakListener = speakListener;
    }

    public void showRecords(List<PrescriptionRecord> newRecords) {
        this.reminderMode = false;
        this.records.clear();
        if (newRecords != null) {
            this.records.addAll(newRecords);
        }
        notifyDataSetChanged();
    }

    public void showReminders(List<ReminderSlot> newSlots) {
        this.reminderMode = true;
        this.slots.clear();
        if (newSlots != null) {
            this.slots.addAll(newSlots);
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
        if (!reminderMode) {
            PrescriptionRecord rec = records.get(position);
            String title = "📅 辨識紀錄 #" + rec.id + (rec.createdAt != null ? "（" + rec.createdAt.replace("T", " ") + "）" : "");
            holder.tvTitle.setText(title);

            StringBuilder body = new StringBuilder();
            StringBuilder speech = new StringBuilder("這筆藥單共有 ");
            if (rec.meds == null || rec.meds.isEmpty()) {
                body.append("（此紀錄未包含藥品明細）");
                speech.append("零種藥。");
            } else {
                speech.append(rec.meds.size()).append(" 種藥。");
                for (int i = 0; i < rec.meds.size(); i++) {
                    MedItem m = rec.meds.get(i);
                    String unit = m.getSafeUnit();
                    if (i > 0) body.append("\n\n");
                    body.append("• ").append(m.name != null ? m.name : "未命名藥品")
                            .append("\n  每次 ").append(MedItem.formatNumber(m.dosePerTime)).append(" ").append(unit)
                            .append("・一天 ").append(m.timesPerDay).append(" 次・共 ").append(m.days).append(" 天")
                            .append("\n  主成分：").append(m.getIngredientsText());

                    speech.append(m.name != null ? m.name : "藥品")
                            .append("，每次 ").append(MedItem.formatNumber(m.dosePerTime)).append(" ").append(unit)
                            .append("，一天 ").append(m.timesPerDay).append(" 次。");
                }
            }
            holder.tvBody.setText(body.toString());
            String speechText = speech.toString();
            holder.btnSpeak.setOnClickListener(v -> speakListener.onSpeak(speechText));
        } else {
            ReminderSlot slot = slots.get(position);
            holder.tvTitle.setText("⏰ " + slot.timeHhmm + "（" + slot.timing + "）");
            String bodyText = "藥品：" + slot.medName + "\n用量：" + slot.doseText;
            holder.tvBody.setText(bodyText);
            String speechText = slot.timeHhmm + "，" + slot.timing + "服用 " + slot.medName + "，" + slot.doseText;
            holder.btnSpeak.setOnClickListener(v -> speakListener.onSpeak(speechText));
        }
    }

    @Override
    public int getItemCount() {
        return reminderMode ? slots.size() : records.size();
    }

    static class HistoryViewHolder extends RecyclerView.ViewHolder {
        final TextView tvTitle, tvBody;
        final Button btnSpeak;

        HistoryViewHolder(@NonNull View itemView) {
            super(itemView);
            tvTitle = itemView.findViewById(R.id.tv_history_title);
            tvBody = itemView.findViewById(R.id.tv_history_body);
            btnSpeak = itemView.findViewById(R.id.btn_history_speak);
        }
    }
}
