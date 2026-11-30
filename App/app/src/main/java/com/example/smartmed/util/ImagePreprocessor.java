package com.example.smartmed.util;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Matrix;
import android.net.Uri;

import androidx.exifinterface.media.ExifInterface;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;

/**
 * 影像前處理工具：
 * 1. EXIF 方向轉正（避免橫拍藥單 OCR 辨識失敗）。
 * 2. Laplacian 模糊偵測（提示長輩重拍，但不強制阻擋）。
 * 3. 可切換式智慧壓縮（預設開啟：長邊上限 2400px、JPEG 92；關閉且方向正常時保留原圖直傳）。
 */
public final class ImagePreprocessor {

    public static final int MAX_LONG_EDGE_PX = 2400;
    public static final int JPEG_QUALITY = 92;
    public static final double BLUR_THRESHOLD = 45.0;

    public static class ProcessedImage {
        public final File file;
        public final boolean isGeneratedTempFile;
        public final boolean isBlurry;
        public final double blurScore;
        public final int width;
        public final int height;

        public ProcessedImage(File file, boolean isGeneratedTempFile,
                              boolean isBlurry, double blurScore, int width, int height) {
            this.file = file;
            this.isGeneratedTempFile = isGeneratedTempFile;
            this.isBlurry = isBlurry;
            this.blurScore = blurScore;
            this.width = width;
            this.height = height;
        }
    }

    private ImagePreprocessor() {
    }

    public static File copyUriToCache(Context context, Uri uri) throws IOException {
        File outFile = File.createTempFile("gallery_src_", ".jpg", context.getCacheDir());
        try (InputStream in = context.getContentResolver().openInputStream(uri);
             FileOutputStream out = new FileOutputStream(outFile)) {
            if (in == null) {
                throw new IOException("無法讀取選取的相片");
            }
            byte[] buf = new byte[8192];
            int len;
            while ((len = in.read(buf)) != -1) {
                out.write(buf, 0, len);
            }
        }
        return outFile;
    }

    public static ProcessedImage prepareForUpload(Context context, File sourceFile, boolean compressEnabled)
            throws IOException {
        if (sourceFile == null || !sourceFile.exists()) {
            throw new IOException("找不到相片檔案");
        }

        int orientation = ExifInterface.ORIENTATION_NORMAL;
        try {
            ExifInterface exif = new ExifInterface(sourceFile.getAbsolutePath());
            orientation = exif.getAttributeInt(
                    ExifInterface.TAG_ORIENTATION,
                    ExifInterface.ORIENTATION_NORMAL);
        } catch (IOException ignored) {
        }

        // 先解碼一張小圖計算模糊分數，避免佔用過多記憶體
        Bitmap analysisBmp = decodeSampledBitmap(sourceFile.getAbsolutePath(), 480, 480);
        double blurScore = 999.0;
        if (analysisBmp != null) {
            blurScore = computeLaplacianVariance(analysisBmp);
            analysisBmp.recycle();
        }
        boolean isBlurry = blurScore < BLUR_THRESHOLD;

        BitmapFactory.Options bounds = new BitmapFactory.Options();
        bounds.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(sourceFile.getAbsolutePath(), bounds);
        int origW = bounds.outWidth;
        int origH = bounds.outHeight;

        boolean needsRotation = orientation != ExifInterface.ORIENTATION_NORMAL
                && orientation != ExifInterface.ORIENTATION_UNDEFINED;
        int longEdge = Math.max(origW, origH);
        boolean needsResize = compressEnabled && longEdge > MAX_LONG_EDGE_PX;

        // 若關閉智慧壓縮且 EXIF 本來就是正的，直接回傳原檔不做任何壓縮
        if (!compressEnabled && !needsRotation) {
            return new ProcessedImage(sourceFile, false, isBlurry, blurScore, origW, origH);
        }

        // 只有在需要縮放或轉正時才重寫暫存檔
        int targetLongEdge = compressEnabled ? MAX_LONG_EDGE_PX : longEdge;
        Bitmap fullBmp = decodeForTargetLongEdge(sourceFile.getAbsolutePath(), targetLongEdge);
        if (fullBmp == null) {
            return new ProcessedImage(sourceFile, false, isBlurry, blurScore, origW, origH);
        }

        Bitmap orientedBmp = applyExifOrientation(fullBmp, orientation);
        if (orientedBmp != fullBmp) {
            fullBmp.recycle();
        }

        Bitmap finalBmp = orientedBmp;
        if (compressEnabled) {
            finalBmp = scaleDownIfNeeded(orientedBmp, MAX_LONG_EDGE_PX);
            if (finalBmp != orientedBmp) {
                orientedBmp.recycle();
            }
        }

        File outFile = File.createTempFile("upload_ready_", ".jpg", context.getCacheDir());
        int finalW = finalBmp.getWidth();
        int finalH = finalBmp.getHeight();
        int quality = compressEnabled ? JPEG_QUALITY : 98;
        try (FileOutputStream fos = new FileOutputStream(outFile)) {
            finalBmp.compress(Bitmap.CompressFormat.JPEG, quality, fos);
        } finally {
            finalBmp.recycle();
        }

        return new ProcessedImage(outFile, true, isBlurry, blurScore, finalW, finalH);
    }

