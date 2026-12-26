package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   ✉️ 메일 확인 — 내 메일함(포털 webmail: 회사 메일 서버를 그대로 읽는다)
// ════════════════════════════════════════════════════════════════════
//   ⭐ 메일함(받은·보낸·임시…) 칩 · 안 읽음/별표/첨부 칩 · 찾기 · 끝까지 내리면 더 불러오기
//   ⭐ 폰: 목록 → 누르면 본문 / 패드: 목록 | 본문 나란히
//   ⭐ 본문에서 답장·전체 답장·전달·안 읽음으로·지우기(휴지통으로 — 영영 지우지 않는다)·첨부 열기
//   ⚠ 메일을 열면 포털이 「읽음」으로 바꾼다(포털 화면과 같다).
//   ⚠ 계정이 아직 없으면(428 NOACCT) 포털 메일 화면에서 한 번 설정하게 안내한다.

import android.annotation.SuppressLint;
import android.content.Intent;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.swiperefreshlayout.widget.SwipeRefreshLayout;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.HashMap;
import java.util.Map;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;

public class MailActivity extends BaseActivity {

    String box = "INBOX", only = "", q = "";
    int page = 1, total = 0;
    Rows rows;
    Split split;
    LinearLayout folderRow, onlyRow;
    EditText search;
    SwipeRefreshLayout swipe;
    FrameLayout listHolder;
    View listView;
    JSONObject cur;
    int curPos = -1;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        setTitles("메일", "받은 편지함");
        tabs("mail");
        wantUid = getIntent().getLongExtra("uid", 0);
        addAction("🔍", v -> {
            search.setVisibility(search.getVisibility() == View.VISIBLE ? View.GONE : View.VISIBLE);
            if (search.getVisibility() == View.VISIBLE) search.requestFocus();
        });
        addAction("✏️", v -> startActivity(new Intent(this, ComposeActivity.class)));

        LinearLayout col = Ui.vbox(this);
        //  👥 개인메일 | 대표메일 — 2026-12-25 사용자 「자기 메일도 별도로 볼 수 있게, 대표메일 · 개인메일」
        //   ⭐ 포털 메일과 같은 스위치(/api/webmail/account 의 use_shared)를 쓴다 — 회사 공용 계정이 있을 때만 보인다.
        acctRow = new LinearLayout(this);
        acctRow.setBackgroundColor(Ui.CARD);
        acctRow.setVisibility(View.GONE);
        String[][] AC = {{"me", "개인메일"}, {"shared", "대표메일"}};
        for (String[] a : AC) {
            TextView t = Ui.tab(this, a[1], false);
            t.setTag(a[0]);
            t.setOnClickListener(v -> switchAcct(a[0].equals("shared")));
            acctRow.addView(t, new LinearLayout.LayoutParams(0, -2, 1f));
        }
        col.addView(acctRow, Ui.fillW());
        acctLine = new View(this);
        acctLine.setBackgroundColor(Ui.LINE);
        acctLine.setVisibility(View.GONE);
        col.addView(acctLine, new LinearLayout.LayoutParams(-1, 1));
        LinearLayout top = Ui.vbox(this);
        int p = Ui.dp(this, 10);
        top.setPadding(p, p, p, 0);
        search = Ui.input(this, "보낸 사람 · 제목 · 내용으로 찾기");
        search.setImeOptions(EditorInfo.IME_ACTION_SEARCH);
        search.setVisibility(View.GONE);
        search.setOnEditorActionListener((v, a, e) -> {
            q = search.getText().toString().trim();
            Ui.hideKeyboard(this);
            reload();
            return true;
        });
        top.addView(search, Ui.fillW());
        folderRow = new LinearLayout(this);
        Ui.add(top, Ui.chipRow(this, folderRow), 8);
        onlyRow = new LinearLayout(this);
        Ui.add(top, Ui.chipRow(this, onlyRow), 8);
        String[][] onlys = {{"", "전체"}, {"unseen", "안 읽음"}, {"flagged", "⭐ 별표"}, {"att", "📎 첨부"}};
        for (String[] o : onlys) {
            TextView c = Ui.chip(this, o[1], o[0].equals(only));
            c.setOnClickListener(v -> {
                only = o[0];
                for (int i = 0; i < onlyRow.getChildCount(); i++) Ui.chipOn((TextView) onlyRow.getChildAt(i), onlys[i][0].equals(only));
                reload();
            });
            Ui.addChip(onlyRow, c);
        }
        col.addView(top);

