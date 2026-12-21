package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   ✅ 전자결재 — 결재할 문서를 폰·패드에서 보고 바로 승인·보완 요청·반려
// ════════════════════════════════════════════════════════════════════
//   ⭐ 목록: 「내 차례」 · 「진행 중」 · 「끝난 것」 (포털 /api/apprdoc/list — 달력·v1 앱과 같은 창구)
//   ⭐ 문서: 제목·기안자·결재선(✓ 승인 · ● 지금 차례 · ✕ 반려) → 종이(포털 인쇄 화면 /api/appr/:id/print 를
//           폰 너비에 맞춰 그대로) → 결재 의견 → 첨부 파일 → 내 차례면 아래에 「반려 · 보완 · 승인」
//   ⚠ 종이를 따로 그리지 않는다 — 실제 종이와 달라지면 무엇을 보고 결재했는지가 흐려진다.
//   ⚠ 결재 규칙(순서·대결·반려 사유 필수)은 포털이 정한다. 앱은 POST /api/appr/:id/act 로 묻기만 한다.
//   ⭐ 승인하면 다음 「내 차례」 문서를 바로 연다 — 여러 건을 줄줄이 처리하기 쉽게.
//   패드: 왼쪽 목록 | 오른쪽 문서. 알림(ChatWatch)을 누르면 그 문서가 바로 열린다(extra "doc").

