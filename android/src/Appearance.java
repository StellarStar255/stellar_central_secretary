package io.github.stellarstar255.secretary.android;

import static io.github.stellarstar255.secretary.android.Appearance.Tone.*;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.res.Configuration;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.view.*;
import android.widget.*;

final class Appearance {
  enum Tone {
    PAGE,
    SURFACE,
    FIELD,
    INK,
    MUTED,
    ACCENT,
    ON_ACCENT,
    SOFT,
    WARNING
  }

  enum Theme {
    SYSTEM("跟随系统"),
    MINT(
        "青竹",
        0xfff4f6f5,
        0xffffffff,
        0xfff2f6f5,
        0xff142d2b,
        0xff54706b,
        0xff086653,
        0xffffffff,
        0xffdef2ea,
        0xff9a4225),
    PAPER(
        "暖纸",
        0xfff4eee3,
        0xfffffbf3,
        0xfff6efe1,
        0xff392f27,
        0xff705d50,
        0xff914621,
        0xfffffbf3,
        0xfff7e3ce,
        0xffa13429),
    SKY(
        "晴空",
        0xffedf3fb,
        0xffffffff,
        0xfff0f5fc,
        0xff152d4a,
        0xff516780,
        0xff235ba3,
        0xffffffff,
        0xffdfebff,
        0xffa53c31),
    NIGHT(
        "深海",
        0xff101928,
        0xff1b293d,
        0xff122033,
        0xffebf2ff,
        0xffadc0d9,
        0xff95c4ff,
        0xff0a2543,
        0xff243c59,
        0xffffad99),
    GRAPHITE(
        "石墨",
        0xff16181b,
        0xff24272b,
        0xff1b1d20,
        0xfff2f3f5,
        0xffb6bdc5,
        0xffc4d2e1,
        0xff17212c,
        0xff323942,
        0xffffb39e),
    BLACK(
        "墨黑",
        0xff000000,
        0xff141414,
        0xff080808,
        0xfffaf7f0,
        0xffbcb9b2,
        0xffefc67e,
        0xff281c0a,
        0xff312719,
        0xffffa5a5);

    final String title;
    final int[] colors;

    Theme(String title, int... colors) {
      this.title = title;
      this.colors = colors;
    }

    int color(Tone role) {
      return colors[role.ordinal()];
    }

    boolean dark() {
      return android.graphics.Color.luminance(color(PAGE)) < 0.5;
    }

    Theme resolve(Configuration config) {
      if (this != SYSTEM) return this;
      return (config.uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES
          ? NIGHT
          : MINT;
    }
  }

  static Theme selection(Context context) {
    String id =
        context
            .getSharedPreferences("selection", Context.MODE_PRIVATE)
            .getString("appearance", Theme.MINT.name());
    try {
      return Theme.valueOf(id);
    } catch (IllegalArgumentException ignored) {
      return Theme.MINT;
    }
  }

  static Theme current(Context context) {
    return selection(context).resolve(context.getResources().getConfiguration());
  }

  static void window(Activity activity, Theme theme) {
    Window w = activity.getWindow();
    w.setStatusBarColor(theme.color(PAGE));
    w.setNavigationBarColor(theme.color(SURFACE));
    View decor = w.getDecorView();
    if (Build.VERSION.SDK_INT >= 29) decor.setForceDarkAllowed(false);
    if (Build.VERSION.SDK_INT >= 30 && w.getInsetsController() != null) {
      int lightBars =
          WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
              | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
      w.getInsetsController().setSystemBarsAppearance(theme.dark() ? 0 : lightBars, lightBars);
      return;
    }
    int flags = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
    decor.setSystemUiVisibility(
        (decor.getSystemUiVisibility() & ~flags) | (theme.dark() ? 0 : flags));
  }

  // Keep the roles on each live view. Recoloring should never reload data or rebuild editors.
  static final class Binding {
    Tone text, fill;

    static Binding of(View v) {
      if (v.getTag() instanceof Binding) return (Binding) v.getTag();
      Binding binding = new Binding();
      v.setTag(binding);
      return binding;
    }

