package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   🧱 앱 전용 화면의 바탕 — 위 제목줄 · 뒤로 · 오른쪽 단추 · 불러오는 줄 · 바코드 찍기 · 오류 처리
// ════════════════════════════════════════════════════════════════════
//   ⭐ 화면마다 같은 것을 또 쓰지 않게 여기 모은다:
//      run(일, 끝나면)  — 뒤에서 포털을 부르고, 로그인이 풀렸으면 로그인 화면 → 돌아와서 다시 부른다
//      scan(끝나면)     — 카메라로 QR·바코드(라벨 · 발주서 · 전표)
//      scanBar(...)     — 손 스캐너(PDA·블루투스)가 글자처럼 쳐 넣는 것도 같은 길로
//      Split            — 폰은 목록 → 자세히, 패드는 목록 | 자세히 나란히
//   ⚠ 안드로이드 15 는 앱이 화면 끝까지 그려진다 — 시계 줄·아래 버튼·자판만큼 비켜 앉는다(insets).

import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.media.AudioManager;
import android.media.ToneGenerator;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.webkit.MimeTypeMap;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.FileProvider;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;

import com.journeyapps.barcodescanner.ScanContract;
import com.journeyapps.barcodescanner.ScanOptions;

import java.io.File;
import java.util.Locale;

public abstract class BaseActivity extends AppCompatActivity {

    interface Job<T> {
        T run() throws Exception;
    }

    interface Done<T> {
        void ok(T t);
    }

    /** true 를 돌려주면 「내가 처리했다」 — 아니면 바탕이 알림으로 띄운다 */
    interface Fail {
        boolean fail(Api.Err e);
    }

    LinearLayout root, bar, actions;
    TextView titleV, subV, backV;
    View barLine;
    LinearLayout tabBar;
    boolean tabsOn = true;

    /*  🧭 아래 탭(홈 · 메일 · 결재 · 설정) — 2026-12-25 사용자가 고른 A안.
     *   ⭐ 첫 화면 · 메일 · 전자결재에서만 보이고, 문서를 열면(자세히) 숨는다. 메일 · 결재 탭은 그 메뉴 권한이 있을 때만. */
    static java.util.Set<String> tabKeys = new java.util.HashSet<>();

    void tabs(String active) {
        tabBar.removeAllViews();
        View top = new View(this);
        top.setBackgroundColor(Ui.LINE);
        tabBar.addView(top, new LinearLayout.LayoutParams(-1, 1));
        LinearLayout row = Ui.hbox(this);
        row.setBackgroundColor(Ui.CARD);
        String[][] T = {{"home", "홈"}, {"mail", "메일"}, {"appr", "결재"}, {"settings", "설정"}};
        for (String[] t : T) {
            if ((t[0].equals("mail") || t[0].equals("appr")) && !tabKeys.contains(t[0])) continue;
            boolean on = t[0].equals(active);
            int col = on ? Ui.ACC : Ui.TAB_OFF;
            LinearLayout b = Ui.vbox(this);
            b.setGravity(Gravity.CENTER);
            int ires = on && Ui.iconFill(t[0]) != 0 ? Ui.iconFill(t[0]) : Ui.iconRes(t[0]);     //  고른 탭은 채운 아이콘
            b.addView(Ui.icon(this, ires, col, 24));
            TextView l = Ui.one(this, t[1], 11.5f, col, on);
            l.setGravity(Gravity.CENTER);
            l.setPadding(0, Ui.dp(this, 2), 0, 0);
            b.addView(l);
            android.util.TypedValue tv = new android.util.TypedValue();
            getTheme().resolveAttribute(android.R.attr.selectableItemBackgroundBorderless, tv, true);
            b.setBackgroundResource(tv.resourceId);
            b.setClickable(true);
            b.setContentDescription(t[1]);
            b.setOnClickListener(v -> { if (!on) goTab(t[0]); else onTabAgain(); });
            row.addView(b, new LinearLayout.LayoutParams(0, Ui.dp(this, 60), 1f));
        }
        tabBar.addView(row, Ui.fillW());
        tabBar.setVisibility(View.VISIBLE);
        ViewCompat.requestApplyInsets(root);
    }

