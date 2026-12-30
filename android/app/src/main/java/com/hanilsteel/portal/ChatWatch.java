package com.hanilsteel.portal;

import android.app.AlarmManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.IBinder;
import android.os.PowerManager;
import android.os.SystemClock;
import android.webkit.CookieManager;

import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;
import androidx.core.content.ContextCompat;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;

//  🔔 메신저 새 쪽지 알림 — 앱을 닫아 두어도 메신저에 새 글이 오면 폰 알림을 띄운다.
//   ⭐ 포털은 손대지 않는다: 메신저 화면이 쓰는 /api/chat/channels(방마다 안 읽은 수·마지막 글)를 앱이 30초마다 본다.
//   ⚠ 안드로이드는 앱이 몰래 뒤에서 도는 것을 막으므로 「쪽지 알림 받는 중」 작은 알림을 하나 띄워 두고 돈다(조용한 알림).
//   ⚠ 화면이 꺼져 오래 있으면 폰이 잠들어 몇 분 늦을 수 있다 — 5분마다 깨우는 알람을 덧대 둔다.
//   ⚠ 로그인은 앱 화면(WebView)의 로그인을 그대로 쓴다(같은 쿠키). 로그아웃 상태면 조용히 쉰다.
public class ChatWatch extends Service {

    static final String CH_MSG = "chat";        //  새 쪽지(소리·진동)
    static final String CH_RUN = "watch";       //  「알림 받는 중」(조용히)
    static final String CH_APPR = "appr";       //  ✅ 결재할 문서가 왔다 · 내 문서가 끝났다
    static final int ID_RUN = 1;
    static final String CH_COUNT = "apprcount";   //  📌 「결재할 문서 N건」 — 폰 위(상태 표시줄)에 늘 떠 있는 표시(소리 없음)
    static final int ID_COUNT = 2;

    //  ⭐ 서비스 없이 한 번만 보는 길(아래 checkOnce) — 그때는 stopSelf 같은 서비스 일을 하지 않는다
    boolean oneShot;

    @Override
    protected void attachBaseContext(Context base) {
        super.attachBaseContext(base);
    }
    static final long EVERY = 30_000;

    //  앱 화면이 메신저를 보고 있으면 알림을 띄우지 않는다(이미 보고 있다)
    static volatile boolean viewingChat;
    static volatile ChatWatch running;

    HandlerThread th;
    Handler h;

    /** 감시를 켠다 — 돌고 있거나 켰으면 true, 안드로이드가 막았으면 false */
    static boolean start(Context c) {
        ChatWatch w = running;
        if (w != null && w.h != null) {
            //  이미 돌고 있으면 깨워서 한 번 보게만 한다(뒤에서 서비스를 또 켜는 것은 안드로이드가 막을 수 있다)
            w.h.removeCallbacks(w.loop);
            w.h.post(w.loop);
            arm(c);
            return true;
        }
        arm(c);
        try {
            ContextCompat.startForegroundService(c, new Intent(c, ChatWatch.class));
            return true;
        } catch (Exception e) {
            //  안드로이드 12+ 는 뒤에서 서비스 켜기를 막는다(배터리 「제한 없음」이 아니면) — 알람 쪽이 checkOnce 로 대신 본다
            return false;
        }
    }

    /*  🐞 2026-12-28 사용자 「전자결재가 오면 핸드폰으로 알람이 오게 해 줘」
     *   ⚠⚠ 폰이 서비스를 죽인 뒤(삼성 · 안드로이드 12+ 절전) 5분 알람이 서비스를 다시 켜려 해도 **안드로이드가 막는다** —
     *     그러면 앱을 다시 열 때까지 결재 확인이 **아예 멈췄다**(알림이 안 오던 까닭).
     *   ⭐ 막히면 알람이 받은 그 자리에서 **서비스 없이 한 번** 결재 · 메일 · 쪽지를 보고 알림을 띄운다. */
    static void checkOnce(Context c) {
        try {
            ChatWatch w = new ChatWatch();
            w.attachBaseContext(c.getApplicationContext());
            w.oneShot = true;
            channels(w);
            w.check();
        } catch (Throwable ignore) {
            //  못 봐도 다음 알람에 다시
        }
    }

