package io.github.stellarstar255.secretary.android;

import static io.github.stellarstar255.secretary.android.Appearance.Tone.*;
import static io.github.stellarstar255.secretary.android.Link.*;

import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.database.Cursor;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.net.*;
import android.os.*;
import android.provider.OpenableColumns;
import android.text.*;
import android.util.Base64;
import android.view.*;
import android.widget.*;
import com.google.zxing.RGBLuminanceSource;
import io.github.stellarstar255.secretary.android.Appearance.Tone;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;
import org.json.*;

public final class Main extends Activity {
  Appearance.Theme theme;
  LinearLayout root;
  static final String[] tabs = {"归档", "知识库", "对话", "连接"};
  final ExecutorService worker = Executors.newSingleThreadExecutor();
  final Handler ui = new Handler(Looper.getMainLooper());
  Vault vault;
  SharedPreferences prefs;
  Link link;
  Outbox queue;
  int tab, epoch;
  boolean active, busy, checking, roamed;
  volatile boolean cancelPair;
  Link downloadSource;
  String query = "", chat = "", item = "", download = "", draft = "", question = "";
  final Map<String, JSONArray> pendingFiles = new HashMap<>();
  JSONArray files = new JSONArray(), chatFiles = new JSONArray();
  LinearLayout page, body, nav;
  TextView state, heading, notice;
  ScrollView scroll;
  EditText editor;
  ConnectivityManager cm;
  ConnectivityManager.NetworkCallback network =
      new ConnectivityManager.NetworkCallback() {
        public void onAvailable(Network n) {
          ui.post(
              () -> {
                roamed = true;
                check();
              });
        }
      };
  Runnable timer =
      new Runnable() {
        public void run() {
          if (active) {
            check();
            ui.postDelayed(this, 12000);
          }
        }
      };

  int dp(int n) {
    return Math.round(n * getResources().getDisplayMetrics().density);
  }

  LinearLayout layout(boolean horizontal) {
    LinearLayout v = new LinearLayout(this);
    v.setOrientation(horizontal ? 0 : 1);
    v.setGravity(horizontal ? Gravity.CENTER_VERTICAL : Gravity.START);
    return v;
  }

  void pad(View v, int x, int y) {
    v.setPadding(dp(x), dp(y), dp(x), dp(y));
  }

  void paint(View v, Tone color, int radius) {
    GradientDrawable d = new GradientDrawable();
    Appearance.Binding.of(v).fill = color;
    d.setColor(theme.color(color));
    d.setCornerRadius(dp(radius));
    v.setBackground(d);
  }

  void add(LinearLayout parent, View v, int gap) {
    boolean row = parent.getOrientation() == 0;
    LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(row ? 0 : -1, -2, row ? 1 : 0);
    if (row && parent.getChildCount() > 0) p.leftMargin = dp(gap);
    else if (!row) p.topMargin = dp(gap);
    parent.addView(v, p);
  }

  LinearLayout group(LinearLayout parent, boolean row) {
    LinearLayout l = layout(row);
    add(parent, l, 12);
    return l;
  }

  LinearLayout card(LinearLayout p) {
    LinearLayout c = group(p, false);
    paint(c, SURFACE, 18);
    pad(c, 16, 14);
    return c;
  }

  void tint(TextView view, Tone tone) {
    Appearance.Binding.of(view).text = tone;
    view.setTextColor(theme.color(tone));
  }

  TextView text(LinearLayout p, String value, int size, Tone color, boolean bold) {
    TextView t = new TextView(this);
    t.setText(value);
    t.setTextSize(size);
    tint(t, color);
    if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
    t.setLineSpacing(dp(2), 1);
    add(p, t, 4);
    return t;
  }

  TextView note(LinearLayout p, String value) {
    return text(p, value, 14, MUTED, false);
  }

  void read(LinearLayout p, String value) {
    if (!value.isEmpty()) text(p, value, 16, INK, false).setTextIsSelectable(true);
  }

  TextView button(LinearLayout p, String label, boolean primary, Runnable run) {
    TextView b = new Button(this);
    b.setAllCaps(false);
    b.setText(label);
    b.setTextSize(15);
    tint(b, primary ? ON_ACCENT : ACCENT);
    b.setGravity(Gravity.CENTER);
    b.setMinWidth(0);
    b.setMinimumWidth(0);
    b.setMinimumHeight(dp(48));
    pad(b, 6, 9);
    paint(b, primary ? ACCENT : SOFT, 13);
    b.setOnClickListener(v -> run.run());
    add(p, b, 8);
    return b;
  }

  EditText input(LinearLayout p, String hint, String value, int lines) {
    EditText e = new EditText(this);
    e.setHint(hint);
    e.setText(value);
    e.setTextSize(16);
    Appearance.Binding.of(e).text = INK;
    Appearance.Binding.of(e).apply(e, theme);
    e.setGravity(Gravity.TOP | Gravity.START);
    e.setMinLines(lines);
    e.setMaxLines(Math.max(7, lines));
    if (lines == 1) e.setSingleLine();
    paint(e, FIELD, 12);
    pad(e, 12, 12);
    add(p, e, 10);
    return e;
  }

