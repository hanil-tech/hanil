package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//
//   🌐 포털 화면(웹) — v2 부터는 앱 전용 화면(MainActivity)에서 결재·메신저·포털 전체 화면처럼
//      아직 앱 화면이 없는 것을 열 때만 쓴다(아래 탭 없이, 뒤로 = 앱 화면으로).
//   (v1 시절 설명은 아래 그대로 둔다)
//
//   📱 한일 포털 — 안드로이드 앱
//
// ════════════════════════════════════════════════════════════════════
//
//   ⭐ 회사 포털을 주소창 없는 앱 하나로 연다. 자료는 전부 포털에 있다(앱은 화면만 보여 준다).
//   ⭐ 어느 주소로 붙을지 스스로 고른다: 회사 와이파이면 사내 서버(192.168.1.30:8820),
//      아니면 도메인(work.hanil-steel.com). 사람이 고르지 않게.
//   ⭐ 폰에서 포털을 쓸 때 브라우저로는 안 되던 것들을 앱이 채운다:
//      ① 카메라(QR·바코드 찍기, 사진 올리기)  ② 내려받기(엑셀·PDF — blob 포함)
//      ③ 인쇄(window.print → 안드로이드 인쇄)  ④ 새 창(미리보기·인쇄 창)
//      ⑤ 전화·메일·카카오 같은 바깥 링크  ⑥ 로그인 유지(쿠키 보관, 「로그인 유지」 자동 체크)
//   ⚠ 사내 서버만 http 를 허락한다(network_security_config) — 바깥은 https 만.

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Dialog;
import android.app.DownloadManager;
import android.content.ActivityNotFoundException;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.os.Message;
import android.print.PrintAttributes;
import android.print.PrintManager;
import android.provider.MediaStore;
import android.text.Editable;
import android.text.TextWatcher;
import android.util.Base64;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.EditText;
import android.webkit.CookieManager;
import android.webkit.GeolocationPermissions;
import android.webkit.JavascriptInterface;
import android.webkit.MimeTypeMap;
import android.webkit.PermissionRequest;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.ContextCompat;
import androidx.core.content.FileProvider;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;

import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;

public class WebActivity extends AppCompatActivity {

    static final String LAN = "http://192.168.1.30:8820";
    static final String WAN = "https://work.hanil-steel.com";

    //  앱 안에서 여는 주소(나머지는 바깥 브라우저·앱으로)
    static boolean isPortalHost(String host) {
        if (host == null) return false;
        return host.equals("192.168.1.30") || host.equals("work.hanil-steel.com");
    }

    //  🖨 window.print() 를 안드로이드 인쇄로 잇는다. 틀(iframe) 안에서 부르면 그 틀의 내용만 인쇄한다.
    static final String PRINT_JS = "(function(){try{if(!window.HanilApp)return;"
            + "window.print=function(){try{if(window.top===window){HanilApp.printPage();}"
            + "else{HanilApp.printHtml('<!doctype html>'+document.documentElement.outerHTML,location.href);}}catch(e){}};"
            + "}catch(e){}})();";

    //  🔓 로그인 화면이면 「로그인 유지」를 미리 켜 둔다(폰은 한 사람이 쓰는 기기)
    static final String REMEMBER_JS = "(function(){try{var r=document.querySelector('input[name=remember]');"
            + "if(r&&!r.checked){r.checked=true;}}catch(e){}})();";

    WebView web;
    SwipeRefreshLayout swipe;
    View splash;
    TextView splashMsg;
    ProgressBar bar;
    String base;

    ValueCallback<Uri[]> fileCb;
    WebChromeClient.FileChooserParams fileParams;
    Uri cameraUri;
    PermissionRequest pendingPerm;
    GeolocationPermissions.Callback geoCb;
    String geoOrigin;
    int permPurpose; // 1 = 화면 카메라(QR), 2 = 사진 올리기, 3 = 위치

    ActivityResultLauncher<Intent> fileLauncher;
    ActivityResultLauncher<String[]> permLauncher;
    final List<WebView> printers = new ArrayList<>();   // 인쇄가 끝날 때까지 붙잡아 둔다
    Dialog popup;
    long backAt;

    //  📱 아래 탭 — {그림, 이름, 주소}. "__find" 는 화면에서 글자 찾기, 주소가 null 이면 폰용 전체 메뉴를 연다
    static final String[][] TABS = {
            {"🏠", "홈", "/m"},
            {"✅", "결재", "/appr"},
            {"💬", "메신저", "/chat"},
            {"🔔", "할 일", "/mywork"},
            {"🔍", "검색", "__find"},
            {"☰", "메뉴", null},
    };
    LinearLayout tabs;
    final TextView[] tabIcon = new TextView[TABS.length];
    final TextView[] tabLabel = new TextView[TABS.length];
    final TextView[] tabBadge = new TextView[TABS.length];
    String mobileJs = "";

    //  🔍 화면에서 글자 찾기(브라우저 기본 찾기) — 지금 보는 자료 안에서 바로 찾는다
    View findBar;
    EditText findInput;
    TextView findCount;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        BioLock.hook(getApplication());
        setContentView(R.layout.activity_main);
        web = findViewById(R.id.web);
        swipe = findViewById(R.id.swipe);
        splash = findViewById(R.id.splash);
        splashMsg = findViewById(R.id.splashMsg);
        ((TextView) findViewById(R.id.splashVer)).setText("v" + BuildConfig.VERSION_NAME);
        bar = findViewById(R.id.bar);
        tabs = findViewById(R.id.tabs);
        mobileJs = readAsset("mobile.js");
        buildTabs();
        buildFindBar();
        fitBars();

        fileLauncher = registerForActivityResult(new ActivityResultContracts.StartActivityForResult(), r -> {
            Uri[] out = null;
            if (r.getResultCode() == RESULT_OK) {
                Intent d = r.getData();
                if (d != null && d.getClipData() != null) {
                    int n = d.getClipData().getItemCount();
                    out = new Uri[n];
                    for (int i = 0; i < n; i++) out[i] = d.getClipData().getItemAt(i).getUri();
                } else if (d != null && d.getData() != null) {
                    out = new Uri[]{d.getData()};
                } else if (cameraUri != null) {
                    out = new Uri[]{cameraUri};      // 카메라로 찍은 사진
                }
            }
            if (fileCb != null) fileCb.onReceiveValue(out);
            fileCb = null;
            cameraUri = null;
        });
        permLauncher = registerForActivityResult(new ActivityResultContracts.RequestMultiplePermissions(), this::onPerms);
        notiLauncher = registerForActivityResult(new ActivityResultContracts.RequestPermission(), ok -> askBattery());

