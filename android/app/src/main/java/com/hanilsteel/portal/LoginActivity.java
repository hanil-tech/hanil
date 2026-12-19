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
    CheckBox keep;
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
        if (id.getText().length() > 0) pw.requestFocus();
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
        Ui.hideKeyboard(this);
        say("");
        go.setEnabled(false);
        go.setText("확인하는 중…");
        boolean k = keep.isChecked();
        run(() -> Api.login(u, p, k), r -> {
            go.setEnabled(true);
            go.setText("로그인");
            getSharedPreferences("hanil", MODE_PRIVATE).edit().putString("lastId", u).apply();
            done(r);
        }, e -> {
            go.setEnabled(true);
            go.setText("로그인");
            say(e.getMessage());
            return true;
        });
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
            ok();
        } else if (r.equals("2fa")) {
            step1.setVisibility(View.GONE);
            step2.setVisibility(View.VISIBLE);
            go.setText("확인");
            say("");
            code.requestFocus();
        } else if (r.startsWith("web:")) {
            //  비밀번호 바꾸기처럼 포털 화면에서 마저 해야 하는 일
            startActivity(new Intent(this, WebActivity.class).putExtra("embed", true).putExtra("path", r.substring(4)));
            ok();
        } else {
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
