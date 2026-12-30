package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   📦 자재관리 — 자재 재고현황(포털 matstock)을 폰·패드로
// ════════════════════════════════════════════════════════════════════
//   ⭐ 위에 요약(품목 · 부족 예상 · 마이너스 · 재고 금액), 칩으로 「급한 것만」 걸러 보기.
//   ⭐ 누르면: 재고 숫자들 · 최근 30일 수불(들고 난 것) · 입고 이력 · 도면 · 품번 정보.
//   ⭐ 라벨(HANIL|품번|…)을 찍으면 그 품번, 자재 로트(HL-YYMMDD-…)를 찍으면 로트 이력.
//   ⚠ 재고 = 이월 + 입고 − 투입(생산×BOM) − 사급 + 실사 조정 — 셈은 포털이 한다(앱은 보여 주기만).
//   ⚠ 「자재 재고현황」 권한이 없고 발주 권한만 있으면 발주 쪽 재고(/api/po/stock)로 보여 준다.

import android.os.Bundle;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.List;
import java.util.Locale;

public class StockActivity extends BaseActivity {

    String q = "", only = "";
    boolean poMode;        // 발주 쪽 재고로 보는 중
    Rows rows;
    Split split;
    FrameLayout holder;
    View listView;
    LinearLayout kpi, chips;