    public static Bitmap decodeSampledBitmap(String filePath, int reqWidth, int reqHeight) {
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(filePath, options);

        options.inSampleSize = calculateInSampleSize(options, reqWidth, reqHeight);
        options.inJustDecodeBounds = false;
        return BitmapFactory.decodeFile(filePath, options);
    }

    private static Bitmap decodeForTargetLongEdge(String filePath, int maxLongEdge) {
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(filePath, options);

        int longEdge = Math.max(options.outWidth, options.outHeight);
        int sampleSize = 1;
        while ((longEdge / (sampleSize * 2)) >= maxLongEdge) {
            sampleSize *= 2;
        }
        options.inSampleSize = sampleSize;
        options.inJustDecodeBounds = false;
        return BitmapFactory.decodeFile(filePath, options);
    }

    private static int calculateInSampleSize(BitmapFactory.Options options, int reqWidth, int reqHeight) {
        int height = options.outHeight;
        int width = options.outWidth;
        int inSampleSize = 1;

        if (height > reqHeight || width > reqWidth) {
            int halfHeight = height / 2;
            int halfWidth = width / 2;
            while ((halfHeight / inSampleSize) >= reqHeight && (halfWidth / inSampleSize) >= reqWidth) {
                inSampleSize *= 2;
            }
        }
        return inSampleSize;
    }

    private static Bitmap scaleDownIfNeeded(Bitmap src, int maxLongEdge) {
        int w = src.getWidth();
        int h = src.getHeight();
        int currentLong = Math.max(w, h);
        if (currentLong <= maxLongEdge) {
            return src;
        }
        float scale = (float) maxLongEdge / (float) currentLong;
        int newW = Math.max(1, Math.round(w * scale));
        int newH = Math.max(1, Math.round(h * scale));
        return Bitmap.createScaledBitmap(src, newW, newH, true);
    }

    private static Bitmap applyExifOrientation(Bitmap bmp, int orientation) {
        Matrix matrix = new Matrix();
        switch (orientation) {
            case ExifInterface.ORIENTATION_ROTATE_90:
                matrix.postRotate(90);
                break;
            case ExifInterface.ORIENTATION_ROTATE_180:
                matrix.postRotate(180);
                break;
            case ExifInterface.ORIENTATION_ROTATE_270:
                matrix.postRotate(270);
                break;
            case ExifInterface.ORIENTATION_FLIP_HORIZONTAL:
                matrix.postScale(-1, 1);
                break;
            case ExifInterface.ORIENTATION_FLIP_VERTICAL:
                matrix.postScale(1, -1);
                break;
            case ExifInterface.ORIENTATION_TRANSPOSE:
                matrix.postRotate(90);
                matrix.postScale(-1, 1);
                break;
            case ExifInterface.ORIENTATION_TRANSVERSE:
                matrix.postRotate(270);
                matrix.postScale(-1, 1);
                break;
            default:
                return bmp;
        }
        return Bitmap.createBitmap(bmp, 0, 0, bmp.getWidth(), bmp.getHeight(), matrix, true);
    }

    /**
     * 計算灰階影像的 Laplacian 方差，數值越低代表影像越模糊。
     */
    public static double computeLaplacianVariance(Bitmap bitmap) {
        int w = bitmap.getWidth();
        int h = bitmap.getHeight();
        if (w < 3 || h < 3) {
            return 999.0;
        }
        int[] pixels = new int[w * h];
        bitmap.getPixels(pixels, 0, w, 0, 0, w, h);

        double[] gray = new double[w * h];
        for (int i = 0; i < pixels.length; i++) {
            int p = pixels[i];
            int r = (p >> 16) & 0xFF;
            int g = (p >> 8) & 0xFF;
            int b = p & 0xFF;
            gray[i] = 0.299 * r + 0.587 * g + 0.114 * b;
        }

        int count = (w - 2) * (h - 2);
        double sum = 0.0;
        double sumSq = 0.0;
        for (int y = 1; y < h - 1; y++) {
            int row = y * w;
            for (int x = 1; x < w - 1; x++) {
                int idx = row + x;
                double lap = gray[idx - w] + gray[idx + w] + gray[idx - 1] + gray[idx + 1] - 4.0 * gray[idx];
                sum += lap;
                sumSq += lap * lap;
            }
        }
        double mean = sum / count;
        return (sumSq / count) - (mean * mean);
    }

    public static void safeDelete(File file) {
        if (file != null && file.exists()) {
            //noinspection ResultOfMethodCallIgnored
            file.delete();
        }
    }
}
