package com.hanilsteel.portal;

// 🔑 로그인 — 아이디·비밀번호(로그인 유지 기본 켬). 2단계 확인 번호를 물으면 이어서 받는다.
//   ⭐ 로그인하면 쿠키가 WebView 와 같은 통에 들어가 포털 화면(결재·메신저)도 함께 로그인된다.

import android.content.Intent;
import android.graphics.Color;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

public class LoginActivity extends BaseActivity {

    EditText id, pw, code;
    CheckBox keep, bioBox;
    String pendId = "", pendPw = "";
    boolean viaBio;
    TextView bioBtn;
    TextView msg, go;
    LinearLayout step1, step2;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        bar.setBackgroundColor(Ui.BG);
        backV.setVisibility(View.GONE);
        getWindow().getDecorView();
        androidx.core.view.WindowCompat.getInsetsController(getWindow(), getWindow().getDecorView()).setAppearanceLightStatusBars(true);

        ScrollView sv = new ScrollView(this);
        sv.setFillViewport(true);
        LinearLayout col = Ui.vbox(this);
        col.setGravity(Gravity.CENTER_HORIZONTAL);
        int p = Ui.dp(this, 24);
        col.setPadding(p, Ui.dp(this, 20), p, p);
        sv.addView(col);

        ImageView logo = new ImageView(this);
        logo.setImageResource(R.drawable.splash_logo);
        col.addView(logo, new LinearLayout.LayoutParams(Ui.dp(this, 84), Ui.dp(this, 84)));
        TextView t = Ui.text(this, "한일특장 포털", 24, Ui.INK, true);
        t.setPadding(0, Ui.dp(this, 14), 0, 0);
        col.addView(t);
        TextView s = Ui.mute(this, "아이디와 비밀번호로 로그인하세요");
        s.setPadding(0, Ui.dp(this, 4), 0, Ui.dp(this, 22));
        col.addView(s);

        if (BioLogin.on(this)) {
            bioBtn = Ui.button(this, "🔐  지문 · 화면 잠금으로 로그인", true, v -> bio());
            bioBtn.setTextSize(17);
            bioBtn.setMinHeight(Ui.dp(this, 58));
            col.addView(bioBtn, new LinearLayout.LayoutParams(-1, -2));
            TextView who = Ui.mute(this, BioLogin.savedId(this) + " · 아래에서 비밀번호로도 할 수 있습니다");
            who.setGravity(Gravity.CENTER);
            who.setPadding(0, Ui.dp(this, 6), 0, Ui.dp(this, 16));
            col.addView(who, Ui.fillW());
        }
        LinearLayout form = Ui.card(this);
        int maxW = Ui.dp(this, 420);
        LinearLayout.LayoutParams fp = new LinearLayout.LayoutParams(-1, -2);
        col.addView(form, fp);
        form.post(() -> {
            if (form.getWidth() > maxW) {
                fp.width = maxW;
                form.setLayoutParams(fp);
            }
        });

        step1 = Ui.vbox(this);
        id = Ui.input(this, "아이디");
        id.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        id.setText(getSharedPreferences("hanil", MODE_PRIVATE).getString("lastId", ""));
        step1.addView(id, Ui.fillW());
        pw = Ui.input(this, "비밀번호");
        pw.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        pw.setImeOptions(EditorInfo.IME_ACTION_GO);
        pw.setOnEditorActionListener((v, a, e) -> {
            doLogin();
            return true;
        });
        Ui.add(step1, pw, 10);
        keep = new CheckBox(this);
        keep.setText("이 폰에서 로그인 유지 (30일)");
        keep.setTextSize(14);
        keep.setChecked(true);
        Ui.add(step1, keep, 8);
        //  🔐 지문·화면 잠금 로그인 — 폰에 화면 잠금이 있을 때만
        bioBox = new CheckBox(this);
        bioBox.setText("다음부터 지문 · 화면 잠금으로 로그인");
        bioBox.setTextSize(14);
        bioBox.setChecked(!getSharedPreferences(BioLogin.PREF, MODE_PRIVATE).getBoolean("declined", false));
        bioBox.setVisibility(BioLogin.can(this) ? View.VISIBLE : View.GONE);
        step1.addView(bioBox);
        form.addView(step1);

