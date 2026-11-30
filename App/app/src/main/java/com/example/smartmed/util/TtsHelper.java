package com.example.smartmed.util;

import android.content.Context;
import android.speech.tts.TextToSpeech;

import java.util.Locale;

/**
 * 原生中文語音朗讀封裝（無需外部 API，適合高齡者聽取藥單與用藥警示）。
 */
public class TtsHelper {

    private TextToSpeech tts;
    private boolean ready = false;
    private String pendingText = null;

    public TtsHelper(Context context) {
        tts = new TextToSpeech(context.getApplicationContext(), status -> {
            if (status == TextToSpeech.SUCCESS) {
                int res = tts.setLanguage(Locale.TRADITIONAL_CHINESE);
                if (res == TextToSpeech.LANG_MISSING_DATA || res == TextToSpeech.LANG_NOT_SUPPORTED) {
                    res = tts.setLanguage(Locale.CHINESE);
                }
                tts.setSpeechRate(0.88f); // 略放慢語速讓長輩聽清楚
                ready = res != TextToSpeech.LANG_MISSING_DATA && res != TextToSpeech.LANG_NOT_SUPPORTED;
                if (ready && pendingText != null) {
                    String toSpeak = pendingText;
                    pendingText = null;
                    speak(toSpeak);
                }
            }
        });
    }

    public void speak(String text) {
        if (text == null || text.trim().isEmpty() || tts == null) {
            return;
        }
        if (!ready) {
            pendingText = text;
            return;
        }
        tts.speak(text, TextToSpeech.QUEUE_FLUSH, null, "smartmed_tts_" + System.currentTimeMillis());
    }

    public void stop() {
        pendingText = null;
        if (tts != null) {
            tts.stop();
        }
    }

    public boolean isSpeaking() {
        return tts != null && tts.isSpeaking();
    }

    public void shutdown() {
        pendingText = null;
        if (tts != null) {
            tts.stop();
            tts.shutdown();
            tts = null;
        }
        ready = false;
    }
}
