package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   🔌 포털과 주고받기 — 앱 전용 화면들이 모두 이것 하나로 포털 자료(JSON)를 받는다
// ════════════════════════════════════════════════════════════════════
//   ⭐ 로그인 쿠키는 **WebView 와 같은 통**(android.webkit.CookieManager)에 둔다.
//      그래서 앱 화면에서 로그인하면 결재·메신저 같은 포털 화면(WebActivity)도 그대로 로그인돼 있다.
//   ⭐ 회사 와이파이면 사내 서버(192.168.1.30:8820), 아니면 도메인 — 사람이 고르지 않는다.
//   ⚠ 화면(UI) 스레드에서 부르면 안 된다 — run(...) 으로 뒤에서 돌리고 결과만 화면에 돌려준다.

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.os.Handler;
import android.os.Looper;
import android.webkit.CookieManager;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLDecoder;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

final class Api {
    static final String LAN = "http://192.168.1.30:8820";
    static final String WAN = "https://work.hanil-steel.com";

    static final ExecutorService IO = Executors.newFixedThreadPool(4);
    static final Handler UI = new Handler(Looper.getMainLooper());
    static volatile String base;

    private Api() {}

    // ── 어느 주소로 붙을까 ─────────────────────────────────────
    static String base(Context c) {
        if (base == null) base = c.getSharedPreferences("hanil", Context.MODE_PRIVATE).getString("base", WAN);
        return base;
    }

    static boolean isLan() {
        return LAN.equals(base);
    }

    /** 뒤에서 부른다 — 붙을 수 있는 주소를 골라 기억해 둔다. 아무 데도 안 되면 null */
    static String pick(Context c) {
        String u = null;
        if (onWifi(c) && probe(LAN, 1500)) u = LAN;
        else if (probe(WAN, 5000)) u = WAN;
        else if (probe(LAN, 1500)) u = LAN;
        if (u != null) {
            base = u;
            c.getSharedPreferences("hanil", Context.MODE_PRIVATE).edit().putString("base", u).apply();
        }
        return u;
    }

