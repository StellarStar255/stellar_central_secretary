package io.github.stellarstar255.secretary.android;

import static io.github.stellarstar255.secretary.android.Appearance.Tone.*;
import static io.github.stellarstar255.secretary.android.Link.*;

import android.app.*;
import android.content.res.Configuration;
import android.graphics.Color;
import android.os.Bundle;
import io.github.stellarstar255.secretary.android.Appearance.Theme;
import io.github.stellarstar255.secretary.android.Appearance.Tone;
import java.io.*;
import org.json.*;

public final class Checks extends Instrumentation {
  public void onCreate(Bundle args) {
    super.onCreate(args);
    start();
  }

  static void require(boolean ok) {
    if (!ok) throw new AssertionError();
  }

  static void checkThemes() {
    Configuration config = new Configuration();
    config.uiMode = Configuration.UI_MODE_NIGHT_YES;
    require(Theme.SYSTEM.resolve(config) == Theme.NIGHT);
    for (Theme theme : Theme.values()) {
      if (theme == Theme.SYSTEM) continue;
      require(theme.resolve(config) == theme);
      for (Tone[] pair :
          new Tone[][] {
            {INK, PAGE},
            {INK, SURFACE},
            {INK, FIELD},
            {INK, SOFT},
            {MUTED, PAGE},
            {MUTED, SURFACE},
            {MUTED, FIELD},
            {ACCENT, PAGE},
            {ACCENT, SURFACE},
            {ACCENT, SOFT},
            {ON_ACCENT, ACCENT},
            {WARNING, PAGE}
          }) {
        double a = Color.luminance(theme.color(pair[0])) + 0.05;
        double b = Color.luminance(theme.color(pair[1])) + 0.05;
        require(Math.max(a, b) / Math.min(a, b) >= 4.5);
      }
    }
    config.uiMode = Configuration.UI_MODE_NIGHT_NO;
    require(Theme.SYSTEM.resolve(config) == Theme.MINT);
  }

  public void onStart() {
    Bundle result = new Bundle();
    try {
      checkThemes();
      String base = "https://192.168.1.21:8769";
      String a = "https://100.64.10.1:8769", b = "https://[fd7a:115c:a1e0::9]:8769";
      for (String host : new String[] {a, b, "https://100.127.255.254:8769"})
        require(tail(address(host, 8769).host()));
      for (String bad :
          new String[] {
            "http://192.168.1.21:8769",
            "https://100.128.0.1:8769",
            "https://100.63.2.1:8769",
            base + "/extra",
            base + "?query",
            base + "#fragment",
            "https://100.64.0.1.example.invalid:8769",
            "https://192.168.1.21:443",
            "https://[fd00::2]:8769"
          }) {
        try {
          address(bad, 8769);
          throw new AssertionError("Unexpected address accepted");
        } catch (IOException expected) {
        }
      }
      JSONObject code =
          obj(
              "v",
              1,
              "url",
              base,
              "urls",
              new JSONArray().put(a).put(b).put(base),
              "name",
              "Atlas",
              "secret",
              uuid(),
              "server_id",
              uuid().replace("-", ""),
              "fingerprint",
              new String(new char[64]).replace((char) 0, 'a'));
      Link link = invitation(code.toString());
      require(link.routes(link.info.getJSONArray("urls")).size() == 3);
      link.info.remove("secret");
      Vault vault = new Vault(getTargetContext());
      vault.save(link.key(), link.info.toString());
      Link saved = new Link(new JSONObject(vault.read(link.key())));
      require(saved.token.equals(link.token) && !saved.info.has("secret"));
      vault.remove(link.key());
      Outbox queue = new Outbox(getTargetContext().getNoBackupFilesDir(), saved);
      queue.put("/privacy-v1/ingest", obj("content", obj("text", "Sample")));
      require(queue.list().length == 1);
      code.put("server_id", uuid().replace("-", ""));
      try {
        queue.flush(invitation(code.toString()));
        throw new AssertionError("Wrong computer");
      } catch (IOException expected) {
        require(expected.getMessage().contains("另一台"));
      }
      require(queue.list()[0].delete());
      result.putString("checks", "PASS");
      finish(Activity.RESULT_OK, result);
    } catch (Throwable error) {
      result.putString("failure", android.util.Log.getStackTraceString(error));
      finish(Activity.RESULT_CANCELED, result);
    }
  }
}