    static final String[][] ONLY = {{"", "전체"}, {"soon", "⚠ 7일 안에 바닥"}, {"minus", "마이너스"}, {"zero", "재고 0"}, {"noprice", "단가 없음"}};

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        setTitles("자재관리", "자재 재고현황");
        addAction("⟳", v -> reload());
        LinearLayout col = Ui.vbox(this);
        LinearLayout top = Ui.vbox(this);
        int p = Ui.dp(this, 10);
        top.setPadding(p, p, p, Ui.dp(this, 2));
        top.addView(scanBar("품번 · 품명 · 규격 · 재질 (라벨·로트를 찍어도 됩니다)", this::onCode), Ui.fillW());
        chips = new LinearLayout(this);
        for (String[] o : ONLY) {
            TextView c = Ui.chip(this, o[1], o[0].equals(only));
            c.setOnClickListener(v -> {
                only = o[0];
                for (int i = 0; i < chips.getChildCount(); i++) Ui.chipOn((TextView) chips.getChildAt(i), ONLY[i][0].equals(only));
                reload();
            });
            Ui.addChip(chips, c);
        }
        Ui.add(top, Ui.chipRow(this, chips), 8);
        kpi = Ui.hbox(this);
        Ui.add(top, kpi, 8);
        col.addView(top);
        rows = new Rows(new Rows.Binder() {
            public View make(android.content.Context c) {
                return row();
            }

            public void bind(View v, JSONObject o, int pos) {
                bindRow(v, o, pos);
            }
        });
        rows.click = (o, pos) -> showPart(o);
        holder = new FrameLayout(this);
        listView = Rows.list(this, rows);
        holder.addView(listView);
        col.addView(holder, new LinearLayout.LayoutParams(-1, 0, 1f));
        split = new Split(col);
        setBody(split.box);
        //  첫 화면 「📷 QR 찍어 자재 확인」 → 열자마자 카메라
        String code = getIntent().getStringExtra("code");
        if (code != null && !code.isEmpty()) onCode(code);
        else reload();
        fromHome = getIntent().getBooleanExtra("scan", false);
        if (fromHome) scan("자재 라벨 · 로트 · 품번 QR 을 네모 안에 맞춰 주세요", this::onCode);
    }

    boolean fromHome;  // 첫 화면 「QR 확인」으로 들어와 처음 찍은 것
    boolean scanned;   // 찍어서 찾은 것 — 못 찾으면 그렇다고 크게 알린다

    @Override
    boolean onBack() {
        return split.back();
    }

    void onCode(String code) {
        String c = code.trim();
        /*  📷 2026-12-26 사용자 「QR 찍어서 바로 입고·출고」 — 첫 화면 「QR 확인」으로 찍었을 때
         *   · 발주서 · 업체 납품서 · 업체 라벨 · 외주 의뢰서 QR → 곧장 입고 등록 화면(수량만 넣으면 끝)
         *   · 우리 제품 라벨(HANIL|…) → 재고 보기 · 입고 · 출고 싣기 중 고르기
         *   권한(입고·출고 메뉴)이 없으면 예전처럼 재고만 보여 준다. */
        if (fromHome) {
            fromHome = false;
            boolean inOk = tabKeys.contains("in"), outOk = tabKeys.contains("out");
            boolean inQr = c.startsWith("HANIL-PO|") || c.startsWith("HANIL-PV") || c.startsWith("HANIL-OS|");
            if (inQr && inOk) {
                feedback(true);
                startActivity(new android.content.Intent(this, InActivity.class).putExtra("code", c));
                return;
            }
            if (c.startsWith("HANIL|") && (inOk || outOk)) {
                java.util.List<String> lb = new java.util.ArrayList<>();
                java.util.List<Runnable> go = new java.util.ArrayList<>();
                lb.add("재고 보기");
                go.add(() -> search(partOf(c)));
                if (inOk) {
                    lb.add("입고 등록");
                    go.add(() -> startActivity(new android.content.Intent(this, InActivity.class).putExtra("code", c)));
                }
                if (outOk) {
                    lb.add("출고 짐에 싣기");
                    go.add(() -> startActivity(new android.content.Intent(this, OutActivity.class).putExtra("code", c)));
                }
                feedback(true);
                new android.app.AlertDialog.Builder(this).setTitle(partOf(c))
                        .setItems(lb.toArray(new String[0]), (d, w) -> go.get(w).run())
                        .setNegativeButton("취소", null).show();
                return;
            }
        }
        if (c.matches("^HL-\\d{6}-\\d+$")) {
            lot(c);
            return;
        }
        //  품번이 바로 안 나오는 QR(파레트·시리얼·납품서·작업지시…) → 포털 「QR 무엇인가」로 먼저 읽는다
        boolean ours = c.startsWith("HANIL|") || c.startsWith("HANIL-PVL|") || c.startsWith("HANIL-PO|") || c.startsWith("HANIL-OS|");
        if (!ours && (c.startsWith("HANIL") || c.matches("^L\\d{5}$"))) {
            run(() -> Api.get("/api/qrfind?code=" + Api.enc(c)), j -> {
                String pn = "";
                JSONArray f = Api.arr(j, "fields");
                for (int i = 0; i < f.length(); i++) {
                    JSONArray kv = f.optJSONArray(i);
                    if (kv != null && "품번".equals(kv.optString(0)) && !kv.optString(1).trim().isEmpty()) pn = kv.optString(1).trim();
                }
                if (!pn.isEmpty()) {
                    feedback(true);
                    search(pn);
                    return;
                }
                feedback(false);
                StringBuilder sb = new StringBuilder();
                for (int i = 0; i < f.length(); i++) {
                    JSONArray kv = f.optJSONArray(i);
                    if (kv != null) sb.append(kv.optString(0)).append(" : ").append(kv.optString(1)).append("\n");
                }
                alert(Api.s(j, "title").isEmpty() ? "자재 QR 이 아닙니다" : Api.s(j, "title"), sb.toString().trim());
            });
            return;
        }
        search(partOf(c));
    }

    void search(String pn) {
        q = pn;
        scanned = true;
        reload();
    }

    void reload() {
        split.clear();
        String path = poMode ? "/api/po/stock?q=" + Api.enc(q)
                : "/api/matstock?sort=urgent" + (q.isEmpty() ? "" : "&q=" + Api.enc(q)) + (only.isEmpty() ? "" : "&only=" + only);
        run(() -> Api.get(path), j -> {
            if (listView.getParent() == null) {
                holder.removeAllViews();
                holder.addView(listView);
            }
            JSONArray a = Api.arr(j, "rows");
            List<JSONObject> l = new ArrayList<>();
            for (int i = 0; i < a.length(); i++) l.add(a.optJSONObject(i));
            rows.set(l);
            drawKpi(j);
            int n = j.optInt("n", l.size());
            setTitles("자재관리", (q.isEmpty() ? "" : "「" + q + "」 ") + Ui.num(n) + "품목" + (l.size() < n ? " (앞 " + l.size() + "개)" : "") + (poMode ? " · 발주 재고" : ""));
            boolean wasScan = scanned;
            scanned = false;
            if (l.isEmpty()) {
                holder.removeAllViews();
                if (wasScan) {
                    feedback(false);
                    LinearLayout e = Ui.vbox(this);
                    e.addView(Ui.empty(this, "📦", "「" + q + "」 는 자재 재고에 없습니다", "제품(완성품)이거나 아직 입고된 적이 없는 품번일 수 있습니다."));
                    String pq = q;
                    TextView go = Ui.button(this, "🔎 품번 검색에서 보기", false, v -> startActivity(new android.content.Intent(this, ItemsActivity.class).putExtra("q", pq)));
                    LinearLayout.LayoutParams gp = Ui.fillW();
                    gp.setMargins(Ui.dp(this, 24), 0, Ui.dp(this, 24), 0);
                    e.addView(go, gp);
                    holder.addView(e);
                } else {
                    holder.addView(Ui.empty(this, "📦", "해당하는 자재가 없습니다", null));
                }
            } else if (wasScan) {
                feedback(true);
            }
            //  라벨을 찍어 딱 하나가 나오면 바로 연다
            if (!q.isEmpty() && l.size() >= 1) {
                for (JSONObject o : l) {
                    if (Api.s(o, "part_no").equalsIgnoreCase(q)) {
                        showPart(o);
                        break;
                    }
                }
            }
        }, e -> {
            if (e.code == 403 && !poMode) {
                poMode = true;
                chips.setVisibility(View.GONE);
                reload();
                return true;
            }
            return false;
        });
    }

    void drawKpi(JSONObject j) {
        kpi.removeAllViews();
        JSONObject k = j.optJSONObject("kpi");
        if (k == null) {
            kpi.setVisibility(View.GONE);
            return;
        }
        kpi.setVisibility(View.VISIBLE);
        kpi.addView(Ui.stat(this, "품목", Ui.num(k.optInt("n")), Ui.TEXT), Ui.weight(1));
        View s = Ui.stat(this, "7일 안 바닥", Ui.num(k.optInt("soon")), k.optInt("soon") > 0 ? Ui.RED : Ui.TEXT);
        LinearLayout.LayoutParams p = Ui.weight(1);
        p.leftMargin = Ui.dp(this, 6);
        kpi.addView(s, p);
        View m = Ui.stat(this, "마이너스", Ui.num(k.optInt("minus")), k.optInt("minus") > 0 ? Ui.ORANGE : Ui.TEXT);
        LinearLayout.LayoutParams p2 = Ui.weight(1);
        p2.leftMargin = Ui.dp(this, 6);
        kpi.addView(m, p2);
        View v = Ui.stat(this, "재고 금액", Ui.won(k.optDouble("value")), Ui.TEXT);
        LinearLayout.LayoutParams p3 = Ui.weight(1.2f);
        p3.leftMargin = Ui.dp(this, 6);
        kpi.addView(v, p3);
    }

    View row() {
        LinearLayout r = Ui.hbox(this);
        int p = Ui.dp(this, 12);
        r.setPadding(p, Ui.dp(this, 10), p, Ui.dp(this, 10));
        LinearLayout tx = Ui.vbox(this);
        TextView a = Ui.one(this, "", 15, Ui.TEXT, true);
        a.setId(1);
        tx.addView(a);
        TextView b = Ui.one(this, "", 13.5f, Ui.TEXT, false);
        b.setId(2);
        tx.addView(b);
        TextView c = Ui.one(this, "", 12.5f, Ui.MUTE, false);
        c.setId(3);
        tx.addView(c);
        r.addView(tx, Ui.weight(1));
        LinearLayout nv = Ui.vbox(this);
        nv.setGravity(android.view.Gravity.END);
        TextView n = Ui.one(this, "", 20, Ui.TEXT, true);
        n.setId(4);
        nv.addView(n);
        TextView d = Ui.one(this, "", 12, Ui.MUTE, false);
        d.setId(5);
        nv.addView(d);
        r.addView(nv);
        return r;
    }

    void bindRow(View v, JSONObject o, int pos) {
        Rows.rowBg(v, pos == rows.selected);
        ((TextView) v.findViewById(1)).setText(Api.s(o, "part_no"));
        ((TextView) v.findViewById(2)).setText(Api.s(o, "part_name"));
        ((TextView) v.findViewById(3)).setText(ItemsActivity.join(" · ", Api.s(o, "spec"), Api.s(o, "material")));
        double st = Api.n(o, "stock");
        TextView n = v.findViewById(4);
        n.setText(Ui.num(st));
        n.setTextColor(st < 0 ? Ui.RED : st == 0 ? Ui.MUTE : Ui.TEXT);
        TextView d = v.findViewById(5);
        if (Api.has(o, "days_left")) {
            double dl = Api.n(o, "days_left");
            d.setText(dl <= 0 ? "바닥" : "약 " + Ui.num(Math.floor(dl)) + "일분");
            d.setTextColor(dl <= 7 ? Ui.RED : Ui.MUTE);
        } else {
            d.setText(Api.n(o, "used") > 0 ? "사용 " + Ui.num(Api.n(o, "used")) : "");
            d.setTextColor(Ui.MUTE);
        }
    }

    // ── 자세히 ───────────────────────────────────────────────
    void showPart(JSONObject o) {
        split.show(detail(o));
        if (!split.wide) setTitles(Api.s(o, "part_no"), Api.s(o, "part_name"));
    }

    View detail(JSONObject o) {
        ScrollView sv = new ScrollView(this);
        LinearLayout col = Ui.vbox(this);
        int p = Ui.dp(this, 12);
        col.setPadding(p, p, p, Ui.dp(this, 28));
        sv.addView(col);
        String pn = Api.s(o, "part_no");

        LinearLayout c = Ui.card(this);
        c.addView(Ui.text(this, pn, 19, Ui.TEXT, true));
        c.addView(Ui.text(this, Api.s(o, "part_name"), 15, Ui.TEXT, false));
        String sm = ItemsActivity.join(" · ", Api.s(o, "spec"), Api.s(o, "material"));
        if (!sm.isEmpty()) c.addView(Ui.mute(this, sm));
        double st = Api.n(o, "stock");
        Ui.add(c, Ui.statRow(this, Ui.stat(this, "지금 재고", Ui.num(st), st < 0 ? Ui.RED : Ui.ACC),
                Ui.stat(this, "입고 누계", Ui.num(Api.n(o, "in_qty")), Ui.TEXT),
                Ui.stat(this, "사용(투입)", Ui.num(Api.n(o, "used")), Ui.TEXT)), 10);
        Ui.add(c, Ui.statRow(this, Ui.stat(this, "사급", Ui.num(Api.n(o, "sold")), Ui.TEXT),
                Ui.stat(this, "실사 조정", Ui.num(Api.n(o, "adj")), Api.n(o, "adj") != 0 ? Ui.ORANGE : Ui.TEXT),
                Ui.stat(this, "금액", Ui.won(Api.n(o, "amount")), Ui.TEXT)), 8);
        if (Api.has(o, "days_left")) {
            double d = Api.n(o, "days_left");
            TextView t = Ui.text(this, "최근 하루 평균 " + Ui.num(Api.n(o, "per_day")) + " 사용 → 약 " + Ui.num(Math.floor(d)) + "일분 남음", 14, d <= 7 ? Ui.RED : Ui.TEXT, d <= 7);
            t.setPadding(0, Ui.dp(this, 10), 0, 0);
            c.addView(t);
        }
        if (o.optBoolean("no_us")) c.addView(Ui.mute(this, "ⓘ BOM(U/S)이 없어 사용량을 셀 수 없는 품목입니다"));
        if (Api.n(o, "unit_price") > 0) c.addView(Ui.kv(this, "단가", Ui.num(Api.n(o, "unit_price")) + "원"));
        LinearLayout btns = Ui.hbox(this);
        btns.addView(Ui.button(this, "🔎 품번 정보", false, v -> startActivity(new android.content.Intent(this, ItemsActivity.class).putExtra("q", pn))), Ui.weight(1));
        LinearLayout.LayoutParams bp = Ui.weight(1);
        bp.leftMargin = Ui.dp(this, 8);
        btns.addView(Ui.button(this, "📐 도면", false, v -> startActivity(new android.content.Intent(this, DrawingActivity.class).putExtra("q", pn))), bp);
        Ui.add(c, btns, 12);
        col.addView(c, Ui.fillW());

        Ui.add(col, moves(pn), 10);
        Ui.add(col, inHistory(pn), 10);
        return sv;
    }

    /** 최근 30일 수불 — 움직인 날만 */
    LinearLayout moves(String pn) {
        LinearLayout c = Ui.card(this);
        c.addView(Ui.title(this, "최근 30일 들고 난 것"));
        TextView wait = Ui.mute(this, "불러오는 중…");
        c.addView(wait);
        SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd", Locale.ROOT);
        Calendar cal = Calendar.getInstance();
        String to = f.format(cal.getTime());
        cal.add(Calendar.DAY_OF_MONTH, -29);
        String from = f.format(cal.getTime());
        run(() -> Api.get("/api/stockmove?kind=mat&part_no=" + Api.enc(pn) + "&from=" + from + "&to=" + to), j -> {
            c.removeView(wait);
            JSONArray rs = Api.arr(j, "rows");
            LinearLayout head = Ui.hbox(this);
            head.addView(Ui.one(this, "날짜", 12.5f, Ui.MUTE, true), Ui.weight(1.2f));
            head.addView(cell("들어옴", Ui.MUTE, true), Ui.weight(1));
            head.addView(cell("나감", Ui.MUTE, true), Ui.weight(1));
            head.addView(cell("남음", Ui.MUTE, true), Ui.weight(1));
            Ui.add(c, head, 6);
            int n = 0;
            for (int i = rs.length() - 1; i >= 0; i--) {
                JSONObject r = rs.optJSONObject(i);
                if (r == null || (Api.n(r, "inn") == 0 && Api.n(r, "out") == 0)) continue;
                LinearLayout l = Ui.hbox(this);
                l.setPadding(0, Ui.dp(this, 5), 0, Ui.dp(this, 5));
                String day = Api.s(r, "day");
                l.addView(Ui.one(this, day.length() >= 10 ? day.substring(5) : day, 14, Ui.TEXT, false), Ui.weight(1.2f));
                l.addView(cell(Api.n(r, "inn") == 0 ? "" : "+" + Ui.num(Api.n(r, "inn")), Ui.GREEN, false), Ui.weight(1));
                l.addView(cell(Api.n(r, "out") == 0 ? "" : "−" + Ui.num(Api.n(r, "out")), Ui.ORANGE, false), Ui.weight(1));
                l.addView(cell(Api.has(r, "bal") ? Ui.num(Api.n(r, "bal")) : "?", Ui.TEXT, true), Ui.weight(1));
                c.addView(Ui.line(this));
                c.addView(l);
                n++;
            }
            if (n == 0) c.addView(Ui.mute(this, "이 기간에 움직임이 없습니다"));
            if (!Api.s(j, "why").isEmpty()) c.addView(Ui.mute(this, "ⓘ " + Api.s(j, "why")));
        }, e -> {
            c.removeView(wait);
            c.addView(Ui.mute(this, e.code == 403 ? "수불현황 권한이 없습니다" : e.getMessage()));
            return true;
        });
        return c;
    }

    TextView cell(String s, int color, boolean bold) {
        TextView t = Ui.one(this, s, 14, color, bold);
        t.setGravity(android.view.Gravity.END);
        return t;
    }

    /** 입고 이력(발주 → 입고) */
    LinearLayout inHistory(String pn) {
        LinearLayout c = Ui.card(this);
        c.addView(Ui.title(this, "입고 이력"));
        TextView wait = Ui.mute(this, "불러오는 중…");
        c.addView(wait);
        run(() -> Api.get("/api/po/history?part_no=" + Api.enc(pn)), j -> {
            c.removeView(wait);
            JSONArray ins = Api.arr(j, "ins");
            for (int i = 0; i < ins.length() && i < 15; i++) {
                JSONObject r = ins.optJSONObject(i);
                if (r == null) continue;
                LinearLayout l = Ui.hbox(this);
                l.setPadding(0, Ui.dp(this, 6), 0, Ui.dp(this, 6));
                l.addView(Ui.one(this, Api.s(r, "in_date"), 14, Ui.TEXT, false), Ui.weight(1));
                l.addView(Ui.one(this, Api.s(r, "vendor"), 13.5f, Ui.MUTE, false), Ui.weight(1.3f));
                l.addView(cell("+" + Ui.num(Api.n(r, "qty")), Ui.GREEN, true), Ui.weight(0.8f));
                if (i > 0) c.addView(Ui.line(this));
                c.addView(l);
            }
            if (ins.length() == 0) c.addView(Ui.mute(this, "입고 기록이 없습니다"));
            JSONObject s = j.optJSONObject("stat");
            if (s != null && Api.n(s, "last") > 0) c.addView(Ui.mute(this, "최근 단가 " + Ui.num(Api.n(s, "last")) + "원 · 평균 " + Ui.num(Math.round(Api.n(s, "avg")))));
        }, e -> {
            c.removeView(wait);
            c.addView(Ui.mute(this, e.code == 403 ? "발주·입고 권한이 없습니다" : e.getMessage()));
            return true;
        });
        return c;
    }

    // ── 자재 로트(자재 라벨) ───────────────────────────────────
    void lot(String no) {
        run(() -> Api.get("/api/matlot/" + Api.enc(no)), j -> {
            JSONObject l = j.optJSONObject("lot");
            if (l == null) {
                alert("로트", "로트 " + no + " 를 찾지 못했습니다");
                return;
            }
            feedback(true);
            ScrollView sv = new ScrollView(this);
            LinearLayout col = Ui.vbox(this);
            int p = Ui.dp(this, 12);
            col.setPadding(p, p, p, p);
            sv.addView(col);
            LinearLayout c = Ui.card(this);
            c.addView(Ui.text(this, "🏷 " + no, 18, Ui.TEXT, true));
            c.addView(Ui.kv(this, "품번", Api.s(l, "part_no")));
            c.addView(Ui.kv(this, "품명", Api.s(l, "part_name")));
            c.addView(Ui.kv(this, "수량", Ui.num(Api.n(l, "qty")) + " " + Api.s(l, "unit") + "  (입고 " + Ui.num(Api.n(l, "qty_in")) + ")"));
            c.addView(Ui.kv(this, "상태", Api.s(l, "state")));
            c.addView(Ui.kv(this, "보관 위치", Api.s(l, "place")));
            c.addView(Ui.kv(this, "업체", Api.s(l, "vendor")));
            c.addView(Ui.kv(this, "입고일", Api.s(l, "in_date")));
            String lpn = Api.s(l, "part_no");
            if (!lpn.isEmpty()) Ui.add(c, Ui.button(this, "📦 이 품번 재고 보기", false, v -> search(lpn)), 10);
            col.addView(c, Ui.fillW());
            JSONArray log = Api.arr(j, "log");
            if (log.length() > 0) {
                LinearLayout lc = Ui.card(this);
                lc.addView(Ui.title(this, "이력"));
                for (int i = 0; i < log.length(); i++) {
                    JSONObject r = log.optJSONObject(i);
                    if (r == null) continue;
                    TextView t = Ui.text(this, Api.s(r, "at") + "  " + Api.s(r, "act") + "  " + Ui.num(Api.n(r, "qty"))
                            + (Api.s(r, "place").isEmpty() ? "" : " · " + Api.s(r, "place")) + " · " + Api.s(r, "who"), 13.5f, Ui.TEXT, false);
                    t.setPadding(0, Ui.dp(this, 5), 0, 0);
                    lc.addView(t);
                }
                Ui.add(col, lc, 10);
            }
            split.show(sv);
            if (!split.wide) setTitles("자재 로트", no);
        });
    }
}
