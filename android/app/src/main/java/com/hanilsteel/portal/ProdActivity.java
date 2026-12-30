package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   🏭 생산 관리 확인 — 관리자가 폰·패드로 오늘 생산을 한눈에
// ════════════════════════════════════════════════════════════════════
//   ⭐ ① 계획 대비 실적(포털 prodnow: 하루·주·월) ② 작업지시 진행(지연·임박·진행·지시·대기)
//      ③ 오늘 현장(출근·납기 지남·오늘 납기·만드는 중) ④ 시간대별 생산(설비 × 시간, 빠진 시간 빨강)
//      ⑤ 품번별 실적
//   ⭐ 패드는 카드 두 줄로 나란히. 1분마다 저절로 새로 고친다(화면을 보고 있을 때만).
//   ⚠ 권한이 없는 카드는 「권한 없음」으로만 — 다른 카드는 그대로 보인다.

import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import androidx.swiperefreshlayout.widget.SwipeRefreshLayout;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Calendar;
import java.util.Locale;

public class ProdActivity extends BaseActivity {

    String mode = "day";
    Calendar day = Calendar.getInstance();
    LinearLayout page, left, right, modeRow;
    TextView dayV;
    SwipeRefreshLayout swipe;
    final Runnable tick = new Runnable() {
        public void run() {
            load();
            Api.UI.postDelayed(this, 60_000);
        }
    };

    static final String[][] MODES = {{"day", "하루"}, {"week", "주"}, {"month", "월"}};

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        setTitles("생산 현황", "계획 대비 실적 · 작업지시 · 현장");
        addAction("✍", v -> startActivity(new android.content.Intent(this, ProdWorkActivity.class)));
        addAction("⟳", v -> load());
        swipe = new SwipeRefreshLayout(this);
        swipe.setColorSchemeColors(Ui.ACC);
        swipe.setOnRefreshListener(this::load);
        ScrollView sv = new ScrollView(this);
        page = Ui.vbox(this);
        int p = Ui.dp(this, 12);
        page.setPadding(p, p, p, Ui.dp(this, 32));
        sv.addView(page);
        swipe.addView(sv);
        setBody(swipe);

        LinearLayout ctl = Ui.hbox(this);
        TextView prev = Ui.button(this, "◀", false, v -> move(-1));
        TextView next = Ui.button(this, "▶", false, v -> move(1));
        dayV = Ui.text(this, "", 16, Ui.TEXT, true);
        dayV.setGravity(Gravity.CENTER);
        dayV.setOnClickListener(v -> {
            day = Calendar.getInstance();
            load();
        });
        ctl.addView(prev, new LinearLayout.LayoutParams(Ui.dp(this, 52), Ui.dp(this, 46)));
        ctl.addView(dayV, Ui.weight(1));
        ctl.addView(next, new LinearLayout.LayoutParams(Ui.dp(this, 52), Ui.dp(this, 46)));
        page.addView(ctl, Ui.fillW());
        modeRow = new LinearLayout(this);
        for (String[] m : MODES) {
            TextView c = Ui.chip(this, m[1], m[0].equals(mode));
            c.setOnClickListener(v -> {
                mode = m[0];
                for (int i = 0; i < modeRow.getChildCount(); i++) Ui.chipOn((TextView) modeRow.getChildAt(i), MODES[i][0].equals(mode));
                load();
            });
            Ui.addChip(modeRow, c);
        }
        Ui.add(page, Ui.chipRow(this, modeRow), 8);

        if (Ui.isWide(this)) {
            LinearLayout two = Ui.hbox(this);
            two.setGravity(Gravity.TOP);
            left = Ui.vbox(this);
            right = Ui.vbox(this);
            two.addView(left, Ui.weight(1));
            LinearLayout.LayoutParams rp = Ui.weight(1);
            rp.leftMargin = Ui.dp(this, 12);
            two.addView(right, rp);
            Ui.add(page, two, 4);
        } else {
            left = Ui.vbox(this);
            right = left;
            Ui.add(page, left, 4);
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        Api.UI.removeCallbacks(tick);
        Api.UI.post(tick);
    }

    @Override
    protected void onPause() {
        super.onPause();
        Api.UI.removeCallbacks(tick);
    }

    void move(int d) {
        int f = mode.equals("month") ? Calendar.MONTH : Calendar.DAY_OF_MONTH;
        day.add(f, mode.equals("week") ? 7 * d : d);
        load();
    }

    String at() {
        return new SimpleDateFormat("yyyy-MM-dd", Locale.ROOT).format(day.getTime());
    }