    //  🔕 끄기(앱 ⋮ 메뉴) — 알림 받는 중 표시도 함께 내린다
    static void stop(Context c) {
        try {
            c.stopService(new Intent(c, ChatWatch.class));
        } catch (Exception e) {
            //  이미 꺼져 있으면 그만
        }
    }

    //  ⏰ 5분마다 깨우는 알람 — 폰이 잠들어 있어도 한 번씩 본다
    static void arm(Context c) {
        try {
            AlarmManager am = (AlarmManager) c.getSystemService(ALARM_SERVICE);
            PendingIntent pi = PendingIntent.getBroadcast(c, 7, new Intent(c, Wake.class),
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
            am.setAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME_WAKEUP, SystemClock.elapsedRealtime() + 5 * 60_000, pi);
        } catch (Exception e) {
            //  알람이 안 되어도 30초 돌기는 그대로
        }
    }

    //  ⏰ 알람·폰 켜짐 → 감시를 다시 세운다
    public static class Wake extends BroadcastReceiver {
        @Override
        public void onReceive(Context c, Intent i) {
            android.content.SharedPreferences sp = c.getSharedPreferences("hanil", MODE_PRIVATE);
            if (!anyOn(sp)) return;
            if (start(c)) return;
            final PendingResult pr = goAsync();
            new Thread(() -> {
                try {
                    checkOnce(c);
                } finally {
                    pr.finish();
                }
            }).start();
        }
    }

    /** 쪽지 · 결재 · 메일 알림 중 하나라도 켜져 있나 */
    static boolean anyOn(SharedPreferences sp) {
        return sp.getBoolean("chatNotify", true) || sp.getBoolean("apprNotify", true) || sp.getBoolean("mailNotify", true);
    }

    static final String CH_MAIL = "mail";

    static void channels(Context c) {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        NotificationChannel m = new NotificationChannel(CH_MSG, "메신저 새 쪽지", NotificationManager.IMPORTANCE_HIGH);
        m.setDescription("포털 메신저에 새 글이 오면 알려 드립니다");
        m.enableVibration(true);
        nm.createNotificationChannel(m);
        NotificationChannel r = new NotificationChannel(CH_RUN, "쪽지 알림 받는 중", NotificationManager.IMPORTANCE_MIN);
        r.setDescription("앱이 꺼져 있어도 새 쪽지를 받기 위해 늘 떠 있는 알림입니다(꺼도 됩니다)");
        r.setShowBadge(false);
        nm.createNotificationChannel(r);
        NotificationChannel a = new NotificationChannel(CH_APPR, "전자결재", NotificationManager.IMPORTANCE_HIGH);
        a.setDescription("결재할 문서가 오거나, 내가 올린 문서가 승인·반려되면 알려 드립니다");
        a.enableVibration(true);
        nm.createNotificationChannel(a);
        NotificationChannel ml = new NotificationChannel(CH_MAIL, "새 메일", NotificationManager.IMPORTANCE_HIGH);
        ml.setDescription("받은 편지함에 새 메일이 오면 알려 드립니다(앱 메일 화면에서 고른 개인메일 · 대표메일)");
        ml.enableVibration(true);
        nm.createNotificationChannel(ml);
        NotificationChannel cc = new NotificationChannel(CH_COUNT, "결재 대기 표시", NotificationManager.IMPORTANCE_LOW);
        cc.setDescription("결재할 문서가 남아 있는 동안 폰 맨 위에 「결재할 문서 N건」을 띄워 둡니다(소리 없음)");
        cc.setShowBadge(true);
        nm.createNotificationChannel(cc);
    }

