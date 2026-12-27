package com.example.smartmed.util;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.ImageDecoder;
import android.graphics.Matrix;
import android.net.Uri;
import android.os.Build;

import androidx.exifinterface.media.ExifInterface;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;

/**
 * 影像前處理工具：
 * 1. 轉正相片方向（避免橫拍導致文字辨識失敗）。
 * 2. 檢查相片清晰度，提醒重拍清楚的照片。
 * 3. 確保上傳相片為 JPG、PNG 或 WEBP 且檔案不超過 10 MB 上限。
 */
public final class ImagePreprocessor {

    public static final long MAX_UPLOAD_BYTES = 10_000_000L;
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
        public final String mimeType;

        public ProcessedImage(File file, boolean isGeneratedTempFile,
                              boolean isBlurry, double blurScore, int width, int height) {
            this(file, isGeneratedTempFile, isBlurry, blurScore, width, height, "image/jpeg");
        }

        public ProcessedImage(File file, boolean isGeneratedTempFile,
                              boolean isBlurry, double blurScore, int width, int height, String mimeType) {
            this.file = file;
            this.isGeneratedTempFile = isGeneratedTempFile;
            this.isBlurry = isBlurry;
            this.blurScore = blurScore;
            this.width = width;
            this.height = height;
            this.mimeType = mimeType != null ? mimeType : "image/jpeg";
        }
    }

    private ImagePreprocessor() {
    }

    public static File copyUriToCache(Context context, Uri uri) throws IOException {
        File outFile = File.createTempFile("gallery_src_", ".tmp", context.getCacheDir());
        try (InputStream in = context.getContentResolver().openInputStream(uri);
             FileOutputStream out = new FileOutputStream(outFile)) {
            if (in == null) {
                throw new IOException("無法讀取選取的相片，請改選其他照片。");
            }
            byte[] buf = new byte[8192];
            int len;
            while ((len = in.read(buf)) != -1) {
                out.write(buf, 0, len);
            }
        }
        return outFile;
    }

    public static String detectImageMimeType(File file) {
        if (file == null || !file.exists() || file.length() < 12) {
            return null;
        }
        byte[] header = new byte[12];
        try (FileInputStream fis = new FileInputStream(file)) {
            int read = 0;
            while (read < 12) {
                int r = fis.read(header, read, 12 - read);
                if (r < 0) {
                    break;
                }
                read += r;
            }
            if (read < 12) {
                return null;
            }
            return detectImageMimeType(header);
        } catch (IOException e) {
            return null;
        }
    }

    public static String detectImageMimeType(byte[] header) {
        if (header == null || header.length < 12) {
            return null;
        }
        // JPEG: FF D8 FF
        if ((header[0] & 0xFF) == 0xFF
                && (header[1] & 0xFF) == 0xD8
                && (header[2] & 0xFF) == 0xFF) {
            return "image/jpeg";
        }
        // PNG: 89 50 4E 47 0D 0A 1A 0A
        if ((header[0] & 0xFF) == 0x89
                && header[1] == 0x50
                && header[2] == 0x4E
                && header[3] == 0x47
                && header[4] == 0x0D
                && header[5] == 0x0A
                && header[6] == 0x1A
                && header[7] == 0x0A) {
            return "image/png";
        }
        // WEBP: RIFF....WEBP
        if (header[0] == 'R' && header[1] == 'I' && header[2] == 'F' && header[3] == 'F'
                && header[8] == 'W' && header[9] == 'E' && header[10] == 'B' && header[11] == 'P') {
            return "image/webp";
        }
        return null;
    }

    public static ProcessedImage prepareForUpload(Context context, File sourceFile, boolean compressEnabled)
            throws IOException {
        if (sourceFile == null || !sourceFile.exists() || sourceFile.length() <= 0) {
            throw new IOException("找不到相片檔案，請重新拍攝或選取。");
        }

        String origMime = detectImageMimeType(sourceFile);
        boolean validMagic = origMime != null;
        boolean withinSizeLimit = sourceFile.length() <= MAX_UPLOAD_BYTES;

        int orientation = ExifInterface.ORIENTATION_NORMAL;
        try {
            ExifInterface exif = new ExifInterface(sourceFile.getAbsolutePath());
            orientation = exif.getAttributeInt(
                    ExifInterface.TAG_ORIENTATION,
                    ExifInterface.ORIENTATION_NORMAL);
        } catch (IOException ignored) {
        }

        Bitmap analysisBmp = decodeSampledBitmap(sourceFile.getAbsolutePath(), 480, 480);
        if (analysisBmp == null && Build.VERSION.SDK_INT >= 28) {
            analysisBmp = decodeWithImageDecoder(sourceFile, 480);
        }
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

        // 僅在格式合法、檔案大小符合上限、方向正常且未開啟大小調整時保留原檔直傳
        if (!compressEnabled && !needsRotation && validMagic && withinSizeLimit) {
            return new ProcessedImage(sourceFile, false, isBlurry, blurScore, origW, origH, origMime);
        }

        int longEdge = Math.max(origW, origH);
        int targetLongEdge = compressEnabled
                ? MAX_LONG_EDGE_PX
                : (longEdge > 0 ? longEdge : MAX_LONG_EDGE_PX);

        Bitmap fullBmp = decodeForTargetLongEdge(sourceFile.getAbsolutePath(), targetLongEdge);
        if (fullBmp == null && Build.VERSION.SDK_INT >= 28) {
            fullBmp = decodeWithImageDecoder(sourceFile, targetLongEdge);
        }

        if (fullBmp == null) {
            if (!validMagic || !withinSizeLimit) {
                throw new IOException("無法讀取此相片格式或檔案過大，請改選其他清楚的相片。");
            }
            return new ProcessedImage(sourceFile, false, isBlurry, blurScore, origW, origH, origMime);
        }

        Bitmap orientedBmp = applyExifOrientation(fullBmp, orientation);
        if (orientedBmp != fullBmp) {
            fullBmp.recycle();
        }

        Bitmap workingBmp = orientedBmp;
        if (compressEnabled) {
            workingBmp = scaleDownIfNeeded(orientedBmp, MAX_LONG_EDGE_PX);
            if (workingBmp != orientedBmp) {
                orientedBmp.recycle();
            }
        }

        File outFile = File.createTempFile("upload_ready_", ".jpg", context.getCacheDir());
        int finalW = workingBmp.getWidth();
        int finalH = workingBmp.getHeight();
        try {
            int[] qualities = compressEnabled
                    ? new int[]{JPEG_QUALITY, 82, 70, 58}
                    : new int[]{96, 86, 74, 60};
            boolean writtenUnderLimit = writeJpegWithinLimit(workingBmp, outFile, qualities);

            if (!writtenUnderLimit) {
                int[] fallbackEdges = new int[]{1800, 1280, 960};
                for (int edge : fallbackEdges) {
                    Bitmap resized = scaleDownIfNeeded(workingBmp, edge);
                    finalW = resized.getWidth();
                    finalH = resized.getHeight();
                    writtenUnderLimit = writeJpegWithinLimit(resized, outFile, new int[]{82, 70, 56});
                    if (resized != workingBmp) {
                        resized.recycle();
                    }
                    if (writtenUnderLimit) {
                        break;
                    }
                }
            }

            if (!writtenUnderLimit || outFile.length() > MAX_UPLOAD_BYTES) {
                safeDelete(outFile);
                throw new IOException("相片檔案過大，請重新拍攝較清楚的照片。");
            }
        } finally {
            workingBmp.recycle();
        }

        return new ProcessedImage(outFile, true, isBlurry, blurScore, finalW, finalH, "image/jpeg");
    }

    private static boolean writeJpegWithinLimit(Bitmap bmp, File outFile, int[] qualities) throws IOException {
        for (int quality : qualities) {
            try (FileOutputStream fos = new FileOutputStream(outFile, false)) {
                if (!bmp.compress(Bitmap.CompressFormat.JPEG, quality, fos)) {
                    throw new IOException("無法壓縮相片，請重新拍攝再試。");
                }
            }
            if (outFile.length() > 0 && outFile.length() <= MAX_UPLOAD_BYTES) {
                return true;
            }
        }
        return false;
    }

    private static Bitmap decodeWithImageDecoder(File sourceFile, int maxLongEdge) {
        if (Build.VERSION.SDK_INT < 28) {
            return null;
        }
        try {
            ImageDecoder.Source src = ImageDecoder.createSource(sourceFile);
            return ImageDecoder.decodeBitmap(src, (decoder, info, source) -> {
                decoder.setAllocator(ImageDecoder.ALLOCATOR_SOFTWARE);
                int w = info.getSize().getWidth();
                int h = info.getSize().getHeight();
                int currentLong = Math.max(w, h);
                if (maxLongEdge > 0 && currentLong > maxLongEdge) {
                    float scale = (float) maxLongEdge / (float) currentLong;
                    int targetW = Math.max(1, Math.round(w * scale));
                    int targetH = Math.max(1, Math.round(h * scale));
                    decoder.setTargetSize(targetW, targetH);
                }
            });
        } catch (Exception e) {
            return null;
        }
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
        if (longEdge <= 0) {
            return null;
        }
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
     * 計算灰階影像的清晰度指標，數值越低代表影像越模糊。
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
