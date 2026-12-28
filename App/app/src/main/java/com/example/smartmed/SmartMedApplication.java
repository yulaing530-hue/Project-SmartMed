package com.example.smartmed;

import android.app.Application;

import com.example.smartmed.util.CrashReportStore;

/**
 * 應用程式啟動入口：註冊未捕獲例外暫存處理器，方便下次開啟時由測試者一鍵回報。
 */
public class SmartMedApplication extends Application {

    @Override
    public void onCreate() {
        super.onCreate();
        final Thread.UncaughtExceptionHandler previous = Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler((thread, throwable) -> {
            try {
                CrashReportStore.savePendingCrash(getApplicationContext(), throwable);
            } catch (Throwable ignored) {
            }
            if (previous != null) {
                previous.uncaughtException(thread, throwable);
            }
        });
    }
}
