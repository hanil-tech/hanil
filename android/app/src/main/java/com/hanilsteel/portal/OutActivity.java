package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   🚚 출고 관리 — 찍어서 싣기(짐 목록) → 고객사별 「출고 저장」 → 사진
// ════════════════════════════════════════════════════════════════════
//   ⭐ 포털 기사용 출고(/driver)와 같은 길: 라벨(HANIL|품번|수량|날짜|로트|일련) · 파레트(HANIL-PL) · 품번을 찍으면
//      포털(/api/scanout/read)이 남은 주문을 찾아 준다 → 짐 목록에 고객사별로 쌓인다.
//   ⭐ 「출고 저장」 = 그 고객사 거래명세(출하 전표) 한 장(POST /api/ship). 사무실은 인쇄 대기에서 바로 본다.
//   ⭐ 같은 라벨을 또 찍으면 묻는다(실수로 두 번). 이미 출하된 라벨이면 「다시 씀」으로 표시해 넘긴다.
//   ⭐ 짐 목록은 폰에 남는다 — 화면을 닫았다 열어도 그대로.
//   ⚠ made_via 는 'driver'(현장 폰에서 끊은 전표) — 미등록 거래처·단가 문을 현장에서 막지 않고, 전표 비고와
//     인쇄 대기에 빨갛게 남겨 사무실이 인쇄 전에 바로잡는다(포털 ship.js 의 규칙).

import android.app.AlertDialog;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.os.Bundle;
import android.util.Base64;
import android.view.Gravity;
import android.view.View;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.core.content.FileProvider;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

public class OutActivity extends BaseActivity {

    FrameLayout body;
    LinearLayout tabs, cartBox, msgBox;
    ScrollView scanPage;
    TextView tScan, tPend, tToday;
    int tab = 0;
    JSONObject cart;              // {lines:[{customer,order_id,part_no,part_name,spec,qty,unit}], serials:[{serial,part_no,customer,reused}]}
    ActivityResultLauncher<Uri> camera;
    Uri shotUri;
    int shotSlip;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        setTitles("출고 관리", Session.name());
        addAction("⟳", v -> showTab(tab));
        camera = registerForActivityResult(new ActivityResultContracts.TakePicture(), ok -> {
            if (ok != null && ok && shotUri != null) sendPhoto(shotSlip, shotUri);
        });
        loadCart();