  void say(String s) {
    Toast.makeText(this, s, Toast.LENGTH_LONG).show();
  }

  public void onCreate(Bundle saved) {
    super.onCreate(saved);
    vault = new Vault(this);
    prefs = getSharedPreferences("selection", MODE_PRIVATE);
    cm = getSystemService(ConnectivityManager.class);
    cm.registerDefaultNetworkCallback(network);
    theme = Appearance.current(this);
    root = layout(false);
    root.setFitsSystemWindows(true);
    LinearLayout header = layout(false);
    pad(header, 20, 10);
    root.addView(header, -1, -2);
    LinearLayout title = layout(true);
    header.addView(title, -1, -2);
    heading = text(title, "", 26, INK, true);
    TextView picker = button(title, "主题", false, () -> Appearance.choose(this));
    picker.setContentDescription("界面主题");
    LinearLayout.LayoutParams size = new LinearLayout.LayoutParams(-2, -2);
    size.leftMargin = dp(8);
    picker.setLayoutParams(size);
    pad(picker, 16, 8);
    state = note(header, "");
    state.setOnClickListener(v -> go(3));
    notice = text(header, "", 14, WARNING, false);
    notice.setVisibility(View.GONE);
    scroll = new ScrollView(this);
    scroll.setFillViewport(true);
    root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
    page = layout(false);
    page.setGravity(Gravity.CENTER_HORIZONTAL);
    scroll.addView(page, -1, -2);
    nav = layout(true);

    pad(nav, 10, 9);
    root.addView(nav, -1, -2);
    setContentView(root);
    applyAppearance();
    String key = prefs.getString("active", "");
    if (!key.isEmpty())
      try {
        select(new Link(new JSONObject(vault.read(key))));
      } catch (Exception e) {
        say("读取配对失败，请解锁后重试");
      }
    tab = link == null ? 3 : 0;
    render();
    share(getIntent());
  }

  void applyAppearance() {
    theme = Appearance.current(this);
    Appearance.window(this, theme);
    root.setBackgroundColor(theme.color(PAGE));
    nav.setBackgroundColor(theme.color(SURFACE));
    Appearance.refresh(root, theme);
  }

  @Override
  public void onConfigurationChanged(Configuration config) {
    super.onConfigurationChanged(config);
    if (Appearance.current(this) != theme) applyAppearance();
  }

  protected void onResume() {
    super.onResume();
    active = true;
    timer.run();
  }

  protected void onPause() {
    cache();
    active = false;
    ui.removeCallbacks(timer);
    super.onPause();
  }

  protected void onDestroy() {
    cancelPair = true;
    cm.unregisterNetworkCallback(network);
    worker.shutdownNow();
    super.onDestroy();
  }

  void cache() {
    if (editor == null || link == null) return;
    String value = editor.getText().toString();
    if (tab == 0) draft = value;
    else if (tab == 1) query = value;
    else if (tab == 2) question = value;
    if (tab == 0 || tab == 2)
      prefs.edit().putString(link.key() + "/" + tab + "/" + chat, value).apply();
  }

  void select(Link l) {
    pendingFiles.clear();
    link = l;
    queue = l == null ? null : new Outbox(getNoBackupFilesDir(), l);
    editor = null;
    query = chat = item = question = "";
    files = new JSONArray();
    chatFiles = new JSONArray();
    draft = l == null ? "" : prefs.getString(l.key() + "/0/", "");
    prefs.edit().putString("active", l == null ? "" : l.key()).apply();
  }

  boolean blocked() {
    if (busy) {
      say("请等待当前操作完成");
      return true;
    }
    return false;
  }

  void go(int target) {
    if (blocked()) return;
    cache();
    tab = link == null ? 3 : target;
    item = chat = "";
    editor = null;
    render();
  }

  public void onBackPressed() {
    if (busy) return;
    if (!item.isEmpty()) {
      item = "";
      render();
    } else if (!chat.isEmpty()) go(2);
    else if (tab != 0 && link != null) go(0);
    else moveTaskToBack(true);
  }

  void status() {
    state.setText(
        link == null
            ? "连接你的电脑，随身使用知识库"
            : (link.online ? "●  " + link.route() : "○  离线")
                + "   ·   "
                + link.name()
                + (queue.list().length > 0 ? "   ·   待发送 " + queue.list().length : ""));
    tint(state, link != null && link.online ? ACCENT : MUTED);
  }

  void warn(String message) {
    notice.setText(message);
    notice.setVisibility(message.isEmpty() ? View.GONE : View.VISIBLE);
  }