    static boolean onWifi(Context ctx) {
        try {
            ConnectivityManager cm = (ConnectivityManager) ctx.getSystemService(Context.CONNECTIVITY_SERVICE);
            Network n = cm.getActiveNetwork();
            NetworkCapabilities c = n == null ? null : cm.getNetworkCapabilities(n);
            return c != null && (c.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                    || c.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET));
        } catch (Exception e) {
            return false;
        }
    }

    static boolean probe(String u, int ms) {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(u + "/api/version").openConnection();
            c.setConnectTimeout(ms);
            c.setReadTimeout(ms + 2000);
            c.setInstanceFollowRedirects(false);
            int code = c.getResponseCode();
            return code > 0 && code < 500;
        } catch (Exception e) {
            return false;
        } finally {
            if (c != null) c.disconnect();
        }
    }

    // ── 응답·오류 ─────────────────────────────────────────────
    static final class Res {
        int code;
        String text = "";
        String location = "";
        String type = "";

        JSONObject json() {
            try {
                return new JSONObject(text);
            } catch (Exception e) {
                return new JSONObject();
            }
        }
    }

    /** 포털이 거절했다(401 로그인 필요 · 403 권한 · 409 확인 필요 …). body 에 포털이 준 JSON 이 그대로 있다 */
    static final class Err extends Exception {
        final int code;
        final JSONObject body;

        Err(int code, String msg, JSONObject body) {
            super(msg);
            this.code = code;
            this.body = body == null ? new JSONObject() : body;
        }

        /** 포털에 아예 닿지 못했다(보내지도 못함) — 📦 보낼 함에 넣어도 두 번 들어가지 않는다 */
        boolean offline;

        boolean login() {
            return code == 401;
        }
    }

    static String ua() {
        return "HanilPortalApp/" + BuildConfig.VERSION_NAME + " (Android native)";
    }

    static String enc(String s) {
        try {
            return URLEncoder.encode(s == null ? "" : s, "UTF-8");
        } catch (Exception e) {
            return "";
        }
    }

    static String dec(String s) {
        try {
            return URLDecoder.decode(s == null ? "" : s, "UTF-8");
        } catch (Exception e) {
            return s;
        }
    }

    static String url(String path) {
        if (path.startsWith("http")) return path;
        return (base == null ? WAN : base) + path;
    }

    // ── 한 번 주고받기 ─────────────────────────────────────────
    static Res send(String method, String path, String type, byte[] body, int timeoutMs) throws Exception {
        String u = url(path);
        HttpURLConnection c = (HttpURLConnection) new URL(u).openConnection();
        try {
            c.setRequestMethod(method);
            c.setInstanceFollowRedirects(false);
            c.setConnectTimeout(isLan() ? 4000 : 8000);
            c.setReadTimeout(timeoutMs);
            c.setUseCaches(false);
            c.setRequestProperty("User-Agent", ua());
            c.setRequestProperty("Accept", "application/json, text/plain, */*");
            c.setRequestProperty("X-Requested-With", "HanilApp");
            String ck = CookieManager.getInstance().getCookie(u);
            if (ck != null && !ck.isEmpty()) c.setRequestProperty("Cookie", ck);
            if (body != null) {
                c.setDoOutput(true);
                if (type != null) c.setRequestProperty("Content-Type", type);
                c.setFixedLengthStreamingMode(body.length);
                try (OutputStream o = c.getOutputStream()) {
                    o.write(body);
                }
            }
            Res r = new Res();
            r.code = c.getResponseCode();
            keepCookies(u, c.getHeaderFields());
            String loc = c.getHeaderField("Location");
            r.location = loc == null ? "" : loc;
            r.type = c.getContentType() == null ? "" : c.getContentType();
            InputStream in = r.code >= 400 ? c.getErrorStream() : c.getInputStream();
            if (in != null) r.text = readAll(in);
            return r;
        } finally {
            c.disconnect();
        }
    }

    static void keepCookies(String u, Map<String, List<String>> h) {
        if (h == null) return;
        CookieManager cm = CookieManager.getInstance();
        boolean any = false;
        for (Map.Entry<String, List<String>> e : h.entrySet()) {
            if (e.getKey() == null || !e.getKey().equalsIgnoreCase("Set-Cookie")) continue;
            for (String v : e.getValue()) {
                cm.setCookie(u, v);
                any = true;
            }
        }
        if (any) cm.flush();
    }

    static String readAll(InputStream in) throws Exception {
        try (InputStream i = in) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = i.read(buf)) > 0) out.write(buf, 0, n);
            return out.toString("UTF-8");
        }
    }

    /** JSON 응답을 받아 오류면 Err 로 던진다. 200 인데 ok:false 인 것(「못 찾음」 같은 정상 대답)은 그대로 돌려준다 */
    static JSONObject check(Res r) throws Err {
        JSONObject j = r.json();
        if (r.code >= 300 && r.code < 400) {
            //  ⚠ API 가 로그인 화면으로 돌려보냈다 = 로그인이 풀렸다
            throw new Err(401, "로그인이 필요합니다.", j);
        }
        if (r.code >= 400) {
            String bw = blockWhy(r);
            if (bw != null) throw new Err(r.code, bw, j);
            String m = j.optString("error", "");
            if (m.isEmpty()) {
                if (r.code == 401) m = "로그인이 필요합니다.";
                else if (r.code == 403) m = "이 메뉴에 대한 권한이 없습니다.";
                else if (r.code == 404) m = "포털에 없는 기능입니다(포털 판을 확인해 주세요).";
                else m = "포털 오류 (" + r.code + ")";
            }
            throw new Err(r.code, m, j);
        }
        if (!r.type.contains("json") && r.text.trim().startsWith("<")) {
            //  ⚠ JSON 이 아니라 화면(HTML)이 왔다 — 접속 제한 화면이거나 로그인 화면
            throw new Err(r.text.contains("password") ? 401 : 502, "포털이 자료 대신 화면을 보냈습니다.", null);
        }
        return j;
    }

    /** 목록(JSON 배열)을 그대로 주는 주소용 — 예: /api/customers */
    static org.json.JSONArray getArr(String path) throws Exception {
        Res r = send("GET", path, null, null, 30000);
        check(r);
        try {
            return new org.json.JSONArray(r.text);
        } catch (Exception e) {
            JSONObject j = r.json();
            org.json.JSONArray a = j.optJSONArray("rows");
            return a == null ? new org.json.JSONArray() : a;
        }
    }

    static JSONObject get(String path) throws Exception {
        return check(send("GET", path, null, null, 20000));
    }

    static JSONObject post(String path, JSONObject body) throws Exception {
        byte[] b = (body == null ? "{}" : body.toString()).getBytes(StandardCharsets.UTF_8);
        return check(send("POST", path, "application/json; charset=utf-8", b, 30000));
    }

    static JSONObject put(String path, JSONObject body) throws Exception {
        byte[] b = (body == null ? "{}" : body.toString()).getBytes(StandardCharsets.UTF_8);
        return check(send("PUT", path, "application/json; charset=utf-8", b, 30000));
    }

    static Res form(String path, String... kv) throws Exception {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i + 1 < kv.length; i += 2) {
            if (sb.length() > 0) sb.append('&');
            sb.append(enc(kv[i])).append('=').append(enc(kv[i + 1]));
        }
        return send("POST", path, "application/x-www-form-urlencoded", sb.toString().getBytes(StandardCharsets.UTF_8), 20000);
    }

    /** 여러 부분(글자 + 파일) — 메일 보내기 */
    static JSONObject multipart(String path, Map<String, String> fields, List<Part> files) throws Exception {
        String bd = "----hanil" + System.currentTimeMillis();
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        for (Map.Entry<String, String> e : fields.entrySet()) {
            o.write(("--" + bd + "\r\nContent-Disposition: form-data; name=\"" + e.getKey() + "\"\r\n\r\n").getBytes(StandardCharsets.UTF_8));
            o.write((e.getValue() == null ? "" : e.getValue()).getBytes(StandardCharsets.UTF_8));
            o.write("\r\n".getBytes(StandardCharsets.UTF_8));
        }
        if (files != null) for (Part p : files) {
            o.write(("--" + bd + "\r\nContent-Disposition: form-data; name=\"" + p.field + "\"; filename=\""
                    + p.name.replace("\"", "") + "\"\r\nContent-Type: " + p.mime + "\r\n\r\n").getBytes(StandardCharsets.UTF_8));
            o.write(p.data);
            o.write("\r\n".getBytes(StandardCharsets.UTF_8));
        }
        o.write(("--" + bd + "--\r\n").getBytes(StandardCharsets.UTF_8));
        return check(send("POST", path, "multipart/form-data; boundary=" + bd, o.toByteArray(), 120000));
    }

    static final class Part {
        final String field, name, mime;
        final byte[] data;

        Part(String field, String name, String mime, byte[] data) {
            this.field = field;
            this.name = name;
            this.mime = mime;
            this.data = data;
        }
    }

    /** 파일 내려받기(첨부·도면) — 앱 안 임시 폴더에 둔다 */
    static File download(Context ctx, String path, String name) throws Exception {
        String u = url(path);
        HttpURLConnection c = (HttpURLConnection) new URL(u).openConnection();
        try {
            c.setConnectTimeout(8000);
            c.setReadTimeout(120000);
            c.setRequestProperty("User-Agent", ua());
            String ck = CookieManager.getInstance().getCookie(u);
            if (ck != null) c.setRequestProperty("Cookie", ck);
            int code = c.getResponseCode();
            if (code >= 300) {
                String t = "";
                try {
                    t = readAll(c.getErrorStream());
                } catch (Exception ignore) {
                }
                JSONObject j;
                try {
                    j = new JSONObject(t);
                } catch (Exception e) {
                    j = new JSONObject();
                }
                throw new Err(code >= 300 && code < 400 ? 401 : code, j.optString("error", "파일을 받지 못했습니다 (" + code + ")"), j);
            }
            File dir = new File(ctx.getCacheDir(), "files");
            dir.mkdirs();
            String safe = (name == null || name.isEmpty() ? "file" : name).replaceAll("[\\\\/:*?\"<>|]", "_");
            File f = new File(dir, safe);
            try (InputStream in = c.getInputStream(); OutputStream out = new FileOutputStream(f)) {
                byte[] buf = new byte[16384];
                int n;
                while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            }
            return f;
        } finally {
            c.disconnect();
        }
    }

    // ── 로그인 ────────────────────────────────────────────────
    /** 결과: "" = 됐다, "2fa" = 확인 번호가 필요, "web:<주소>" = 포털 화면에서 마저 해야 함, 그 밖 = 오류 글 */
    static String login(String id, String pw, boolean remember) throws Exception {
        try {
            send("GET", "/", null, null, 8000);       //  기기 표(hdev) 쿠키를 먼저 받는다
        } catch (Exception ignore) {
        }
        Res r = form("/login", "username", id, "password", pw, "remember", remember ? "1" : "", "next", "/m");
        return afterLogin(r);
    }

    static String twoFa(String code) throws Exception {
        return afterLogin(form("/2fa", "code", code));
    }

    /*  🛡 2026-12-24 사용자 「외부에서 접속이 안 되는 것 같은데」
     *   포털 보안 설정(접속 위치 · 나라 제한, 사내 전용 화면)에 막히면 포털은 403 과 「접속이 제한되었습니다」 화면을 준다.
     *   예전엔 앱이 「포털이 자료 대신 화면을 보냈습니다」·「로그인하지 못했습니다 (403)」로만 말해 무엇이 문제인지 몰랐다.
     *   ⭐ 이제 그 화면을 알아보고 **무엇이 막았는지 · 어느 접속 위치(IP)인지**를 그대로 말한다. */
    static String blockWhy(Res r) {
        if (r == null || r.code != 403) return null;
        String t = r.text == null ? "" : r.text;
        java.util.regex.Matcher m = java.util.regex.Pattern.compile("접속 위치 ([0-9a-fA-F.:]+)").matcher(t);
        String ip = m.find() ? m.group(1) : "";
        if (t.contains("접속이 제한되었습니다") || t.contains("이 위치에서는 접속할 수 없습니다"))
            return "포털 보안 설정에 막혔습니다 — 지금 접속 위치" + (ip.isEmpty() ? "" : "(" + ip + ")") + "에서는 포털을 열 수 없게 되어 있습니다.\n"
                    + "회사 와이파이로 붙거나, 관리자에게 포털 「보안 설정 → 접속 허용 · 나라 제한」을 확인해 달라고 해 주세요.";
        if (t.contains("사내에서만"))
            return "이 화면은 포털 설정상 사내(회사 와이파이)에서만 열립니다." + (ip.isEmpty() ? "" : " (접속 위치 " + ip + ")");
        return null;
    }

    static String afterLogin(Res r) {
        String bw = blockWhy(r);
        if (bw != null) return bw;
        String loc = r.location;
        if (r.code == 200 && r.text.contains("name=\"code\"")) return "2fa";
        if (loc.contains("err=")) {
            String m = loc.substring(loc.indexOf("err=") + 4);
            int amp = m.indexOf('&');
            if (amp >= 0) m = m.substring(0, amp);
            return dec(m);
        }
        if (loc.contains("/2fa")) return "2fa";
        if (r.code >= 300 && r.code < 400) {
            //  ⚠ 비밀번호를 바꿔야 하는 사람 같은 경우 — 포털이 보내는 화면에서 마저 하게 한다
            String p = loc.replaceFirst("^https?://[^/]+", "");
            if (p.isEmpty() || p.equals("/") || p.startsWith("/m")) return "";
            return "web:" + p;
        }
        if (r.code == 200) return "";
        return "로그인하지 못했습니다 (" + r.code + ")";
    }

    static void logout() {
        try {
            send("GET", "/logout", null, null, 8000);
        } catch (Exception ignore) {
        }
        CookieManager.getInstance().removeAllCookies(null);
        CookieManager.getInstance().flush();
    }

    // ── 자잘한 도우미 ─────────────────────────────────────────
    static String s(JSONObject o, String k) {
        if (o == null || o.isNull(k)) return "";
        return o.optString(k, "");
    }

    static double n(JSONObject o, String k) {
        if (o == null || o.isNull(k)) return 0;
        return o.optDouble(k, 0);
    }

    static boolean has(JSONObject o, String k) {
        return o != null && o.has(k) && !o.isNull(k);
    }

    static JSONArray arr(JSONObject o, String k) {
        JSONArray a = o == null ? null : o.optJSONArray(k);
        return a == null ? new JSONArray() : a;
    }
}