        CookieManager.getInstance().setAcceptCookie(true);
        setupWeb(web, false);
        swipe.setColorSchemeColors(Color.parseColor("#2954A5"));
        swipe.setOnRefreshListener(() -> web.reload());
        //  ⚠ 당겨서 새로 고침은 **화면이 맨 위일 때만**. 메일·메신저·결재 문서처럼 화면 안의 상자가 밀리는 곳은
        //    화면 자체는 늘 맨 위라, 상자를 위로 되돌리려 끌면 새로 고침이 되어 「스크롤이 안 된다」였다.
        //    → 손가락이 닿은 곳이 이미 밀려 내려간 상자 안이면 mobile.js 가 알려 준다(innerScrolled).
        swipe.setOnChildScrollUpCallback((parent, child) -> web.getScrollY() > 0 || innerScrolled);

        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                if (findBar != null && findBar.getVisibility() == View.VISIBLE) {
                    hideFind();        //  찾기 줄이 떠 있으면 먼저 닫는다
                    return;
                }
                if (web.canGoBack()) {
                    web.goBack();
                    return;
                }
                finish();       //  ⭐ v2: 뒤로 = 앱 화면으로
            }
        });
        openFromIntent(getIntent());
        start();
    }

    // ── 어느 주소로 붙을까 ─────────────────────────────────────
    void start() {
        splash.setVisibility(View.VISIBLE);
        splashMsg.setText("연결하는 중…");
        new Thread(() -> {
            String u = pick();
            runOnUiThread(() -> {
                if (u == null) {
                    showOffline();
                    return;
                }
                base = u;
                getSharedPreferences("hanil", MODE_PRIVATE).edit().putString("base", u).apply();
                if (pendingOpen != null) {          //  🔔 쪽지 알림을 눌러 켰으면 그 대화방으로
                    web.loadUrl(u + pendingOpen);
                    pendingOpen = null;
                } else {
                    web.loadUrl(u + "/m");      //  ⭐ 폰은 PC 첫 화면이 아니라 폰용 첫 화면(/m)으로
                }
                new Thread(() -> checkPortal(u)).start();     //  ⭐ v2: 앱 새 판·쪽지 알림은 앱 첫 화면(MainActivity)이 맡는다
            });
        }).start();
    }

    String pick() {
        //  ⭐ v2: 앱 첫 화면이 이미 고른 주소가 있으면 그대로(또 두드리지 않는다)
        if (Api.base != null) return Api.base;
        //  ⭐ 회사 와이파이일 때만 사내 서버를 먼저 두드린다(밖에서 사내 주소를 두드리면 한참 기다린다)
        if (onWifi() && probe(LAN, 1500)) return LAN;
        if (probe(WAN, 5000)) return WAN;
        if (probe(LAN, 1500)) return LAN;
        return null;
    }

    boolean onWifi() {
        try {
            ConnectivityManager cm = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
            Network n = cm.getActiveNetwork();
            NetworkCapabilities c = n == null ? null : cm.getNetworkCapabilities(n);
            return c != null && (c.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                    || c.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET));
        } catch (Exception e) {
            return false;
        }
    }

    static boolean probe(String u, int ms) {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(u + "/").openConnection();
            c.setConnectTimeout(ms);
            c.setReadTimeout(ms + 2000);
            c.setInstanceFollowRedirects(false);
            int code = c.getResponseCode();
            return code > 0 && code < 500;
        } catch (Exception e) {
            return false;
        } finally {
            if (c != null) c.disconnect();
        }
    }

    void showOffline() {
        splash.setVisibility(View.GONE);
        web.loadUrl("file:///android_asset/offline.html");
    }

    // ── 화면(WebView) 설정 ─────────────────────────────────────
    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    void setupWeb(WebView w, boolean isPopup) {
        WebSettings s = w.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setBuiltInZoomControls(true);
        s.setDisplayZoomControls(false);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setSupportMultipleWindows(true);
        s.setJavaScriptCanOpenWindowsAutomatically(true);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE);
        s.setUserAgentString(s.getUserAgentString() + " HanilPortalApp/" + BuildConfig.VERSION_NAME);
        CookieManager.getInstance().setAcceptThirdPartyCookies(w, true);

        w.addJavascriptInterface(new Bridge(w), "HanilApp");
        if (WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)) {
            //  ⭐ 모든 틀(iframe)의 맨 앞에서 window.print 를 잇는다(라벨 인쇄는 틀 안에서 한다)
            WebViewCompat.addDocumentStartJavaScript(w, PRINT_JS, Collections.singleton("*"));
            //  📱 폰 화면 손보기(assets/mobile.js)를 **화면이 그려지기 전에** 끼운다 — 다 그린 뒤에 끼우면
            //     PC 모양이 먼저 깜빡 보이고, 포털의 「화면 전체 줄이기」가 먼저 돌아 버린다.
            //     ⚠ 포털 주소에서만. 새 창(인쇄 미리보기)은 종이 모양 그대로 두라고 표시를 먼저 한다.
            if (!mobileJs.isEmpty()) {
                java.util.Set<String> portal = new java.util.HashSet<>(java.util.Arrays.asList(LAN, WAN));
                WebViewCompat.addDocumentStartJavaScript(w, (isPopup ? "window.__hanilPopup=1;" : "") + mobileJs, portal);
            }
        }
        w.setWebViewClient(new Client(isPopup));
        w.setWebChromeClient(new Chrome());
        w.setDownloadListener((url, ua, cd, mime, len) -> download(w, url, ua, cd, mime));
    }

    class Client extends WebViewClient {
        final boolean isPopup;

        Client(boolean isPopup) {
            this.isPopup = isPopup;
        }

        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
            Uri u = req.getUrl();
            String scheme = u.getScheme() == null ? "" : u.getScheme().toLowerCase();
            if (scheme.equals("http") || scheme.equals("https")) {
                if (isPortalHost(u.getHost()) || !req.isForMainFrame()) return false;
                openOutside(u);          // 포털 밖 누리집은 브라우저로
                return true;
            }
            if (scheme.equals("blob") || scheme.equals("data") || scheme.equals("about") || scheme.equals("file")) {
                return false;
            }
            //  전화·문자·메일·카카오 등
            try {
                if (scheme.equals("intent")) {
                    Intent it = Intent.parseUri(u.toString(), Intent.URI_INTENT_SCHEME);
                    try {
                        startActivity(it);
                    } catch (ActivityNotFoundException e) {
                        String fb = it.getStringExtra("browser_fallback_url");
                        if (fb != null) openOutside(Uri.parse(fb));
                    }
                } else {
                    startActivity(new Intent(Intent.ACTION_VIEW, u));
                }
            } catch (Exception e) {
                Toast.makeText(WebActivity.this, "열 수 있는 앱이 없습니다", Toast.LENGTH_SHORT).show();
            }
            return true;
        }

        @Override
        public void onPageStarted(WebView view, String url, android.graphics.Bitmap favicon) {
            if (!isPopup) bar.setVisibility(View.VISIBLE);
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            if (!WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)) {
                view.evaluateJavascript(PRINT_JS, null);
            }
            view.evaluateJavascript(REMEMBER_JS, null);
            Uri pu = Uri.parse(url);
            //  (문서 맨 앞에 끼우지 못하는 옛 WebView 를 위한 예비 — 두 번 돌지 않게 mobile.js 가 막는다)
            if (isPortalHost(pu.getHost()) && !mobileJs.isEmpty()) {
                view.evaluateJavascript((isPopup ? "window.__hanilPopup=1;" : "") + mobileJs, null);
            }
            if (!isPopup) selectTab(pu.getPath());
            CookieManager.getInstance().flush();
            if (!isPopup) {
                bar.setVisibility(View.GONE);
                swipe.setRefreshing(false);
                splash.setVisibility(View.GONE);
            }
        }

        @Override
        public void doUpdateVisitedHistory(WebView view, String url, boolean isReload) {
            if (!isPopup) selectTab(Uri.parse(url).getPath());
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError err) {
            if (req.isForMainFrame() && !isPopup) showOffline();
        }
    }

    class Chrome extends WebChromeClient {
        @Override
        public void onProgressChanged(WebView view, int p) {
            bar.setProgress(p);
        }

        // 📎 파일 올리기 — 사진이면 카메라도 고를 수 있게
        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> cb, FileChooserParams params) {
            if (fileCb != null) fileCb.onReceiveValue(null);
            fileCb = cb;
            fileParams = params;
            if (wantsCamera(params) && !granted(Manifest.permission.CAMERA)) {
                permPurpose = 2;
                permLauncher.launch(new String[]{Manifest.permission.CAMERA});
            } else {
                openChooser();
            }
            return true;
        }

        // 📷 화면이 카메라를 쓰려 할 때(QR·바코드 찍기)
        @Override
        public void onPermissionRequest(PermissionRequest r) {
            runOnUiThread(() -> {
                boolean video = false;
                for (String res : r.getResources()) {
                    if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(res)) video = true;
                }
                if (!video) {
                    r.deny();
                    return;
                }
                if (granted(Manifest.permission.CAMERA)) {
                    r.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
                } else {
                    pendingPerm = r;
                    permPurpose = 1;
                    permLauncher.launch(new String[]{Manifest.permission.CAMERA});
                }
            });
        }

        // 📍 위치(기사님 화면)
        @Override
        public void onGeolocationPermissionsShowPrompt(String origin, GeolocationPermissions.Callback cb) {
            if (granted(Manifest.permission.ACCESS_FINE_LOCATION) || granted(Manifest.permission.ACCESS_COARSE_LOCATION)) {
                cb.invoke(origin, true, false);
            } else {
                geoCb = cb;
                geoOrigin = origin;
                permPurpose = 3;
                permLauncher.launch(new String[]{Manifest.permission.ACCESS_FINE_LOCATION,
                        Manifest.permission.ACCESS_COARSE_LOCATION});
            }
        }

        // 🪟 새 창(미리보기·인쇄 창) — 앱 안에 덮어 띄운다
        @Override
        public boolean onCreateWindow(WebView view, boolean isDialog, boolean userGesture, Message resultMsg) {
            WebView pw = new WebView(WebActivity.this);
            setupWeb(pw, true);
            showPopup(pw);
            WebView.WebViewTransport t = (WebView.WebViewTransport) resultMsg.obj;
            t.setWebView(pw);
            resultMsg.sendToTarget();
            return true;
        }

        @Override
        public void onCloseWindow(WebView window) {
            if (popup != null) popup.dismiss();
        }
    }

    void showPopup(WebView pw) {
        if (popup != null) popup.dismiss();
        Dialog d = new Dialog(this, android.R.style.Theme_Material_Light_NoActionBar_Fullscreen);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        LinearLayout top = new LinearLayout(this);
        top.setBackgroundColor(Color.parseColor("#1b2a4a"));
        top.setGravity(Gravity.CENTER_VERTICAL | Gravity.END);
        Button close = new Button(this);
        close.setText("✕ 닫기");
        close.setOnClickListener(v -> d.dismiss());
        top.addView(close);
        box.addView(top, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        box.addView(pw, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
        d.setContentView(box);
        d.setOnDismissListener(x -> {
            pw.destroy();
            if (popup == d) popup = null;
        });
        d.setOnKeyListener((dlg, code, ev) -> {
            if (code == android.view.KeyEvent.KEYCODE_BACK && ev.getAction() == android.view.KeyEvent.ACTION_UP) {
                if (pw.canGoBack()) pw.goBack(); else d.dismiss();
                return true;
            }
            return false;
        });
        popup = d;
        d.show();
    }

    // ── 권한 ───────────────────────────────────────────────────
    boolean granted(String p) {
        return ContextCompat.checkSelfPermission(this, p) == PackageManager.PERMISSION_GRANTED;
    }

    void onPerms(Map<String, Boolean> res) {
        boolean ok = false;
        for (Boolean b : res.values()) if (Boolean.TRUE.equals(b)) ok = true;
        if (permPurpose == 1 && pendingPerm != null) {
            if (ok) pendingPerm.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
            else pendingPerm.deny();
            pendingPerm = null;
        } else if (permPurpose == 2) {
            openChooser();          // 카메라를 거절해도 갤러리·파일은 고를 수 있게
        } else if (permPurpose == 3 && geoCb != null) {
            geoCb.invoke(geoOrigin, ok, false);
            geoCb = null;
        }
        permPurpose = 0;
    }

    // ── 파일 고르기 ────────────────────────────────────────────
    static boolean wantsCamera(WebChromeClient.FileChooserParams p) {
        if (p == null) return false;
        if (p.isCaptureEnabled()) return true;
        String[] acc = p.getAcceptTypes();
        if (acc == null || acc.length == 0) return true;
        for (String a : acc) {
            if (a == null || a.isEmpty() || a.startsWith("image") || a.equals("*/*")) return true;
        }
        return false;
    }

    void openChooser() {
        if (fileCb == null) return;
        Intent pick;
        try {
            pick = fileParams.createIntent();
        } catch (Exception e) {
            pick = new Intent(Intent.ACTION_GET_CONTENT).setType("*/*").addCategory(Intent.CATEGORY_OPENABLE);
        }
        if (fileParams != null && fileParams.getMode() == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE) {
            pick.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        }
        Intent chooser = Intent.createChooser(pick, "파일 고르기");
        if (wantsCamera(fileParams) && granted(Manifest.permission.CAMERA)) {
            try {
                File dir = new File(getCacheDir(), "camera");
                //noinspection ResultOfMethodCallIgnored
                dir.mkdirs();
                File f = new File(dir, "photo_" + System.currentTimeMillis() + ".jpg");
                cameraUri = FileProvider.getUriForFile(this, getPackageName() + ".files", f);
                Intent cam = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
                cam.putExtra(MediaStore.EXTRA_OUTPUT, cameraUri);
                cam.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                chooser.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{cam});
            } catch (Exception e) {
                cameraUri = null;
            }
        }
        try {
            fileLauncher.launch(chooser);
        } catch (Exception e) {
            fileCb.onReceiveValue(null);
            fileCb = null;
        }
    }

    // ── 내려받기 ───────────────────────────────────────────────
    void download(WebView w, String url, String ua, String cd, String mime) {
        if (url.startsWith("blob:") || url.startsWith("data:")) {
            //  ⚠ blob: 은 그 화면 안에서만 읽힌다 → 화면에서 읽어 앱으로 넘긴다
            String js = "(function(){var u=" + jsStr(url) + ";fetch(u).then(function(r){return r.blob();}).then(function(b){"
                    + "var fr=new FileReader();fr.onloadend=function(){var s=String(fr.result);"
                    + "HanilApp.saveBase64(" + jsStr(URLUtil.guessFileName(url, cd, mime)) + ",b.type||" + jsStr(mime == null ? "" : mime)
                    + ",s.substring(s.indexOf(',')+1));};fr.readAsDataURL(b);}).catch(function(e){alert('내려받지 못했습니다: '+e);});})();";
            w.evaluateJavascript(js, null);
            return;
        }
        //  🧊 도면(3D STEP·IGES · 2D DWG·DXF)은 내려받지 않고 앱 안 도면 보기로 연다(저장은 그 화면의 「⬇ 저장」)
        String n3 = Viewer3dActivity.fileName(url, cd);
        if (Viewer3dActivity.is3d(n3) || Viewer3dActivity.is3d(url)) {
            Viewer3dActivity.open(this, url, n3, ua);
            return;
        }
        try {
            String name = URLUtil.guessFileName(url, cd, mime);
            DownloadManager.Request r = new DownloadManager.Request(Uri.parse(url));
            String cookie = CookieManager.getInstance().getCookie(url);
            if (cookie != null) r.addRequestHeader("Cookie", cookie);
            r.addRequestHeader("User-Agent", ua);
            r.setMimeType(mime);
            r.setTitle(name);
            r.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            r.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name);
            ((DownloadManager) getSystemService(DOWNLOAD_SERVICE)).enqueue(r);
            Toast.makeText(this, "내려받는 중: " + name, Toast.LENGTH_SHORT).show();
        } catch (Exception e) {
            openOutside(Uri.parse(url));
        }
    }

    static String jsStr(String s) {
        StringBuilder b = new StringBuilder("'");
        for (char c : (s == null ? "" : s).toCharArray()) {
            if (c == '\'' || c == '\\') b.append('\\').append(c);
            else if (c == '\n') b.append("\\n");
            else if (c == '\r') b.append("\\r");
            else b.append(c);
        }
        return b.append("'").toString();
    }

    void saveFile(String name, String mime, byte[] data) throws Exception {
        saveToDownloads(this, name, mime, data);
    }

    //  다운로드 폴더에 저장(3D 보기 화면도 같이 쓴다)
    static void saveToDownloads(Context ctx, String name, String mime, byte[] data) throws Exception {
        if (mime == null || mime.isEmpty()) {
            String ext = MimeTypeMap.getFileExtensionFromUrl(name);
            mime = ext == null ? null : MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext);
            if (mime == null) mime = "application/octet-stream";
        }
        if (Build.VERSION.SDK_INT >= 29) {
            ContentValues v = new ContentValues();
            v.put(MediaStore.Downloads.DISPLAY_NAME, name);
            v.put(MediaStore.Downloads.MIME_TYPE, mime);
            Uri uri = ctx.getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
            if (uri == null) throw new Exception("저장할 곳을 만들지 못했습니다");
            try (OutputStream o = ctx.getContentResolver().openOutputStream(uri)) {
                if (o == null) throw new Exception("저장하지 못했습니다");
                o.write(data);
            }
        } else {
            File dir = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS);
            if (!dir.exists() || !dir.canWrite()) dir = ctx.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
            try (FileOutputStream o = new FileOutputStream(new File(dir, name))) {
                o.write(data);
            }
        }
    }

    // ── 인쇄 ───────────────────────────────────────────────────
    void printWebView(WebView w, String job) {
        PrintManager pm = (PrintManager) getSystemService(Context.PRINT_SERVICE);
        pm.print(job, w.createPrintDocumentAdapter(job), new PrintAttributes.Builder().build());
    }

    void printHtml(String html, String baseUrl) {
        WebView pw = new WebView(this);
        pw.getSettings().setJavaScriptEnabled(false);
        printers.add(pw);
        pw.setWebViewClient(new WebViewClient() {
            boolean done;

            @Override
            public void onPageFinished(WebView view, String url) {
                if (done) return;
                done = true;
                //  ⚠ 그림(QR·사진)이 다 그려질 틈을 조금 준다
                new Handler(Looper.getMainLooper()).postDelayed(() -> {
                    printWebView(view, "한일 포털 인쇄");
                    new Handler(Looper.getMainLooper()).postDelayed(() -> printers.remove(view), 60000);
                }, 600);
            }
        });
        pw.loadDataWithBaseURL(baseUrl, html, "text/html", "utf-8", null);
    }

    // ── 화면 ↔ 앱 ──────────────────────────────────────────────
    volatile boolean innerScrolled;

    class Bridge {
        final WebView owner;

        Bridge(WebView owner) {
            this.owner = owner;
        }

        @JavascriptInterface
        public String version() {
            return BuildConfig.VERSION_NAME;
        }

        @JavascriptInterface
        public void retry() {
            runOnUiThread(WebActivity.this::start);
        }

        @JavascriptInterface
        public void printPage() {
            runOnUiThread(() -> printWebView(owner, "한일 포털 인쇄"));
        }

        @JavascriptInterface
        public void printHtml(String html, String baseUrl) {
            runOnUiThread(() -> WebActivity.this.printHtml(html, baseUrl));
        }

        //  손가락이 닿은 곳이 위로 더 밀 수 있는 상자 안인가(당겨서 새로 고침을 막는다)
        @JavascriptInterface
        public void innerScroll(boolean v) {
            innerScrolled = v;
        }

        @JavascriptInterface
        public void badges(int appr, int chat, int todo) {
            runOnUiThread(() -> {
                setBadge(1, appr);
                setBadge(2, chat);
                setBadge(3, todo);
            });
        }

        @JavascriptInterface
        public void saveBase64(String name, String mime, String b64) {
            try {
                byte[] data = Base64.decode(b64, Base64.DEFAULT);
                String n = (name == null || name.isEmpty()) ? "hanil-" + System.currentTimeMillis() : name;
                saveFile(n, mime, data);
                runOnUiThread(() -> Toast.makeText(WebActivity.this, "다운로드 폴더에 저장했습니다: " + n, Toast.LENGTH_LONG).show());
            } catch (Exception e) {
                runOnUiThread(() -> Toast.makeText(WebActivity.this, "저장하지 못했습니다: " + e.getMessage(), Toast.LENGTH_LONG).show());
            }
        }
    }

    // ── 저절로 새 판 ───────────────────────────────────────────
    //  ⭐ 포털이 새 판으로 바뀌면 앱도 따라간다. 둘로 나눈다:
    //    ① 포털 화면 — 앱은 화면을 포털에서 그대로 받으므로 새로 깔 것이 없다.
    //       다만 WebView 가 옛 화면(js·css)을 쥐고 있을 수 있어 /api/version 이 바뀌면 캐시를 비우고 다시 연다.
    //    ② 앱 자체(APK) — 포털 「앱 받기」에 더 높은 code 의 hanil-staff.apk 가 올라오면
    //       앱이 스스로 받아서 바로 설치 화면을 띄운다(「설치」 한 번만 누르면 된다).
    //  ⚠ 안드로이드는 사람이 「설치」를 누르지 않으면 앱을 바꿀 수 없다(회사 관리 폰이 아니면). 그 한 번은 남는다.
    //  ⚠ 켤 때, 그리고 다시 앱으로 돌아올 때 묻는다(너무 자주 묻지 않게 5분에 한 번).
    long lastCheck;
    boolean apkBusy;
    String apkAsked;    // 「나중에」를 누른 판 — 앱을 다시 켜기 전까지 또 안 묻는다

    void checkUpdate(String u) {
        long now = System.currentTimeMillis();
        if (now - lastCheck < 5 * 60 * 1000) return;
        lastCheck = now;
        new Thread(() -> {
            checkPortal(u);
            checkApk(u);
        }).start();
    }

    String httpGet(String url) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        try {
            c.setConnectTimeout(4000);
            c.setReadTimeout(6000);
            c.setUseCaches(false);
            java.io.InputStream in = c.getInputStream();
            java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();
            byte[] buf = new byte[4096];
            int r;
            while ((r = in.read(buf)) > 0) out.write(buf, 0, r);
            return out.toString("UTF-8");
        } finally {
            c.disconnect();
        }
    }

    //  ① 포털 판이 바뀌었으면 옛 화면을 버린다
    void checkPortal(String u) {
        try {
            String v = new org.json.JSONObject(httpGet(u + "/api/version")).optString("version", "");
            if (v.isEmpty()) return;
            android.content.SharedPreferences sp = getSharedPreferences("hanil", MODE_PRIVATE);
            String old = sp.getString("portalVer", "");
            if (v.equals(old)) return;
            sp.edit().putString("portalVer", v).apply();
            if (old.isEmpty()) return;          //  처음 켠 것 — 비울 옛 화면이 없다
            runOnUiThread(() -> {
                web.clearCache(false);           //  ⚠ 로그인(쿠키)은 그대로 — 캐시만 비운다
                String cur = web.getUrl();
                if (cur == null || cur.startsWith("file:")) cur = u + "/m";
                web.loadUrl(cur);
                Toast.makeText(this, "포털이 새 판(v" + v + ")으로 바뀌어 화면을 새로 받았습니다", Toast.LENGTH_LONG).show();
            });
        } catch (Exception e) {
            //  못 물어봐도 앱은 그대로 쓴다
        }
    }

    //  ② 앱(APK) 새 판
    void checkApk(String u) {
        try {
            org.json.JSONObject a = new org.json.JSONObject(httpGet(u + "/api/app/version?app=staff")).optJSONObject("app");
            if (a == null || !a.optBoolean("ok")) return;
            int code = a.optInt("code", 0);
            if (code <= BuildConfig.VERSION_CODE) return;
            String ver = a.optString("version", "");
            String notes = a.optString("notes", "");
            String url = u + a.optString("url", "/app/staff.apk");
            String key = code + "";
            if (key.equals(apkAsked) || apkBusy) return;
            //  ⭐ 묻기 전에 먼저 받아 둔다 — 「설치」를 누르면 기다리지 않고 바로 뜬다
            File f = downloadApk(url, code);
            if (f == null) return;
            runOnUiThread(() -> {
                if (isFinishing()) return;
                new android.app.AlertDialog.Builder(this)
                        .setTitle("앱 새 판이 있습니다" + (ver.isEmpty() ? "" : " (v" + ver + ")"))
                        .setMessage((notes.isEmpty() ? "" : notes + "\n\n") + "지금 쓰는 판: v" + BuildConfig.VERSION_NAME
                                + "\n설치해도 로그인은 그대로 남습니다.")
                        .setPositiveButton("지금 설치", (d, w) -> installApk(f))
                        .setNegativeButton("나중에", (d, w) -> apkAsked = key)
                        .setCancelable(false)
                        .show();
            });
        } catch (Exception e) {
            //  못 물어봐도 앱은 그대로 쓴다
        }
    }

    File downloadApk(String url, int code) {
        apkBusy = true;
        HttpURLConnection c = null;
        try {
            File dir = new File(getCacheDir(), "update");
            dir.mkdirs();
            File f = new File(dir, "hanil-staff-" + code + ".apk");
            File[] olds = dir.listFiles();
            if (olds != null) for (File o : olds) if (!o.equals(f)) o.delete();
            c = (HttpURLConnection) new URL(url).openConnection();
            c.setConnectTimeout(5000);
            c.setReadTimeout(30000);
            int len = c.getContentLength();
            if (f.exists() && len > 0 && f.length() == len) return f;   //  이미 받아 둔 것
            File tmp = new File(dir, f.getName() + ".part");
            try (java.io.InputStream in = c.getInputStream(); OutputStream out = new FileOutputStream(tmp)) {
                byte[] buf = new byte[16384];
                int r;
                while ((r = in.read(buf)) > 0) out.write(buf, 0, r);
            }
            if (len > 0 && tmp.length() != len) { tmp.delete(); return null; }
            if (!tmp.renameTo(f)) return null;
            return f;
        } catch (Exception e) {
            return null;
        } finally {
            if (c != null) c.disconnect();
            apkBusy = false;
        }
    }

    File pendingApk;

    void installApk(File f) {
        //  ⚠ 안드로이드 8 이상은 「이 앱이 설치하는 것 허용」을 한 번 켜야 한다 — 꺼져 있으면 그 설정 화면으로 보낸다
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !getPackageManager().canRequestPackageInstalls()) {
            pendingApk = f;
            Toast.makeText(this, "「이 출처 허용」을 켜고 뒤로 오면 설치가 이어집니다", Toast.LENGTH_LONG).show();
            try {
                startActivity(new Intent(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:" + getPackageName())));
            } catch (Exception e) {
                Toast.makeText(this, "설정을 열지 못했습니다", Toast.LENGTH_SHORT).show();
            }
            return;
        }
        pendingApk = null;
        try {
            Uri uri = FileProvider.getUriForFile(this, getPackageName() + ".files", f);
            Intent i = new Intent(Intent.ACTION_VIEW);
            i.setDataAndType(uri, "application/vnd.android.package-archive");
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
        } catch (Exception e) {
            Toast.makeText(this, "설치 화면을 열지 못했습니다: " + e.getMessage(), Toast.LENGTH_LONG).show();
        }
    }

    // ── 🔔 메신저 새 쪽지 알림 ───────────────────────────────────
    //  ⭐ 앱을 닫아 두어도 새 쪽지가 오면 폰 알림(ChatWatch). 처음 한 번 「알림 허용」과 「배터리 제한 풀기」를 묻는다.
    //  ⚠ 배터리 제한을 풀어야 화면이 꺼져 있을 때도 제때 옵니다(안 풀면 몇 분씩 늦을 수 있다).
    String pendingOpen;
    ActivityResultLauncher<String> notiLauncher;

    void startChatNotify() {
        android.content.SharedPreferences sp = getSharedPreferences("hanil", MODE_PRIVATE);
        if (!sp.getBoolean("chatNotify", true)) return;
        ChatWatch.channels(this);
        ChatWatch.start(this);
        if (Build.VERSION.SDK_INT >= 33 && !granted(Manifest.permission.POST_NOTIFICATIONS)
                && !sp.getBoolean("askedNoti", false)) {
            sp.edit().putBoolean("askedNoti", true).apply();
            notiLauncher.launch(Manifest.permission.POST_NOTIFICATIONS);
            return;
        }
        askBattery();
    }

    void askBattery() {
        android.content.SharedPreferences sp = getSharedPreferences("hanil", MODE_PRIVATE);
        if (sp.getBoolean("askedBattery", false)) return;
        android.os.PowerManager pm = (android.os.PowerManager) getSystemService(POWER_SERVICE);
        if (pm.isIgnoringBatteryOptimizations(getPackageName())) return;
        sp.edit().putBoolean("askedBattery", true).apply();
        new android.app.AlertDialog.Builder(this)
                .setTitle("쪽지 알림을 제때 받으려면")
                .setMessage("화면이 꺼져 있을 때도 새 쪽지 알림이 늦지 않게, 다음 화면에서 「허용」을 눌러 주세요.\n(배터리는 거의 쓰지 않습니다)")
                .setPositiveButton("다음", (d, w) -> {
                    try {
                        startActivity(new Intent(android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                                Uri.parse("package:" + getPackageName())));
                    } catch (Exception e) {
                        //  이 폰에 그 화면이 없으면 넘어간다
                    }
                })
                .setNegativeButton("나중에", null)
                .show();
    }

    //  알림을 눌러 들어왔을 때 — 메신저의 그 대화방으로
    void openFromIntent(Intent i) {
        if (i == null) return;
        String path = i.getStringExtra("path");
        if (path == null) return;
        int cid = i.getIntExtra("cid", 0);
        String p = path + (cid > 0 ? "#hanilc=" + cid : "");
        i.removeExtra("path");
        if (base == null) {
            pendingOpen = p;
        } else {
            if (popup != null) popup.dismiss();
            web.loadUrl(base + p);
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        openFromIntent(intent);
    }

    // ── 화면 가장자리(상태 표시줄·안드로이드 버튼·자판) ─────────────
    //  ⚠ 안드로이드 15 부터는 앱이 화면 끝까지 그려져서, 그냥 두면 아래 탭이 안드로이드 버튼(◁ ○ □)에 가리고
    //    맨 위 글자가 시계·배터리 줄에 겹친다. 모든 판에서 똑같이 끝까지 그리게 하고, 가리는 만큼 비켜 앉는다.
    //  ⭐ 자판이 올라오면 아래 탭을 접고 그만큼 화면을 줄인다(입력 칸이 자판에 가리지 않게).
    void fitBars() {
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        WindowInsetsControllerCompat wc = WindowCompat.getInsetsController(getWindow(), getWindow().getDecorView());
        wc.setAppearanceLightStatusBars(false);            //  위: 남색 바탕에 흰 시계
        if (Build.VERSION.SDK_INT >= 27) {
            getWindow().setNavigationBarColor(Color.WHITE);  //  아래: 흰 바탕에 짙은 버튼(아래 탭과 한 몸처럼)
            wc.setAppearanceLightNavigationBars(true);
        }
        View root = findViewById(R.id.root);
        View line = findViewById(R.id.tabsLine);
        ViewCompat.setOnApplyWindowInsetsListener(root, (v, in) -> {
            Insets sys = in.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            Insets ime = in.getInsets(WindowInsetsCompat.Type.ime());
            boolean kb = in.isVisible(WindowInsetsCompat.Type.ime()) && ime.bottom > sys.bottom;
            v.setPadding(sys.left, sys.top, sys.right, kb ? ime.bottom : 0);
            //  ⭐ v2: 아래 탭은 쓰지 않는다(앱 화면이 메뉴를 맡는다) — 바닥은 안드로이드 버튼만큼만 비운다
            tabs.setVisibility(View.GONE);
            line.setVisibility(View.GONE);
            if (!kb) v.setPadding(sys.left, sys.top, sys.right, sys.bottom);
            //  아래 탭은 제 높이(62dp) + 안드로이드 버튼 높이만큼 — 단추는 버튼 위에 앉는다
            ViewGroup.LayoutParams lp = tabs.getLayoutParams();
            int h = dp(62) + sys.bottom;
            if (lp.height != h) {
                lp.height = h;
                tabs.setLayoutParams(lp);
            }
            tabs.setPadding(0, 0, 0, sys.bottom);
            return WindowInsetsCompat.CONSUMED;
        });
    }

    // ── 아래 탭 ────────────────────────────────────────────────
    int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    void buildTabs() {
        for (int i = 0; i < TABS.length; i++) {
            final int idx = i;
            android.widget.FrameLayout cell = new android.widget.FrameLayout(this);
            LinearLayout col = new LinearLayout(this);
            col.setOrientation(LinearLayout.VERTICAL);
            col.setGravity(Gravity.CENTER);
            TextView ic = new TextView(this);
            ic.setText(TABS[i][0]);
            ic.setTextSize(21);
            ic.setGravity(Gravity.CENTER);
            TextView lb = new TextView(this);
            lb.setText(TABS[i][1]);
            lb.setTextSize(12);
            lb.setGravity(Gravity.CENTER);
            col.addView(ic);
            col.addView(lb);
            cell.addView(col, new android.widget.FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
            TextView bd = new TextView(this);
            bd.setTextColor(Color.WHITE);
            bd.setTextSize(11);
            bd.setGravity(Gravity.CENTER);
            bd.setPadding(dp(5), 0, dp(5), 0);
            android.graphics.drawable.GradientDrawable bg = new android.graphics.drawable.GradientDrawable();
            bg.setColor(Color.parseColor("#D93025"));
            bg.setCornerRadius(dp(9));
            bd.setBackground(bg);
            bd.setMinWidth(dp(18));
            bd.setVisibility(View.GONE);
            android.widget.FrameLayout.LayoutParams bp = new android.widget.FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(18));
            bp.gravity = Gravity.TOP | Gravity.CENTER_HORIZONTAL;
            bp.topMargin = dp(4);
            bp.leftMargin = dp(18);
            cell.addView(bd, bp);
            android.util.TypedValue tv = new android.util.TypedValue();
            getTheme().resolveAttribute(android.R.attr.selectableItemBackgroundBorderless, tv, true);
            cell.setForeground(ContextCompat.getDrawable(this, tv.resourceId));
            cell.setClickable(true);
            cell.setOnClickListener(v -> onTab(idx));
            tabs.addView(cell, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1f));
            tabIcon[i] = ic;
            tabLabel[i] = lb;
            tabBadge[i] = bd;
        }
        selectTab("/m");
    }

    // ── 🔍 화면에서 글자 찾기 ───────────────────────────────────
    //   브라우저 기본 찾기(WebView.findAllAsync)로, 지금 보는 자료 안에서 글자를 찾아 노랗게 표시한다.
    //   ▲▼ 로 다음/이전, ✕ 로 닫기. 포털 화면을 건드리지 않으니 어느 화면에서나 된다.
    void buildFindBar() {
        LinearLayout root = findViewById(R.id.root);
        LinearLayout bar2 = new LinearLayout(this);
        bar2.setOrientation(LinearLayout.HORIZONTAL);
        bar2.setGravity(Gravity.CENTER_VERTICAL);
        bar2.setBackgroundColor(Color.parseColor("#1b2a4a"));
        bar2.setPadding(dp(10), dp(6), dp(6), dp(6));
        bar2.setVisibility(View.GONE);

        findInput = new EditText(this);
        findInput.setHint("이 화면에서 찾기…");
        findInput.setHintTextColor(Color.parseColor("#9fb0cc"));
        findInput.setTextColor(Color.WHITE);
        findInput.setTextSize(16);
        findInput.setSingleLine(true);
        findInput.setImeOptions(EditorInfo.IME_ACTION_SEARCH);
        findInput.setBackgroundColor(Color.TRANSPARENT);
        bar2.addView(findInput, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        findCount = new TextView(this);
        findCount.setTextColor(Color.parseColor("#c7d2e6"));
        findCount.setTextSize(14);
        findCount.setPadding(dp(8), 0, dp(8), 0);
        bar2.addView(findCount);

        Button up = findBtn("▲"), dn = findBtn("▼"), cl = findBtn("✕");
        bar2.addView(up);
        bar2.addView(dn);
        bar2.addView(cl);
        up.setOnClickListener(v -> web.findNext(false));
        dn.setOnClickListener(v -> web.findNext(true));
        cl.setOnClickListener(v -> hideFind());

        findInput.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int a, int b, int c) {}
            public void onTextChanged(CharSequence s, int a, int b, int c) {}
            public void afterTextChanged(Editable s) {
                String t = s.toString();
                if (t.isEmpty()) {
                    web.clearMatches();
                    findCount.setText("");
                } else {
                    web.findAllAsync(t);
                }
            }
        });
        findInput.setOnEditorActionListener((v, id, ev) -> {
            web.findNext(true);
            return true;
        });
        web.setFindListener((active, count, done) -> {
            if (!done) return;
            findCount.setText(count == 0 ? "없음" : (active + 1) + " / " + count);
        });

        findBar = bar2;
        root.addView(bar2, 0);     //  맨 위에
    }

    Button findBtn(String t) {
        Button b = new Button(this);
        b.setText(t);
        b.setTextColor(Color.WHITE);
        b.setBackgroundColor(Color.parseColor("#2b3d63"));
        b.setTextSize(15);
        b.setPadding(dp(10), dp(4), dp(10), dp(4));
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.leftMargin = dp(4);
        b.setLayoutParams(lp);
        return b;
    }

    void showFind() {
        if (findBar == null) return;
        if (popup != null) popup.dismiss();
        findBar.setVisibility(View.VISIBLE);
        findInput.requestFocus();
        InputMethodManager imm = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
        if (imm != null) imm.showSoftInput(findInput, InputMethodManager.SHOW_IMPLICIT);
    }

    void hideFind() {
        if (findBar == null) return;
        findBar.setVisibility(View.GONE);
        web.clearMatches();
        findInput.setText("");
        findCount.setText("");
        InputMethodManager imm = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
        if (imm != null) imm.hideSoftInputFromWindow(findInput.getWindowToken(), 0);
    }

    void onTab(int i) {
        if (base == null) {           //  아직 못 붙었다 — 다시 붙어 본다
            start();
            return;
        }
        if (popup != null) popup.dismiss();
        String path = TABS[i][2];
        if ("__find".equals(path)) {     //  🔍 화면에서 글자 찾기
            showFind();
            return;
        }
        if (path == null) {
            web.evaluateJavascript("window.__hanilMenu?window.__hanilMenu():(location.href='/m')", null);
            return;
        }
        web.loadUrl(base + path);
    }

    boolean resumed;
    String chatPath = "";

    void selectTab(String path) {
        chatPath = path == null ? "" : path;
        ChatWatch.viewingChat = resumed && chatPath.startsWith("/chat");
        int sel = -1;
        if (path != null) {
            for (int i = 0; i < TABS.length; i++) {
                String p = TABS[i][2];
                if (p != null && (path.equals(p) || path.startsWith(p + "/"))) sel = i;
            }
        }
        for (int i = 0; i < TABS.length; i++) {
            if (tabLabel[i] == null) continue;
            int c = (i == sel) ? Color.parseColor("#2954A5") : Color.parseColor("#6B7684");
            tabLabel[i].setTextColor(c);
            tabLabel[i].setTypeface(null, i == sel ? android.graphics.Typeface.BOLD : android.graphics.Typeface.NORMAL);
            tabIcon[i].setAlpha(i == sel ? 1f : 0.65f);
        }
    }

    void setBadge(int i, int n) {
        TextView b = tabBadge[i];
        if (b == null) return;
        if (n > 0) {
            b.setText(n > 99 ? "99+" : String.valueOf(n));
            b.setVisibility(View.VISIBLE);
        } else {
            b.setVisibility(View.GONE);
        }
    }

    String readAsset(String name) {
        try (java.io.InputStream in = getAssets().open(name)) {
            java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int r;
            while ((r = in.read(buf)) > 0) out.write(buf, 0, r);
            return out.toString("UTF-8");
        } catch (Exception e) {
            return "";
        }
    }

    void openOutside(Uri u) {
        //  ⭐ 바깥 누리집도 크롬으로 넘기지 않고 앱 안 창으로
        String sc = u.getScheme() == null ? "" : u.getScheme().toLowerCase(java.util.Locale.ROOT);
        if (sc.equals("http") || sc.equals("https")) {
            FileViewActivity.openUrl(this, u.toString());
            return;
        }
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, u));
        } catch (Exception e) {
            Toast.makeText(this, "열 수 있는 앱이 없습니다", Toast.LENGTH_SHORT).show();
        }
    }

    @Override
    protected void onPause() {
        super.onPause();
        resumed = false;
        ChatWatch.viewingChat = false;
        CookieManager.getInstance().flush();
        web.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        BioLock.check(this);
        web.onResume();
        resumed = true;
        ChatWatch.viewingChat = chatPath.startsWith("/chat");
        //  설치 허용을 켜고 돌아왔으면 설치를 잇는다
        if (pendingApk != null && (Build.VERSION.SDK_INT < Build.VERSION_CODES.O || getPackageManager().canRequestPackageInstalls())) {
            installApk(pendingApk);
        } else if (base != null) {
            checkUpdate(base);      //  다시 앱으로 돌아올 때도 새 판을 본다(5분에 한 번)
        }
    }
}