    void showTabs(boolean on) {
        tabsOn = on;
        if (tabBar.getChildCount() > 0) {
            tabBar.setVisibility(on ? View.VISIBLE : View.GONE);
            ViewCompat.requestApplyInsets(root);
        }
    }

    /** 지금 탭을 한 번 더 눌렀을 때(예: 목록 맨 위로) — 기본은 아무것도 안 함 */
    void onTabAgain() {
    }

    void goTab(String key) {
        Intent i;
        if (key.equals("home") || key.equals("settings")) {
            i = new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            if (key.equals("settings")) i.putExtra("settings", true);
        } else {
            i = new Intent(this, key.equals("mail") ? MailActivity.class : ApprActivity.class);
        }
        startActivity(i);
        if (!(this instanceof MainActivity)) finish();
        overridePendingTransition(0, 0);
    }
    FrameLayout content;
    ProgressBar busyBar;
    int busy;
    Runnable retryAfterLogin;
    boolean loginOpen;

    ActivityResultLauncher<Intent> loginLauncher;
    ActivityResultLauncher<ScanOptions> scanLauncher;
    Done<String> scanCb;

    @Override
    protected void onCreate(Bundle b) {
        Ui.theme(this);                 //  🌙 어두운 화면 — 화면을 만들기 전에 색을 고른다
        super.onCreate(b);
        BioLock.hook(getApplication());
        Api.base(this);
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        if (Build.VERSION.SDK_INT >= 27) {
            getWindow().setNavigationBarColor(Ui.BG);
            WindowCompat.getInsetsController(getWindow(), getWindow().getDecorView()).setAppearanceLightNavigationBars(!Ui.dark);
        }
        WindowCompat.getInsetsController(getWindow(), getWindow().getDecorView()).setAppearanceLightStatusBars(!Ui.dark);   //  흰 머리띠 — 위 상태 줄 글씨를 검게

        root = Ui.vbox(this);
        root.setBackgroundColor(Ui.BG);

        bar = Ui.hbox(this);
        bar.setBackgroundColor(Ui.CARD);
        getWindow().setStatusBarColor(Ui.CARD);
        bar.setMinimumHeight(Ui.dp(this, 56));
        backV = Ui.text(this, "‹", 30, Ui.TEXT, false);
        backV.setGravity(Gravity.CENTER);
        backV.setPadding(Ui.dp(this, 14), 0, Ui.dp(this, 10), Ui.dp(this, 4));
        backV.setOnClickListener(v -> getOnBackPressedDispatcher().onBackPressed());
        bar.addView(backV, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, Ui.dp(this, 56)));
        LinearLayout tt = Ui.vbox(this);
        titleV = Ui.one(this, "", 19, Ui.TEXT, true);
        subV = Ui.one(this, "", 12.5f, Ui.MUTE, false);
        subV.setVisibility(View.GONE);
        tt.addView(titleV);
        tt.addView(subV);
        bar.addView(tt, Ui.weight(1));
        actions = Ui.hbox(this);
        bar.addView(actions);
        root.addView(bar, Ui.fillW());
        barLine = new View(this);
        barLine.setBackgroundColor(Ui.LINE);
        root.addView(barLine, new LinearLayout.LayoutParams(-1, 1));

