package io.github.stellarstar255.secretary.android;

import static io.github.stellarstar255.secretary.android.Link.*;

import android.util.AtomicFile;
import java.io.*;
import java.util.*;
import org.json.*;

// Each entry is committed before its first attempt. A lost reply reuses the same request ID.
final class Outbox {
  final File dir;

  Outbox(File root, Link link) {
    dir = new File(root, link.key());
  }

  File[] list() {
    File[] files = dir.listFiles(f -> f.getName().endsWith(".json"));
    if (files == null) return new File[0];
    Arrays.sort(files);
    return files;
  }

  void put(String path, JSONObject body) throws Exception {
    String request = uuid();
    body.put("request_id", request);
    AtomicFile file =
        new AtomicFile(new File(dir, System.currentTimeMillis() + "-" + request + ".json"));
    FileOutputStream out = file.startWrite();
    try {
      out.write(obj("path", path, "body", body).toString().getBytes("UTF-8"));
      file.finishWrite(out);
    } catch (Exception e) {
      file.failWrite(out);
      throw e;
    }
  }

  void flush(Link link) throws Exception {
    if (!dir.getName().equals(link.key())) throw new IOException("待发送内容属于另一台电脑");
    Set<String> blocked = new HashSet<>();
    Rejected failure = null;
    for (File f : list()) {
      AtomicFile file = new AtomicFile(f);
      JSONObject entry = new JSONObject(new String(file.readFully(), "UTF-8"));
      String path = entry.getString("path");
      if (blocked.contains(path)) continue;
      try {
        link.call(path, entry.getJSONObject("body"));
        file.delete();
      } catch (Rejected rejected) {
        if (!link.online) throw rejected;
        // A conversation awaiting AI consent must not block unrelated captures.
        blocked.add(path);
        failure = rejected;
      }
    }
    if (failure != null) throw failure;
  }
}
