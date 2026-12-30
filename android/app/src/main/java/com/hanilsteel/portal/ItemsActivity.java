package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   🔎 품번 검색 — 품목 마스터에서 품번·품명·구품번·규격으로 찾는다(라벨을 찍어도 된다)
// ════════════════════════════════════════════════════════════════════
//   ⭐ 목록에 품목 사진 · 고객사 · 차종. 누르면 사진 크게 · 규격 · 재질 · 위치 · 지금 재고 · 도면.
//   ⭐ 라벨 일련번호(L00014)를 찍으면 그 라벨이 언제 찍히고 어디로 출하됐는지도(포털 QR 찾기).

import android.graphics.Color;
import android.os.Bundle;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

public class ItemsActivity extends BaseActivity {

    String q = "";
    int page = 1, pages = 1;
    Rows rows;
    Split split;
    FrameLayout holder;
    View listView;
    boolean autoOpen;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        setTitles("품번 검색", "품번 · 품명 · 구품번 · 규격");
        LinearLayout col = Ui.vbox(this);
        LinearLayout top = Ui.vbox(this);
        int p = Ui.dp(this, 10);
        top.setPadding(p, p, p, Ui.dp(this, 4));
        top.addView(scanBar("품번 · 품명으로 찾기 (라벨을 찍어도 됩니다)", this::onCode), Ui.fillW());
        col.addView(top);
        rows = new Rows(new Rows.Binder() {
            public View make(android.content.Context c) {
                return row();
            }

            public void bind(View v, JSONObject o, int pos) {
                bindRow(v, o, pos);
            }
        });
        rows.click = (o, pos) -> showItem(o);
        holder = new FrameLayout(this);
        listView = Rows.list(this, rows);
        holder.addView(listView);
        col.addView(holder, new LinearLayout.LayoutParams(-1, 0, 1f));
        split = new Split(col);
        setBody(split.box);
        String start = getIntent().getStringExtra("q");
        if (start != null) {
            q = start;
            autoOpen = true;
        }
        reload();
    }

    @Override
    boolean onBack() {
        return split.back();
    }

    void onCode(String code) {
        String c = code.trim();
        if (c.matches("^L\\d{5}$") || c.startsWith("HANIL-PL|")) {
            serial(c);
            return;
        }
        q = partOf(c);
        autoOpen = !q.equals(c) || c.startsWith("HANIL");
        reload();
    }

    void reload() {
        page = 1;
        split.clear();
        load(false);
    }

    void load(boolean more) {
        String path = "/api/items?page=" + page + "&size=50" + (q.isEmpty() ? "" : "&q=" + Api.enc(q));
        run(() -> Api.get(path), j -> {
            if (listView.getParent() == null) {
                holder.removeAllViews();
                holder.addView(listView);
            }
            pages = Math.max(1, j.optInt("pages", 1));
            JSONArray a = Api.arr(j, "rows");
            List<JSONObject> l = new ArrayList<>();
            for (int i = 0; i < a.length(); i++) l.add(a.optJSONObject(i));
            if (more) rows.append(l);
            else rows.set(l);
            rows.more = page < pages && !l.isEmpty() ? () -> {
                page++;
                load(true);
            } : null;
            if (!more) {
                setTitles("품번 검색", (q.isEmpty() ? "전체 " : "「" + q + "」 ") + Ui.num(j.optInt("total")) + "건");
                if (l.isEmpty()) {
                    holder.removeAllViews();
                    holder.addView(Ui.empty(this, "🔎", "찾는 품번이 없습니다", "일부만 넣어도 찾습니다 (예: 40247)"));
                } else if (autoOpen) {
                    //  라벨을 찍었으면 딱 맞는 품번을 바로 연다
                    for (int i = 0; i < l.size(); i++) {
                        if (Api.s(l.get(i), "part_no").equalsIgnoreCase(q) || l.size() == 1) {
                            rows.selected = i;
                            rows.notifyItemChanged(i);
                            showItem(l.get(i));
                            break;
                        }
                    }
                }
                autoOpen = false;
            }
        });
    }

    View row() {
        LinearLayout r = Ui.hbox(this);
        int p = Ui.dp(this, 10);
        r.setPadding(p, p, p, p);
        ImageView iv = new ImageView(this);
        iv.setId(9);
        iv.setScaleType(ImageView.ScaleType.CENTER_CROP);
        iv.setBackground(Ui.box(Ui.BG, 8, 0, this));
        iv.setClipToOutline(true);
        r.addView(iv, new LinearLayout.LayoutParams(Ui.dp(this, 56), Ui.dp(this, 56)));
        LinearLayout tx = Ui.vbox(this);
        tx.setPadding(Ui.dp(this, 12), 0, 0, 0);
        TextView a = Ui.one(this, "", 15.5f, Ui.TEXT, true);
        a.setId(1);
        tx.addView(a);
        TextView b = Ui.one(this, "", 14, Ui.TEXT, false);
        b.setId(2);
        tx.addView(b);
        TextView c = Ui.one(this, "", 12.5f, Ui.MUTE, false);
        c.setId(3);
        tx.addView(c);
        r.addView(tx, Ui.weight(1));
        return r;
    }

    void bindRow(View v, JSONObject o, int pos) {
        Rows.rowBg(v, pos == rows.selected);
        ((TextView) v.findViewById(1)).setText(Api.s(o, "part_no") + (o.optInt("active", 1) == 0 ? "  (안 씀)" : ""));
        ((TextView) v.findViewById(2)).setText(Api.s(o, "part_name"));
        ((TextView) v.findViewById(3)).setText(join(" · ", Api.s(o, "customer"), Api.s(o, "model"), Api.s(o, "kind"), Api.s(o, "spec")));
        ImageView iv = v.findViewById(9);
        Rows.img(iv, Api.s(o, "img").isEmpty() ? null : "/api/items/img/" + o.optInt("id"), Ui.dp(this, 56));
    }

    static String join(String sep, String... s) {
        StringBuilder sb = new StringBuilder();
        for (String x : s) {
            if (x == null || x.isEmpty()) continue;
            if (sb.length() > 0) sb.append(sep);
            sb.append(x);
        }
        return sb.toString();
    }

    // ── 자세히 ───────────────────────────────────────────────
    void showItem(JSONObject o) {
        split.show(detail(this, o));
        if (!split.wide) setTitles(Api.s(o, "part_no"), Api.s(o, "part_name"));
    }

    static View detail(BaseActivity a, JSONObject o) {
        ScrollView sv = new ScrollView(a);
        LinearLayout col = Ui.vbox(a);
        int p = Ui.dp(a, 12);
        col.setPadding(p, p, p, Ui.dp(a, 28));
        sv.addView(col);
        String pn = Api.s(o, "part_no");

        LinearLayout c = Ui.card(a);
        if (!Api.s(o, "img").isEmpty()) {
            ImageView iv = new ImageView(a);
            iv.setScaleType(ImageView.ScaleType.FIT_CENTER);
            iv.setBackgroundColor(Color.WHITE);
            Rows.img(iv, "/api/items/img/" + o.optInt("id"), 1000);
            //  🔍 2026-12-26 사용자 「품목 조회에서 이미지 확대 가능하게」 — 누르면 크게(두 손가락으로 벌려 확대)
            iv.setOnClickListener(v -> FileViewActivity.open(a, "/api/items/img/" + o.optInt("id"), (pn.isEmpty() ? "item" : pn) + ".jpg"));
            iv.setContentDescription("사진 — 누르면 크게");
            c.addView(iv, new LinearLayout.LayoutParams(-1, Ui.dp(a, 220)));
            TextView hint = Ui.one(a, "사진을 누르면 크게 볼 수 있습니다", 12, Ui.MUTE, false);
            hint.setGravity(android.view.Gravity.CENTER);
            hint.setPadding(0, Ui.dp(a, 4), 0, Ui.dp(a, 6));
            c.addView(hint, Ui.fillW());
        }
        TextView t = Ui.text(a, pn, 20, Ui.TEXT, true);
        t.setTextIsSelectable(true);
        c.addView(t);
        c.addView(Ui.text(a, Api.s(o, "part_name"), 15.5f, Ui.TEXT, false));
        String[][] f = {{"customer", "고객사"}, {"model", "차종"}, {"kind", "구분"}, {"spec", "규격"}, {"material", "재질"},
                {"thk", "두께"}, {"w", "가로"}, {"h", "세로"}, {"us", "U/S"}, {"process", "공정"}, {"old_no", "구품번"},
                {"loc", "보관 위치"}, {"vendor", "업체"}, {"note", "비고"}};
        LinearLayout kv = Ui.vbox(a);
        for (String[] k : f) if (!Api.s(o, k[0]).isEmpty()) kv.addView(Ui.kv(a, k[1], Api.s(o, k[0])));
        Ui.add(c, kv, 8);
        col.addView(c, Ui.fillW());

        if (Session.can("stock") || Session.admin()) Ui.add(col, stockCard(a, pn), 10);
        if (Session.can("drawing") || Session.admin()) Ui.add(col, DrawingActivity.partDrawings(a, pn), 10);
        return sv;
    }

    /** 이 품번의 지금 자재 재고(자재 재고현황 → 없으면 발주 쪽 재고) */
    static LinearLayout stockCard(BaseActivity a, String pn) {
        LinearLayout c = Ui.card(a);
        c.addView(Ui.title(a, "📦 자재 재고"));
        TextView wait = Ui.mute(a, "불러오는 중…");
        c.addView(wait);
        a.run(() -> {
            try {
                return Api.get("/api/matstock?q=" + Api.enc(pn));
            } catch (Api.Err e) {
                if (e.code != 403) throw e;
                return Api.get("/api/po/stock?q=" + Api.enc(pn));
            }
        }, j -> {
            c.removeView(wait);
            JSONArray rs = Api.arr(j, "rows");
            JSONObject hit = null;
            for (int i = 0; i < rs.length(); i++) {
                JSONObject r = rs.optJSONObject(i);
                if (r != null && pn.equalsIgnoreCase(Api.s(r, "part_no"))) hit = r;
            }
            if (hit == null) {
                c.addView(Ui.mute(a, "자재 재고에 없는 품번입니다(자재가 아니거나 입고·사용 기록이 없습니다)"));
                return;
            }
            double st = Api.n(hit, "stock");
            c.addView(Ui.statRow(a, Ui.stat(a, "지금 재고", Ui.num(st), st < 0 ? Ui.RED : Ui.TEXT),
                    Ui.stat(a, "입고 누계", Ui.num(Api.n(hit, "in_qty")), Ui.TEXT),
                    Ui.stat(a, "사용", Ui.num(Api.n(hit, "used")), Ui.TEXT)));
            if (Api.has(hit, "days_left")) {
                double d = Api.n(hit, "days_left");
                TextView t = Ui.text(a, "하루 평균 " + Ui.num(Api.n(hit, "per_day")) + " 사용 · 약 " + Ui.num(Math.floor(d)) + "일분 남음", 13.5f, d <= 7 ? Ui.RED : Ui.MUTE, d <= 7);
                t.setPadding(0, Ui.dp(a, 8), 0, 0);
                c.addView(t);
            }
        }, e -> {
            c.removeView(wait);
            c.addView(Ui.mute(a, e.code == 403 ? "자재 재고 권한이 없습니다" : e.getMessage()));
            return true;
        });
        return c;
    }

    // ── 라벨 일련번호 · 파레트 ─────────────────────────────────
    void serial(String code) {
        run(() -> Api.get("/api/qrfind?code=" + Api.enc(code)), j -> {
            ScrollView sv = new ScrollView(this);
            LinearLayout col = Ui.vbox(this);
            int p = Ui.dp(this, 12);
            col.setPadding(p, p, p, p);
            sv.addView(col);
            LinearLayout c = Ui.card(this);
            c.addView(Ui.title(this, Api.s(j, "title").isEmpty() ? code : Api.s(j, "title")));
            JSONArray fs = Api.arr(j, "fields");
            for (int i = 0; i < fs.length(); i++) {
                JSONArray kv = fs.optJSONArray(i);
                if (kv != null && kv.length() >= 2) c.addView(Ui.kv(this, kv.optString(0), kv.optString(1)));
            }
            JSONObject s = j.optJSONObject("serial");
            if (s != null) {
                c.addView(Ui.kv(this, "출하", s.optBoolean("shipped") ? "✅ " + Api.s(s, "shipped_at") + " · " + Api.s(s, "ship_slip_no") : "아직 안 나감"));
                String pn = Api.s(s, "part_no");
                if (!pn.isEmpty()) Ui.add(c, Ui.button(this, "품번 " + pn + " 보기", false, v -> {
                    q = pn;
                    autoOpen = true;
                    reload();
                }), 10);
            }
            col.addView(c, Ui.fillW());
            split.show(sv);
            feedback(true);
        });
    }
}
