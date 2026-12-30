package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   ✍ 전자결재 작성 (2026-12-26 사용자 「전자결재 작성도 가능하게 하자」)
// ════════════════════════════════════════════════════════════════════
//   ① 서식 고르기 — 포털 서식 목록(/api/appr/forms) 그대로 · 분류별 · 찾기 · 최근 쓴 서식 먼저
//   ② 칸 채우기 — 서식의 칸(글 · 숫자 · 날짜 · 기간 · 고르기 · 체크 · 표 · 긴 글)을 폰 입력으로.
//      표는 줄마다 카드로 적고, 서식이 정한 셈(수량×단가=금액 · 합계)은 앱이 바로 채운다.
//   ③ 첨부 — 폰의 파일 · 사진 찍기 → /api/appr/file 로 올린 뒤 문서에 붙인다
//   ④ 결재선 — 내 기본 결재선(/api/appr/line)이 먼저 들어가 있고, 사람 더하기 · 빼기 · 역할 바꾸기
//   ⑤ 미리보기(/api/appr/preview — 포털이 그리는 그 종이) · 임시저장(draft) · 상신(POST /api/appr)
//   ⭐ 종이 모양은 포털이 만든다 — 앱은 값만 보낸다(PC 에서 쓴 것과 똑같은 문서가 된다).
//   ⚠ 사진 칸 · 출장비 계산 칸처럼 폰에서 못 채우는 칸은 「PC 포털에서」라고 알리고 건너뛴다(필수면 상신 때 포털이 알려 준다).

import android.app.AlertDialog;
import android.app.DatePickerDialog;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Bundle;
import android.provider.OpenableColumns;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.util.Base64;
import android.view.Gravity;
import android.view.View;
import android.webkit.WebView;
import android.widget.CheckBox;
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
import java.io.InputStream;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

public class ApprWriteActivity extends BaseActivity {

    FrameLayout holder;
    JSONArray forms = new JSONArray();
    List<String> recent = new ArrayList<>();
    Map<String, String> names = new HashMap<>();       //  username → 이름 직급
    JSONArray users = new JSONArray();

    //  쓰는 중
    JSONObject form;
    EditText titleE, bodyE;
    final Map<String, Getter> getters = new LinkedHashMap<>();
    final Map<String, EditText> numberBoxes = new HashMap<>();
    final Map<String, TableBox> tables = new HashMap<>();
    final List<JSONObject> files = new ArrayList<>();   //  {url, name}
    final List<JSONObject> line = new ArrayList<>();    //  {username, role}
    LinearLayout filesBox, lineBox;
    boolean dirty;

    ActivityResultLauncher<String[]> pickFile;
    ActivityResultLauncher<Uri> camera;
    Uri shotUri;