import android.annotation.SuppressLint;
import android.graphics.Color;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import androidx.appcompat.app.AlertDialog;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class ApprActivity extends BaseActivity {

    static final String[][] TABS = {{"mine", "✍ 내 차례"}, {"waiting", "⏳ 진행 중"}, {"done", "📁 끝난 것"}, {"search", "🔎 찾기"}};
    //  🔎 찾기 — 포털 「문서 검색」(/api/appr/search)과 같은 창구. 볼 권한이 있는 문서만 나온다(포털이 거른다).
    static final String[][] FIELDS = {{"", "전체"}, {"title", "제목"}, {"body", "내용"}, {"doc_no", "문서번호"}, {"drafter", "작성자"}, {"approver", "결재자"}, {"file", "첨부파일"}};
    static final String[][] STATES = {{"", "모든 상태"}, {"ing", "결재 중"}, {"done", "완료"}, {"reject", "반려"}, {"back", "보완 요청"}};
    static final String[][] SPANS = {{"0", "모든 기간"}, {"30", "1개월"}, {"90", "3개월"}, {"365", "1년"}};
    String sq = "", sField = "", sState = "", sSpan = "0";
    JSONArray found;
    LinearLayout searchBox;

    String tab = "mine";
    JSONObject list;
    Rows rows;
    Split split;
    FrameLayout holder;
    View listView;
    LinearLayout tabRow;
    int openId;          // 지금 보고 있는 문서
    int wantDoc;         // 알림으로 들어온 문서

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        setTitles("전자결재", "");
        addAction("⟳", v -> load());
        wantDoc = getIntent().getIntExtra("doc", 0);

        LinearLayout col = Ui.vbox(this);
        LinearLayout top = Ui.vbox(this);
        int p = Ui.dp(this, 10);
        top.setPadding(p, p, p, Ui.dp(this, 6));
        tabRow = new LinearLayout(this);
        for (String[] t : TABS) {
            TextView c = Ui.chip(this, t[1], t[0].equals(tab));
            c.setOnClickListener(v -> {
                tab = t[0];
                drawList();
            });
            Ui.addChip(tabRow, c);
        }
        top.addView(Ui.chipRow(this, tabRow));
        searchBox = buildSearch();
        searchBox.setVisibility(View.GONE);
        Ui.add(top, searchBox, 8);
        col.addView(top);
        rows = new Rows(new Rows.Binder() {
            public View make(android.content.Context c) {
                return row();
            }

            public void bind(View v, JSONObject o, int pos) {
                bindRow(v, o, pos);
            }
        });
        rows.click = (o, pos) -> openDoc(o.optInt("id"));
        holder = new FrameLayout(this);
        listView = Rows.list(this, rows);
        holder.addView(listView);
        col.addView(holder, new LinearLayout.LayoutParams(-1, 0, 1f));
        split = new Split(col);
        setBody(split.box);
        load();
    }

    @Override
    protected void onNewIntent(android.content.Intent i) {
        super.onNewIntent(i);
        int d = i.getIntExtra("doc", 0);
        if (d > 0) {
            wantDoc = d;
            load();
        }
    }

    boolean started;

    @Override
    protected void onResume() {
        super.onResume();
        ChatWatch.viewingAppr = true;
        if (started && wantDoc == 0) load();     //  다른 화면(크게 보기 등)에서 돌아오면 새로
        started = true;
    }

    @Override
    protected void onPause() {
        ChatWatch.viewingAppr = false;
        super.onPause();
    }

    @Override
    boolean onBack() {
        if (split.back()) {
            openId = 0;
            return true;
        }
        return false;
    }

    void load() {
        run(() -> Api.get("/api/apprdoc/list"), j -> {
            list = j;
            //  알림으로 들어왔으면 그 문서가 있는 칸으로
            if (wantDoc > 0) {
                for (String[] t : TABS) if (indexIn(t[0], wantDoc) >= 0) tab = t[0];
            } else if (Api.arr(j, "mine").length() == 0 && "mine".equals(tab) && openId == 0 && !started) {
                tab = Api.arr(j, "waiting").length() > 0 ? "waiting" : "done";
            }
            drawList();
            if (wantDoc > 0) {
                int d = wantDoc;
                wantDoc = 0;
                openDoc(d);
            }
        });
    }

    int indexIn(String key, int id) {
        JSONArray a = Api.arr(list, key);
        for (int i = 0; i < a.length(); i++) if (a.optJSONObject(i).optInt("id") == id) return i;
        return -1;
    }

    void drawList() {
        if (list == null) return;
        for (int i = 0; i < tabRow.getChildCount(); i++) {
            boolean srch = "search".equals(TABS[i][0]);
            int n = srch ? 0 : Api.arr(list, TABS[i][0]).length();
            TextView c = (TextView) tabRow.getChildAt(i);
            c.setText(TABS[i][1] + (!srch && (i == 0 || n > 0) ? " " + n : ""));
            Ui.chipOn(c, TABS[i][0].equals(tab));
        }
        boolean srch = "search".equals(tab);
        searchBox.setVisibility(srch ? View.VISIBLE : View.GONE);
        JSONArray a = srch ? (found == null ? new JSONArray() : found) : Api.arr(list, tab);
        List<JSONObject> l = new ArrayList<>();
        for (int i = 0; i < a.length(); i++) l.add(a.optJSONObject(i));
        rows.selected = -1;
        for (int i = 0; i < l.size(); i++) if (l.get(i).optInt("id") == openId) rows.selected = i;
        rows.set(l);
        int mine = Api.arr(list, "mine").length();
        setTitles("전자결재", mine > 0 ? "결재할 문서 " + mine + "건" : "결재할 문서가 없습니다");
        holder.removeAllViews();
        if (srch) {
            int mine2 = Api.arr(list, "mine").length();
            setTitles("전자결재 · 찾기", found == null ? (mine2 > 0 ? "결재할 문서 " + mine2 + "건" : "") : "찾은 문서 " + l.size() + "건");
        }
        if (l.isEmpty()) {
            holder.addView(srch
                    ? Ui.empty(this, "🔎", found == null ? "찾을 낱말을 넣으세요" : "맞는 문서가 없습니다", found == null ? "제목·내용·문서번호·작성자·결재자·첨부파일 이름으로 찾습니다" : "낱말이나 조건을 바꿔 보세요")
                    : Ui.empty(this, "✅", "mine".equals(tab) ? "지금 결재할 문서가 없습니다" : "문서가 없습니다", null));
        } else {
            holder.addView(listView);
        }
    }

    View row() {
        LinearLayout r = Ui.vbox(this);
        int p = Ui.dp(this, 14);
        r.setPadding(p, Ui.dp(this, 12), p, Ui.dp(this, 12));
        LinearLayout h = Ui.hbox(this);
        TextView st = Ui.tag(this, "", Ui.ACC, Ui.ACC_BG);
        st.setId(1);
        h.addView(st);
        TextView k = Ui.one(this, "", 12.5f, Ui.MUTE, false);
        k.setId(2);
        k.setPadding(Ui.dp(this, 8), 0, 0, 0);
        h.addView(k, Ui.weight(1));
        r.addView(h, Ui.fillW());
        TextView t = Ui.text(this, "", 16, Ui.TEXT, true);
        t.setId(3);
        t.setMaxLines(2);
        t.setPadding(0, Ui.dp(this, 5), 0, 0);
        r.addView(t);
        TextView w = Ui.one(this, "", 13, Ui.MUTE, false);
        w.setId(4);
        r.addView(w);
        TextView ln = Ui.one(this, "", 12.5f, Ui.TEXT, false);
        ln.setId(5);
        r.addView(ln);
        return r;
    }

    void bindRow(View v, JSONObject o, int pos) {
        Rows.rowBg(v, pos == rows.selected);
        String status = Api.s(o, "status");
        String state = Api.s(o, "state");      //  찾기 결과는 state(ing·done·reject·back)로 온다
        if (status.isEmpty()) status = "done".equals(state) ? "approved" : "reject".equals(state) ? "rejected" : "back".equals(state) ? "back" : "wait";
        TextView st = v.findViewById(1);
        boolean mineTab = "mine".equals(tab);
        if (mineTab) style(st, "내 차례", Ui.RED, Ui.RED_BG);
        else if ("back".equals(status)) style(st, "보완 요청", Ui.ORANGE, Ui.ORANGE_BG);
        else if ("approved".equals(status)) style(st, "결재 완료", Ui.GREEN, Ui.GREEN_BG);
        else if ("rejected".equals(status)) style(st, "반려", Ui.RED, Ui.RED_BG);
        else style(st, "결재 중", Ui.ACC, Ui.ACC_BG);
        String kind = Api.s(o, "kind_label").isEmpty() ? Api.s(o, "kind") : Api.s(o, "kind_label");
        ((TextView) v.findViewById(2)).setText(ItemsActivity.join(" · ", kind, Api.s(o, "doc_no")));
        ((TextView) v.findViewById(3)).setText(Api.s(o, "title"));
        String at = Api.s(o, "created_at");
        String by = Api.s(o, "created_by").isEmpty() ? Api.s(o, "drafter_name") : Api.s(o, "created_by");
        ((TextView) v.findViewById(4)).setText("👤 " + by + (at.length() >= 10 ? " · " + at.substring(0, Math.min(16, at.length())) : ""));
        StringBuilder sb = new StringBuilder();
        JSONArray ap = Api.arr(o, "approvers");
        for (int i = 0; i < ap.length(); i++) {
            JSONObject x = ap.optJSONObject(i);
            String s = Api.s(x, "state");
            sb.append(i > 0 ? "  " : "").append("ok".equals(s) ? "✓" : "reject".equals(s) ? "✕" : "·").append(Api.s(x, "who"));
        }
        JSONObject nx = o.optJSONObject("next");
        if (nx != null && !mineTab) sb.append("   → 지금 ").append(Api.s(nx, "who"));
        if (sb.length() == 0 && !Api.s(o, "snip").isEmpty()) sb.append("🔎 ").append(Api.s(o, "snip"));
        if (sb.length() == 0 && Api.n(o, "amount") > 0) sb.append("💰 ").append(Ui.won(Api.n(o, "amount")));
        TextView l5 = v.findViewById(5);
        l5.setText(sb.toString());
        l5.setVisibility(sb.length() == 0 ? View.GONE : View.VISIBLE);
    }

    LinearLayout buildSearch() {
        LinearLayout b = Ui.vbox(this);
        LinearLayout r = Ui.hbox(this);
        android.widget.EditText e = Ui.input(this, "제목 · 내용 · 문서번호 · 이름");
        e.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH);
        e.setOnEditorActionListener((v, id, ev) -> {
            sq = e.getText().toString().trim();
            Ui.hideKeyboard(this);
            search();
            return true;
        });
        r.addView(e, Ui.weight(1));
        TextView go = Ui.button(this, "찾기", true, v -> {
            sq = e.getText().toString().trim();
            Ui.hideKeyboard(this);
            search();
        });
        LinearLayout.LayoutParams gp = new LinearLayout.LayoutParams(-2, -2);
        gp.leftMargin = Ui.dp(this, 8);
        r.addView(go, gp);
        b.addView(r, Ui.fillW());
        Ui.add(b, chips(FIELDS, () -> sField, x -> sField = x), 8);
        Ui.add(b, chips(STATES, () -> sState, x -> sState = x), 6);
        Ui.add(b, chips(SPANS, () -> sSpan, x -> sSpan = x), 6);
        return b;
    }

    interface Get {
        String get();
    }

    View chips(String[][] opts, Get cur, Done<String> set) {
        LinearLayout row = new LinearLayout(this);
        List<TextView> all = new ArrayList<>();
        for (String[] o : opts) {
            TextView c = Ui.chip(this, o[1], o[0].equals(cur.get()));
            all.add(c);
            c.setOnClickListener(v -> {
                set.ok(o[0]);
                for (int i = 0; i < all.size(); i++) Ui.chipOn(all.get(i), opts[i][0].equals(cur.get()));
                if (found != null || !sq.isEmpty()) search();
            });
            Ui.addChip(row, c);
        }
        return Ui.chipRow(this, row);
    }

    void search() {
        if (sq.isEmpty() && sState.isEmpty() && "0".equals(sSpan)) {
            toast("찾을 낱말을 넣으세요");
            return;
        }
        StringBuilder u = new StringBuilder("/api/appr/search?q=").append(Api.enc(sq));
        if (!sField.isEmpty()) u.append("&field=").append(sField);
        if (!sState.isEmpty()) u.append("&state=").append(sState);
        if (!"0".equals(sSpan)) {
            java.util.Calendar c = java.util.Calendar.getInstance();
            c.add(java.util.Calendar.DATE, -Integer.parseInt(sSpan));
            u.append("&from=").append(new java.text.SimpleDateFormat("yyyy-MM-dd", java.util.Locale.KOREA).format(c.getTime()));
        }
        run(() -> Api.get(u.toString()), j -> {
            found = Api.arr(j, "rows");
            if (j.optInt("total") > found.length()) toast("앞 " + found.length() + "건만 보입니다 (모두 " + j.optInt("total") + "건) — 낱말을 더 넣어 좁혀 보세요");
            drawList();
        });
    }

    static void style(TextView t, String s, int fg, int bg) {
        t.setText(s);
        t.setTextColor(fg);
        t.setBackground(Ui.box(bg, 6, 0, t.getContext()));
    }

    // ══════════════ 문서 ══════════════
    void openDoc(int id) {
        openId = id;
        ChatWatch.apprSeen(this, id);
        drawList();
        run(() -> Api.get("/api/appr/" + id), j -> {
            if (openId != id) return;
            split.show(docView(j));
            JSONObject d = j.optJSONObject("doc");
            if (!split.wide) setTitles("결재 문서", Api.s(d, "doc_no"));
        });
    }

    @SuppressLint("SetJavaScriptEnabled")
    View docView(JSONObject j) {
        JSONObject d = j.optJSONObject("doc");
        int id = d == null ? 0 : d.optInt("id");
        boolean myTurn = j.optBoolean("my_turn");
        LinearLayout outer = Ui.vbox(this);
        ScrollView sv = new ScrollView(this);
        LinearLayout col = Ui.vbox(this);
        int p = Ui.dp(this, 12);
        col.setPadding(p, p, p, Ui.dp(this, 24));
        sv.addView(col);
        outer.addView(sv, new LinearLayout.LayoutParams(-1, 0, 1f));

        // 머리
        LinearLayout c = Ui.card(this);
        LinearLayout h = Ui.hbox(this);
        String state = Api.s(d, "state");
        TextView st = Ui.tag(this, "", Ui.ACC, Ui.ACC_BG);
        if (myTurn) style(st, "내 차례", Ui.RED, Ui.RED_BG);
        else if ("done".equals(state)) style(st, "결재 완료", Ui.GREEN, Ui.GREEN_BG);
        else if ("reject".equals(state)) style(st, "반려", Ui.RED, Ui.RED_BG);
        else if ("back".equals(state)) style(st, "보완 요청", Ui.ORANGE, Ui.ORANGE_BG);
        else if ("ing".equals(state)) style(st, "결재 중", Ui.ACC, Ui.ACC_BG);
        else style(st, state, Ui.MUTE, Ui.BG);
        h.addView(st);
        if (d != null && d.optInt("urgent") > 0) h.addView(Ui.tag(this, "긴급", Ui.RED, Ui.RED_BG), Ui.margins(this, 6, 0, 0, 0));
        TextView kd = Ui.one(this, ItemsActivity.join(" · ", Api.s(d, "kind_label"), Api.s(d, "doc_no")), 12.5f, Ui.MUTE, false);
        kd.setPadding(Ui.dp(this, 8), 0, 0, 0);
        h.addView(kd, Ui.weight(1));
        c.addView(h, Ui.fillW());
        TextView tt = Ui.text(this, Api.s(d, "title"), 19, Ui.INK, true);
        tt.setPadding(0, Ui.dp(this, 8), 0, 0);
        c.addView(tt);
        c.addView(Ui.text(this, "👤 " + (Api.s(d, "drafter_name").isEmpty() ? Api.s(d, "drafter") : Api.s(d, "drafter_name")) + " · " + Api.s(d, "created_at"), 14, Ui.MUTE, false));
        if (Api.n(d, "amount") > 0) c.addView(Ui.text(this, "💰 " + Ui.won(Api.n(d, "amount")), 15, Ui.TEXT, true));
        if ("back".equals(state) && !Api.s(d, "back_why").isEmpty()) {
            TextView bw = Ui.text(this, "↩ 보완 요청 — " + Api.s(d, "back_name") + ": " + Api.s(d, "back_why"), 13.5f, Ui.ORANGE, true);
            bw.setPadding(0, Ui.dp(this, 6), 0, 0);
            c.addView(bw);
        }
        // 결재선
        LinearLayout line = new LinearLayout(this);
        JSONArray steps = Api.arr(j, "steps");
        List<JSONObject> notes = new ArrayList<>();
        for (int i = 0; i < steps.length(); i++) {
            JSONObject x = steps.optJSONObject(i);
            String role = Api.s(x, "role");
            if ("작성".equals(role)) continue;
            String s = Api.s(x, "state");
            String nm = Api.s(x, "name").isEmpty() ? Api.s(x, "username") : Api.s(x, "name");
            int fg, bg;
            String mark;
            if ("ok".equals(s)) { fg = Ui.GREEN; bg = Ui.GREEN_BG; mark = "✓"; }
            else if ("reject".equals(s)) { fg = Ui.RED; bg = Ui.RED_BG; mark = "✕"; }
            else if ("back".equals(s)) { fg = Ui.ORANGE; bg = Ui.ORANGE_BG; mark = "↩"; }
            else if (x.optBoolean("now")) { fg = Color.WHITE; bg = Ui.ACC; mark = "●"; }
            else if ("참조".equals(role)) { fg = Color.parseColor("#6A4FB3"); bg = Color.parseColor("#F3F0FB"); mark = "👁"; }
            else { fg = Ui.MUTE; bg = Ui.BG; mark = "○"; }
            TextView t = Ui.tag(this, mark + " " + role + " " + nm, fg, bg);
            Ui.addChip(line, t);
            if (!Api.s(x, "comment").isEmpty()) notes.add(x);
        }
        if (line.getChildCount() > 0) Ui.add(c, Ui.chipRow(this, line), 10);
        col.addView(c, Ui.fillW());

        // 결재 의견
        if (!notes.isEmpty()) {
            LinearLayout cm = Ui.card(this);
            cm.addView(Ui.text(this, "💬 결재 의견", 15, Ui.INK, true));
            for (JSONObject x : notes) {
                String nm = Api.s(x, "name").isEmpty() ? Api.s(x, "username") : Api.s(x, "name");
                String at = Api.s(x, "acted_at");
                TextView t = Ui.text(this, nm + (at.length() >= 16 ? " (" + at.substring(5, 16) + ")" : "") + " — " + Api.s(x, "comment"), 14, Ui.TEXT, false);
                t.setPadding(0, Ui.dp(this, 6), 0, 0);
                cm.addView(t);
            }
            Ui.add(col, cm, 10);
        }

        // 종이 — 포털 인쇄 화면을 폰 너비에 맞춰 그대로
        LinearLayout pc = Ui.card(this);
        pc.setPadding(0, 0, 0, 0);
        LinearLayout ph = Ui.hbox(this);
        ph.setPadding(Ui.dp(this, 14), Ui.dp(this, 10), Ui.dp(this, 8), Ui.dp(this, 6));
        ph.addView(Ui.text(this, "📄 문서", 15, Ui.INK, true), Ui.weight(1));
        TextView big = Ui.chip(this, "🔍 크게 보기", false);
        big.setOnClickListener(v -> openWeb("/api/appr/" + id + "/print"));
        ph.addView(big);
        pc.addView(ph, Ui.fillW());
        WebView wv = new WebView(this);
        WebSettings ws = wv.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setUseWideViewPort(true);
        ws.setLoadWithOverviewMode(true);
        ws.setBuiltInZoomControls(true);
        ws.setDisplayZoomControls(false);
        ws.setUserAgentString(Api.ua());
        wv.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                //  종이 안 링크(첨부 등)는 앱의 파일 열기로
                String u = req.getUrl().toString();
                String path = u.startsWith(Api.base) ? u.substring(Api.base.length()) : u;
                if (path.startsWith("/")) openFile(path, Api.dec(path.substring(path.lastIndexOf('/') + 1).replaceAll("\\?.*$", "")));
                else if (u.startsWith("http")) FileViewActivity.openUrl(ApprActivity.this, u);
                return true;
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                view.evaluateJavascript("(function(){var s=document.createElement('style');s.textContent='.noprint,.ppbar{display:none!important}html,body{margin:0!important;background:#fff!important}';document.head.appendChild(s);})()", null);
            }
        });
        int paperH = (int) (getResources().getDisplayMetrics().heightPixels * (split.wide ? 0.75 : 0.62));
        pc.addView(wv, new LinearLayout.LayoutParams(-1, paperH));
        wv.loadUrl(Api.url("/api/appr/" + id + "/print"));
        Ui.add(col, pc, 10);

        // 첨부
        Map<String, String> files = filesOf(Api.s(j, "body"));
        if (!files.isEmpty()) {
            LinearLayout fc = Ui.card(this);
            fc.addView(Ui.text(this, "📎 첨부 " + files.size() + "개", 15, Ui.INK, true));
            for (Map.Entry<String, String> f : files.entrySet()) {
                TextView t = Ui.text(this, "📄 " + f.getValue(), 15, Ui.ACC, false);
                t.setPadding(0, Ui.dp(this, 10), 0, Ui.dp(this, 10));
                t.setOnClickListener(v -> openFile(f.getKey(), f.getValue()));
                fc.addView(t);
                fc.addView(Ui.line(this));
            }
            Ui.add(col, fc, 10);
        }

        // 내 차례면 아래에 큰 단추
        if (myTurn) {
            LinearLayout ab = Ui.hbox(this);
            ab.setBackgroundColor(Color.WHITE);
            int q = Ui.dp(this, 10);
            ab.setPadding(q, q, q, q);
            TextView rej = Ui.dangerButton(this, "반려", v -> act(id, "reject"));
            TextView back = Ui.button(this, "보완 요청", false, v -> act(id, "back"));
            TextView ok = Ui.button(this, "✓ 승인", true, v -> act(id, "ok"));
            ok.setTextSize(18);
            int bh = Ui.dp(this, 54);
            ab.addView(rej, new LinearLayout.LayoutParams(0, bh, 1));
            LinearLayout.LayoutParams lb = new LinearLayout.LayoutParams(0, bh, 1.2f);
            lb.leftMargin = q;
            ab.addView(back, lb);
            LinearLayout.LayoutParams lo = new LinearLayout.LayoutParams(0, bh, 1.6f);
            lo.leftMargin = q;
            ab.addView(ok, lo);
            View sep = new View(this);
            sep.setBackgroundColor(Ui.LINE);
            outer.addView(sep, new LinearLayout.LayoutParams(-1, 1));
            outer.addView(ab, Ui.fillW());
        }
        return outer;
    }

    /** 종이 안의 첨부 링크 — 포털 화면(fileListOf)과 같은 잣대 */
    static Map<String, String> filesOf(String body) {
        Map<String, String> out = new LinkedHashMap<>();
        Matcher m = Pattern.compile("href\\s*=\\s*\"(/api/appr/file/[^\"?]+)[^\"]*\"[^>]*>([\\s\\S]*?)</a>", Pattern.CASE_INSENSITIVE).matcher(body == null ? "" : body);
        while (m.find()) put(out, m.group(1), m.group(2));
        m = Pattern.compile("href\\s*=\\s*\"/pdfview\\?src=([^\"&]+)[^\"]*\"[^>]*>([\\s\\S]*?)</a>", Pattern.CASE_INSENSITIVE).matcher(body == null ? "" : body);
        while (m.find()) put(out, Api.dec(m.group(1)), m.group(2));
        return out;
    }

    static void put(Map<String, String> out, String url, String label) {
        if (url == null || url.isEmpty() || out.containsKey(url)) return;
        String name = label.replaceAll("<[^>]+>", "").replaceAll("&amp;", "&").replaceFirst("^\\s*📎\\s*", "").trim();
        if (name.isEmpty()) name = Api.dec(url.substring(url.lastIndexOf('/') + 1));
        out.put(url, name);
    }

    // ══════════════ 승인 · 보완 요청 · 반려 ══════════════
    void act(int id, String kind) {
        EditText e = Ui.input(this, "ok".equals(kind) ? "의견 (없어도 됩니다)" : "reject".equals(kind) ? "반려 사유 (꼭 적어 주세요)" : "무엇을 보완해야 하나요? (쓴 사람에게 그대로 갑니다)");
        e.setSingleLine(false);
        e.setMinLines(2);
        FrameLayout w = new FrameLayout(this);
        int p = Ui.dp(this, 20);
        w.setPadding(p, Ui.dp(this, 8), p, 0);
        w.addView(e);
        String title = "ok".equals(kind) ? "이 문서를 승인할까요?" : "reject".equals(kind) ? "반려" : "보완 요청";
        String yes = "ok".equals(kind) ? "승인" : "reject".equals(kind) ? "반려하기" : "보완 요청 보내기";
        AlertDialog dlg = new AlertDialog.Builder(this).setTitle(title).setView(w)
                .setPositiveButton(yes, null).setNegativeButton("취소", null).create();
        dlg.setOnShowListener(x -> dlg.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String cm = e.getText().toString().trim();
            if (!"ok".equals(kind) && cm.isEmpty()) {
                e.setError("reject".equals(kind) ? "반려 사유를 적어 주세요" : "보완할 것을 적어 주세요");
                return;
            }
            dlg.dismiss();
            send(id, kind, cm);
        }));
        dlg.show();
    }

    void send(int id, String kind, String cm) {
        run(() -> Api.post("/api/appr/" + id + "/act", new JSONObject().put("act", kind).put("comment", cm)), j -> {
            feedback(true);
            String st = Api.s(j, "state");
            toast("ok".equals(kind) ? ("done".equals(st) ? "승인했습니다 — 결재가 끝났습니다" : "승인했습니다 — 다음 결재자에게 넘어갔습니다")
                    : "reject".equals(kind) ? "반려했습니다" : "보완 요청을 보냈습니다");
            //  다음 「내 차례」 문서를 바로 연다
            JSONArray mine = Api.arr(list, "mine");
            int next = 0;
            boolean after = false;
            for (int i = 0; i < mine.length(); i++) {
                int x = mine.optJSONObject(i).optInt("id");
                if (after) {
                    next = x;
                    break;
                }
                if (x == id) after = true;
            }
            if (next == 0) for (int i = 0; i < mine.length(); i++) if (mine.optJSONObject(i).optInt("id") != id) {
                next = mine.optJSONObject(i).optInt("id");
                break;
            }
            ChatWatch.apprSeen(this, id);
            if (next > 0) {
                wantDoc = next;
            } else {
                openId = 0;
                split.clear();
            }
            load();
        }, e -> {
            feedback(false);
            return false;
        });
    }
}