    @Override
    public void onCreate() {
        super.onCreate();
        channels(this);
        Notification n = new NotificationCompat.Builder(this, CH_RUN)
                .setSmallIcon(R.drawable.ic_stat)
                .setContentTitle("한일특장 포털")
                .setContentText("메신저 쪽지 · 전자결재 알림을 받고 있습니다")
                .setPriority(NotificationCompat.PRIORITY_MIN)
                .setOngoing(true)
                .setShowWhen(false)
                .setContentIntent(openApp(this, null, 0))
                .build();
        try {
            if (Build.VERSION.SDK_INT >= 34) {
                startForeground(ID_RUN, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
            } else {
                startForeground(ID_RUN, n);
            }
        } catch (Exception e) {
            stopSelf();
            return;
        }
        th = new HandlerThread("chatwatch");
        th.start();
        h = new Handler(th.getLooper());
        h.post(loop);
        running = this;
    }

    final Runnable loop = new Runnable() {
        @Override
        public void run() {
            PowerManager.WakeLock wl = null;
            try {
                wl = ((PowerManager) getSystemService(POWER_SERVICE))
                        .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "hanil:chat");
                wl.acquire(20_000);         //  한 번 묻는 동안만 깨어 있는다
                check();
            } catch (Exception e) {
                //  못 물어봐도 다음에 다시
            } finally {
                if (wl != null && wl.isHeld()) wl.release();
            }
            if (h != null) h.postDelayed(this, EVERY);
        }
    };

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (h != null) {
            h.removeCallbacks(loop);
            h.post(loop);           //  알람으로 깨었으면 곧바로 한 번 본다
        }
        arm(this);
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        running = null;
        if (th != null) th.quitSafely();
        h = null;
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    // ── 새 글이 왔나 ───────────────────────────────────────────
    void check() throws Exception {
        SharedPreferences hp = getSharedPreferences("hanil", MODE_PRIVATE);
        boolean chatOn = hp.getBoolean("chatNotify", true), apprOn = hp.getBoolean("apprNotify", true), mailOn = hp.getBoolean("mailNotify", true);
        if (!chatOn && !apprOn && !mailOn) {
            if (!oneShot) stopSelf();
            return;
        }
        /*  🐞 2026-12-24 사용자 「결재 올라오면 핸드폰 알람이 안 떠」
         *   ⚠⚠ 예전엔 메신저 목록(/api/chat/channels)이 **먼저 대답해야** 결재도 봤다. 그런데 그 주소는
         *     포털 「메신저(chat)」 권한이 있어야 열린다(apiLevel('chat')) — 권한이 없는 직원은 403 이라
         *     **결재 확인이 한 번도 안 돌았다.**
         *   ⭐ 이제 어느 주소(사내망/외부)로 붙을지는 **로그인만 보면 되는 곳**(/api/my-perms)으로 정하고,
         *     결재와 메신저를 **따로** 본다 — 하나가 막혀도 다른 하나는 돈다. */
        String base = null;
        //  ⭐ 마지막으로 붙었던 곳부터(회사 와이파이 ↔ 밖) — 로그인 쿠키는 주소마다 따로다
        String last = getSharedPreferences("hanil", MODE_PRIVATE).getString("base", Api.WAN);
        for (String b : new String[]{last, last.equals(Api.LAN) ? Api.WAN : Api.LAN}) {
            if (get(b + "/api/my-perms", b.equals(Api.LAN) ? 1500 : 5000) != null) {
                base = b;
                break;
            }
        }
        if (base == null) return;
        //  📦 폰에 넣어 둔 입력(끊겼을 때) — 포털에 닿았으니 올린다
        if (Outbox.waiting(this) > 0) try {
            Outbox.flush(getApplicationContext());
        } catch (Exception ignore) {
        }
        //  ✅ 전자결재 — 1분에 한 번(목록이 메신저보다 무겁다)
        int t = turn++;
        if (apprOn && (oneShot || t % 2 == 0)) {
            try {
                checkAppr(base);
            } catch (Exception ignore) {
            }
        }
        //  ✉ 새 메일 — 2분에 한 번(메일 서버에 매번 접속하므로 가장 드물게)
        if (mailOn && (oneShot || t % 4 == 1)) {
            try {
                checkMail(base);
            } catch (Exception ignore) {
            }
        }
        if (!chatOn) return;
        String body = get(base + "/api/chat/channels", base.equals(Api.LAN) ? 1500 : 5000);
        if (body == null) return;           //  메신저 권한이 없거나 잠시 못 받음 — 결재는 위에서 이미 봤다
        JSONObject o = new JSONObject(body);
        JSONArray chans = o.optJSONArray("channels");
        if (chans == null) return;

        SharedPreferences sp = getSharedPreferences("hanilChat", MODE_PRIVATE);
        SharedPreferences.Editor ed = sp.edit();
        boolean first = !sp.getBoolean("_init", false);     //  처음 돌 때는 지난 글로 알림을 쏟지 않는다
        for (int i = 0; i < chans.length(); i++) {
            JSONObject c = chans.getJSONObject(i);
            int id = c.optInt("id");
            int unread = c.optInt("unread");
            JSONObject lm = c.optJSONObject("last");
            String key = "c" + id;
            String sig = lm == null ? "" : (lm.optString("at") + "|" + lm.optString("body"));
            String seen = sp.getString(key, "");
            if (unread <= 0) {
                ed.putString(key, sig);
                NotificationManagerCompat.from(this).cancel(1000 + id);     //  다른 곳에서 읽었으면 알림도 걷는다
                continue;
            }
            if (sig.equals(seen)) continue;
            ed.putString(key, sig);
            if (first || viewingChat || lm == null) continue;
            boolean dm = "dm".equals(c.optString("kind"));
            String name = c.optString("name", "메신저");
            String who = lm.optString("who", "");
            String title = dm ? name : ("# " + name);
            String text = (dm || who.isEmpty() ? "" : who + ": ") + lm.optString("body", "");
            if (unread > 1) title += "  (" + unread + ")";
            notifyMsg(id, title, text);
        }
        ed.putBoolean("_init", true).apply();
    }

