package io.github.stellarstar255.secretary.android;

import static io.github.stellarstar255.secretary.android.Link.*;

import android.app.*;
import android.content.*;
import android.widget.*;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;
import org.json.*;

/** Never select a different workspace, even for a file download. */
final class GroupSearch {
  final Main h;
  final SharedPreferences groups;
  final List<Link> links = new ArrayList<>();
  final ExecutorService pool = Executors.newFixedThreadPool(3);

  static final class Snapshot {
    final Object authorization;
    final JSONObject data;

    Snapshot(Object authorization, JSONObject data) {
      this.authorization = authorization;
      this.data = data;
    }
  }

  JSONObject cached(Link l, String query) {
    Snapshot old = snapshots.get(snapshotKey(l, query));
    return old != null && old.authorization == l.authorization ? old.data : null;
  }

  final Map<String, Snapshot> snapshots = new LinkedHashMap<>();
  final LinkedHashMap<CheckBox, Hit> selected = new LinkedHashMap<>();
  final Link current;
  final LinearLayout root, results, answers;
  final AlertDialog dialog;
  volatile int generation;
  String query;

  static SharedPreferences prefs(Context h) {
    return h.getSharedPreferences("libraryGroups", 0);
  }

  static void forget(Context h, String key) {
    prefs(h).edit().remove(key).apply();
  }

  String group(Link l) {
    return groups.getString(l.key(), "");
  }

  GroupSearch(Main host) {
    h = host;
    groups = prefs(h);
    current = h.link;
    for (String key : h.vault.pins())
      try {
        links.add(new Link(new JSONObject(h.vault.read(key))));
      } catch (Exception ignored) {
      }
    root = h.layout(false);
    h.pad(root, 16, 6);
    results = h.layout(false);
    answers = h.layout(false);
    ScrollView scroll = new ScrollView(h);
    scroll.addView(root);
    dialog =
        Appearance.dialog(h, h.theme)
            .setTitle("联合检索")
            .setView(scroll)
            .setNegativeButton("关闭", null)
            .create();
    dialog.setOnDismissListener(
        d -> {
          generation++;
          pool.shutdownNow();
          snapshots.clear();
        });
  }

  void show() {
    if (current != null) {
      draw();
      dialog.show();
    }
  }

  void draw() {
    generation++;
    root.removeAllViews();
    results.removeAllViews();
    answers.removeAllViews();
    selected.clear();
    snapshots.clear();
    h.note(root, "只查当前电脑所在的手机分组。点击电脑设置组名，留空取消。不会让电脑互相连接。");
    String scope = group(current);
    for (Link l : links) {
      String g = group(l);
      h.button(
          root,
          (l.key().equals(current.key()) ? "当前 · " : "")
              + l.name()
              + " · "
              + (g.isEmpty() ? "未分组" : g),
          !scope.isEmpty() && scope.equals(g),
          () -> {
            LinearLayout box = h.layout(false);
            h.pad(box, 16, 8);
            EditText field = h.input(box, "例如 家庭", g, 1);
            Appearance.dialog(h, h.theme)
                .setTitle(l.name())
                .setView(box)
                .setNegativeButton("取消", null)
                .setPositiveButton(
                    "保存",
                    (d, i) -> {
                      String value = field.getText().toString().trim();
                      if (value.length() > 40) {
                        h.say("组名最多 40 字");
                        return;
                      }
                      groups.edit().putString(l.key(), value).apply();
                      draw();
                    })
                .show();
          });
    }
    if (scope.isEmpty()) return;
    EditText keyword = h.input(root, "关键词", "", 1);
    h.button(root, "搜索 · " + scope, true, () -> search(keyword.getText().toString().trim()));
    h.add(root, results, 6);
    h.add(root, answers, 6);
  }

  interface Job {
    Runnable run() throws Exception;
  }

  void task(TextView status, Job job) {
    int v = generation;
    pool.execute(
        () -> {
          if (v != generation) return;
          Runnable result;
          try {
            result = job.run();
          } catch (Exception e) {
            result = () -> status.setText(e.getMessage() == null ? "操作失败" : e.getMessage());
          }
          Runnable callback = result;
          h.runOnUiThread(
              () -> {
                if (dialog.isShowing() && h.link == current && generation == v) callback.run();
              });
        });
  }

  String snapshotKey(Link l, String q) {
    return l.key() + "|" + q;
  }

  void search(String q) {
    if (group(current).isEmpty() || current != h.link) return;
    if (q.isEmpty() || q.length() > 200) {
      h.say("请输入 1 至 200 字的检索词");
      return;
    }
    query = q;
    generation++;
    results.removeAllViews();
    answers.removeAllViews();
    selected.clear();
    for (Link l : links)
      if (group(l).equals(group(current))) {
        LinearLayout box = h.card(results);
        h.read(box, l.name());
        TextView state = h.note(box, "正在检索…");
        String key = snapshotKey(l, q);
        Object authorization = l.authorization;
        task(
            state,
            () -> {
              try {
                l.refresh(true);
                if (authorization != l.authorization) throw new Link.Rejected("授权已变化，请重新搜索");
                JSONObject data = l.call("/federation/search", obj("query", q));
                data.getJSONArray("items");
                return () -> {
                  if (authorization != l.authorization) {
                    state.setText("授权已变化，请重新搜索");
                    return;
                  }
                  snapshots.put(key, new Snapshot(authorization, data));
                  if (snapshots.size() > 20) snapshots.remove(snapshots.keySet().iterator().next());
                  display(l, box, state, data, false);
                };
              } catch (Link.Rejected e) {
                return () -> {
                  snapshots.keySet().removeIf(k -> k.startsWith(l.key() + "|"));
                  state.setText(e.getMessage());
                };
              } catch (IOException e) {
                return () -> {
                  JSONObject old = cached(l, q);
                  if (old == null) state.setText(OFFLINE);
                  else display(l, box, state, old, true);
                };
              }
            });
      }
    EditText question = h.input(answers, "勾选在线资料后提问", "", 2);
    TextView status = h.note(answers, "");
    h.button(answers, "联合问答", true, () -> ask(question.getText().toString().trim(), status));
  }

