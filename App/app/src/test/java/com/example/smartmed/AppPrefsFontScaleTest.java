package com.example.smartmed;

import com.example.smartmed.config.AppPrefs;

import org.junit.Test;

import static org.junit.Assert.assertEquals;

public class AppPrefsFontScaleTest {

    @Test
    public void resolveFontScale_returnsExpectedMultipliers() {
        assertEquals(0.90f, AppPrefs.resolveFontScale(AppPrefs.FONT_STANDARD), 0.001f);
        assertEquals(1.00f, AppPrefs.resolveFontScale(AppPrefs.FONT_LARGE), 0.001f);
        assertEquals(1.18f, AppPrefs.resolveFontScale(AppPrefs.FONT_XLARGE), 0.001f);
        assertEquals(1.00f, AppPrefs.resolveFontScale(null), 0.001f);
        assertEquals(1.00f, AppPrefs.resolveFontScale("unknown"), 0.001f);
    }
}
