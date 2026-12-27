package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   🏢 거래처 조회 (2026-12-27 사용자 「어플에 거래처 정보 조회 메뉴 추가」)
// ════════════════════════════════════════════════════════════════════
//   ⭐ 포털 거래처 명부 그대로 — 목록 /api/customers · 자세히 /api/customers/profile?name=
//      (둘 다 포털 「거래처 관리」 또는 「청구·거래」 권한이 있어야 열린다 — 앱이 권한을 따로 두지 않는다)
//   ⭐ 찾기: 상호 · 사업자번호 · 대표자 · 담당자 이름 · 전화 · 메모
//   ⭐ 자세히: 기본 정보 · 담당자(누르면 전화 · 문자 · 메일) · 세금계산서 거래 요약 · 입금 계좌 · 품목 단가 ·
//      최근 연락 기록 · 견적 · 들어오고 나갈 돈 · 주소(누르면 지도)
//   ⚠ 보기만 한다 — 고치기는 포털에서(명부를 두 곳에서 고치면 갈린다).
//   ⚠ 직원 · 개인으로 보이는 줄(포털이 person 으로 짚은 것)은 목록에서 뺀다 — 「모두 보기」로 볼 수 있다.

import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.Gravity;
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

public class VendorActivity extends BaseActivity {

