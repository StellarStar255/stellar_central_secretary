package io.github.stellarstar255.secretary.android;

import android.app.Activity;
import android.content.Intent;
import android.hardware.Camera;
import android.os.Bundle;
import android.view.*;
import android.widget.*;
import com.google.zxing.*;
import java.util.concurrent.*;

@SuppressWarnings("deprecation")
public final class Scanner extends Activity implements SurfaceHolder.Callback {
  private final NativeQr secondary = new NativeQr();
  private Camera camera;
  private SurfaceView surface;
  private TextView note;
  private Button zoom;
  private boolean resumed;
  private int frame;
  private int width, height;
  private int zoomIndex;
  private final ExecutorService worker = Executors.newSingleThreadExecutor();

  public void onCreate(Bundle state) {
    super.onCreate(state);

    getWindow()
        .addFlags(
            WindowManager.LayoutParams.FLAG_SECURE
                | WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    Appearance.Theme theme = Appearance.current(this);
    Appearance.window(this, theme);
    FrameLayout root = new FrameLayout(this);
    surface = new SurfaceView(this);
    root.addView(surface);
    root.setBackgroundColor(theme.color(Appearance.Tone.PAGE));
    surface.setOnClickListener(v -> focus());
    LinearLayout controls = new LinearLayout(this);
    controls.setGravity(Gravity.CENTER_VERTICAL);
    controls.setBackgroundColor(theme.color(Appearance.Tone.SURFACE));
    Button close = new Button(this);
    close.setText("×  关闭");
    close.setContentDescription("关闭扫码");
    close.setOnClickListener(v -> cancelScan());
    controls.addView(close);
    controls.addView(new Space(this), new LinearLayout.LayoutParams(0, 1, 1));
    zoom = new Button(this);
    zoom.setText("放大");
    zoom.setOnClickListener(v -> changeZoom());
    for (Button action : new Button[] {close, zoom}) {
      action.setTextColor(theme.color(Appearance.Tone.ACCENT));
      action.setBackgroundTintList(
          android.content.res.ColorStateList.valueOf(theme.color(Appearance.Tone.SOFT)));
    }
    controls.addView(zoom);
    root.addView(controls, new FrameLayout.LayoutParams(-1, -2, Gravity.TOP));
    note = new TextView(this);
    note.setText("将电脑上的完整二维码对准画面中央");
    note.setTextSize(16);
    note.setTextColor(theme.color(Appearance.Tone.INK));
    note.setGravity(Gravity.CENTER);
    note.setBackgroundColor(theme.color(Appearance.Tone.SURFACE));
    int padding = Math.round(getResources().getDisplayMetrics().density * 20);
    root.setFitsSystemWindows(true);
    controls.setPadding(padding / 2, padding / 3, padding / 2, padding / 3);
    note.setPadding(padding, padding, padding, padding);
    root.addView(note, new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM));
    setContentView(root);
    surface.getHolder().addCallback(this);
  }

  public void surfaceCreated(SurfaceHolder holder) {
    open();
  }

  public void surfaceChanged(SurfaceHolder h, int format, int w, int height) {}

  public void surfaceDestroyed(SurfaceHolder holder) {
    release();
  }

  protected void onResume() {
    super.onResume();
    resumed = true;
    if (surface.getHolder().getSurface().isValid()) open();
  }

  protected void onPause() {
    resumed = false;
    release();
    super.onPause();
  }

  protected void onDestroy() {
    worker.shutdownNow();
    super.onDestroy();
  }

  private void release() {
    Camera old = camera;
    camera = null;
    if (old == null) return;
    try {
      old.setOneShotPreviewCallback(null);
      old.stopPreview();
    } catch (RuntimeException ignored) {
    } finally {
      old.release();
    }
  }

  private void cancelScan() {
    setResult(RESULT_CANCELED);
    finish();
  }

  @Override
  public void onBackPressed() {
    cancelScan();
  }

  private void focus() {
    Camera current = camera;
    if (current == null || isFinishing()) return;
    try {
      current.cancelAutoFocus();
      current.autoFocus(
          (ok, source) -> {
            if (camera == source)
              try {
                source.cancelAutoFocus();
              } catch (RuntimeException ignored) {
              }
          });
    } catch (RuntimeException ignored) {
    }
  }