    int turn;
    static volatile boolean viewingMail;

    /*  ✉ 2026-12-26 사용자 「새 메일 알림」 — 받은 편지함의 안 읽은 메일 중 **지난번보다 새 것**만 알린다.
     *   ⚠ 포털 메일은 그 사람이 고른 계정(개인메일 · 대표메일) 하나만 읽는다 → 알림도 앱 메일 화면에서 고른 쪽.
     *   ⚠ 처음 한 번은 기준만 잡는다(지난 메일로 알림을 쏟지 않는다). 계정을 바꾸면 기준을 새로 잡는다. */
    void checkMail(String base) throws Exception {
        String acct = get(base + "/api/webmail/account", base.equals(Api.LAN) ? 1500 : 5000);
        if (acct == null) return;
        JSONObject a = new JSONObject(acct).optJSONObject("account");
        if (a == null) return;                         //  메일 계정이 없는 사람
        String who = a.optString("email");
        String body = get(base + "/api/webmail/list?box=INBOX&only=unseen", base.equals(Api.LAN) ? 1500 : 5000);
        if (body == null) return;
        JSONArray rows = new JSONObject(body).optJSONArray("rows");
        if (rows == null) return;
        HomeWidget.push(this, -1, new JSONObject(body).optInt("total", rows.length()));
        SharedPreferences sp = getSharedPreferences("hanilMail", MODE_PRIVATE);
        long top = sp.getLong("uid", -1);
        boolean first = top < 0 || !who.equals(sp.getString("who", ""));
        long max = first ? 0 : top;
        int shown = 0;
        java.util.List<JSONObject> fresh = new java.util.ArrayList<>();
        for (int i = 0; i < rows.length(); i++) {
            JSONObject m = rows.optJSONObject(i);
            if (m == null) continue;
            long uid = m.optLong("uid");
            if (uid > max) max = uid;
            if (!first && uid > top) fresh.add(m);
        }
        sp.edit().putLong("uid", Math.max(max, Math.max(top, 0))).putString("who", who).apply();
        if (first || viewingMail || fresh.isEmpty()) return;
        boolean shared = a.optBoolean("shared");
        if (fresh.size() > 3) {
            notifyMail(0, (shared ? "대표메일" : "새 메일") + " " + fresh.size() + "통", who, 0);
            return;
        }
        for (JSONObject m : fresh) {
            JSONObject f = m.optJSONObject("from");
            String from = f == null ? "" : (f.optString("name").isEmpty() ? f.optString("address") : f.optString("name"));
            notifyMail((int) (m.optLong("uid") % 100000), (shared ? "[대표] " : "") + (from.isEmpty() ? "새 메일" : from),
                    m.optString("subject"), m.optLong("uid"));
            if (++shown >= 3) break;
        }
    }