  static class Hit {
    final Link l;
    final String id, label;

    Hit(Link link, JSONObject item) {
      l = link;
      id = item.optString("id");
      label = l.name() + " · " + item.optString("title");
    }
  }

  void display(Link l, LinearLayout box, TextView state, JSONObject data, boolean cached) {
    JSONArray hits = data.optJSONArray("items");
    state.setText(
        hits.length() + " 条" + (cached ? " · 离线快照 " + new Date(data.optLong("time") * 1000) : ""));
    for (int i = 0; i < hits.length(); i++) {
      JSONObject item = hits.optJSONObject(i);
      if (item == null) continue;
      Hit hit = new Hit(l, item);
      if (cached) h.read(box, item.optString("title"));
      else {
        CheckBox check = new CheckBox(h);
        check.setText(item.optString("title"));
        h.tint(check, Appearance.Tone.INK);
        h.add(box, check, 8);
        check.setOnCheckedChangeListener(
            (b, on) -> {
              if (on) selected.put(check, hit);
              else selected.remove(check);
            });
        h.button(box, "阅读原文和附件", false, () -> detail(hit, state));
      }
      String snippet = item.optString("snippet");
      h.note(box, snippet.isEmpty() ? item.optString("summary") : snippet);
    }
  }

  void detail(Hit hit, TextView state) {
    if (!hit.id.matches("[a-f0-9]{32}")) return;
    task(
        state,
        () -> {
          JSONObject item = hit.l.call("/items/" + hit.id, null).getJSONObject("item");
          return () -> {
            ScrollView scroll = new ScrollView(h);
            LinearLayout content = h.layout(false);
            scroll.addView(content);
            h.pad(content, 18, 8);
            JSONArray files = item.optJSONArray("attachments");
            for (int j = 0; files != null && j < files.length(); j++) {
              JSONObject file = files.optJSONObject(j);
              String path = file.optString("path"), name = file.optString("name");
              if (path.matches(
                  "/items/" + hit.id + "/files/(base|[a-f0-9]{32})/(original|[a-f0-9]{32})"))
                h.button(
                    content,
                    "保存原件 · " + name,
                    false,
                    () -> {
                      h.downloadSource = hit.l;
                      h.download = path;
                      h.startActivityForResult(
                          new Intent(Intent.ACTION_CREATE_DOCUMENT)
                              .setType("application/octet-stream")
                              .putExtra(Intent.EXTRA_TITLE, name),
                          15);
                    });
            }
            h.read(
                content,
                item.optString("text").isEmpty()
                    ? item.optString("summary")
                    : item.optString("text"));
            Appearance.dialog(h, h.theme)
                .setTitle(hit.label)
                .setView(scroll)
                .setNegativeButton("关闭", null)
                .show();
          };
        });
  }

  void ask(String question, TextView status) {
    List<Hit> refs = new ArrayList<>(selected.values());
    if (refs.isEmpty() || refs.size() > 12 || question.isEmpty() || question.length() > 2000) {
      h.say("请输入问题，并选择 1 至 12 条在线资料");
      return;
    }
    Link target = null;
    for (Link l : links) if (l.key().equals(current.key())) target = l;
    if (target == null) return;
    Link destination = target;
    String q = query;
    status.setText("正在确认模型…");
    task(
        status,
        () -> {
          JSONObject m = destination.call("/model-privacy", null);
          if (!m.optBoolean("approved")) throw new IOException("请在连接 → 隐私与 AI 确认模型服务");
          StringBuilder labels = new StringBuilder();
          for (Hit hit : refs) labels.append("\n").append(hit.label);
          return () -> {
            status.setText("");
            Appearance.dialog(h, h.theme)
                .setTitle("确认本次问答")
                .setMessage(
                    "将问题和资料片段发送到 "
                        + destination.name()
                        + " 使用 "
                        + m.optString("destination")
                        + " "
                        + m.optString("model")
                        + "？"
                        + labels)
                .setNegativeButton("取消", null)
                .setPositiveButton(
                    "发送",
                    (d, i) -> {
                      status.setText("正在整理答案…");
                      task(
                          status,
                          () -> {
                            JSONArray sources = new JSONArray();
                            for (Hit hit : refs)
                              sources.put(
                                  hit.l
                                      .call("/federation/evidence", obj("id", hit.id, "query", q))
                                      .put("source", hit.l.name()));
                            String answer =
                                destination
                                    .call(
                                        "/federation/answer",
                                        obj(
                                            "question",
                                            question,
                                            "sources",
                                            sources,
                                            "confirmed",
                                            true,
                                            "fingerprint",
                                            m.getString("fingerprint")))
                                    .getString("answer");
                            return () -> {
                              status.setText("");
                              LinearLayout box = h.card(answers);
                              h.read(box, answer);
                              int n = 0;
                              for (Hit hit : refs)
                                h.button(
                                    box,
                                    "[" + (++n) + "] " + hit.label,
                                    false,
                                    () -> detail(hit, status));
                            };
                          });
                    })
                .show();
          };
        });
  }
}