        busyBar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        busyBar.setIndeterminate(true);
        busyBar.setVisibility(View.INVISIBLE);
        root.addView(busyBar, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(this, 3)));

        content = new FrameLayout(this);
        root.addView(content, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
        tabBar = Ui.vbox(this);
        tabBar.setVisibility(View.GONE);
        root.addView(tabBar, Ui.fillW());
        setContentView(root);

        ViewCompat.setOnApplyWindowInsetsListener(root, (v, in) -> {
            Insets sys = in.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            Insets ime = in.getInsets(WindowInsetsCompat.Type.ime());
            bar.setPadding(sys.left, sys.top, sys.right, 0);
            boolean typing = ime.bottom > sys.bottom;
            if (tabBar.getChildCount() > 0 && tabsOn) {
                //  아래 탭이 있으면 — 폰 아래 줄 만큼은 탭이 비켜 주고, 글자판이 올라오면 탭을 숨긴다
                tabBar.setVisibility(typing ? View.GONE : View.VISIBLE);
                tabBar.setPadding(sys.left, 0, sys.right, sys.bottom);
                content.setPadding(sys.left, 0, sys.right, typing ? ime.bottom : 0);
            } else {
                content.setPadding(sys.left, 0, sys.right, Math.max(sys.bottom, ime.bottom));
            }
            return WindowInsetsCompat.CONSUMED;
        });

        loginLauncher = registerForActivityResult(new ActivityResultContracts.StartActivityForResult(), r -> {
            loginOpen = false;
            if (r.getResultCode() == RESULT_OK) {
                Runnable again = retryAfterLogin;
                retryAfterLogin = null;
                if (again != null) again.run();
            } else {
                finish();
            }
        });
        scanLauncher = registerForActivityResult(new ScanContract(), r -> {
            Done<String> cb = scanCb;
            scanCb = null;
            if (r != null && r.getContents() != null && cb != null) cb.ok(r.getContents().trim());
        });

        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                if (!onBack()) finish();
            }
        });
    }

    /** 뒤로를 눌렀을 때 — 스스로 처리했으면 true(예: 폰에서 자세히 → 목록) */
    @Override
    protected void onResume() {
        super.onResume();
        //  🔐 지문 로그인을 켰으면 — 앱으로 돌아올 때 잠금(로그인 화면은 스스로 묻는다)
        if (!(this instanceof LoginActivity)) {
            BioLock.check(this);
            flushOutbox();
        }
    }

    boolean onBack() {
        return false;
    }

    void setTitles(String title, String sub) {
        title = Ui.clean(title);
        sub = sub == null ? null : Ui.clean(sub);
        titleV.setText(title);
        if (sub == null || sub.isEmpty()) {
            subV.setVisibility(View.GONE);
        } else {
            subV.setText(sub);
            subV.setVisibility(View.VISIBLE);
        }
    }

    View addAction(String label, View.OnClickListener on) {
        int ic = Ui.iconRes(label);
        if (ic != 0) {
            //  선 아이콘(그림 글자 대신) — 누르면 옅게 번지는 표시
            FrameLayout f = new FrameLayout(this);
            f.setMinimumWidth(Ui.dp(this, 48));
            android.widget.ImageView iv = Ui.icon(this, ic, Ui.ICON, 24);
            f.addView(iv, new FrameLayout.LayoutParams(Ui.dp(this, 24), Ui.dp(this, 24), Gravity.CENTER));
            android.util.TypedValue tv = new android.util.TypedValue();
            getTheme().resolveAttribute(android.R.attr.selectableItemBackgroundBorderless, tv, true);
            f.setBackgroundResource(tv.resourceId);
            f.setClickable(true);
            f.setOnClickListener(on);
            actions.addView(f, new LinearLayout.LayoutParams(Ui.dp(this, 48), Ui.dp(this, 56)));
            return f;
        }
        label = Ui.clean(label);
        TextView t = Ui.text(this, label, label.length() <= 2 ? 21 : 15, Ui.ACC, label.length() > 2);
        t.setGravity(Gravity.CENTER);
        t.setPadding(Ui.dp(this, 12), 0, Ui.dp(this, 12), 0);
        t.setMinWidth(Ui.dp(this, 48));
        t.setOnClickListener(on);
        actions.addView(t, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, Ui.dp(this, 56)));
        return t;
    }

    void setBody(View v) {
        content.removeAllViews();
        content.addView(v, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
    }

    // ── 뒤에서 포털 부르기 ─────────────────────────────────────
    <T> void run(Job<T> job, Done<T> ok) {
        run(job, ok, null);
    }

    <T> void run(Job<T> job, Done<T> ok, Fail fail) {
        busy(1);
        Api.IO.execute(() -> {
            T r = null;
            Api.Err err = null;
            try {
                r = job.run();
            } catch (Api.Err e) {
                err = e;
            } catch (java.net.SocketTimeoutException e) {
                err = new Api.Err(0, "포털이 대답하지 않습니다 — 잠시 뒤 다시 해 주세요.", null);
            } catch (java.io.IOException e) {
                err = new Api.Err(0, "포털에 연결하지 못했습니다 — 인터넷·와이파이를 확인해 주세요.", null);
                //  📦 연결 자체가 안 됨(보내지도 못함) — 보낼 함에 넣을 수 있다
                err.offline = e instanceof java.net.UnknownHostException || e instanceof java.net.ConnectException
                        || e instanceof java.net.NoRouteToHostException || e instanceof java.net.PortUnreachableException;
            } catch (Exception e) {
                err = new Api.Err(0, "오류: " + e.getMessage(), null);
            }
            final T res = r;
            final Api.Err er = err;
            runOnUiThread(() -> {
                busy(-1);
                if (isFinishing() || isDestroyed()) return;
                if (er == null) {
                    try {
                        ok.ok(res);
                    } catch (Exception e) {
                        toast("화면 오류: " + e.getMessage());
                    }
                    return;
                }
                if (er.login()) {
                    needLogin(() -> run(job, ok, fail));
                    return;
                }
                if (fail != null && fail.fail(er)) return;
                alert("잘 안 됐습니다", er.getMessage());
            });
        });
    }

    /** 📦 포털에 못 닿았으면 보낼 함에 넣고 알린다 — 넣었으면 true */
    boolean keepOffline(Api.Err e, String path, org.json.JSONObject body, String label) {
        if (e == null || !e.offline) return false;
        Outbox.add(this, path, body, label);
        alert("폰에 저장해 두었습니다", "지금은 포털에 연결되지 않습니다.\n\n「" + label + "」을(를) 폰에 넣어 두었다가 연결되면 저절로 올립니다.\n"
                + "(첫 화면 위 「보낼 것」에서 볼 수 있습니다)");
        return true;
    }

    /** 📦 보낼 함 올리기 — 화면이 다시 보일 때 */
    void flushOutbox() {
        if (Outbox.waiting(this) == 0) return;
        Api.IO.execute(() -> {
            int n = Outbox.flush(getApplicationContext());
            if (n > 0) runOnUiThread(() -> {
                toast("폰에 넣어 두었던 " + n + "건을 포털에 올렸습니다");
                onOutboxSent();
            });
        });
    }

    void onOutboxSent() {
    }

    boolean loginQueued;

    void needLogin(Runnable again) {
        retryAfterLogin = again;
        if (loginOpen) return;
        //  🔐 잠금 덮개가 지문을 묻는 중이면 — 로그인 화면은 풀린 뒤에(지문을 두 번 묻지 않게, BioLock.recent)
        if (!(this instanceof LoginActivity) && BioLock.locked(this)) {
            if (!loginQueued) {
                loginQueued = true;
                BioLock.after(() -> {
                    loginQueued = false;
                    if (!isFinishing() && !isDestroyed()) needLogin(retryAfterLogin);
                });
            }
            return;
        }
        loginOpen = true;
        loginLauncher.launch(new Intent(this, LoginActivity.class));
    }

    void busy(int d) {
        busy = Math.max(0, busy + d);
        busyBar.setVisibility(busy > 0 ? View.VISIBLE : View.INVISIBLE);
    }

    // ── 알림 ─────────────────────────────────────────────────
    void toast(String s) {
        Toast.makeText(this, Ui.clean(s), Toast.LENGTH_SHORT).show();
    }

    void alert(String title, String msg) {
        if (isFinishing()) return;
        new AlertDialog.Builder(this).setTitle(Ui.clean(title)).setMessage(msg).setPositiveButton("확인", null).show();
    }

    void confirm(String title, String msg, String yes, Runnable onYes) {
        if (isFinishing()) return;
        new AlertDialog.Builder(this).setTitle(Ui.clean(title)).setMessage(msg)
                .setPositiveButton(Ui.clean(yes), (d, w) -> onYes.run())
                .setNegativeButton("취소", null).show();
    }

    /** 찍었을 때 — 됐으면 짧게 「삑」, 안 되면 길게 두 번 떨림 */
    void feedback(boolean good) {
        try {
            Vibrator v = (Vibrator) getSystemService(Context.VIBRATOR_SERVICE);
            if (v != null && Build.VERSION.SDK_INT >= 26) {
                v.vibrate(good ? VibrationEffect.createOneShot(60, VibrationEffect.DEFAULT_AMPLITUDE)
                        : VibrationEffect.createWaveform(new long[]{0, 180, 120, 180}, -1));
            }
        } catch (Exception ignore) {
        }
        try {
            ToneGenerator tg = new ToneGenerator(AudioManager.STREAM_NOTIFICATION, 70);
            tg.startTone(good ? ToneGenerator.TONE_PROP_ACK : ToneGenerator.TONE_PROP_NACK, good ? 120 : 300);
            Api.UI.postDelayed(tg::release, 500);
        } catch (Exception ignore) {
        }
    }

    // ── 바코드·QR ────────────────────────────────────────────
    void scan(String prompt, Done<String> cb) {
        scanCb = cb;
        ScanOptions o = new ScanOptions();
        o.setPrompt(prompt == null ? "라벨의 QR·바코드를 네모 안에 맞춰 주세요" : prompt);
        o.setBeepEnabled(true);
        o.setOrientationLocked(false);
        o.setDesiredBarcodeFormats(ScanOptions.QR_CODE, ScanOptions.CODE_128, ScanOptions.CODE_39, ScanOptions.DATA_MATRIX, ScanOptions.EAN_13);
        try {
            scanLauncher.launch(o);
        } catch (Exception e) {
            toast("카메라를 열지 못했습니다");
        }
    }

    /**
     * 찍기 줄 — [ 입력 칸(손 스캐너·직접 입력) ][ 📷 ] . 손 스캐너는 글자 + Enter 를 쳐 넣는다.
     * 무엇으로 들어오든 onCode 한 길로 간다.
     */
    LinearLayout scanBar(String hint, Done<String> onCode) {
        LinearLayout r = Ui.hbox(this);
        EditText e = Ui.input(this, hint);
        e.setImeOptions(EditorInfo.IME_ACTION_SEARCH);
        e.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        final Runnable go = () -> {
            String s = e.getText().toString().trim();
            if (s.isEmpty()) return;
            e.setText("");
            Ui.hideKeyboard(this);
            onCode.ok(s);
        };
        e.setOnEditorActionListener((v, id, ev) -> {
            if (id == EditorInfo.IME_ACTION_SEARCH || id == EditorInfo.IME_ACTION_DONE
                    || (ev != null && ev.getKeyCode() == KeyEvent.KEYCODE_ENTER && ev.getAction() == KeyEvent.ACTION_DOWN)) {
                go.run();
                return true;
            }
            return false;
        });
        //  ⚠ 어떤 손 스캐너는 Enter 대신 줄바꿈 글자를 쳐 넣는다
        e.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int a, int b, int c) {}

            public void onTextChanged(CharSequence s, int a, int b, int c) {}

            public void afterTextChanged(Editable s) {
                if (s.toString().indexOf('\n') >= 0) {
                    String t = s.toString().replace("\n", "").replace("\r", "");
                    e.setText(t);
                    go.run();
                }
            }
        });
        r.addView(e, Ui.weight(1));
        //  🔎 찾기 — 키보드의 검색 키를 모르는 분도 바로 누르게(찍기 옆에 늘 함께)
        TextView find = Ui.button(this, "🔎 찾기", true, v -> {
            if (e.getText().toString().trim().isEmpty()) { e.requestFocus(); toast("찾을 말을 넣어 주세요"); return; }
            go.run();
        });
        LinearLayout.LayoutParams fp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        fp.leftMargin = Ui.dp(this, 8);
        r.addView(find, fp);
        TextView cam = Ui.button(this, "📷 찍기", false, v -> scan(null, onCode));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        p.leftMargin = Ui.dp(this, 6);
        r.addView(cam, p);
        r.setTag(e);
        return r;
    }

    /** 라벨 QR 에서 품번만 — HANIL|품번|… · HANIL-PVL|전표|id|품번|… · 그 밖은 그대로 */
    static String partOf(String code) {
        String c = code == null ? "" : code.trim();
        String[] f = c.split("\\|");
        if (c.startsWith("HANIL|") && f.length >= 2) return f[1].trim();
        if ((c.startsWith("HANIL-PVL|") || c.startsWith("HANIL-PO|") || c.startsWith("HANIL-OS|")) && f.length >= 4) return f[3].trim();
        return c;
    }

    // ── 다른 화면 열기 ────────────────────────────────────────
    /** 포털 화면(결재·메신저 등)을 앱 안에서 */
    void openWeb(String path) {
        startActivity(new Intent(this, WebActivity.class).putExtra("embed", true).putExtra("path", path));
    }

    /** 파일 열기 — 도면(3D·DWG)은 도면 보기로, PDF 는 앱 안 PDF 보기로, 나머지는 앱 안 파일 보기(FileViewActivity)로 */
    void openFile(String path, String name) {
        if (Viewer3dActivity.is3d(name)) {
            Viewer3dActivity.open(this, Api.url(path), name, Api.ua());
            return;
        }
        String low = name == null ? "" : name.toLowerCase(Locale.ROOT);
        if (low.endsWith(".pdf")) {
            PdfActivity.open(this, path, name);       //  앱 안 PDF 그리개 — 바깥 사이트(cdnjs) 없이
            return;
        }
        //  ⭐ 그 밖의 파일도 크롬·다른 앱으로 넘기지 않고 앱 안에서 본다(그림·엑셀·워드·글자·동영상)
        FileViewActivity.open(this, path, name);
    }

    void viewLocal(File f, String name) {
        try {
            Uri uri = FileProvider.getUriForFile(this, getPackageName() + ".files", f);
            String ext = MimeTypeMap.getFileExtensionFromUrl(Uri.encode(name == null ? f.getName() : name));
            String mime = ext == null ? null : MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext.toLowerCase(Locale.ROOT));
            Intent i = new Intent(Intent.ACTION_VIEW);
            i.setDataAndType(uri, mime == null ? "*/*" : mime);
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            startActivity(Intent.createChooser(i, name));
        } catch (ActivityNotFoundException e) {
            alert("열 앱이 없습니다", "이 파일(" + name + ")을 여는 앱이 폰에 없습니다.");
        } catch (Exception e) {
            alert("열지 못했습니다", String.valueOf(e.getMessage()));
        }
    }

    // ── 목록 | 자세히 ─────────────────────────────────────────
    /** 폰: 목록을 보이다가 고르면 자세히(뒤로 = 목록). 패드: 왼쪽 목록 · 오른쪽 자세히 */
    final class Split {
        final LinearLayout box;
        final FrameLayout list, detail;
        final boolean wide;
        boolean showing;
        String listTitle, listSub;

        Split(View listView) {
            wide = Ui.isWide(BaseActivity.this);
            box = Ui.hbox(BaseActivity.this);
            box.setGravity(Gravity.NO_GRAVITY);
            list = new FrameLayout(BaseActivity.this);
            detail = new FrameLayout(BaseActivity.this);
            list.addView(listView, new FrameLayout.LayoutParams(-1, -1));
            if (wide) {
                box.addView(list, new LinearLayout.LayoutParams(0, -1, 0.42f));
                View sep = new View(BaseActivity.this);
                sep.setBackgroundColor(Ui.LINE);
                box.addView(sep, new LinearLayout.LayoutParams(1, -1));
                box.addView(detail, new LinearLayout.LayoutParams(0, -1, 0.58f));
                placeholder();
            } else {
                box.addView(list, new LinearLayout.LayoutParams(-1, -1));
                box.addView(detail, new LinearLayout.LayoutParams(-1, -1));
                detail.setVisibility(View.GONE);
            }
        }

        void placeholder() {
            detail.removeAllViews();
            detail.addView(Ui.empty(BaseActivity.this, "👈", "왼쪽 목록에서 고르세요", null), new FrameLayout.LayoutParams(-1, -1));
        }

        void show(View d) {
            detail.removeAllViews();
            detail.addView(d, new FrameLayout.LayoutParams(-1, -1));
            if (!wide && !showing) {
                listTitle = titleV.getText().toString();
                listSub = subV.getVisibility() == View.VISIBLE ? subV.getText().toString() : "";
                list.setVisibility(View.GONE);
                detail.setVisibility(View.VISIBLE);
                showing = true;
                showTabs(false);
            }
        }

        boolean back() {
            if (!wide && showing) {
                detail.setVisibility(View.GONE);
                list.setVisibility(View.VISIBLE);
                detail.removeAllViews();
                showing = false;
                showTabs(true);
                if (listTitle != null) setTitles(listTitle, listSub);
                return true;
            }
            return false;
        }

        void clear() {
            if (wide) placeholder();
            else back();
        }
    }
}