  private void changeZoom() {
    if (camera == null) return;
    try {
      Camera.Parameters p = camera.getParameters();
      if (!p.isZoomSupported()) return;
      int next = zoomIndex == 0 ? 1 : 0;
      while (next > 0 && next < p.getMaxZoom() && p.getZoomRatios().get(next) < 180) next++;
      p.setZoom(next);
      camera.setParameters(p);
      zoomIndex = next;
      zoom.setText(next == 0 ? "放大" : "还原");
      focus();
    } catch (RuntimeException ignored) {
      zoom.setVisibility(View.GONE);
    }
  }

  private void open() {
    if (!resumed || camera != null || isFinishing()) return;
    try {
      Camera.CameraInfo info = new Camera.CameraInfo();
      int id = 0;
      for (; id < Camera.getNumberOfCameras(); id++) {
        Camera.getCameraInfo(id, info);
        if (info.facing == Camera.CameraInfo.CAMERA_FACING_BACK) break;
      }
      if (id == Camera.getNumberOfCameras()) {
        id = 0;
        Camera.getCameraInfo(id, info);
      }
      camera = Camera.open(id);
      Camera.Parameters settings = camera.getParameters();
      frame = zoomIndex = 0;
      zoom.setText("放大");
      zoom.setVisibility(
          settings.isZoomSupported() && settings.getMaxZoom() > 0 ? View.VISIBLE : View.GONE);
      for (String mode : new String[] {"continuous-picture", "continuous-video", "auto"}) {
        if (settings.getSupportedFocusModes().contains(mode)) {
          settings.setFocusMode(mode);
          break;
        }
      }
      Camera.Size best = null;
      for (Camera.Size size : settings.getSupportedPreviewSizes())
        if (size.width <= 1920
            && size.height <= 1440
            && (best == null || best.width * best.height < size.width * size.height)) best = size;
      if (best != null) settings.setPreviewSize(best.width, best.height);
      camera.setParameters(settings);
      int rotation = getWindowManager().getDefaultDisplay().getRotation() * 90;
      int angle =
          info.facing == Camera.CameraInfo.CAMERA_FACING_FRONT
              ? (720 - info.orientation - rotation) % 360
              : (info.orientation - rotation + 360) % 360;
      camera.setDisplayOrientation(angle);
      camera.setPreviewDisplay(surface.getHolder());
      camera.startPreview();
      Camera.Size size = camera.getParameters().getPreviewSize();
      this.width = size.width;
      this.height = size.height;
      int width = angle % 180 == 0 ? size.width : size.height;
      int height = angle % 180 == 0 ? size.height : size.width;
      View container = (View) surface.getParent();
      float scale =
          Math.min((float) container.getWidth() / width, (float) container.getHeight() / height);
      surface.setLayoutParams(
          new FrameLayout.LayoutParams(
              Math.round(scale * width), Math.round(scale * height), Gravity.CENTER));
      camera.setOneShotPreviewCallback(this::scan);
      if ("auto".equals(camera.getParameters().getFocusMode())) focus();
    } catch (Exception ex) {
      Toast.makeText(this, "摄像头不可用，请选择二维码图片", Toast.LENGTH_LONG).show();
      finish();
    }
  }

  private void scan(byte[] bytes, Camera source) {
    if (source != camera || isFinishing() || !resumed) return;
    int w = width, h = height, pass = frame++;
    if (pass == 12) note.setText("点击画面对焦，或靠近一些，让二维码占画面一半以上");
    if (bytes == null || bytes.length < w * h) {
      retry(source);
      return;
    }
    worker.execute(
        () -> {
          LuminanceSource y = new PlanarYUVLuminanceSource(bytes, w, h, 0, 0, w, h, false);
          String value = pass % 3 == 0 ? secondary.decode(y) : PairingQr.decode(y, pass);
          if (pass % 30 == 0)
            android.util.Log.d("SecretaryQR", "Preview frames: " + (pass + 1) + " " + w + "x" + h);
          if (value != null) android.util.Log.i("SecretaryQR", "Decoded camera QR");
          runOnUiThread(
              () -> {
                if (source != camera || isFinishing() || !resumed) return;
                if (value == null) {
                  retry(source);
                  return;
                }
                setResult(RESULT_OK, new Intent().putExtra("invite", value));
                finish();
              });
        });
  }

  private void retry(Camera source) {
    surface.postDelayed(
        () -> {
          if (camera == source && !isFinishing() && resumed)
            source.setOneShotPreviewCallback(this::scan);
        },
        45);
  }
}
