package com.example.smartmed;

import android.content.Context;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.os.Bundle;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.TextView;

import androidx.annotation.Nullable;
import androidx.appcompat.app.AppCompatActivity;

import com.example.smartmed.config.AppPrefs;

/**
 * 全域基底 Activity：套用字體倍率與高對比模式，並在設定變更返回時自動重建畫面。
 */
public abstract class BaseActivity extends AppCompatActivity {

    private String appliedFontScale;
    private boolean appliedHighContrast;

    @Override
    protected void attachBaseContext(Context newBase) {
        float scale = AppPrefs.getFontScaleMultiplier(newBase);
        Configuration config = new Configuration(newBase.getResources().getConfiguration());
        config.fontScale = scale;
        super.attachBaseContext(newBase.createConfigurationContext(config));
    }

    @Override
    protected void onCreate(@Nullable Bundle savedInstanceState) {
        appliedFontScale = AppPrefs.getFontScaleLevel(this);
        appliedHighContrast = AppPrefs.isHighContrastEnabled(this);
        if (appliedHighContrast) {
            setTheme(R.style.Theme_SmartMed_HighContrast);
        }
        super.onCreate(savedInstanceState);
    }

    @Override
    protected void onPostCreate(@Nullable Bundle savedInstanceState) {
        super.onPostCreate(savedInstanceState);
        if (appliedHighContrast) {
            View content = findViewById(android.R.id.content);
            if (content != null) {
                applyHighContrastPass(content);
            }
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        String currentScale = AppPrefs.getFontScaleLevel(this);
        boolean currentContrast = AppPrefs.isHighContrastEnabled(this);
        if (!currentScale.equals(appliedFontScale) || currentContrast != appliedHighContrast) {
            recreate();
        }
    }

    private void applyHighContrastPass(View root) {
        if (root.getBackground() instanceof ColorDrawable) {
            int bgColor = ((ColorDrawable) root.getBackground()).getColor();
            if (bgColor == getColor(R.color.bg_surface)) {
                root.setBackgroundColor(Color.WHITE);
            }
        }

        if (root instanceof TextView && !(root instanceof Button)) {
            TextView tv = (TextView) root;
            int textColor = tv.getCurrentTextColor();
            if (textColor == getColor(R.color.text_primary)
                    || textColor == getColor(R.color.text_secondary)
                    || textColor == getColor(R.color.neutral_gray)) {
                tv.setTextColor(Color.BLACK);
            }
        }

        if (root instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) root;
            for (int i = 0; i < group.getChildCount(); i++) {
                applyHighContrastPass(group.getChildAt(i));
            }
        }
    }
}