    void notifyMail(int key, String title, String text, long uid) {
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            return;
        }
        Intent i = new Intent(this, MailActivity.class);
        i.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        if (uid > 0) i.putExtra("uid", uid);
        PendingIntent pi = PendingIntent.getActivity(this, 5000 + key, i, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification n = new NotificationCompat.Builder(this, CH_MAIL)
                .setSmallIcon(R.drawable.ic_stat)
                .setColor(0xFF1E5BB8)
                .setContentTitle(Ui.clean(title))
                .setContentText(text)
                .setStyle(new NotificationCompat.BigTextStyle().bigText(text))
                .setCategory(NotificationCompat.CATEGORY_EMAIL)
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setDefaults(NotificationCompat.DEFAULT_ALL)
                .setAutoCancel(true)
                .setContentIntent(pi)
                .build();
        NotificationManagerCompat.from(this).notify(6000 + key, n);
    }

    /** 결재할 문서가 새로 왔나 · 내가 올린 문서가 승인/반려됐나 */
    void checkAppr(String base) throws Exception {
        String body = get(base + "/api/apprdoc/list", base.equals(Api.LAN) ? 1500 : 5000);
        if (body == null) return;
        JSONObject o = new JSONObject(body);
        if (!o.optBoolean("ok")) return;
        SharedPreferences sp = getSharedPreferences("hanilAppr", MODE_PRIVATE);
        SharedPreferences.Editor ed = sp.edit();
        boolean first = !sp.getBoolean("_init", false);
        java.util.Set<String> seen = new java.util.HashSet<>(sp.getStringSet("mine", new java.util.HashSet<>()));
        java.util.Set<String> now = new java.util.HashSet<>();
        /*  🐞 2026-12-24 「결재할 게 있는데 없다고 나와」 — 포털 미결함과 **같은 창구**(/api/appr/list?box=wait)로 센다.
         *   그래야 오래 묵은 문서 · 대결 · **발주 결재**도 알림이 뜬다. 못 읽으면 예전 목록(mine)으로. */
        JSONArray mine = null;
        String wb = get(base + "/api/appr/list?box=wait", base.equals(Api.LAN) ? 1500 : 5000);
        if (wb != null) try { mine = new JSONObject(wb).optJSONArray("rows"); } catch (Exception ignore) { }
        if (mine == null) mine = o.optJSONArray("mine");
        //  📦 발주 결재 — 포털 미결함에 안 들어오므로(포털 버그) 발주 결재함에서 따로
        String pb = get(base + "/api/appr/box?tab=mine", base.equals(Api.LAN) ? 1500 : 5000);
        if (pb != null && mine != null) try {
            JSONArray pr = new JSONObject(pb).optJSONArray("rows");
            for (int i = 0; pr != null && i < pr.length(); i++) {
                JSONObject r = pr.getJSONObject(i);
                boolean dup = false;
                for (int k = 0; k < mine.length(); k++) if (mine.getJSONObject(k).optInt("po") == 1 && mine.getJSONObject(k).optInt("id") == r.optInt("po_id")) dup = true;
                if (!dup) mine.put(new JSONObject().put("po", 1).put("id", r.optInt("po_id")).put("kind_label", "발주 결재")
                        .put("title", r.optString("vendor") + " 발주서 " + r.optString("po_no")).put("created_by", r.optString("created_by")));
            }
        } catch (Exception ignore) { }
        int n = mine == null ? 0 : mine.length();
        if (mine != null) {
            HomeWidget.push(this, n, -1);       //  🏠 홈 화면 위젯 숫자
            String firsts = "";
            for (int i = 0; i < Math.min(3, n); i++) firsts += (i > 0 ? "\n" : "") + "· " + mine.getJSONObject(i).optString("title");
            showCount(this, n, firsts);         //  📌 폰 위 「결재할 문서 N건」
        }
        for (int i = 0; i < n; i++) {
            JSONObject d = mine.getJSONObject(i);
            boolean po = d.optInt("po") == 1;
            int key = po ? -d.optInt("id") : d.optInt("id");
            String id = String.valueOf(key);
            now.add(id);
            if (seen.contains(id) || first || viewingAppr) continue;
            String by = d.optString("created_by", d.optString("drafter_name", ""));
            String kind = d.optString("kind_label", d.optString("kind"));
            notifyAppr(key, "✍ 결재할 문서가 왔습니다" + (n > 1 ? "  (" + n + "건 대기)" : ""),
                    d.optString("title") + "\n" + kind + (by.isEmpty() ? "" : " · 기안 " + by), "✍ 결재하러 가기");
        }
        //  내 차례가 지나간 문서는 알림을 걷는다(PC 에서 결재했으면)
        for (String id : seen) if (!now.contains(id)) try { apprSeen(this, Integer.parseInt(id)); } catch (Exception ignore) { }
        ed.putStringSet("mine", now);
        //  내가 올린 문서 — 끝나면(승인 완료·반려) 한 번 알린다
        String me = getSharedPreferences("hanil", MODE_PRIVATE).getString("myName", "");
        JSONArray all = new JSONArray();
        for (String k : new String[]{"waiting", "done"}) {
            JSONArray a = o.optJSONArray(k);
            if (a != null) for (int i = 0; i < a.length(); i++) all.put(a.get(i));
        }
        for (int i = 0; i < all.length() && !me.isEmpty(); i++) {
            JSONObject d = all.getJSONObject(i);
            if (!me.equals(d.optString("created_by"))) continue;
            String key = "s" + d.optInt("id");
            String st = d.optString("status");
            String was = sp.getString(key, "");
            if (st.equals(was)) continue;
            ed.putString(key, st);
            if (first) continue;        //  처음 돌 때는 지난 문서로 알림을 쏟지 않는다
            if ("approved".equals(st)) notifyAppr(d.optInt("id"), "✅ 결재가 끝났습니다", d.optString("title"), "📄 문서 보기");
            else if ("rejected".equals(st)) notifyAppr(d.optInt("id"), "✕ 반려되었습니다", d.optString("title"), "📄 문서 보기");
        }
        ed.putBoolean("_init", true).apply();
    }