        LinearLayout col = Ui.vbox(this);
        tabs = new LinearLayout(this);
        tabs.setPadding(Ui.dp(this, 10), Ui.dp(this, 10), Ui.dp(this, 10), Ui.dp(this, 4));
        tScan = tabChip("📷 찍어서 싣기", 0);
        tPend = tabChip("출고 대기", 1);
        tToday = tabChip("오늘 출고", 2);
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
        sp.addView(scanBar("제품 라벨 · 파레트를 찍거나 품번 입력", this::read), Ui.fillW());
        msgBox = Ui.vbox(this);
        Ui.add(sp, msgBox, 8);
        cartBox = Ui.vbox(this);
        Ui.add(sp, cartBox, 4);
        drawCart();
        showTab(0);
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
        Ui.chipOn(tPend, i == 1);
        Ui.chipOn(tToday, i == 2);
        body.removeAllViews();
        if (i == 0) {
            body.addView(scanPage);
            drawCart();
        } else if (i == 1) pending();
        else today();
    }

    // ── 짐 목록(폰에 남긴다) ──────────────────────────────────
    void loadCart() {
        try {
            cart = new JSONObject(getSharedPreferences("hanilCart", MODE_PRIVATE).getString("cart", "{}"));
        } catch (Exception e) {
            cart = new JSONObject();
        }
        try {
            if (!cart.has("lines")) cart.put("lines", new JSONArray());
            if (!cart.has("serials")) cart.put("serials", new JSONArray());
        } catch (Exception ignore) {
        }
    }

    void saveCart() {
        getSharedPreferences("hanilCart", MODE_PRIVATE).edit().putString("cart", cart.toString()).apply();
    }

    JSONArray lines() {
        return Api.arr(cart, "lines");
    }

    JSONArray serials() {
        return Api.arr(cart, "serials");
    }

    boolean inCart(String serial) {
        JSONArray s = serials();
        for (int i = 0; i < s.length(); i++) if (serial.equalsIgnoreCase(Api.s(s.optJSONObject(i), "serial"))) return true;
        return false;
    }

    java.util.Set<String> cartCustomers() {
        java.util.Set<String> s = new java.util.LinkedHashSet<>();
        JSONArray l = lines();
        for (int i = 0; i < l.length(); i++) s.add(Api.s(l.optJSONObject(i), "customer"));
        return s;
    }

    void addLine(String customer, JSONObject row, String part, String name, String spec, double qty, String unit) {
        try {
            JSONArray l = lines();
            int oid = row == null ? 0 : row.optInt("id");
            for (int i = 0; i < l.length(); i++) {
                JSONObject x = l.optJSONObject(i);
                if (x != null && customer.equals(Api.s(x, "customer")) && x.optInt("order_id") == oid && part.equals(Api.s(x, "part_no"))) {
                    x.put("qty", Api.n(x, "qty") + qty);
                    saveCart();
                    return;
                }
            }
            JSONObject x = new JSONObject();
            x.put("customer", customer);
            x.put("order_id", oid);
            x.put("part_no", part);
            x.put("part_name", name);
            x.put("spec", spec);
            x.put("qty", qty);
            x.put("unit", unit == null || unit.isEmpty() ? "EA" : unit);
            if (row != null) x.put("left", Api.n(row, "left"));
            l.put(x);
            saveCart();
        } catch (Exception ignore) {
        }
    }

    void addSerial(String serial, String part, String customer, boolean reused) {
        if (serial == null || serial.isEmpty()) return;
        try {
            serials().put(new JSONObject().put("serial", serial).put("part_no", part).put("customer", customer).put("reused", reused));
            saveCart();
        } catch (Exception ignore) {
        }
    }

    // ── 찍은 것 읽기 ─────────────────────────────────────────
    void read(String code) {
        if (tab != 0) showTab(0);
        run(() -> Api.get("/api/scanout/read?code=" + Api.enc(code)), d -> checkSerial(code, d, false, false), e -> {
            feedback(false);
            String m = e.getMessage();
            if (e.body.optBoolean("in_qr")) m = "입고용 QR(발주서·외주)입니다 — 입고 관리에서 찍어 주세요.";
            if (e.body.optBoolean("all_out")) m = "이 품번은 남은 주문이 없습니다(모두 출고됨).";
            if (e.body.optBoolean("bundle_missing")) m = "모르는 파레트 번호입니다.";
            say("⚠ " + m, true);
            return true;
        });
    }

    /** 같은 라벨 또 찍음 · 이미 출하된 라벨 — 먼저 묻는다 */
    void checkSerial(String code, JSONObject d, boolean dupOk, boolean reuseOk) {
        String serial = Api.s(d, "serial");
        if (!serial.isEmpty() && !dupOk && inCart(serial)) {
            feedback(false);
            new AlertDialog.Builder(this).setTitle("같은 라벨을 또 찍었습니다")
                    .setMessage("라벨 " + serial + " 은(는) 이미 짐 목록에 있습니다.\n정말 한 번 더 담을까요?")
                    .setPositiveButton("한 번 더 담기", (x, w) -> checkSerial(code, d, true, reuseOk))
                    .setNegativeButton("아니요", null).show();
            return;
        }
        JSONObject si = d.optJSONObject("serial_info");
        if (!serial.isEmpty() && !reuseOk && si != null && si.optBoolean("shipped")) {
            feedback(false);
            new AlertDialog.Builder(this).setTitle("이미 출하한 라벨입니다")
                    .setMessage("라벨 " + serial + "\n" + Api.s(si, "shipped_at") + " · 전표 " + Api.s(si, "ship_slip_no") + " · " + Api.s(si, "shipped_by")
                            + "\n\n라벨을 다시 쓰는 것이 맞으면 「다시 씀」을 누르세요.")
                    .setPositiveButton("다시 씀", (x, w) -> checkSerial(code, d, dupOk, true))
                    .setNegativeButton("취소", null).show();
            return;
        }
        if (d.optJSONObject("bundle") != null) bundle(d, reuseOk && si != null && si.optBoolean("shipped"));
        else label(d, reuseOk && si != null && si.optBoolean("shipped"));
    }

    void label(JSONObject d, boolean reused) {
        JSONArray rows = Api.arr(d, "rows");
        List<JSONObject> open = new ArrayList<>();
        for (int i = 0; i < rows.length(); i++) {
            JSONObject r = rows.optJSONObject(i);
            if (r != null && (Api.n(r, "left") > 0 || r.optBoolean("no_order"))) open.add(r);
        }
        if (open.isEmpty()) {
            feedback(false);
            say("⚠ " + Api.s(d, "part_no") + " — 낼 주문이 없습니다", true);
            return;
        }
        //  이미 싣고 있는 고객사 것을 먼저
        java.util.Set<String> cc = cartCustomers();
        List<JSONObject> mine = new ArrayList<>();
        for (JSONObject r : open) if (cc.contains(Api.s(r, "customer"))) mine.add(r);
        List<JSONObject> pick = mine.size() == 1 ? mine : open;
        if (pick.size() == 1) {
            withQty(d, pick.get(0), reused);
            return;
        }
        String[] names = new String[pick.size()];
        for (int i = 0; i < pick.size(); i++) {
            JSONObject r = pick.get(i);
            names[i] = (Api.s(r, "customer").isEmpty() ? "(고객사 없음)" : Api.s(r, "customer"))
                    + " · 남은 " + Ui.num(Api.n(r, "left")) + (Api.s(r, "due_date").isEmpty() ? "" : " · 납기 " + Api.s(r, "due_date"));
        }
        feedback(true);
        new AlertDialog.Builder(this).setTitle(Api.s(d, "part_no") + " — 어느 주문으로 낼까요?")
                .setItems(names, (x, w) -> withQty(d, pick.get(w), reused)).setNegativeButton("취소", null).show();
    }

    void withQty(JSONObject d, JSONObject row, boolean reused) {
        double lq = Api.has(d, "label_qty") ? Api.n(d, "label_qty") : 0;
        if (d.optBoolean("hand_qty") || lq <= 0) {
            askQty(Api.s(row, "part_no") + " 몇 개 낼까요?", Api.n(row, "left"), q -> put(d, row, q, reused));
        } else {
            put(d, row, lq, reused);
        }
    }

    void put(JSONObject d, JSONObject row, double qty, boolean reused) {
        String cust = Api.s(row, "customer");
        if (cust.isEmpty()) {
            askCustomer(c -> {
                addLine(c, row, Api.s(row, "part_no"), Api.s(row, "part_name"), Api.s(row, "spec"), qty, "EA");
                addSerial(Api.s(d, "serial"), Api.s(row, "part_no"), c, reused);
                added(Api.s(row, "part_no"), qty, c);
            });
            return;
        }
        addLine(cust, row, Api.s(row, "part_no"), Api.s(row, "part_name"), Api.s(row, "spec"), qty, "EA");
        addSerial(Api.s(d, "serial"), Api.s(row, "part_no"), cust, reused);
        added(Api.s(row, "part_no"), qty, cust);
    }

    void added(String part, double qty, String cust) {
        feedback(true);
        say("✅ 담았습니다: " + part + " × " + Ui.num(qty) + " → " + cust, false);
        drawCart();
    }

    /** 파레트 — 안의 품목을 하나씩 주문에 맞춰 한꺼번에 싣는다 */
    void bundle(JSONObject d, boolean reused) {
        JSONObject B = d.optJSONObject("bundle");
        JSONArray items = Api.arr(B, "items");
        String code = Api.s(d, "serial").isEmpty() ? Api.s(B, "code") : Api.s(d, "serial");
        java.util.Set<String> cc = cartCustomers();
        run(() -> {
            JSONArray out = new JSONArray();
            for (int i = 0; i < items.length(); i++) {
                JSONObject x = items.optJSONObject(i);
                if (x == null) continue;
                JSONObject r = Api.get("/api/scanout/read?code=" + Api.enc("HANIL|" + Api.s(x, "part_no") + "|" + Ui.num(Api.n(x, "qty")).replace(",", "") + "||" + Api.s(x, "lot")));
                JSONArray rows = Api.arr(r, "rows");
                JSONObject use = null;
                for (int k = 0; k < rows.length() && use == null; k++) {
                    JSONObject o = rows.optJSONObject(k);
                    if (o != null && Api.n(o, "left") > 0 && (cc.contains(Api.s(o, "customer")) || Api.s(o, "customer").equals(Api.s(B, "customer")))) use = o;
                }
                for (int k = 0; k < rows.length() && use == null; k++) {
                    JSONObject o = rows.optJSONObject(k);
                    if (o != null && Api.n(o, "left") > 0) use = o;
                }
                if (use == null && rows.length() > 0) use = rows.optJSONObject(0);
                out.put(new JSONObject().put("item", x).put("row", use == null ? JSONObject.NULL : use));
            }
            return out;
        }, res -> {
            List<String> bad = new ArrayList<>();
            for (int i = 0; i < res.length(); i++) {
                JSONObject o = res.optJSONObject(i);
                if (o.isNull("row")) bad.add(Api.s(o.optJSONObject("item"), "part_no"));
            }
            if (!bad.isEmpty()) {
                feedback(false);
                say("⚠ 파레트를 싣지 않았습니다 — 낼 주문을 못 찾은 품목: " + android.text.TextUtils.join(", ", bad), true);
                return;
            }
            Runnable go = () -> {
                String bc = Api.s(B, "customer");
                for (int i = 0; i < res.length(); i++) {
                    JSONObject o = res.optJSONObject(i);
                    JSONObject x = o.optJSONObject("item"), row = o.optJSONObject("row");
                    String cust = Api.s(row, "customer").isEmpty() ? bc : Api.s(row, "customer");
                    addLine(cust, row, Api.s(x, "part_no"), Api.s(row, "part_name").isEmpty() ? Api.s(x, "part_name") : Api.s(row, "part_name"), Api.s(row, "spec"), Api.n(x, "qty"), Api.s(x, "unit"));
                    if (i == 0) addSerial(code, "", cust, reused);
                }
                feedback(true);
                say("✅ 파레트 " + code + " — " + res.length() + "품목을 담았습니다", false);
                drawCart();
            };
            boolean noCust = false;
            for (int i = 0; i < res.length(); i++) if (Api.s(res.optJSONObject(i).optJSONObject("row"), "customer").isEmpty() && Api.s(B, "customer").isEmpty()) noCust = true;
            if (noCust) {
                askCustomer(c -> {
                    try {
                        B.put("customer", c);
                    } catch (Exception ignore) {
                    }
                    go.run();
                });
            } else go.run();
        });
    }

    // ── 묻는 창 ──────────────────────────────────────────────
    void askQty(String title, double def, Done<Double> ok) {
        EditText e = Ui.number(this, "수량", true);
        if (def > 0) e.setText(Ui.num(def).replace(",", ""));
        LinearLayout w = Ui.vbox(this);
        int p = Ui.dp(this, 20);
        w.setPadding(p, Ui.dp(this, 8), p, 0);
        w.addView(e, Ui.fillW());
        new AlertDialog.Builder(this).setTitle(title).setView(w)
                .setPositiveButton("담기", (x, y) -> {
                    double q = InActivity.num(e);
                    if (q > 0) ok.ok(q);
                    else toast("수량을 넣어 주세요");
                }).setNegativeButton("취소", null).show();
        e.requestFocus();
    }

    void askCustomer(Done<String> ok) {
        List<String> cs = new ArrayList<>(cartCustomers());
        EditText e = Ui.input(this, "고객사 이름");
        LinearLayout w = Ui.vbox(this);
        int p = Ui.dp(this, 20);
        w.setPadding(p, Ui.dp(this, 8), p, 0);
        if (!cs.isEmpty()) {
            LinearLayout ch = new LinearLayout(this);
            for (String c : cs) {
                TextView t = Ui.chip(this, c, false);
                t.setOnClickListener(v -> e.setText(c));
                Ui.addChip(ch, t);
            }
            w.addView(Ui.chipRow(this, ch));
        }
        Ui.add(w, e, 8);
        new AlertDialog.Builder(this).setTitle("어느 고객사로 낼까요?").setMessage("이 주문에는 고객사가 적혀 있지 않습니다.").setView(w)
                .setPositiveButton("확인", (x, y) -> {
                    String c = e.getText().toString().trim();
                    if (!c.isEmpty()) ok.ok(c);
                }).setNegativeButton("취소", null).show();
    }

    void say(String s, boolean bad) {
        msgBox.removeAllViews();
        TextView t = Ui.text(this, s, 14.5f, bad ? Ui.RED : Ui.GREEN, true);
        t.setPadding(Ui.dp(this, 12), Ui.dp(this, 10), Ui.dp(this, 12), Ui.dp(this, 10));
        t.setBackground(Ui.box(bad ? Ui.RED_BG : Ui.GREEN_BG, 10, 0, this));
        msgBox.addView(t, Ui.fillW());
    }

    // ── 짐 목록 그리기 ────────────────────────────────────────
    void drawCart() {
        cartBox.removeAllViews();
        JSONArray l = lines();
        int total = 0;
        Map<String, List<Integer>> by = new LinkedHashMap<>();
        for (int i = 0; i < l.length(); i++) {
            JSONObject x = l.optJSONObject(i);
            if (x == null) continue;
            by.computeIfAbsent(Api.s(x, "customer"), k -> new ArrayList<>()).add(i);
            total++;
        }
        tScan.setText("📷 찍어서 싣기" + (total > 0 ? " " + total : ""));
        if (total == 0) {
            LinearLayout c = Ui.card(this);
            c.addView(Ui.title(this, "짐 목록이 비었습니다"));
            c.addView(Ui.text(this, "① 제품 라벨이나 파레트 라벨을 찍습니다 — 고객사별로 쌓입니다\n② 다 실었으면 고객사 카드의 「출고 저장」\n③ 저장하면 사무실 인쇄 대기에 바로 올라갑니다(사진도 남길 수 있습니다)", 14, Ui.TEXT, false));
            Ui.add(cartBox, c, 6);
            return;
        }
        for (Map.Entry<String, List<Integer>> e : by.entrySet()) {
            String cust = e.getKey();
            LinearLayout c = Ui.card(this);
            LinearLayout h = Ui.hbox(this);
            h.addView(Ui.one(this, "🏢 " + cust, 17, Ui.TEXT, true), Ui.weight(1));
            int ns = 0;
            JSONArray s = serials();
            for (int i = 0; i < s.length(); i++) if (cust.equals(Api.s(s.optJSONObject(i), "customer"))) ns++;
            if (ns > 0) h.addView(Ui.tag(this, "라벨 " + ns, Ui.MUTE, Ui.BG));
            c.addView(h);
            double sum = 0;
            for (int idx : e.getValue()) {
                JSONObject x = l.optJSONObject(idx);
                sum += Api.n(x, "qty");
                c.addView(lineRow(idx, x));
            }
            c.addView(Ui.mute(this, e.getValue().size() + "품목 · 합계 " + Ui.num(sum)));
            LinearLayout btn = Ui.hbox(this);
            btn.addView(Ui.dangerButton(this, "비우기", v -> confirm("짐 비우기", cust + " 짐을 모두 뺄까요?", "비우기", () -> {
                removeCustomer(cust);
                drawCart();
            })), Ui.weight(1));
            LinearLayout.LayoutParams sp = Ui.weight(2.2f);
            sp.leftMargin = Ui.dp(this, 8);
            btn.addView(Ui.button(this, "🚚 출고 저장", true, v -> save(cust, false, "")), sp);
            Ui.add(c, btn, 12);
            Ui.add(cartBox, c, 10);
        }
    }

    View lineRow(int idx, JSONObject x) {
        LinearLayout r = Ui.hbox(this);
        r.setPadding(0, Ui.dp(this, 8), 0, Ui.dp(this, 4));
        LinearLayout tx = Ui.vbox(this);
        tx.addView(Ui.one(this, Api.s(x, "part_no"), 15, Ui.TEXT, true));
        tx.addView(Ui.one(this, Api.s(x, "part_name") + (x.optInt("order_id") == 0 ? "  (주문 없음)" : ""), 13, Ui.MUTE, false));
        r.addView(tx, Ui.weight(1));
        TextView minus = Ui.button(this, "−", false, v -> bump(idx, -1));
        TextView qty = Ui.text(this, Ui.num(Api.n(x, "qty")), 18, Ui.ACC, true);
        qty.setGravity(Gravity.CENTER);
        qty.setMinWidth(Ui.dp(this, 56));
        qty.setOnClickListener(v -> askQty(Api.s(x, "part_no") + " 수량", Api.n(x, "qty"), q -> {
            try {
                x.put("qty", q);
            } catch (Exception ignore) {
            }
            saveCart();
            drawCart();
        }));
        TextView plus = Ui.button(this, "+", false, v -> bump(idx, 1));
        TextView del = Ui.text(this, "✕", 18, Ui.MUTE, false);
        del.setPadding(Ui.dp(this, 12), Ui.dp(this, 8), Ui.dp(this, 4), Ui.dp(this, 8));
        del.setOnClickListener(v -> {
            try {
                lines().remove(idx);
            } catch (Exception ignore) {
            }
            saveCart();
            drawCart();
        });
        LinearLayout.LayoutParams bp = new LinearLayout.LayoutParams(Ui.dp(this, 44), Ui.dp(this, 44));
        r.addView(minus, bp);
        r.addView(qty);
        r.addView(plus, new LinearLayout.LayoutParams(Ui.dp(this, 44), Ui.dp(this, 44)));
        r.addView(del);
        return r;
    }

    void bump(int idx, double d) {
        JSONObject x = lines().optJSONObject(idx);
        if (x == null) return;
        double q = Math.max(1, Api.n(x, "qty") + d);
        try {
            x.put("qty", q);
        } catch (Exception ignore) {
        }
        saveCart();
        drawCart();
    }

    void removeCustomer(String cust) {
        JSONArray nl = new JSONArray(), ns = new JSONArray();
        JSONArray l = lines(), s = serials();
        for (int i = 0; i < l.length(); i++) if (!cust.equals(Api.s(l.optJSONObject(i), "customer"))) nl.put(l.optJSONObject(i));
        for (int i = 0; i < s.length(); i++) if (!cust.equals(Api.s(s.optJSONObject(i), "customer"))) ns.put(s.optJSONObject(i));
        try {
            cart.put("lines", nl);
            cart.put("serials", ns);
        } catch (Exception ignore) {
        }
        saveCart();
    }

    // ── 출고 저장 ───────────────────────────────────────────
    void save(String cust, boolean force, String reason) {
        JSONObject b = new JSONObject();
        try {
            b.put("made_via", "driver");
            b.put("customer", cust);
            JSONArray items = new JSONArray();
            JSONArray l = lines();
            for (int i = 0; i < l.length(); i++) {
                JSONObject x = l.optJSONObject(i);
                if (x == null || !cust.equals(Api.s(x, "customer"))) continue;
                items.put(new JSONObject().put("order_id", x.optInt("order_id")).put("part_no", Api.s(x, "part_no"))
                        .put("part_name", Api.s(x, "part_name")).put("spec", Api.s(x, "spec")).put("qty", Api.n(x, "qty")).put("unit", Api.s(x, "unit")));
            }
            JSONArray ser = new JSONArray(), reu = new JSONArray(), sp = new JSONArray();
            JSONArray s = serials();
            for (int i = 0; i < s.length(); i++) {
                JSONObject x = s.optJSONObject(i);
                if (x == null || !cust.equals(Api.s(x, "customer"))) continue;
                ser.put(Api.s(x, "serial"));
                if (x.optBoolean("reused")) reu.put(Api.s(x, "serial"));
                sp.put(new JSONObject().put("serial", Api.s(x, "serial")).put("part_no", Api.s(x, "part_no")));
            }
            b.put("items", items);
            b.put("serials", ser);
            b.put("reused_serials", reu);
            b.put("serial_parts", sp);
            if (force) {
                b.put("force", 1);
                b.put("force_reason", reason);
            }
        } catch (Exception ignore) {
        }
        run(() -> Api.post("/api/ship", b), j -> {
            feedback(true);
            removeCustomer(cust);
            drawCart();
            int id = j.optInt("id");
            String slip = Api.s(j, "slip_no");
            say("✅ 출고 저장: " + cust + " · 전표 " + slip + (Api.s(j, "merged_note").isEmpty() ? "" : "\n" + Api.s(j, "merged_note")), false);
            new AlertDialog.Builder(this).setTitle("출고를 저장했습니다")
                    .setMessage(cust + "\n전표 " + slip + "\n\n실은 모습을 사진으로 남길까요?")
                    .setPositiveButton("사진 찍기", (x, w) -> shoot(id))
                    .setNegativeButton("닫기", null).show();
        }, e -> {
            feedback(false);
            if (e.code == 409 && (e.body.optBoolean("bom_block") || e.body.optBoolean("erp_block"))) {
                EditText why = Ui.input(this, "그래도 내보내는 까닭");
                LinearLayout w = Ui.vbox(this);
                int p = Ui.dp(this, 20);
                w.setPadding(p, Ui.dp(this, 8), p, 0);
                w.addView(why, Ui.fillW());
                new AlertDialog.Builder(this).setTitle("확인이 필요합니다").setMessage(e.getMessage()).setView(w)
                        .setPositiveButton("그래도 저장", (x, y) -> {
                            String r = why.getText().toString().trim();
                            if (r.isEmpty()) toast("까닭을 적어 주세요");
                            else save(cust, true, r);
                        }).setNegativeButton("취소", null).show();
                return true;
            }
            if (e.body.optBoolean("cust_block")) {
                alert("등록된 거래처가 아닙니다", e.getMessage() + "\n" + Api.s(e.body, "how"));
                return true;
            }
            return false;
        });
    }

    // ── 📷 사진 ────────────────────────────────────────────
    void shoot(int slipId) {
        try {
            File dir = new File(getCacheDir(), "camera");
            dir.mkdirs();
            File f = new File(dir, "ship-" + slipId + "-" + System.currentTimeMillis() + ".jpg");
            shotUri = FileProvider.getUriForFile(this, getPackageName() + ".files", f);
            shotSlip = slipId;
            camera.launch(shotUri);
        } catch (Exception e) {
            alert("카메라를 열지 못했습니다", String.valueOf(e.getMessage()));
        }
    }

    void sendPhoto(int slipId, Uri uri) {
        run(() -> {
            Bitmap b;
            try (java.io.InputStream in = getContentResolver().openInputStream(uri)) {
                BitmapFactory.Options o = new BitmapFactory.Options();
                o.inSampleSize = 2;
                b = BitmapFactory.decodeStream(in, null, o);
            }
            if (b == null) throw new Exception("사진을 읽지 못했습니다");
            int max = 1600;
            if (b.getWidth() > max || b.getHeight() > max) {
                float s = (float) max / Math.max(b.getWidth(), b.getHeight());
                b = Bitmap.createScaledBitmap(b, Math.round(b.getWidth() * s), Math.round(b.getHeight() * s), true);
            }
            ByteArrayOutputStream o = new ByteArrayOutputStream();
            b.compress(Bitmap.CompressFormat.JPEG, 82, o);
            String data = "data:image/jpeg;base64," + Base64.encodeToString(o.toByteArray(), Base64.NO_WRAP);
            JSONObject body = new JSONObject().put("photos", new JSONArray().put(new JSONObject().put("data", data).put("memo", "전체")));
            return Api.post("/api/ship/" + slipId + "/photos", body);
        }, j -> {
            toast("사진을 올렸습니다");
            new AlertDialog.Builder(this).setTitle("사진을 올렸습니다").setMessage("한 장 더 찍을까요?")
                    .setPositiveButton("한 장 더", (x, w) -> shoot(slipId)).setNegativeButton("끝", null).show();
        });
    }

    // ── 출고 대기(남은 주문) ─────────────────────────────────
    void pending() {
        ScrollView sv = new ScrollView(this);
        LinearLayout col = Ui.vbox(this);
        int p = Ui.dp(this, 12);
        col.setPadding(p, Ui.dp(this, 4), p, Ui.dp(this, 40));
        sv.addView(col);
        body.addView(sv);
        run(() -> Api.get("/api/ship/pending"), j -> {
            JSONArray rows = Api.arr(j, "rows");
            if (rows.length() == 0) {
                col.addView(Ui.empty(this, "🚚", "낼 주문이 없습니다", null));
                return;
            }
            Map<String, List<JSONObject>> by = new LinkedHashMap<>();
            for (int i = 0; i < rows.length(); i++) {
                JSONObject r = rows.optJSONObject(i);
                if (r == null || Api.n(r, "left") <= 0) continue;
                by.computeIfAbsent(Api.s(r, "customer").isEmpty() ? "(고객사 없음)" : Api.s(r, "customer"), k -> new ArrayList<>()).add(r);
            }
            for (Map.Entry<String, List<JSONObject>> e : by.entrySet()) {
                LinearLayout c = Ui.card(this);
                c.addView(Ui.text(this, "🏢 " + e.getKey() + "  · " + e.getValue().size() + "건", 16, Ui.TEXT, true));
                for (JSONObject r : e.getValue()) {
                    LinearLayout l = Ui.hbox(this);
                    l.setPadding(0, Ui.dp(this, 8), 0, Ui.dp(this, 4));
                    LinearLayout tx = Ui.vbox(this);
                    tx.addView(Ui.one(this, Api.s(r, "part_no") + "  " + Api.s(r, "part_name"), 14.5f, Ui.TEXT, true));
                    double ready = Api.n(r, "ready");
                    tx.addView(Ui.one(this, "남은 " + Ui.num(Api.n(r, "left")) + (ready > 0 ? " · 준비 " + Ui.num(ready) : "") + (Api.s(r, "due_date").isEmpty() ? "" : " · 납기 " + Api.s(r, "due_date")), 12.5f, Ui.MUTE, false));
                    l.addView(tx, Ui.weight(1));
                    String cust = Api.s(r, "customer");
                    TextView add = Ui.button(this, "담기", false, v -> askQty(Api.s(r, "part_no") + " 몇 개 낼까요?",
                            ready > 0 ? Math.min(ready, Api.n(r, "left")) : Api.n(r, "left"), q -> {
                                if (cust.isEmpty()) askCustomer(cc -> {
                                    addLine(cc, r, Api.s(r, "part_no"), Api.s(r, "part_name"), Api.s(r, "spec"), q, "EA");
                                    toast("담았습니다 → " + cc);
                                });
                                else {
                                    addLine(cust, r, Api.s(r, "part_no"), Api.s(r, "part_name"), Api.s(r, "spec"), q, "EA");
                                    toast("담았습니다 → " + cust);
                                }
                                tScan.setText("📷 찍어서 싣기 " + lines().length());
                            }));
                    l.addView(add);
                    c.addView(Ui.line(this));
                    c.addView(l);
                }
                Ui.add(col, c, 10);
            }
        });
    }

    // ── 오늘 출고 ───────────────────────────────────────────
    void today() {
        ScrollView sv = new ScrollView(this);
        LinearLayout col = Ui.vbox(this);
        int p = Ui.dp(this, 12);
        col.setPadding(p, Ui.dp(this, 4), p, Ui.dp(this, 40));
        sv.addView(col);
        body.addView(sv);
        String d = new SimpleDateFormat("yyyy-MM-dd", Locale.ROOT).format(new Date());
        run(() -> Api.get("/api/ship?from=" + d + "&to=" + d), j -> {
            JSONArray rows = Api.arr(j, "rows");
            if (rows.length() == 0) {
                col.addView(Ui.empty(this, "🚚", "오늘 출고가 아직 없습니다", null));
                return;
            }
            for (int i = 0; i < rows.length(); i++) {
                JSONObject s = rows.optJSONObject(i);
                if (s == null) continue;
                LinearLayout c = Ui.card(this);
                LinearLayout h = Ui.hbox(this);
                h.addView(Ui.one(this, Api.s(s, "customer"), 16, Ui.TEXT, true), Ui.weight(1));
                h.addView(Ui.tag(this, Api.s(s, "slip_no"), Ui.ACC, Ui.ACC_BG));
                c.addView(h);
                JSONArray items = Api.arr(s, "items");
                StringBuilder sb = new StringBuilder();
                for (int k = 0; k < items.length() && k < 5; k++) {
                    JSONObject it = items.optJSONObject(k);
                    if (it != null) sb.append(sb.length() > 0 ? "\n" : "").append("· ").append(Api.s(it, "part_no")).append("  ").append(Ui.num(Api.n(it, "qty")));
                }
                if (items.length() > 5) sb.append("\n… 외 ").append(items.length() - 5).append("개");
                Ui.add(c, Ui.text(this, sb.toString(), 13.5f, Ui.TEXT, false), 4);
                String at = Api.s(s, "created_at");
                c.addView(Ui.mute(this, ItemsActivity.join(" · ", at.length() >= 16 ? at.substring(11, 16) : at, Api.s(s, "created_by"),
                        "합계 " + Ui.num(Api.n(s, "qty")), "사진 " + s.optInt("photos"), Api.s(s, "print_at").isEmpty() ? "인쇄 전" : "인쇄됨")));
                int id = s.optInt("id");
                Ui.add(c, Ui.button(this, "📷 사진 더하기", false, v -> shoot(id)), 8);
                Ui.add(col, c, 10);
            }
        });
    }
}
