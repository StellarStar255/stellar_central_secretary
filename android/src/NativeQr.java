package io.github.stellarstar255.secretary.android;

import android.graphics.Bitmap;
import android.graphics.Rect;
import com.google.zxing.LuminanceSource;
import java.util.Collections;
import zxingcpp.BarcodeReader;

/** Secondary detector for dense QR symbols photographed from a display. */
final class NativeQr {
  private BarcodeReader reader;
  private Bitmap bitmap;
  private int[] pixels;
  private boolean unavailable;

  String decode(LuminanceSource input) {
    if (unavailable) return null;
    try {
      if (reader == null) {
        BarcodeReader.Options options = new BarcodeReader.Options();
        options.setFormats(Collections.singleton(BarcodeReader.Format.QR_CODE));
        options.setTryHarder(true);
        options.setTryRotate(true);
        options.setTryDownscale(true);
        options.setTryDenoise(true);
        reader = new BarcodeReader(options);
      }
      int w = input.getWidth(), h = input.getHeight();
      if (bitmap == null || bitmap.getWidth() != w || bitmap.getHeight() != h) {
        bitmap = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
        pixels = new int[w * h];
      }
      byte[] y = input.getMatrix();
      for (int i = 0; i < w * h; i++) pixels[i] = 0xff000000 | ((y[i] & 255) * 0x010101);
      bitmap.setPixels(pixels, 0, w, 0, 0, w, h);
      for (BarcodeReader.Result result : reader.read(bitmap, new Rect(0, 0, w, h), 0)) {
        if (result.getText() != null && !result.getText().isEmpty()) return result.getText();
      }
    } catch (LinkageError | RuntimeException e) {
      android.util.Log.w(
          "SecretaryQR", "Secondary detector unavailable: " + e.getClass().getSimpleName());
      unavailable = true;
    }
    return null;
  }
}
