package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   ✍ 생산 실적 넣기 — 현장 반장·관리자가 폰·패드로 「무엇을 몇 개 만들었나」
// ════════════════════════════════════════════════════════════════════
//   포털 「생산 실적(/prodwork)」과 같은 자료(prod_result)에 넣는다 — 포털 화면에도 바로 보인다.
//   ⭐ 30초 안에 끝나게: 이번 주 계획에서 눌러 고르기(또는 라벨 QR 찍기) → 공정·설비는 지난번 것 그대로
//      → 양품 수량(± 단추) → 「실적 넣기」. 불량이 있으면 까닭을 고른다(포털 규칙).
//   ⭐ 계획 줄로 넣으면 포털이 그 줄을 「생산중 / 완료」로 저절로 넘긴다.
//   탭: ✍ 넣기 · 📋 오늘 실적(관리자는 길게 눌러 지우기) · 📈 기록(기간 · 불량률 · 공정별)
//   쓰는 주소: GET /api/prodwork/init?date= · POST /api/prodwork · POST /api/prodwork/process ·
//             POST /api/prodwork/machine · GET /api/prodwork/list · POST /api/prodwork/:id/delete

import android.content.SharedPreferences;
import android.os.Bundle;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import androidx.appcompat.app.AlertDialog;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.List;
import java.util.Locale;

public class ProdWorkActivity extends BaseActivity {

    static final SimpleDateFormat YMD = new SimpleDateFormat("yyyy-MM-dd", Locale.KOREA);
    static final String[] TABS = {"✍ 넣기", "📋 오늘 실적", "📈 기록"};

    Calendar day = Calendar.getInstance();
    int tab = 0;
    JSONObject init;                 // /api/prodwork/init 대답
    JSONObject picked;               // 고른 품번 {plan_id, part_no, part_name, left, qty_total, done_good, item_id}
    String process = "", machine = "", badReason = "";
    final List<String> workers = new ArrayList<>();
    String filter = "";

    TextView dayV;
    LinearLayout tabRow;
    FrameLayout body;
    SharedPreferences sp;

    // 넣기 화면 조각
    LinearLayout planBox, pickedBox, procRow, machRow, workerRow, badBox, badRow;
    EditText goodE, badE, minE, noteE;
    TextView leftV;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        sp = getSharedPreferences("hanilProdWork", MODE_PRIVATE);
        process = sp.getString("process", "");
        machine = sp.getString("machine", "");
        setTitles("생산 실적", "현장에서 바로 넣기");
        addAction("⟳", v -> load());
        addAction("🏭", v -> startActivity(new android.content.Intent(this, ProdActivity.class)));

        LinearLayout col = Ui.vbox(this);
        LinearLayout top = Ui.vbox(this);
        int p = Ui.dp(this, 10);
        top.setPadding(p, p, p, Ui.dp(this, 4));
        LinearLayout ctl = Ui.hbox(this);
        dayV = Ui.text(this, "", 16, Ui.TEXT, true);
        dayV.setGravity(Gravity.CENTER);
        dayV.setOnClickListener(v -> {
            day = Calendar.getInstance();
            load();
        });
        ctl.addView(Ui.button(this, "◀", false, v -> move(-1)), new LinearLayout.LayoutParams(Ui.dp(this, 52), Ui.dp(this, 46)));
        ctl.addView(dayV, Ui.weight(1));
        ctl.addView(Ui.button(this, "▶", false, v -> move(1)), new LinearLayout.LayoutParams(Ui.dp(this, 52), Ui.dp(this, 46)));
        top.addView(ctl, Ui.fillW());
        tabRow = new LinearLayout(this);
        for (int i = 0; i < TABS.length; i++) {
            final int k = i;
            TextView c = Ui.chip(this, TABS[i], i == tab);
            c.setOnClickListener(v -> showTab(k));
            Ui.addChip(tabRow, c);
        }
        Ui.add(top, Ui.chipRow(this, tabRow), 8);
        col.addView(top);
        body = new FrameLayout(this);
        col.addView(body, new LinearLayout.LayoutParams(-1, 0, 1f));
        setBody(col);

