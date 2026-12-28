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
    fixture = args == null ? null : args.getString("groupFixture");
    start();
  }

  String fixture;
  GroupSearch view;

  void checkGroup() throws Exception {
    JSONArray codes =
        new JSONArray(
            new String(android.util.Base64.decode(fixture, android.util.Base64.URL_SAFE), "UTF-8"));
    Main host =
        (Main)
            startActivitySync(
                new android.content.Intent(getTargetContext(), Main.class)
                    .addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK));
    Link[] peers = new Link[3];
    for (int i = 0; i < 3; i++) {
      Link peer = peers[i] = new Link(codes.getJSONObject(i));
      host.vault.save(peer.key(), peer.info.toString());
      GroupSearch.prefs(host).edit().putString(peer.key(), i == 2 ? "River" : "Mountain").apply();
    }
    runOnMainSync(
        () -> {
          host.select(peers[0]);
          view = new GroupSearch(host);
          view.show();
          view.search("Celestial");
        });
    int[] count = {0};
    for (int i = 0; i < 100 && count[0] < 2; i++) {
      Thread.sleep(100);
      runOnMainSync(
          () -> {
            count[0] = 0;
            for (int j = 0; j < view.results.getChildCount(); j++) {
              android.widget.LinearLayout box =
                  (android.widget.LinearLayout) view.results.getChildAt(j);
              if (box.getChildCount() > 2 && box.getChildAt(2) instanceof android.widget.CheckBox)
                count[0]++;
            }
          });
    }
    Link revoked = null, other = null;
    for (Link link : view.links) {
      if (link.key().equals(peers[1].key())) revoked = link;
      if (link.key().equals(peers[0].key())) other = link;
    }
    require(view.cached(revoked, "Celestial") != null);
    String id =
        view.cached(revoked, "Celestial").getJSONArray("items").getJSONObject(0).getString("id");
    try {
      revoked.call("/items/" + id, null);
      throw new AssertionError("revocation ignored");
    } catch (Link.Rejected expected) {
    }
    require(view.cached(revoked, "Celestial") == null && view.cached(other, "Celestial") != null);
    boolean[] success = {false};
    runOnMainSync(
        () -> {
          success[0] = count[0] == 2 && view.results.getChildCount() == 2 && host.link == peers[0];
          for (Link peer : peers) GroupSearch.forget(host, peer.key());
          view.draw();
          view.search("Celestial");
          success[0] &= view.results.getChildCount() == 0;
          view.dialog.dismiss();
          host.select(null);
          host.finish();
        });
    for (Link peer : peers) {
      host.vault.remove(peer.key());
      GroupSearch.forget(host, peer.key());
    }
    require(success[0]);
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
      if (fixture != null) checkGroup();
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
