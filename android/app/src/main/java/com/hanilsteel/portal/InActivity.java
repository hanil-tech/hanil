package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   📥 입고 관리 — 찍어서 입고 · 오늘 입고 · 업체 납품 대기
// ════════════════════════════════════════════════════════════════════
//   ⭐ 찍는 것: 발주서 QR(HANIL-PO) · 업체 납품서(HANIL-PV) · 업체 라벨(HANIL-PVL) · 외주 의뢰서(HANIL-OS)
//      · 우리 라벨(HANIL|품번|수량|…) · 품번만. 무엇을 찍든 포털(/api/scanin/read)이 알아보고 남은 발주 줄을 준다.
//   ⭐ 줄마다 수량(라벨 수량 또는 남은 수량이 먼저 들어가 있다) · 불량 → 「입고 등록」(/api/scanin/put).
//   ⭐ 업체 납품서는 포털처럼 한 번에 「납품 승인」(전 품목 입고) 또는 「반려」.
//   ⚠ 남은 것보다 많이 넣거나(over) 10분 안에 같은 수량을 또 넣으면(dup) 포털이 멈춘다 → 물어보고 force 로 다시.
//   ⚠ 손 스캐너(PDA)는 입력 칸에 글자 + Enter 로 들어온다 — 카메라와 같은 길.

import android.os.Bundle;
import android.text.InputType;
import android.view.View;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

public class InActivity extends BaseActivity {

    FrameLayout body;
    LinearLayout tabs, result;
    ScrollView scanPage;
    TextView tScan, tToday, tPv;
    String lastCode = "";
    int tab = 0;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        setTitles("입고 관리", Session.name());
        addAction("⟳", v -> refreshTab());
        LinearLayout col = Ui.vbox(this);
        tabs = new LinearLayout(this);
        tabs.setPadding(Ui.dp(this, 10), Ui.dp(this, 10), Ui.dp(this, 10), Ui.dp(this, 4));
        tScan = tabChip("📷 찍어서 입고", 0);
        tToday = tabChip("오늘 입고", 1);
        tPv = tabChip("업체 납품 대기", 2);
        col.addView(Ui.chipRow(this, tabs));
        body = new FrameLayout(this);
        col.addView(body, new LinearLayout.LayoutParams(-1, 0, 1f));
        //  📷 첫 화면 「QR 확인」에서 찍고 넘어왔으면 그 QR 을 곧바로 읽는다
        String qc = getIntent().getStringExtra("code");
        if (qc != null && !qc.isEmpty()) body.post(() -> read(qc));
        setBody(col);

