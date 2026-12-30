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

    static final String[][] TABS = {{"mine", "결재할 문서"}, {"waiting", "진행 중"}, {"sent", "내가 올린"}, {"done", "완료"}, {"search", "찾기"}};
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
    androidx.activity.result.ActivityResultLauncher<android.content.Intent> write;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        setTitles("전자결재", "");
        addAction("⟳", v -> load());
        //  ✍ 2026-12-26 「전자결재 작성도 가능하게」 — 서식 고르기 → 칸 채우기 → 상신
        write = registerForActivityResult(new androidx.activity.result.contract.ActivityResultContracts.StartActivityForResult(), r -> {
            if (r.getResultCode() == RESULT_OK) {
                tab = "sent";           //  방금 올린 문서가 보이게 「내가 올린」으로
                load();
            }
        });
        addAction("작성", v -> write.launch(new android.content.Intent(this, ApprWriteActivity.class)));
        wantDoc = getIntent().getIntExtra("doc", 0);
        tabs("appr");

        LinearLayout col = Ui.vbox(this);
        LinearLayout top = Ui.vbox(this);
        int p = Ui.dp(this, 10);
        top.setPadding(0, 0, 0, 0);
        //  밑줄 탭(A안) — 네 칸을 고르게, 밑에 가는 줄
        tabRow = new LinearLayout(this);
        tabRow.setBackgroundColor(Ui.CARD);
        for (String[] t : TABS) {
            TextView c = Ui.tab(this, t[1], t[0].equals(tab));
            c.setOnClickListener(v -> {
                tab = t[0];
                drawList();
            });
            c.setTextSize(14.5f);
            c.setPadding(Ui.dp(this, 4), c.getPaddingTop(), Ui.dp(this, 4), c.getPaddingBottom());
            tabRow.addView(c, new LinearLayout.LayoutParams(-2, -2, 1f));
        }
        top.addView(tabRow, Ui.fillW());
        View tl = new View(this);
        tl.setBackgroundColor(Ui.LINE);
        top.addView(tl, new LinearLayout.LayoutParams(-1, 1));
        searchBox = buildSearch();
        searchBox.setVisibility(View.GONE);
        Ui.add(top, searchBox, 8);
        ((LinearLayout.LayoutParams) searchBox.getLayoutParams()).setMargins(p, Ui.dp(this, 8), p, Ui.dp(this, 6));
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
        if (d != 0) {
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

    /*  🐞 2026-12-24 사용자 「결재할 게 있는데 없다고 나와」
     *   ⚠⚠ /api/apprdoc/list 는 **회사 전체의 최근 400건**만 훑어 내 것을 고른다 — 오래 묵은 내 차례 문서는 빠진다.
     *     또 **발주 결재**(po_appr)는 아예 안 들어 있다.
     *   ⭐ 「내 차례」는 포털 미결함과 **같은 창구**(/api/appr/list?box=wait — 대결·병렬 합의·발주 결재까지)로 채운다.
     *     발주 결재는 앱 안에서 **id 를 음수**로 들고 다닌다(문서 번호와 겹치지 않게). */
    static JSONObject fetchList() throws Exception {
        //  🐢 2026-12-25 사용자 「연결이 잘 안 되네」(빈 화면 스샷) — 셋을 **차례로** 물어 느린 망에서는 한참 비어 있었다.
        //   ⭐ 셋을 **한꺼번에** 묻는다. 미결함·발주 결재함은 15초 안에 못 받으면 기본 목록만으로 보인다.
        java.util.concurrent.Future<JSONObject> fw = Api.IO.submit(() -> Api.get("/api/appr/list?box=wait"));
        java.util.concurrent.Future<JSONObject> fp = Api.IO.submit(() -> Api.get("/api/appr/box?tab=mine"));
        //  📤 내가 올린 문서 — 2026-12-25 사용자 「자기가 올린 결재 문서도 볼 수 있게」(포털 「기안함」 box=mine, 최근 300건)
        java.util.concurrent.Future<JSONObject> fs = Api.IO.submit(() -> Api.get("/api/appr/list?box=mine"));
        //  🐞 2026-12-27 사용자 「완료된 전자결재 문서가 안 보여」 — 「완료」 탭은 /api/apprdoc/list 의 done 이었는데,
        //   그 창구는 **회사 전체의 최근 400건**만 훑어 내 것을 고른다 → 조금만 지나면 내 완료 문서가 통째로 빠졌다.
        //   ⭐ 포털 함과 같은 창구에서 **내 문서만** 받는다: 결재한 것(box=done) · 올린 것(box=mine) · 참조(box=cc), 각 최근 300건.
        //     그중 끝난 것(완료 · 반려)만 「완료」 탭에 — 더 오래된 것은 「찾기」(기간 · 상태)로.
        java.util.concurrent.Future<JSONObject> fd = Api.IO.submit(() -> Api.get("/api/appr/list?box=done"));
        java.util.concurrent.Future<JSONObject> fc = Api.IO.submit(() -> Api.get("/api/appr/list?box=cc"));
        JSONObject l = Api.get("/api/apprdoc/list");
        try {
            java.util.Map<Integer, JSONObject> fin = new java.util.HashMap<>();
            JSONArray[] srcs = new JSONArray[4];
            try { srcs[0] = Api.arr(fd.get(15, java.util.concurrent.TimeUnit.SECONDS), "rows"); } catch (Exception e) { srcs[0] = new JSONArray(); }
            try { srcs[1] = Api.arr(fs.get(15, java.util.concurrent.TimeUnit.SECONDS), "rows"); } catch (Exception e) { srcs[1] = new JSONArray(); }
            try { srcs[2] = Api.arr(fc.get(15, java.util.concurrent.TimeUnit.SECONDS), "rows"); } catch (Exception e) { srcs[2] = new JSONArray(); }
            srcs[3] = Api.arr(l, "done");                                    //  예전 목록에 있던 것도 빠뜨리지 않는다
            for (JSONArray a : srcs) for (int i = 0; i < a.length(); i++) {
                JSONObject r = a.optJSONObject(i);
                if (r == null || r.optInt("po") == 1) continue;
                int id = r.optInt("id");
                if (id <= 0 || fin.containsKey(id)) continue;
                String st = Api.s(r, "state"), stat = Api.s(r, "status");
                boolean over = "done".equals(st) || "reject".equals(st) || "approved".equals(stat) || "rejected".equals(stat);
                if (over) fin.put(id, r);
            }
            java.util.List<JSONObject> dl = new java.util.ArrayList<>(fin.values());
            java.util.Collections.sort(dl, (x, y) -> {
                String ax = Api.s(x, "done_at").isEmpty() ? Api.s(x, "created_at") : Api.s(x, "done_at");
                String ay = Api.s(y, "done_at").isEmpty() ? Api.s(y, "created_at") : Api.s(y, "done_at");
                int c = ay.compareTo(ax);
                return c != 0 ? c : Integer.compare(y.optInt("id"), x.optInt("id"));
            });
            JSONArray done = new JSONArray();
            for (JSONObject r : dl) done.put(r);
            l.put("done", done);
        } catch (Exception ignore) {
            //  못 받으면 예전 「완료」 목록 그대로
        }
        try {
            JSONArray sr = Api.arr(fs.get(15, java.util.concurrent.TimeUnit.SECONDS), "rows"), sent = new JSONArray();
            for (int i = 0; i < sr.length(); i++) {
                JSONObject r = sr.optJSONObject(i);
                if (r == null || r.optInt("po") == 1) continue;
                JSONObject x = new JSONObject().put("id", r.optInt("id")).put("doc_no", Api.s(r, "doc_no"))
                        .put("kind_label", Api.s(r, "kind_label")).put("title", Api.s(r, "title"))
                        .put("created_by", Api.s(r, "drafter_name")).put("created_at", Api.s(r, "created_at"))
                        .put("amount", r.optDouble("amount", 0)).put("state", Api.s(r, "state"));
                String now = Api.s(r, "now");
                if ("ing".equals(Api.s(r, "state")) && !now.isEmpty()) x.put("next", new JSONObject().put("who", now));
                sent.put(x);
            }
            l.put("sent", sent);
        } catch (Exception ignore) {
            //  기안함을 못 읽으면 그 탭만 빈다
        }
        JSONArray w;
        try {
            w = Api.arr(fw.get(15, java.util.concurrent.TimeUnit.SECONDS), "rows");
        } catch (Exception e) {
            fp.cancel(true);
            return l;               //  미결함을 못 읽으면 예전 목록 그대로
        }
        //  📦 발주 결재 — ⚠ 포털 미결함(box=wait)은 없는 표(po_line)를 읽다 조용히 비어 버린다(포털 쪽 고칠 것).
        //    그래서 발주 결재함(/api/appr/box?tab=mine)에서 따로 받아 붙인다.
        try {
            JSONArray pb = Api.arr(fp.get(15, java.util.concurrent.TimeUnit.SECONDS), "rows");
            JSONArray w2 = new JSONArray();
            java.util.Set<Integer> poIn = new java.util.HashSet<>();
            for (int i = 0; i < w.length(); i++) {
                w2.put(w.optJSONObject(i));
                if (w.optJSONObject(i).optInt("po") == 1) poIn.add(w.optJSONObject(i).optInt("id"));
            }
            for (int i = 0; i < pb.length(); i++) {
                JSONObject r = pb.optJSONObject(i);
                int pid = r.optInt("po_id");
                if (pid <= 0 || poIn.contains(pid)) continue;
                w2.put(new JSONObject().put("po", 1).put("id", pid).put("doc_no", Api.s(r, "po_no")).put("kind_label", "발주 결재")
                        .put("title", Api.s(r, "vendor") + " 발주" + (Api.s(r, "due_date").isEmpty() ? "" : " · 납기 " + Api.s(r, "due_date")))
                        .put("drafter_name", Api.s(r, "created_by")).put("created_at", Api.s(r, "po_date"))
                        .put("amount", r.optDouble("amount", 0)).put("line", Api.arr(r, "line")));
            }
            w = w2;
        } catch (Exception ignore) {
            //  발주 결재함이 없는 포털이면 그만
        }
        JSONArray old = Api.arr(l, "mine");
        java.util.Map<Integer, JSONObject> byId = new java.util.HashMap<>();
        for (int i = 0; i < old.length(); i++) byId.put(old.optJSONObject(i).optInt("id"), old.optJSONObject(i));
        JSONArray mine = new JSONArray();
        java.util.Set<Integer> got = new java.util.HashSet<>();
        for (int i = 0; i < w.length(); i++) {
            JSONObject r = w.optJSONObject(i);
            boolean po = r.optInt("po") == 1;
            int id = po ? -r.optInt("id") : r.optInt("id");
            if (got.contains(id)) continue;
            got.add(id);
            JSONObject x = !po && byId.containsKey(id) ? byId.get(id) : waitRow(r, id);
            mine.put(x);
        }
        for (int i = 0; i < old.length(); i++) if (!got.contains(old.optJSONObject(i).optInt("id"))) {
            got.add(old.optJSONObject(i).optInt("id"));
            mine.put(old.optJSONObject(i));
        }
        JSONArray wt = Api.arr(l, "waiting"), wt2 = new JSONArray();
        for (int i = 0; i < wt.length(); i++) if (!got.contains(wt.optJSONObject(i).optInt("id"))) wt2.put(wt.optJSONObject(i));
        l.put("mine", mine).put("waiting", wt2);
        return l;
    }

    static JSONObject waitRow(JSONObject r, int id) throws Exception {
        JSONObject x = new JSONObject();
        x.put("id", id).put("doc_no", Api.s(r, "doc_no")).put("kind_label", Api.s(r, "kind_label"))
                .put("title", Api.s(r, "title")).put("created_by", Api.s(r, "drafter_name").isEmpty() ? Api.s(r, "drafter") : Api.s(r, "drafter_name"))
                .put("created_at", Api.s(r, "created_at")).put("amount", r.optDouble("amount", 0)).put("status", "wait");
        JSONArray ln = Api.arr(r, "line"), ap = new JSONArray();
        for (int i = 0; i < ln.length(); i++) {
            JSONObject s = ln.optJSONObject(i);
            String role = Api.s(s, "role");
            if ("참조".equals(role) || "작성".equals(role)) continue;
            String st = Api.s(s, "state");
            ap.put(new JSONObject().put("role", role).put("who", Api.s(s, "name"))
                    .put("state", "ok".equals(st) ? "ok" : ("reject".equals(st) || "rej".equals(st)) ? "reject" : "wait"));
        }
        x.put("approvers", ap);
        return x;
    }

    void load() {
        if (list == null) {
            holder.removeAllViews();
            holder.addView(Ui.empty(this, "", "결재 문서를 불러오는 중…", "포털에 묻고 있습니다. 망이 느리면 몇 초 걸립니다."));
        }
        run(ApprActivity::fetchList, j -> {
            list = j;
            //  알림으로 들어왔으면 그 문서가 있는 칸으로
            if (wantDoc != 0) {
                for (String[] t : TABS) if (indexIn(t[0], wantDoc) >= 0) tab = t[0];
            } else if (Api.arr(j, "mine").length() == 0 && "mine".equals(tab) && openId == 0 && !started) {
                tab = Api.arr(j, "waiting").length() > 0 ? "waiting" : "done";
            }
            drawList();
            if (wantDoc != 0) {
                int d = wantDoc;
                wantDoc = 0;
                openDoc(d);
            }
        }, e -> {
            if (list == null) {
                holder.removeAllViews();
                holder.addView(Ui.empty(this, "", "결재 문서를 못 불러왔습니다", e.getMessage() + "\n위 새로고침 단추로 다시 해 보세요."));
            }
            return false;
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
            boolean srch = "search".equals(TABS[i][0]) || "sent".equals(TABS[i][0]) || "done".equals(TABS[i][0]);
            int n = srch ? 0 : Api.arr(list, TABS[i][0]).length();
            TextView c = (TextView) tabRow.getChildAt(i);
            c.setText(TABS[i][1] + (!srch && (i == 0 || n > 0) ? " " + n : ""));
            Ui.tabOn(c, TABS[i][0].equals(tab));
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
                    : Ui.empty(this, "✅", "mine".equals(tab) ? "지금 결재할 문서가 없습니다" : "sent".equals(tab) ? "내가 올린 문서가 없습니다" : "문서가 없습니다", null));
        } else {
            holder.addView(listView);
        }
    }

    /*  📄 목록 한 줄 — 2026-12-25 사용자 「문서 리스트가 AI 티가 나」
     *   ⭐ 상용 그룹웨어처럼: 1줄 제목 + 오른쪽 날짜 / 2줄 종류 · 기안자 · 번호 + 오른쪽 금액이나 상태(글씨만).
     *   ⭐ 줄마다 붙던 색 딱지 · ✓결재선 · 사람 그림을 뺐다(결재선은 문서를 열면 보인다). */
    View row() {
        LinearLayout r = Ui.vbox(this);
        int p = Ui.dp(this, 16);
        r.setPadding(p, Ui.dp(this, 13), p, Ui.dp(this, 13));
        LinearLayout h = Ui.hbox(this);
        TextView t = Ui.one(this, "", 16, Ui.TEXT, true);
        t.setId(3);
        h.addView(t, Ui.weight(1));
        TextView d = Ui.one(this, "", 12.5f, Ui.MUTE, false);
        d.setId(1);
        d.setPadding(Ui.dp(this, 10), 0, 0, 0);
        h.addView(d);
        r.addView(h, Ui.fillW());
        LinearLayout h2 = Ui.hbox(this);
        h2.setPadding(0, Ui.dp(this, 4), 0, 0);
        TextView k = Ui.one(this, "", 13, Ui.MUTE, false);
        k.setId(2);
        h2.addView(k, Ui.weight(1));
        TextView st = Ui.one(this, "", 13, Ui.TEXT, false);
        st.setId(4);
        st.setPadding(Ui.dp(this, 10), 0, 0, 0);
        h2.addView(st);
        r.addView(h2, Ui.fillW());
        TextView ln = Ui.one(this, "", 13, Ui.MUTE, false);
        ln.setId(5);
        ln.setPadding(0, Ui.dp(this, 3), 0, 0);
        r.addView(ln);
        return r;
    }

    static String shortDate(String at) {
        if (at == null || at.length() < 10) return "";
        String today = new java.text.SimpleDateFormat("yyyy-MM-dd", java.util.Locale.KOREA).format(new java.util.Date());
        if (at.startsWith(today) && at.length() >= 16) return at.substring(11, 16);
        if (at.substring(0, 4).equals(today.substring(0, 4))) return at.substring(5, 10).replace('-', '.');
        return at.substring(2, 10).replace('-', '.');
    }

    void bindRow(View v, JSONObject o, int pos) {
        Rows.rowBg(v, pos == rows.selected);
        String status = Api.s(o, "status");
        String state = Api.s(o, "state");      //  찾기 결과는 state(ing·done·reject·back)로 온다
        if (status.isEmpty()) status = "done".equals(state) ? "approved" : "reject".equals(state) ? "rejected" : "back".equals(state) ? "back" : "wait";
        if ("cancel".equals(state)) status = "cancel";
        boolean mineTab = "mine".equals(tab);
        String kind = Api.s(o, "kind_label").isEmpty() ? Api.s(o, "kind") : Api.s(o, "kind_label");
        String by = Api.s(o, "created_by").isEmpty() ? Api.s(o, "drafter_name") : Api.s(o, "created_by");
        ((TextView) v.findViewById(3)).setText(Ui.clean(Api.s(o, "title")));
        ((TextView) v.findViewById(1)).setText(shortDate(Api.s(o, "created_at")));
        ((TextView) v.findViewById(2)).setText(ItemsActivity.join("  |  ", kind, by, Api.s(o, "doc_no")));
        TextView st = v.findViewById(4);
        st.setTypeface(android.graphics.Typeface.DEFAULT, android.graphics.Typeface.NORMAL);
        double amt = Api.n(o, "amount");
        if (mineTab) {
            st.setText(amt > 0 ? Ui.won(amt) : "");
            st.setTextColor(Ui.TEXT);
        } else if ("back".equals(status)) {
            st.setText("보완 요청");
            st.setTextColor(Ui.ORANGE);
        } else if ("approved".equals(status)) {
            st.setText("완료");
            st.setTextColor(Ui.GREEN);
        } else if ("cancel".equals(status)) {
            st.setText("회수");
            st.setTextColor(Ui.MUTE);
        } else if ("rejected".equals(status)) {
            st.setText("반려");
            st.setTextColor(Ui.RED);
        } else {
            JSONObject nx = o.optJSONObject("next");
            st.setText(nx != null && !Api.s(nx, "who").isEmpty() ? Api.s(nx, "who") + " 결재 중" : "결재 중");
            st.setTextColor(Ui.ACC);
        }
        st.setVisibility(st.getText().length() == 0 ? View.GONE : View.VISIBLE);
        TextView l5 = v.findViewById(5);
        String snip = Ui.clean(Api.s(o, "snip"));
        l5.setText(snip);
        l5.setVisibility(snip.isEmpty() ? View.GONE : View.VISIBLE);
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
        if (id < 0) {
            run(() -> Api.get("/api/appr/doc/" + (-id)), j -> {
                if (openId != id) return;
                split.show(poView(j, -id));
                if (!split.wide) setTitles("발주 결재", Api.s(j.optJSONObject("po"), "po_no"));
            });
            return;
        }
        run(() -> Api.get("/api/appr/" + id), j -> {
            if (openId != id) return;
            split.show(docView(j));
            JSONObject d = j.optJSONObject("doc");
            if (!split.wide) setTitles("결재 문서", Api.s(d, "doc_no"));
        });
    }

    static String h(String s) {
        return s == null ? "" : s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\"", "&quot;");
    }

    static String tagH(String label, String fg, String bg) {
        return "<span class=hk-t style=\"color:" + fg + ";background:" + bg + "\">" + h(label) + "</span>";
    }

    /** 머리(상태·제목·결재선·의견) + 첨부 — 문서 종이 맨 위에 끼워 넣을 HTML */
    String headHtml(JSONObject j, int id, boolean myTurn) {
        JSONObject d = j.optJSONObject("doc");
        StringBuilder b = new StringBuilder("<div id=hk-head>");
        String state = Api.s(d, "state");
        b.append("<div class=hk-row>");
        if (myTurn) b.append(tagH("내 차례", "#DC2626", "#FEF2F2"));
        else if ("done".equals(state)) b.append(tagH("결재 완료", "#15803D", "#F0FDF4"));
        else if ("reject".equals(state)) b.append(tagH("반려", "#DC2626", "#FEF2F2"));
        else if ("back".equals(state)) b.append(tagH("보완 요청", "#C2410C", "#FFF7ED"));
        else if ("ing".equals(state)) b.append(tagH("결재 중", "#1E5BB8", "#EEF3FD"));
        else b.append(tagH(state, "#6B7280", "#F4F6FA"));
        if (d != null && d.optInt("urgent") > 0) b.append(tagH("긴급", "#DC2626", "#FEF2F2"));
        b.append("<span class=hk-m>").append(h(ItemsActivity.join(" · ", Api.s(d, "kind_label"), Api.s(d, "doc_no")))).append("</span></div>");
        b.append("<div class=hk-title>").append(h(Api.s(d, "title"))).append("</div>");
        b.append("<div class=hk-m>👤 ").append(h(Api.s(d, "drafter_name").isEmpty() ? Api.s(d, "drafter") : Api.s(d, "drafter_name")))
                .append(" · ").append(h(Api.s(d, "created_at"))).append("</div>");
        if (Api.n(d, "amount") > 0) b.append("<div class=hk-amt>💰 ").append(h(Ui.won(Api.n(d, "amount")))).append("</div>");
        if ("back".equals(state) && !Api.s(d, "back_why").isEmpty())
            b.append("<div class=hk-back>↩ 보완 요청 — ").append(h(Api.s(d, "back_name"))).append(": ").append(h(Api.s(d, "back_why"))).append("</div>");
        JSONArray steps = Api.arr(j, "steps");
        StringBuilder line = new StringBuilder(), notes = new StringBuilder();
        for (int i = 0; i < steps.length(); i++) {
            JSONObject x = steps.optJSONObject(i);
            String role = Api.s(x, "role");
            if ("작성".equals(role)) continue;
            String st = Api.s(x, "state");
            String nm = Api.s(x, "name").isEmpty() ? Api.s(x, "username") : Api.s(x, "name");
            String lab;
            if ("ok".equals(st)) lab = tagH("✓ " + role + " " + nm, "#15803D", "#F0FDF4");
            else if ("reject".equals(st)) lab = tagH("✕ " + role + " " + nm, "#DC2626", "#FEF2F2");
            else if ("back".equals(st)) lab = tagH("↩ " + role + " " + nm, "#C2410C", "#FFF7ED");
            else if (x.optBoolean("now")) lab = tagH("● " + role + " " + nm, "#FFFFFF", "#1E5BB8");
            else if ("참조".equals(role)) lab = tagH("👁 " + role + " " + nm, "#6A4FB3", "#F3F0FB");
            else lab = tagH("○ " + role + " " + nm, "#6B7280", "#F4F6FA");
            line.append(lab);
            if (!Api.s(x, "comment").isEmpty()) {
                String at = Api.s(x, "acted_at");
                notes.append("<div class=hk-note><b>").append(h(nm)).append("</b>").append(at.length() >= 16 ? " (" + h(at.substring(5, 16)) + ")" : "")
                        .append(" — ").append(h(Api.s(x, "comment"))).append("</div>");
            }
        }
        if (line.length() > 0) b.append("<div class=hk-line>").append(line).append("</div>");
        if (notes.length() > 0) b.append("<div class=hk-box><div class=hk-h>💬 결재 의견</div>").append(notes).append("</div>");
        Map<String, String> files = filesOf(Api.s(j, "body"));
        if (!files.isEmpty()) {
            b.append("<div class=hk-box><div class=hk-h>📎 첨부 ").append(files.size()).append("개</div>");
            for (Map.Entry<String, String> f : files.entrySet())
                b.append("<a class=hk-file href=\"").append(h(f.getKey())).append("\">📄 ").append(h(f.getValue())).append("</a>");
            b.append("</div>");
        }
        b.append("<div class=hk-paper><span>📄 문서</span><a href=\"hanil:big\">🔍 크게 보기</a></div></div>");
        return b.toString();
    }

    static final String HEAD_CSS = ".noprint,.ppbar{display:none!important}html,body{background:#fff!important}"
            + "#hk-head{font-family:sans-serif;font-size:15px;color:#111827;line-height:1.5;padding:12px 12px 0;margin:0 0 10px;background:#F5F6F8;text-align:left}"
            + "#hk-head *{box-sizing:border-box}.hk-row{display:flex;flex-wrap:wrap;gap:6px;align-items:center}"
            + ".hk-t{display:inline-block;border-radius:3px;padding:2px 8px;font-size:12.5px;font-weight:700;margin:0 6px 6px 0}"
            + ".hk-m{color:#6B7280;font-size:13.5px}.hk-title{font-size:19px;font-weight:800;color:#14181F;margin:6px 0 2px}"
            + ".hk-amt{font-weight:700;margin-top:2px}.hk-back{color:#C2410C;font-weight:700;margin-top:6px}.hk-line{margin-top:10px}"
            + ".hk-box{background:#fff;border:1px solid #E1E4E8;border-radius:4px;padding:10px 12px;margin-top:10px}"
            + ".hk-h{font-weight:800;color:#14181F;margin-bottom:4px}.hk-note{margin-top:6px;font-size:14px}"
            + ".hk-file{display:block;padding:10px 0;border-top:1px solid #E3E8F0;color:#1E5BB8;text-decoration:none}"
            + ".hk-paper{display:flex;justify-content:space-between;align-items:center;padding:14px 2px 10px;font-weight:800;color:#14181F}"
            + ".hk-paper a{font-weight:600;font-size:14px;color:#1E5BB8;text-decoration:none;border:1px solid #E1E4E8;background:#fff;border-radius:4px;padding:5px 12px}";

    /*  📐 2026-12-26 사용자 「결재 문서 확인할 때 한 화면에 자동으로 맞춰 줘」
     *   ⚠ 종이는 A4 폭(약 800px)이라 폰에서는 오른쪽이 잘려 옆으로 밀어야 했다.
     *   ⭐ 다 불러온 뒤 종이 폭을 재서 화면보다 넓으면 **종이만** 화면 폭에 맞게 줄인다(위 머리 글씨 크기는 그대로).
     *     손가락으로 벌려 키우는 것은 그대로 되고, 「크게 보기」는 원래 크기 종이를 연다.
     *     그림·글꼴이 늦게 와 폭이 바뀔 수 있어 조금 뒤에 한 번 더, 화면을 돌리면 다시 맞춘다. */
    static final String FIT_JS = "(function(){"
            + "var m=document.querySelector('meta[name=viewport]');if(!m){m=document.createElement('meta');m.name='viewport';(document.head||document.documentElement).appendChild(m);}"
            + "m.content='width=device-width,initial-scale=1,maximum-scale=5,user-scalable=yes';"
            + "function fit(){var b=document.body,de=document.documentElement;if(!b)return;var W=de.clientWidth||window.innerWidth;de.style.overflowX='';"
            + "var ks=[].slice.call(b.children).filter(function(e){if(e.id==='hk-head'||/^(SCRIPT|STYLE|LINK)$/.test(e.tagName))return false;var cs=getComputedStyle(e);return cs.position!=='fixed'&&cs.position!=='absolute'&&cs.display!=='none';});"
            + "ks.forEach(function(e){e.style.zoom='';});var z=1;"
            + "for(var i=0;i<5;i++){var sw=de.scrollWidth;if(sw<=W+2)break;z=z*(W-2)/sw;if(z<0.25){z=0.25;}ks.forEach(function(e){e.style.zoom=z;});if(z<=0.25)break;}"
            + "de.style.overflowX='hidden';b.style.margin='0';}"
            + "fit();setTimeout(fit,400);setTimeout(fit,1500);window.addEventListener('resize',fit);})()";

    /*  📜 2026-12-21 사용자 「긴 문서는 다 안 보여」 → 「올리면 바로 아래로 내려가 볼 수가 없어」
     *   ⚠⚠ 문서(WebView)를 바깥 ScrollView 안에 두면 **두 스크롤이 손가락을 다툰다** — 고정 높이면 아랫부분이 안 보이고,
     *     내용만큼 늘리면 높이가 바뀔 때마다 화면이 튄다. 두 번 다 실패했다.
     *   ⭐ 그래서 **스크롤을 하나로**: 머리(상태·제목·결재선·의견·첨부)를 문서 종이 맨 위에 HTML 로 끼워 넣고,
     *     WebView 하나가 화면을 채워 혼자 내려간다. 아래 「반려 · 보완 요청 · 승인」만 앱 단추로 고정. */
    @SuppressLint("SetJavaScriptEnabled")
    View docView(JSONObject j) {
        JSONObject d = j.optJSONObject("doc");
        int id = d == null ? 0 : d.optInt("id");
        boolean myTurn = j.optBoolean("my_turn");
        LinearLayout outer = Ui.vbox(this);
        final String head = Ui.stripPict(headHtml(j, id, myTurn));
        WebView wv = paperView(head, "/api/appr/" + id + "/print");
        outer.addView(wv, new LinearLayout.LayoutParams(-1, 0, 1f));

        // 내 차례면 아래에 큰 단추
        if (myTurn) {
            LinearLayout ab = Ui.hbox(this);
            ab.setBackgroundColor(Ui.CARD);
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

    @SuppressLint("SetJavaScriptEnabled")
    WebView paperView(final String head, final String printPath) {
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
                String u = req.getUrl().toString();
                if (u.startsWith("hanil:big")) {
                    openWeb(printPath);
                    return true;
                }
                //  종이 안 링크(첨부 등)는 앱의 파일 열기로
                String path = u.startsWith(Api.base) ? u.substring(Api.base.length()) : u;
                if (path.startsWith("/")) openFile(path, Api.dec(path.substring(path.lastIndexOf('/') + 1).replaceAll("\\?.*$", "")));
                else if (u.startsWith("http")) FileViewActivity.openUrl(ApprActivity.this, u);
                return true;
            }

            //  🐞 종이를 못 받으면(권한·접속 제한·포털 오류) 흰 화면 대신 까닭을 보인다 — 「화면이 안 나와」
            @Override
            public void onReceivedHttpError(WebView view, WebResourceRequest req, android.webkit.WebResourceResponse res) {
                if (!req.isForMainFrame()) return;
                int c = res.getStatusCode();
                view.loadDataWithBaseURL(Api.base, "<html><body style='font-family:sans-serif;padding:16px'><p style='color:#DC2626;font-weight:700'>문서 종이를 불러오지 못했습니다 (" + c + ")</p>"
                        + "<p style='color:#6B7280'>" + (c == 403 ? "이 문서를 볼 권한이 없거나, 포털 보안 설정(접속 위치 제한)에 막혔습니다." : c == 404 ? "포털에 이 문서가 없습니다." : "포털이 잠시 대답하지 못했습니다. 위 ⟳ 로 다시 해 보세요.") + "</p></body></html>", "text/html", "utf-8", null);
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest req, android.webkit.WebResourceError err) {
                if (!req.isForMainFrame()) return;
                view.loadDataWithBaseURL(Api.base, "<html><body style='font-family:sans-serif;padding:16px'><p style='color:#DC2626;font-weight:700'>문서 종이를 불러오지 못했습니다</p><p style='color:#6B7280'>"
                        + h(String.valueOf(err.getDescription())) + " — 인터넷·와이파이를 확인하고 위 ⟳ 로 다시 해 보세요.</p></body></html>", "text/html", "utf-8", null);
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                String js = "(function(){if(document.getElementById('hk-head'))return;"
                        + "var s=document.createElement('style');s.textContent=" + JSONObject.quote(HEAD_CSS) + ";(document.head||document.documentElement).appendChild(s);"
                        + "var d=document.createElement('div');d.innerHTML=" + JSONObject.quote(head) + ";"
                        + "var b=document.body;if(b)b.insertBefore(d.firstChild,b.firstChild);})()";
                view.evaluateJavascript(js, null);
                view.evaluateJavascript(FIT_JS, null);
            }
        });
        wv.loadUrl(Api.url(printPath));
        return wv;
    }

    // ══════════════ 📦 발주 결재(구매 발주서) ══════════════
    View poView(JSONObject j, int poId) {
        JSONObject po = j.optJSONObject("po");
        boolean myTurn = j.optBoolean("my_turn");
        String st = Api.s(po, "appr_state");
        StringBuilder b = new StringBuilder("<div id=hk-head><div class=hk-row>");
        if (myTurn) b.append(tagH("내 차례", "#DC2626", "#FEF2F2"));
        else if ("rej".equals(st) || "reject".equals(st)) b.append(tagH("반려", "#DC2626", "#FEF2F2"));
        else if ("wait".equals(st)) b.append(tagH("결재 중", "#1E5BB8", "#EEF3FD"));
        else b.append(tagH("결재 완료", "#15803D", "#F0FDF4"));
        b.append("<span class=hk-m>").append(h(ItemsActivity.join(" · ", "발주 결재", Api.s(po, "po_no")))).append("</span></div>");
        b.append("<div class=hk-title>").append(h(Api.s(po, "vendor"))).append(" 발주서</div>");
        b.append("<div class=hk-m>👤 ").append(h(Api.s(po, "created_by"))).append(" · 발주 ").append(h(Api.s(po, "po_date")))
                .append(Api.s(po, "due_date").isEmpty() ? "" : " · 납기 " + h(Api.s(po, "due_date"))).append("</div>");
        if (Api.n(j, "total") > 0) b.append("<div class=hk-amt>💰 ").append(h(Ui.won(Api.n(j, "total")))).append(" <span class=hk-m>(공급가 ")
                .append(h(Ui.won(Api.n(j, "supply")))).append(" + 부가세 ").append(h(Ui.won(Api.n(j, "vat")))).append(")</span></div>");
        StringBuilder line = new StringBuilder(), notes = new StringBuilder();
        JSONArray ln = Api.arr(j, "line");
        boolean nowShown = false;
        for (int i = 0; i < ln.length(); i++) {
            JSONObject x = ln.optJSONObject(i);
            String s2 = Api.s(x, "state"), nm = Api.s(x, "name"), role = Api.s(x, "role");
            if ("ok".equals(s2)) line.append(tagH("✓ " + role + " " + nm, "#15803D", "#F0FDF4"));
            else if ("rej".equals(s2) || "reject".equals(s2)) line.append(tagH("✕ " + role + " " + nm, "#DC2626", "#FEF2F2"));
            else if (!nowShown && "wait".equals(st)) { nowShown = true; line.append(tagH("● " + role + " " + nm, "#FFFFFF", "#1E5BB8")); }
            else line.append(tagH("○ " + role + " " + nm, "#6B7280", "#F4F6FA"));
            if (!Api.s(x, "memo").isEmpty()) notes.append("<div class=hk-note><b>").append(h(nm)).append("</b> — ").append(h(Api.s(x, "memo"))).append("</div>");
        }
        if (line.length() > 0) b.append("<div class=hk-line>").append(line).append("</div>");
        if (notes.length() > 0) b.append("<div class=hk-box><div class=hk-h>💬 결재 의견</div>").append(notes).append("</div>");
        if (!Api.s(po, "memo").isEmpty()) b.append("<div class=hk-box><div class=hk-h>📝 메모</div>").append(h(Api.s(po, "memo"))).append("</div>");
        JSONArray it = Api.arr(j, "items");
        if (it.length() > 0) {
            b.append("<div class=hk-box><div class=hk-h>📦 품목 ").append(it.length()).append("개</div>");
            for (int i = 0; i < it.length(); i++) {
                JSONObject x = it.optJSONObject(i);
                double q = x.optDouble("qty", 0), pr = x.optDouble("price", 0);
                b.append("<div class=hk-note><b>").append(h(ItemsActivity.join(" ", Api.s(x, "part_no"), Api.s(x, "part_name")))).append("</b>")
                        .append(Api.s(x, "spec").isEmpty() ? "" : " <span class=hk-m>" + h(Api.s(x, "spec")) + "</span>")
                        .append("<br><span class=hk-m>").append(h(Ui.num(q) + Api.s(x, "unit") + " × " + Ui.won(pr) + " = " + Ui.won(Math.round(q * pr)))).append("</span></div>");
            }
            b.append("</div>");
        }
        b.append("<div class=hk-paper><span>📄 발주서</span><a href=\"hanil:big\">🔍 크게 보기</a></div></div>");
        LinearLayout outer = Ui.vbox(this);
        outer.addView(paperView(Ui.stripPict(b.toString()), "/po/print/" + poId), new LinearLayout.LayoutParams(-1, 0, 1f));
        if (myTurn) {
            LinearLayout ab = Ui.hbox(this);
            ab.setBackgroundColor(Ui.CARD);
            int q = Ui.dp(this, 10);
            ab.setPadding(q, q, q, q);
            int bh = Ui.dp(this, 54);
            ab.addView(Ui.dangerButton(this, "반려", v -> act(-poId, "reject")), new LinearLayout.LayoutParams(0, bh, 1));
            TextView ok = Ui.button(this, "✓ 승인", true, v -> act(-poId, "ok"));
            ok.setTextSize(18);
            LinearLayout.LayoutParams lo = new LinearLayout.LayoutParams(0, bh, 2f);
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
        //  💬 2026-12-26 자주 쓰는 말 — 누르면 의견 칸에 들어간다(이어 붙이기 · 고쳐 쓰기 가능)
        String[] quick = "ok".equals(kind)
                ? new String[]{"확인했습니다", "이상 없습니다", "진행 바랍니다", "금액 확인했습니다"}
                : "reject".equals(kind)
                ? new String[]{"금액 재확인 바랍니다", "필요성이 부족합니다", "중복 요청입니다", "다음 달로 미뤄 주세요"}
                : new String[]{"견적서 첨부 바랍니다", "금액 재확인 바랍니다", "사유를 자세히 적어 주세요", "품번 · 수량 확인 바랍니다"};
        LinearLayout chips = new LinearLayout(this);
        for (String q : quick) {
            TextView c = Ui.chip(this, q, false);
            c.setOnClickListener(v -> {
                String cur = e.getText().toString().trim();
                e.setText(cur.isEmpty() ? q : cur + " " + q);
                e.setSelection(e.getText().length());
            });
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2);
            lp.rightMargin = Ui.dp(this, 6);
            chips.addView(c, lp);
        }
        LinearLayout box = Ui.vbox(this);
        box.addView(Ui.chipRow(this, chips), Ui.fillW());
        LinearLayout.LayoutParams elp = new LinearLayout.LayoutParams(-1, -2);
        elp.topMargin = Ui.dp(this, 8);
        box.addView(e, elp);
        FrameLayout w = new FrameLayout(this);
        int p = Ui.dp(this, 20);
        w.setPadding(p, Ui.dp(this, 8), p, 0);
        w.addView(box);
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

    /*  ✅ 2026-12-21 사용자 「결재 승인을 해도 같은 화면이 계속 나와」
     *   ⚠⚠ 예전엔 **승인하기 전에 받아 둔 목록**으로 다음 문서를 골랐다. 그래서
     *     ① 한 문서에 내 차례가 둘(검토·승인을 같은 사람이, 또는 다음 사람의 대결)이면 승인해도 그 문서가 그대로 「내 차례」 —
     *        목록으로 돌아가도 맨 위에 또 있어 「승인이 안 된다」로 보였다.
     *   ⭐ 이제 승인한 **뒤에** 포털에 다시 묻는다: 이 문서가 아직 내 차례인가 · 남은 내 차례 문서는 무엇인가.
     *     아직 내 차례면 「한 번 더」라고 분명히 말하고 그 문서를 새로 연다(다음 칸 이름과 함께). */
    void send(int id, String kind, String cm) {
        run(() -> {
            JSONObject r = id < 0
                    ? Api.post("/api/po/" + (-id) + "/appr-act", new JSONObject().put("ok", "ok".equals(kind)).put("memo", cm))
                    : Api.post("/api/appr/" + id + "/act", new JSONObject().put("act", kind).put("comment", cm));
            JSONObject out = new JSONObject().put("r", r);
            try { out.put("list", fetchList()); } catch (Exception ignore) { }
            try { out.put("doc", Api.get(id < 0 ? "/api/appr/doc/" + (-id) : "/api/appr/" + id)); } catch (Exception ignore) { }
            return out;
        }, o -> {
            feedback(true);
            JSONObject r = o.optJSONObject("r");
            String st = Api.s(r, "state");
            JSONObject doc = o.optJSONObject("doc");
            boolean still = doc != null && doc.optBoolean("my_turn");
            ChatWatch.apprSeen(this, id);
            JSONArray oldMine = Api.arr(list, "mine");
            if (o.optJSONObject("list") != null) list = o.optJSONObject("list");
            if (still) {
                String role = "";
                JSONArray steps = Api.arr(doc, "steps");
                for (int i = 0; i < steps.length(); i++) if (steps.optJSONObject(i).optBoolean("now")) role = Api.s(steps.optJSONObject(i), "role");
                alert("한 번 더 결재할 차례입니다", "승인은 됐습니다.\n그런데 이 문서에는 내가 결재할 칸이 하나 더 있습니다"
                        + (role.isEmpty() ? "" : " (「" + role + "」)") + ".\n아래 단추로 한 번 더 결재해 주세요.");
                openId = id;
                drawList();
                split.show(id < 0 ? poView(doc, -id) : docView(doc));
                return;
            }
            toast("ok".equals(kind) ? ("done".equals(st) ? "승인했습니다 — 결재가 끝났습니다" : "승인했습니다 — 다음 결재자에게 넘어갔습니다")
                    : "reject".equals(kind) ? "반려했습니다" : "보완 요청을 보냈습니다");
            //  다음 「내 차례」 문서 — **새로 받은 목록**에서, 원래 차례(이 문서 다음)를 먼저
            JSONArray mine = Api.arr(list, "mine");
            java.util.Set<Integer> now = new java.util.HashSet<>();
            for (int i = 0; i < mine.length(); i++) now.add(mine.optJSONObject(i).optInt("id"));
            now.remove(id);
            int next = 0;
            boolean after = false;
            for (int i = 0; i < oldMine.length() && next == 0; i++) {
                int x = oldMine.optJSONObject(i).optInt("id");
                if (after && now.contains(x)) next = x;
                if (x == id) after = true;
            }
            if (next == 0) for (int i = 0; i < mine.length(); i++) if (mine.optJSONObject(i).optInt("id") != id) { next = mine.optJSONObject(i).optInt("id"); break; }
            if (next != 0) {
                openDoc(next);
            } else {
                openId = 0;
                split.clear();
                drawList();
            }
        }, e -> {
            feedback(false);
            return false;
        });
    }
}
