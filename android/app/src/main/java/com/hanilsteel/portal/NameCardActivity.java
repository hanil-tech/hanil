package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   📇 명함 등록 — 받은 명함을 찍으면 포털 명함첩에 바로 들어간다
// ════════════════════════════════════════════════════════════════════
//   2026-12-24 사용자 「명함을 찍으면 우리 포털에 명함 등록하는 메뉴 있는데 거기에 자동으로 등록되게」
//   ⭐ 흐름: 📷 찍기(뒷면도 원하면 한 장 더) → 포털 명함첩에 올림(POST /api/namecard, 앞면 front · 뒷면 back)
//          → 포털 AI 가 글자를 읽음(POST /api/namecard/:id/read) → 읽은 칸을 보여 주고 고칠 것만 고쳐 「저장」
//          (POST /api/namecard/:id). 회사가 거래처와 맞으면 포털이 거래처 담당자로도 붙인다.
//   ⚠ 사진은 **찍는 순간 이미 명함첩에 들어가 있다** — 읽기가 실패하거나 저장을 안 눌러도 명함은 남는다
//     (포털이 뒤에서 한 번 더 읽어 빈칸을 채운다). 사람이 적은 칸은 포털이 덮지 않는다.
//   ⚠ 권한은 포털 「명함첩(namecard)」 권한 그대로 — 앱이 따로 정하지 않는다.

import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AlertDialog;
import androidx.core.content.FileProvider;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;

public class NameCardActivity extends BaseActivity {

    static final String[][] FIELDS = {{"name", "이름"}, {"company", "회사"}, {"title", "직함"}, {"dept", "부서"},
            {"mobile", "휴대폰"}, {"phone", "전화"}, {"email", "이메일"}, {"fax", "팩스"}, {"address", "주소"}, {"website", "홈페이지"},
            {"met_where", "받은 곳"}, {"memo", "메모"}};

    ActivityResultLauncher<Uri> camera;
    Uri shotUri;
    File front, back;
    boolean wantBack;
    CheckBox backBox;
    Rows rows;
    Split split;
    FrameLayout holder;
    View listView;
    String q = "";

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        setTitles("명함 등록", "찍으면 포털 명함첩에 바로 들어갑니다");
        addAction("⟳", v -> load());
        camera = registerForActivityResult(new ActivityResultContracts.TakePicture(), ok -> shot(ok != null && ok));