        rows = new Rows(new Rows.Binder() {
            public View make(android.content.Context c) {
                return row();
            }

            public void bind(View v, JSONObject o, int pos) {
                bindRow(v, o, pos);
            }
        });
        rows.click = this::open;
        swipe = new SwipeRefreshLayout(this);
        swipe.setColorSchemeColors(Ui.ACC);
        listHolder = new FrameLayout(this);
        listView = Rows.list(this, rows);
        listHolder.addView(listView);
        swipe.addView(listHolder);
        swipe.setOnRefreshListener(this::reload);
        col.addView(swipe, new LinearLayout.LayoutParams(-1, 0, 1f));

        split = new Split(col);
        setBody(split.box);
        loadAcct();
        loadFolders();
        reload();
    }

    long wantUid;     //  ✉ 메일 알림을 눌러 들어왔으면 그 메일

    @Override
    protected void onResume() {
        super.onResume();
        ChatWatch.viewingMail = true;
    }

    @Override
    protected void onPause() {
        ChatWatch.viewingMail = false;
        super.onPause();
    }

    LinearLayout acctRow;
    View acctLine;
    boolean usingShared;

    void markAcct(boolean shared, String email) {
        usingShared = shared;
        for (int i = 0; i < acctRow.getChildCount(); i++) {
            TextView t = (TextView) acctRow.getChildAt(i);
            Ui.tabOn(t, "shared".equals(t.getTag()) == shared);
        }
        if (email != null && !email.isEmpty()) subAddr = email;
    }

    String subAddr = "";

    void loadAcct() {
        quietGet("/api/webmail/account", j -> {
            if (!j.optBoolean("shared_available")) return;      //  회사 공용 계정이 없으면 스위치를 안 보인다
            JSONObject a = j.optJSONObject("account");
            markAcct(a != null ? a.optBoolean("shared") : j.optBoolean("use_shared"), a == null ? "" : Api.s(a, "email"));
            acctRow.setVisibility(View.VISIBLE);
            acctLine.setVisibility(View.VISIBLE);
        });
    }

    void switchAcct(boolean shared) {
        if (shared == usingShared) return;
        run(() -> {
            Api.post("/api/webmail/account", new JSONObject().put("use_shared", shared));
            return Api.get("/api/webmail/account");
        }, j -> {
            JSONObject a = j.optJSONObject("account");
            boolean nowShared = a != null && a.optBoolean("shared");
            if (!shared && nowShared) {
                //  내 계정이 없으면 포털이 공용으로 붙여 준다 — 그대로 두고 알려 준다
                markAcct(true, Api.s(a, "email"));
                alert("개인 메일 계정이 없습니다", "포털 메일 화면의 ⚙(계정 설정)에서 내 메일 아이디 · 비밀번호를 한 번 넣어 주시면 여기서도 개인메일을 볼 수 있습니다.");
                return;
            }
            markAcct(nowShared, a == null ? "" : Api.s(a, "email"));
            toast((nowShared ? "대표메일" : "개인메일") + (a == null ? "" : " · " + Api.s(a, "email")));
            box = "INBOX";
            setTitles("메일", "받은 편지함");
            split.clear();
            loadFolders();
            reload();
        });
    }

    void quietGet(String path, Done<JSONObject> ok) {
        Api.IO.execute(() -> {
            try {
                JSONObject j = Api.get(path);
                runOnUiThread(() -> {
                    if (!isFinishing()) ok.ok(j);
                });
            } catch (Exception ignore) {
            }
        });
    }

    @Override
    boolean onBack() {
        return split.back();
    }

    // ── 메일함 ────────────────────────────────────────────────
    void loadFolders() {
        run(() -> Api.get("/api/webmail/folders"), j -> {
            folderRow.removeAllViews();
            JSONArray f = Api.arr(j, "folders");
            for (int i = 0; i < f.length(); i++) {
                JSONObject o = f.optJSONObject(i);
                if (o == null) continue;
                String path = Api.s(o, "path");
                String kind = Api.s(o, "kind");
                String label = Api.s(o, "label");
                if (label.isEmpty()) label = path;
                int un = o.optInt("unseen");
                TextView c = Ui.chip(this, label + (un > 0 ? " " + un : ""), path.equals(box));
                c.setTag(path);
                final String lb = label;
                c.setOnClickListener(v -> {
                    box = path;
                    setTitles("메일", lb);
                    for (int k = 0; k < folderRow.getChildCount(); k++) {
                        View ch = folderRow.getChildAt(k);
                        Ui.chipOn((TextView) ch, path.equals(ch.getTag()));
                    }
                    reload();
                });
                if (kind.equals("INBOX")) folderRow.addView(c, 0, chipLp());
                else Ui.addChip(folderRow, c);
            }
        }, this::noAccount);
    }

    LinearLayout.LayoutParams chipLp() {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        p.rightMargin = Ui.dp(this, 8);
        return p;
    }

    boolean noAccount(Api.Err e) {
        if (e.code != 428) return false;
        swipe.setRefreshing(false);
        listHolder.removeAllViews();
        LinearLayout l = Ui.vbox(this);
        l.addView(Ui.empty(this, "📭", "내 메일 계정이 아직 없습니다", e.getMessage() + "\n포털 메일 화면에서 한 번만 설정하면 앱에서도 바로 보입니다."));
        LinearLayout.LayoutParams bp = Ui.margins(this, 24, 0, 24, 0);
        l.addView(Ui.button(this, "포털 메일 화면에서 설정", true, v -> openWeb("/mail")), bp);
        listHolder.addView(l);
        return true;
    }

    // ── 목록 ────────────────────────────────────────────────
    void reload() {
        page = 1;
        split.clear();
        load(false);
    }

    void load(boolean more) {
        String path = "/api/webmail/list?box=" + Api.enc(box) + "&page=" + page
                + (q.isEmpty() ? "" : "&q=" + Api.enc(q)) + (only.isEmpty() ? "" : "&only=" + only);
        run(() -> Api.get(path), j -> {
            swipe.setRefreshing(false);
            if (listView.getParent() == null) {
                listHolder.removeAllViews();
                listHolder.addView(listView);
            }
            total = j.optInt("total");
            JSONArray a = Api.arr(j, "rows");
            List<JSONObject> l = new ArrayList<>();
            for (int i = 0; i < a.length(); i++) l.add(a.optJSONObject(i));
            if (more) rows.append(l);
            else rows.set(l);
            if (!more && wantUid > 0) {
                for (int k = 0; k < l.size(); k++) if (l.get(k).optLong("uid") == wantUid) {
                    open(l.get(k), k);
                    break;
                }
                wantUid = 0;
            }
            rows.more = (rows.data.size() < total && !l.isEmpty()) ? () -> {
                page++;
                load(true);
            } : null;
            if (!more && l.isEmpty()) {
                listHolder.removeAllViews();
                listHolder.addView(Ui.empty(this, "📭", q.isEmpty() ? "메일이 없습니다" : "찾는 메일이 없습니다", null));
            }
        }, e -> {
            swipe.setRefreshing(false);
            return noAccount(e);
        });
    }

    View row() {
        LinearLayout v = Ui.vbox(this);
        int p = Ui.dp(this, 12);
        v.setPadding(p, Ui.dp(this, 10), p, Ui.dp(this, 10));
        LinearLayout l1 = Ui.hbox(this);
        TextView from = Ui.one(this, "", 15, Ui.TEXT, false);
        from.setId(1);
        l1.addView(from, Ui.weight(1));
        TextView date = Ui.one(this, "", 12.5f, Ui.MUTE, false);
        date.setId(2);
        l1.addView(date);
        v.addView(l1);
        TextView subj = Ui.one(this, "", 14.5f, Ui.TEXT, false);
        subj.setId(3);
        subj.setPadding(0, Ui.dp(this, 3), 0, 0);
        v.addView(subj);
        return v;
    }

    void bindRow(View v, JSONObject o, int pos) {
        Rows.rowBg(v, pos == rows.selected);
        boolean seen = o.optBoolean("seen");
        JSONObject f = o.optJSONObject("from");
        String who = f == null ? "" : (Api.s(f, "name").isEmpty() ? Api.s(f, "address") : Api.s(f, "name"));
        if (box.toLowerCase(Locale.ROOT).contains("sent")) {
            JSONArray to = Api.arr(o, "to");
            JSONObject t0 = to.optJSONObject(0);
            if (t0 != null) who = "→ " + (Api.s(t0, "name").isEmpty() ? Api.s(t0, "address") : Api.s(t0, "name"));
        }
        TextView from = v.findViewById(1);
        from.setText((seen ? "" : "● ") + who);
        from.setTypeface(Typeface.DEFAULT, seen ? Typeface.NORMAL : Typeface.BOLD);
        from.setTextColor(seen ? Ui.TEXT : Ui.ACC);
        ((TextView) v.findViewById(2)).setText(shortDate(Api.s(o, "date")));
        TextView s = v.findViewById(3);
        String subj = Api.s(o, "subject");
        s.setText((o.optBoolean("flagged") ? "⭐ " : "") + (o.optBoolean("att") ? "📎 " : "") + (o.optBoolean("answered") ? "↩ " : "")
                + (subj.isEmpty() ? "(제목 없음)" : subj));
        s.setTypeface(Typeface.DEFAULT, seen ? Typeface.NORMAL : Typeface.BOLD);
    }

    static Date parse(String iso) {
        if (iso == null || iso.length() < 19) return null;
        try {
            SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.ROOT);
            f.setTimeZone(TimeZone.getTimeZone("UTC"));
            return f.parse(iso.substring(0, 19));
        } catch (Exception e) {
            return null;
        }
    }

    static String shortDate(String iso) {
        Date d = parse(iso);
        if (d == null) return iso == null ? "" : iso;
        String day = new SimpleDateFormat("yyyyMMdd", Locale.ROOT).format(d);
        String today = new SimpleDateFormat("yyyyMMdd", Locale.ROOT).format(new Date());
        if (day.equals(today)) return new SimpleDateFormat("a h:mm", Locale.KOREA).format(d);
        if (day.substring(0, 4).equals(today.substring(0, 4))) return new SimpleDateFormat("M월 d일", Locale.KOREA).format(d);
        return new SimpleDateFormat("yy.M.d", Locale.KOREA).format(d);
    }

    static String longDate(String iso) {
        Date d = parse(iso);
        return d == null ? (iso == null ? "" : iso) : new SimpleDateFormat("yyyy년 M월 d일 (E) a h:mm", Locale.KOREA).format(d);
    }

    // ── 본문 ────────────────────────────────────────────────
    void open(JSONObject row, int pos) {
        String uid = Api.s(row, "uid");
        String b = box;
        run(() -> Api.get("/api/webmail/msg?box=" + Api.enc(b) + "&uid=" + Api.enc(uid)), m -> {
            cur = m;
            curPos = pos;
            if (!row.optBoolean("seen")) {
                try {
                    row.put("seen", true);
                } catch (Exception ignore) {
                }
                rows.changed(pos);
            }
            split.show(detail(m));
            if (!split.wide) setTitles("메일", Api.s(m, "subject"));
        }, this::noAccount);
    }

    static String addr(JSONObject a) {
        if (a == null) return "";
        String n = Api.s(a, "name"), ad = Api.s(a, "address");
        return n.isEmpty() ? ad : n + " <" + ad + ">";
    }

    static String addrs(JSONArray a) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < a.length(); i++) {
            if (sb.length() > 0) sb.append(", ");
            sb.append(addr(a.optJSONObject(i)));
        }
        return sb.toString();
    }

    /*  📜 2026-12-21 사용자 「메일이 길면 다 안 보여」 → 「올리면 바로 아래로 내려가」
     *   ⚠⚠ 머리(받는 사람·첨부)와 본문을 따로 두면 본문 칸이 작아지고, 둘을 바깥 스크롤로 묶으면 두 스크롤이 다툰다.
     *   ⭐ 스크롤을 하나로: 위에는 짧은 단추 한 줄(답장·전달…)만 앱으로 고정하고,
     *     제목·보낸 사람·받는 사람·날짜·첨부·본문은 **한 장의 HTML** 로 WebView 하나가 혼자 내려간다.
     *     첨부는 hanil-att:번호 링크로 받아 앱의 파일 열기로. */
    @SuppressLint("SetJavaScriptEnabled")
    View detail(JSONObject m) {
        LinearLayout col = Ui.vbox(this);
        LinearLayout bar = Ui.vbox(this);
        int p = Ui.dp(this, 8);
        bar.setPadding(p, p, p, p);
        bar.setBackgroundColor(Ui.CARD);
        LinearLayout acts = new LinearLayout(this);
        bar.addView(Ui.chipRow(this, acts));
        Ui.addChip(acts, act("↩ 답장", v -> reply(m, false, false)));
        Ui.addChip(acts, act("↩↩ 전체 답장", v -> reply(m, true, false)));
        Ui.addChip(acts, act("➜ 전달", v -> reply(m, false, true)));
        Ui.addChip(acts, act("● 안 읽음으로", v -> flag(m, "unseen")));
        Ui.addChip(acts, act("⭐ 별표", v -> flag(m, "flag")));
        Ui.addChip(acts, act("🗑 지우기", v -> confirm("메일 지우기", "이 메일을 휴지통으로 옮길까요?", "지우기", () -> flag(m, "trash"))));
        col.addView(bar, Ui.fillW());
        col.addView(Ui.line(this));

        //  머리 — HTML 로
        StringBuilder hd = new StringBuilder("<div class=hk-head>");
        String subj = Api.s(m, "subject");
        hd.append("<div class=hk-subj>").append(esc(subj.isEmpty() ? "(제목 없음)" : subj)).append("</div>");
        hd.append("<div class=hk-from>").append(esc(addr(m.optJSONObject("from")))).append("</div>");
        String to = addrs(Api.arr(m, "to"));
        String cc = addrs(Api.arr(m, "cc"));
        hd.append("<div class=hk-m>받는 사람: ").append(esc(to)).append("</div>");
        if (!cc.isEmpty()) hd.append("<div class=hk-m>참조: ").append(esc(cc)).append("</div>");
        hd.append("<div class=hk-m>").append(esc(longDate(Api.s(m, "date")))).append("</div>");
        JSONArray atts = Api.arr(m, "atts");
        final Map<String, String[]> attOf = new HashMap<>();
        for (int i = 0; i < atts.length(); i++) {
            JSONObject a = atts.optJSONObject(i);
            if (a == null || a.optBoolean("inline")) continue;
            String name = Api.s(a, "filename");
            String path = "/api/webmail/att?box=" + Api.enc(Api.s(m, "box")) + "&uid=" + Api.enc(Api.s(m, "uid")) + "&i=" + a.optInt("i");
            attOf.put(String.valueOf(a.optInt("i")), new String[]{path, name});
            hd.append("<a class=hk-att href=\"hanil-att:").append(a.optInt("i")).append("\">📎 ").append(esc(name))
                    .append(" <small>(").append(esc(Ui.size(a.optDouble("size")))).append(")</small></a>");
        }
        if (m.optBoolean("hasBlocked")) hd.append("<div class=hk-m>ⓘ 바깥 그림은 막아 두었습니다(포털 설정을 따름)</div>");
        hd.append("</div>");

        WebView w = new WebView(this);
        WebSettings s = w.getSettings();
        s.setJavaScriptEnabled(false);          //  ⚠ 메일 속 스크립트는 돌리지 않는다
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setBuiltInZoomControls(true);
        s.setDisplayZoomControls(false);
        s.setUserAgentString(s.getUserAgentString() + " HanilPortalApp/" + BuildConfig.VERSION_NAME);
        android.webkit.CookieManager.getInstance().setAcceptThirdPartyCookies(w, true);
        w.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                Uri u = req.getUrl();
                String sc = u.getScheme() == null ? "" : u.getScheme();
                if (sc.equals("hanil-att")) {
                    String[] f = attOf.get(u.getSchemeSpecificPart());
                    if (f != null) openFile(f[0], f[1]);
                    return true;
                }
                //  ⭐ 메일 속 링크도 앱 안 창으로(크롬으로 넘기지 않는다). 메일 주소는 앱의 「새 메일」로.
                if (sc.equals("http") || sc.equals("https")) {
                    FileViewActivity.openUrl(MailActivity.this, u.toString());
                    return true;
                }
                if (sc.equals("mailto")) {
                    startActivity(new Intent(MailActivity.this, ComposeActivity.class).putExtra("to", u.getSchemeSpecificPart().replaceAll("\\?.*$", "")));
                    return true;
                }
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, u));
                } catch (Exception ignore) {
                }
                return true;
            }
        });
        String html = Api.s(m, "html");
        String body;
        if (html.trim().isEmpty()) {
            body = "<pre style=\"white-space:pre-wrap;word-break:break-word;font-family:sans-serif;font-size:15px\">"
                    + esc(Api.s(m, "text")) + "</pre>";
        } else {
            body = html;
        }
        String doc = "<!doctype html><html><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
                + "<style>body{margin:0;font-family:sans-serif;font-size:15px;color:#111;word-break:break-word}img{max-width:100%;height:auto}"
                + "table{max-width:100%}blockquote{margin:6px 0;padding-left:10px;border-left:3px solid #ddd;color:#555}"
                + ".hk-head{padding:14px 14px 10px;border-bottom:1px solid #E3E8F0;margin-bottom:12px;line-height:1.5}"
                + ".hk-subj{font-size:19px;font-weight:800;color:#111827}.hk-from{color:#1E5BB8;font-weight:700;font-size:15px;margin-top:6px}"
                + ".hk-m{color:#6B7280;font-size:13.5px;word-break:break-all}"
                + ".hk-att{display:inline-block;margin:8px 6px 0 0;padding:6px 12px;border:1px solid #E1E4E8;border-radius:4px;color:#1E5BB8;text-decoration:none;font-size:14px}"
                + ".hk-att small{color:#6B7280}.hk-body{padding:0 12px 24px}</style></head><body>"
                + Ui.stripPict(hd.toString()) + "<div class=hk-body>" + body + "</div></body></html>";
        w.loadDataWithBaseURL(Api.base + "/", doc, "text/html", "utf-8", null);
        col.addView(w, new LinearLayout.LayoutParams(-1, 0, 1f));
        return col;
    }

    static String esc(String s) {
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;");
    }

    TextView act(String label, View.OnClickListener on) {
        TextView c = Ui.chip(this, label, false);
        c.setOnClickListener(on);
        return c;
    }

    void flag(JSONObject m, String act) {
        JSONObject body = new JSONObject();
        try {
            body.put("box", Api.s(m, "box"));
            body.put("uids", new JSONArray().put(m.optInt("uid")));
            body.put("act", act);
        } catch (Exception ignore) {
        }
        run(() -> Api.post("/api/webmail/act", body), j -> {
            if (act.equals("trash")) {
                toast("휴지통으로 옮겼습니다");
                if (curPos >= 0 && curPos < rows.data.size()) {
                    rows.data.remove(curPos);
                    rows.notifyItemRemoved(curPos);
                    rows.selected = -1;
                }
                if (!split.back()) split.clear();
            } else if (act.equals("unseen")) {
                toast("안 읽음으로 바꿨습니다");
                setSeen(false);
            } else {
                toast("별표를 달았습니다");
            }
        });
    }

    void setSeen(boolean seen) {
        if (curPos < 0 || curPos >= rows.data.size()) return;
        try {
            rows.data.get(curPos).put("seen", seen);
        } catch (Exception ignore) {
        }
        rows.changed(curPos);
    }

    void reply(JSONObject m, boolean all, boolean forward) {
        Intent i = new Intent(this, ComposeActivity.class);
        String subj = Api.s(m, "subject");
        JSONObject from = m.optJSONObject("from");
        String quote = "\n\n-------- 원본 메일 --------\n보낸 사람: " + addr(from) + "\n날짜: " + longDate(Api.s(m, "date"))
                + "\n제목: " + subj + "\n\n" + Api.s(m, "text");
        if (forward) {
            i.putExtra("subject", subj.matches("(?i)^(fw|fwd)[:：].*") ? subj : "FW: " + subj);
            i.putExtra("body", quote);
            i.putExtra("note", "첨부 파일은 전달되지 않습니다 — 필요하면 포털 메일 화면에서 전달해 주세요.");
        } else {
            i.putExtra("to", from == null ? "" : Api.s(from, "address"));
            if (all) {
                List<String> cc = new ArrayList<>();
                for (String k : new String[]{"to", "cc"}) {
                    JSONArray a = Api.arr(m, k);
                    for (int x = 0; x < a.length(); x++) {
                        String ad = Api.s(a.optJSONObject(x), "address");
                        if (!ad.isEmpty() && (from == null || !ad.equalsIgnoreCase(Api.s(from, "address")))) cc.add(ad);
                    }
                }
                i.putExtra("cc", android.text.TextUtils.join(", ", cc));
            }
            i.putExtra("subject", subj.matches("(?i)^re[:：].*") ? subj : "RE: " + subj);
            i.putExtra("body", quote);
            i.putExtra("inReplyTo", Api.s(m, "messageId"));
            i.putExtra("replyUid", Api.s(m, "uid"));
            i.putExtra("replyBox", Api.s(m, "box"));
        }
        startActivity(i);
    }
}
