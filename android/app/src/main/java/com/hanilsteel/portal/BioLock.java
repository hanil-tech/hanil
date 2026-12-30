package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   🔐 앱 잠금 — 지문 로그인을 켠 폰은 앱으로 돌아올 때 지문(또는 화면 잠금)을 묻는다
// ════════════════════════════════════════════════════════════════════
//   사용자 「지문 풀림이 안 돼」 → 「프로그램을 다시 실행해도 화면이 보여」(2026-12-24)
//   ⚠⚠ 예전엔 MainActivity 가 **새로 만들어질 때만** 잠갔다. 그런데 안드로이드는 앱을 뒤에 살려 두므로
//     아이콘을 다시 눌러도 「새로 시작」이 아니라 「돌아오기」다 → 한 번도 안 잠겼다.
//   ⭐ 이제 **앱 전체가 뒤로 갔다가 30초 넘어 돌아오면**(또는 앱을 새로 띄우면) 잠근다 — 어느 화면이든.
//     앱 안에서 화면을 오갈 때는 안 잠근다(활동 수를 세어 0 이 됐을 때만 「뒤로 갔다」로 본다).
//   ⭐ 덮개에 「비밀번호로 열기」를 함께 둔다 — 지문 창이 안 뜨는 폰에서도 갇히지 않게.
//   ⭐ 지문 창이 오류를 내면 그 글을 덮개에 그대로 적는다(무엇이 안 되는지 알 수 있게).

import android.app.Activity;
import android.app.Application;
import android.os.Bundle;
import android.os.SystemClock;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.appcompat.app.AlertDialog;
import androidx.biometric.BiometricPrompt;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.FragmentActivity;

final class BioLock {

    static final long AWAY_MS = 30_000;
    static int started;
    static long bgAt;              //  0 = 이번 실행에서 아직 안 풀었다
    static boolean unlocked;
    static boolean prompting;
    static boolean hooked;
    static boolean autoAsked;      //  이번 잠금에서 저절로 한 번 물었다(취소하면 다시 안 띄운다 — 「비밀번호로 열기」를 누를 수 있게)

    private BioLock() {}

    /** 앱 전체의 앞/뒤를 센다 — 한 번만 걸면 모든 화면에 통한다 */
    static void hook(Application app) {
        if (hooked) return;
        hooked = true;
        app.registerActivityLifecycleCallbacks(new Application.ActivityLifecycleCallbacks() {
            public void onActivityStarted(Activity a) {
                if (started == 0 && bgAt > 0 && SystemClock.elapsedRealtime() - bgAt > AWAY_MS) {
                    unlocked = false;
                    autoAsked = false;
                }
                started++;
            }

            public void onActivityStopped(Activity a) {
                started = Math.max(0, started - 1);
                if (started == 0) bgAt = SystemClock.elapsedRealtime();
            }

            public void onActivityCreated(Activity a, Bundle b) {}

            public void onActivityResumed(Activity a) {}

            public void onActivityPaused(Activity a) {}

            public void onActivitySaveInstanceState(Activity a, Bundle b) {}

            public void onActivityDestroyed(Activity a) {}
        });
    }

    static long okAt;              //  마지막으로 본인 확인(지문 · 비밀번호)이 된 때

    static void unlock() {
        unlocked = true;
        bgAt = SystemClock.elapsedRealtime();
        okAt = bgAt;
    }

    /*  🐞 2026-12-27 사용자 「지문으로 열기 하면 다시 지문으로 열기라고 나와」
     *   ⚠ 앱을 열면 ① 잠금 덮개가 지문을 묻고 → 풀리자마자 첫 화면이 포털에 묻는데, 포털 로그인이 만료돼 있으면
     *     ② 로그인 화면이 **또** 지문을 물었다. 같은 사람을 방금 확인했는데 두 번.
     *   ⭐ 방금(2분 안) 지문으로 연 것이면 로그인 화면은 묻지 않고 잠가 둔 아이디 · 비밀번호로 곧장 로그인한다. */
    static final java.util.List<Runnable> afterOpen = new java.util.ArrayList<>();

