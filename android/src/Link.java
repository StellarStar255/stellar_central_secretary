package io.github.stellarstar255.secretary.android;

import android.util.Base64;
import java.io.*;
import java.net.*;
import java.security.*;
import java.security.cert.*;
import java.util.*;
import java.util.concurrent.*;
import javax.net.ssl.*;
import okhttp3.*;
import okio.ByteString;
import org.json.*;

final class Link {
  static final int LIMIT = 10 * 1024 * 1024;
  static final String OFFLINE = "无法连接电脑，请检查局域网或两端的 Tailscale，再重试";
  final JSONObject info;
  final String pin, id, token;
  final OkHttpClient client;
  volatile String base;
  volatile boolean online;
  // Group snapshots must never survive a known revocation or failed identity check.
  volatile Object authorization = new Object();

  Rejected identityFailure() {
    authorization = new Object();
    return new Rejected("电脑身份不匹配，请检查配对");
  }

  static boolean identityFailure(Throwable error) {
    for (Throwable cause = error; cause != null; cause = cause.getCause())
      if (cause instanceof CertificateException || cause instanceof SSLPeerUnverifiedException)
        return true;
    return false;
  }

  static JSONObject obj(Object... kv) {
    JSONObject result = new JSONObject();
    try {
      for (int i = 0; i < kv.length; i += 2) result.put((String) kv[i], kv[i + 1]);
    } catch (JSONException e) {
      throw new IllegalArgumentException(e);
    }
    return result;
  }

  static String uuid() {
    return UUID.randomUUID().toString();
  }

  static boolean tail(String host) {
    return host.matches("100\\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\\..*")
        || host.startsWith("fd7a:115c:a1e0:");
  }

  static HttpUrl address(String raw, int port) throws IOException {
    HttpUrl u = HttpUrl.parse(raw);
    if (u != null
        && u.isHttps()
        && (port == 0 || u.port() == port)
        && raw.equals(u.toString().substring(0, u.toString().length() - 1))
        && u.encodedPath().equals("/")
        && u.query() == null
        && u.fragment() == null
        && u.username().isEmpty()
        && u.password().isEmpty()) {
      String h = u.host();
      if (!h.contains(":") && !android.util.Patterns.IP_ADDRESS.matcher(h).matches())
        throw new IOException("仅支持 IP 地址");
      if (h.matches("(10|192\\.168|172\\.(1[6-9]|2[0-9]|3[01])|169\\.254|127)\\.[0-9.]+")
          || h.matches("fe80:[a-f0-9:]+")
          || tail(h) && h.matches("[a-f0-9.:]+")) return u;
    }
    throw new IOException("配对地址无效，请刷新电脑上的二维码");
  }

  static Link invitation(String raw) throws Exception {
    if (raw == null || raw.length() > 16384) throw new IOException("配对码无效");
    JSONObject data = new JSONObject(raw);
    if (data.getInt("v") != 1 || !data.getString("secret").matches("[A-Za-z0-9_-]{32,128}"))
      throw new IOException("请扫描知识秘书配对码");
    byte[] random = new byte[48];
    new SecureRandom().nextBytes(random);
    data.put("credential", Base64.encodeToString(random, Base64.NO_WRAP | Base64.URL_SAFE));
    return new Link(data);
  }

  Link(JSONObject data) throws Exception {
    info = data;
    pin = data.getString("fingerprint");
    id = data.getString("server_id");
    token = data.getString("credential");
    if (!pin.matches("[0-9a-f]{64}") || !id.matches("[0-9a-f]{32}") || token.length() != 64)
      throw new IOException("配对信息不完整");
    base = data.getString("url");
    routes(data.optJSONArray("urls"));
    X509TrustManager trust =
        new X509TrustManager() {
          public X509Certificate[] getAcceptedIssuers() {
            return new X509Certificate[0];
          }

          public void checkClientTrusted(X509Certificate[] c, String a)
              throws CertificateException {
            throw new CertificateException();
          }

          public void checkServerTrusted(X509Certificate[] c, String a)
              throws CertificateException {
            if (c == null || c.length == 0 || !matches(c[0]))
              throw new CertificateException("identity");
          }
        };
    SSLContext tls = SSLContext.getInstance("TLS");
    tls.init(null, new TrustManager[] {trust}, null);
    client =
        new OkHttpClient.Builder()
            .sslSocketFactory(tls.getSocketFactory(), trust)
            .hostnameVerifier(
                (h, s) -> {
                  try {
                    return matches(s.getPeerCertificates()[0]);
                  } catch (SSLException e) {
                    return false;
                  }
                })
            .proxy(Proxy.NO_PROXY)
            .followRedirects(false)
            .followSslRedirects(false)
            .retryOnConnectionFailure(false)
            .connectTimeout(5, TimeUnit.SECONDS)
            .readTimeout(25, TimeUnit.SECONDS)
            .writeTimeout(90, TimeUnit.SECONDS)
            .build();
  }

