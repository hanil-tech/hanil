package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   📐 도면 확인 — 포털 도면관리(dw2)에서 도번·이름·품번으로 찾고, 파일을 바로 본다
// ════════════════════════════════════════════════════════════════════
//   ⭐ PDF → 포털 PDF 보기 · 그림 → 앱 안 · STEP·IGES·DWG·DXF·CATIA → 도면 보기(Viewer3dActivity)
//   ⭐ 옛 판(폐지된 리비전) 파일은 포털처럼 한 번 더 묻고 연다(열람 기록이 남는다).
//   ⭐ 품번 화면·자재 화면에서도 partDrawings(…) 로 「이 품번의 도면」을 같이 보여 준다.

import android.os.Bundle;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

public class DrawingActivity extends BaseActivity {

    String q = "";
    int page = 1, pages = 1;
    Rows rows;
    Split split;
    FrameLayout holder;
    View listView;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        setTitles("도면 확인", "도번 · 이름 · 품번으로 찾기");
        LinearLayout col = Ui.vbox(this);
        LinearLayout top = Ui.vbox(this);
        int p = Ui.dp(this, 10);
        top.setPadding(p, p, p, Ui.dp(this, 4));
        LinearLayout sb = scanBar("도번 · 도면 이름 · 품번", code -> {
            q = partOf(code);
            setTitles("도면 확인", "「" + q + "」 찾기");
            reload();
        });
        top.addView(sb, Ui.fillW());
        col.addView(top);
        rows = new Rows(new Rows.Binder() {
            public View make(android.content.Context c) {
                return Ui.vbox(c);
            }

            public void bind(View v, JSONObject o, int pos) {
                bindRow((LinearLayout) v, o, pos);
            }
        });
        rows.click = (o, pos) -> open(o.optInt("id"));
        holder = new FrameLayout(this);
        listView = Rows.list(this, rows);
        holder.addView(listView);
        col.addView(holder, new LinearLayout.LayoutParams(-1, 0, 1f));
        split = new Split(col);
        setBody(split.box);
        String start = getIntent().getStringExtra("q");
        if (start != null) {
            q = start;
            setTitles("도면 확인", "「" + q + "」 찾기");
        }
        reload();
    }

    @Override
    boolean onBack() {
        return split.back();
    }

    void reload() {
        page = 1;
        split.clear();
        load(false);
    }

    void load(boolean more) {
        String path = "/api/dw2/list?per=40&page=" + page + (q.isEmpty() ? "" : "&q=" + Api.enc(q));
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
            if (!more) setTitles("도면 확인", (q.isEmpty() ? "전체 " : "「" + q + "」 ") + Ui.num(j.optInt("total")) + "건");
            if (!more && l.isEmpty()) {
                holder.removeAllViews();
                holder.addView(Ui.empty(this, "📐", "도면이 없습니다", q.isEmpty() ? null : "다른 말로 찾아 보세요(도번 일부만 넣어도 됩니다)"));
            }
        });
    }

    void bindRow(LinearLayout v, JSONObject o, int pos) {
        v.removeAllViews();
        Rows.rowBg(v, pos == rows.selected);
        int p = Ui.dp(this, 12);
        v.setPadding(p, Ui.dp(this, 10), p, Ui.dp(this, 10));
        LinearLayout l1 = Ui.hbox(this);
        l1.addView(Ui.one(this, Api.s(o, "dohbun"), 15.5f, Ui.TEXT, true), Ui.weight(1));
        String rev = Api.s(o, "rev");
        if (!rev.isEmpty()) l1.addView(Ui.tag(this, "Rev " + rev, Ui.ACC, Ui.ACC_BG));
        v.addView(l1);
        v.addView(Ui.one(this, Api.s(o, "name"), 14, Ui.TEXT, false));
        JSONObject tags = o.optJSONObject("tags");
        StringBuilder sb = new StringBuilder();
        if (tags != null) for (String k : new String[]{"vendor", "vehicle", "ptype", "process"}) {
            String t = Api.s(tags, k);
            if (!t.isEmpty()) sb.append(sb.length() > 0 ? " · " : "").append(t);
        }
        int files = o.optInt("files");
        sb.append(sb.length() > 0 ? " · " : "").append("파일 ").append(files);
        v.addView(Ui.one(this, sb.toString(), 12.5f, Ui.MUTE, false));
    }

    void open(int id) {
        run(() -> Api.get("/api/dw2/item/" + id), j -> {
            JSONObject it = j.optJSONObject("item");
            if (it == null) return;
            split.show(detail(it));
            if (!split.wide) setTitles(Api.s(it, "dohbun"), Api.s(it, "name"));
        });
    }

    View detail(JSONObject it) {
        ScrollView sv = new ScrollView(this);
        LinearLayout col = Ui.vbox(this);
        int p = Ui.dp(this, 12);
        col.setPadding(p, p, p, Ui.dp(this, 28));
        sv.addView(col);
        LinearLayout c = Ui.card(this);
        c.addView(Ui.text(this, Api.s(it, "dohbun"), 19, Ui.TEXT, true));
        c.addView(Ui.text(this, Api.s(it, "name"), 15, Ui.TEXT, false));
        if (!Api.s(it, "rev").isEmpty()) c.addView(Ui.kv(this, "현재 판", "Rev " + Api.s(it, "rev")));
        JSONObject tags = it.optJSONObject("tags");
        String[][] tk = {{"vendor", "업체"}, {"vehicle", "차종"}, {"ptype", "부품 구분"}, {"process", "공정"}, {"part_no", "품번"}, {"state", "상태"}};
        if (tags != null) for (String[] k : tk) if (!Api.s(tags, k[0]).isEmpty()) c.addView(Ui.kv(this, k[1], Api.s(tags, k[0])));
        if (!Api.s(it, "memo").isEmpty()) c.addView(Ui.kv(this, "메모", Api.s(it, "memo")));
        col.addView(c, Ui.fillW());

        JSONArray fl = Api.arr(it, "fileList");
        LinearLayout fc = Ui.card(this);
        fc.addView(Ui.title(this, "파일 " + fl.length() + "개"));
        if (fl.length() == 0) fc.addView(Ui.mute(this, "올린 파일이 없습니다"));
        for (int i = 0; i < fl.length(); i++) {
            JSONObject f = fl.optJSONObject(i);
            if (f == null) continue;
            Ui.add(fc, fileRow(this, f.optInt("id"), Api.s(f, "orig"), f.optDouble("size"), Api.s(f, "rev"), Api.s(f, "created_at")), 8);
        }
        Ui.add(col, fc, 10);

        JSONArray revs = Api.arr(it, "revs");
        if (revs.length() > 0) {
            LinearLayout rc = Ui.card(this);
            rc.addView(Ui.title(this, "개정 이력"));
            for (int i = 0; i < revs.length(); i++) {
                JSONObject r = revs.optJSONObject(i);
                if (r == null) continue;
                String line = "Rev " + Api.s(r, "rev") + (r.optInt("is_current") == 1 ? " (현재)" : "")
                        + (Api.s(r, "reason").isEmpty() ? "" : " — " + Api.s(r, "reason"))
                        + (Api.s(r, "eo").isEmpty() ? "" : " · EO " + Api.s(r, "eo"));
                TextView t = Ui.text(this, line, 14, r.optInt("is_current") == 1 ? Ui.TEXT : Ui.MUTE, r.optInt("is_current") == 1);
                t.setPadding(0, Ui.dp(this, 6), 0, 0);
                rc.addView(t);
                rc.addView(Ui.mute(this, Api.s(r, "created_by") + " · " + Api.s(r, "created_at")));
            }
            Ui.add(col, rc, 10);
        }
        return sv;
    }

    // ── 함께 쓰는 조각 ────────────────────────────────────────
    static String kind(String name) {
        String n = name == null ? "" : name.toLowerCase(Locale.ROOT);
        if (n.matches(".*\\.(stp|step|igs|iges|catpart|catproduct|x_t|x_b|sldprt|sldasm|prt|asm|stl|obj|jt|sat|3dm|ipt|iam)$")) return "3D";
        if (n.matches(".*\\.(dwg|dxf)$")) return "CAD";
        if (n.endsWith(".pdf")) return "PDF";
        if (n.matches(".*\\.(png|jpg|jpeg|gif|bmp|tif|tiff|svg)$")) return "그림";
        return "파일";
    }

    static View fileRow(BaseActivity a, int fid, String name, double size, String rev, String at) {
        LinearLayout r = Ui.hbox(a);
        int p = Ui.dp(a, 10);
        r.setPadding(p, p, p, p);
        Ui.pressable(r, Ui.BG, 10, 0);
        String k = kind(name);
        int fg = k.equals("3D") ? Ui.GREEN : k.equals("PDF") ? Ui.RED : k.equals("CAD") ? Ui.ACC : Ui.MUTE;
        int bg = k.equals("3D") ? Ui.GREEN_BG : k.equals("PDF") ? Ui.RED_BG : k.equals("CAD") ? Ui.ACC_BG : Ui.CARD;
        TextView t = Ui.tag(a, k, fg, bg);
        r.addView(t);
        LinearLayout tx = Ui.vbox(a);
        tx.setPadding(Ui.dp(a, 10), 0, 0, 0);
        tx.addView(Ui.one(a, name, 14.5f, Ui.TEXT, true));
        tx.addView(Ui.one(a, Ui.size(size) + (rev.isEmpty() ? "" : " · Rev " + rev) + (at.isEmpty() ? "" : " · " + at), 12.5f, Ui.MUTE, false));
        r.addView(tx, Ui.weight(1));
        r.addView(Ui.text(a, "열기 ›", 14, Ui.ACC, true));
        r.setOnClickListener(v -> openDrawing(a, fid, name));
        return r;
    }

    /** 도면 파일 열기 — 옛 판이면 먼저 묻는다 */
    static void openDrawing(BaseActivity a, int fid, String name) {
        a.run(() -> Api.get("/api/dw2/file/" + fid + "?probe=1"), j -> {
            if (j.optBoolean("stale")) {
                a.confirm("옛 판 도면입니다", "이 파일은 폐지된 옛 판입니다" + (Api.s(j, "current").isEmpty() ? "" : " (지금은 Rev " + Api.s(j, "current") + ")")
                        + ".\n그래도 열까요? 열람 기록이 남습니다.", "그래도 열기", () -> a.openFile("/api/dw2/file/" + fid + "?ok=1", name));
            } else {
                a.openFile("/api/dw2/file/" + fid, name);
            }
        }, e -> {
            if (e.code == 409 && e.body.optBoolean("stale")) {
                a.confirm("옛 판 도면입니다", e.getMessage() + "\n그래도 열까요?", "그래도 열기", () -> a.openFile("/api/dw2/file/" + fid + "?ok=1", name));
                return true;
            }
            return false;
        });
    }

    /** 품번에 걸린 도면 카드(품번·자재 화면용) */
    static LinearLayout partDrawings(BaseActivity a, String pn) {
        LinearLayout c = Ui.card(a);
        c.addView(Ui.title(a, "📐 도면"));
        TextView wait = Ui.mute(a, "찾는 중…");
        c.addView(wait);
        a.run(() -> Api.get("/api/dw2/by-part/" + Api.enc(pn)), j -> {
            c.removeView(wait);
            JSONArray rs = Api.arr(j, "rows");
            int n = 0;
            for (int i = 0; i < rs.length(); i++) {
                JSONObject r = rs.optJSONObject(i);
                if (r == null) continue;
                TextView h = Ui.text(a, Api.s(r, "dohbun") + "  " + Api.s(r, "name") + (Api.s(r, "rev").isEmpty() ? "" : "  · Rev " + Api.s(r, "rev")), 14, Ui.TEXT, true);
                h.setPadding(0, Ui.dp(a, 8), 0, 0);
                c.addView(h);
                for (String k : new String[]{"d2", "d3", "etc"}) {
                    JSONArray fs = Api.arr(r, k);
                    for (int x = 0; x < fs.length() && x < 6; x++) {
                        JSONObject f = fs.optJSONObject(x);
                        if (f == null) continue;
                        Ui.add(c, fileRow(a, f.optInt("id"), Api.s(f, "orig"), f.optDouble("size"), Api.s(f, "rev"), ""), 6);
                        n++;
                    }
                }
            }
            if (n == 0) c.addView(Ui.mute(a, "이 품번에 걸린 도면이 없습니다"));
        }, e -> {
            c.removeView(wait);
            c.addView(Ui.mute(a, e.code == 403 ? "도면 권한이 없습니다" : "도면을 못 불러왔습니다 — " + e.getMessage()));
            return true;
        });
        return c;
    }
}