    /** 잠금 덮개가 아직 안 풀렸나 — 풀린 뒤에 할 일은 after() 로 미룬다 */
    static boolean locked(android.content.Context c) {
        return !unlocked && BioLogin.on(c);
    }

    static void after(Runnable r) {
        afterOpen.add(r);
    }

    static boolean recent() {
        return okAt > 0 && SystemClock.elapsedRealtime() - okAt < 120_000;
    }

    /** 화면이 앞에 올 때마다 — 잠가야 하면 덮개를 씌우고 지문을 묻는다, 풀렸으면 덮개를 걷는다 */
    static void check(FragmentActivity a) {
        hook(a.getApplication());
        ViewGroup top = a.findViewById(android.R.id.content);
        if (top == null) return;
        View old = top.findViewWithTag("bioLock");
        boolean need = !unlocked && BioLogin.on(a);
        if (!need) {
            if (old != null) top.removeView(old);
            return;
        }
        if (old == null) {
            old = cover(a, top);
            top.addView(old, new FrameLayout.LayoutParams(-1, -1));
        }
        if (!autoAsked) {
            autoAsked = true;
            old.post(() -> ask(a, top));
        }
    }

    static View cover(FragmentActivity a, ViewGroup top) {
        LinearLayout cv = Ui.vbox(a);
        cv.setTag("bioLock");
        cv.setBackgroundColor(Ui.BG);
        cv.setGravity(Gravity.CENTER);
        cv.setClickable(true);
        cv.setFocusable(true);
        int p = Ui.dp(a, 28);
        cv.setPadding(p, p, p, p);
        ImageView logo = new ImageView(a);
        logo.setImageResource(R.drawable.splash_logo);
        cv.addView(logo, new LinearLayout.LayoutParams(Ui.dp(a, 84), Ui.dp(a, 84)));
        TextView t = Ui.text(a, "한일특장 포털", 22, Ui.INK, true);
        t.setPadding(0, Ui.dp(a, 14), 0, Ui.dp(a, 4));
        cv.addView(t);
        cv.addView(Ui.mute(a, BioLogin.savedId(a) + " · 지문 · 화면 잠금으로 열기"));
        TextView msg = Ui.text(a, "", 13.5f, Ui.RED, false);
        msg.setTag("bioMsg");
        msg.setGravity(Gravity.CENTER);
        msg.setVisibility(View.GONE);
        Ui.add(cv, msg, 12);
        TextView open = Ui.button(a, "🔐  지문으로 열기", true, v -> ask(a, top));
        open.setTextSize(17);
        open.setMinHeight(Ui.dp(a, 56));
        LinearLayout.LayoutParams op = new LinearLayout.LayoutParams(-1, -2);
        op.topMargin = Ui.dp(a, 22);
        cv.addView(open, op);
        TextView pw = Ui.button(a, "비밀번호로 열기", false, v -> byPassword(a, top));
        LinearLayout.LayoutParams pp = new LinearLayout.LayoutParams(-1, -2);
        pp.topMargin = Ui.dp(a, 10);
        cv.addView(pw, pp);
        return cv;
    }

    static void say(ViewGroup top, String s) {
        View m = top.findViewWithTag("bioMsg");
        if (m instanceof TextView) {
            ((TextView) m).setText(s);
            m.setVisibility(s == null || s.isEmpty() ? View.GONE : View.VISIBLE);
        }
    }

    static void done(FragmentActivity a, ViewGroup top) {
        unlock();
        View c = top.findViewWithTag("bioLock");
        if (c != null) top.removeView(c);
        //  잠긴 동안 미뤄 둔 일(로그인 만료 → 로그인 화면 등)을 이제 한다
        java.util.List<Runnable> todo = new java.util.ArrayList<>(afterOpen);
        afterOpen.clear();
        for (Runnable r : todo) top.post(r);
    }

    //  🐞 2026-12-30 — 지문 창이 떠 있는 동안 화면이 바뀌면(밝기/어두운 화면 전환 · 앱 전환으로 화면이 다시 만들어짐)
    //   지문 창이 대답 없이 사라져 prompting 이 true 로 남았다 → 「지문으로 열기」를 눌러도 아무 일이 없었다.
    //   ⭐ 지문 창을 띄운 화면이 바뀌었거나 40초가 지났으면 묻는 중이 아닌 것으로 본다.
    static java.lang.ref.WeakReference<FragmentActivity> promptOwner;
    static long promptAt;

