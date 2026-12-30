package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   📂 폰에 있는 파일 열기 — PDF · DWG · DXF · STP · IGES
// ════════════════════════════════════════════════════════════════════
//   2026-12-26 사용자 「PDF · DWG · STP 등을 핸드폰에서 볼 수 있게」
//   ⭐ 내 파일 · 카톡 · 다운로드에서 파일을 누르고 「한일특장」을 고르면(또는 「공유」) 앱 안 보기로 연다.
//   ⭐ 앱 ⚙ 설정 → 「폰의 파일 열기」로 직접 골라도 된다.
//   ⚠ 파일은 앱 안 임시 칸(cache)에만 복사한다 — 포털로 올리지 않는다. 로그인 없이도 볼 수 있다(폰에 있던 파일이므로).

import android.app.Activity;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.Bundle;
import android.provider.OpenableColumns;
import android.widget.Toast;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.Locale;

public class OpenFileActivity extends Activity {

    static final int PICK = 41;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        Intent i = getIntent();
        if (i.getBooleanExtra("pick", false)) {
            Intent p = new Intent(Intent.ACTION_OPEN_DOCUMENT);
            p.addCategory(Intent.CATEGORY_OPENABLE);
            p.setType("*/*");
            p.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"application/pdf", "application/octet-stream", "image/vnd.dwg", "application/acad",
                    "application/dxf", "image/vnd.dxf", "model/step", "application/step", "model/iges", "application/iges", "*/*"});
            try {
                startActivityForResult(p, PICK);
            } catch (Exception e) {
                Toast.makeText(this, "파일 고르기 창을 열지 못했습니다", Toast.LENGTH_LONG).show();
                finish();
            }
            return;
        }
        Uri u = i.getData();
        if (u == null && Intent.ACTION_SEND.equals(i.getAction())) u = i.getParcelableExtra(Intent.EXTRA_STREAM);
        handle(u);
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (req == PICK && res == RESULT_OK && data != null) handle(data.getData());
        else finish();
    }

    void handle(Uri u) {
        if (u == null) {
            finish();
            return;
        }
        final Uri uri = u;
        Toast.makeText(this, "파일을 여는 중…", Toast.LENGTH_SHORT).show();
        new Thread(() -> {
            try {
                String name = nameOf(uri);
                String low = name.toLowerCase(Locale.ROOT);
                boolean pdf = low.endsWith(".pdf") || "application/pdf".equals(getContentResolver().getType(uri));
                if (pdf && !low.endsWith(".pdf")) name = name + ".pdf";
                if (!pdf && !Viewer3dActivity.is3d(name)) {
                    final String n = name;
                    runOnUiThread(() -> {
                        Toast.makeText(this, "이 앱에서 볼 수 있는 파일은 PDF · DWG · DXF · STP · IGES 입니다 (" + n + ")", Toast.LENGTH_LONG).show();
                        finish();
                    });
                    return;
                }
                File dir = new File(getCacheDir(), pdf ? "pdflocal" : "view3d");
                dir.mkdirs();
                File[] old = dir.listFiles();
                if (old != null) for (File o : old) o.delete();
                String safe = name.replaceAll("[\\\\/:*?\"<>|]", "_");
                File f = new File(dir, safe);
                try (InputStream in = getContentResolver().openInputStream(uri); OutputStream out = new FileOutputStream(f)) {
                    if (in == null) throw new Exception("파일을 읽을 수 없습니다");
                    byte[] buf = new byte[65536];
                    int r;
                    while ((r = in.read(buf)) > 0) out.write(buf, 0, r);
                }
                runOnUiThread(() -> {
                    if (pdf) startActivity(new Intent(this, PdfActivity.class).putExtra("file", f.getAbsolutePath()).putExtra("name", safe));
                    else startActivity(new Intent(this, Viewer3dActivity.class).putExtra("name", safe));
                    finish();
                });
            } catch (Exception e) {
                runOnUiThread(() -> {
                    Toast.makeText(this, "파일을 열지 못했습니다: " + e.getMessage(), Toast.LENGTH_LONG).show();
                    finish();
                });
            }
        }).start();
    }

    String nameOf(Uri u) {
        String n = null;
        try (Cursor c = getContentResolver().query(u, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (c != null && c.moveToFirst()) n = c.getString(0);
        } catch (Exception ignore) {
        }
        if (n == null || n.isEmpty()) n = u.getLastPathSegment();
        if (n == null || n.isEmpty()) n = "file";
        int s = n.lastIndexOf('/');
        return s >= 0 ? n.substring(s + 1) : n;
    }
}