  boolean matches(java.security.cert.Certificate cert) {
    try {
      return ByteString.of(cert.getEncoded()).sha256().hex().equals(pin);
    } catch (Exception e) {
      return false;
    }
  }

  String key() {
    return id + "-" + pin;
  }

  String name() {
    return info.optString("name", "电脑");
  }

  String route() {
    return tail(HttpUrl.parse(base).host()) ? "Tailscale" : "局域网";
  }

  Set<String> routes(JSONArray a) throws Exception {
    int port = address(base, 0).port();
    Set<String> urls = new LinkedHashSet<>();
    urls.add(base);
    if (a != null) {
      if (a.length() > 8) throw new IOException("配对地址过多");
      for (int i = 0; i < a.length(); i++) {
        String raw = a.getString(i);
        HttpUrl u = address(raw, port);
        if (!u.host().startsWith("fe80:")) urls.add(raw);
      }
    }
    return urls;
  }

  // Race only credential-free pinned requests. Never replay a write on another route.
  void discover() throws Exception {
    Set<String> urls = routes(info.optJSONArray("urls"));
    ExecutorService pool = Executors.newFixedThreadPool(urls.size());
    CompletionService<String> race = new ExecutorCompletionService<>(pool);
    List<Call> calls = new ArrayList<>();
    try {
      for (String url : urls) {
        Call call = client.newCall(new Request.Builder().url(url + "/pair/status").build());
        call.timeout().timeout(6, TimeUnit.SECONDS);
        calls.add(call);
        race.submit(
            () -> {
              try (Response r = call.execute()) {
                return r.code() == 403 || r.isSuccessful() ? url : null;
              }
            });
      }
      boolean mismatch = false;
      for (int n = urls.size(); n > 0; n--)
        try {
          String winner = race.take().get();
          if (winner != null) {
            base = winner;
            return;
          }
        } catch (ExecutionException error) {
          mismatch |= identityFailure(error);
        }
      if (mismatch) throw identityFailure();
      throw new IOException(OFFLINE);
    } finally {
      for (Call c : calls) c.cancel();
      pool.shutdownNow();
    }
  }

  void verify(JSONObject value) throws Exception {
    if (!id.equals(value.getString("server_id"))) throw identityFailure();
  }

  void refresh(boolean changed) throws Exception {
    if (changed || !online) {
      online = false;
      discover();
    }
    JSONObject status;
    try {
      status = call("/status", null);
    } catch (IOException e) {
      if (changed || e instanceof Rejected) throw e;
      discover();
      status = call("/status", null);
    }
    verify(status);
    if (status.optInt("privacy_version") < 1) throw new IOException("请更新电脑端知识秘书");
    JSONArray a = status.optJSONArray("urls");
    routes(a);
    info.put("url", base);
    if (a != null && a.length() > 0) info.put("urls", a);
    online = true;
  }

  static class Rejected extends IOException {
    Rejected(String reason) {
      super(reason);
    }
  }

  Response execute(String path, JSONObject body) throws IOException {
    Request.Builder b =
        new Request.Builder().url(base + path).header("Authorization", "Bearer " + token);
    if (body != null)
      b.post(RequestBody.create(MediaType.parse("application/json"), body.toString()));
    try {
      OkHttpClient transport =
          path.equals("/federation/answer")
              ? client.newBuilder().readTimeout(150, TimeUnit.SECONDS).build()
              : client;
      Call c = transport.newCall(b.build());
      if (path.equals("/status")) c.timeout().timeout(5, TimeUnit.SECONDS);
      Response response = c.execute();
      if (response.code() == 401 || response.code() == 403) authorization = new Object();
      return response;
    } catch (IOException e) {
      online = false;
      if (identityFailure(e)) throw identityFailure();
      throw new IOException(OFFLINE, e);
    }
  }

  JSONObject call(String path, JSONObject body) throws Exception {
    try (Response r = execute(path, body)) {
      JSONObject value = new JSONObject(r.body().string());
      if (r.code() == 401) online = false;
      if (!r.isSuccessful()) throw new Rejected(value.optString("error", "请求失败，请重试"));
      return value;
    }
  }
}
