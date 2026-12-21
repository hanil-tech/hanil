package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   💹 판매 관리 · 구매 관리 — 거래 장부(포털 /salesview · /purview)를 폰·패드로 보기
// ════════════════════════════════════════════════════════════════════
//   ⭐ 권한이 있는 사람만: 판매 = salesview·salesstat·ledger, 구매 = purview·purstat·ledger
//      (포털 appmenu-route 가 정한다 — 권한이 없으면 첫 화면에 아예 안 나온다)
//   ⭐ 기간(이번 달·지난 달·3개월·올해) · 찾기(거래처·품번·품명·전표번호 — 포털 검색엔진 그대로)
//   ⭐ 보기 셋: 내역(줄별) · 거래처별 합계 · 품목별 합계. 줄을 누르면 자세히 → 「이 거래처만」·「품번 보기」
//   ⚠ 보기만 한다 — 전표 발행·수정·삭제는 포털(PC)에서. 단가가 걸린 일이라 폰에서 잘못 누르면 안 된다.
//   ⚠ 자료는 포털이 세는 그대로(/api/ledger) — 앱이 따로 세지 않는다. 합계도 포털의 sum 을 쓴다.

import android.content.Intent;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import android.app.AlertDialog;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

public class TradeActivity extends BaseActivity {

    static final String[][] SPANS = {{"m0", "이번 달"}, {"m1", "지난 달"}, {"m3", "최근 3개월"}, {"y0", "올해"}, {"y1", "작년"}};
    static final String[][] VIEWS = {{"line", "내역"}, {"cust", "거래처별"}, {"item", "품목별"}};
    static final int PAGE = 1000, MAX_PAGES = 5;

    String kind = "sales";
    String span = "m0", view = "line", q = "", cust = "";
    LinearLayout spanRow, viewRow, sumBox;
    TextView custChip, note;
    EditText qIn;
    Rows rows;
    FrameLayout holder;
    final List<JSONObject> lines = new ArrayList<>();
    int total;
    JSONObject sum = new JSONObject();
    int seq;

    boolean sales() {
        return "sales".equals(kind);
    }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        kind = "purchase".equals(getIntent().getStringExtra("kind")) ? "purchase" : "sales";
        setTitles(sales() ? "판매 관리" : "구매 관리", sales() ? "매출 · 거래처 · 품목" : "매입 · 거래처 · 품목");
        addAction("⟳", v -> load());

        LinearLayout col = Ui.vbox(this);
        LinearLayout top = Ui.vbox(this);
        int p = Ui.dp(this, 10);
        top.setPadding(p, p, p, Ui.dp(this, 4));

        spanRow = new LinearLayout(this);
        for (String[] s : SPANS) {
            TextView c = Ui.chip(this, s[1], s[0].equals(span));
            c.setOnClickListener(v -> {
                span = s[0];
                chips(spanRow, SPANS, span);
                load();
            });
            Ui.addChip(spanRow, c);
        }
        top.addView(Ui.chipRow(this, spanRow));

        LinearLayout sr = Ui.hbox(this);
        qIn = Ui.input(this, sales() ? "거래처 · 품번 · 품명 · 전표번호" : "매입처 · 품번 · 품명 · 전표번호");
        qIn.setImeOptions(EditorInfo.IME_ACTION_SEARCH);
        qIn.setSingleLine(true);
        qIn.setOnEditorActionListener((v, id, ev) -> {
            find();
            return true;
        });
        sr.addView(qIn, Ui.weight(1));
        TextView go = Ui.button(this, "🔎 찾기", true, v -> find());
        LinearLayout.LayoutParams gp = new LinearLayout.LayoutParams(-2, -2);
        gp.leftMargin = Ui.dp(this, 8);
        sr.addView(go, gp);
        Ui.add(top, sr, 8);

        custChip = Ui.tag(this, "", Ui.ACC, Ui.ACC_BG);
        custChip.setTextSize(14);
        custChip.setPadding(Ui.dp(this, 12), Ui.dp(this, 7), Ui.dp(this, 12), Ui.dp(this, 7));
        custChip.setOnClickListener(v -> {
            cust = "";
            load();
        });
        custChip.setVisibility(View.GONE);
        LinearLayout.LayoutParams cp = new LinearLayout.LayoutParams(-2, -2);
        cp.topMargin = Ui.dp(this, 8);
        top.addView(custChip, cp);

        sumBox = Ui.vbox(this);
        Ui.add(top, sumBox, 8);

