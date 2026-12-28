package io.github.stellarstar255.secretary.android;

import com.google.zxing.*;
import com.google.zxing.common.BitMatrix;
import com.google.zxing.qrcode.QRCodeWriter;
import java.util.Arrays;

/** Run on a local JVM with ZXing, without a phone or a real invitation. */
public final class QrChecks {
  public static void main(String[] args) throws Exception {
    String payload = "Atlas library sample " + new String(new char[350]).replace((char) 0, 'x');
    BitMatrix qr = new QRCodeWriter().encode(payload, BarcodeFormat.QR_CODE, 0, 0);
    for (int rotation = 0; rotation < 4; rotation++) {
      for (int scale : new int[] {3, 5}) {
        int size = qr.getWidth() * scale;
        byte[] pixels = new byte[960 * 720];
        Arrays.fill(pixels, (byte) 194);
        for (int y = 0; y < size; y++)
          for (int x = 0; x < size; x++) {
            pixels[(360 - size / 2 + y) * 960 + 480 - size / 2 + x] =
                (byte) (qr.get(x / scale, y / scale) ? 32 : 225);
          }
        LuminanceSource source =
            new PlanarYUVLuminanceSource(pixels, 960, 720, 0, 0, 960, 720, false);
        boolean found = false;
        for (int pass = 0; pass < 4; pass++) {
          String text = PairingQr.decode(source, pass);
          if (text != null && !payload.equals(text)) throw new AssertionError("Wrong data");
          found |= text != null;
        }
        if (!found) throw new AssertionError("Missed code");
      }
      qr.rotate90();
    }
    System.out.println("PASS: 4 orientations, 2 module sizes and all camera decoding passes");
  }
}
