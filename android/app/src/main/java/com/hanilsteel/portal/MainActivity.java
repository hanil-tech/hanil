package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   🏠 첫 화면 — 관리자가 「앱 메뉴 설정」에서 체크한 메뉴만 큰 단추로 보인다
// ════════════════════════════════════════════════════════════════════
//   ⭐ 메뉴 목록은 포털(/api/app/home)이 정한다: 사람별 → 부서별 → 전 직원 기본값.
//      포털에 그 조각(appmenu-route.js)이 아직 없으면 기본 메뉴(메일·자재·입고·출고·품번·도면)로 돈다.
//   ⭐ 주요 업무(메일·자재·입고·출고)는 크게, 보조(품번·도면)·관리자(생산)·기타(결재·메신저)는 아래에.
//   ⭐ 폰 2칸 · 패드 4칸. 새 메일·결재·쪽지 수를 단추에 빨간 숫자로.
//   ⭐ 켤 때마다 앱 새 판을 묻고(포털 「앱 받기」), 메신저 쪽지 알림(ChatWatch)을 켠다.

import android.Manifest;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.GridLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.core.content.ContextCompat;
import androidx.core.content.FileProvider;
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.HashMap;
import java.util.Map;

public class MainActivity extends BaseActivity {

    JSONObject home;
    boolean fallback;          // 포털에 앱 메뉴 조각이 없다
    final Map<String, TextView> badges = new HashMap<>();
    SwipeRefreshLayout swipe;
    LinearLayout page;
    ActivityResultLauncher<String> notiLauncher;
    long lastUpdateCheck;

    static final String[][] DEFAULT_MENUS = {
            {"mail", "메일 확인", "✉️", "main"}, {"appr", "전자결재", "✅", "main"}, {"stock", "자재관리", "📦", "main"},
            {"in", "입고 관리", "📥", "main"}, {"out", "출고 관리", "🚚", "main"},
            {"items", "품번 검색", "🔎", "sub"}, {"drawing", "도면 확인", "📐", "sub"},
    };

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        backV.setVisibility(View.GONE);
        titleV.setPadding(Ui.dp(this, 16), 0, 0, 0);
        subV.setPadding(Ui.dp(this, 16), 0, 0, 0);
        setTitles("한일특장 포털", "연결하는 중…");
        addAction("⟳", v -> load());
        addAction("⋮", v -> menu());
        notiLauncher = registerForActivityResult(new ActivityResultContracts.RequestPermission(), ok -> askBattery());