    void load() {
        String a = at();
        String label = mode.equals("month") ? new SimpleDateFormat("yyyy년 M월", Locale.KOREA).format(day.getTime())
                : new SimpleDateFormat("M월 d일 (E)", Locale.KOREA).format(day.getTime()) + (mode.equals("week") ? " 주" : "");
        boolean isToday = a.equals(new SimpleDateFormat("yyyy-MM-dd", Locale.ROOT).format(new java.util.Date()));
        dayV.setText(label + (isToday && mode.equals("day") ? " · 오늘" : ""));
        left.removeAllViews();
        if (right != left) right.removeAllViews();
        LinearLayout cNow = slot(left, "📊 계획 대비 실적");
        LinearLayout cOrd = slot(right, "🧾 작업지시 진행");
        LinearLayout cFloor = slot(left, "👷 오늘 현장");
        LinearLayout cHour = slot(right, "⏱ 시간대별 생산");
        LinearLayout cParts = slot(left, "🔩 품번별 실적");
        part(cNow, "/api/prodnow?mode=" + mode + "&at=" + a, j -> {
            now(cNow, j);
            parts(cParts, j);
        }, cParts);
        part(cOrd, "/api/planorder/board?limit=30", j -> orders(cOrd, j), null);
        part(cFloor, "/api/statusboard?day=" + a, j -> floor(cFloor, j), null);
        part(cHour, "/api/hourly/board?date=" + a, j -> hourly(cHour, j), null);
    }

    LinearLayout slot(LinearLayout col, String title) {
        LinearLayout c = Ui.card(this);
        c.addView(Ui.title(this, title));
        c.addView(Ui.mute(this, "불러오는 중…"));
        Ui.add(col, c, 10);
        return c;
    }

    void part(LinearLayout c, String path, Done<JSONObject> ok, LinearLayout also) {
        run(() -> Api.get(path), j -> {
            swipe.setRefreshing(false);
            clear(c);
            ok.ok(j);
        }, e -> {
            swipe.setRefreshing(false);
            clear(c);
            c.addView(Ui.mute(this, e.code == 403 ? "🔒 이 카드는 권한이 없습니다" : "못 불러왔습니다 — " + e.getMessage()));
            if (also != null) {
                clear(also);
                also.addView(Ui.mute(this, e.code == 403 ? "🔒 권한이 없습니다" : "—"));
            }
            return true;
        });
    }

    void clear(LinearLayout c) {
        while (c.getChildCount() > 1) c.removeViewAt(1);
    }

    static String pct(JSONObject o, String k) {
        return Api.has(o, k) ? Ui.num(Math.round(Api.n(o, k) * 10) / 10.0) + "%" : "—";
    }

    // ① 계획 대비 실적
    void now(LinearLayout c, JSONObject j) {
        JSONObject s = j.optJSONObject("sum");
        if (s == null) {
            c.addView(Ui.mute(this, "자료가 없습니다"));
            return;
        }
        double rate = Api.n(s, "rate");
        Ui.add(c, Ui.statRow(this, Ui.stat(this, "계획", Ui.num(Api.n(s, "plan")), Ui.TEXT),
                Ui.stat(this, "양품", Ui.num(Api.n(s, "good")), Ui.ACC),
                Ui.stat(this, "달성률", pct(s, "rate"), !Api.has(s, "rate") ? Ui.MUTE : rate >= 100 ? Ui.GREEN : rate >= 80 ? Ui.ORANGE : Ui.RED)), 8);
        Ui.add(c, Ui.statRow(this, Ui.stat(this, "불량", Ui.num(Api.n(s, "bad")), Api.n(s, "bad") > 0 ? Ui.RED : Ui.TEXT),
                Ui.stat(this, "불량률", pct(s, "bad_rate"), Ui.TEXT),
                Ui.stat(this, "생산 금액", Ui.won(Api.n(s, "amt")), Ui.TEXT)), 8);
        if (Api.n(s, "late_n") > 0) {
            TextView t = Ui.text(this, "⚠ 납기 지난 주문 " + Ui.num(Api.n(s, "late_n")) + "건 · " + Ui.num(Api.n(s, "late_qty")) + "개 남음", 14, Ui.RED, true);
            t.setPadding(0, Ui.dp(this, 10), 0, 0);
            c.addView(t);
        }
        JSONObject n = j.optJSONObject("note");
        if (n != null && !(Api.s(n, "good") + Api.s(n, "bad") + Api.s(n, "act")).trim().isEmpty()) {
            c.addView(Ui.kv(this, "특이사항", ItemsActivity.join("\n", Api.s(n, "good"), Api.s(n, "bad"), Api.s(n, "act"))));
        }
        JSONArray bd = Api.arr(j, "by_day");
        if (bd.length() > 0) {
            LinearLayout bars = Ui.vbox(this);
            double max = 1;
            for (int i = 0; i < bd.length(); i++) max = Math.max(max, Api.n(bd.optJSONObject(i), "good"));
            for (int i = 0; i < bd.length(); i++) {
                JSONObject d = bd.optJSONObject(i);
                LinearLayout r = Ui.hbox(this);
                r.setPadding(0, Ui.dp(this, 3), 0, Ui.dp(this, 3));
                String lab = Api.s(d, "d");
                lab = lab.length() >= 10 ? lab.substring(5) : lab;
                r.addView(Ui.one(this, lab + " " + Api.s(d, "dow"), 12.5f, Ui.MUTE, false), new LinearLayout.LayoutParams(Ui.dp(this, 78), -2));
                View bar = new View(this);
                bar.setBackground(Ui.box(Ui.ACC, 4, 0, this));
                float w = (float) (Api.n(d, "good") / max);
                LinearLayout track = Ui.hbox(this);
                track.addView(bar, new LinearLayout.LayoutParams(0, Ui.dp(this, 14), Math.max(0.001f, w)));
                track.addView(new View(this), new LinearLayout.LayoutParams(0, Ui.dp(this, 14), Math.max(0.001f, 1 - w)));
                r.addView(track, Ui.weight(1));
                TextView v = Ui.one(this, Ui.num(Api.n(d, "good")), 12.5f, Ui.TEXT, true);
                v.setGravity(Gravity.END);
                r.addView(v, new LinearLayout.LayoutParams(Ui.dp(this, 64), -2));
                bars.addView(r);
            }
            Ui.add(c, bars, 10);
        }
    }