        LinearLayout col = Ui.vbox(this);
        LinearLayout top = Ui.vbox(this);
        int p = Ui.dp(this, 10);
        top.setPadding(p, p, p, Ui.dp(this, 6));
        TextView go = Ui.button(this, "📷 명함 찍기", true, v -> startShoot());
        go.setTextSize(19);
        top.addView(go, new LinearLayout.LayoutParams(-1, Ui.dp(this, 60)));
        backBox = new CheckBox(this);
        backBox.setText("뒷면도 찍기");
        backBox.setTextSize(14);
        top.addView(backBox);
        LinearLayout sr = Ui.hbox(this);
        EditText e = Ui.input(this, "이름 · 회사 · 전화번호로 찾기");
        e.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH);
        e.setOnEditorActionListener((v, id, ev) -> {
            q = e.getText().toString().trim();
            Ui.hideKeyboard(this);
            load();
            return true;
        });
        sr.addView(e, Ui.weight(1));
        TextView fb = Ui.button(this, "🔎 찾기", false, v -> {
            q = e.getText().toString().trim();
            Ui.hideKeyboard(this);
            load();
        });
        LinearLayout.LayoutParams fp = new LinearLayout.LayoutParams(-2, -2);
        fp.leftMargin = Ui.dp(this, 8);
        sr.addView(fb, fp);
        Ui.add(top, sr, 6);
        col.addView(top);

        rows = new Rows(new Rows.Binder() {
            public View make(android.content.Context c) {
                return Ui.vbox(c);
            }

            public void bind(View v, JSONObject o, int pos) {
                bindRow((LinearLayout) v, o, pos);
            }
        });
        rows.click = (o, pos) -> openCard(o);
        holder = new FrameLayout(this);
        listView = Rows.list(this, rows);
        holder.addView(listView);
        col.addView(holder, new LinearLayout.LayoutParams(-1, 0, 1f));
        split = new Split(col);
        setBody(split.box);
        load();
    }

    @Override
    boolean onBack() {
        return split.back();
    }

    void load() {
        run(() -> Api.get("/api/namecard" + (q.isEmpty() ? "" : "?q=" + Api.enc(q))), j -> {
            JSONArray a = Api.arr(j, "rows");
            List<JSONObject> l = new ArrayList<>();
            //  ⭐ 방금 올린 것이 위로 — 포털은 이름순이라 새 명함이 묻힌다
            for (int i = 0; i < a.length(); i++) l.add(a.optJSONObject(i));
            if (q.isEmpty()) l.sort((x, y) -> Api.s(y, "created_at").compareTo(Api.s(x, "created_at")));
            rows.set(l);
            setTitles("명함 등록", (q.isEmpty() ? "명함첩 " : "「" + q + "」 ") + l.size() + "장"
                    + (j.optInt("todo") > 0 && q.isEmpty() ? " · 이름 빈 것 " + j.optInt("todo") : ""));
            holder.removeAllViews();
            holder.addView(l.isEmpty() ? Ui.empty(this, "📇", q.isEmpty() ? "아직 명함이 없습니다" : "맞는 명함이 없습니다", "위 「📷 명함 찍기」로 올리세요") : listView);
        }, e -> {
            if (e.code == 403) {
                holder.removeAllViews();
                holder.addView(Ui.empty(this, "🔒", "명함첩 권한이 없습니다", "포털 관리자에게 「명함첩」 권한을 받아 주세요"));
                return true;
            }
            return false;
        });
    }

    void bindRow(LinearLayout v, JSONObject o, int pos) {
        v.removeAllViews();
        Rows.rowBg(v, pos == rows.selected);
        int p = Ui.dp(this, 12);
        v.setPadding(p, Ui.dp(this, 10), p, Ui.dp(this, 10));
        String nm = Api.s(o, "name");
        LinearLayout l1 = Ui.hbox(this);
        l1.addView(Ui.one(this, nm.isEmpty() ? "(이름 아직 없음)" : nm, 15.5f, nm.isEmpty() ? Ui.MUTE : Ui.TEXT, true), Ui.weight(1));
        if (!Api.s(o, "title").isEmpty()) l1.addView(Ui.one(this, Api.s(o, "title"), 13, Ui.MUTE, false));
        v.addView(l1);
        v.addView(Ui.one(this, ItemsActivity.join(" · ", Api.s(o, "company"), Api.s(o, "dept")), 14, Ui.TEXT, false));
        String ph = Api.s(o, "mobile").isEmpty() ? Api.s(o, "phone") : Api.s(o, "mobile");
        String at = Api.s(o, "created_at");
        v.addView(Ui.one(this, ItemsActivity.join(" · ", ph, at.length() >= 10 ? at.substring(0, 10) : at, Api.s(o, "created_by_name")), 12.5f, Ui.MUTE, false));
    }

    // ══════════════ 📷 찍기 → 올리기 → 읽기 ══════════════
    void startShoot() {
        front = null;
        back = null;
        wantBack = backBox.isChecked();
        launch("front");
    }

    String side;

    void launch(String s) {
        try {
            side = s;
            File dir = new File(getCacheDir(), "camera");
            dir.mkdirs();
            File f = new File(dir, "card-" + s + "-" + System.currentTimeMillis() + ".jpg");
            if ("front".equals(s)) front = f;
            else back = f;
            shotUri = FileProvider.getUriForFile(this, getPackageName() + ".files", f);
            if ("back".equals(s)) toast("이제 뒷면을 찍어 주세요");
            camera.launch(shotUri);
        } catch (Exception e) {
            alert("카메라를 열지 못했습니다", String.valueOf(e.getMessage()));
        }
    }

    void shot(boolean ok) {
        if (!ok) {
            if ("back".equals(side)) {          //  뒷면을 안 찍었으면 앞면만 올린다
                back = null;
                upload();
            }
            return;
        }
        if ("front".equals(side) && wantBack) {
            launch("back");
            return;
        }
        upload();
    }

    static byte[] shrink(File f) throws Exception {
        BitmapFactory.Options o = new BitmapFactory.Options();
        o.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(f.getAbsolutePath(), o);
        int s = 1;
        while (Math.max(o.outWidth, o.outHeight) / (s * 2) >= 1800) s *= 2;
        o = new BitmapFactory.Options();
        o.inSampleSize = s;
        Bitmap b = BitmapFactory.decodeFile(f.getAbsolutePath(), o);
        if (b == null) throw new Exception("사진을 읽지 못했습니다");
        //  찍은 방향(EXIF)대로 돌린다 — 옆으로 누운 명함은 글자 읽기가 틀린다
        try {
            android.media.ExifInterface ex = new android.media.ExifInterface(f.getAbsolutePath());
            int or = ex.getAttributeInt(android.media.ExifInterface.TAG_ORIENTATION, 1);
            int deg = or == 6 ? 90 : or == 3 ? 180 : or == 8 ? 270 : 0;
            if (deg != 0) {
                android.graphics.Matrix m = new android.graphics.Matrix();
                m.postRotate(deg);
                b = Bitmap.createBitmap(b, 0, 0, b.getWidth(), b.getHeight(), m, true);
            }
        } catch (Exception ignore) {
        }
        int max = 1600;
        if (Math.max(b.getWidth(), b.getHeight()) > max) {
            float k = (float) max / Math.max(b.getWidth(), b.getHeight());
            b = Bitmap.createScaledBitmap(b, Math.round(b.getWidth() * k), Math.round(b.getHeight() * k), true);
        }
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        b.compress(Bitmap.CompressFormat.JPEG, 86, out);
        return out.toByteArray();
    }

    void upload() {
        if (front == null) return;
        final File fr = front, bk = back;
        toast("명함을 올리고 글자를 읽는 중… (몇 초 걸립니다)");
        run(() -> {
            List<Api.Part> parts = new ArrayList<>();
            parts.add(new Api.Part("front", "card.jpg", "image/jpeg", shrink(fr)));
            if (bk != null && bk.length() > 0) parts.add(new Api.Part("back", "back.jpg", "image/jpeg", shrink(bk)));
            JSONObject r = Api.multipart("/api/namecard", new HashMap<>(), parts);
            int id = r.optInt("id");
            JSONObject out = new JSONObject().put("id", id);
            /*  🐞 2026-12-24 사용자 「왜 자동으로 인식이 안 되지? 그전에는 잘 됐는데」
             *   ⚠⚠ 포털은 사진을 돌려 가며 **최대 네 번** AI 에 묻는다 — 30초를 넘기기 쉽다. 예전엔 30초에서 끊어
             *     「못 읽었다」가 되고, 빈 칸으로 저장하면 그새 포털이 뒤에서 읽어 둔 것까지 **지웠다.**
             *   ⭐ 이제 2분까지 기다린다. 그래도 못 받으면 포털이 뒤에서 읽은 결과를 목록에서 찾아 온다. */
            try {
                JSONObject rd = Api.check(Api.send("POST", "/api/namecard/" + id + "/read", "application/json; charset=utf-8",
                        "{}".getBytes(java.nio.charset.StandardCharsets.UTF_8), 120000));
                out.put("data", rd.optJSONObject("data"));
            } catch (Exception e) {
                out.put("readErr", e instanceof java.net.SocketTimeoutException ? "포털이 오래 대답하지 않습니다" : e.getMessage());
                JSONObject bg = rowOf(id);
                if (bg != null && (!Api.s(bg, "name").isEmpty() || !Api.s(bg, "company").isEmpty())) {
                    out.put("data", bg);
                    out.remove("readErr");
                }
            }
            return out;
        }, o -> {
            int id = o.optInt("id");
            JSONObject d = o.optJSONObject("data");
            if (d == null) d = new JSONObject();
            String why = Api.s(o, "readErr");
            load();
            showForm(id, d, true, why.isEmpty() ? "✅ 명함첩에 올렸습니다. 읽은 글자를 확인하고 「저장」을 눌러 주세요."
                    : "✅ 명함첩에 올렸습니다. 글자는 못 읽었습니다(" + why + ") — 직접 적어 주세요. 포털이 뒤에서 한 번 더 읽어 빈칸을 채웁니다.");
        });
    }

    /*  🏢 2026-12-24 사용자 「올라가면 자동으로 인식해서 우리 거래처면 자동으로 거래처 담당자로 등록」
     *   ⭐ 회사 이름을 포털 「거래처 알아맞히기」(/api/custguess)에 묻는다 — 명부에 **있는 이름만** 돌려준다
     *     (정확히 같은 이름 · 사람이 전에 고쳐 준 이름 · 별칭 · (주)/주식회사 다듬기).
     *   ⭐ 맞는 거래처가 있을 때만 POST /api/namecard/:id/to-customer 로 **그 거래처**의 담당자에 넣는다.
     *   ⚠⚠ to-customer 는 없는 이름이면 **거래처를 새로 만든다** — 그래서 반드시 명부에서 찾은 이름만 보낸다.
     *     못 찾으면 아무것도 안 만들고 「명부에 없다」고만 말한다(거래처는 사람이 만든다).
     *   ⚠ 같은 사람(이름·번호)이 이미 담당자면 포털이 두 번 넣지 않는다. */
    static String linkVendor(int id, String company, String name, String already) {
        company = company == null ? "" : company.trim();
        if (company.isEmpty() || name == null || name.trim().isEmpty())
            return "🏢 이름과 회사가 있어야 거래처 담당자로 붙일 수 있습니다.";
        String hit = "";
        java.util.LinkedHashSet<String> tries = new java.util.LinkedHashSet<>();
        tries.add(company);
        String bare = company.replaceAll("\\(주\\)|\\(유\\)|㈜|주식회사|유한회사", "").trim();
        if (!bare.isEmpty()) {
            tries.add(bare);
            tries.add(bare + "(주)");
            tries.add("(주)" + bare);
            tries.add("주식회사 " + bare);
            tries.add(bare.replace(" ", ""));
        }
        for (String t : tries) {
            try {
                JSONObject g = Api.get("/api/custguess?name=" + Api.enc(t)).optJSONObject("guess");
                if (g != null && g.optBoolean("sure") && !g.optString("name").isEmpty()) {
                    hit = g.optString("name");
                    break;
                }
            } catch (Exception ignore) {
            }
        }
        if (hit.isEmpty()) {
            return already == null || already.isEmpty()
                    ? "🏢 「" + company + "」은(는) 거래처 명부에 없어 담당자로 붙이지 않았습니다.\n(새 거래처는 포털에서 먼저 등록해 주세요)"
                    : "🏢 거래처: " + already;
        }
        try {
            JSONObject r = Api.post("/api/namecard/" + id + "/to-customer", new JSONObject().put("vendor", hit));
            return r.optBoolean("added") ? "🏢 거래처 「" + hit + "」의 담당자로 등록했습니다." : "🏢 거래처 「" + hit + "」에 이미 담당자로 있습니다.";
        } catch (Exception e) {
            return "🏢 거래처 「" + hit + "」 담당자 등록은 못 했습니다 — " + e.getMessage();
        }
    }

    /** 명함 한 장의 지금 값 — 포털 목록에서(뒤에서 읽어 채운 것 확인용) */
    static JSONObject rowOf(int id) {
        try {
            JSONArray a = Api.arr(Api.get("/api/namecard"), "rows");
            for (int i = 0; i < a.length(); i++) if (a.optJSONObject(i).optInt("id") == id) return a.optJSONObject(i);
        } catch (Exception ignore) {
        }
        return null;
    }

    // ══════════════ 보기 · 고치기 ══════════════
    void openCard(JSONObject o) {
        showForm(o.optInt("id"), o, false, null);
    }

    void showForm(int id, JSONObject d, boolean fresh, String note) {
        ScrollView sv = new ScrollView(this);
        LinearLayout col = Ui.vbox(this);
        int p = Ui.dp(this, 12);
        col.setPadding(p, p, p, Ui.dp(this, 30));
        sv.addView(col);
        if (note != null) {
            LinearLayout nc = Ui.card(this);
            nc.setBackground(Ui.box(Ui.GREEN_BG, 12, Ui.GREEN, this));
            nc.addView(Ui.text(this, note, 14, Ui.TEXT, false));
            col.addView(nc, Ui.fillW());
        }
        ImageView img = new ImageView(this);
        img.setAdjustViewBounds(true);
        img.setScaleType(ImageView.ScaleType.FIT_CENTER);
        img.setOnClickListener(v -> FileViewActivity.open(this, "/api/namecard/" + id + "/img", "명함-" + id + ".jpg"));
        Ui.add(col, img, 8);
        Api.IO.execute(() -> {
            try {
                File f = Api.download(this, "/api/namecard/" + id + "/img", "nc-" + id + ".jpg");
                Bitmap bm = BitmapFactory.decodeFile(f.getAbsolutePath());
                if (bm != null) runOnUiThread(() -> img.setImageBitmap(bm));
            } catch (Exception ignore) {
            }
        });
        if (!Api.s(d, "vendor").isEmpty()) {
            TextView vt = Ui.text(this, "🏢 거래처 담당자: " + Api.s(d, "vendor"), 14.5f, Ui.GREEN, true);
            Ui.add(col, vt, 8);
        }
        LinearLayout c = Ui.card(this);
        HashMap<String, EditText> ins = new HashMap<>();
        for (String[] f : FIELDS) {
            TextView lab = Ui.mute(this, f[1]);
            lab.setPadding(0, Ui.dp(this, 8), 0, Ui.dp(this, 2));
            c.addView(lab);
            EditText e = Ui.input(this, f[1]);
            e.setText(Api.s(d, f[0]));
            if ("mobile".equals(f[0]) || "phone".equals(f[0]) || "fax".equals(f[0])) e.setInputType(android.text.InputType.TYPE_CLASS_PHONE);
            if ("email".equals(f[0])) e.setInputType(android.text.InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS | android.text.InputType.TYPE_CLASS_TEXT);
            if ("memo".equals(f[0]) || "address".equals(f[0])) {
                e.setSingleLine(false);
                e.setMinLines(2);
            }
            ins.put(f[0], e);
            c.addView(e, Ui.fillW());
        }
        Ui.add(col, c, 10);
        LinearLayout ab = Ui.hbox(this);
        String ph = Api.s(d, "mobile").isEmpty() ? Api.s(d, "phone") : Api.s(d, "mobile");
        if (!fresh && !ph.isEmpty()) {
            ab.addView(Ui.button(this, "📞 전화", false, v -> startActivity(new Intent(Intent.ACTION_DIAL, Uri.parse("tel:" + ph)))), Ui.weight(1));
        }
        TextView save = Ui.button(this, "💾 저장", true, v -> {
            JSONObject body = new JSONObject();
            try {
                //  ⚠ 처음부터 비어 있었고 그대로 빈 칸은 **안 보낸다** — 포털이 뒤에서 읽어 채운 값을 지우지 않게
                for (String[] f : FIELDS) {
                    String val = ins.get(f[0]).getText().toString().trim();
                    if (val.isEmpty() && Api.s(d, f[0]).isEmpty()) continue;
                    body.put(f[0], val);
                }
            } catch (Exception ignore) {
            }
            Ui.hideKeyboard(this);
            run(() -> {
                Api.post("/api/namecard/" + id, body);
                JSONObject now = rowOf(id);          //  저장한 뒤의 실제 값(뒤에서 채운 회사·이름 포함)으로 거래처를 찾는다
                String co = now != null ? Api.s(now, "company") : body.optString("company");
                String nm = now != null ? Api.s(now, "name") : body.optString("name");
                return linkVendor(id, co, nm, Api.s(d, "vendor"));
            }, msg -> {
                split.clear();
                load();
                new AlertDialog.Builder(this).setTitle("✅ 명함을 저장했습니다")
                        .setMessage("포털 명함첩에 들어갔습니다.\n\n" + msg + (fresh ? "\n\n명함을 한 장 더 찍을까요?" : ""))
                        .setPositiveButton(fresh ? "📷 한 장 더" : "확인", (x, w) -> { if (fresh) startShoot(); })
                        .setNegativeButton(fresh ? "끝" : null, null).show();
            });
        });
        LinearLayout.LayoutParams sp = new LinearLayout.LayoutParams(0, Ui.dp(this, 52), 2f);
        if (ab.getChildCount() > 0) sp.leftMargin = Ui.dp(this, 8);
        ab.addView(save, sp);
        Ui.add(col, ab, 12);
        split.show(sv);
        if (!split.wide) setTitles(fresh ? "새 명함 확인" : Api.s(d, "name").isEmpty() ? "명함" : Api.s(d, "name"), Api.s(d, "company"));
    }
}
