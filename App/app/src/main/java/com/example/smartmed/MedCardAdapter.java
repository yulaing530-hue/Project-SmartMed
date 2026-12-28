package com.example.smartmed;

import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.recyclerview.widget.RecyclerView;

import com.example.smartmed.model.MedItem;
import com.example.smartmed.reminder.ReminderModule;
import com.example.smartmed.util.DisplayTextSanitizer;
import com.example.smartmed.util.TimingMapper;
import com.google.android.material.chip.Chip;
import com.google.android.material.chip.ChipGroup;

import java.util.List;

/**
 * 辨識結果頁面的藥品卡片列表轉接器。
 */
public class MedCardAdapter extends RecyclerView.Adapter<MedCardAdapter.MedViewHolder> {

    public interface OnMedActionListener {
        void onEdit(int position);
        void onDelete(int position);
        void onSpeak(MedItem item);
        void onTimingChanged(int position, String newApiTiming);
        void onViewDetail(MedItem item);
    }

    private final List<MedItem> items;
    private final OnMedActionListener listener;

    public MedCardAdapter(List<MedItem> items, OnMedActionListener listener) {
        this.items = items;
        this.listener = listener;
    }

    @NonNull
    @Override
    public MedViewHolder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
        View v = LayoutInflater.from(parent.getContext()).inflate(R.layout.item_med_card, parent, false);
        return new MedViewHolder(v);
    }

    @Override
    public void onBindViewHolder(@NonNull MedViewHolder holder, int position) {
        MedItem item = items.get(position);
        holder.tvMedName.setText(item.getPrimaryDisplayName());

        String unit = item.getSafeUnit();
        String timesPart = TimingMapper.formatTimesPerDayZh(item.timesPerDay, item.timing, item.isPrn);
        String dosageText = "每次 " + MedItem.formatNumber(item.dosePerTime) + " " + unit
                + "・" + timesPart
                + "・共 " + item.days + " 天"
                + "（共 " + MedItem.formatNumber(item.total) + " " + unit + "）";
        holder.tvMedDosage.setText(dosageText);

        String purpose = item.getPurposeTag();
        if (!purpose.isEmpty()) {
            holder.tvMedIngredients.setText("用途：" + purpose);
        } else if (item.hasDistinctOriginalName()) {
            holder.tvMedIngredients.setText("藥袋名稱：" + item.name.trim());
        } else {
            holder.tvMedIngredients.setText(item.isLowConfidence() ? "待比對藥品資訊，請核對藥袋" : "已核對藥品資料");
        }
        holder.tvLowConfidence.setVisibility(item.isLowConfidence() ? View.VISIBLE : View.GONE);

        // 先移除監聽再設定選中狀態，避免列表回收誤觸發
        holder.chipGroupTiming.setOnCheckedStateChangeListener(null);
        String displayTiming = item.getSafeTiming();
        if (TimingMapper.DISPLAY_AC.equals(displayTiming)) {
            holder.chipBeforeMeal.setChecked(true);
        } else if (TimingMapper.DISPLAY_HS.equals(displayTiming)) {
            holder.chipBedtime.setChecked(true);
        } else if (TimingMapper.DISPLAY_PRN.equals(displayTiming)) {
            holder.chipAnytime.setChecked(true);
        } else {
            holder.chipAfterMeal.setChecked(true);
        }

        updateSuggestedTimesText(holder.tvSuggestedTimes, item);

        holder.chipGroupTiming.setOnCheckedStateChangeListener((group, checkedIds) -> {
            if (checkedIds.isEmpty()) {
                return;
            }
            int id = checkedIds.get(0);
            String apiTiming = TimingMapper.API_PC;
            boolean isPrn = false;
            if (id == R.id.chip_before_meal) {
                apiTiming = TimingMapper.API_AC;
            } else if (id == R.id.chip_bedtime) {
                apiTiming = TimingMapper.API_HS;
            } else if (id == R.id.chip_anytime) {
                apiTiming = TimingMapper.API_PRN;
                isPrn = true;
            }
            item.timing = apiTiming;
            item.isPrn = isPrn;
            if (!isPrn && item.timesPerDay <= 0) {
                item.timesPerDay = 1;
            }
            item.recalculateTotal();

            String nextTimesPart = TimingMapper.formatTimesPerDayZh(item.timesPerDay, item.timing, item.isPrn);
            holder.tvMedDosage.setText("每次 " + MedItem.formatNumber(item.dosePerTime) + " " + unit
                    + "・" + nextTimesPart
                    + "・共 " + item.days + " 天"
                    + "（共 " + MedItem.formatNumber(item.total) + " " + unit + "）");
            updateSuggestedTimesText(holder.tvSuggestedTimes, item);

            int adapterPos = holder.getBindingAdapterPosition();
            if (adapterPos != RecyclerView.NO_POSITION) {
                listener.onTimingChanged(adapterPos, apiTiming);
            }
        });

        holder.btnSpeakMed.setOnClickListener(v -> listener.onSpeak(item));
        holder.btnDetailMed.setOnClickListener(v -> listener.onViewDetail(item));
        holder.btnEditMed.setOnClickListener(v -> {
            int adapterPos = holder.getBindingAdapterPosition();
            if (adapterPos != RecyclerView.NO_POSITION) {
                listener.onEdit(adapterPos);
            }
        });
        holder.btnDeleteMed.setOnClickListener(v -> {
            int adapterPos = holder.getBindingAdapterPosition();
            if (adapterPos != RecyclerView.NO_POSITION) {
                listener.onDelete(adapterPos);
            }
        });
    }

    private void updateSuggestedTimesText(TextView tv, MedItem item) {
        if (item.isPrnEffective()) {
            tv.setText("服用提醒：必要時依醫囑服用");
            return;
        }
        List<String> times = ReminderModule.suggestTimes(item.timesPerDay, item.getSafeTiming());
        if (times.isEmpty()) {
            tv.setText("預估提醒時間：請依藥袋指示");
        } else {
            tv.setText("預估提醒時間：" + String.join("、", times) + "（" + item.getSafeTiming() + "）");
        }
    }

    @Override
    public int getItemCount() {
        return items.size();
    }

    static class MedViewHolder extends RecyclerView.ViewHolder {
        final TextView tvMedName, tvMedDosage, tvMedIngredients, tvLowConfidence, tvSuggestedTimes;
        final ChipGroup chipGroupTiming;
        final Chip chipBeforeMeal, chipAfterMeal, chipBedtime, chipAnytime;
        final Button btnSpeakMed, btnDetailMed, btnEditMed, btnDeleteMed;

        MedViewHolder(@NonNull View itemView) {
            super(itemView);
            tvMedName = itemView.findViewById(R.id.tv_med_name);
            tvMedDosage = itemView.findViewById(R.id.tv_med_dosage);
            tvMedIngredients = itemView.findViewById(R.id.tv_med_ingredients);
            tvLowConfidence = itemView.findViewById(R.id.tv_low_confidence);
            tvSuggestedTimes = itemView.findViewById(R.id.tv_suggested_times);
            chipGroupTiming = itemView.findViewById(R.id.chip_group_timing);
            chipBeforeMeal = itemView.findViewById(R.id.chip_before_meal);
            chipAfterMeal = itemView.findViewById(R.id.chip_after_meal);
            chipBedtime = itemView.findViewById(R.id.chip_bedtime);
            chipAnytime = itemView.findViewById(R.id.chip_anytime);
            btnSpeakMed = itemView.findViewById(R.id.btn_speak_med);
            btnDetailMed = itemView.findViewById(R.id.btn_detail_med);
            btnEditMed = itemView.findViewById(R.id.btn_edit_med);
            btnDeleteMed = itemView.findViewById(R.id.btn_delete_med);
        }
    }
}