    // ⑤ 품번별
    void parts(LinearLayout c, JSONObject j) {
        clear(c);
        JSONArray rs = Api.arr(j, "rows");
        if (rs.length() == 0) {
            c.addView(Ui.mute(this, "실적이 없습니다"));
            return;
        }
        LinearLayout h = Ui.hbox(this);
        h.addView(Ui.one(this, "품번", 12.5f, Ui.MUTE, true), Ui.weight(2));
        h.addView(numCell("계획", Ui.MUTE, true), Ui.weight(1));
        h.addView(numCell("양품", Ui.MUTE, true), Ui.weight(1));
        h.addView(numCell("달성", Ui.MUTE, true), Ui.weight(1));
        Ui.add(c, h, 6);
        for (int i = 0; i < rs.length() && i < 25; i++) {
            JSONObject r = rs.optJSONObject(i);
            if (r == null) continue;
            LinearLayout l = Ui.hbox(this);
            l.setPadding(0, Ui.dp(this, 6), 0, Ui.dp(this, 6));
            LinearLayout tx = Ui.vbox(this);
            tx.addView(Ui.one(this, Api.s(r, "part_no"), 14, Ui.TEXT, true));
            tx.addView(Ui.one(this, ItemsActivity.join(" · ", Api.s(r, "part_name"), Api.s(r, "customer")), 12, Ui.MUTE, false));
            l.addView(tx, Ui.weight(2));
            l.addView(numCell(Ui.num(Api.n(r, "plan")), Ui.TEXT, false), Ui.weight(1));
            l.addView(numCell(Ui.num(Api.n(r, "good")) + (Api.n(r, "bad") > 0 ? "\n불량 " + Ui.num(Api.n(r, "bad")) : ""), Ui.ACC, true), Ui.weight(1));
            double rt = Api.n(r, "rate");
            l.addView(numCell(pct(r, "rate"), !Api.has(r, "rate") ? Ui.MUTE : rt >= 100 ? Ui.GREEN : rt >= 80 ? Ui.ORANGE : Ui.RED, true), Ui.weight(1));
            c.addView(Ui.line(this));
            c.addView(l);
        }
        if (rs.length() > 25) c.addView(Ui.mute(this, "… 외 " + (rs.length() - 25) + "품번"));
    }

    TextView numCell(String s, int color, boolean bold) {
        TextView t = Ui.text(this, s, 13.5f, color, bold);
        t.setGravity(Gravity.END);
        return t;
    }