        swipe = new SwipeRefreshLayout(this);
        swipe.setColorSchemeColors(Ui.ACC);
        ScrollView sv = new ScrollView(this);
        page = Ui.vbox(this);
        int p = Ui.dp(this, 14);
        page.setPadding(p, p, p, Ui.dp(this, 28));
        sv.addView(page);
        swipe.addView(sv);
        swipe.setOnRefreshListener(this::load);
        setBody(swipe);
        splash("연결하는 중…");
        takePath(getIntent());
        connect();
    }


    //  🔔 쪽지 알림을 눌러 켰으면 — 첫 화면을 그린 뒤 그 대화방(포털 메신저)을 연다
    String pendingPath;

    int pendingDoc;     //  ✅ 결재 알림을 눌렀으면 그 문서

    void takePath(android.content.Intent i) {
        if (i == null) return;
        if (i.getBooleanExtra("settings", false)) {
            i.removeExtra("settings");
            if (home != null) page.post(this::menu);
        }
        if (i.getBooleanExtra("apprList", false)) {      //  📌 폰 위 「결재할 문서 N건」을 눌렀다 → 결재 목록
            i.removeExtra("apprList");
            pendingDoc = APPR_LIST;
        }
        int doc = i.getIntExtra("doc", 0);
        if (doc != 0) {
            pendingDoc = doc;
            i.removeExtra("doc");
        }
        if (i.getStringExtra("path") == null) return;
        int cid = i.getIntExtra("cid", 0);
        pendingPath = i.getStringExtra("path") + (cid > 0 ? "#hanilc=" + cid : "");
        i.removeExtra("path");
    }

    @Override
    protected void onNewIntent(android.content.Intent intent) {
        super.onNewIntent(intent);
        takePath(intent);
        if (pendingDoc != 0 && home != null) {
            openPendingDoc();
            pendingDoc = 0;
        }
        if (pendingPath != null && home != null) {
            String p = pendingPath;
            pendingPath = null;
            openWeb(p);
        }
    }

    void splash(String msg) {
        page.removeAllViews();
        LinearLayout l = Ui.vbox(this);
        l.setGravity(Gravity.CENTER_HORIZONTAL);
        l.setPadding(0, Ui.dp(this, 80), 0, 0);
        ImageView logo = new ImageView(this);
        logo.setImageResource(R.drawable.splash_logo);
        l.addView(logo, new LinearLayout.LayoutParams(Ui.dp(this, 88), Ui.dp(this, 88)));
        TextView t = Ui.text(this, msg, 15, Ui.MUTE, false);
        t.setPadding(0, Ui.dp(this, 16), 0, 0);
        l.addView(t);
        TextView v = Ui.text(this, "v" + BuildConfig.VERSION_NAME, 13, Ui.FAINT, false);
        v.setPadding(0, Ui.dp(this, 24), 0, 0);
        l.addView(v);
        page.addView(l, Ui.fillW());
    }

    // ── 어느 주소로 · 누구인가 ─────────────────────────────────
    void connect() {
        busy(1);
        Api.IO.execute(() -> {
            String u = Api.pick(this);
            runOnUiThread(() -> {
                busy(-1);
                if (u == null) {
                    offline();
                    return;
                }
                load();
                checkUpdate();
            });
        });
    }

    void offline() {
        swipe.setRefreshing(false);
        setTitles("한일특장 포털", "연결 안 됨");
        page.removeAllViews();
        LinearLayout e = Ui.empty(this, "📡", "포털에 연결하지 못했습니다",
                "회사 와이파이나 인터넷(데이터)을 확인해 주세요.\n회사 밖에서는 work.hanil-steel.com 으로 붙습니다.");
        page.addView(e, Ui.fillW());
        TextView again = Ui.button(this, "다시 연결", true, v -> {
            splash("연결하는 중…");
            connect();
        });
        Ui.add(page, again, 6);
    }

    void load() {
        run(() -> {
            try {
                fallback = false;
                JSONObject hh = Api.get("/api/app/home");
                addNameCard(hh);
                return hh;
            } catch (Api.Err e) {
                if (e.code != 404) throw e;
                //  포털에 「앱 메뉴 설정」 조각이 아직 없다 — 기본 메뉴로
                fallback = true;
                JSONObject perms = Api.get("/api/my-perms");
                JSONObject h = new JSONObject();
                JSONObject u = new JSONObject();
                u.put("isAdmin", perms.optBoolean("isAdmin"));
                u.put("name", "");
                h.put("user", u);
                JSONArray m = new JSONArray();
                for (String[] d : DEFAULT_MENUS) m.put(new JSONObject().put("key", d[0]).put("label", d[1]).put("icon", d[2]).put("group", d[3]).put("can", true));
                if (perms.optBoolean("isAdmin")) {
                    m.put(new JSONObject().put("key", "prodwork").put("label", "생산 실적").put("icon", "✍️").put("group", "prod").put("can", true));
                    m.put(new JSONObject().put("key", "prod").put("label", "생산 현황").put("icon", "🏭").put("group", "prod").put("can", true));
                    m.put(new JSONObject().put("key", "sales").put("label", "판매 관리").put("icon", "📗").put("group", "biz").put("can", true));
                    m.put(new JSONObject().put("key", "purchase").put("label", "구매 관리").put("icon", "📕").put("group", "biz").put("can", true));
                }
                h.put("menus", m);
                addNameCard(h);
                return h;
            }
        }, h -> {
            swipe.setRefreshing(false);
            home = h;
            ensureAppr(h);
            Session.set(h);
            //  결재 알림이 「내가 올린 문서」를 알아보려고 이름을 적어 둔다
            String myName = Api.s(h.optJSONObject("user"), "name");
            if (!myName.isEmpty()) getSharedPreferences("hanil", MODE_PRIVATE).edit().putString("myName", myName).apply();
            if (pendingDoc != 0) {
                openPendingDoc();
                pendingDoc = 0;
            }
            draw();
            loadBadges();
            startChatNotify();
            if (pendingPath != null) {
                String p = pendingPath;
                pendingPath = null;
                openWeb(p);
            }
        }, e -> {
            swipe.setRefreshing(false);
            if (e.code == 0) {
                offline();
                return true;
            }
            return false;
        });
    }

    /**
     * ✅ 전자결재는 누구나 쓰므로 늘 주 메뉴에 둔다 — 포털의 「앱 메뉴 설정」 조각이 옛 판이거나
     * (그 판에는 결재가 「그 밖에」에 꺼진 채 있다) 관리자가 저장해 둔 설정에 결재가 빠져 있어도 보이게.
     */
    static void ensureAppr(JSONObject h) {
        try {
            JSONArray ms = Api.arr(h, "menus");
            JSONArray out = new JSONArray();
            JSONObject appr = null;
            for (int i = 0; i < ms.length(); i++) {
                JSONObject m = ms.optJSONObject(i);
                if (m != null && "appr".equals(Api.s(m, "key"))) appr = m;
                else out.put(m);
            }
            if (appr == null) appr = new JSONObject().put("key", "appr").put("can", true);
            appr.put("label", "전자결재").put("icon", "✅").put("group", "main");
            //  주 메뉴에서 메일 바로 뒤(없으면 맨 앞)
            JSONArray fin = new JSONArray();
            boolean put = false;
            for (int i = 0; i < out.length(); i++) {
                JSONObject m = out.optJSONObject(i);
                fin.put(m);
                if (!put && m != null && "mail".equals(Api.s(m, "key"))) {
                    fin.put(appr);
                    put = true;
                }
            }
            if (!put) {
                JSONArray f2 = new JSONArray().put(appr);
                for (int i = 0; i < fin.length(); i++) f2.put(fin.get(i));
                fin = f2;
            }
            h.put("menus", fin);
        } catch (Exception ignore) {
        }
    }

    // ── 그리기 ───────────────────────────────────────────────
    void draw() {
        JSONObject u = home.optJSONObject("user");
        String name = Api.s(u, "name");
        String dept = Api.s(u, "dept");
        setTitles("한일특장", Api.isLan() ? "사내망 접속" : "외부 접속");
        page.removeAllViews();
        badges.clear();

        JSONArray ms = Api.arr(home, "menus");
        String[][] groups = {{"main", "주요 업무"}, {"prod", "생산 관리"}, {"biz", "판매 · 구매"}, {"sub", "찾아보기"}, {"admin", "관리자"}, {"etc", "그 밖에"}};
        boolean any = false;
        //  🔔 결재 알림이 폰에서 막혀 있으면 — 맨 위에 빨간 안내(사용자 「결재 올라오면 알람이 안 떠」)
        if (getSharedPreferences("hanil", MODE_PRIVATE).getBoolean("apprNotify", true) && !notiOk()) {
            LinearLayout nc = Ui.card(this);
            nc.setBackground(Ui.box(Ui.RED_BG, 14, Ui.RED, this));
            nc.addView(Ui.text(this, "🔕 폰에서 이 앱의 알림이 꺼져 있습니다", 16, Ui.RED, true));
            nc.addView(Ui.text(this, "결재 문서가 와도 알림이 안 뜹니다. 아래 단추 → 「알림 허용」을 켜 주세요.", 13.5f, Ui.TEXT, false));
            TextView fix = Ui.button(this, "🔔 알림 켜러 가기", true, v -> openNotiSettings());
            Ui.add(nc, fix, 10);
            LinearLayout.LayoutParams np = Ui.fillW();
            np.setMargins(Ui.dp(this, 5), 0, Ui.dp(this, 5), Ui.dp(this, 14));
            page.addView(nc, np);
        }
        //  🔋 알림은 켜졌는데 배터리 절전이 앱을 막고 있으면 — 화면이 꺼진 동안 결재 알림이 늦거나 안 온다(2026-12-28)
        //   ⚠ 예전엔 처음 한 번만 물었다. 「나중에」를 누른 분은 다시 알 길이 없었다 → 닫으면 7일 뒤 다시 보인다.
        else if (getSharedPreferences("hanil", MODE_PRIVATE).getBoolean("apprNotify", true) && !batteryOk()
                && System.currentTimeMillis() - getSharedPreferences("hanil", MODE_PRIVATE).getLong("batteryHideAt", 0) > 7L * 86400_000L) {
            LinearLayout bc0 = Ui.card(this);
            bc0.setBackground(Ui.box(Ui.ACC_BG, 14, Ui.ACC, this));
            bc0.addView(Ui.text(this, "🔋 결재 알림을 제때 받으려면", 16, Ui.ACC, true));
            bc0.addView(Ui.text(this, "폰 절전 기능이 이 앱을 재우고 있어, 화면이 꺼져 있을 때 결재 알림이 늦거나 안 올 수 있습니다.\n아래 단추 → 「허용」(또는 배터리 「제한 없음」)을 눌러 주세요. 배터리는 거의 쓰지 않습니다.", 13.5f, Ui.TEXT, false));
            LinearLayout br = Ui.hbox(this);
            br.addView(Ui.button(this, "🔋 허용하러 가기", true, v -> openBatterySettings()), Ui.weight(1));
            TextView later = Ui.button(this, "닫기", false, v -> {
                getSharedPreferences("hanil", MODE_PRIVATE).edit().putLong("batteryHideAt", System.currentTimeMillis()).apply();
                draw();
            });
            LinearLayout.LayoutParams lp0 = new LinearLayout.LayoutParams(-2, -2);
            lp0.setMargins(Ui.dp(this, 8), 0, 0, 0);
            br.addView(later, lp0);
            Ui.add(bc0, br, 10);
            LinearLayout.LayoutParams np0 = Ui.fillW();
            np0.setMargins(Ui.dp(this, 5), 0, Ui.dp(this, 5), Ui.dp(this, 14));
            page.addView(bc0, np0);
        }
        //  🔐 지문 로그인 권하기 — 로그인 유지 때문에 로그인 화면을 못 보는 분이 많다(2026-12-21 「로그인 화면이 안 떠」)
        SharedPreferences bsp = getSharedPreferences(BioLogin.PREF, MODE_PRIVATE);
        if (BioLogin.can(this) && !BioLogin.on(this) && !bsp.getBoolean("declined", false)) {
            LinearLayout bc = Ui.card(this);
            bc.setBackground(Ui.box(Ui.ACC_BG, 14, Ui.ACC, this));
            bc.addView(Ui.text(this, "🔐 지문으로 로그인하시겠어요?", 16, Ui.INK, true));
            bc.addView(Ui.text(this, "비밀번호를 한 번만 넣으면, 다음부터는 지문 · 얼굴 · 화면 잠금으로 바로 들어옵니다.", 13.5f, Ui.TEXT, false));
            LinearLayout br = Ui.hbox(this);
            TextView no = Ui.button(this, "안 함", false, v -> {
                bsp.edit().putBoolean("declined", true).apply();
                draw();
                toast("⋮ 메뉴 → 「지문 로그인 켜기」로 언제든 켤 수 있습니다");
            });
            TextView yes = Ui.button(this, "켜기", true, v -> bioSetup());
            br.addView(no, Ui.weight(1));
            LinearLayout.LayoutParams yp = Ui.weight(1.4f);
            yp.leftMargin = Ui.dp(this, 10);
            br.addView(yes, yp);
            Ui.add(bc, br, 10);
            LinearLayout.LayoutParams cp = Ui.fillW();
            cp.setMargins(Ui.dp(this, 5), 0, Ui.dp(this, 5), Ui.dp(this, 14));
            page.addView(bc, cp);
        }
        //  🧾 맨 위 요약 — 이름 · 결재 대기 · 안 읽은 메일 …(A안). 숫자를 누르면 그 화면으로.
        tabKeys.clear();
        boolean stockOk = false;
        for (int i = 0; i < ms.length(); i++) {
            JSONObject m = ms.optJSONObject(i);
            if (m == null || !m.optBoolean("can", true)) continue;
            tabKeys.add(Api.s(m, "key"));
            if ("stock".equals(Api.s(m, "key"))) stockOk = true;
        }
        page.addView(summary(name, dept), Ui.fillW());
        outboxHolder = new FrameLayout(this);
        page.addView(outboxHolder, Ui.fillW());
        drawOutbox();
        //  📷 QR 찍어 자재 확인 — 자재관리를 쓸 수 있으면 「주요 업무」 첫 칸
        if (stockOk) {
            try {
                JSONArray ms2 = new JSONArray().put(new JSONObject().put("key", "qr").put("label", "QR 확인").put("group", "main").put("can", true));
                for (int i = 0; i < ms.length(); i++) ms2.put(ms.get(i));
                ms = ms2;
            } catch (Exception ignore) {
            }
        }
        for (String[] g : groups) {
            GridLayout grid = null;
            for (int i = 0; i < ms.length(); i++) {
                JSONObject m = ms.optJSONObject(i);
                if (m == null || !g[0].equals(Api.s(m, "group"))) continue;
                if (grid == null) {
                    LinearLayout card = Ui.vbox(this);
                    card.setBackground(Ui.box(Ui.CARD, 8, Ui.LINE, this));
                    card.setPadding(Ui.dp(this, 6), Ui.dp(this, 4), Ui.dp(this, 6), Ui.dp(this, 6));
                    TextView h = Ui.text(this, g[1], 14, Ui.TEXT, true);
                    h.setPadding(Ui.dp(this, 10), Ui.dp(this, 10), 0, Ui.dp(this, 2));
                    card.addView(h);
                    grid = new GridLayout(this);
                    grid.setColumnCount(cols(g[0]));
                    card.addView(grid, Ui.fillW());
                    LinearLayout.LayoutParams cp = Ui.fillW();
                    cp.topMargin = Ui.dp(this, 12);
                    page.addView(card, cp);
                }
                grid.addView(tile(m, false), cell());
                any = true;
            }
        }
        if (!any) {
            page.addView(Ui.empty(this, "🗂", "보이는 메뉴가 없습니다", "관리자에게 「앱 메뉴 설정」에서 메뉴를 체크해 달라고 해 주세요."), Ui.fillW());
        }
        if (fallback) {
            TextView n = Ui.text(this, "ⓘ 포털에 「앱 메뉴 설정」이 아직 없어 기본 메뉴를 보여 줍니다.", 13, Ui.ORANGE, false);
            n.setPadding(Ui.dp(this, 12), Ui.dp(this, 10), Ui.dp(this, 12), Ui.dp(this, 10));
            n.setBackground(Ui.box(Ui.ORANGE_BG, 10, 0, this));
            Ui.add(page, n, 18);
        }
        tabs("home");
        TextView foot = Ui.text(this, "앱 v" + BuildConfig.VERSION_NAME + (Api.s(home, "portal").isEmpty() ? "" : " · 포털 v" + Api.s(home, "portal"))
                + "\n" + Api.base, 12, Ui.FAINT, false);
        foot.setGravity(Gravity.CENTER);
        foot.setPadding(0, Ui.dp(this, 26), 0, 0);
        page.addView(foot, Ui.fillW());
    }

    int cols(String group) {
        boolean tab = Ui.isTablet(this);
        boolean land = getResources().getConfiguration().screenWidthDp > getResources().getConfiguration().screenHeightDp;
        return tab || land ? 6 : 4;
    }

    final Map<String, TextView> stats = new HashMap<>();

    /** 맨 위 요약 카드 — 이름 · 부서, 그 밑에 숫자 셋(쓸 수 있는 메뉴만) */
    FrameLayout outboxHolder;

    @Override
    void onOutboxSent() {
        drawOutbox();
    }

    /** 📦 폰에 넣어 둔 것(끊겼을 때 입력) — 있을 때만 첫 화면에 한 줄 */
    void drawOutbox() {
        if (outboxHolder == null) return;
        outboxHolder.removeAllViews();
        int w = Outbox.waiting(this), f = Outbox.failed(this);
        if (w + f == 0) return;
        LinearLayout c = Ui.hbox(this);
        c.setGravity(Gravity.CENTER_VERTICAL);
        c.setBackground(Ui.box(f > 0 ? Ui.RED_BG : Ui.ORANGE_BG, 8, 0, this));
        int p = Ui.dp(this, 14);
        c.setPadding(p, Ui.dp(this, 12), p, Ui.dp(this, 12));
        String t = (w > 0 ? "보낼 것 " + w + "건 — 연결되면 저절로 올라갑니다" : "")
                + (w > 0 && f > 0 ? "\n" : "") + (f > 0 ? "포털이 받지 않은 것 " + f + "건 — 눌러서 확인" : "");
        c.addView(Ui.text(this, t, 14, f > 0 ? Ui.RED : Ui.ORANGE, true), new LinearLayout.LayoutParams(0, -2, 1f));
        c.addView(Ui.one(this, "›", 20, Ui.MUTE, false));
        c.setOnClickListener(v -> outboxList());
        FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams(-1, -2);
        lp.topMargin = Ui.dp(this, 10);
        outboxHolder.addView(c, lp);
    }

    void outboxList() {
        org.json.JSONArray a = Outbox.all(this);
        if (a.length() == 0) {
            drawOutbox();
            return;
        }
        String[] items = new String[a.length()];
        for (int i = 0; i < a.length(); i++) {
            JSONObject o = a.optJSONObject(i);
            String err = o == null ? "" : o.optString("err");
            items[i] = (o == null ? "" : o.optString("at") + "  " + o.optString("label")) + (err.isEmpty() ? "\n   보낼 차례를 기다리는 중" : "\n   ✕ " + err);
        }
        new AlertDialog.Builder(this).setTitle("폰에 넣어 둔 것")
                .setItems(items, (d, i) -> {
                    JSONObject o = a.optJSONObject(i);
                    if (o == null) return;
                    boolean bad = !o.optString("err").isEmpty();
                    AlertDialog.Builder b = new AlertDialog.Builder(this).setTitle(o.optString("label"))
                            .setMessage(bad ? "포털이 받지 않았습니다:\n" + o.optString("err") : "연결되면 저절로 올라갑니다.")
                            .setNeutralButton("지우기", (x, y) -> confirm("지우기", "이 입력을 지웁니다. 포털에는 올라가지 않습니다.", "지우기", () -> {
                                Outbox.remove(this, i);
                                drawOutbox();
                            }))
                            .setNegativeButton("닫기", null);
                    if (bad) b.setPositiveButton(o.optInt("code") == 409 ? "그래도 보내기" : "다시 보내기", (x, y) -> {
                        Outbox.retry(this, i, o.optInt("code") == 409);
                        flushOutbox();
                        drawOutbox();
                    });
                    else b.setPositiveButton("지금 보내기", (x, y) -> flushOutbox());
                    b.show();
                })
                .setNegativeButton("닫기", null).show();
    }

    View summary(String name, String dept) {
        stats.clear();
        LinearLayout c = Ui.vbox(this);
        c.setBackground(Ui.box(Ui.CARD, 8, Ui.LINE, this));
        int p = Ui.dp(this, 16);
        c.setPadding(p, p, p, Ui.dp(this, 12));
        if (!dept.isEmpty()) c.addView(Ui.one(this, dept, 13, Ui.MUTE, false));
        TextView nm = Ui.one(this, name.isEmpty() ? "한일특장" : name, 18, Ui.TEXT, true);
        nm.setPadding(0, Ui.dp(this, 2), 0, 0);
        c.addView(nm);
        String[][] S = {{"appr", "결재 대기"}, {"mail", "안 읽은 메일"}, {"chat", "안 읽은 쪽지"}, {"in", "입고 대기"}};
        LinearLayout row = Ui.hbox(this);
        int n = 0;
        for (String[] st : S) {
            if (n >= 3 || !tabKeys.contains(st[0])) continue;
            if (n > 0) {
                View sep = new View(this);
                sep.setBackgroundColor(Ui.SEP);
                row.addView(sep, new LinearLayout.LayoutParams(1, Ui.dp(this, 40)));
            }
            LinearLayout b = Ui.vbox(this);
            b.setGravity(Gravity.CENTER);
            TextView num = Ui.one(this, "–", 22, st[0].equals("appr") ? Ui.RED : st[0].equals("mail") ? Ui.ACC : Ui.TEXT, true);
            num.setGravity(Gravity.CENTER);
            b.addView(num);
            TextView lb = Ui.one(this, st[1], 12.5f, Ui.MUTE, false);
            lb.setGravity(Gravity.CENTER);
            b.addView(lb);
            Ui.pressable(b, Ui.CARD, 8, 0);
            b.setPadding(0, Ui.dp(this, 4), 0, Ui.dp(this, 4));
            String key = st[0];
            b.setOnClickListener(v -> {
                try {
                    open(new JSONObject().put("key", key));
                } catch (Exception ignore) {
                }
            });
            row.addView(b, Ui.weight(1));
            stats.put(key, num);
            n++;
        }
        if (n > 0) {
            View line = new View(this);
            line.setBackgroundColor(Ui.SEP);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, 1);
            lp.setMargins(0, Ui.dp(this, 14), 0, Ui.dp(this, 10));
            c.addView(line, lp);
            c.addView(row, Ui.fillW());
        }
        return c;
    }

    GridLayout.LayoutParams cell() {
        GridLayout.LayoutParams p = new GridLayout.LayoutParams(GridLayout.spec(GridLayout.UNDEFINED, 1f), GridLayout.spec(GridLayout.UNDEFINED, 1f));
        p.width = 0;
        return p;
    }

    View tile(JSONObject m, boolean big) {
        String key = Api.s(m, "key");
        boolean can = m.optBoolean("can", true);
        LinearLayout t = Ui.vbox(this);
        t.setGravity(Gravity.CENTER_HORIZONTAL);
        t.setPadding(Ui.dp(this, 2), Ui.dp(this, 12), Ui.dp(this, 2), Ui.dp(this, 10));
        Ui.pressable(t, Ui.CARD, 8, 0);
        //  아이콘 칸 — 옅은 파랑 둥근 네모(권한 없으면 회색) · 숫자 표는 칸 오른쪽 위
        FrameLayout sq = new FrameLayout(this);
        sq.setClipChildren(false);
        //  ④안(2026-12-26 사용자 선택) — 옅은 파랑 동그라미 + 파랑 채운 아이콘
        View bgv = new View(this);
        android.graphics.drawable.GradientDrawable circ = new android.graphics.drawable.GradientDrawable();
        circ.setShape(android.graphics.drawable.GradientDrawable.OVAL);
        circ.setColor(can ? Ui.SOFT : Ui.OFF_BG);
        bgv.setBackground(circ);
        int S = Ui.dp(this, 50);
        sq.addView(bgv, new FrameLayout.LayoutParams(S, S, Gravity.CENTER));
        int res = Ui.iconFill(key);
        if (res == 0) res = Ui.iconRes(key);
        if (res != 0) {
            android.widget.ImageView ic = Ui.icon(this, res, can ? Ui.ACC : Ui.OFF_FG, 25);
            sq.addView(ic, new FrameLayout.LayoutParams(Ui.dp(this, 25), Ui.dp(this, 25), Gravity.CENTER));
        } else {
            String lb0 = Ui.clean(Api.s(m, "label"));
            TextView mono = Ui.text(this, lb0.isEmpty() ? "·" : lb0.substring(0, 1), 17, can ? Ui.ACC : Ui.OFF_FG, true);
            mono.setGravity(Gravity.CENTER);
            sq.addView(mono, new FrameLayout.LayoutParams(S, S, Gravity.CENTER));
        }
        TextView bd = Ui.one(this, "", 10.5f, Color.WHITE, true);
        bd.setGravity(Gravity.CENTER);
        bd.setMinWidth(Ui.dp(this, 18));
        bd.setPadding(Ui.dp(this, 5), 0, Ui.dp(this, 5), Ui.dp(this, 1));
        android.graphics.drawable.GradientDrawable bdg = new android.graphics.drawable.GradientDrawable();
        bdg.setColor(Color.parseColor("#D93025"));
        bdg.setCornerRadius(Ui.dp(this, 10));
        bdg.setStroke(Ui.dp(this, 2), Ui.CARD);
        bd.setBackground(bdg);
        bd.setVisibility(View.GONE);
        FrameLayout.LayoutParams bp = new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.TOP | Gravity.END);
        sq.addView(bd, bp);
        badges.put(key, bd);
        t.addView(sq, new LinearLayout.LayoutParams(S + Ui.dp(this, 14), S + Ui.dp(this, 6)));
        String label = Ui.clean(Api.s(m, "label"));
        TextView lb = Ui.one(this, label, 13, can ? Ui.LABEL : Ui.MUTE, false);
        lb.setGravity(Gravity.CENTER);
        lb.setPadding(0, Ui.dp(this, 5), 0, 0);
        t.addView(lb, Ui.fillW());
        t.setContentDescription(label + (can ? "" : " (권한 필요)"));
        t.setOnClickListener(v -> {
            if (!can) {
                alert(Api.s(m, "label"), "이 메뉴는 앱에 보이도록 설정되어 있지만, 포털에서 이 메뉴를 쓸 권한이 없습니다.\n관리자에게 직원 계정의 메뉴 권한을 요청해 주세요.");
                return;
            }
            open(m);
        });
        return t;
    }

    /*  📇 명함 등록 — 포털 「명함첩(namecard)」 권한이 있으면 저절로 보인다.
     *   ⚠ 포털의 앱 메뉴 조각(appmenu-route.js)을 새로 안 올렸어도 보이게 앱이 직접 권한을 본다. 이미 있으면 그만. */
    static void addNameCard(JSONObject h) {
        try {
            JSONArray m = h.optJSONArray("menus");
            if (m == null) return;
            boolean hasCard = false, hasVendor = false;
            for (int i = 0; i < m.length(); i++) {
                String k = m.optJSONObject(i).optString("key");
                if ("namecard".equals(k)) hasCard = true;
                if ("vendor".equals(k)) hasVendor = true;
            }
            if (hasCard && hasVendor) return;
            JSONObject p = Api.get("/api/my-perms");
            JSONObject lvs = p.optJSONObject("levels");
            boolean admin = p.optBoolean("isAdmin");
            java.util.function.Predicate<String> ok = k -> {
                String lv = lvs == null ? "" : lvs.optString(k, "");
                return !lv.isEmpty() && !"none".equals(lv);
            };
            if (!hasCard && (admin || ok.test("namecard")))
                m.put(new JSONObject().put("key", "namecard").put("label", "명함 등록").put("icon", "📇").put("group", "sub").put("can", true));
            //  🏢 2026-12-27 「거래처 정보 조회」 — 포털 거래처 권한(거래처 관리 · 청구/거래)이 있으면 저절로
            //   (포털 앱 메뉴 조각이 vendor 를 아직 모르는 판이어도 보이게 — 조각을 올리면 거기 설정을 따른다)
            if (!hasVendor && (admin || ok.test("customers2") || ok.test("billing")))
                m.put(new JSONObject().put("key", "vendor").put("label", "거래처 조회").put("icon", "🏢").put("group", "sub").put("can", true));
        } catch (Exception ignore) {
        }
    }

    void open(JSONObject m) {
        String key = Api.s(m, "key");
        String web = Api.s(m, "web");
        Class<?> c = null;
        if ("qr".equals(key)) {
            startActivity(new Intent(this, StockActivity.class).putExtra("scan", true));
            return;
        }
        switch (key) {
            case "mail": c = MailActivity.class; break;
            case "stock": c = StockActivity.class; break;
            case "in": c = InActivity.class; break;
            case "out": c = OutActivity.class; break;
            case "items": c = ItemsActivity.class; break;
            case "drawing": c = DrawingActivity.class; break;
            case "prod": c = ProdActivity.class; break;
            case "prodwork": c = ProdWorkActivity.class; break;
            case "appr": c = ApprActivity.class; break;
            case "namecard": c = NameCardActivity.class; break;
            case "vendor": c = VendorActivity.class; break;
            case "sales":
            case "purchase":
                startActivity(new Intent(this, TradeActivity.class).putExtra("kind", key));
                return;
            default: break;
        }
        if (c != null) startActivity(new Intent(this, c));
        else if (!web.isEmpty()) openWeb(web);
        else toast("이 앱 판에는 아직 없는 메뉴입니다 — 앱을 새 판으로 올려 주세요");
    }

    static final int APPR_LIST = Integer.MIN_VALUE;

    void openPendingDoc() {
        Intent ai = new Intent(this, ApprActivity.class);
        if (pendingDoc != APPR_LIST) ai.putExtra("doc", pendingDoc);
        startActivity(ai);
    }

    void badge(String key, int n) {
        if ("appr".equals(key)) {
            HomeWidget.push(this, n, -1);
            ChatWatch.showCount(this, n, null);      //  📌 폰 위 표시도 같은 숫자로(0 이면 걷힘)
        }
        if ("mail".equals(key)) HomeWidget.push(this, -1, n);
        TextView st = stats.get(key);
        if (st != null) st.setText(n > 999 ? "999+" : String.valueOf(Math.max(0, n)));
        TextView b = badges.get(key);
        if (b == null) return;
        if (n > 0) {
            b.setText(n > 99 ? "99+" : String.valueOf(n));
            b.setVisibility(View.VISIBLE);
        } else {
            b.setVisibility(View.GONE);
        }
    }

    /** 새 메일 · 결재 · 안 읽은 쪽지 · 업체 납품 대기 수 — 하나가 안 돼도 나머지는 */
    void loadBadges() {
        if (badges.containsKey("mail")) quiet("/api/webmail/folders", j -> {
            JSONArray f = Api.arr(j, "folders");
            for (int i = 0; i < f.length(); i++) {
                JSONObject o = f.optJSONObject(i);
                if (o != null && "INBOX".equals(Api.s(o, "kind"))) badge("mail", o.optInt("unseen"));
            }
        });
        if (badges.containsKey("appr")) quiet("/api/deskmsg", j -> badge("appr", j.optInt("n_appr")));
        if (badges.containsKey("chat") || stats.containsKey("chat")) quiet("/api/chat/unread", j -> badge("chat", j.optInt("n", j.optInt("unread"))));
        if (badges.containsKey("in")) quiet("/api/pv/pending?state=wait", j -> badge("in", j.optInt("wait_n")));
    }

    void quiet(String path, Done<JSONObject> ok) {
        Api.IO.execute(() -> {
            try {
                JSONObject j = Api.get(path);
                runOnUiThread(() -> ok.ok(j));
            } catch (Exception ignore) {
                //  숫자는 못 받아도 그만
            }
        });
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (home != null) {
            drawOutbox();
            loadBadges();
            checkUpdate();
            //  알림 설정에서 돌아왔으면 빨간 안내를 걷거나 다시 띄운다
            boolean ok = notiOk();
            boolean bat = batteryOk();
            if (ok != lastNotiOk || bat != lastBatOk) {
                boolean wasOk = lastNotiOk;
                lastNotiOk = ok;
                lastBatOk = bat;
                draw();
                if (ok && !wasOk) startChatNotify();
                if (bat) ChatWatch.start(this);      //  허용하고 돌아왔으면 감시를 곧바로 다시 세운다
            }
        }
    }

    boolean lastNotiOk = true, lastBatOk = true;

    // ── ⋮ 메뉴 ───────────────────────────────────────────────
    @Override
    void goTab(String key) {
        if (key.equals("settings")) menu();
        else super.goTab(key);
    }

    void menu() {
        boolean admin = home != null && home.optJSONObject("user") != null && home.optJSONObject("user").optBoolean("isAdmin");
        SharedPreferences sp = getSharedPreferences("hanil", MODE_PRIVATE);
        boolean noti = sp.getBoolean("chatNotify", true);
        boolean apprNoti = sp.getBoolean("apprNotify", true);
        java.util.List<String> items = new java.util.ArrayList<>();
        java.util.List<Runnable> acts = new java.util.ArrayList<>();
        if (admin) {
            items.add("⚙ 앱 메뉴 설정 (관리자)");
            acts.add(() -> openWeb("/appmenu"));
        }
        items.add("🌐 포털 화면으로 보기");
        acts.add(() -> openWeb("/m"));
        items.add(noti ? "🔕 쪽지 알림 끄기" : "🔔 쪽지 알림 켜기");
        acts.add(() -> {
            sp.edit().putBoolean("chatNotify", !noti).apply();
            if (noti) {
                if (!ChatWatch.anyOn(sp)) ChatWatch.stop(this);
                toast("쪽지 알림을 껐습니다");
            } else {
                startChatNotify();
                toast("쪽지 알림을 켰습니다");
            }
        });
        boolean mailNoti = sp.getBoolean("mailNotify", true);
        items.add(mailNoti ? "메일 알림 끄기" : "메일 알림 켜기");
        acts.add(() -> {
            sp.edit().putBoolean("mailNotify", !mailNoti).apply();
            if (mailNoti) {
                if (!ChatWatch.anyOn(sp)) ChatWatch.stop(this);
                toast("메일 알림을 껐습니다");
            } else {
                startChatNotify();
                toast("메일 알림을 켰습니다 — 메일 화면에서 고른 개인메일 · 대표메일로 옵니다");
            }
        });
        items.add(apprNoti ? "🔕 결재 알림 끄기" : "🔔 결재 알림 켜기");
        acts.add(() -> {
            sp.edit().putBoolean("apprNotify", !apprNoti).apply();
            if (apprNoti) {
                if (!ChatWatch.anyOn(sp)) ChatWatch.stop(this);
                toast("결재 알림을 껐습니다");
            } else {
                startChatNotify();
                toast("결재 알림을 켰습니다");
            }
        });
        if (BioLogin.on(this)) {
            items.add("🔐 지문 로그인 끄기");
            acts.add(() -> confirm("지문 로그인 끄기", "이 폰에 잠가 둔 로그인 정보를 지웁니다.\n다음부터는 비밀번호로 로그인합니다.", "끄기", () -> {
                BioLogin.off(this);
                getSharedPreferences(BioLogin.PREF, MODE_PRIVATE).edit().putBoolean("declined", true).apply();
                toast("지문 로그인을 껐습니다");
            }));
        } else if (BioLogin.can(this)) {
            items.add("🔐 지문 로그인 켜기");
            acts.add(this::bioSetup);
        }
        String th = sp.getString("theme", "auto");
        items.add("화면 색 : " + ("dark".equals(th) ? "어둡게" : "light".equals(th) ? "밝게" : "폰 설정 따라"));
        acts.add(() -> {
            String[] keys = {"auto", "light", "dark"};
            String[] names = {"폰 설정 따라 (자동)", "밝게", "어둡게 (밤 · 어두운 현장)"};
            int cur = "dark".equals(th) ? 2 : "light".equals(th) ? 1 : 0;
            new AlertDialog.Builder(this).setTitle("화면 색")
                    .setSingleChoiceItems(names, cur, (d, w) -> {
                        d.dismiss();
                        if (w == cur) return;
                        sp.edit().putString("theme", keys[w]).apply();
                        Ui.theme(this);                    //  바뀌면 안드로이드(AppCompat)가 열린 화면을 모두 새로 그린다
                    })
                    .setNegativeButton("취소", null).show();
        });
        items.add("폰의 파일 열기 (PDF · DWG · STP)");
        acts.add(() -> startActivity(new Intent(this, OpenFileActivity.class).putExtra("pick", true)));
        items.add("🔁 새 판 확인");
        acts.add(() -> {
            lastUpdateCheck = 0;
            manualCheck = true;
            checkUpdate();
        });
        items.add("🚪 로그아웃");
        acts.add(() -> confirm("로그아웃", "이 폰에서 로그아웃할까요?", "로그아웃", () -> run(() -> {
            Api.logout();
            return true;
        }, r -> {
            ChatWatch.stop(this);
            home = null;
            load();
        })));
        items.add("ⓘ 앱 정보");
        acts.add(() -> alert("한일특장 포털", "앱 v" + BuildConfig.VERSION_NAME + "\n연결: " + Api.base
                + (home != null && !Api.s(home, "portal").isEmpty() ? "\n포털 v" + Api.s(home, "portal") : "")
                + "\n\n안드로이드 전용 화면 — 메일·자재·입고·출고·품번·도면·생산"));
        for (int i = 0; i < items.size(); i++) items.set(i, Ui.clean(items.get(i)));
        new AlertDialog.Builder(this).setItems(items.toArray(new String[0]), (d, w) -> acts.get(w).run()).show();
    }

    /** 앱 알림 · 「전자결재」 알림 칸이 폰에서 켜져 있나 */
    boolean notiOk() {
        try {
            if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return false;
            androidx.core.app.NotificationManagerCompat nm = androidx.core.app.NotificationManagerCompat.from(this);
            if (!nm.areNotificationsEnabled()) return false;
            if (Build.VERSION.SDK_INT >= 26) {
                ChatWatch.channels(this);
                android.app.NotificationChannel ch = ((android.app.NotificationManager) getSystemService(NOTIFICATION_SERVICE)).getNotificationChannel(ChatWatch.CH_APPR);
                if (ch != null && ch.getImportance() == android.app.NotificationManager.IMPORTANCE_NONE) return false;
            }
            return true;
        } catch (Exception e) {
            return true;
        }
    }

    boolean batteryOk() {
        try {
            return ((android.os.PowerManager) getSystemService(POWER_SERVICE)).isIgnoringBatteryOptimizations(getPackageName());
        } catch (Exception e) {
            return true;
        }
    }

    void openBatterySettings() {
        try {
            startActivity(new Intent(android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + getPackageName())));
        } catch (Exception e) {
            try {
                startActivity(new Intent(android.provider.Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS));
            } catch (Exception ignore) {
                startActivity(new Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName())));
            }
        }
    }

    void openNotiSettings() {
        try {
            Intent i = new Intent(android.provider.Settings.ACTION_APP_NOTIFICATION_SETTINGS);
            i.putExtra(android.provider.Settings.EXTRA_APP_PACKAGE, getPackageName());
            startActivity(i);
        } catch (Exception e) {
            startActivity(new Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS, android.net.Uri.parse("package:" + getPackageName())));
        }
    }

    /** 🔐 로그아웃 없이 지문 로그인 켜기 — 비밀번호를 한 번 받아 폰 보안 칩 열쇠로 잠가 둔다 */
    void bioSetup() {
        JSONObject u = home == null ? null : home.optJSONObject("user");
        String uid = Api.s(u, "username");
        if (uid.isEmpty()) uid = getSharedPreferences("hanil", MODE_PRIVATE).getString("lastId", "");
        final String id = uid;
        if (id.isEmpty()) {
            toast("아이디를 몰라 켤 수 없습니다 — 로그아웃 후 로그인 화면에서 켜 주세요");
            return;
        }
        android.widget.EditText pw = Ui.input(this, "비밀번호");
        pw.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        LinearLayout box = Ui.vbox(this);
        int p = Ui.dp(this, 20);
        box.setPadding(p, Ui.dp(this, 6), p, 0);
        box.addView(Ui.mute(this, "아이디: " + id + "\n포털 비밀번호를 한 번만 넣어 주세요."));
        Ui.add(box, pw, 10);
        AlertDialog dlg = new AlertDialog.Builder(this).setTitle("지문 로그인 켜기").setView(box)
                .setPositiveButton("켜기", null).setNegativeButton("취소", null).create();
        dlg.setOnShowListener(x -> dlg.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String pv = pw.getText().toString();
            if (pv.isEmpty()) {
                pw.setError("비밀번호를 넣어 주세요");
                return;
            }
            dlg.dismiss();
            //  지문(또는 화면 잠금)으로 이 폰 주인인지 한 번 확인한 뒤 잠가 둔다
            BioLogin.confirm(this, "지문 로그인 켜기", () -> {
                if (BioLogin.save(this, id, pv)) {
                    BioLock.unlock();
                    getSharedPreferences(BioLogin.PREF, MODE_PRIVATE).edit().putBoolean("declined", false).apply();
                    alert("지문 로그인을 켰습니다", "다음에 로그인이 필요할 때 지문 · 얼굴 · 화면 잠금만 물어봅니다.\n비밀번호가 틀렸거나 바뀌면 그때 한 번 다시 묻습니다.");
                    draw();
                } else toast("이 폰에서는 지문 로그인을 켜지 못했습니다");
            });
        }));
        dlg.show();
    }

    // ── 🔔 메신저 쪽지 알림 ───────────────────────────────────
    void startChatNotify() {
        SharedPreferences sp = getSharedPreferences("hanil", MODE_PRIVATE);
        if (!ChatWatch.anyOn(sp)) return;
        ChatWatch.channels(this);
        ChatWatch.start(this);
        if (Build.VERSION.SDK_INT >= 33
                && ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
                && !sp.getBoolean("askedNoti", false)) {
            sp.edit().putBoolean("askedNoti", true).apply();
            notiLauncher.launch(Manifest.permission.POST_NOTIFICATIONS);
            return;
        }
        askBattery();
    }

    void askBattery() {
        SharedPreferences sp = getSharedPreferences("hanil", MODE_PRIVATE);
        if (sp.getBoolean("askedBattery", false)) return;
        android.os.PowerManager pm = (android.os.PowerManager) getSystemService(POWER_SERVICE);
        if (pm.isIgnoringBatteryOptimizations(getPackageName())) return;
        sp.edit().putBoolean("askedBattery", true).apply();
        new AlertDialog.Builder(this)
                .setTitle("쪽지 알림을 제때 받으려면")
                .setMessage("화면이 꺼져 있을 때도 새 쪽지 알림이 늦지 않게, 다음 화면에서 「허용」을 눌러 주세요.\n(배터리는 거의 쓰지 않습니다)")
                .setPositiveButton("다음", (d, w) -> {
                    try {
                        startActivity(new Intent(android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                                Uri.parse("package:" + getPackageName())));
                    } catch (Exception ignore) {
                    }
                })
                .setNegativeButton("나중에", null)
                .show();
    }

    // ── 🔁 앱 새 판 ──────────────────────────────────────────
    //  ⭐ 포털 「앱 받기」에 더 높은 번호의 hanil-staff.apk 가 올라오면 먼저 받아 두고 「지금 설치」를 묻는다.
    //  ⚠ 안드로이드는 사람이 「설치」를 한 번 눌러야 바뀐다. 로그인·알림 설정은 그대로 남는다.
    boolean apkBusy, manualCheck;
    String apkAsked;
    File pendingApk;

    void checkUpdate() {
        long now = System.currentTimeMillis();
        if (now - lastUpdateCheck < 5 * 60 * 1000) return;
        lastUpdateCheck = now;
        boolean manual = manualCheck;
        manualCheck = false;
        Api.IO.execute(() -> {
            try {
                JSONObject a = Api.get("/api/app/version?app=staff").optJSONObject("app");
                if (a == null || !a.optBoolean("ok")) {
                    if (manual) runOnUiThread(() -> toast("새 판 정보를 받지 못했습니다"));
                    return;
                }
                int code = a.optInt("code", 0);
                if (code <= BuildConfig.VERSION_CODE) {
                    if (manual) runOnUiThread(() -> toast("지금이 가장 새 판입니다 (v" + BuildConfig.VERSION_NAME + ")"));
                    return;
                }
                String key = String.valueOf(code);
                if (!manual && key.equals(apkAsked) || apkBusy) return;
                File f = downloadApk(Api.url(a.optString("url", "/app/staff.apk")), code);
                if (f == null) return;
                String ver = a.optString("version", "");
                String notes = a.optString("notes", "");
                runOnUiThread(() -> {
                    if (isFinishing()) return;
                    new AlertDialog.Builder(this)
                            .setTitle("앱 새 판이 있습니다" + (ver.isEmpty() ? "" : " (v" + ver + ")"))
                            .setMessage((notes.isEmpty() ? "" : notes + "\n\n") + "지금 쓰는 판: v" + BuildConfig.VERSION_NAME
                                    + "\n설치해도 로그인은 그대로 남습니다.")
                            .setPositiveButton("지금 설치", (d, w) -> installApk(f))
                            .setNegativeButton("나중에", (d, w) -> apkAsked = key)
                            .setCancelable(false)
                            .show();
                });
            } catch (Exception ignore) {
                //  못 물어봐도 앱은 그대로 쓴다
            }
        });
    }

    File downloadApk(String url, int code) {
        apkBusy = true;
        HttpURLConnection c = null;
        try {
            File dir = new File(getCacheDir(), "update");
            dir.mkdirs();
            File f = new File(dir, "hanil-staff-" + code + ".apk");
            File[] olds = dir.listFiles();
            if (olds != null) for (File o : olds) if (!o.equals(f)) o.delete();
            c = (HttpURLConnection) new URL(url).openConnection();
            c.setConnectTimeout(5000);
            c.setReadTimeout(30000);
            int len = c.getContentLength();
            if (f.exists() && len > 0 && f.length() == len) return f;
            File tmp = new File(dir, f.getName() + ".part");
            try (InputStream in = c.getInputStream(); OutputStream out = new FileOutputStream(tmp)) {
                byte[] buf = new byte[16384];
                int r;
                while ((r = in.read(buf)) > 0) out.write(buf, 0, r);
            }
            if (len > 0 && tmp.length() != len) {
                tmp.delete();
                return null;
            }
            if (!tmp.renameTo(f)) return null;
            return f;
        } catch (Exception e) {
            return null;
        } finally {
            if (c != null) c.disconnect();
            apkBusy = false;
        }
    }

    void installApk(File f) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !getPackageManager().canRequestPackageInstalls()) {
            pendingApk = f;
            toast("「이 출처 허용」을 켜고 뒤로 오면 설치가 이어집니다");
            try {
                startActivity(new Intent(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + getPackageName())));
            } catch (Exception e) {
                toast("설정을 열지 못했습니다");
            }
            return;
        }
        pendingApk = null;
        try {
            Uri uri = FileProvider.getUriForFile(this, getPackageName() + ".files", f);
            Intent i = new Intent(Intent.ACTION_VIEW);
            i.setDataAndType(uri, "application/vnd.android.package-archive");
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
        } catch (Exception e) {
            alert("설치 화면을 열지 못했습니다", String.valueOf(e.getMessage()));
        }
    }

    @Override
    protected void onRestart() {
        super.onRestart();
        if (pendingApk != null && Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && getPackageManager().canRequestPackageInstalls()) {
            installApk(pendingApk);
        }
    }

    @Override
    boolean onBack() {
        return false;
    }
}
