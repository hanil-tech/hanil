package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   📄 PDF 보기 — 앱 안에서 바로(도면 · 첨부)
// ════════════════════════════════════════════════════════════════════
//   🐞 2026-12-24 사용자 「도면 확인 시 화면은 뜨는데 도면이 안 나와」
//   ⚠⚠ 예전엔 포털 /pdfview 를 열었다. 그 화면은 PDF 읽개(pdf.js)를 **바깥 사이트(cdnjs)에서 매번 받아 온다** —
//     폰이 그곳에 못 닿으면(회사 와이파이 막힘 · 느린 망) 틀만 뜨고 도면은 끝내 안 나온다.
//   ⭐ 이제 파일을 받아 **안드로이드에 들어 있는 PDF 그리개(PdfRenderer)** 로 쪽마다 그림으로 만들어 보인다.
//     바깥 사이트가 필요 없다. 두 손가락으로 크게 · 끌어서 이동(WebView 확대 그대로).
//   ⚠ 못 받으면 까닭을 그대로 적는다(권한 403 · 접속 제한 · 없는 파일).

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.pdf.PdfRenderer;
import android.os.Bundle;
import android.os.ParcelFileDescriptor;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;

public class PdfActivity extends BaseActivity {

    static void open(Context c, String path, String name) {
        c.startActivity(new Intent(c, PdfActivity.class).putExtra("path", path).putExtra("name", name));
    }

    WebView wv;
    volatile boolean gone;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        String path = getIntent().getStringExtra("path");
        String name = getIntent().getStringExtra("name");
        setTitles(name == null ? "PDF" : name, "받는 중…");
        wv = new WebView(this);
        WebSettings ws = wv.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setAllowFileAccess(true);
        ws.setUseWideViewPort(true);
        ws.setLoadWithOverviewMode(true);
        ws.setBuiltInZoomControls(true);
        ws.setDisplayZoomControls(false);
        wv.setBackgroundColor(0xFF525659);
        wv.setWebViewClient(new WebViewClient());
        setBody(wv);
        addAction("⤓", v -> {
            File f = file;
            if (f != null) viewLocal(f, name);
        });
        String local = getIntent().getStringExtra("file");     //  📂 폰에 있던 파일(OpenFileActivity) — 받지 않고 바로
        if (local != null) {
            file = new File(local);
            setTitles(name == null ? "PDF" : name, "폰의 파일");
            render(file);
            return;
        }
        run(() -> Api.download(this, path, name == null || !name.toLowerCase().endsWith(".pdf") ? (name == null ? "file" : name) + ".pdf" : name), f -> {
            file = f;
            render(f);
        });
    }

    File file;

    void render(File f) {
        File dir = new File(getCacheDir(), "pdfpages");
        if (dir.exists()) for (File x : dir.listFiles()) x.delete();
        dir.mkdirs();
        int sw = getResources().getDisplayMetrics().widthPixels;
        String shell = "<html><head><meta name=viewport content='width=device-width,initial-scale=1,minimum-scale=1,maximum-scale=10'>"
                + "<style>body{margin:0;background:#525659}img{display:block;width:100%;height:auto;margin:0 0 8px;background:#fff}"
                + "#m{color:#fff;font-family:sans-serif;padding:16px}</style></head><body><div id=p></div><div id=m>쪽을 그리는 중…</div>"
                + "<script>function add(u){var i=new Image();i.src=u;document.getElementById('p').appendChild(i)}"
                + "function msg(t){document.getElementById('m').textContent=t}</script></body></html>";
        wv.loadDataWithBaseURL("file://" + dir.getAbsolutePath() + "/", shell, "text/html", "utf-8", null);
        Api.IO.execute(() -> {
            try (ParcelFileDescriptor pfd = ParcelFileDescriptor.open(f, ParcelFileDescriptor.MODE_READ_ONLY);
                 PdfRenderer pr = new PdfRenderer(pfd)) {
                int n = pr.getPageCount();
                runOnUiThread(() -> setTitles(getIntent().getStringExtra("name"), n + "쪽 · 두 손가락으로 크게"));
                Thread.sleep(300);       //  틀이 먼저 뜨게
                for (int i = 0; i < n && !gone; i++) {
                    try (PdfRenderer.Page pg = pr.openPage(i)) {
                        //  ⭐ 도면은 크게 볼 일이 많다 — 화면 너비의 2.5배(최대 3000px)로 그린다
                        int w = Math.min(3000, Math.max(1200, (int) (sw * 2.5)));
                        int h = (int) ((long) w * pg.getHeight() / Math.max(1, pg.getWidth()));
                        if ((long) w * h > 12_000_000L) {        //  아주 긴 쪽은 메모리를 지키려 줄인다
                            double k = Math.sqrt(12_000_000.0 / ((long) w * h));
                            w = (int) (w * k);
                            h = (int) (h * k);
                        }
                        Bitmap bm = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
                        bm.eraseColor(Color.WHITE);
                        pg.render(bm, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);
                        File out = new File(dir, "p" + i + ".jpg");
                        try (FileOutputStream os = new FileOutputStream(out)) {
                            bm.compress(Bitmap.CompressFormat.JPEG, 88, os);
                        }
                        bm.recycle();
                        final String u = out.getName() + "?t=" + System.currentTimeMillis();
                        runOnUiThread(() -> wv.evaluateJavascript("add(" + JSONObject.quote(u) + ")", null));
                    }
                }
                runOnUiThread(() -> wv.evaluateJavascript("msg('')", null));
            } catch (Throwable e) {
                runOnUiThread(() -> wv.evaluateJavascript("msg(" + JSONObject.quote("PDF 를 그리지 못했습니다: " + e.getMessage()
                        + " — 위 ⤓ 단추로 폰의 다른 앱에서 열어 보세요.") + ")", null));
            }
        });
    }

    @Override
    protected void onDestroy() {
        gone = true;
        super.onDestroy();
    }
}
