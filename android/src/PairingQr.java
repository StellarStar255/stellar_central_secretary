package io.github.stellarstar255.secretary.android;

import com.google.zxing.*;
import com.google.zxing.common.GlobalHistogramBinarizer;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;
import java.util.Collections;

final class PairingQr {
  // Cycle through complementary thresholds on live frames, keeping the preview responsive.
  static String decode(LuminanceSource input, int pass) {
    LuminanceSource source = input;
    if ((pass & 1) != 0) {
      int w = input.getWidth(), h = input.getHeight();
      int size = Math.min(w, h);
      source = input.crop((w - size) / 2, (h - size) / 2, size, size);
    }
    if ((pass & 2) != 0) {
      int w = source.getWidth(), h = source.getHeight();
      byte[] raw = source.getMatrix(), pixels = raw.clone();
      // Recover module edges softened by screen scaling and camera focus.
      for (int y = 1; y < h - 1; y++)
        for (int i = y * w + 1; i < (y + 1) * w - 1; i++) {
          int value =
              5 * (raw[i] & 255)
                  - (raw[i - 1] & 255)
                  - (raw[i + 1] & 255)
                  - (raw[i - w] & 255)
                  - (raw[i + w] & 255);
          pixels[i] = (byte) Math.max(0, Math.min(255, value));
        }
      source = new PlanarYUVLuminanceSource(pixels, w, h, 0, 0, w, h, false);
    }
    Binarizer b =
        (pass & 1) == 0 ? new HybridBinarizer(source) : new GlobalHistogramBinarizer(source);
    try {
      return new QRCodeReader()
          .decode(new BinaryBitmap(b), Collections.singletonMap(DecodeHintType.TRY_HARDER, true))
          .getText();
    } catch (ReaderException | RuntimeException miss) {
      return null;
    }
  }
}