    interface Getter {
        String get();
    }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        setTitles("결재 작성", "서식 고르기");
        pickFile = registerForActivityResult(new ActivityResultContracts.OpenMultipleDocuments(), uris -> {
            if (uris != null) for (Uri u : uris) upload(u, false);
        });
        camera = registerForActivityResult(new ActivityResultContracts.TakePicture(), ok -> {
            if (ok != null && ok && shotUri != null) upload(shotUri, true);
        });
        holder = new FrameLayout(this);
        setBody(holder);
        loadAll();
    }

    @Override
    boolean onBack() {
        if (form != null) {
            if (dirty) {
                confirm("작성을 그만둘까요?", "적은 내용은 저장되지 않습니다.\n남겨 두려면 「임시저장」을 눌러 주세요.", "그만두기", () -> {
                    form = null;
                    dirty = false;
                    pickPage();
                });
            } else {
                form = null;
                pickPage();
            }
            return true;
        }
        return false;
    }

    void loadAll() {
        holder.removeAllViews();
        holder.addView(Ui.empty(this, "", "서식을 불러오는 중…", null));
        run(() -> {
            JSONObject f = Api.get("/api/appr/forms");
            JSONObject out = new JSONObject().put("forms", f);
            try {
                out.put("recent", Api.get("/api/appr/recent"));
            } catch (Exception ignore) {
            }
            try {
                out.put("users", Api.get("/api/appr/users"));
            } catch (Exception ignore) {
            }
            try {
                out.put("line", Api.get("/api/appr/line"));
            } catch (Exception ignore) {
            }
            return out;
        }, j -> {
            JSONArray rows = Api.arr(j.optJSONObject("forms"), "rows");
            forms = new JSONArray();
            for (int i = 0; i < rows.length(); i++) {
                JSONObject r = rows.optJSONObject(i);
                if (r != null && r.optInt("active", 1) == 1 && r.optBoolean("can_view", true)) forms.put(r);
            }
            recent.clear();
            JSONArray rc = Api.arr(j.optJSONObject("recent"), "rows");
            for (int i = 0; i < rc.length(); i++) {
                Object o = rc.opt(i);
                String k = o instanceof JSONObject ? ((JSONObject) o).optString("kind", ((JSONObject) o).optString("code")) : String.valueOf(o);
                if (!k.isEmpty() && !recent.contains(k)) recent.add(k);
            }
            users = Api.arr(j.optJSONObject("users"), "rows");
            for (int i = 0; i < users.length(); i++) {
                JSONObject u = users.optJSONObject(i);
                if (u != null) names.put(u.optString("username"), (u.optString("name") + " " + u.optString("title")).trim());
            }
            line.clear();
            JSONArray ln = Api.arr(j.optJSONObject("line"), "line");
            for (int i = 0; i < ln.length(); i++) {
                JSONObject x = ln.optJSONObject(i);
                if (x != null) line.add(step(x.optString("username"), x.optString("role", "승인")));
            }
            pickPage();
            String want = getIntent().getStringExtra("kind");
            if (want != null) {
                JSONObject f0 = formOf(want);
                if (f0 != null) editor(f0);
            }
        });
    }

    JSONObject formOf(String code) {
        for (int i = 0; i < forms.length(); i++) {
            JSONObject f = forms.optJSONObject(i);
            if (f != null && code.equals(f.optString("code"))) return f;
        }
        return null;
    }

    static JSONObject step(String u, String role) {
        try {
            return new JSONObject().put("username", u).put("role", role);
        } catch (Exception e) {
            return new JSONObject();
        }
    }

    // ══════════════ ① 서식 고르기 ══════════════
    void pickPage() {
        setTitles("결재 작성", "서식 고르기");
        LinearLayout col = Ui.vbox(this);
        int p = Ui.dp(this, 12);
        col.setPadding(p, p, p, 0);
        EditText q = Ui.input(this, "서식 찾기 (예: 지출, 휴가, 구매)");
        col.addView(q, Ui.fillW());
        ScrollView sv = new ScrollView(this);
        LinearLayout list = Ui.vbox(this);
        list.setPadding(0, Ui.dp(this, 8), 0, Ui.dp(this, 40));
        sv.addView(list);
        col.addView(sv, new LinearLayout.LayoutParams(-1, 0, 1f));
        Runnable draw = () -> drawForms(list, q.getText().toString().trim());
        q.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int a, int b, int c) {
            }

            public void onTextChanged(CharSequence s, int a, int b, int c) {
            }

            public void afterTextChanged(Editable s) {
                draw.run();
            }
        });
        draw.run();
        holder.removeAllViews();
        holder.addView(col);
    }

    void drawForms(LinearLayout list, String q) {
        list.removeAllViews();
        LinkedHashMap<String, List<JSONObject>> cats = new LinkedHashMap<>();
        if (q.isEmpty() && !recent.isEmpty()) {
            List<JSONObject> rf = new ArrayList<>();
            for (String k : recent) {
                JSONObject f = formOf(k);
                if (f != null && rf.size() < 6) rf.add(f);
            }
            if (!rf.isEmpty()) cats.put("최근 쓴 서식", rf);
        }
        for (int i = 0; i < forms.length(); i++) {
            JSONObject f = forms.optJSONObject(i);
            if (f == null) continue;
            String lb = f.optString("label");
            if (!q.isEmpty() && !lb.contains(q) && !f.optString("cat").contains(q)) continue;
            String cat = f.optString("cat", "기타");
            if (cat.isEmpty()) cat = "기타";
            if (!cats.containsKey(cat)) cats.put(cat, new ArrayList<>());
            cats.get(cat).add(f);
        }
        if (cats.isEmpty()) {
            list.addView(Ui.empty(this, "", q.isEmpty() ? "쓸 수 있는 서식이 없습니다" : "찾는 서식이 없습니다", null));
            return;
        }
        for (Map.Entry<String, List<JSONObject>> e : cats.entrySet()) {
            TextView h = Ui.one(this, e.getKey(), 13, Ui.MUTE, true);
            h.setPadding(Ui.dp(this, 4), Ui.dp(this, 12), 0, Ui.dp(this, 6));
            list.addView(h);
            LinearLayout card = Ui.vbox(this);
            card.setBackground(Ui.box(Ui.CARD, 8, Ui.LINE, this));
            boolean first = true;
            for (JSONObject f : e.getValue()) {
                if (!first) card.addView(Ui.line(this));
                first = false;
                LinearLayout r = Ui.hbox(this);
                r.setGravity(Gravity.CENTER_VERTICAL);
                r.setPadding(Ui.dp(this, 14), Ui.dp(this, 13), Ui.dp(this, 12), Ui.dp(this, 13));
                r.addView(Ui.one(this, Ui.clean(f.optString("label")), 15.5f, Ui.TEXT, false), new LinearLayout.LayoutParams(0, -2, 1f));
                r.addView(Ui.one(this, "›", 20, Ui.MUTE, false));
                Ui.pressable(r, Ui.CARD, 0, 0);
                r.setOnClickListener(v -> editor(f));
                card.addView(r, Ui.fillW());
            }
            list.addView(card, Ui.fillW());
        }
    }

    // ══════════════ ② 칸 채우기 ══════════════
    void editor(JSONObject f) {
        form = f;
        dirty = false;
        getters.clear();
        numberBoxes.clear();
        tables.clear();
        files.clear();
        setTitles(Ui.clean(f.optString("label")), "결재 작성");
        ScrollView sv = new ScrollView(this);
        sv.setFillViewport(true);
        LinearLayout pg = Ui.vbox(this);
        int p = Ui.dp(this, 12);
        pg.setPadding(p, p, p, Ui.dp(this, 24));
        sv.addView(pg);

        LinearLayout c = section(pg, null);
        titleE = Ui.input(this, "제목");
        titleE.setText(f.optString("label"));
        watch(titleE);
        field(c, "제목", true, titleE);

        JSONArray fs = f.optJSONArray("fields");
        LinearLayout cur = section(pg, "서식 내용");
        boolean anyField = false;
        if (fs != null) for (int i = 0; i < fs.length(); i++) {
            JSONObject d = fs.optJSONObject(i);
            if (d == null) continue;
            String label = d.optString("label"), key = d.optString("key", label), type = d.optString("type", "text");
            String bare = label.replaceAll("[\\s\\u3000]", "");
            if (bare.equals("제목") || bare.equals("문서제목")) continue;       //  위의 제목 칸이 맡는다
            anyField = true;
            boolean req = d.optBoolean("req");
            switch (type) {
                case "head":
                    cur = section(pg, label);
                    break;
                case "number": {
                    EditText e = Ui.number(this, "숫자", true);
                    watch(e);
                    numberBoxes.put(key, e);
                    getters.put(key, () -> e.getText().toString().replace(",", "").trim());
                    if (d.optJSONObject("sum") != null) e.setHint("표에서 저절로 더해집니다");
                    field(cur, label, req, e);
                    break;
                }
                case "date": {
                    TextView b = dateButton(null);
                    getters.put(key, () -> String.valueOf(b.getTag() == null ? "" : b.getTag()));
                    field(cur, label, req, b);
                    break;
                }
                case "period": {
                    LinearLayout row = Ui.hbox(this);
                    row.setGravity(Gravity.CENTER_VERTICAL);
                    TextView out = Ui.one(this, "", 12.5f, Ui.MUTE, false);
                    TextView d1 = dateButton(null), d2 = dateButton(null);
                    Runnable upd = () -> out.setText(periodText(tag(d1), tag(d2)));
                    d1.setOnClickListener(v -> pickDate(d1, upd));
                    d2.setOnClickListener(v -> pickDate(d2, upd));
                    row.addView(d1, new LinearLayout.LayoutParams(0, -2, 1f));
                    TextView til = Ui.one(this, "  ~  ", 15, Ui.MUTE, false);
                    row.addView(til);
                    row.addView(d2, new LinearLayout.LayoutParams(0, -2, 1f));
                    LinearLayout w = Ui.vbox(this);
                    w.addView(row, Ui.fillW());
                    w.addView(out);
                    getters.put(key, () -> periodText(tag(d1), tag(d2)));
                    field(cur, label, req, w);
                    break;
                }
                case "textarea": {
                    EditText e = Ui.input(this, "");
                    e.setSingleLine(false);
                    e.setMinLines(3);
                    e.setGravity(Gravity.TOP | Gravity.START);
                    e.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
                    watch(e);
                    getters.put(key, () -> e.getText().toString().trim());
                    field(cur, label, req, e);
                    break;
                }
                case "select": {
                    String[] opts = d.optString("opts").split("\\s*,\\s*");
                    TextView b = selectButton("고르기");
                    b.setOnClickListener(v -> new AlertDialog.Builder(this).setTitle(label)
                            .setItems(opts, (x, w) -> {
                                b.setTag(opts[w]);
                                b.setText(opts[w]);
                                b.setTextColor(Ui.TEXT);
                                dirty = true;
                            }).show());
                    getters.put(key, () -> b.getTag() == null ? "" : String.valueOf(b.getTag()));
                    field(cur, label, req, b);
                    break;
                }
                case "check": {
                    CheckBox cb = new CheckBox(this);
                    cb.setText(d.optString("hint", "해당하면 체크"));
                    cb.setTextColor(Ui.TEXT);
                    getters.put(key, () -> cb.isChecked() ? "예" : "아니오");
                    field(cur, label, req, cb);
                    break;
                }
                case "table": {
                    TableBox t = new TableBox(d);
                    tables.put(key, t);
                    getters.put(key, t::json);
                    field(cur, label, req, t.view);
                    break;
                }
                case "photo":
                case "tripcalc":
                    field(cur, label, false, Ui.text(this, "이 칸은 PC 포털에서 채워 주세요 (사진은 아래 「첨부」로 붙여도 됩니다)", 13, Ui.ORANGE, false));
                    break;
                default: {          //  text · route · pick(카드내역 · 통장) 등 — 글로 적는다
                    EditText e = Ui.input(this, "route".equals(type) ? "출발지 → 도착지" : "");
                    watch(e);
                    getters.put(key, () -> e.getText().toString().trim());
                    field(cur, label, req, e);
                }
            }
        }
        if (!anyField) ((View) cur).setVisibility(View.GONE);

        LinearLayout bc = section(pg, "추가 내용");
        bodyE = Ui.input(this, "적을 것이 있으면 (없어도 됩니다)");
        bodyE.setSingleLine(false);
        bodyE.setMinLines(4);
        bodyE.setGravity(Gravity.TOP | Gravity.START);
        bodyE.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        watch(bodyE);
        bc.addView(bodyE, Ui.fillW());

        LinearLayout fc = section(pg, "첨부");
        filesBox = Ui.vbox(this);
        fc.addView(filesBox, Ui.fillW());
        LinearLayout fb = Ui.hbox(this);
        fb.addView(Ui.button(this, "파일 고르기", false, v -> pickFile.launch(new String[]{"*/*"})), new LinearLayout.LayoutParams(0, -2, 1f));
        View sp = new View(this);
        fb.addView(sp, new LinearLayout.LayoutParams(Ui.dp(this, 8), 1));
        fb.addView(Ui.button(this, "사진 찍기", false, v -> shoot()), new LinearLayout.LayoutParams(0, -2, 1f));
        Ui.add(fc, fb, 8);
        drawFiles();

        LinearLayout lc = section(pg, "결재선");
        lineBox = Ui.vbox(this);
        lc.addView(lineBox, Ui.fillW());
        drawLine();

        LinearLayout btns = Ui.hbox(this);
        btns.addView(Ui.button(this, "미리보기", false, v -> preview()), new LinearLayout.LayoutParams(0, -2, 1f));
        View s1 = new View(this);
        btns.addView(s1, new LinearLayout.LayoutParams(Ui.dp(this, 8), 1));
        btns.addView(Ui.button(this, "임시저장", false, v -> submit(true)), new LinearLayout.LayoutParams(0, -2, 1f));
        Ui.add(pg, btns, 16);
        TextView go = Ui.button(this, "상신하기", true, v -> submit(false));
        Ui.add(pg, go, 8);

        holder.removeAllViews();
        holder.addView(sv);
    }

    LinearLayout section(LinearLayout pg, String title) {
        LinearLayout c = Ui.vbox(this);
        c.setBackground(Ui.box(Ui.CARD, 8, Ui.LINE, this));
        int p = Ui.dp(this, 14);
        c.setPadding(p, Ui.dp(this, 10), p, Ui.dp(this, 14));
        if (title != null) {
            TextView h = Ui.one(this, Ui.clean(title), 14.5f, Ui.TEXT, true);
            h.setPadding(0, Ui.dp(this, 2), 0, Ui.dp(this, 2));
            c.addView(h);
        }
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.topMargin = pg.getChildCount() == 0 ? 0 : Ui.dp(this, 10);
        pg.addView(c, lp);
        return c;
    }

    void field(LinearLayout parent, String label, boolean req, View input) {
        LinearLayout row = Ui.vbox(this);
        TextView l = Ui.one(this, Ui.clean(label) + (req ? "  *" : ""), 13, req ? Ui.TEXT : Ui.MUTE, req);
        l.setPadding(0, Ui.dp(this, 10), 0, Ui.dp(this, 5));
        row.addView(l);
        row.addView(input, Ui.fillW());
        parent.addView(row, Ui.fillW());
    }

    void watch(EditText e) {
        e.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int a, int b, int c) {
            }

            public void onTextChanged(CharSequence s, int a, int b, int c) {
            }

            public void afterTextChanged(Editable s) {
                dirty = true;
            }
        });
    }

    static String tag(TextView t) {
        return t.getTag() == null ? "" : String.valueOf(t.getTag());
    }

    TextView selectButton(String hint) {
        TextView b = Ui.one(this, hint, 15.5f, Ui.HINT, false);
        b.setGravity(Gravity.CENTER_VERTICAL);
        b.setMinHeight(Ui.dp(this, 46));
        int p = Ui.dp(this, 12);
        b.setPadding(p, 0, p, 0);
        Ui.pressable(b, Ui.CARD, 10, Ui.LINE);
        return b;
    }

    TextView dateButton(Runnable after) {
        TextView b = selectButton("날짜 고르기");
        b.setOnClickListener(v -> pickDate(b, after));
        return b;
    }

    void pickDate(TextView b, Runnable after) {
        Calendar c = Calendar.getInstance();
        String cur = tag(b);
        if (cur.matches("\\d{4}-\\d{2}-\\d{2}")) {
            c.set(Integer.parseInt(cur.substring(0, 4)), Integer.parseInt(cur.substring(5, 7)) - 1, Integer.parseInt(cur.substring(8, 10)));
        }
        new DatePickerDialog(this, (dp, y, m, d) -> {
            String v = String.format(Locale.US, "%04d-%02d-%02d", y, m + 1, d);
            b.setTag(v);
            b.setText(v);
            b.setTextColor(Ui.TEXT);
            dirty = true;
            if (after != null) after.run();
        }, c.get(Calendar.YEAR), c.get(Calendar.MONTH), c.get(Calendar.DAY_OF_MONTH)).show();
    }

    /** 포털 기간 칸과 같은 글: 「d1 ~ d2 (N일 M박)」 · 하루면 「d1 (1일)」 */
    static String periodText(String d1, String d2) {
        if (d1.isEmpty()) return "";
        if (d2.isEmpty() || d2.equals(d1)) return d1 + " (1일)";
        try {
            java.text.SimpleDateFormat f = new java.text.SimpleDateFormat("yyyy-MM-dd", Locale.US);
            f.setTimeZone(java.util.TimeZone.getTimeZone("UTC"));
            long n = (f.parse(d2).getTime() - f.parse(d1).getTime()) / 86_400_000L;
            if (n < 0) return "";
            return d1 + " ~ " + d2 + " (" + (n + 1) + "일 " + n + "박)";
        } catch (Exception e) {
            return d1 + " ~ " + d2;
        }
    }

    // ── 표 칸 — 줄마다 카드 ──────────────────────────────────
    class TableBox {
        final JSONObject def;
        final String[] cols;
        final LinearLayout view, rowsBox;
        final List<EditText[]> rows = new ArrayList<>();

        TableBox(JSONObject d) {
            def = d;
            JSONArray c = d.optJSONArray("cols");
            cols = new String[c == null ? 0 : c.length()];
            for (int i = 0; i < cols.length; i++) cols[i] = c.optString(i);
            view = Ui.vbox(ApprWriteActivity.this);
            rowsBox = Ui.vbox(ApprWriteActivity.this);
            view.addView(rowsBox, Ui.fillW());
            TextView add = Ui.button(ApprWriteActivity.this, "+ 줄 더하기", false, v -> addRow());
            Ui.add(view, add, 6);
            addRow();
        }

        void addRow() {
            if (rows.size() >= Math.max(def.optInt("rows", 30), 1)) {
                toast("이 표는 " + def.optInt("rows") + "줄까지입니다");
                return;
            }
            LinearLayout card = Ui.vbox(ApprWriteActivity.this);
            card.setBackground(Ui.box(Ui.BG, 8, 0, ApprWriteActivity.this));
            int p = Ui.dp(ApprWriteActivity.this, 10);
            card.setPadding(p, Ui.dp(ApprWriteActivity.this, 6), p, p);
            LinearLayout head = Ui.hbox(ApprWriteActivity.this);
            head.setGravity(Gravity.CENTER_VERTICAL);
            TextView no = Ui.one(ApprWriteActivity.this, (rows.size() + 1) + "번째 줄", 12.5f, Ui.MUTE, true);
            head.addView(no, new LinearLayout.LayoutParams(0, -2, 1f));
            TextView del = Ui.one(ApprWriteActivity.this, "빼기", 13, Ui.RED, false);
            del.setPadding(Ui.dp(ApprWriteActivity.this, 10), Ui.dp(ApprWriteActivity.this, 6), 0, Ui.dp(ApprWriteActivity.this, 6));
            head.addView(del);
            card.addView(head, Ui.fillW());
            EditText[] es = new EditText[cols.length];
            LinearLayout grid = null;
            for (int i = 0; i < cols.length; i++) {
                if (i % 2 == 0) {
                    grid = Ui.hbox(ApprWriteActivity.this);
                    card.addView(grid, Ui.fillW());
                }
                LinearLayout cell = Ui.vbox(ApprWriteActivity.this);
                cell.addView(Ui.one(ApprWriteActivity.this, cols[i], 12, Ui.MUTE, false));
                boolean num = cols[i].replaceAll("\\s", "").matches(".*(수량|단가|금액|합계|원|시간|일수|km|비용|인원).*");
                EditText e = num ? Ui.number(ApprWriteActivity.this, "", true) : Ui.input(ApprWriteActivity.this, "");
                watch(e);
                e.addTextChangedListener(new TextWatcher() {
                    public void beforeTextChanged(CharSequence s, int a, int b, int c) {
                    }

                    public void onTextChanged(CharSequence s, int a, int b, int c) {
                    }

                    public void afterTextChanged(Editable s) {
                        calc(es, e);
                    }
                });
                es[i] = e;
                cell.addView(e, Ui.fillW());
                LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, -2, 1f);
                lp.topMargin = Ui.dp(ApprWriteActivity.this, 4);
                if (i % 2 == 0) lp.rightMargin = Ui.dp(ApprWriteActivity.this, 6);
                grid.addView(cell, lp);
            }
            if (cols.length % 2 == 1 && grid != null) grid.addView(new View(ApprWriteActivity.this), new LinearLayout.LayoutParams(0, 1, 1f));
            rows.add(es);
            del.setOnClickListener(v -> {
                rows.remove(es);
                rowsBox.removeView(card);
                for (int i = 0; i < rowsBox.getChildCount(); i++) {
                    View h = ((LinearLayout) rowsBox.getChildAt(i)).getChildAt(0);
                    ((TextView) ((LinearLayout) h).getChildAt(0)).setText((i + 1) + "번째 줄");
                }
                sums();
            });
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
            lp.topMargin = rowsBox.getChildCount() == 0 ? Ui.dp(ApprWriteActivity.this, 2) : Ui.dp(ApprWriteActivity.this, 8);
            rowsBox.addView(card, lp);
        }

        int col(String name) {
            for (int i = 0; i < cols.length; i++) if (cols[i].equals(name)) return i;
            return -1;
        }

        /** 서식이 정한 셈(예: 금액 = 수량 × 단가) — 사람이 고치고 있는 칸은 건드리지 않는다 */
        void calc(EditText[] es, EditText editing) {
            JSONArray auto = def.optJSONArray("auto");
            if (auto != null) for (int k = 0; k < auto.length(); k++) {
                JSONObject a = auto.optJSONObject(k);
                if (a == null) continue;
                int t = col(a.optString("col"));
                JSONArray mul = a.optJSONArray("mul");
                if (t < 0 || mul == null || es[t] == editing) continue;
                double v = 1;
                boolean any = false;
                for (int m = 0; m < mul.length(); m++) {
                    int ci = col(mul.optString(m));
                    if (ci < 0) continue;
                    String s = es[ci].getText().toString().replace(",", "").trim();
                    if (s.isEmpty()) {
                        any = false;
                        break;
                    }
                    try {
                        v *= Double.parseDouble(s);
                        any = true;
                    } catch (Exception e) {
                        any = false;
                        break;
                    }
                }
                if (any) {
                    String nv = v == Math.rint(v) ? String.valueOf((long) v) : String.valueOf(Math.round(v * 100) / 100.0);
                    if (!nv.equals(es[t].getText().toString())) es[t].setText(nv);
                }
            }
            sums();
        }

        String json() {
            JSONArray out = new JSONArray();
            for (EditText[] es : rows) {
                JSONArray r = new JSONArray();
                boolean any = false;
                for (EditText e : es) {
                    String s = e.getText().toString().trim();
                    if (!s.isEmpty()) any = true;
                    r.put(s);
                }
                if (any) out.put(r);
            }
            return out.length() == 0 ? "" : out.toString();
        }
    }

    /** 합계 칸(sum: {table, col}) 을 표에서 더해 채운다 */
    void sums() {
        JSONArray fs = form == null ? null : form.optJSONArray("fields");
        if (fs == null) return;
        for (int i = 0; i < fs.length(); i++) {
            JSONObject d = fs.optJSONObject(i);
            JSONObject sum = d == null ? null : d.optJSONObject("sum");
            if (sum == null) continue;
            EditText box = numberBoxes.get(d.optString("key", d.optString("label")));
            TableBox t = tables.get(sum.optString("table"));
            if (box == null || t == null) continue;
            int ci = t.col(sum.optString("col"));
            if (ci < 0) continue;
            double s = 0;
            for (EditText[] es : t.rows) {
                try {
                    s += Double.parseDouble(es[ci].getText().toString().replace(",", "").trim());
                } catch (Exception ignore) {
                }
            }
            String nv = s == 0 ? "" : (s == Math.rint(s) ? String.valueOf((long) s) : String.valueOf(s));
            if (!nv.equals(box.getText().toString())) box.setText(nv);
        }
    }

    // ══════════════ ③ 첨부 ══════════════
    void shoot() {
        try {
            File dir = new File(getCacheDir(), "camera");
            dir.mkdirs();
            File f = new File(dir, "appr-" + System.currentTimeMillis() + ".jpg");
            shotUri = FileProvider.getUriForFile(this, getPackageName() + ".files", f);
            camera.launch(shotUri);
        } catch (Exception e) {
            alert("카메라를 열지 못했습니다", String.valueOf(e.getMessage()));
        }
    }

    void upload(Uri u, boolean photo) {
        run(() -> {
            String name = "file";
            String mime = getContentResolver().getType(u);
            if (photo) name = "사진-" + new java.text.SimpleDateFormat("MMdd-HHmmss", Locale.KOREA).format(new java.util.Date()) + ".jpg";
            else try (android.database.Cursor c = getContentResolver().query(u, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
                if (c != null && c.moveToFirst()) name = c.getString(0);
            }
            byte[] bytes;
            if (photo || (mime != null && mime.startsWith("image/") && !mime.contains("gif"))) {
                //  사진은 1600px · JPEG 로 줄여 올린다(결재 종이에 충분하고 빨리 올라간다)
                Bitmap b;
                try (InputStream in = getContentResolver().openInputStream(u)) {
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
                b.compress(Bitmap.CompressFormat.JPEG, 85, o);
                bytes = o.toByteArray();
                mime = "image/jpeg";
                if (!name.toLowerCase(Locale.ROOT).matches(".*\\.jpe?g$")) name = name.replaceAll("\\.[A-Za-z0-9]+$", "") + ".jpg";
            } else {
                try (InputStream in = getContentResolver().openInputStream(u)) {
                    ByteArrayOutputStream o = new ByteArrayOutputStream();
                    byte[] buf = new byte[65536];
                    int r;
                    long total = 0;
                    while ((r = in.read(buf)) > 0) {
                        total += r;
                        if (total > 40L * 1024 * 1024) throw new Exception("파일이 너무 큽니다 (40MB 까지)");
                        o.write(buf, 0, r);
                    }
                    bytes = o.toByteArray();
                }
            }
            String data = "data:" + (mime == null ? "application/octet-stream" : mime) + ";base64," + Base64.encodeToString(bytes, Base64.NO_WRAP);
            return Api.post("/api/appr/file", new JSONObject().put("name", name).put("data", data));
        }, j -> {
            try {
                files.add(new JSONObject().put("url", Api.s(j, "url")).put("name", Api.s(j, "name")));
            } catch (Exception ignore) {
            }
            dirty = true;
            drawFiles();
        });
    }

    void drawFiles() {
        if (filesBox == null) return;
        filesBox.removeAllViews();
        if (files.isEmpty()) {
            filesBox.addView(Ui.one(this, "붙인 파일이 없습니다", 13, Ui.MUTE, false));
            return;
        }
        for (JSONObject f : new ArrayList<>(files)) {
            LinearLayout r = Ui.hbox(this);
            r.setGravity(Gravity.CENTER_VERTICAL);
            r.setPadding(0, Ui.dp(this, 6), 0, Ui.dp(this, 6));
            r.addView(Ui.one(this, f.optString("name"), 14.5f, Ui.TEXT, false), new LinearLayout.LayoutParams(0, -2, 1f));
            TextView x = Ui.one(this, "빼기", 13, Ui.RED, false);
            x.setPadding(Ui.dp(this, 12), Ui.dp(this, 4), 0, Ui.dp(this, 4));
            x.setOnClickListener(v -> {
                files.remove(f);
                drawFiles();
            });
            r.addView(x);
            filesBox.addView(r, Ui.fillW());
        }
    }

    String filesHtml() {
        StringBuilder sb = new StringBuilder();
        for (JSONObject f : files) {
            if (sb.length() > 0) sb.append(" · ");
            sb.append("<a href=\"").append(esc(f.optString("url"))).append("\" target=\"_blank\" rel=\"noopener\">📎 ")
                    .append(esc(f.optString("name"))).append("</a>");
        }
        return sb.toString();
    }

    static String esc(String s) {
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\"", "&quot;");
    }

    // ══════════════ ④ 결재선 ══════════════
    static final String[] ROLES = {"검토", "합의", "승인", "참조"};

    void drawLine() {
        if (lineBox == null) return;
        lineBox.removeAllViews();
        if (line.isEmpty()) {
            lineBox.addView(Ui.text(this, "결재할 사람이 없습니다 — 아래 「사람 더하기」로 골라 주세요", 13, Ui.RED, false));
        }
        for (int i = 0; i < line.size(); i++) {
            JSONObject s = line.get(i);
            final int idx = i;
            LinearLayout r = Ui.hbox(this);
            r.setGravity(Gravity.CENTER_VERTICAL);
            r.setPadding(0, Ui.dp(this, 7), 0, Ui.dp(this, 7));
            TextView no = Ui.one(this, (i + 1) + "", 13, Ui.MUTE, false);
            no.setMinWidth(Ui.dp(this, 20));
            r.addView(no);
            String u = s.optString("username");
            String nm = names.containsKey(u) ? names.get(u) : u;
            r.addView(Ui.one(this, nm, 15, Ui.TEXT, false), new LinearLayout.LayoutParams(0, -2, 1f));
            TextView role = Ui.tag(this, s.optString("role", "승인"), Ui.ACC, Ui.ACC_BG);
            role.setOnClickListener(v -> new AlertDialog.Builder(this).setTitle(nm + " — 역할")
                    .setItems(ROLES, (d, w) -> {
                        try {
                            s.put("role", ROLES[w]);
                        } catch (Exception ignore) {
                        }
                        drawLine();
                    }).show());
            r.addView(role);
            if (i > 0) {
                TextView up = Ui.one(this, "↑", 16, Ui.MUTE, false);
                up.setPadding(Ui.dp(this, 12), 0, Ui.dp(this, 4), 0);
                up.setOnClickListener(v -> {
                    line.remove(idx);
                    line.add(idx - 1, s);
                    drawLine();
                });
                r.addView(up);
            }
            TextView x = Ui.one(this, "빼기", 13, Ui.RED, false);
            x.setPadding(Ui.dp(this, 10), Ui.dp(this, 4), 0, Ui.dp(this, 4));
            x.setOnClickListener(v -> {
                line.remove(idx);
                drawLine();
            });
            r.addView(x);
            lineBox.addView(r, Ui.fillW());
        }
        TextView add = Ui.button(this, "+ 사람 더하기", false, v -> addPerson());
        Ui.add(lineBox, add, 6);
        TextView hint = Ui.text(this, "역할을 누르면 검토 · 합의 · 승인 · 참조로 바꿉니다. 위에서부터 차례로 결재합니다.", 12, Ui.MUTE, false);
        Ui.add(lineBox, hint, 6);
    }

    void addPerson() {
        if (users.length() == 0) {
            alert("사람 목록이 없습니다", "포털에서 사람 목록을 받지 못했습니다. 잠시 뒤 다시 열어 주세요.");
            return;
        }
        EditText q = Ui.input(this, "이름 찾기");
        LinearLayout box = Ui.vbox(this);
        int p = Ui.dp(this, 20);
        box.setPadding(p, Ui.dp(this, 8), p, 0);
        box.addView(q, Ui.fillW());
        ScrollView sv = new ScrollView(this);
        LinearLayout list = Ui.vbox(this);
        sv.addView(list);
        box.addView(sv, new LinearLayout.LayoutParams(-1, Ui.dp(this, 320)));
        AlertDialog dlg = new AlertDialog.Builder(this).setTitle("결재할 사람").setView(box).setNegativeButton("닫기", null).create();
        Runnable draw = () -> {
            list.removeAllViews();
            String s = q.getText().toString().trim();
            for (int i = 0; i < users.length(); i++) {
                JSONObject u = users.optJSONObject(i);
                if (u == null) continue;
                String nm = (u.optString("name") + " " + u.optString("title")).trim();
                if (!s.isEmpty() && !nm.contains(s) && !u.optString("username").contains(s)) continue;
                TextView t = Ui.one(this, nm.isEmpty() ? u.optString("username") : nm, 15.5f, Ui.TEXT, false);
                t.setPadding(Ui.dp(this, 4), Ui.dp(this, 12), 0, Ui.dp(this, 12));
                t.setOnClickListener(v -> {
                    dlg.dismiss();
                    new AlertDialog.Builder(this).setTitle(nm + " — 역할").setItems(ROLES, (d, w) -> {
                        String un = u.optString("username");
                        for (JSONObject x : line) if (un.equals(x.optString("username")) && ROLES[w].equals(x.optString("role"))) return;
                        //  참조는 끝에, 결재는 참조 앞에
                        int at = line.size();
                        if (!"참조".equals(ROLES[w])) while (at > 0 && "참조".equals(line.get(at - 1).optString("role"))) at--;
                        line.add(at, step(un, ROLES[w]));
                        drawLine();
                    }).show();
                });
                list.addView(t, Ui.fillW());
            }
        };
        q.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int a, int b, int c) {
            }

            public void onTextChanged(CharSequence s, int a, int b, int c) {
            }

            public void afterTextChanged(Editable s) {
                draw.run();
            }
        });
        draw.run();
        dlg.show();
    }

    // ══════════════ ⑤ 미리보기 · 임시저장 · 상신 ══════════════
    JSONObject payload(boolean draft) throws Exception {
        JSONObject v = new JSONObject();
        for (Map.Entry<String, Getter> e : getters.entrySet()) {
            String s = e.getValue().get();
            if (s != null && !s.isEmpty()) v.put(e.getKey(), s);
        }
        JSONArray st = new JSONArray();
        for (JSONObject s : line) st.put(new JSONObject().put("username", s.optString("username")).put("role", s.optString("role", "승인")));
        JSONObject b = new JSONObject()
                .put("kind", form.optString("code"))
                .put("title", titleE.getText().toString().trim())
                .put("values", v)
                .put("body_text", bodyE.getText().toString().trim())
                .put("files", filesHtml())
                .put("steps", st);
        String ak = form.optString("amount_key");
        if (!ak.isEmpty() && v.has(ak)) {
            try {
                b.put("amount", Double.parseDouble(v.getString(ak).replace(",", "")));
            } catch (Exception ignore) {
            }
        }
        if (draft) b.put("draft", 1);
        return b;
    }

    boolean check(boolean draft) {
        if (titleE.getText().toString().trim().isEmpty()) {
            titleE.setError("제목을 적어 주세요");
            titleE.requestFocus();
            return false;
        }
        if (!draft && line.isEmpty()) {
            alert("결재선이 비었습니다", "「사람 더하기」로 결재할 사람을 골라 주세요.");
            return false;
        }
        if (!draft) {
            boolean act = false;
            for (JSONObject s : line) if (!"참조".equals(s.optString("role"))) act = true;
            if (!act && !"circ".equals(form.optString("code"))) {
                alert("결재할 사람이 없습니다", "참조만으로는 결재가 되지 않습니다. 검토 · 합의 · 승인 중 한 사람 이상 넣어 주세요.");
                return false;
            }
        }
        return true;
    }

    void preview() {
        if (!check(true)) return;
        JSONObject b;
        try {
            b = payload(false);
        } catch (Exception e) {
            toast(String.valueOf(e.getMessage()));
            return;
        }
        run(() -> Api.post("/api/appr/preview", b), j -> {
            WebView wv = new WebView(this);
            String html = "<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1,maximum-scale=5,user-scalable=yes'>"
                    + "<style>body{margin:8px;background:#fff;color:#111;font-family:sans-serif}" + Api.s(j, "wm_css") + "</style></head><body>"
                    + Api.s(j, "html") + "</body></html>";
            wv.getSettings().setBuiltInZoomControls(true);
            wv.getSettings().setDisplayZoomControls(false);
            wv.getSettings().setLoadWithOverviewMode(true);
            wv.getSettings().setUseWideViewPort(true);
            wv.loadDataWithBaseURL(Api.base + "/", html, "text/html", "UTF-8", null);
            JSONArray miss = j.optJSONArray("miss");
            StringBuilder ms = new StringBuilder();
            if (miss != null) for (int i = 0; i < miss.length(); i++) ms.append(i == 0 ? "" : ", ").append(miss.optString(i));
            AlertDialog.Builder ab = new AlertDialog.Builder(this)
                    .setTitle(ms.length() > 0 ? "필수 칸이 비었습니다: " + ms : "미리보기")
                    .setView(wv)
                    .setNegativeButton("돌아가 고치기", null);
            if (ms.length() == 0) ab.setPositiveButton("이대로 상신", (x, y) -> submit(false));
            AlertDialog d = ab.create();
            d.show();
            if (d.getWindow() != null) d.getWindow().setLayout(-1, (int) (getResources().getDisplayMetrics().heightPixels * 0.86));
        });
    }

    void submit(boolean draft) {
        if (!check(draft)) return;
        JSONObject b;
        try {
            b = payload(draft);
        } catch (Exception e) {
            toast(String.valueOf(e.getMessage()));
            return;
        }
        Runnable go = () -> run(() -> Api.post("/api/appr", b), j -> {
            dirty = false;
            Ui.hideKeyboard(this);
            String no = Api.s(j, "doc_no");
            if (draft) {
                toast("임시저장했습니다" + (no.isEmpty() ? "" : " · " + no) + "\n포털 전자결재 「임시문서」에서 이어 쓸 수 있습니다");
                return;
            }
            new AlertDialog.Builder(this).setTitle("상신했습니다")
                    .setMessage((no.isEmpty() ? "" : "문서번호 " + no + "\n\n") + "「결재 → 내가 올린」에서 진행을 볼 수 있습니다.")
                    .setPositiveButton("확인", (x, y) -> {
                        setResult(RESULT_OK);
                        finish();
                    })
                    .setCancelable(false).show();
        });
        if (draft) go.run();
        else {
            StringBuilder who = new StringBuilder();
            for (JSONObject s : line) {
                String u = s.optString("username");
                if (who.length() > 0) who.append(" → ");
                who.append(names.containsKey(u) ? names.get(u) : u).append("(").append(s.optString("role")).append(")");
            }
            confirm("상신할까요?", Ui.clean(form.optString("label")) + "\n「" + titleE.getText().toString().trim() + "」\n\n결재선: " + who, "상신", go);
        }
    }

    @Override
    void goTab(String key) {
        if (form != null && dirty) {
            confirm("작성을 그만둘까요?", "적은 내용은 저장되지 않습니다.", "그만두기", () -> {
                dirty = false;
                super.goTab(key);
            });
            return;
        }
        super.goTab(key);
    }
}