    static volatile boolean viewingAppr;

    /** 📌 폰 맨 위(상태 표시줄)에 「결재할 문서 N건」을 띄워 둔다 — 0건이면 걷는다. 앱 아이콘 숫자도 이것으로. */
    static volatile int lastCountN = -1;
    static volatile String lastCountLines;

    static void showCount(Context c, int n, String lines) {
        try {
            NotificationManagerCompat nm = NotificationManagerCompat.from(c);
            boolean on = c.getSharedPreferences("hanil", MODE_PRIVATE).getBoolean("apprNotify", true);
            if (n <= 0 || !on) {
                nm.cancel(ID_COUNT);
                return;
            }
            if (Build.VERSION.SDK_INT >= 33
                    && c.checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED) return;
            channels(c);
            Intent i = new Intent(c, MainActivity.class);
            i.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            i.putExtra("apprList", true);
            PendingIntent pi = PendingIntent.getActivity(c, 2999, i, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
            //  첫 화면 숫자(제목 모름)로 고칠 때는 — 건수가 같으면 서비스가 적어 둔 제목 줄을 그대로 둔다
            if (lines == null) lines = (n == lastCountN && lastCountLines != null) ? lastCountLines : "";
            lastCountN = n;
            lastCountLines = lines;
            String body = lines;
            Notification nt = new NotificationCompat.Builder(c, CH_COUNT)
                    .setSmallIcon(R.drawable.ic_stat)
                    .setColor(0xFF1E5BB8)
                    .setContentTitle("✍ 결재할 문서 " + n + "건")
                    .setContentText(body.isEmpty() ? "눌러서 결재하러 가기" : body.replace("\n", "  "))
                    .setStyle(new NotificationCompat.BigTextStyle().bigText(body.isEmpty() ? "눌러서 결재하러 가기" : body))
                    .setNumber(n)
                    .setBadgeIconType(NotificationCompat.BADGE_ICON_SMALL)
                    .setOngoing(true)
                    .setOnlyAlertOnce(true)
                    .setSilent(true)
                    .setShowWhen(false)
                    .setPriority(NotificationCompat.PRIORITY_LOW)
                    .setCategory(NotificationCompat.CATEGORY_STATUS)
                    .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
                    .setContentIntent(pi)
                    .addAction(0, "결재하러 가기", pi)
                    .build();
            nm.notify(ID_COUNT, nt);
        } catch (Exception ignore) {
        }
    }

    /** 앱에서 처리했으면 그 알림을 걷는다 */
    static void apprSeen(Context c, int id) {
        NotificationManagerCompat.from(c).cancel(nid(id));
    }

    /** 알림 번호 — 문서는 3000+번호, 발주 결재(음수)는 2,000,000+번호 */
    static int nid(int id) {
        return id < 0 ? 2_000_000 - id : 3000 + id;
    }

    /** ⭐ 알림에 「결재하러 가기」 단추 — 누르면 앱이 그 문서를 바로 연다(지문 잠금이 켜져 있으면 지문 뒤에) */
    void notifyAppr(int id, String title, String text, String button) {
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            return;
        }
        Intent i = new Intent(this, MainActivity.class);
        i.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        i.putExtra("doc", id);
        PendingIntent pi = PendingIntent.getActivity(this, nid(id) + 7000, i, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification n = new NotificationCompat.Builder(this, CH_APPR)
                .setSmallIcon(R.drawable.ic_stat)
                .setColor(0xFF1E5BB8)
                .setContentTitle(Ui.clean(title))
                .setContentText(text.replace("\n", " · "))
                .setStyle(new NotificationCompat.BigTextStyle().bigText(text))
                .setCategory(NotificationCompat.CATEGORY_REMINDER)
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setDefaults(NotificationCompat.DEFAULT_ALL)
                .setAutoCancel(true)
                .setContentIntent(pi)
                .addAction(0, Ui.clean(button), pi)
                .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
                .build();
        NotificationManagerCompat.from(this).notify(nid(id), n);
    }

    void notifyMsg(int id, String title, String text) {
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            return;
        }
        Notification n = new NotificationCompat.Builder(this, CH_MSG)
                .setSmallIcon(R.drawable.ic_stat)
                .setColor(0xFF14181F)
                .setContentTitle(Ui.clean(title))
                .setContentText(text)
                .setStyle(new NotificationCompat.BigTextStyle().bigText(text))
                .setCategory(NotificationCompat.CATEGORY_MESSAGE)
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setDefaults(NotificationCompat.DEFAULT_ALL)
                .setAutoCancel(true)
                .setContentIntent(openApp(this, "/chat", id))
                .build();
        NotificationManagerCompat.from(this).notify(1000 + id, n);
    }