    Rows rows;
    FrameLayout holder;
    View listView;
    Split split;
    EditText q;
    final List<JSONObject> all = new ArrayList<>();
    boolean showPerson;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        setTitles("거래처 조회", "");
        addAction("⟳", v -> load());
        LinearLayout col = Ui.vbox(this);
        LinearLayout top = Ui.vbox(this);
        int p = Ui.dp(this, 10);
        top.setPadding(p, p, p, Ui.dp(this, 4));
        q = Ui.input(this, "상호 · 사업자번호 · 대표자 · 담당자 · 전화");
        top.addView(q, Ui.fillW());
        col.addView(top);
        rows = new Rows(new Rows.Binder() {
            public View make(android.content.Context c) {
                return row();
            }

            public void bind(View v, JSONObject o, int pos) {
                bindRow(v, o, pos);
            }
        });
        rows.click = (o, pos) -> {
            rows.selected = pos;
            rows.notifyDataSetChanged();
            open(Api.s(o, "name"));
        };
        holder = new FrameLayout(this);
        listView = Rows.list(this, rows);
        holder.addView(listView);
        col.addView(holder, new LinearLayout.LayoutParams(-1, 0, 1f));
        split = new Split(col);
        setBody(split.box);
        q.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int a, int b, int c) {
            }

            public void onTextChanged(CharSequence s, int a, int b, int c) {
            }

            public void afterTextChanged(Editable s) {
                filter();
            }
        });
        String start = getIntent().getStringExtra("name");
        load();
        if (start != null && !start.isEmpty()) open(start);
    }

    @Override
    boolean onBack() {
        return split.back();
    }

    void load() {
        holder.removeAllViews();
        holder.addView(Ui.empty(this, "", "거래처를 불러오는 중…", null));
        run(() -> Api.getArr("/api/customers"), a -> {
            all.clear();
            for (int i = 0; i < a.length(); i++) {
                JSONObject o = a.optJSONObject(i);
                if (o != null) all.add(o);
            }
            holder.removeAllViews();
            holder.addView(listView);
            filter();
        });
    }

    static String digits(String s) {
        return s == null ? "" : s.replaceAll("[^0-9]", "");
    }

    /** 찾기 — 상호 · 사업자번호 · 대표자 · 담당자 이름 · 전화 · 메일 · 메모 */
    void filter() {
        String w = q.getText().toString().trim().toLowerCase();
        String wd = digits(w);
        List<JSONObject> out = new ArrayList<>();
        int hidden = 0;
        for (JSONObject o : all) {
            if (o.optInt("person") == 1 && !showPerson && w.isEmpty()) {
                hidden++;
                continue;
            }
            if (!w.isEmpty()) {
                StringBuilder hay = new StringBuilder();
                hay.append(Api.s(o, "name")).append(' ').append(Api.s(o, "ceo")).append(' ').append(Api.s(o, "manager"))
                        .append(' ').append(Api.s(o, "email")).append(' ').append(Api.s(o, "note")).append(' ').append(Api.s(o, "address"));
                StringBuilder nums = new StringBuilder(digits(Api.s(o, "business_no"))).append(' ').append(digits(Api.s(o, "fax")));
                JSONArray cs = o.optJSONArray("contacts");
                if (cs != null) for (int i = 0; i < cs.length(); i++) {
                    JSONObject c = cs.optJSONObject(i);
                    if (c == null) continue;
                    hay.append(' ').append(c.optString("name")).append(' ').append(c.optString("email"));
                    nums.append(' ').append(digits(c.optString("phone")));
                }
                boolean hit = hay.toString().toLowerCase().contains(w) || (wd.length() >= 3 && nums.toString().contains(wd));
                if (!hit) continue;
            }
            out.add(o);
        }
        rows.set(out);
        setTitles("거래처 조회", Ui.num(out.size()) + "곳" + (hidden > 0 ? " · 직원·개인 " + hidden + " 숨김" : ""));
        if (out.isEmpty()) {
            holder.removeAllViews();
            holder.addView(Ui.empty(this, "", all.isEmpty() ? "등록된 거래처가 없습니다" : "찾는 거래처가 없습니다", null));
        } else if (listView.getParent() == null) {
            holder.removeAllViews();
            holder.addView(listView);
        }
    }

    View row() {
        LinearLayout tx = Ui.vbox(this);
        int p = Ui.dp(this, 12);
        tx.setPadding(Ui.dp(this, 14), p, p, p);
        LinearLayout l1 = Ui.hbox(this);
        l1.setGravity(Gravity.CENTER_VERTICAL);
        TextView a = Ui.one(this, "", 16, Ui.TEXT, true);
        a.setId(1);
        l1.addView(a, new LinearLayout.LayoutParams(0, -2, 1f));
        TextView r = Ui.one(this, "", 12.5f, Ui.MUTE, false);
        r.setId(4);
        l1.addView(r);
        tx.addView(l1, Ui.fillW());
        TextView b = Ui.one(this, "", 13.5f, Ui.MUTE, false);
        b.setId(2);
        b.setPadding(0, Ui.dp(this, 3), 0, 0);
        tx.addView(b);
        return tx;
    }

    void bindRow(View v, JSONObject o, int pos) {
        Rows.rowBg(v, pos == rows.selected);
        ((TextView) v.findViewById(1)).setText(Api.s(o, "name"));
        String ct = "";
        JSONArray cs = o.optJSONArray("contacts");
        if (cs != null && cs.length() > 0 && cs.optJSONObject(0) != null) {
            JSONObject c = cs.optJSONObject(0);
            ct = (c.optString("name") + " " + c.optString("phone")).trim();
        }
        ((TextView) v.findViewById(2)).setText(join(" | ", Api.s(o, "ceo").isEmpty() ? "" : "대표 " + Api.s(o, "ceo"), bizNo(Api.s(o, "business_no")), ct));
        String side = (o.optInt("sell_n") > 0 ? "판매" : "") + (o.optInt("sell_n") > 0 && o.optInt("buy_n") > 0 ? " · " : "") + (o.optInt("buy_n") > 0 ? "구매" : "");
        ((TextView) v.findViewById(4)).setText(side);
    }

    static String join(String sep, String... xs) {
        StringBuilder sb = new StringBuilder();
        for (String x : xs) {
            if (x == null || x.trim().isEmpty()) continue;
            if (sb.length() > 0) sb.append(sep);
            sb.append(x.trim());
        }
        return sb.toString();
    }

    /** 1234567890 → 123-45-67890 */
    static String bizNo(String s) {
        String d = digits(s);
        return d.length() == 10 ? d.substring(0, 3) + "-" + d.substring(3, 5) + "-" + d.substring(5) : s;
    }

    // ══════════════ 자세히 ══════════════
    void open(String name) {
        run(() -> Api.get("/api/customers/profile?name=" + Api.enc(name)), j -> {
            split.show(detail(j));
            if (!split.wide) setTitles(name, "거래처 정보");
        });
    }

    View detail(JSONObject j) {
        ScrollView sv = new ScrollView(this);
        LinearLayout pg = Ui.vbox(this);
        int p = Ui.dp(this, 12);
        pg.setPadding(p, p, p, Ui.dp(this, 40));
        sv.addView(pg);
        JSONObject b = j.optJSONObject("basic");
        if (b == null) b = new JSONObject();
        String name = Api.s(b, "name");

        //  머리 — 상호 · 업태/종목
        LinearLayout h = card(pg, null);
        h.addView(Ui.text(this, name, 20, Ui.TEXT, true));
        String bt = join(" · ", Api.s(b, "biz_type"), Api.s(b, "biz_item"));
        if (!bt.isEmpty()) h.addView(Ui.text(this, bt, 13.5f, Ui.MUTE, false));

        //  기본 정보
        LinearLayout c = card(pg, "기본 정보");
        kv(c, "사업자번호", bizNo(Api.s(b, "business_no")), null);
        kv(c, "대표자", Api.s(b, "ceo"), null);
        String addr = Api.s(b, "address");
        kv(c, "주소", addr, addr.isEmpty() ? null : v -> go(new Intent(Intent.ACTION_VIEW, Uri.parse("geo:0,0?q=" + Uri.encode(addr)))));
        String fax = Api.s(b, "fax");
        kv(c, "팩스", fax, null);
        kv(c, "여신 한도", Api.s(b, "credit_limit"), null);
        kv(c, "이카운트 코드", Api.s(b, "ecount_code"), null);
        kv(c, "메모", Api.s(b, "note"), null);
        if (c.getChildCount() <= 1) c.addView(Ui.text(this, "적어 둔 정보가 없습니다", 13.5f, Ui.MUTE, false));

        //  📎 서류 — 사업자등록증 · 통장 사본(포털 거래처에 올려 둔 것을 앱 안에서 본다: PDF 는 PDF 보기, 그림은 확대 보기)
        LinearLayout dc = card(pg, "서류");
        docRow(dc, name, "biz", "사업자등록증", b.optBoolean("has_biz"), Api.s(b, "biz_file"));
        Ui.add(dc, Ui.line(this), 6);
        docRow(dc, name, "bank", "통장 사본", b.optBoolean("has_bank"), Api.s(b, "bank_file"));

        //  담당자
        JSONArray cs = b.optJSONArray("contacts");
        LinearLayout pc = card(pg, "담당자" + (cs != null && cs.length() > 0 ? " " + cs.length() + "명" : ""));
        if (cs == null || cs.length() == 0) pc.addView(Ui.text(this, "등록된 담당자가 없습니다", 13.5f, Ui.MUTE, false));
        else for (int i = 0; i < cs.length(); i++) {
            JSONObject x = cs.optJSONObject(i);
            if (x == null) continue;
            if (i > 0) Ui.add(pc, Ui.line(this), 8);
            LinearLayout r = Ui.vbox(this);
            r.setPadding(0, Ui.dp(this, 8), 0, 0);
            r.addView(Ui.one(this, join(" · ", x.optString("name"), x.optString("duty"), x.optString("role")), 15, Ui.TEXT, true));
            String ph = x.optString("phone"), em = x.optString("email");
            LinearLayout acts = Ui.hbox(this);
            if (!digits(ph).isEmpty()) {
                acts.addView(chip(ph, v -> go(new Intent(Intent.ACTION_DIAL, Uri.parse("tel:" + digits(ph))))));
                acts.addView(chip("문자", v -> go(new Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:" + digits(ph))))));
            }
            if (!em.isEmpty()) acts.addView(chip(em, v -> startActivity(new Intent(this, ComposeActivity.class).putExtra("to", em))));
            if (acts.getChildCount() > 0) Ui.add(r, Ui.chipRow(this, acts), 6);
            pc.addView(r, Ui.fillW());
        }

        //  거래 요약(세금계산서)
        JSONObject tax = j.optJSONObject("tax");
        if (tax != null) {
            LinearLayout tc = card(pg, "세금계산서 거래");
            JSONObject s = tax.optJSONObject("sale"), u = tax.optJSONObject("buy");
            tc.addView(Ui.statRow(this,
                    Ui.stat(this, "매출 " + (s == null ? 0 : s.optInt("n")) + "건", Ui.won(s == null ? 0 : s.optDouble("amt")), Ui.ACC),
                    Ui.stat(this, "매입 " + (u == null ? 0 : u.optInt("n")) + "건", Ui.won(u == null ? 0 : u.optDouble("amt")), Ui.TEXT)), Ui.fillW());
            String last = join(" · ", s == null || s.optString("last").isEmpty() ? "" : "마지막 매출 " + s.optString("last"),
                    u == null || u.optString("last").isEmpty() ? "" : "마지막 매입 " + u.optString("last"));
            if (!last.isEmpty()) Ui.add(tc, Ui.text(this, last, 12.5f, Ui.MUTE, false), 6);
        }

        //  입금 계좌(거래처 명부)
        String bank = join(" ", Api.s(b, "bank_name"), Api.s(b, "bank_account"));
        if (!bank.isEmpty()) {
            LinearLayout bc = card(pg, "계좌");
            kv(bc, "계좌", bank + (Api.s(b, "bank_holder").isEmpty() ? "" : " (" + Api.s(b, "bank_holder") + ")"), null);
        }

        //  최근 통장 입출금(우리 통장에서 이 거래처와 오간 돈)
        JSONArray banks = j.optJSONArray("bank");
        if (banks != null && banks.length() > 0) {
            LinearLayout tc2 = card(pg, "최근 통장 입출금");
            for (int i = 0; i < banks.length(); i++) {
                JSONObject x = banks.optJSONObject(i);
                if (x == null) continue;
                double dep = x.optDouble("deposit", 0), wd = x.optDouble("withdraw", 0);
                String amt = dep > 0 ? "입금 " + Ui.won(dep) : wd > 0 ? "출금 " + Ui.won(wd) : "";
                kv(tc2, x.optString("tx_date"), join(" · ", amt, x.optString("summary")), null);
            }
        }

        //  품목 · 단가
        JSONArray items = j.optJSONArray("items");
        if (items != null && items.length() > 0) {
            LinearLayout ic = card(pg, "품목 · 단가 " + items.length() + "개");
            int n = Math.min(items.length(), 30);
            for (int i = 0; i < n; i++) {
                JSONObject x = items.optJSONObject(i);
                if (x == null) continue;
                LinearLayout r = Ui.hbox(this);
                r.setPadding(0, Ui.dp(this, 7), 0, Ui.dp(this, 7));
                LinearLayout l = Ui.vbox(this);
                l.addView(Ui.one(this, x.optString("part_no"), 14.5f, Ui.TEXT, true));
                String sub = join(" · ", x.optString("part_name"), x.optString("spec"));
                if (!sub.isEmpty()) l.addView(Ui.one(this, sub, 12.5f, Ui.MUTE, false));
                r.addView(l, new LinearLayout.LayoutParams(0, -2, 1f));
                LinearLayout rr = Ui.vbox(this);
                rr.setGravity(Gravity.END);
                double pr = x.optDouble("price", 0);
                rr.addView(Ui.one(this, pr > 0 ? Ui.won(pr) : "", 14, Ui.TEXT, false));
                String side = "sell".equals(x.optString("side")) ? "판매" : "buy".equals(x.optString("side")) ? "구매" : "both".equals(x.optString("side")) ? "판매 · 구매" : "";
                if (!side.isEmpty()) rr.addView(Ui.one(this, side, 12, Ui.MUTE, false));
                r.addView(rr);
                String pn = x.optString("part_no");
                r.setOnClickListener(v -> startActivity(new Intent(this, ItemsActivity.class).putExtra("q", pn)));
                if (i > 0) ic.addView(Ui.line(this));
                ic.addView(r, Ui.fillW());
            }
            if (items.length() > n) Ui.add(ic, Ui.text(this, "나머지 " + (items.length() - n) + "개는 포털 거래처 화면에서", 12.5f, Ui.MUTE, false), 6);
        }

        //  들어오고 나갈 돈(자금 계획)
        JSONArray cash = j.optJSONArray("cash");
        if (cash != null && cash.length() > 0) {
            LinearLayout cc = card(pg, "들어오고 나갈 돈");
            for (int i = 0; i < cash.length(); i++) {
                JSONObject x = cash.optJSONObject(i);
                if (x == null) continue;
                kv(cc, x.optString("on_date"), join(" · ", x.optString("title"), Ui.won(x.optDouble("amount", 0))), null);
            }
        }

        //  최근 연락 기록
        JSONArray logs = j.optJSONArray("contacts");
        if (logs != null && logs.length() > 0) {
            LinearLayout lc = card(pg, "최근 연락 " + j.optInt("contactN", logs.length()) + "건");
            for (int i = 0; i < logs.length(); i++) {
                JSONObject x = logs.optJSONObject(i);
                if (x == null) continue;
                String d = x.optString("log_at");
                kv(lc, d.length() > 10 ? d.substring(0, 10) : d,
                        join(" · ", x.optString("way"), x.optString("person"), x.optString("title"), x.optString("assignee_name")), null);
            }
        }

        //  견적
        JSONArray qs = j.optJSONArray("quotes");
        if (qs != null && qs.length() > 0) {
            LinearLayout qc = card(pg, "견적 " + j.optInt("quoteN", qs.length()) + "건");
            for (int i = 0; i < qs.length(); i++) {
                JSONObject x = qs.optJSONObject(i);
                if (x == null) continue;
                kv(qc, x.optString("sheet_date"), join(" · ", x.optString("title"), x.optString("status")), null);
            }
        }

        //  그 밖 — 도면 · 명함 수
        String etc = join(" · ", j.optInt("drawingN") > 0 ? "도면 " + j.optInt("drawingN") + "장" : "", j.optInt("cardN") > 0 ? "명함 " + j.optInt("cardN") + "장" : "");
        if (!etc.isEmpty()) Ui.add(pg, Ui.text(this, etc, 12.5f, Ui.MUTE, false), 10);
        TextView web = Ui.button(this, "포털 거래처 화면에서 보기 · 고치기", false, v -> openWeb("/customers?name=" + Api.enc(name)));
        Ui.add(pg, web, 14);
        return sv;
    }

    //  서류 한 줄 — 있으면 누르면 열림, 없으면 「올린 것 없음」
    void docRow(LinearLayout c, String cust, String kind, String label, boolean has, String tail) {
        String ext = "";
        java.util.regex.Matcher m = java.util.regex.Pattern.compile("\\.(pdf|png|jpe?g|gif|webp)$", java.util.regex.Pattern.CASE_INSENSITIVE).matcher(tail == null ? "" : tail);
        if (m.find()) ext = m.group().toLowerCase(java.util.Locale.ROOT);
        if (has && ext.isEmpty()) ext = ".pdf";
        boolean pdf = ext.equals(".pdf");
        LinearLayout r = Ui.hbox(this);
        int p = Ui.dp(this, 10);
        r.setPadding(0, p, 0, p);
        r.setGravity(android.view.Gravity.CENTER_VERTICAL);
        r.addView(Ui.tag(this, !has ? "없음" : pdf ? "PDF" : "그림", !has ? Ui.MUTE : pdf ? Ui.RED : Ui.ACC, !has ? Ui.CARD : pdf ? Ui.RED_BG : Ui.ACC_BG));
        TextView t = Ui.one(this, label, 15, has ? Ui.TEXT : Ui.MUTE, has);
        t.setPadding(Ui.dp(this, 10), 0, 0, 0);
        r.addView(t, Ui.weight(1));
        if (has) {
            r.addView(Ui.text(this, "보기 ›", 14, Ui.ACC, true));
            final String fn = cust + " " + label + ext;
            final String path = "/api/customers/file?name=" + Api.enc(cust) + "&kind=" + kind;
            Ui.pressable(r, Ui.CARD, 8, 0);
            r.setOnClickListener(v -> openFile(path, fn));
        } else {
            r.addView(Ui.text(this, "올린 것 없음", 13, Ui.MUTE, false));
        }
        c.addView(r, Ui.fillW());
    }

    LinearLayout card(LinearLayout pg, String title) {
        LinearLayout c = Ui.vbox(this);
        c.setBackground(Ui.box(Ui.CARD, 8, Ui.LINE, this));
        int p = Ui.dp(this, 14);
        c.setPadding(p, Ui.dp(this, 12), p, Ui.dp(this, 12));
        if (title != null) {
            TextView t = Ui.one(this, title, 14.5f, Ui.TEXT, true);
            t.setPadding(0, 0, 0, Ui.dp(this, 4));
            c.addView(t);
        }
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.topMargin = pg.getChildCount() == 0 ? 0 : Ui.dp(this, 10);
        pg.addView(c, lp);
        return c;
    }

    void kv(LinearLayout c, String k, String v, View.OnClickListener on) {
        if (v == null || v.trim().isEmpty()) return;
        LinearLayout r = Ui.hbox(this);
        r.setPadding(0, Ui.dp(this, 5), 0, Ui.dp(this, 5));
        TextView kt = Ui.one(this, k, 13.5f, Ui.MUTE, false);
        kt.setMinWidth(Ui.dp(this, 92));
        r.addView(kt);
        TextView vt = Ui.text(this, v, 14.5f, on == null ? Ui.TEXT : Ui.ACC, false);
        vt.setTextIsSelectable(on == null);
        r.addView(vt, new LinearLayout.LayoutParams(0, -2, 1f));
        if (on != null) r.setOnClickListener(on);
        c.addView(r, Ui.fillW());
    }

    TextView chip(String label, View.OnClickListener on) {
        TextView t = Ui.chip(this, label, false);
        t.setOnClickListener(on);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2);
        lp.rightMargin = Ui.dp(this, 6);
        t.setLayoutParams(lp);
        return t;
    }

    void go(Intent i) {
        try {
            startActivity(i);
        } catch (Exception e) {
            toast("이 폰에 열 수 있는 앱이 없습니다");
        }
    }
}