        String code = getIntent().getStringExtra("code");
        load();
        if (code != null && !code.isEmpty()) pendingCode = code;
    }

    String pendingCode;

    String ymd() {
        return YMD.format(day.getTime());
    }

    boolean isToday() {
        return ymd().equals(YMD.format(Calendar.getInstance().getTime()));
    }

    void move(int d) {
        day.add(Calendar.DATE, d);
        load();
    }

    void showTab(int k) {
        tab = k;
        for (int i = 0; i < tabRow.getChildCount(); i++) Ui.chipOn((TextView) tabRow.getChildAt(i), i == tab);
        draw();
    }

    void load() {
        dayV.setText(ymd() + (isToday() ? " (오늘)" : ""));
        run(() -> Api.get("/api/prodwork/init?date=" + ymd()), j -> {
            init = j;
            JSONObject last = j.optJSONObject("last");
            if (last != null) {
                if (process.isEmpty()) process = Api.s(last, "process");
                if (machine.isEmpty()) machine = Api.s(last, "machine");
                if (workers.isEmpty()) {
                    String w = Api.s(last, "worker");
                    if (w.isEmpty()) w = Api.s(j, "me");
                    for (String x : w.split("[,/·;]+")) if (!x.trim().isEmpty()) workers.add(x.trim());
                }
            }
            //  고른 계획 줄은 새 숫자(남은 수량)로 바꿔 둔다
            if (picked != null && picked.optInt("plan_id") > 0) {
                JSONObject again = planById(picked.optInt("plan_id"));
                picked = again == null ? null : fromPlan(again);
            }
            JSONObject w = j.optJSONObject("week");
            setTitles("생산 실적", (w == null ? "이번 주 계획 없음" : "주간 계획 " + Api.s(w, "week_key"))
                    + " · 오늘 양품 " + Ui.num(Api.n(j.optJSONObject("sum"), "good")));
            draw();
            if (pendingCode != null) {
                String c = pendingCode;
                pendingCode = null;
                onCode(c);
            }
        });
    }

    void draw() {
        body.removeAllViews();
        if (init == null) return;
        if (tab == 0) body.addView(drawPut());
        else if (tab == 1) body.addView(drawToday());
        else body.addView(drawHistory());
    }

    // ══════════════ ✍ 넣기 ══════════════
    View drawPut() {
        boolean wide = Ui.isWide(this);
        int p = Ui.dp(this, 12);

        LinearLayout left = Ui.vbox(this);
        left.setPadding(p, Ui.dp(this, 4), p, Ui.dp(this, 24));
        left.addView(scanBar("품번 · 품명 찾기 (라벨 QR 을 찍어도 됩니다)", this::onCode), Ui.fillW());
        pickedBox = Ui.vbox(this);
        Ui.add(left, pickedBox, 10);
        planBox = Ui.vbox(this);
        Ui.add(left, planBox, 6);

        LinearLayout form = Ui.vbox(this);
        form.setPadding(p, Ui.dp(this, 4), p, Ui.dp(this, 40));
        buildForm(form);

        drawPicked();
        drawPlans();

        if (wide) {
            LinearLayout h = Ui.hbox(this);
            h.setGravity(Gravity.NO_GRAVITY);
            ScrollView a = new ScrollView(this);
            a.addView(left);
            ScrollView c = new ScrollView(this);
            c.addView(form);
            h.addView(a, new LinearLayout.LayoutParams(0, -1, 0.45f));
            View sep = new View(this);
            sep.setBackgroundColor(Ui.LINE);
            h.addView(sep, new LinearLayout.LayoutParams(1, -1));
            h.addView(c, new LinearLayout.LayoutParams(0, -1, 0.55f));
            return h;
        }
        //  폰: 고른 품번 → 입력 칸 → (아래) 계획 목록
        LinearLayout all = Ui.vbox(this);
        left.removeView(planBox);
        left.setPadding(p, Ui.dp(this, 4), p, 0);
        all.addView(left);
        form.setPadding(p, Ui.dp(this, 4), p, Ui.dp(this, 12));
        all.addView(form);
        LinearLayout pl = Ui.vbox(this);
        pl.setPadding(p, 0, p, Ui.dp(this, 40));
        pl.addView(planBox);
        all.addView(pl);
        ScrollView sv = new ScrollView(this);
        sv.addView(all);
        return sv;
    }

    JSONObject planById(int id) {
        JSONArray a = Api.arr(init, "items");
        for (int i = 0; i < a.length(); i++) if (a.optJSONObject(i).optInt("id") == id) return a.optJSONObject(i);
        return null;
    }

    JSONObject fromPlan(JSONObject it) {
        JSONObject o = new JSONObject();
        try {
            o.put("plan_id", it.optInt("id"));
            o.put("part_no", Api.s(it, "part_no"));
            o.put("part_name", Api.s(it, "part_name"));
            o.put("qty_total", Api.n(it, "qty_total"));
            o.put("done_good", Api.n(it, "done_good"));
            o.put("left", Api.n(it, "left"));
            o.put("item_id", it.optInt("item_id"));
            o.put("customer", Api.s(it, "customer"));
            o.put("model", Api.s(it, "model"));
        } catch (Exception ignore) {
        }
        return o;
    }

    void pick(JSONObject o) {
        picked = o;
        drawPicked();
        drawPlans();
        refreshLeft();
        if (goodE != null) {
            goodE.requestFocus();
            goodE.selectAll();
        }
    }

    void drawPicked() {
        if (pickedBox == null) return;
        pickedBox.removeAllViews();
        if (picked == null) {
            LinearLayout c = Ui.card(this);
            c.addView(Ui.text(this, "① 무엇을 만들었나요?", 16, Ui.INK, true));
            c.addView(Ui.mute(this, "아래 이번 주 계획에서 누르거나, 라벨 QR 을 찍거나, 품번을 찾으세요."));
            pickedBox.addView(c, Ui.fillW());
            return;
        }
        LinearLayout c = Ui.card(this);
        c.setBackground(Ui.box(Ui.ACC_BG, 12, Ui.ACC, this));
        LinearLayout h = Ui.hbox(this);
        int item = picked.optInt("item_id");
        if (item > 0) {
            ImageView iv = new ImageView(this);
            iv.setScaleType(ImageView.ScaleType.CENTER_CROP);
            iv.setBackground(Ui.box(Ui.BG, 8, 0, this));
            Rows.img(iv, "/api/items/img/" + item, Ui.dp(this, 120));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(Ui.dp(this, 64), Ui.dp(this, 64));
            lp.rightMargin = Ui.dp(this, 10);
            h.addView(iv, lp);
        }
        LinearLayout t = Ui.vbox(this);
        t.addView(Ui.text(this, Api.s(picked, "part_no"), 18, Ui.INK, true));
        t.addView(Ui.text(this, Api.s(picked, "part_name"), 14, Ui.TEXT, false));
        String sub = picked.optInt("plan_id") > 0
                ? "계획 " + Ui.num(Api.n(picked, "qty_total")) + " · 만듦 " + Ui.num(Api.n(picked, "done_good")) + " · 남음 " + Ui.num(Api.n(picked, "left"))
                : "⚠ 이번 주 계획에 없는 품번 — 계획과 안 묶고 넣습니다";
        t.addView(Ui.text(this, sub, 13, picked.optInt("plan_id") > 0 ? Ui.ACC : Ui.ORANGE, true));
        h.addView(t, Ui.weight(1));
        TextView x = Ui.button(this, "바꾸기", false, v -> {
            picked = null;
            drawPicked();
            drawPlans();
            refreshLeft();
        });
        h.addView(x);
        c.addView(h, Ui.fillW());
        pickedBox.addView(c, Ui.fillW());
    }

    void drawPlans() {
        if (planBox == null) return;
        planBox.removeAllViews();
        JSONArray a = Api.arr(init, "items");
        JSONObject w = init.optJSONObject("week");
        LinearLayout head = Ui.hbox(this);
        head.addView(Ui.text(this, "📅 이번 주 계획" + (w == null ? "" : " (" + Api.s(w, "week_key") + ")"), 15, Ui.INK, true), Ui.weight(1));
        planBox.addView(head, Ui.fillW());
        if (a.length() == 0) {
            planBox.addView(Ui.mute(this, "주간 생산계획이 없습니다 — 품번을 찾아 넣을 수 있습니다."));
            return;
        }
        EditText f = Ui.input(this, "계획 안에서 찾기");
        f.setText(filter);
        f.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int x, int y, int z) {}

            public void onTextChanged(CharSequence s, int x, int y, int z) {}

            public void afterTextChanged(Editable s) {
                filter = s.toString().trim();
                fillPlans(planList, a);
            }
        });
        Ui.add(planBox, f, 6);
        planList = Ui.vbox(this);
        Ui.add(planBox, planList, 6);
        fillPlans(planList, a);
    }

    LinearLayout planList;

    void fillPlans(LinearLayout box, JSONArray a) {
        box.removeAllViews();
        String q = filter.toLowerCase(Locale.ROOT);
        int shown = 0;
        //  남은 것 먼저 — 다 만든 줄은 아래로
        List<JSONObject> l = new ArrayList<>(), doneL = new ArrayList<>();
        for (int i = 0; i < a.length(); i++) {
            JSONObject it = a.optJSONObject(i);
            if (!q.isEmpty() && !(Api.s(it, "part_no") + " " + Api.s(it, "part_name") + " " + Api.s(it, "customer") + " " + Api.s(it, "model")).toLowerCase(Locale.ROOT).contains(q)) continue;
            if (Api.n(it, "left") <= 0 && Api.n(it, "qty_total") > 0) doneL.add(it);
            else l.add(it);
        }
        l.addAll(doneL);
        for (JSONObject it : l) {
            if (shown++ >= 80) {
                box.addView(Ui.mute(this, "… 더 있습니다 — 위 칸에서 찾아 주세요."));
                break;
            }
            box.addView(planRow(it), Ui.margins(this, 0, 0, 0, 6));
        }
        if (l.isEmpty()) box.addView(Ui.mute(this, "맞는 계획 줄이 없습니다."));
    }

    View planRow(JSONObject it) {
        boolean sel = picked != null && picked.optInt("plan_id") == it.optInt("id");
        LinearLayout r = Ui.vbox(this);
        int p = Ui.dp(this, 10);
        r.setPadding(p, p, p, p);
        Ui.pressable(r, sel ? Ui.ACC_BG : Ui.CARD, 10, sel ? Ui.ACC : Ui.LINE);
        LinearLayout h = Ui.hbox(this);
        h.addView(Ui.one(this, Api.s(it, "part_no"), 15, Ui.INK, true), Ui.weight(1));
        if (it.optInt("urgent") > 0) h.addView(Ui.tag(this, "긴급", Ui.RED, Ui.RED_BG));
        String st = Api.s(it, "state");
        double left = Api.n(it, "left"), tot = Api.n(it, "qty_total"), done = Api.n(it, "done_good");
        if (tot > 0 && left <= 0) h.addView(Ui.tag(this, "완료", Ui.GREEN, Ui.GREEN_BG), Ui.margins(this, 6, 0, 0, 0));
        else if ("doing".equals(st)) h.addView(Ui.tag(this, "생산중", Ui.ACC, Ui.ACC_BG), Ui.margins(this, 6, 0, 0, 0));
        else if ("hold".equals(st)) h.addView(Ui.tag(this, "보류", Ui.ORANGE, Ui.ORANGE_BG), Ui.margins(this, 6, 0, 0, 0));
        r.addView(h, Ui.fillW());
        String sub = Api.s(it, "part_name");
        String cm = (Api.s(it, "customer") + " " + Api.s(it, "model")).trim();
        if (!cm.isEmpty()) sub += " · " + cm;
        r.addView(Ui.one(this, sub, 13, Ui.MUTE, false));
        //  진척 막대
        LinearLayout bar = Ui.hbox(this);
        bar.setBackground(Ui.box(Ui.BG, 4, 0, this));
        View fill = new View(this);
        fill.setBackground(Ui.box(left <= 0 && tot > 0 ? Ui.GREEN : Ui.ACC, 4, 0, this));
        float ratio = tot > 0 ? (float) Math.min(1, done / tot) : 0;
        bar.addView(fill, new LinearLayout.LayoutParams(0, Ui.dp(this, 6), ratio));
        bar.addView(new View(this), new LinearLayout.LayoutParams(0, Ui.dp(this, 6), 1 - ratio));
        Ui.add(r, bar, 6);
        r.addView(Ui.one(this, "계획 " + Ui.num(tot) + " · 만듦 " + Ui.num(done) + " · 남음 " + Ui.num(left), 12.5f, Ui.TEXT, false));
        r.setOnClickListener(v -> pick(fromPlan(it)));
        return r;
    }

    /** 찍거나 친 것 → 계획 줄에서 먼저, 없으면 품목에서 */
    void onCode(String code) {
        String pn = partOf(code);
        if (tab != 0) showTab(0);
        JSONArray a = Api.arr(init, "items");
        List<JSONObject> hit = new ArrayList<>();
        for (int i = 0; i < a.length(); i++) {
            JSONObject it = a.optJSONObject(i);
            if (Api.s(it, "part_no").equalsIgnoreCase(pn)) hit.add(it);
        }
        if (hit.size() == 1) {
            feedback(true);
            pick(fromPlan(hit.get(0)));
            return;
        }
        if (hit.size() > 1) {
            feedback(true);
            String[] names = new String[hit.size()];
            for (int i = 0; i < hit.size(); i++) {
                JSONObject it = hit.get(i);
                names[i] = Api.s(it, "part_no") + " · 남음 " + Ui.num(Api.n(it, "left")) + " / " + Ui.num(Api.n(it, "qty_total"))
                        + (Api.s(it, "customer").isEmpty() ? "" : " · " + Api.s(it, "customer"));
            }
            new AlertDialog.Builder(this).setTitle("어느 계획 줄인가요?")
                    .setItems(names, (d, w) -> pick(fromPlan(hit.get(w)))).show();
            return;
        }
        run(() -> Api.get("/api/items?q=" + Api.enc(pn) + "&page=1&size=30"), j -> {
            JSONArray r = Api.arr(j, "rows");
            if (r.length() == 0) {
                feedback(false);
                alert("찾지 못했습니다", "「" + pn + "」 — 이번 주 계획에도, 품목에도 없습니다.");
                return;
            }
            JSONObject exact = null;
            for (int i = 0; i < r.length(); i++) if (Api.s(r.optJSONObject(i), "part_no").equalsIgnoreCase(pn)) exact = r.optJSONObject(i);
            if (exact != null || r.length() == 1) {
                feedback(true);
                pick(fromItem(exact != null ? exact : r.optJSONObject(0)));
                return;
            }
            String[] names = new String[r.length()];
            for (int i = 0; i < r.length(); i++) names[i] = Api.s(r.optJSONObject(i), "part_no") + " · " + Api.s(r.optJSONObject(i), "part_name");
            new AlertDialog.Builder(this).setTitle("「" + pn + "」 찾은 품번 " + r.length() + "개")
                    .setItems(names, (d, w) -> pick(fromItem(r.optJSONObject(w)))).show();
        });
    }

    JSONObject fromItem(JSONObject it) {
        JSONObject o = new JSONObject();
        try {
            o.put("plan_id", 0);
            o.put("part_no", Api.s(it, "part_no"));
            o.put("part_name", Api.s(it, "part_name"));
            o.put("item_id", it.optInt("id"));
        } catch (Exception ignore) {
        }
        return o;
    }

    // ── 입력 칸 ──
    void buildForm(LinearLayout f) {
        f.addView(Ui.text(this, "② 공정", 15, Ui.INK, true));
        procRow = new LinearLayout(this);
        Ui.add(f, Ui.chipRow(this, procRow), 6);
        fillChoices(procRow, Api.arr(init, "processes"), process, v -> {
            process = v;
            sp.edit().putString("process", v).apply();
        }, "＋ 공정", this::addProcess, false);

        Ui.add(f, Ui.text(this, "설비 · 호기", 15, Ui.INK, true), 14);
        machRow = new LinearLayout(this);
        Ui.add(f, Ui.chipRow(this, machRow), 6);
        fillChoices(machRow, machines(), machine, v -> {
            machine = v;
            sp.edit().putString("machine", v).apply();
        }, "＋ 설비", this::addMachine, true);

        Ui.add(f, Ui.text(this, "작업자 (함께 했으면 여럿)", 15, Ui.INK, true), 14);
        workerRow = new LinearLayout(this);
        Ui.add(f, Ui.chipRow(this, workerRow), 6);
        drawWorkers();

        Ui.add(f, Ui.text(this, "③ 양품 수량", 15, Ui.INK, true), 16);
        goodE = Ui.number(this, "0", false);
        goodE.setTextSize(28);
        goodE.setGravity(Gravity.CENTER);
        Ui.add(f, qtyRow(goodE, true), 6);
        leftV = Ui.text(this, "", 13, Ui.ACC, true);
        leftV.setOnClickListener(v -> {
            if (picked != null && Api.n(picked, "left") > 0) goodE.setText(String.valueOf((long) Api.n(picked, "left")));
        });
        Ui.add(f, leftV, 4);
        refreshLeft();

        Ui.add(f, Ui.text(this, "불량 수량", 15, Ui.INK, true), 14);
        badE = Ui.number(this, "0", false);
        badE.setGravity(Gravity.CENTER);
        badE.setTextSize(20);
        Ui.add(f, qtyRow(badE, false), 6);
        badBox = Ui.vbox(this);
        badBox.addView(Ui.text(this, "불량 까닭 (꼭 골라 주세요)", 13.5f, Ui.RED, true));
        badRow = new LinearLayout(this);
        Ui.add(badBox, Ui.chipRow(this, badRow), 6);
        fillChoices(badRow, Api.arr(init, "bads"), badReason, v -> badReason = v, null, null, false);
        Ui.add(f, badBox, 8);
        badBox.setVisibility(View.GONE);
        badE.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int x, int y, int z) {}

            public void onTextChanged(CharSequence s, int x, int y, int z) {}

            public void afterTextChanged(Editable s) {
                badBox.setVisibility(InActivity.num(badE) > 0 ? View.VISIBLE : View.GONE);
            }
        });

        LinearLayout two = Ui.hbox(this);
        minE = Ui.number(this, "걸린 시간(분) — 넣으면 좋아요", false);
        two.addView(minE, Ui.weight(1));
        Ui.add(f, two, 14);
        noteE = Ui.input(this, "메모 (없어도 됨)");
        Ui.add(f, noteE, 8);

        TextView save = Ui.button(this, "💾 실적 넣기", true, v -> save());
        save.setTextSize(18);
        save.setMinHeight(Ui.dp(this, 56));
        Ui.add(f, save, 16);
        if (!isToday()) Ui.add(f, Ui.text(this, "⚠ 오늘이 아닌 " + ymd() + " 날짜로 들어갑니다", 13, Ui.ORANGE, true), 6);
    }

    JSONArray machines() {
        JSONArray a = Api.arr(init, "machines");
        JSONArray out = new JSONArray();
        for (int i = 0; i < a.length(); i++) {
            Object o = a.opt(i);
            String s = o instanceof JSONObject ? (Api.s((JSONObject) o, "name").isEmpty() ? Api.s((JSONObject) o, "machine") : Api.s((JSONObject) o, "name")) : String.valueOf(o);
            if (!s.isEmpty()) out.put(s);
        }
        return out;
    }

    /** 고르는 칩 줄 — 하나만 켜짐. canNone 이면 켜진 것을 다시 눌러 끈다(설비처럼 없어도 되는 것) */
    void fillChoices(LinearLayout row, JSONArray list, String cur, Done<String> on, String addLabel, Runnable add, boolean canNone) {
        row.removeAllViews();
        final String[] now = {cur == null ? "" : cur};
        final List<TextView> chips = new ArrayList<>();
        for (int i = 0; i < list.length(); i++) {
            String v = list.optString(i);
            TextView c = Ui.chip(this, v, v.equals(now[0]));
            chips.add(c);
            c.setOnClickListener(x -> {
                boolean off = canNone && v.equals(now[0]);
                now[0] = off ? "" : v;
                for (int k = 0; k < chips.size(); k++) Ui.chipOn(chips.get(k), list.optString(k).equals(now[0]));
                on.ok(now[0]);
            });
            Ui.addChip(row, c);
        }
        if (addLabel != null) {
            TextView a = Ui.chip(this, addLabel, false);
            a.setTextColor(Ui.ACC);
            a.setOnClickListener(x -> add.run());
            Ui.addChip(row, a);
        }
    }

    void addProcess() {
        ask("공정 더하기", "예: 2차 프레스", name -> run(() -> Api.post("/api/prodwork/process", new JSONObject().put("name", name)), j -> {
            process = Api.s(j, "name");
            sp.edit().putString("process", process).apply();
            try {
                init.put("processes", Api.arr(j, "list"));
            } catch (Exception ignore) {
            }
            fillChoices(procRow, Api.arr(init, "processes"), process, v -> {
                process = v;
                sp.edit().putString("process", v).apply();
            }, "＋ 공정", this::addProcess, false);
            toast("「" + process + "」 공정을 더했습니다");
        }));
    }

    void addMachine() {
        ask("설비 더하기", "예: 300T-2호", name -> run(() -> Api.post("/api/prodwork/machine", new JSONObject().put("name", name)), j -> {
            machine = Api.s(j, "name");
            sp.edit().putString("machine", machine).apply();
            try {
                init.put("machines", Api.arr(j, "list"));
            } catch (Exception ignore) {
            }
            fillChoices(machRow, machines(), machine, v -> {
                machine = v;
                sp.edit().putString("machine", v).apply();
            }, "＋ 설비", this::addMachine, true);
            toast("「" + machine + "」 설비를 더했습니다");
        }));
    }

    void ask(String title, String hint, Done<String> ok) {
        EditText e = Ui.input(this, hint);
        FrameLayout w = new FrameLayout(this);
        int p = Ui.dp(this, 20);
        w.setPadding(p, Ui.dp(this, 8), p, 0);
        w.addView(e);
        new AlertDialog.Builder(this).setTitle(title).setView(w)
                .setPositiveButton("더하기", (d, x) -> {
                    String s = e.getText().toString().trim();
                    if (!s.isEmpty()) ok.ok(s);
                })
                .setNegativeButton("취소", null).show();
    }

    void drawWorkers() {
        workerRow.removeAllViews();
        for (String w : new ArrayList<>(workers)) {
            TextView c = Ui.chip(this, w + "  ✕", true);
            c.setOnClickListener(v -> {
                if (workers.size() <= 1) {
                    toast("작업자는 한 사람 이상이어야 합니다");
                    return;
                }
                workers.remove(w);
                drawWorkers();
            });
            Ui.addChip(workerRow, c);
        }
        TextView a = Ui.chip(this, "＋ 사람", false);
        a.setTextColor(Ui.ACC);
        a.setOnClickListener(v -> ask("함께 한 사람", "이름", n -> {
            for (String x : n.split("[,/·;]+")) {
                String t = x.trim();
                if (!t.isEmpty() && !workers.contains(t)) workers.add(t);
            }
            drawWorkers();
        }));
        Ui.addChip(workerRow, a);
    }

    View qtyRow(EditText e, boolean big) {
        LinearLayout r = Ui.hbox(this);
        int[] steps = big ? new int[]{-10, -1, 1, 10} : new int[]{-1, 1};
        int h = Ui.dp(this, big ? 58 : 48);
        for (int i = 0; i < steps.length; i++) {
            int s = steps[i];
            if (i == steps.length / 2) r.addView(e, new LinearLayout.LayoutParams(0, h, 1.6f));
            TextView b = Ui.button(this, (s > 0 ? "+" : "−") + Math.abs(s), false, v -> {
                long n = Math.max(0, (long) InActivity.num(e) + s);
                e.setText(String.valueOf(n));
            });
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, h, 1);
            lp.leftMargin = i == 0 ? 0 : Ui.dp(this, 6);
            if (i == steps.length / 2) lp.leftMargin = Ui.dp(this, 6);
            r.addView(b, lp);
        }
        return r;
    }

    void refreshLeft() {
        if (leftV == null) return;
        if (picked != null && picked.optInt("plan_id") > 0 && Api.n(picked, "left") > 0) {
            leftV.setText("남은 " + Ui.num(Api.n(picked, "left")) + "개 — 누르면 그대로 채웁니다");
            leftV.setVisibility(View.VISIBLE);
        } else {
            leftV.setVisibility(View.GONE);
        }
    }

    void save() {
        if (picked == null) {
            feedback(false);
            alert("품번을 골라 주세요", "이번 주 계획에서 누르거나 라벨 QR 을 찍어 주세요.");
            return;
        }
        long good = (long) InActivity.num(goodE), bad = (long) InActivity.num(badE);
        if (good <= 0 && bad <= 0) {
            feedback(false);
            alert("수량을 넣어 주세요", "양품이나 불량 수량을 넣어 주세요.");
            return;
        }
        if (bad > 0 && badReason.isEmpty()) {
            feedback(false);
            alert("불량 까닭을 골라 주세요", "불량이 있으면 까닭을 골라야 넣을 수 있습니다.");
            return;
        }
        if (process.isEmpty()) {
            feedback(false);
            alert("공정을 골라 주세요", "어느 공정에서 만들었는지 골라 주세요.");
            return;
        }
        if (picked.optInt("plan_id") > 0 && Api.n(picked, "left") > 0 && good > Api.n(picked, "left") * 1.5 + 10) {
            confirm("수량을 확인해 주세요", "남은 수량은 " + Ui.num(Api.n(picked, "left")) + "개인데 " + Ui.num(good) + "개를 넣습니다.\n맞습니까?", "맞습니다", () -> send(good, bad));
            return;
        }
        send(good, bad);
    }

    void send(long good, long bad) {
        JSONObject b = new JSONObject();
        try {
            b.put("work_date", ymd());
            b.put("plan_id", picked.optInt("plan_id"));
            b.put("part_no", Api.s(picked, "part_no"));
            b.put("part_name", Api.s(picked, "part_name"));
            b.put("process", process);
            b.put("machine", machine);
            JSONArray ws = new JSONArray();
            for (String w : workers) ws.put(w);
            b.put("workers", ws);
            b.put("good_qty", good);
            b.put("bad_qty", bad);
            b.put("bad_reason", bad > 0 ? badReason : "");
            b.put("minutes", (long) InActivity.num(minE));
            b.put("note", noteE.getText().toString().trim());
        } catch (Exception ignore) {
        }
        run(() -> Api.post("/api/prodwork", b), j -> {
            feedback(true);
            String moved = Api.s(j, "moved");
            String msg = Api.s(picked, "part_no") + " · 양품 " + Ui.num(good) + (bad > 0 ? " · 불량 " + Ui.num(bad) : "") + " 넣었습니다";
            if ("done".equals(moved)) msg += "\n✅ 계획 줄이 「완료」로 넘어갔습니다";
            else if ("doing".equals(moved)) msg += "\n▶ 계획 줄이 「생산중」으로 넘어갔습니다";
            toast(msg);
            badReason = "";
            load();
        }, e -> {
            feedback(false);
            if (keepOffline(e, "/api/prodwork", b, Api.s(picked, "part_no") + " 실적 양품 " + Ui.num(good) + (bad > 0 ? " · 불량 " + Ui.num(bad) : ""))) {
                badReason = "";
                return true;
            }
            return false;
        });
    }

    // ══════════════ 📋 오늘 실적 ══════════════
    View drawToday() {
        ScrollView sv = new ScrollView(this);
        LinearLayout pg = Ui.vbox(this);
        int p = Ui.dp(this, 12);
        pg.setPadding(p, Ui.dp(this, 4), p, Ui.dp(this, 40));
        sv.addView(pg);
        JSONObject sum = init.optJSONObject("sum");
        JSONArray a = Api.arr(init, "today");
        double g = Api.n(sum, "good"), bd = Api.n(sum, "bad");
        pg.addView(Ui.statRow(this,
                Ui.stat(this, "기록", Ui.num(a.length()) + "줄", Ui.INK),
                Ui.stat(this, "양품", Ui.num(g), Ui.GREEN),
                Ui.stat(this, "불량", Ui.num(bd) + (g + bd > 0 ? " (" + Math.round(bd * 1000 / (g + bd)) / 10.0 + "%)" : ""), bd > 0 ? Ui.RED : Ui.MUTE)), Ui.fillW());
        if (a.length() == 0) {
            Ui.add(pg, Ui.empty(this, "✍", ymd() + " 에 넣은 실적이 없습니다", "「넣기」에서 넣어 주세요"), 20);
            return sv;
        }
        boolean admin = Session.admin();
        if (admin) Ui.add(pg, Ui.mute(this, "잘못 넣은 줄은 길게 눌러 지웁니다(관리자)."), 8);
        for (int i = 0; i < a.length(); i++) Ui.add(pg, resultRow(a.optJSONObject(i), admin), 8);
        return sv;
    }

    View resultRow(JSONObject r, boolean canDelete) {
        LinearLayout c = Ui.card(this);
        LinearLayout h = Ui.hbox(this);
        h.addView(Ui.one(this, Api.s(r, "part_no"), 15, Ui.INK, true), Ui.weight(1));
        h.addView(Ui.one(this, "양품 " + Ui.num(Api.n(r, "good_qty")), 15, Ui.GREEN, true));
        if (Api.n(r, "bad_qty") > 0) h.addView(Ui.one(this, "  불량 " + Ui.num(Api.n(r, "bad_qty")), 15, Ui.RED, true));
        c.addView(h, Ui.fillW());
        c.addView(Ui.one(this, Api.s(r, "part_name"), 13, Ui.TEXT, false));
        StringBuilder sb = new StringBuilder();
        for (String k : new String[]{"process", "machine", "worker"}) {
            String v = Api.s(r, k);
            if (!v.isEmpty()) sb.append(sb.length() > 0 ? " · " : "").append(v);
        }
        if (Api.n(r, "minutes") > 0) sb.append(" · ").append(Ui.num(Api.n(r, "minutes"))).append("분");
        if (!Api.s(r, "bad_reason").isEmpty()) sb.append(" · 불량: ").append(Api.s(r, "bad_reason"));
        String at = Api.s(r, "created_at");
        if (at.length() >= 16) sb.append(" · ").append(at.substring(11, 16));
        c.addView(Ui.text(this, sb.toString(), 12.5f, Ui.MUTE, false));
        if (!Api.s(r, "note").isEmpty()) c.addView(Ui.text(this, "📝 " + Api.s(r, "note"), 12.5f, Ui.TEXT, false));
        if (canDelete) {
            c.setOnLongClickListener(v -> {
                confirm("실적 지우기", Api.s(r, "part_no") + " · 양품 " + Ui.num(Api.n(r, "good_qty")) + "\n이 줄을 지울까요? 계획 줄의 진척도 다시 셉니다.", "지우기",
                        () -> run(() -> Api.post("/api/prodwork/" + r.optInt("id") + "/delete", new JSONObject()), j -> {
                            toast("지웠습니다");
                            load();
                        }));
                return true;
            });
        }
        return c;
    }

    // ══════════════ 📈 기록 ══════════════
    int days = 7;
    String histQ = "";

    View drawHistory() {
        ScrollView sv = new ScrollView(this);
        LinearLayout pg = Ui.vbox(this);
        int p = Ui.dp(this, 12);
        pg.setPadding(p, Ui.dp(this, 4), p, Ui.dp(this, 40));
        sv.addView(pg);
        LinearLayout rng = new LinearLayout(this);
        int[] SPAN = {1, 7, 30, 90};
        String[] L = {"이날", "7일", "30일", "90일"};
        for (int i = 0; i < SPAN.length; i++) {
            int d = SPAN[i];
            TextView c = Ui.chip(this, L[i], d == days);
            c.setOnClickListener(v -> {
                days = d;
                draw();
            });
            Ui.addChip(rng, c);
        }
        pg.addView(Ui.chipRow(this, rng));
        EditText q = Ui.input(this, "품번 · 품명 · 작업자로 찾기");
        q.setText(histQ);
        q.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH);
        q.setOnEditorActionListener((v, id, ev) -> {
            histQ = q.getText().toString().trim();
            Ui.hideKeyboard(this);
            draw();
            return true;
        });
        Ui.add(pg, q, 8);
        LinearLayout out = Ui.vbox(this);
        Ui.add(pg, out, 10);
        Calendar f = (Calendar) day.clone();
        f.add(Calendar.DATE, -(days - 1));
        String from = YMD.format(f.getTime()), to = ymd();
        run(() -> Api.get("/api/prodwork/list?from=" + from + "&to=" + to + (histQ.isEmpty() ? "" : "&q=" + Api.enc(histQ))), j -> {
            out.removeAllViews();
            out.addView(Ui.mute(this, from + " ~ " + to));
            double rate = Api.n(j, "bad_rate");
            Ui.add(out, Ui.statRow(this,
                    Ui.stat(this, "기록", Ui.num(j.optInt("count")) + "줄", Ui.INK),
                    Ui.stat(this, "양품", Ui.num(Api.n(j, "good")), Ui.GREEN),
                    Ui.stat(this, "불량률", rate + "%", rate >= 3 ? Ui.RED : (rate > 0 ? Ui.ORANGE : Ui.MUTE))), 6);
            JSONArray bp = Api.arr(j, "byProc");
            if (bp.length() > 0) {
                LinearLayout c = Ui.card(this);
                c.addView(Ui.text(this, "공정별", 15, Ui.INK, true));
                for (int i = 0; i < bp.length(); i++) {
                    JSONObject o = bp.optJSONObject(i);
                    String name = Api.s(o, "p").isEmpty() ? "(공정 없음)" : Api.s(o, "p");
                    c.addView(Ui.kv(this, name, "양품 " + Ui.num(Api.n(o, "g")) + (Api.n(o, "b") > 0 ? " · 불량 " + Ui.num(Api.n(o, "b")) : "")));
                }
                Ui.add(out, c, 10);
            }
            JSONArray bd = Api.arr(j, "bad");
            if (bd.length() > 0) {
                LinearLayout c = Ui.card(this);
                c.addView(Ui.text(this, "불량 까닭", 15, Ui.RED, true));
                for (int i = 0; i < bd.length(); i++) {
                    JSONObject o = bd.optJSONObject(i);
                    c.addView(Ui.kv(this, Api.s(o, "r"), Ui.num(Api.n(o, "n")) + "개"));
                }
                Ui.add(out, c, 10);
            }
            JSONArray rows = Api.arr(j, "rows");
            String lastDay = "";
            for (int i = 0; i < rows.length() && i < 200; i++) {
                JSONObject r = rows.optJSONObject(i);
                String d = Api.s(r, "work_date");
                if (!d.equals(lastDay)) {
                    Ui.add(out, Ui.text(this, d, 14, Ui.ACC, true), 14);
                    lastDay = d;
                }
                Ui.add(out, resultRow(r, false), 6);
            }
            if (rows.length() == 0) Ui.add(out, Ui.empty(this, "📈", "이 기간에 넣은 실적이 없습니다", null), 16);
        });
        return sv;
    }
}