    // ② 작업지시
    void orders(LinearLayout c, JSONObject j) {
        JSONObject k = j.optJSONObject("kpi");
        JSONObject cfg = j.optJSONObject("cfg");
        int red = cfg == null ? 2 : cfg.optInt("red", 2), yel = cfg == null ? 5 : cfg.optInt("yellow", 5);
        if (k != null) {
            LinearLayout chips = new LinearLayout(this);
            String[][] ks = {{"late", "지연"}, {"red", "임박"}, {"yellow", "주의"}, {"doing", "진행 중"}, {"order", "지시"}, {"wait", "대기"}};
            for (String[] x : ks) {
                int n = k.optInt(x[0]);
                boolean hot = n > 0 && (x[0].equals("late") || x[0].equals("red"));
                TextView t = Ui.tag(this, x[1] + " " + n, hot ? Ui.RED : Ui.TEXT, hot ? Ui.RED_BG : Ui.BG);
                LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-2, -2);
                p.rightMargin = Ui.dp(this, 6);
                chips.addView(t, p);
            }
            HorizontalScrollView hs = Ui.chipRow(this, chips);
            Ui.add(c, hs, 8);
        }
        c.addView(Ui.mute(this, "오늘 만든 수량 " + Ui.num(Api.n(j, "today_made")) + " · 기록한 지시 " + j.optInt("today_rows") + "건"));
        JSONArray rs = Api.arr(j, "rows");
        if (rs.length() == 0) c.addView(Ui.mute(this, "열린 작업지시가 없습니다"));
        for (int i = 0; i < rs.length(); i++) {
            JSONObject r = rs.optJSONObject(i);
            if (r == null) continue;
            LinearLayout l = Ui.vbox(this);
            l.setPadding(0, Ui.dp(this, 8), 0, Ui.dp(this, 6));
            LinearLayout h = Ui.hbox(this);
            h.addView(Ui.one(this, (r.optInt("urgent") == 1 ? "🔥 " : "") + Api.s(r, "part_no") + "  " + Api.s(r, "part_name"), 14, Ui.TEXT, true), Ui.weight(1));
            String st = Api.s(r, "state");
            h.addView(Ui.tag(this, st.equals("doing") ? "진행" : st.equals("order") ? "지시" : st.equals("wait") ? "대기" : st, Ui.ACC, Ui.ACC_BG));
            l.addView(h);
            String dd = "";
            int dcol = Ui.MUTE;
            if (Api.has(r, "dday")) {
                int d = r.optInt("dday");
                dd = d < 0 ? "D+" + (-d) + " 지남" : d == 0 ? "오늘 납기" : "D-" + d;
                dcol = d < 0 ? Ui.RED : d <= red ? Ui.RED : d <= yel ? Ui.ORANGE : Ui.GREEN;
            }
            LinearLayout m = Ui.hbox(this);
            m.addView(Ui.one(this, ItemsActivity.join(" · ", Api.s(r, "customer"), Api.s(r, "process"), "남은 " + Ui.num(Api.n(r, "left"))), 12.5f, Ui.MUTE, false), Ui.weight(1));
            if (!dd.isEmpty()) m.addView(Ui.one(this, dd, 12.5f, dcol, true));
            l.addView(m);
            //  진행 막대
            double pc = Api.has(r, "pct") ? Math.max(0, Math.min(100, Api.n(r, "pct"))) : 0;
            LinearLayout track = Ui.hbox(this);
            track.setBackground(Ui.box(Ui.BG, 4, 0, this));
            View fill = new View(this);
            fill.setBackground(Ui.box(pc >= 100 ? Ui.GREEN : Ui.ACC, 4, 0, this));
            track.addView(fill, new LinearLayout.LayoutParams(0, Ui.dp(this, 6), (float) Math.max(0.001, pc)));
            track.addView(new View(this), new LinearLayout.LayoutParams(0, Ui.dp(this, 6), (float) Math.max(0.001, 100 - pc)));
            Ui.add(l, track, 5);
            c.addView(Ui.line(this));
            c.addView(l);
        }
    }

    // ③ 오늘 현장
    void floor(LinearLayout c, JSONObject j) {
        JSONObject p = j.optJSONObject("people");
        if (p != null) {
            Ui.add(c, Ui.statRow(this, Ui.stat(this, "출근", Ui.num(Api.arr(p, "in").length()) + "/" + Ui.num(p.optInt("total")), Ui.ACC),
                    Ui.stat(this, "휴가", Ui.num(Api.arr(p, "leave").length()), Ui.TEXT),
                    Ui.stat(this, "아직", Ui.num(Api.arr(p, "notYet").length()), Api.arr(p, "notYet").length() > 0 ? Ui.ORANGE : Ui.TEXT)), 8);
        }
        JSONObject due = j.optJSONObject("due");
        if (due != null) {
            Ui.add(c, Ui.statRow(this, Ui.stat(this, "납기 지남", Ui.num(due.optInt("late")), due.optInt("late") > 0 ? Ui.RED : Ui.TEXT),
                    Ui.stat(this, "오늘 납기", Ui.num(due.optInt("today")), due.optInt("today") > 0 ? Ui.ORANGE : Ui.TEXT),
                    Ui.stat(this, "2일 안", Ui.num(due.optInt("soon")), Ui.TEXT)), 8);
        }
        JSONArray mk = Api.arr(j, "making");
        if (mk.length() > 0) {
            TextView h = Ui.text(this, "만드는 중", 13.5f, Ui.MUTE, true);
            h.setPadding(0, Ui.dp(this, 10), 0, 0);
            c.addView(h);
            for (int i = 0; i < mk.length(); i++) {
                JSONObject r = mk.optJSONObject(i);
                if (r == null) continue;
                c.addView(Ui.one(this, (r.optInt("urgent") == 1 ? "🔥 " : "· ") + Api.s(r, "part_no") + " " + Api.s(r, "part_name") + "  "
                        + Ui.num(Api.n(r, "done_qty")) + "/" + Ui.num(Api.n(r, "qty")), 13.5f, Ui.TEXT, false));
            }
        }
        JSONArray ts = Api.arr(j, "tasks");
        if (ts.length() > 0) {
            TextView h = Ui.text(this, "오늘 중요 업무", 13.5f, Ui.MUTE, true);
            h.setPadding(0, Ui.dp(this, 10), 0, 0);
            c.addView(h);
            for (int i = 0; i < ts.length(); i++) {
                JSONObject r = ts.optJSONObject(i);
                if (r == null) continue;
                boolean done = r.optInt("done") == 1;
                c.addView(Ui.text(this, (done ? "✅ " : "⬜ ") + Api.s(r, "detail") + (Api.s(r, "assignee").isEmpty() ? "" : " — " + Api.s(r, "assignee")), 13.5f, done ? Ui.MUTE : Ui.TEXT, false));
            }
        }
    }

    // ④ 시간대별
    void hourly(LinearLayout c, JSONObject j) {
        JSONArray hours = Api.arr(j, "hours");
        JSONArray grid = Api.arr(j, "grid");
        JSONObject s = j.optJSONObject("sum");
        if (s != null) c.addView(Ui.mute(this, "합계 " + Ui.num(Api.n(s, "qty")) + " · 불량 " + Ui.num(Api.n(s, "bad")) + " · 빠진 기록 " + s.optInt("miss") + "칸"));
        if (grid.length() == 0) {
            c.addView(Ui.mute(this, "시간당 일지 기록이 없습니다"));
            return;
        }
        LinearLayout t = Ui.vbox(this);
        LinearLayout h = Ui.hbox(this);
        h.addView(cellBox("설비", Ui.MUTE, 0, 84, true));
        for (int i = 0; i < hours.length(); i++) h.addView(cellBox(hours.optInt(i) + "시", Ui.MUTE, 0, 46, true));
        t.addView(h);
        for (int i = 0; i < grid.length(); i++) {
            JSONObject g = grid.optJSONObject(i);
            if (g == null) continue;
            LinearLayout r = Ui.hbox(this);
            r.addView(cellBox(Api.s(g, "machine"), Ui.TEXT, 0, 84, true));
            JSONArray cells = Api.arr(g, "cells");
            for (int k = 0; k < cells.length(); k++) {
                JSONObject cl = cells.optJSONObject(k);
                boolean miss = cl != null && cl.optBoolean("miss");
                String v = cl == null || cl.isNull("qty") ? (miss ? "!" : "") : Ui.num(Api.n(cl, "qty"));
                r.addView(cellBox(v, miss ? Ui.RED : Ui.TEXT, miss ? Ui.RED_BG : (v.isEmpty() ? 0 : Ui.ACC_BG), 46, false));
            }
            t.addView(r);
        }
        HorizontalScrollView hs = new HorizontalScrollView(this);
        hs.addView(t);
        Ui.add(c, hs, 8);
    }

    TextView cellBox(String s, int color, int bg, int wdp, boolean bold) {
        TextView t = Ui.one(this, s, 12.5f, color, bold);
        t.setGravity(Gravity.CENTER);
        t.setPadding(Ui.dp(this, 2), Ui.dp(this, 6), Ui.dp(this, 2), Ui.dp(this, 6));
        if (bg != 0) t.setBackground(Ui.box(bg, 4, 0, this));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(Ui.dp(this, wdp), -2);
        p.setMargins(1, 1, 1, 1);
        t.setLayoutParams(p);
        return t;
    }
}