    static void ask(FragmentActivity a, ViewGroup top) {
        if (prompting) {
            FragmentActivity o = promptOwner == null ? null : promptOwner.get();
            if (o != a || o.isFinishing() || o.isDestroyed() || SystemClock.elapsedRealtime() - promptAt > 40_000) prompting = false;
        }
        if (prompting || unlocked || a.isFinishing()) return;
        if (!a.getLifecycle().getCurrentState().isAtLeast(androidx.lifecycle.Lifecycle.State.RESUMED)) return;
        prompting = true;
        promptOwner = new java.lang.ref.WeakReference<>(a);
        promptAt = SystemClock.elapsedRealtime();
        say(top, "");
        try {
            BiometricPrompt.PromptInfo info = new BiometricPrompt.PromptInfo.Builder()
                    .setTitle("한일특장 포털 열기")
                    .setSubtitle(BioLogin.savedId(a))
                    .setDescription("지문 · 얼굴 · 화면 잠금(PIN·패턴)으로 확인합니다")
                    .setAllowedAuthenticators(BioLogin.AUTH)
                    .build();
            new BiometricPrompt(a, ContextCompat.getMainExecutor(a), new BiometricPrompt.AuthenticationCallback() {
                @Override
                public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult r) {
                    prompting = false;
                    done(a, top);
                }

                @Override
                public void onAuthenticationError(int code, CharSequence m) {
                    prompting = false;
                    if (code == BiometricPrompt.ERROR_USER_CANCELED || code == BiometricPrompt.ERROR_CANCELED
                            || code == BiometricPrompt.ERROR_NEGATIVE_BUTTON) return;
                    say(top, "지문 확인이 안 됐습니다: " + m + " (" + code + ")\n「비밀번호로 열기」를 눌러 주세요.");
                }
            }).authenticate(info);
        } catch (Exception e) {
            prompting = false;
            say(top, "이 폰에서 지문 창을 띄우지 못했습니다: " + e.getMessage() + "\n「비밀번호로 열기」를 눌러 주세요.");
        }
    }

    /** 지문이 안 될 때 — 포털 비밀번호로 연다(저장해 둔 것과 맞춰 본다) */
    static void byPassword(FragmentActivity a, ViewGroup top) {
        EditText pw = Ui.input(a, "포털 비밀번호");
        pw.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        FrameLayout w = new FrameLayout(a);
        int p = Ui.dp(a, 20);
        w.setPadding(p, Ui.dp(a, 8), p, 0);
        w.addView(pw);
        AlertDialog dlg = new AlertDialog.Builder(a).setTitle("비밀번호로 열기").setView(w)
                .setPositiveButton("열기", null).setNegativeButton("취소", null).create();
        dlg.setOnShowListener(x -> dlg.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String want;
            try {
                want = BioLogin.load(a)[1];
            } catch (Exception e) {
                //  잠가 둔 것을 못 읽으면 잠금 자체를 끈다(갇히는 것보다 낫다) — 포털 로그인은 그대로 따로 지킨다
                BioLogin.off(a);
                dlg.dismiss();
                done(a, top);
                return;
            }
            String got = pw.getText().toString();
            if (want.equals(got)) {
                dlg.dismiss();
                done(a, top);
                return;
            }
            //  잠가 둔 것과 다르면 — 비밀번호를 바꿨을 수 있다. 포털에 물어서 맞으면 새것으로 바꿔 둔다
            v.setEnabled(false);
            String id = BioLogin.savedId(a);
            Api.IO.execute(() -> {
                String r;
                try { r = Api.login(id, got, true); } catch (Exception e) { r = "포털에 연결하지 못했습니다"; }
                final String res = r;
                a.runOnUiThread(() -> {
                    v.setEnabled(true);
                    if (res.isEmpty()) {
                        BioLogin.save(a, id, got);
                        dlg.dismiss();
                        done(a, top);
                    } else pw.setError("비밀번호가 맞지 않습니다");
                });
            });
        }));
        dlg.show();
    }
}