  void render() {
    epoch++;
    editor = null;
    page.removeAllViews();
    nav.removeAllViews();
    warn("");
    status();
    heading.setText(item.isEmpty() ? tabs[tab] : "资料详情");
    nav.setVisibility(link == null ? View.GONE : View.VISIBLE);
    for (int i = 0; i < 4; i++) {
      int n = i;
      TextView b = button(nav, tabs[i], i == tab, () -> go(n));
      if (i != tab) paint(b, SURFACE, 12);
    }
    LinearLayout main = layout(false);
    pad(main, 16, 4);
    main.setPadding(dp(16), 0, dp(16), dp(30));
    page.addView(main, -1, -2);
    main.addOnLayoutChangeListener(
        (v, left, top, right, bottom, ol, ot, or, ob) -> {
          int x = Math.max(dp(16), (page.getWidth() - dp(708)) / 2);
          if (v.getPaddingLeft() != x) v.setPadding(x, 0, x, dp(30));
        });
    body = main;
    scroll.scrollTo(0, 0);
    if (!item.isEmpty()) detail();
    else if (tab == 3) devices();
    else if (tab == 0) capture();
    else if (tab == 1) library();
    else if (chat.isEmpty()) chats();
    else conversation();
  }

  interface Job {
    Runnable run() throws Exception;
  }

  String error(Exception e) {
    return e instanceof IOException && e.getMessage() != null
        ? e.getMessage()
        : "操作失败，请检查配对信息或重新连接";
  }

  void task(boolean lock, Job job) {
    if (lock && blocked()) return;
    if (lock) {
      busy = true;
      warn("");
      state.setText("正在处理…");
    }
    int version = epoch;
    worker.execute(
        () -> {
          try {
            Runnable done = job.run();
            ui.post(
                () -> {
                  if (isDestroyed()) return;
                  if (lock) busy = false;
                  if (version == epoch) {
                    status();
                    done.run();
                  }
                });
          } catch (Exception e) {
            ui.post(
                () -> {
                  if (isDestroyed()) return;
                  if (lock) busy = false;
                  if (version == epoch) {
                    status();
                    warn(error(e));
                  }
                });
          }
        });
  }

  void check() {
    if (!active || link == null || busy || checking || isDestroyed()) return;
    Link l = link;
    Outbox q = queue;
    boolean force = roamed;
    roamed = false;
    checking = true;
    worker.execute(
        () -> {
          boolean was = l.online;
          int previous = q.list().length;
          String failure = "";
          try {
            String old = l.info.toString();
            l.refresh(force);
            if (!old.equals(l.info.toString())) vault.save(l.key(), l.info.toString());
            q.flush(l);
          } catch (Exception e) {
            failure = error(e);
            if (e instanceof Rejected && failure.contains("未配对")) l.online = false;
          }
          String msg = failure;
          ui.post(
              () -> {
                checking = false;
                if (isDestroyed() || l != link) return;
                if (roamed) ui.post(this::check);
                status();
                if (!busy && (previous != q.list().length || !was && l.online)) {
                  cache();
                  render();
                }
                if (!msg.isEmpty() && !busy) warn(msg);
              });
        });
  }

  boolean hasAttachments() {
    if (files.length() > 0) return true;
    for (JSONArray a : pendingFiles.values()) if (a.length() > 0) return true;
    return false;
  }

  void devices() {
    LinearLayout c = card(body);
    text(c, link == null ? "配对知识秘书" : link.name(), 20, INK, true);
    note(c, "电脑端打开「设置 → 手机连接」，开启后扫描二维码，在电脑上核对六位数字并批准。");
    button(c, link == null ? "扫描二维码" : "扫码添加电脑", true, this::scan);
    button(c, "从图片识别配对码", false, () -> pick(12, "image/*"));
    if (Build.VERSION.SDK_INT >= 30 && usbFile() != null && usbFile().isFile())
      button(c, "从 USB 导入配对码", false, this::importUsb);
    note(c, "外出访问请在两端开启 Tailscale，并先连接一次。电脑需保持唤醒，配对码请勿转发。");
    if (link != null) {
      LinearLayout r = group(c, true);
      button(
          r,
          "重新连接",
          false,
          () -> {
            roamed = true;
            check();
          });
      button(r, "隐私与 AI", false, this::privacy);
    }
    for (String key : vault.pins()) {
      try {
        Link saved = new Link(new JSONObject(vault.read(key)));
        LinearLayout box = card(body);
        text(box, saved.name(), 17, INK, true);
        note(
            box,
            saved.info.optJSONArray("urls") != null
                    && saved
                        .info
                        .optJSONArray("urls")
                        .toString()
                        .matches(".*(100\\.[0-9]+\\.|fd7a:115c:a1e0:).*")
                ? "已保存远程候选地址"
                : "已保存配对");
        LinearLayout row = group(box, true);
        button(
            row,
            link != null && key.equals(link.key()) ? "当前电脑" : "切换",
            false,
            () -> {
              if (blocked() || checking) return;
              if (hasAttachments()) {
                say("请先发送或移除附件");
                return;
              }
              select(saved);
              go(0);
              check();
            });
        button(
            row,
            "移除",
            false,
            () -> {
              if (blocked() || checking) return;
              if (hasAttachments()) {
                say("请先发送或移除附件");
                return;
              }
              Appearance.dialog(this, theme)
                  .setTitle("移除此电脑？")
                  .setMessage("只移除手机上的配对，电脑授权需在电脑端撤销。草稿和待发送内容保留。")
                  .setNegativeButton("取消", null)
                  .setPositiveButton(
                      "移除",
                      (d, i) -> {
                        vault.remove(key);
                        GroupSearch.forget(this,key);
                        if (link != null && link.key().equals(key)) select(null);
                        go(3);
                      })
                  .show();
            });
      } catch (Exception e) {
        note(body, "无法读取已保存的电脑");
      }
    }
  }

