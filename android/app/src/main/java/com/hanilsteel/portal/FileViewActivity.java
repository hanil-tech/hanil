package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   📄 앱 안에서 보기 — 첨부·도면 밖 파일·바깥 링크를 크롬으로 넘기지 않고 앱 안에서
// ════════════════════════════════════════════════════════════════════
//   ⭐ 그림(확대) · 엑셀/CSV(시트별 표, SheetJS) · 워드 docx(mammoth) · 글자·HTML · 동영상 · 바깥 누리집(앱 안 창)
//   ⭐ PDF 는 포털 /pdfview(앱 안 창), 3D·DWG 는 도면 보기(Viewer3dActivity) — BaseActivity.openFile 이 가른다.
//   ⚠ 앱 안에서 못 그리는 것(한글 hwp · PPT · zip 등)만 「📥 폰에 저장」 / 「다른 앱으로 열기」를 사람이 고른다
//     — 저절로 크롬·다른 앱으로 튀어 나가지 않는다.
//   ⚠ 받은 파일(첨부)은 스크립트를 돌리지 않는다. 우리가 만든 보기 화면(엑셀·워드)만 스크립트를 쓴다.
//   extra: path(포털 주소)+name  또는  url(바깥 누리집)

import android.annotation.SuppressLint;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.util.Base64;
import android.view.View;
import android.webkit.JavascriptInterface;
import android.webkit.MimeTypeMap;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.LinearLayout;
import android.widget.ScrollView;

import androidx.core.content.FileProvider;

import java.io.File;
import java.nio.charset.Charset;
import java.nio.file.Files;
import java.util.Locale;

public class FileViewActivity extends BaseActivity {

    static final String IMG = "png jpg jpeg gif webp bmp svg";
    static final String SHEET = "xlsx xlsm xls csv ods";
    static final String WORD = "docx";
    static final String TEXT = "txt log json xml md ini cfg";
    static final String HTML = "html htm";
    static final String VIDEO = "mp4 webm m4v mov mp3 m4a wav ogg";

    WebView wv;
    File file;
    String name = "", path = "";

    static void open(BaseActivity a, String path, String name) {
        a.startActivity(new Intent(a, FileViewActivity.class).putExtra("path", path).putExtra("name", name));
    }

    static void openUrl(android.content.Context c, String url) {
        c.startActivity(new Intent(c, FileViewActivity.class).putExtra("url", url));
    }

    static String ext(String name) {
        String n = name == null ? "" : name.toLowerCase(Locale.ROOT).replaceAll("[?#].*$", "");
        int i = n.lastIndexOf('.');
        return i < 0 ? "" : n.substring(i + 1);
    }