        viewRow = new LinearLayout(this);
        for (String[] s : VIEWS) {
            TextView c = Ui.chip(this, s[1], s[0].equals(view));
            c.setOnClickListener(v -> {
                view = s[0];
                chips(viewRow, VIEWS, view);
                draw();
            });
            Ui.addChip(viewRow, c);
        }
        Ui.add(top, Ui.chipRow(this, viewRow), 8);
        note = Ui.text(this, "", 12.5f, Ui.ORANGE, false);
        note.setVisibility(View.GONE);
        Ui.add(top, note, 6);
        col.addView(top);

        rows = new Rows(new Rows.Binder() {
            public View make(android.content.Context c) {
                return row();
            }

            public void bind(View v, JSONObject o, int pos) {
                bindRow(v, o);
            }
        });
        rows.click = (o, pos) -> tap(o);
        holder = new FrameLayout(this);
        holder.addView(Rows.list(this, rows));
        col.addView(holder, new LinearLayout.LayoutParams(-1, 0, 1f));
        setBody(col);
        load();
    }

    static void chips(LinearLayout row, String[][] defs, String on) {
        for (int i = 0; i < row.getChildCount() && i < defs.length; i++) Ui.chipOn((TextView) row.getChildAt(i), defs[i][0].equals(on));
    }

    void find() {
        q = qIn.getText().toString().trim();
        Ui.hideKeyboard(this);
        load();
    }

    /** 고른 기간 → [from, to] */
    String[] range() {
        SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd", Locale.ROOT);
        Calendar a = Calendar.getInstance(), z = Calendar.getInstance();
        switch (span) {
            case "m1":
                a.add(Calendar.MONTH, -1);
                a.set(Calendar.DAY_OF_MONTH, 1);
                z.setTime(a.getTime());
                z.set(Calendar.DAY_OF_MONTH, z.getActualMaximum(Calendar.DAY_OF_MONTH));
                break;
            case "m3":
                a.add(Calendar.MONTH, -2);
                a.set(Calendar.DAY_OF_MONTH, 1);
                break;
            case "y0":
                a.set(Calendar.DAY_OF_YEAR, 1);
                break;
            case "y1":
                a.add(Calendar.YEAR, -1);
                a.set(Calendar.DAY_OF_YEAR, 1);
                z.setTime(a.getTime());
                z.set(Calendar.MONTH, Calendar.DECEMBER);
                z.set(Calendar.DAY_OF_MONTH, 31);
                break;
            default:
                a.set(Calendar.DAY_OF_MONTH, 1);
                break;
        }
        return new String[]{f.format(a.getTime()), f.format(z.getTime())};
    }

    void load() {
        final int my = ++seq;
        final String[] r = range();
        final String qq = q, cc = cust;
        custChip.setText((sales() ? "거래처: " : "매입처: ") + cc + "   ✕");
        custChip.setVisibility(cc.isEmpty() ? View.GONE : View.VISIBLE);
        run(() -> {
            List<JSONObject> got = new ArrayList<>();
            JSONObject first = null;
            for (int pg = 1; pg <= MAX_PAGES; pg++) {
                String path = "/api/ledger?kind=" + kind + "&from=" + r[0] + "&to=" + r[1] + "&size=" + PAGE + "&page=" + pg
                        + (qq.isEmpty() ? "" : "&q=" + Api.enc(qq)) + (cc.isEmpty() ? "" : "&customer=" + Api.enc(cc));
                JSONObject j = Api.get(path);
                if (first == null) first = j;
                JSONArray a = Api.arr(j, "rows");
                for (int i = 0; i < a.length(); i++) got.add(a.getJSONObject(i));
                if (pg >= j.optInt("pages", 1)) break;
            }
            JSONObject res = first == null ? new JSONObject() : first;
            res.put("_lines", new JSONArray(got));
            return res;
        }, j -> {
            if (my != seq) return;
            lines.clear();
            JSONArray a = j.optJSONArray("_lines");
            if (a != null) for (int i = 0; i < a.length(); i++) lines.add(a.optJSONObject(i));
            total = j.optInt("total", lines.size());
            sum = j.optJSONObject("sum") == null ? new JSONObject() : j.optJSONObject("sum");
            drawSum(r, j.optJSONObject("engine"));
            draw();
        }, e -> {
            if (e.code == 403) {
                setBody(Ui.empty(this, "🔒", (sales() ? "판매" : "구매") + " 자료를 볼 권한이 없습니다",
                        "포털 관리자에게 「직원 계정 → 메뉴 권한」에서 " + (sales() ? "판매" : "구매") + " 권한을 달라고 해 주세요."));
                return true;
            }
            return false;
        });
    }

    void drawSum(String[] r, JSONObject eng) {
        sumBox.removeAllViews();
        double supply = sum.optDouble("supply", 0), vat = sum.optDouble("vat", 0), tot = sum.optDouble("total", 0);
        int n = sum.optInt("n", total);
        sumBox.addView(Ui.statRow(this,
                Ui.stat(this, "건수", Ui.num(n), Ui.TEXT),
                Ui.stat(this, "공급가", Ui.won(supply), sales() ? Ui.GREEN : Ui.ORANGE),
                Ui.stat(this, "합계(부가세 포함)", Ui.won(tot != 0 ? tot : supply + vat), Ui.ACC)), Ui.fillW());
        TextView d = Ui.text(this, r[0] + " ~ " + r[1] + (q.isEmpty() ? "" : "  ·  「" + q + "」") + "  ·  공급가 " + Ui.num(Math.round(supply)) + "원",
                12.5f, Ui.MUTE, false);
        Ui.add(sumBox, d, 4);
        String warn = "";
        if (lines.size() < n) warn = "ⓘ 줄이 많아 앞 " + Ui.num(lines.size()) + "줄만 받았습니다(합계는 전체). 기간을 좁혀 보세요.";
        if (eng != null && eng.optInt("out") > 0) warn += (warn.isEmpty() ? "" : "\n") + "ⓘ 이 기간 밖에도 " + eng.optInt("out") + "줄이 더 있습니다 — 기간을 「올해」·「작년」으로 바꿔 보세요.";
        note.setText(warn);
        note.setVisibility(warn.isEmpty() ? View.GONE : View.VISIBLE);
    }

    // ── 목록 ──────────────────────────────────────────────
    void draw() {
        List<JSONObject> out = new ArrayList<>();
        try {
            if (view.equals("line")) {
                out.addAll(lines);
            } else {
                boolean byCust = view.equals("cust");
                Map<String, JSONObject> m = new LinkedHashMap<>();
                for (JSONObject o : lines) {
                    String k = byCust ? Api.s(o, "customer") : (Api.s(o, "code").isEmpty() ? Api.s(o, "pname") : Api.s(o, "code"));
                    if (k.isEmpty()) k = "(이름 없음)";
                    JSONObject g = m.get(k);
                    if (g == null) {
                        g = new JSONObject().put("_grp", byCust ? "cust" : "item").put("key", k)
                                .put("pname", Api.s(o, "pname")).put("n", 0).put("qty", 0.0).put("supply", 0.0).put("last", "");
                        m.put(k, g);
                    }
                    g.put("n", g.optInt("n") + 1);
                    g.put("qty", g.optDouble("qty") + o.optDouble("qty", 0));
                    g.put("supply", g.optDouble("supply") + o.optDouble("supply", 0));
                    String d = Api.s(o, "date");
                    if (d.compareTo(g.optString("last")) > 0) g.put("last", d);
                }
                out.addAll(m.values());
                out.sort((x, y) -> Double.compare(y.optDouble("supply"), x.optDouble("supply")));
            }
        } catch (Exception e) {
            toast("목록 오류: " + e.getMessage());
        }
        rows.set(out);
        View empty = holder.findViewWithTag("empty");
        if (empty != null) holder.removeView(empty);
        if (out.isEmpty()) {
            LinearLayout em = Ui.empty(this, sales() ? "📗" : "📕", q.isEmpty() ? "이 기간에 " + (sales() ? "매출" : "매입") + "이 없습니다" : "「" + q + "」로 찾은 것이 없습니다",
                    "기간을 바꾸거나 다른 말로 찾아 보세요.");
            em.setTag("empty");
            holder.addView(em);
        }
    }

    View row() {
        LinearLayout r = Ui.vbox(this);
        int p = Ui.dp(this, 12);
        r.setPadding(p, Ui.dp(this, 10), p, Ui.dp(this, 10));
        LinearLayout l1 = Ui.hbox(this);
        TextView a = Ui.one(this, "", 15, Ui.TEXT, true);
        TextView amt = Ui.one(this, "", 15, Ui.TEXT, true);
        amt.setGravity(Gravity.END);
        l1.addView(a, Ui.weight(1));
        LinearLayout.LayoutParams ap = new LinearLayout.LayoutParams(-2, -2);
        ap.leftMargin = Ui.dp(this, 8);
        l1.addView(amt, ap);
        TextView l2 = Ui.one(this, "", 13.5f, Ui.TEXT, false);
        TextView l3 = Ui.one(this, "", 12.5f, Ui.MUTE, false);
        r.addView(l1, Ui.fillW());
        Ui.add(r, l2, 3);
        Ui.add(r, l3, 2);
        a.setId(1);
        amt.setId(2);
        l2.setId(3);
        l3.setId(4);
        return r;
    }

    void bindRow(View v, JSONObject o) {
        Rows.rowBg(v, false);
        TextView a = v.findViewById(1), amt = v.findViewById(2), l2 = v.findViewById(3), l3 = v.findViewById(4);
        String grp = Api.s(o, "_grp");
        if (grp.isEmpty()) {
            a.setText(Api.s(o, "customer"));
            amt.setText(Ui.num(Math.round(o.optDouble("supply", 0))));
            amt.setTextColor(o.optDouble("supply", 0) < 0 ? Ui.RED : Ui.TEXT);
            String code = Api.s(o, "code"), pn = Api.s(o, "pname");
            l2.setText(pn.isEmpty() ? code : (code.isEmpty() ? pn : pn + "  ·  " + code));
            l3.setText(Api.s(o, "date") + "   " + Ui.num(o.optDouble("qty", 0)) + " × " + Ui.num(o.optDouble("price", 0))
                    + (Api.s(o, "slip_no").isEmpty() ? "" : "   #" + Api.s(o, "slip_no")));
        } else {
            boolean byCust = grp.equals("cust");
            a.setText(Api.s(o, "key"));
            amt.setText(Ui.won(o.optDouble("supply")));
            amt.setTextColor(Ui.TEXT);
            l2.setText(byCust ? o.optInt("n") + "줄" : (Api.s(o, "pname").equals(Api.s(o, "key")) ? "" : Api.s(o, "pname")));
            l3.setText("수량 " + Ui.num(o.optDouble("qty")) + (byCust ? "" : "  ·  " + o.optInt("n") + "줄") + "  ·  마지막 " + Api.s(o, "last"));
        }
        l2.setVisibility(l2.getText().length() == 0 ? View.GONE : View.VISIBLE);
    }

    // ── 누르면 ────────────────────────────────────────────
    void tap(JSONObject o) {
        String grp = Api.s(o, "_grp");
        if (grp.equals("cust")) {
            cust = Api.s(o, "key");
            view = "line";
            chips(viewRow, VIEWS, view);
            load();
            return;
        }
        if (grp.equals("item")) {
            q = Api.s(o, "key");
            qIn.setText(q);
            view = "line";
            chips(viewRow, VIEWS, view);
            load();
            return;
        }
        LinearLayout box = Ui.vbox(this);
        int p = Ui.dp(this, 18);
        box.setPadding(p, Ui.dp(this, 8), p, 0);
        box.addView(Ui.kv(this, "날짜", Api.s(o, "date")));
        box.addView(Ui.kv(this, sales() ? "거래처" : "매입처", Api.s(o, "customer")));
        box.addView(Ui.kv(this, "품번", Api.s(o, "code")));
        box.addView(Ui.kv(this, "품명", Api.s(o, "pname")));
        box.addView(Ui.kv(this, "수량", Ui.num(o.optDouble("qty", 0))));
        box.addView(Ui.kv(this, "단가", Ui.num(o.optDouble("price", 0)) + "원"));
        box.addView(Ui.kv(this, "공급가", Ui.num(Math.round(o.optDouble("supply", 0))) + "원"));
        box.addView(Ui.kv(this, "부가세", Ui.num(Math.round(o.optDouble("vat", 0))) + "원"));
        box.addView(Ui.kv(this, "합계", Ui.num(Math.round(o.optDouble("total", 0))) + "원"));
        if (!Api.s(o, "slip_no").isEmpty()) box.addView(Ui.kv(this, "전표번호", Api.s(o, "slip_no")));
        if (!Api.s(o, "memo").isEmpty()) box.addView(Ui.kv(this, "메모", Api.s(o, "memo")));
        final String c = Api.s(o, "customer"), code = Api.s(o, "code");
        AlertDialog.Builder d = new AlertDialog.Builder(this).setTitle(sales() ? "매출 한 줄" : "매입 한 줄").setView(box)
                .setPositiveButton("닫기", null);
        if (!c.isEmpty() && !c.equals(cust)) d.setNeutralButton("이 " + (sales() ? "거래처" : "매입처") + "만", (x, w) -> {
            cust = c;
            load();
        });
        if (!code.isEmpty()) d.setNegativeButton("품번 보기", (x, w) ->
                startActivity(new Intent(this, ItemsActivity.class).putExtra("q", code)));
        d.show();
    }
}