  void privacy() {
    Link l = link;
    task(
        true,
        () -> {
          JSONObject p = l.call("/model-privacy", null);
          return () -> {
            LinearLayout form = layout(false);
            pad(form, 20, 10);
            read(form, p.optString("destination") + "  " + p.optString("model"));
            note(form, "授权后，电脑可将问题、相关资料或待整理内容发送到上述模型服务。更换服务后需重新授权。");
            AlertDialog dialog =
                Appearance.dialog(this, theme)
                    .setTitle("隐私与 AI")
                    .setView(form)
                    .setNegativeButton("关闭", null)
                    .create();
            for (String scope : new String[] {"chat", "summary"}) {
              boolean granted =
                  p.optBoolean(scope.equals("chat") ? "approved" : "summary_approved");
              button(
                  form,
                  (granted ? "撤销" : "允许") + (scope.equals("chat") ? "问答授权" : "自动摘要授权"),
                  false,
                  () -> {
                    dialog.dismiss();
                    task(
                        true,
                        () -> {
                          l.call(
                              "/model-privacy",
                              obj(
                                  "scope",
                                  scope,
                                  "approved",
                                  !granted,
                                  "fingerprint",
                                  p.getString("fingerprint")));
                          return () -> {
                            say("授权已更新");
                            check();
                          };
                        });
                  });
            }
            dialog.show();
          };
        });
  }

  private File usbFile() {
    File folder = getExternalFilesDir(null);
    return folder == null ? null : new File(folder, "pair-once.png");
  }

  private void importUsb() {
    File file = usbFile();
    if (file == null || !file.isFile()) return;
    task(
        true,
        () -> {
          try {
            if (file.length() > 1024 * 1024
                || System.currentTimeMillis() - file.lastModified() > 300000)
              throw new IOException("配对码已失效，请重新导入");
            BitmapFactory.Options bounds = new BitmapFactory.Options();
            bounds.inJustDecodeBounds = true;
            BitmapFactory.decodeFile(file.getPath(), bounds);
            if (bounds.outWidth < 1
                || bounds.outWidth > 2048
                || bounds.outWidth != bounds.outHeight) throw new IOException("配对图片格式错误");
            return decodeImage(BitmapFactory.decodeFile(file.getPath()));
          } finally {
            file.delete();
          }
        });
  }

  void scan() {
    if (blocked()) return;
    if (checkSelfPermission(android.Manifest.permission.CAMERA)
        != PackageManager.PERMISSION_GRANTED)
      requestPermissions(new String[] {android.Manifest.permission.CAMERA}, 1);
    else startActivityForResult(new Intent(this, Scanner.class), 11);
  }

  public void onRequestPermissionsResult(int code, String[] p, int[] results) {
    if (results.length > 0 && results[0] == 0) scan();
    else say("请允许相机权限，或从图片识别二维码");
  }