    static boolean is(String list, String ext) {
        return !ext.isEmpty() && (" " + list + " ").contains(" " + ext + " ");
    }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        String url = getIntent().getStringExtra("url");
        if (url != null) {
            browse(url);
            return;
        }
        path = getIntent().getStringExtra("path");
        name = getIntent().getStringExtra("name");
        if (name == null || name.isEmpty()) name = Api.dec(path.replaceAll("[?#].*$", "").substring(path.lastIndexOf('/') + 1));
        setTitles(name, "받는 중…");
        addAction("📥", v -> save());
        run(() -> Api.download(this, path, name), f -> {
            file = f;
            setTitles(name, Ui.size(f.length()));
            show();
        });
    }

    @Override
    boolean onBack() {
        if (wv != null && getIntent().getStringExtra("url") != null && wv.canGoBack()) {
            wv.goBack();
            return true;
        }
        return false;
    }

    // ── 바깥 누리집 — 앱 안 창 ──
    @SuppressLint("SetJavaScriptEnabled")
    void browse(String url) {
        Uri u = Uri.parse(url);
        setTitles(u.getHost() == null ? "누리집" : u.getHost(), url);
        wv = new WebView(this);
        WebSettings s = wv.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setBuiltInZoomControls(true);
        s.setDisplayZoomControls(false);
        s.setAllowFileAccess(false);
        wv.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                String sc = req.getUrl().getScheme() == null ? "" : req.getUrl().getScheme();
                if (sc.equals("http") || sc.equals("https")) return false;
                //  전화·문자·메일·카카오 같은 것은 그 앱으로(이것은 크롬이 아니다)
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, req.getUrl()));
                } catch (Exception ignore) {
                    toast("열 수 있는 앱이 없습니다");
                }
                return true;
            }

            @Override
            public void onPageFinished(WebView view, String u2) {
                setTitles(view.getTitle() == null || view.getTitle().isEmpty() ? Uri.parse(u2).getHost() : view.getTitle(), u2);
            }
        });
        addAction("⟳", v -> wv.reload());
        setBody(wv);
        wv.loadUrl(url);
    }

    // ── 받은 파일 보이기 ──
    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    void show() {
        String e = ext(name);
        if (Viewer3dActivity.is3d(name)) {
            Viewer3dActivity.open(this, Api.url(path), name, Api.ua());
            finish();
            return;
        }
        if (e.equals("pdf")) {
            PdfActivity.open(this, path, name);
            finish();
            return;
        }
        boolean ours = is(SHEET, e) || is(WORD, e) || is(IMG, e) || is(VIDEO, e) || is(TEXT, e);
        if (!ours && !is(HTML, e)) {
            cannot(e);
            return;
        }
        wv = new WebView(this);
        WebSettings s = wv.getSettings();
        s.setBuiltInZoomControls(true);
        s.setDisplayZoomControls(false);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(!is(TEXT, e));
        s.setAllowFileAccess(true);           //  받아 둔 파일(앱 캐시)만 읽는다
        s.setAllowContentAccess(false);
        s.setJavaScriptEnabled(ours);         //  ⚠ 받은 HTML 은 스크립트를 돌리지 않는다
        s.setMediaPlaybackRequiresUserGesture(true);
        wv.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                String u = req.getUrl().toString();
                if (u.startsWith("http")) openUrl(FileViewActivity.this, u);
                return true;
            }
        });
        if (ours) wv.addJavascriptInterface(new Bridge(), "HanilFile");
        setBody(wv);
        String base = "file:///android_asset/viewer/";
        if (is(HTML, e)) {
            wv.loadUrl(Uri.fromFile(file).toString());
        } else if (is(IMG, e)) {
            wv.loadDataWithBaseURL(base, page("<div class=img><img src='" + Uri.fromFile(file) + "'></div>",
                    "body{background:#111}.img{min-height:100vh;display:flex;align-items:center;justify-content:center}img{max-width:100%;height:auto}"), "text/html", "utf-8", null);
        } else if (is(VIDEO, e)) {
            boolean audio = e.equals("mp3") || e.equals("m4a") || e.equals("wav") || e.equals("ogg");
            wv.loadDataWithBaseURL(base, page((audio ? "<audio controls style='width:100%;margin-top:40px' src='" : "<video controls playsinline style='width:100%' src='") + Uri.fromFile(file) + "'></" + (audio ? "audio" : "video") + ">",
                    "body{background:#111}"), "text/html", "utf-8", null);
        } else if (is(TEXT, e)) {
            wv.loadDataWithBaseURL(base, page("<pre>" + esc(readText(file)) + "</pre>",
                    "pre{white-space:pre-wrap;word-break:break-all;font:14px/1.5 monospace;margin:12px}"), "text/html", "utf-8", null);
        } else if (is(SHEET, e)) {
            wv.loadDataWithBaseURL(base, sheetPage(e.equals("csv")), "text/html", "utf-8", null);
        } else {
            wv.loadDataWithBaseURL(base, wordPage(), "text/html", "utf-8", null);
        }
    }

    /** 앱 안에서 못 그리는 파일 — 사람이 고른다 */
    void cannot(String e) {
        ScrollView sv = new ScrollView(this);
        LinearLayout col = Ui.vbox(this);
        int p = Ui.dp(this, 16);
        col.setPadding(p, p, p, p);
        sv.addView(col);
        col.addView(Ui.empty(this, "📄", name, (e.isEmpty() ? "이 파일" : e.toUpperCase(Locale.ROOT) + " 파일") + "은 앱 안에서 바로 볼 수 없습니다 (" + Ui.size(file.length()) + ")"));
        Ui.add(col, Ui.button(this, "📥 폰에 저장 (다운로드 폴더)", true, v -> save()), 12);
        Ui.add(col, Ui.button(this, "다른 앱으로 열기 (한컴뷰어·엑셀 등)", false, v -> other()), 10);
        if (e.equals("hwp") || e.equals("hwpx")) Ui.add(col, Ui.mute(this, "한글 파일은 「한컴오피스 Viewer」 앱이 있으면 「다른 앱으로 열기」로 볼 수 있습니다."), 12);
        setBody(sv);
    }

    void save() {
        if (file == null) return;
        run(() -> {
            String mime = MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext(name));
            WebActivity.saveToDownloads(this, name, mime, Files.readAllBytes(file.toPath()));
            return true;
        }, r -> toast("📥 다운로드 폴더에 저장했습니다 — " + name));
    }

    void other() {
        try {
            Uri uri = FileProvider.getUriForFile(this, getPackageName() + ".files", file);
            String mime = MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext(name));
            Intent i = new Intent(Intent.ACTION_VIEW);
            i.setDataAndType(uri, mime == null ? "application/octet-stream" : mime);
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            startActivity(Intent.createChooser(i, name));
        } catch (ActivityNotFoundException e) {
            alert("열 앱이 없습니다", "이 파일을 여는 앱이 폰에 없습니다. 「폰에 저장」을 눌러 두세요.");
        } catch (Exception e) {
            alert("열지 못했습니다", String.valueOf(e.getMessage()));
        }
    }

    /** 보기 화면 스크립트가 파일을 읽어 가는 창구 */
    final class Bridge {
        @JavascriptInterface
        public String b64() {
            try {
                return Base64.encodeToString(Files.readAllBytes(file.toPath()), Base64.NO_WRAP);
            } catch (Exception e) {
                return "";
            }
        }

        @JavascriptInterface
        public String text() {
            return readText(file);
        }

        @JavascriptInterface
        public String name() {
            return name;
        }
    }

    /** UTF-8 로 읽어 깨지면 한국어 윈도우(EUC-KR) 로 */
    static String readText(File f) {
        try {
            byte[] b = Files.readAllBytes(f.toPath());
            if (b.length > 4_000_000) b = java.util.Arrays.copyOf(b, 4_000_000);
            String s = new String(b, Charset.forName("UTF-8"));
            if (s.indexOf('\uFFFD') >= 0) s = new String(b, Charset.forName("MS949"));
            if (s.startsWith("\uFEFF")) s = s.substring(1);
            return s;
        } catch (Exception e) {
            return "(읽지 못했습니다: " + e.getMessage() + ")";
        }
    }

    static String esc(String s) {
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;");
    }

    static String page(String body, String css) {
        return "<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1,maximum-scale=10,user-scalable=yes'>"
                + "<style>html,body{margin:0;font-family:sans-serif;color:#111}" + css + "</style></head><body>" + body + "</body></html>";
    }

    static final String TABLE_CSS = "body{background:#f4f6fa}.tabs{position:sticky;top:0;background:#fff;border-bottom:1px solid #e3e8f0;white-space:nowrap;overflow-x:auto;padding:8px;z-index:2}"
            + ".tabs button{border:1px solid #e3e8f0;background:#fff;border-radius:99px;padding:6px 14px;margin-right:6px;font-size:14px}"
            + ".tabs button.on{background:#1E5BB8;color:#fff;border-color:#1E5BB8;font-weight:700}"
            + ".wrap{overflow:auto;padding:8px}table{border-collapse:collapse;background:#fff;font-size:13px}"
            + "td,th{border:1px solid #d5dbe5;padding:4px 7px;white-space:nowrap;vertical-align:top}th{background:#eef1f6;color:#555;font-weight:600;position:sticky;left:0}"
            + ".msg{padding:40px 16px;text-align:center;color:#6b7280}";

    static String sheetPage(boolean csv) {
        return page("<div class=tabs id=tabs></div><div class=wrap id=out><div class=msg>여는 중…</div></div>"
                        + "<script src='xlsx.full.min.js'></script><script>"
                        + "function esc(s){return String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))}"
                        + "try{var wb=" + (csv ? "XLSX.read(HanilFile.text(),{type:'string'})" : "XLSX.read(HanilFile.b64(),{type:'base64',cellDates:true})") + ";"
                        + "var tabs=document.getElementById('tabs'),out=document.getElementById('out');"
                        + "function show(n){[].forEach.call(tabs.children,b=>b.className=b.textContent===n?'on':'');"
                        + "var ws=wb.Sheets[n];if(!ws||!ws['!ref']){out.innerHTML='<div class=msg>빈 시트입니다</div>';return}"
                        + "var r=XLSX.utils.decode_range(ws['!ref']);var max=Math.min(r.e.r,r.s.r+1999);"
                        + "var h='<table><tr><th></th>';for(var c=r.s.c;c<=r.e.c;c++)h+='<th>'+XLSX.utils.encode_col(c)+'</th>';h+='</tr>';"
                        + "for(var i=r.s.r;i<=max;i++){h+='<tr><th>'+(i+1)+'</th>';for(var c=r.s.c;c<=r.e.c;c++){var x=ws[XLSX.utils.encode_cell({r:i,c:c})];h+='<td>'+(x?esc(x.w!=null?x.w:x.v):'')+'</td>'}h+='</tr>'}"
                        + "h+='</table>';if(max<r.e.r)h+='<div class=msg>앞 2,000줄만 보입니다 (모두 '+(r.e.r-r.s.r+1)+'줄)</div>';out.innerHTML=h}"
                        + "wb.SheetNames.forEach(n=>{var b=document.createElement('button');b.textContent=n;b.onclick=()=>show(n);tabs.appendChild(b)});"
                        + "if(wb.SheetNames.length<2)tabs.style.display='none';show(wb.SheetNames[0]);"
                        + "}catch(e){document.getElementById('out').innerHTML='<div class=msg>엑셀 파일을 읽지 못했습니다<br><small>'+esc(e.message)+'</small></div>'}"
                        + "</script>",
                TABLE_CSS);
    }

    static String wordPage() {
        return page("<div id=out class=doc><div class=msg>여는 중…</div></div>"
                        + "<script src='mammoth.browser.min.js'></script><script>"
                        + "function b2a(b){var s=atob(b),a=new Uint8Array(s.length);for(var i=0;i<s.length;i++)a[i]=s.charCodeAt(i);return a.buffer}"
                        + "mammoth.convertToHtml({arrayBuffer:b2a(HanilFile.b64())}).then(function(r){document.getElementById('out').innerHTML=r.value||'<div class=msg>내용이 없습니다</div>'})"
                        + ".catch(function(e){document.getElementById('out').innerHTML='<div class=msg>워드 파일을 읽지 못했습니다<br><small>'+e.message+'</small></div>'});"
                        + "</script>",
                ".doc{padding:16px;font-size:15px;line-height:1.6;word-break:keep-all}.doc img{max-width:100%}.doc table{border-collapse:collapse;max-width:100%}.doc td,.doc th{border:1px solid #ccc;padding:4px 6px}.msg{padding:40px 16px;text-align:center;color:#6b7280}");
    }

    @Override
    protected void onDestroy() {
        if (wv != null) {
            wv.removeJavascriptInterface("HanilFile");
            wv.destroy();
        }
        super.onDestroy();
    }
}