        scanPage = new ScrollView(this);
        LinearLayout sp = Ui.vbox(this);
        int p = Ui.dp(this, 12);
        sp.setPadding(p, Ui.dp(this, 6), p, Ui.dp(this, 40));
        scanPage.addView(sp);
        sp.addView(scanBar("발주서 · 납품서 · 라벨을 찍거나 품번 입력", this::read), Ui.fillW());
        result = Ui.vbox(this);
        Ui.add(sp, result, 10);
        hint();
        showTab(0);
        loadPvCount();
    }

    TextView tabChip(String label, int i) {
        TextView c = Ui.chip(this, label, i == 0);
        c.setOnClickListener(v -> showTab(i));
        Ui.addChip(tabs, c);
        return c;
    }

    void showTab(int i) {
        tab = i;
        Ui.chipOn(tScan, i == 0);
        Ui.chipOn(tToday, i == 1);
        Ui.chipOn(tPv, i == 2);
        body.removeAllViews();
        if (i == 0) body.addView(scanPage);
        else if (i == 1) today();
        else pending();
    }

    void refreshTab() {
        if (tab == 0) {
            if (!lastCode.isEmpty()) read(lastCode);
        } else showTab(tab);
        loadPvCount();
    }

    void hint() {
        result.removeAllViews();
        LinearLayout c = Ui.card(this);
        c.addView(Ui.title(this, "이렇게 씁니다"));
        c.addView(Ui.text(this, "① 발주서 QR · 업체 납품서 · 업체 라벨 · 우리 라벨을 찍습니다\n② 남은 발주 줄이 나오면 수량을 확인합니다\n③ 「입고 등록」을 누르면 끝 — 포털 입고·매입장에 바로 들어갑니다", 14, Ui.TEXT, false));
        result.addView(c, Ui.fillW());
    }

    void loadPvCount() {
        Api.IO.execute(() -> {
            try {
                JSONObject j = Api.get("/api/pv/pending?state=wait");
                int n = j.optInt("wait_n");
                runOnUiThread(() -> tPv.setText("업체 납품 대기" + (n > 0 ? " " + n : "")));
            } catch (Exception ignore) {
            }
        });
    }

    // ── 찍은 것 읽기 ─────────────────────────────────────────
    void read(String code) {
        lastCode = code;
        if (tab != 0) showTab(0);
        run(() -> Api.get("/api/scanin/read?code=" + Api.enc(code)), j -> draw(code, j), e -> {
            feedback(false);
            result.removeAllViews();
            result.addView(warn("⚠ " + e.getMessage(), true), Ui.fillW());
            return true;
        });
    }

    void draw(String code, JSONObject j) {
        result.removeAllViews();
        if (!j.optBoolean("ok")) {
            feedback(false);
            String msg = Api.s(j, "error");
            if (j.optBoolean("all_in")) msg = "이 품번은 남은 발주가 없습니다(모두 입고됨).";
            if (j.optBoolean("no_item")) msg = "품목 마스터에 없는 품번입니다: " + Api.s(j, "part_no");
            if (j.optBoolean("ship_label")) msg = "제품(출하) 라벨입니다 — 출고 관리에서 찍어 주세요.";
            result.addView(warn("⚠ " + (msg.isEmpty() ? "찾지 못했습니다" : msg), true), Ui.fillW());
            return;
        }
        feedback(true);
        String kind = Api.s(j, "kind");
        if (kind.equals("wo")) {
            JSONObject o = j.optJSONObject("order");
            result.addView(warn("작업지시서입니다(" + (o == null ? "" : Api.s(o, "part_no") + " " + Api.s(o, "part_name")) + ") — 입고할 것이 아닙니다.", false), Ui.fillW());
            return;
        }
        LinearLayout head = Ui.card(this);
        String title;
        switch (kind) {
            case "po": title = "📄 발주서"; break;
            case "pv": title = "🚚 업체 납품서 " + Api.s(j, "slip_no"); break;
            case "os": title = "🔧 외주 의뢰"; break;
            default: title = "🏷 " + (j.optBoolean("was_label") ? "라벨" : "품번") + " " + Api.s(j, "part_no"); break;
        }
        head.addView(Ui.title(this, title));
        if (kind.equals("pv")) {
            head.addView(Ui.kv(this, "업체", Api.s(j, "vendor")));
            head.addView(Ui.kv(this, "납품일", Api.s(j, "ship_date")));
            head.addView(Ui.kv(this, "상태", pvState(Api.s(j, "state"))));
        }
        if (j.has("label_qty") && !j.isNull("label_qty")) head.addView(Ui.kv(this, "라벨 수량", Ui.num(Api.n(j, "label_qty"))));
        if (!Api.s(j, "note").isEmpty()) head.addView(warn(Api.s(j, "note"), false));
        result.addView(head, Ui.fillW());

        if (kind.equals("pv") && j.optBoolean("can_judge")) {
            Ui.add(result, judgeCard(j.optInt("slip_id"), j.has("slip_rows") ? Api.arr(j, "slip_rows") : Api.arr(j, "rows"), () -> read(code)), 10);
            return;
        }
        if (j.optBoolean("done")) Ui.add(result, warn("✅ 이미 입고를 마친 것입니다", false), 10);

        JSONArray rows = Api.arr(j, "rows");
        boolean handQty = j.optBoolean("hand_qty");
        double labelQty = j.isNull("label_qty") ? -1 : j.optDouble("label_qty", -1);
        for (int i = 0; i < rows.length(); i++) {
            JSONObject r = rows.optJSONObject(i);
            if (r == null) continue;
            Ui.add(result, lineCard(code, kind, r, handQty ? -1 : (rows.length() == 1 ? labelQty : -1)), 10);
        }
        if (rows.length() > 1) Ui.add(result, Ui.mute(this, "ⓘ 남은 발주 줄이 " + rows.length() + "개입니다 — 맞는 줄에서 등록하세요(납기 빠른 순)"), 8);
    }

    static String pvState(String s) {
        switch (s) {
            case "wait": return "확인 기다림";
            case "ok": return "승인(입고 완료)";
            case "no": return "반려";
            default: return s;
        }
    }

    TextView warn(String s, boolean bad) {
        TextView t = Ui.text(this, s, 14, bad ? Ui.RED : Ui.ORANGE, true);
        t.setPadding(Ui.dp(this, 12), Ui.dp(this, 10), Ui.dp(this, 12), Ui.dp(this, 10));
        t.setBackground(Ui.box(bad ? Ui.RED_BG : Ui.ORANGE_BG, 10, 0, this));
        return t;
    }

    /** 발주 줄 하나 — 수량 넣고 입고 등록 */
    View lineCard(String code, String kind, JSONObject r, double labelQty) {
        LinearLayout c = Ui.card(this);
        LinearLayout h = Ui.hbox(this);
        h.addView(Ui.one(this, Api.s(r, "part_no"), 16, Ui.TEXT, true), Ui.weight(1));
        String no = kind.equals("os") ? Api.s(r, "req_no") : Api.s(r, "po_no");
        if (!no.isEmpty()) h.addView(Ui.tag(this, no, Ui.ACC, Ui.ACC_BG));
        c.addView(h);
        c.addView(Ui.text(this, Api.s(r, "part_name"), 14, Ui.TEXT, false));
        c.addView(Ui.mute(this, ItemsActivity.join(" · ", Api.s(r, "vendor"), Api.s(r, "os_kind"), Api.s(r, "due_date").isEmpty() ? "" : "납기 " + Api.s(r, "due_date"))));
        double left = Api.n(r, "left");
        Ui.add(c, Ui.statRow(this, Ui.stat(this, "발주", Ui.num(Api.n(r, "qty")), Ui.TEXT),
                Ui.stat(this, "입고됨", Ui.num(Api.n(r, "in_qty")), Ui.TEXT),
                Ui.stat(this, "남음", Ui.num(left), left > 0 ? Ui.ACC : Ui.GREEN)), 8);
        if (!Api.s(r, "prev_msg").isEmpty()) Ui.add(c, warn(Api.s(r, "prev_msg"), false), 8);
        if (left <= 0) {
            Ui.add(c, Ui.text(this, "✅ 이 줄은 다 들어왔습니다", 14, Ui.GREEN, true), 8);
            return c;
        }
        LinearLayout in = Ui.hbox(this);
        EditText qty = Ui.number(this, "수량", true);
        double def = labelQty > 0 ? Math.min(labelQty, left) : (labelQty == -1 ? left : left);
        qty.setText(Ui.num(def).replace(",", ""));
        EditText bad = Ui.number(this, "불량", true);
        bad.setText("0");
        in.addView(labeled("입고 수량", qty), Ui.weight(1.4f));
        LinearLayout.LayoutParams bp = Ui.weight(1);
        bp.leftMargin = Ui.dp(this, 8);
        in.addView(labeled("불량", bad), bp);
        Ui.add(c, in, 10);
        EditText memo = Ui.input(this, "불량 내용(불량이 있을 때)");
        memo.setVisibility(View.GONE);
        Ui.add(c, memo, 8);
        bad.setOnFocusChangeListener((v, f) -> memo.setVisibility(num(bad) > 0 || f ? View.VISIBLE : View.GONE));
        TextView go = Ui.button(this, "📥 입고 등록", true, null);
        go.setOnClickListener(v -> put(code, kind, r, num(qty), num(bad), memo.getText().toString().trim(), false));
        Ui.add(c, go, 10);
        if (labelQty == -1 && kind.equals("label")) qty.requestFocus();
        return c;
    }

    LinearLayout labeled(String label, View v) {
        LinearLayout l = Ui.vbox(this);
        l.addView(Ui.text(this, label, 12.5f, Ui.MUTE, false));
        l.addView(v, Ui.fillW());
        return l;
    }

    static double num(EditText e) {
        try {
            return Double.parseDouble(e.getText().toString().replace(",", "").trim());
        } catch (Exception x) {
            return 0;
        }
    }

    void put(String code, String kind, JSONObject r, double qty, double bad, String memo, boolean force) {
        if (qty <= 0 && bad <= 0) {
            toast("수량을 넣어 주세요");
            return;
        }
        JSONObject b = new JSONObject();
        try {
            if (kind.equals("os") || Api.has(r, "os_item_id")) b.put("os_item_id", r.optInt("os_item_id"));
            else b.put("item_id", r.has("item_id") && !r.isNull("item_id") ? r.optInt("item_id") : r.optInt("po_item_id"));
            b.put("qty", qty);
            b.put("bad_qty", bad);
            if (!memo.isEmpty()) b.put("bad_memo", memo);
            if (force) b.put("force", 1);
        } catch (Exception ignore) {
        }
        run(() -> Api.post("/api/scanin/put", b), j -> {
            if (!j.optBoolean("ok")) {
                feedback(false);
                alert("입고 못 함", Api.s(j, "error").isEmpty() ? "발주 줄을 찾지 못했습니다" : Api.s(j, "error"));
                return;
            }
            feedback(true);
            String m = "입고 등록: " + Api.s(j, "part_no") + " " + Ui.num(qty) + (bad > 0 ? " (불량 " + Ui.num(bad) + ")" : "")
                    + "\n남은 수량 " + Ui.num(Api.n(j, "left"));
            if (j.has("ledger_ok") && !j.optBoolean("ledger_ok") && !Api.s(j, "ledger_why").isEmpty()) m += "\n⚠ 매입장: " + Api.s(j, "ledger_why");
            toast(m);
            read(code);
        }, e -> {
            if (keepOffline(e, "/api/scanin/put", b, "입고 " + Api.s(r, "part_no") + " " + Ui.num(qty) + (bad > 0 ? " (불량 " + Ui.num(bad) + ")" : ""))) {
                feedback(true);
                return true;
            }
            if (e.code == 409 && e.body.optBoolean("over")) {
                confirm("남은 수량보다 많습니다", "남은 수량은 " + Ui.num(Api.n(e.body, "left")) + " 입니다.\n그래도 " + Ui.num(qty) + " 을 입고할까요?",
                        "그래도 입고", () -> put(code, kind, r, qty, bad, memo, true));
                return true;
            }
            if (e.code == 409 && e.body.optBoolean("dup")) {
                JSONObject pv = e.body.optJSONObject("prev");
                String who = pv == null ? "" : Api.s(pv, "when") + " " + Api.s(pv, "who") + " · " + Ui.num(Api.n(pv, "qty"));
                confirm("방금 같은 입고가 있습니다", "10분 안에 같은 수량이 이미 들어갔습니다.\n" + who + "\n\n한 번 더 넣을까요? (두 번 찍은 것이면 「취소」)",
                        "한 번 더 입고", () -> put(code, kind, r, qty, bad, memo, true));
                return true;
            }
            feedback(false);
            return false;
        });
    }

    // ── 업체 납품서 승인·반려 ──────────────────────────────────
    View judgeCard(int slipId, JSONArray items, Runnable after) {
        LinearLayout c = Ui.card(this);
        c.addView(Ui.title(this, "납품 확인 — 품목 " + items.length() + "개"));
        c.addView(Ui.mute(this, "받은 수량이 다르면 고친 뒤 「납품 승인」을 누르세요. 전 품목이 한 번에 입고됩니다."));
        List<Object[]> lines = new ArrayList<>();
        for (int i = 0; i < items.length(); i++) {
            JSONObject it = items.optJSONObject(i);
            if (it == null) continue;
            LinearLayout r = Ui.vbox(this);
            r.setPadding(0, Ui.dp(this, 10), 0, 0);
            r.addView(Ui.one(this, Api.s(it, "part_no") + "  " + Api.s(it, "part_name"), 14.5f, Ui.TEXT, true));
            String po = Api.s(it, "po_no");
            if (!po.isEmpty()) r.addView(Ui.mute(this, "발주 " + po));
            LinearLayout in = Ui.hbox(this);
            EditText q = Ui.number(this, "수량", true);
            double pq = Api.has(it, "pv_qty") ? Api.n(it, "pv_qty") : Api.n(it, "qty");
            q.setText(Ui.num(pq).replace(",", ""));
            EditText bd = Ui.number(this, "불량", true);
            bd.setText("0");
            in.addView(labeled("받은 수량 (납품 " + Ui.num(pq) + ")", q), Ui.weight(1.5f));
            LinearLayout.LayoutParams bp = Ui.weight(1);
            bp.leftMargin = Ui.dp(this, 8);
            in.addView(labeled("불량", bd), bp);
            Ui.add(r, in, 6);
            c.addView(r);
            lines.add(new Object[]{it.optInt("pv_item_id", it.optInt("id")), q, bd});
        }
        LinearLayout btn = Ui.hbox(this);
        btn.addView(Ui.dangerButton(this, "반려", v -> reject(slipId, after)), Ui.weight(1));
        LinearLayout.LayoutParams ap = Ui.weight(2);
        ap.leftMargin = Ui.dp(this, 8);
        btn.addView(Ui.button(this, "✅ 납품 승인 (입고)", true, v -> {
            JSONArray arr = new JSONArray();
            try {
                for (Object[] l : lines) {
                    arr.put(new JSONObject().put("id", l[0]).put("qty", num((EditText) l[1])).put("bad_qty", num((EditText) l[2])));
                }
            } catch (Exception ignore) {
            }
            JSONObject b = new JSONObject();
            try {
                b.put("ok", true);
                b.put("items", arr);
            } catch (Exception ignore) {
            }
            run(() -> Api.post("/api/pv/" + slipId + "/judge", b), j -> {
                feedback(true);
                toast("납품을 승인했습니다 — 입고 완료" + (Api.s(j, "ledger_why").isEmpty() ? "" : "\n⚠ " + Api.s(j, "ledger_why")));
                loadPvCount();
                after.run();
            });
        }), ap);
        Ui.add(c, btn, 14);
        return c;
    }

    void reject(int slipId, Runnable after) {
        EditText why = Ui.input(this, "반려 사유 (업체에 보입니다)");
        why.setInputType(InputType.TYPE_CLASS_TEXT);
        LinearLayout wrap = Ui.vbox(this);
        int p = Ui.dp(this, 20);
        wrap.setPadding(p, Ui.dp(this, 8), p, 0);
        wrap.addView(why, Ui.fillW());
        new android.app.AlertDialog.Builder(this).setTitle("납품서 반려").setView(wrap)
                .setPositiveButton("반려", (d, w) -> {
                    String s = why.getText().toString().trim();
                    if (s.isEmpty()) {
                        toast("반려 사유를 적어 주세요");
                        return;
                    }
                    JSONObject b = new JSONObject();
                    try {
                        b.put("ok", false);
                        b.put("reject", s);
                    } catch (Exception ignore) {
                    }
                    run(() -> Api.post("/api/pv/" + slipId + "/judge", b), j -> {
                        toast("반려했습니다");
                        loadPvCount();
                        after.run();
                    });
                }).setNegativeButton("취소", null).show();
    }

    // ── 오늘 입고 ───────────────────────────────────────────
    void today() {
        LinearLayout holder = Ui.vbox(this);
        body.addView(holder);
        run(() -> Api.get("/api/scanin/today"), j -> {
            JSONArray a = Api.arr(j, "rows");
            Rows rows = new Rows(new Rows.Binder() {
                public View make(android.content.Context c) {
                    return Ui.vbox(c);
                }

                public void bind(View v, JSONObject o, int pos) {
                    LinearLayout l = (LinearLayout) v;
                    l.removeAllViews();
                    Rows.rowBg(l, false);
                    int p = Ui.dp(InActivity.this, 12);
                    l.setPadding(p, Ui.dp(InActivity.this, 10), p, Ui.dp(InActivity.this, 10));
                    LinearLayout h = Ui.hbox(InActivity.this);
                    h.addView(Ui.one(InActivity.this, Api.s(o, "part_no"), 15, Ui.TEXT, true), Ui.weight(1));
                    h.addView(Ui.one(InActivity.this, "+" + Ui.num(Api.n(o, "qty")) + (Api.n(o, "bad_qty") > 0 ? " (불량 " + Ui.num(Api.n(o, "bad_qty")) + ")" : ""), 16, Ui.GREEN, true));
                    l.addView(h);
                    l.addView(Ui.one(InActivity.this, Api.s(o, "part_name"), 13.5f, Ui.TEXT, false));
                    String at = Api.s(o, "created_at");
                    l.addView(Ui.one(InActivity.this, ItemsActivity.join(" · ", at.length() >= 16 ? at.substring(11, 16) : at, Api.s(o, "vendor"), Api.s(o, "po_no"), Api.s(o, "created_by"),
                            "scan".equals(Api.s(o, "src")) ? "찍어서" : "pv".equals(Api.s(o, "src")) ? "업체 납품" : ""), 12.5f, Ui.MUTE, false));
                }
            });
            List<JSONObject> l = new ArrayList<>();
            for (int i = 0; i < a.length(); i++) l.add(a.optJSONObject(i));
            rows.set(l);
            holder.removeAllViews();
            TextView sum = Ui.text(this, "오늘 " + Ui.num(j.optInt("n")) + "건 · 합계 " + Ui.num(Api.n(j, "qty")), 14, Ui.MUTE, true);
            sum.setPadding(Ui.dp(this, 14), Ui.dp(this, 6), 0, 0);
            holder.addView(sum);
            if (l.isEmpty()) holder.addView(Ui.empty(this, "📥", "오늘 입고가 아직 없습니다", null));
            else holder.addView(Rows.list(this, rows), new LinearLayout.LayoutParams(-1, 0, 1f));
        });
    }

    // ── 업체 납품 대기 ───────────────────────────────────────
    void pending() {
        ScrollView sv = new ScrollView(this);
        LinearLayout col = Ui.vbox(this);
        int p = Ui.dp(this, 12);
        col.setPadding(p, Ui.dp(this, 4), p, Ui.dp(this, 40));
        sv.addView(col);
        body.addView(sv);
        run(() -> Api.get("/api/pv/pending?state=wait"), j -> {
            JSONArray a = Api.arr(j, "rows");
            if (a.length() == 0) {
                col.addView(Ui.empty(this, "🚚", "확인을 기다리는 업체 납품서가 없습니다", null));
                return;
            }
            for (int i = 0; i < a.length(); i++) {
                JSONObject s = a.optJSONObject(i);
                if (s == null) continue;
                LinearLayout c = Ui.card(this);
                LinearLayout h = Ui.hbox(this);
                h.addView(Ui.one(this, Api.s(s, "vendor"), 16, Ui.TEXT, true), Ui.weight(1));
                h.addView(Ui.tag(this, Api.s(s, "slip_no"), Ui.ACC, Ui.ACC_BG));
                c.addView(h);
                JSONArray list = Api.arr(s, "list");
                c.addView(Ui.mute(this, "납품일 " + Api.s(s, "ship_date") + " · 품목 " + list.length() + "개" + (Api.n(s, "amount") > 0 ? " · " + Ui.won(Api.n(s, "amount")) + "원" : "")));
                StringBuilder sb = new StringBuilder();
                for (int k = 0; k < list.length() && k < 4; k++) {
                    JSONObject it = list.optJSONObject(k);
                    if (it != null) sb.append(sb.length() > 0 ? "\n" : "").append("· ").append(Api.s(it, "part_no")).append("  ").append(Ui.num(Api.n(it, "qty")));
                }
                if (list.length() > 4) sb.append("\n… 외 ").append(list.length() - 4).append("개");
                Ui.add(c, Ui.text(this, sb.toString(), 13.5f, Ui.TEXT, false), 6);
                int id = s.optInt("id");
                JSONArray items = new JSONArray();
                for (int k = 0; k < list.length(); k++) {
                    JSONObject it = list.optJSONObject(k);
                    if (it == null) continue;
                    try {
                        JSONObject x = new JSONObject(it.toString());
                        x.put("pv_item_id", it.optInt("id"));
                        x.put("pv_qty", Api.n(it, "qty"));
                        items.put(x);
                    } catch (Exception ignore) {
                    }
                }
                Ui.add(c, Ui.button(this, "확인하기", false, v -> {
                    c.removeAllViews();
                    c.addView(judgeCard(id, items, () -> showTab(2)));
                }), 10);
                Ui.add(col, c, 10);
            }
        });
    }
}