  void pair(String code) {
    if (hasAttachments()) {
      say("请先发送或移除草稿中的附件");
      return;
    }
    cancelPair = false;
    AlertDialog dialog =
        Appearance.dialog(this, theme)
            .setTitle("正在验证电脑身份")
            .setMessage("正在连接…")
            .setCancelable(false)
            .setNegativeButton("取消", (d, i) -> cancelPair = true)
            .create();
    dialog.show();
    task(
        true,
        () -> {
          try {
            Link l = Link.invitation(code);
            android.util.Log.i("SecretaryQR", "Invitation parsed");
            l.discover();
            android.util.Log.i("SecretaryQR", "TLS verified");
            if (Arrays.asList(vault.pins()).contains(l.key())) {
              Link saved = new Link(new JSONObject(vault.read(l.key())));
              saved.base = l.base;
              saved.info.put("urls", l.info.optJSONArray("urls"));
              try {
                saved.refresh(true);
                vault.save(saved.key(), saved.info.toString());
                return () -> {
                  select(saved);
                  go(0);
                  check();
                  say("已恢复连接");
                };
              } catch (Link.Rejected rejected) {
                if (!rejected.getMessage().contains("未配对")) throw rejected;
              }
            }
            if (cancelPair) return () -> {};
            JSONObject invite =
                l.call(
                    "/pair",
                    obj(
                        "name",
                        Build.MODEL,
                        "credential",
                        l.token,
                        "secret",
                        l.info.remove("secret")));
            l.verify(invite);
            android.util.Log.i("SecretaryQR", "Awaiting approval");
            String digits = invite.getString("code");
            ui.post(
                () -> {
                  dialog.setTitle("核对码   " + digits);
                  dialog.setMessage("请在电脑上确认数字一致，再允许配对。");
                });
            for (int i = 0; i < 150 && !cancelPair; i++) {
              Thread.sleep(1800);
              if (cancelPair) break;
              JSONObject p = l.call("/pair/status", null);
              if (p.optBoolean("approved")) {
                l.verify(p);
                l.refresh(false);
                if (cancelPair) break;
                vault.save(l.key(), l.info.toString());
                return () -> {
                  select(l);
                  go(0);
                  check();
                  say("已连接 " + l.name());
                };
              }
            }
            return () -> say(cancelPair ? "配对已取消" : "配对超时，请刷新二维码");
          } finally {
            ui.post(dialog::dismiss);
          }
        });
  }