    //  알림을 누르면 앱이 열리고 그 대화방으로 간다
    static PendingIntent openApp(Context c, String path, int cid) {
        Intent i = new Intent(c, MainActivity.class);
        i.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        if (path != null) {
            i.putExtra("path", path);
            i.putExtra("cid", cid);
        }
        return PendingIntent.getActivity(c, 2000 + cid, i,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    String get(String url, int connectMs) {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(url).openConnection();
            c.setConnectTimeout(connectMs);
            c.setReadTimeout(10000);
            c.setUseCaches(false);
            c.setInstanceFollowRedirects(false);
            String ck = CookieManager.getInstance().getCookie(url);
            if (ck == null || ck.isEmpty()) return null;            //  이 주소로는 로그인한 적이 없다
            c.setRequestProperty("Cookie", ck);
            c.setRequestProperty("Accept", "application/json");
            if (c.getResponseCode() != 200) return null;             //  로그아웃(401) 등
            InputStream in = c.getInputStream();
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int r;
            while ((r = in.read(buf)) > 0) out.write(buf, 0, r);
            String s = out.toString("UTF-8");
            return s.trim().startsWith("{") ? s : null;
        } catch (Exception e) {
            return null;
        } finally {
            if (c != null) c.disconnect();
        }
    }
}