    void apply(View v, Theme theme) {
      if (text != null) ((TextView) v).setTextColor(theme.color(text));
      if (fill != null) ((GradientDrawable) v.getBackground()).setColor(theme.color(fill));
      if (v instanceof EditText) {
        EditText e = (EditText) v;
        e.setHintTextColor(theme.color(MUTED));
        e.setHighlightColor((theme.color(ACCENT) & 0xffffff) | 0x4d000000);
        if (Build.VERSION.SDK_INT >= 29) {
          GradientDrawable cursor = new GradientDrawable();
          cursor.setColor(theme.color(ACCENT));
          cursor.setSize(Math.round(2 * v.getResources().getDisplayMetrics().density), -1);
          e.setTextCursorDrawable(cursor);
          if (e.isFocused() && e.isCursorVisible()) {
            e.setCursorVisible(false);
            e.setCursorVisible(true);
          }
        }
      }
    }
  }

  static void refresh(View v, Theme theme) {
    if (v.getTag() instanceof Binding) ((Binding) v.getTag()).apply(v, theme);
    if (v instanceof ViewGroup) {
      ViewGroup group = (ViewGroup) v;
      for (int i = 0; i < group.getChildCount(); i++) refresh(group.getChildAt(i), theme);
    }
  }

  static AlertDialog.Builder dialog(Activity activity, Theme theme) {
    return new AlertDialog.Builder(
        activity,
        theme.dark()
            ? android.R.style.Theme_Material_Dialog_Alert
            : android.R.style.Theme_Material_Light_Dialog_Alert) {
      @Override
      public AlertDialog create() {
        AlertDialog d = super.create();
        GradientDrawable panel = new GradientDrawable();
        panel.setColor(theme.color(SURFACE));
        float density = activity.getResources().getDisplayMetrics().density;
        panel.setCornerRadius(20 * density);
        d.getWindow()
            .setBackgroundDrawable(
                new android.graphics.drawable.InsetDrawable(panel, Math.round(12 * density)));
        d.setOnShowListener(
            ignored -> {
              for (int id :
                  new int[] {
                    AlertDialog.BUTTON_NEGATIVE,
                    AlertDialog.BUTTON_NEUTRAL,
                    AlertDialog.BUTTON_POSITIVE
                  }) {
                Button button = d.getButton(id);
                if (button != null) button.setTextColor(theme.color(ACCENT));
              }
            });
        return d;
      }
    };
  }

  static void choose(Main host) {
    Theme selected = selection(host);
    ScrollView scroll = new ScrollView(host);
    LinearLayout options = new LinearLayout(host);
    options.setOrientation(LinearLayout.VERTICAL);
    host.pad(options, 20, 8);
    scroll.addView(options);
    AlertDialog picker =
        dialog(host, host.theme)
            .setTitle("界面主题")
            .setView(scroll)
            .setNegativeButton("取消", null)
            .create();
    for (Theme choice : Theme.values()) {
      Theme preview = choice.resolve(host.getResources().getConfiguration());
      LinearLayout row = host.layout(true);
      host.add(options, row, 8);
      row.setMinimumHeight(host.dp(56));
      host.pad(row, 14, 9);
      GradientDrawable panel = new GradientDrawable();
      panel.setColor(preview.color(PAGE));
      panel.setCornerRadius(host.dp(14));
      if (choice == selected) panel.setStroke(host.dp(2), preview.color(ACCENT));
      row.setBackground(panel);
      for (Tone role : new Tone[] {ACCENT, SOFT, INK}) {
        View dot = new View(host);
        GradientDrawable shape = new GradientDrawable();
        shape.setShape(GradientDrawable.OVAL);
        shape.setColor(preview.color(role));
        dot.setBackground(shape);
        LinearLayout.LayoutParams size = new LinearLayout.LayoutParams(host.dp(13), host.dp(13));
        size.rightMargin = host.dp(4);
        row.addView(dot, size);
      }
      TextView name = new TextView(host);
      name.setText(choice.title);
      name.setTextColor(preview.color(INK));
      name.setTextSize(16);
      host.pad(name, 10, 0);
      row.addView(name, new LinearLayout.LayoutParams(0, -2, 1));
      if (choice == selected) {
        TextView tick = new TextView(host);
        tick.setText("✓");
        tick.setTextSize(20);
        tick.setTextColor(preview.color(ACCENT));
        row.addView(tick);
      }
      row.setContentDescription(choice.title + (choice == selected ? "，已选中" : ""));
      row.setSelected(choice == selected);
      row.setFocusable(true);
      row.setOnClickListener(
          v -> {
            host.cache();
            picker.dismiss();
            host.prefs.edit().putString("appearance", choice.name()).apply();
            host.applyAppearance();
          });
    }
    picker.show();
  }
}