  void pick(int code, String mime) {
    if (blocked()) return;
    Intent i =
        new Intent(Intent.ACTION_OPEN_DOCUMENT)
            .addCategory(Intent.CATEGORY_OPENABLE)
            .setType(mime)
            .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, code == 13 || code == 14);
    startActivityForResult(i, code);
  }

  private Runnable decodeImage(Bitmap image) throws IOException {
    if (image == null) throw new IOException("无法读取图片");
    int w = image.getWidth(), h = image.getHeight();
    int[] pixels = new int[w * h];
    image.getPixels(pixels, 0, w, 0, 0, w, h);
    RGBLuminanceSource source = new RGBLuminanceSource(w, h, pixels);
    for (int pass = 0; pass < 4; pass++) {
      String raw = PairingQr.decode(source, pass);
      if (raw != null) return () -> pair(raw);
    }
    String fallback = new NativeQr().decode(source);
    if (fallback != null) return () -> pair(fallback);
    throw new IOException("未识别到二维码，请选择包含完整配对码的清晰图片");
  }

  protected void onActivityResult(int code, int result, Intent data) {
    super.onActivityResult(code, result, data);
    if (result != RESULT_OK || data == null) return;
    Uri uri = data.getData();
    if (code == 11) pair(data.getStringExtra("invite"));
    else if (code == 12)
      task(
          true,
          () -> {
            BitmapFactory.Options o = new BitmapFactory.Options();
            o.inJustDecodeBounds = true;
            try (InputStream in = getContentResolver().openInputStream(uri)) {
              BitmapFactory.decodeStream(in, null, o);
            }
            o.inJustDecodeBounds = false;
            o.inSampleSize = 1;
            while (Math.max(o.outWidth, o.outHeight) / o.inSampleSize > 2048) o.inSampleSize *= 2;
            Bitmap image;
            try (InputStream in = getContentResolver().openInputStream(uri)) {
              image = BitmapFactory.decodeStream(in, null, o);
            }
            return decodeImage(image);
          });
    else if (code == 15 && uri != null) {
      Link l = downloadSource == null ? link : downloadSource;
      downloadSource = null;
      String path = download;
      task(
          true,
          () -> {
            try (okhttp3.Response r = l.execute(path, null)) {
              if (!r.isSuccessful()) throw new IOException("下载失败，请重新连接");
              try (InputStream in = r.body().byteStream();
                  OutputStream out = getContentResolver().openOutputStream(uri, "wt")) {
                byte[] buf = new byte[32768];
                int n;
                while ((n = in.read(buf)) != -1) out.write(buf, 0, n);
              }
            }
            return () -> say("原件已保存");
          });
    } else if (code == 13 || code == 14) attach(uris(data), code == 14);
  }

  List<Uri> uris(Intent i) {
    ArrayList<Uri> result = new ArrayList<>();
    if (i.getClipData() != null) {
      for (int n = 0; n < i.getClipData().getItemCount(); n++) {
        Uri u = i.getClipData().getItemAt(n).getUri();
        if (u != null) result.add(u);
      }
    } else if (i.getData() != null) result.add(i.getData());
    else if (Intent.ACTION_SEND_MULTIPLE.equals(i.getAction())) {
      ArrayList<Uri> batch = i.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
      if (batch != null) result.addAll(batch);
    } else if (i.hasExtra(Intent.EXTRA_STREAM))
      result.add(i.getParcelableExtra(Intent.EXTRA_STREAM));
    return result;
  }

  protected void onNewIntent(Intent i) {
    super.onNewIntent(i);
    share(i);
  }

  void share(Intent i) {
    if (!Intent.ACTION_SEND.equals(i.getAction())
        && !Intent.ACTION_SEND_MULTIPLE.equals(i.getAction())) return;
    if (link == null || busy) {
      say("请先连接电脑并完成当前操作，再分享");
      return;
    }
    cache();
    go(0);
    CharSequence shared = i.getCharSequenceExtra(Intent.EXTRA_TEXT);
    if (shared != null) {
      draft = (draft + "\n" + shared).trim();
      editor.setText(draft);
    }
    List<Uri> list = uris(i);
    if (!list.isEmpty()) attach(list, false);
  }

  void attach(List<Uri> list, boolean forChat) {
    JSONArray current = forChat ? chatFiles : files;
    task(
        true,
        () -> {
          if (current.length() + list.size() > 8) throw new IOException("一次最多 8 个文件");
          JSONArray next = new JSONArray();
          int remaining = LIMIT;
          for (int i = 0; i < current.length(); i++) {
            next.put(current.get(i));
            remaining -= Base64.decode(current.getJSONObject(i).getString("data"), 0).length;
          }
          for (Uri uri : list) {
            if (uri == null || !"content".equals(uri.getScheme()))
              throw new IOException("请选择系统文件选择器中的文件");
            String name = "附件";
            try (Cursor c =
                getContentResolver()
                    .query(uri, new String[] {OpenableColumns.DISPLAY_NAME}, null, null, null)) {
              if (c != null && c.moveToFirst() && !c.isNull(0)) name = c.getString(0);
            }
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            try (InputStream in = getContentResolver().openInputStream(uri)) {
              byte[] buf = new byte[32768];
              int n;
              while ((n = in.read(buf)) != -1) {
                remaining -= n;
                if (remaining < 0) throw new IOException("附件合计不能超过 10 MB");
                bytes.write(buf, 0, n);
              }
            }
            if (bytes.size() == 0) throw new IOException("不支持空文件");
            next.put(
                obj(
                    "name",
                    name.replace('/', '_').replace('\\', '_'),
                    "data",
                    Base64.encodeToString(bytes.toByteArray(), Base64.NO_WRAP)));
          }
          return () -> {
            cache();
            if (forChat) {
              chatFiles = next;
              pendingFiles.put(chat, next);
            } else files = next;
            render();
          };
        });
  }

  void composer(LinearLayout parent, boolean talk) {
    editor =
        input(parent, talk ? "向知识库提问…" : "记下想法，或粘贴网页链接…", talk ? question : draft, talk ? 2 : 5);
    JSONArray a = talk ? chatFiles : files;
    for (int i = 0; i < a.length(); i++) {
      int index = i;
      button(
          parent,
          a.optJSONObject(i).optString("name") + "    ×",
          false,
          () -> {
            if (!blocked()) {
              cache();
              a.remove(index);
              render();
            }
          });
    }
    LinearLayout r = group(parent, true);
    button(r, "＋ 附件", false, () -> pick(talk ? 14 : 13, "*/*"));
    button(r, talk ? "发送" : "保存到知识库", true, () -> send(talk));
    note(parent, "可选图片或文件，最多 8 个，合计 10 MB");
  }

  void send(boolean talk) {
    if (blocked()) return;
    cache();
    String value = (talk ? question : draft).trim();
    JSONArray a = talk ? chatFiles : files;
    if (value.isEmpty() && a.length() == 0) {
      say("请输入内容或添加附件");
      return;
    }
    if (!talk && value.length() > 100000) {
      say("请将长文本保存为附件");
      return;
    }
    if (talk && value.length() > 4000) {
      say("提问最多 4000 字");
      return;
    }
    boolean url = !talk && a.length() == 0 && value.matches("https?://[^\\s]+");
    JSONObject content =
        obj(url ? "url" : "text", value, "attachments", a.length() == 0 ? null : a);
    String path =
        talk
            ? (a.length() > 0 ? "/privacy-v2" : "/privacy-v1") + chatPath() + "/messages"
            : "/privacy-v1/ingest";
    Outbox q = queue;
    Link l = link;
    EditText field = editor;
    field.setEnabled(false);
    task(
        true,
        () -> {
          try {
            q.put(path, talk ? content : obj("content", content));
          } catch (Exception e) {
            ui.post(() -> field.setEnabled(true));
            throw e;
          }
          String result = "";
          try {
            if (!l.online) l.refresh(false);
            q.flush(l);
          } catch (Exception e) {
            result = "已保留在待发送中。" + error(e);
          }
          String message = result;
          return () -> {
            field.setText("");
            cache();
            if (talk) {
              pendingFiles.remove(chat);
              chatFiles = new JSONArray();
            } else files = new JSONArray();
            render();
            if (message.isEmpty()) say(talk ? "已发送" : "已归档");
            else warn(message);
          };
        });
  }

  void capture() {
    LinearLayout c = card(body);
    text(c, "快速归档", 18, INK, true);
    composer(c, false);
    if (queue.list().length > 0) {
      LinearLayout pending = card(body);
      text(pending, "待发送  ·  " + queue.list().length, 17, INK, true);
      note(pending, "连接恢复后自动重试。涉及 AI 的请求请先在「连接」中确认授权。");
      button(pending, "立即重试", false, this::check);
      for (File file : queue.list()) {
        button(
            pending,
            "取消待发 · "
                + android.text.format.DateFormat.format("MM-dd HH:mm:ss", file.lastModified()),
            false,
            () -> {
              Appearance.dialog(this, theme)
                  .setTitle("取消这条待发送内容？")
                  .setMessage("将删除手机上的待发送副本，无法撤回电脑已收到的内容。")
                  .setNegativeButton("保留", null)
                  .setPositiveButton(
                      "删除副本",
                      (dialog, which) -> {
                        if (busy || checking) {
                          say("正在尝试发送，请稍后重试");
                          return;
                        }
                        new android.util.AtomicFile(file).delete();
                        cache();
                        render();
                      })
                  .show();
            });
      }
    }
    text(body, "最近归档", 18, INK, true);
    Link l = link;
    LinearLayout p = body;
    if (l.online)
      task(
          false,
          () -> {
            JSONArray records = l.call("/captures", null).getJSONArray("captures");
            return () -> records(p, records);
          });
    else note(p, "可离线保存，连接后自动发送");
  }

  void records(LinearLayout p, JSONArray results) {
    if (results.length() == 0) note(p, "暂无资料");
    for (int i = 0; i < results.length(); i++) {
      JSONObject record = results.optJSONObject(i);
      LinearLayout c = card(p);
      text(c, record.optString("title"), 17, INK, true);
      String desc = record.optString("summary", record.optString("message"));
      if (!desc.isEmpty()) {
        TextView preview = note(c, desc);
        preview.setMaxLines(3);
        preview.setEllipsize(TextUtils.TruncateAt.END);
      }
      String stage = record.optString("stage");
      note(
          c,
          stage.isEmpty()
              ? record.optString("created").split("T")[0] + "    查看详情 ›"
              : stage.equals("processing")
                  ? "整理中"
                  : stage.equals("ready") ? "已整理" : stage.equals("error") ? "整理失败" : "已归档");
      c.setOnClickListener(v -> open(record.optString("id")));
    }
  }

  void open(String id) {
    if (blocked() || !id.matches("[a-f0-9]{32}")) return;
    cache();
    item = id;
    render();
  }

  void library() {
    LinearLayout box = card(body);
    button(box, "联合检索", false, () -> new GroupSearch(this).show());
    editor = input(box, "搜索标题、正文或标签", query, 1);
    button(
        box,
        "搜索",
        true,
        () -> {
          cache();
          render();
        });
    editor.setOnEditorActionListener(
        (v, a, e) -> {
          cache();
          render();
          return true;
        });
    Link l = link;
    String key = query;
    LinearLayout p = body;
    task(
        false,
        () -> {
          JSONArray items = l.call("/items?q=" + Uri.encode(key), null).getJSONArray("items");
          return () -> records(p, items);
        });
  }

  void detail() {
    Link l = link;
    String path = "/items/" + item;
    LinearLayout p = body;
    button(p, "‹ 返回", false, this::onBackPressed);
    task(
        false,
        () -> {
          JSONObject record = l.call(path, null).getJSONObject("item");
          return () -> {
            LinearLayout box = card(p);
            text(box, record.optString("title"), 21, INK, true);
            JSONArray tags = record.optJSONArray("tags");
            StringBuilder joined = new StringBuilder();
            if (tags != null)
              for (int i = 0; i < tags.length(); i++) {
                if (i > 0) joined.append("，");
                joined.append(tags.optString(i));
              }
            note(box, joined.toString());
            read(box, record.optString("summary"));
            button(box, "编辑标题与标签", false, () -> edit(record, joined.toString()));
            String url = record.optString("url");
            if (url.matches("https?://.+"))
              button(
                  box,
                  "打开原始链接",
                  false,
                  () -> {
                    try {
                      startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                    } catch (Exception ex) {
                      say("没有可用的浏览器");
                    }
                  });
            JSONArray attachments = record.optJSONArray("attachments");
            if (attachments != null)
              for (int i = 0; i < attachments.length(); i++) {
                JSONObject file = attachments.optJSONObject(i);
                String route = file.optString("path");
                if (!route.startsWith(path + "/files/")) continue;
                button(
                    box,
                    "保存原件 · " + file.optString("name"),
                    false,
                    () -> {
                      downloadSource = null;
                      download = route;
                      startActivityForResult(
                          new Intent(Intent.ACTION_CREATE_DOCUMENT)
                              .setType("application/octet-stream")
                              .putExtra(Intent.EXTRA_TITLE, file.optString("name")),
                          15);
                    });
              }
            if (!record.optString("text").isEmpty()) read(card(p), record.optString("text"));
          };
        });
  }

  void edit(JSONObject record, String tags) {
    LinearLayout form = layout(false);
    pad(form, 20, 12);
    EditText title = input(form, "标题", record.optString("title"), 1);
    EditText labels = input(form, "标签，用逗号分隔", tags, 1);
    AlertDialog dialog =
        Appearance.dialog(this, theme)
            .setTitle("编辑资料")
            .setView(form)
            .setNegativeButton("取消", null)
            .setPositiveButton("保存", null)
            .show();
    dialog
        .getButton(-1)
        .setOnClickListener(
            v -> {
              String name = title.getText().toString();
              JSONArray a = new JSONArray();
              for (String t : labels.getText().toString().split("[,，]"))
                if (!t.trim().isEmpty()) a.put(t.trim());
              Link l = link;
              task(
                  true,
                  () -> {
                    try {
                      l.call(
                          "/items/" + record.getString("id") + "/metadata",
                          obj("title", name, "tags", a, "expected_updated", record.get("updated")));
                    } catch (Exception ex) {
                      return () -> title.setError(error(ex));
                    }
                    return () -> {
                      dialog.dismiss();
                      render();
                    };
                  });
            });
  }

  String chatPath() {
    return "/chats/" + Uri.encode(chat);
  }

  void enter(String id) {
    if (blocked()) return;
    chat = id;
    chatFiles = pendingFiles.containsKey(id) ? pendingFiles.get(id) : new JSONArray();
    question = prefs.getString(link.key() + "/2/" + id, "");
    render();
  }

  void chats() {
    LinearLayout p = body;
    Link l = link;
    button(
        p,
        "＋ 新对话",
        true,
        () ->
            task(
                true,
                () -> {
                  String id = l.call("/chats", obj("request_id", uuid())).getString("chat_id");
                  return () -> enter(id);
                }));
    note(p, "与电脑共享对话记录。首次提问请在「连接 → 隐私与 AI」确认模型服务。");
    task(
        false,
        () -> {
          JSONArray list = l.call("/chats", null).getJSONArray("conversations");
          return () -> {
            for (int i = 0; i < list.length(); i++) {
              JSONObject row = list.optJSONObject(i);
              LinearLayout c = card(p);
              text(c, row.optString("title", "新对话"), 17, INK, true);
              if (row.optBoolean("running")) note(c, "回答中…");
              c.setOnClickListener(v -> enter(row.optString("id")));
            }
          };
        });
  }

  void conversation() {
    LinearLayout tools = group(body, true);
    button(tools, "‹ 全部对话", false, () -> go(2));
    button(
        tools,
        "刷新",
        false,
        () -> {
          if (!blocked()) {
            cache();
            render();
          }
        });
    LinearLayout messages = group(body, false);
    composer(card(body), true);
    poll(messages, epoch, true);
  }

  void poll(LinearLayout messages, int version, boolean initial) {
    if (version != epoch || isDestroyed()) return;
    Link l = link;
    String path = chatPath();
    task(
        false,
        () -> {
          JSONObject d = l.call(path, null);
          JSONArray rows = d.getJSONArray("messages");
          return () -> {
            messages.removeAllViews();
            boolean running = d.has("progress");
            for (int i = 0; i < rows.length(); i++) {
              JSONObject row = rows.optJSONObject(i);
              boolean user = "user".equals(row.optString("role"));
              boolean pending =
                  row.optBoolean("pending") || "running".equals(row.optString("requestState"));
              running |= pending;
              LinearLayout box = card(messages);
              if (user) paint(box, SOFT, 16);
              text(box, user ? "我" : "知识秘书", 14, ACCENT, true);
              read(box, row.optString("text"));
              if (pending) {
                JSONObject progress = d.optJSONObject("progress");
                note(
                    box,
                    progress == null
                        ? "回答中…"
                        : progress.optString("stage") + " " + progress.optString("partial"));
              }
              JSONArray sources = row.optJSONArray("sources");
              if (sources != null)
                for (int j = 0; j < sources.length(); j++) {
                  JSONObject source = sources.optJSONObject(j);
                  button(
                      box,
                      "引用 · " + source.optString("title"),
                      false,
                      () -> open(source.optString("item_id")));
                }
            }
            if (initial)
              scroll.post(
                  () -> {
                    if (epoch == version) scroll.fullScroll(View.FOCUS_DOWN);
                  });
            if (running)
              ui.postDelayed(
                  () -> {
                    if (active) poll(messages, version, false);
                  },
                  2000);
          };
        });
  }
}