        step2 = Ui.vbox(this);
        step2.addView(Ui.text(this, "확인 번호를 넣어 주세요", 15, Ui.TEXT, true));
        step2.addView(Ui.mute(this, "등록한 방법(앱·문자·카톡·메일)으로 받은 번호입니다"));
        code = Ui.number(this, "확인 번호", false);
        code.setGravity(Gravity.CENTER);
        Ui.add(step2, code, 10);
        step2.setVisibility(View.GONE);
        form.addView(step2);

        msg = Ui.text(this, "", 14, Ui.RED, false);
        msg.setVisibility(View.GONE);
        Ui.add(form, msg, 10);
        go = Ui.button(this, "로그인", true, v -> {
            if (step2.getVisibility() == View.VISIBLE) doTwoFa();
            else doLogin();
        });
        Ui.add(form, go, 14);

        TextView where = Ui.mute(this, "");
        where.setGravity(Gravity.CENTER);
        where.setPadding(0, Ui.dp(this, 18), 0, 0);
        where.setText((Api.isLan() ? "사내망으로 연결" : "외부(work.hanil-steel.com)로 연결") + " · 앱 v" + BuildConfig.VERSION_NAME);
        col.addView(where);
        setBody(sv);
        if (BioLogin.on(this)) {
            //  화면이 뜨자마자 지문을 묻는다 — 보통은 손가락 한 번으로 끝
            sv.post(this::bio);
        } else if (id.getText().length() > 0) pw.requestFocus();
    }

    void bio() {
        say("");
        bioRetried = false;
        //  방금 잠금 덮개에서 지문으로 확인했으면 다시 묻지 않는다
        if (BioLock.recent()) {
            try {
                String[] x = BioLogin.load(this);
                id.setText(x[0]);
                viaBio = true;
                login(x[0], x[1], true);
                return;
            } catch (Exception ignore) {
                //  못 읽으면 예전처럼 지문을 묻는다
            }
        }
        BioLogin.ask(this, (u, p) -> {
            id.setText(u);
            viaBio = true;
            login(u, p, true);
        }, m -> {
            if (!m.isEmpty()) say(m);
        });
    }

    void say(String s) {
        msg.setText(s);
        msg.setVisibility(s == null || s.isEmpty() ? View.GONE : View.VISIBLE);
    }

    void doLogin() {
        String u = id.getText().toString().trim();
        String p = pw.getText().toString();
        if (u.isEmpty() || p.isEmpty()) {
            say("아이디와 비밀번호를 넣어 주세요");
            return;
        }
        viaBio = false;
        login(u, p, keep.isChecked());
    }

    void login(String u, String p, boolean k) {
        Ui.hideKeyboard(this);
        say("");
        pendId = u;
        pendPw = p;
        go.setEnabled(false);
        go.setText("확인하는 중…");
        if (bioBtn != null) bioBtn.setEnabled(false);
        run(() -> Api.login(u, p, k), r -> {
            if (bioBtn != null) bioBtn.setEnabled(true);
            go.setEnabled(true);
            go.setText("로그인");
            getSharedPreferences("hanil", MODE_PRIVATE).edit().putString("lastId", u).apply();
            done(r);
        }, e -> {
            if (bioBtn != null) bioBtn.setEnabled(true);
            go.setEnabled(true);
            go.setText("로그인");
            //  지문 로그인 중 연결이 잠깐 끊긴 것 — 한 번 저절로 다시
            if (viaBio && retryBio()) return true;
            say(e.getMessage() + (viaBio ? "\n잠시 뒤 「🔐 지문 · 화면 잠금으로 로그인」을 다시 눌러 주세요." : ""));
            return true;
        });
    }

    boolean bioRetried;

    /** 지문 로그인이 잠깐 안 됐을 때 — 2초 뒤 한 번만 같은 정보로 다시 */
    boolean retryBio() {
        if (bioRetried || pendId == null || pendPw == null || pendPw.isEmpty()) return false;
        bioRetried = true;
        final String u = pendId, p = pendPw;
        say("포털이 잠깐 답하지 않아 다시 해 보는 중…");
        go.setEnabled(false);
        if (bioBtn != null) bioBtn.setEnabled(false);
        go.postDelayed(() -> {
            if (isFinishing()) return;
            viaBio = true;
            login(u, p, true);
        }, 2000);
        return true;
    }

    /** 포털이 「비밀번호가 틀렸다」고 한 것인가(이때만 잠가 둔 정보를 지운다) */
    static boolean wrongPw(String r) {
        return r != null && (r.contains("비밀번호가 올바르지") || r.contains("비밀번호가 맞지") || r.contains("비밀번호가 틀"));
    }

    /** 잠깐 안 된 것인가(포털 오류 · 응답 없음) — 다시 해 볼 만한 것 */
    static boolean passing(String r) {
        return r != null && (r.startsWith("로그인하지 못했습니다 (5") || r.contains("연결") || r.contains("시간"));
    }

    /** 로그인이 끝까지 됐을 때 — 지문 로그인용으로 잠가 두거나(체크) 지운다 */
    void remember() {
        BioLock.unlock();                         //  방금 로그인으로 본인을 확인했다 — 앱 잠금도 함께 푼다
        if (viaBio) return;                       //  지문으로 들어왔으면 저장된 것이 그대로 맞다
        if (bioBox.getVisibility() != View.VISIBLE) return;
        if (bioBox.isChecked()) {
            if (BioLogin.save(this, pendId, pendPw)) {
                getSharedPreferences(BioLogin.PREF, MODE_PRIVATE).edit().putBoolean("declined", false).apply();
                toast("다음부터 지문 · 화면 잠금으로 로그인합니다");
            }
        } else {
            BioLogin.off(this);
            getSharedPreferences(BioLogin.PREF, MODE_PRIVATE).edit().putBoolean("declined", true).apply();
        }
    }

    void doTwoFa() {
        String c = code.getText().toString().trim();
        if (c.isEmpty()) {
            say("확인 번호를 넣어 주세요");
            return;
        }
        go.setEnabled(false);
        run(() -> Api.twoFa(c), r -> {
            go.setEnabled(true);
            done(r);
        }, e -> {
            go.setEnabled(true);
            say(e.getMessage());
            return true;
        });
    }

    void done(String r) {
        if (r.isEmpty()) {
            remember();
            pendPw = "";
            ok();
        } else if (r.equals("2fa")) {
            step1.setVisibility(View.GONE);
            step2.setVisibility(View.VISIBLE);
            go.setText("확인");
            say("");
            code.requestFocus();
        } else if (r.startsWith("web:")) {
            remember();
            pendPw = "";
            //  비밀번호 바꾸기처럼 포털 화면에서 마저 해야 하는 일
            startActivity(new Intent(this, WebActivity.class).putExtra("embed", true).putExtra("path", r.substring(4)));
            ok();
        } else {
            /*  🐞 2026-12-30 사용자 「지문 로그인할 때 가끔씩 로그인이 안 되고 지문 로그인 하라고 나와」
             *   ⚠⚠ 예전엔 지문 로그인이 **어떤 까닭으로든** 실패하면 「비밀번호가 바뀌었다」고 보고 잠가 둔 정보를 지웠다 —
             *     포털이 잠깐 안 받거나(500 · 502), 시도가 많아 잠시 잠기거나, 접속 위치 · 시간 제한, NAS 확인이 늦어도.
             *     지워지면 지문 단추가 사라지고 첫 화면에 「지문 로그인 켜기」가 다시 떴다(가끔씩 그랬던 까닭).
             *   ⭐ 포털이 **비밀번호가 틀렸다**고 할 때만 지운다. 잠깐 안 된 것은 한 번 저절로 다시 해 보고, 그래도 안 되면 까닭을 보이고 지문 단추를 그대로 둔다. */
            if (viaBio) {
                if (wrongPw(r)) {
                    BioLogin.off(this);
                    viaBio = false;
                    if (bioBtn != null) bioBtn.setVisibility(View.GONE);
                    r = "비밀번호가 바뀐 것 같습니다 — 새 비밀번호로 한 번 로그인해 주세요.\n(" + r + ")";
                } else if (passing(r) && retryBio()) {
                    return;
                } else {
                    r = "지문 로그인이 이번에는 안 됐습니다 — " + r + "\n잠시 뒤 「🔐 지문 · 화면 잠금으로 로그인」을 다시 눌러 주세요.";
                }
            }
            say(r);
            pw.setText("");
            if (step2.getVisibility() == View.VISIBLE) {
                code.setText("");
            }
        }
    }

    void ok() {
        setResult(RESULT_OK);
        finish();
    }

    @Override
    boolean onBack() {
        if (step2.getVisibility() == View.VISIBLE) {
            step2.setVisibility(View.GONE);
            step1.setVisibility(View.VISIBLE);
            go.setText("로그인");
            return true;
        }
        setResult(RESULT_CANCELED);
        return false;
    }
}
