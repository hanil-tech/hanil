package com.hanilsteel.portal;

// ✏️ 메일 쓰기 · 답장 — 받는 사람 · 참조 · 제목 · 내용 · 파일 붙이기(사진·문서). 서명은 포털이 붙인다.

import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.Bundle;
import android.provider.OpenableColumns;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

public class ComposeActivity extends BaseActivity {

    EditText to, cc, subject, body;
    LinearLayout files;
    final List<Uri> picked = new ArrayList<>();
    ActivityResultLauncher<String[]> pick;
    boolean sending;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        Intent in = getIntent();
        boolean reply = in.hasExtra("replyUid");
        setTitles(reply ? "답장" : "메일 쓰기", Session.name());
        addAction("📎", v -> pick.launch(new String[]{"*/*"}));
        addAction("보내기", v -> send());
        pick = registerForActivityResult(new ActivityResultContracts.OpenMultipleDocuments(), uris -> {
            if (uris == null) return;
            picked.addAll(uris);
            drawFiles();
        });

        ScrollView sv = new ScrollView(this);
        sv.setFillViewport(true);
        LinearLayout col = Ui.vbox(this);
        int p = Ui.dp(this, 14);
        col.setPadding(p, p, p, p);
        sv.addView(col);
        to = field(col, "받는 사람 (여러 명은 쉼표로)", in.getStringExtra("to"));
        to.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS);
        cc = field(col, "참조", in.getStringExtra("cc"));
        cc.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS);
        subject = field(col, "제목", in.getStringExtra("subject"));
        body = Ui.input(this, "내용");
        body.setSingleLine(false);
        body.setMinLines(10);
        body.setGravity(Gravity.TOP | Gravity.START);
        body.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        String q = in.getStringExtra("body");
        if (q != null) body.setText(q);
        Ui.add(col, body, 10);
        files = Ui.vbox(this);
        Ui.add(col, files, 8);
        String note = in.getStringExtra("note");
        if (note != null) Ui.add(col, Ui.mute(this, "ⓘ " + note), 8);
        Ui.add(col, Ui.button(this, "보내기", true, v -> send()), 16);
        setBody(sv);
        if (to.getText().length() == 0) to.requestFocus();
        else {
            body.requestFocus();
            body.setSelection(0);
        }
    }

    EditText field(LinearLayout col, String hint, String val) {
        EditText e = Ui.input(this, hint);
        if (val != null) e.setText(val);
        Ui.add(col, e, col.getChildCount() == 0 ? 0 : 10);
        return e;
    }

    void drawFiles() {
        files.removeAllViews();
        for (Uri u : new ArrayList<>(picked)) {
            LinearLayout r = Ui.hbox(this);
            r.setPadding(Ui.dp(this, 10), Ui.dp(this, 8), Ui.dp(this, 6), Ui.dp(this, 8));
            r.setBackground(Ui.box(Ui.ACC_BG, 10, 0, this));
            r.addView(Ui.one(this, "📎 " + nameOf(u), 14, Ui.TEXT, false), Ui.weight(1));
            TextView x = Ui.text(this, "✕", 18, Ui.MUTE, false);
            x.setPadding(Ui.dp(this, 12), 0, Ui.dp(this, 8), 0);
            x.setOnClickListener(v -> {
                picked.remove(u);
                drawFiles();
            });
            r.addView(x);
            Ui.add(files, r, 6);
        }
    }

    String nameOf(Uri u) {
        try (Cursor c = getContentResolver().query(u, null, null, null, null)) {
            if (c != null && c.moveToFirst()) {
                int i = c.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                if (i >= 0) return c.getString(i);
            }
        } catch (Exception ignore) {
        }
        String s = u.getLastPathSegment();
        return s == null ? "file" : s;
    }

    void send() {
        if (sending) return;
        String t = to.getText().toString().trim();
        if (t.isEmpty()) {
            toast("받는 사람을 넣어 주세요");
            to.requestFocus();
            return;
        }
        if (subject.getText().toString().trim().isEmpty()) {
            toast("제목을 넣어 주세요");
            subject.requestFocus();
            return;
        }
        Ui.hideKeyboard(this);
        sending = true;
        Intent in = getIntent();
        Map<String, String> f = new LinkedHashMap<>();
        f.put("to", t);
        f.put("cc", cc.getText().toString().trim());
        f.put("subject", subject.getText().toString().trim());
        String text = body.getText().toString();
        f.put("text", text);
        f.put("html", "<div style=\"white-space:pre-wrap\">" + MailActivity.esc(text).replace("\n", "<br>") + "</div>");
        if (in.getStringExtra("inReplyTo") != null) f.put("inReplyTo", in.getStringExtra("inReplyTo"));
        if (in.getStringExtra("replyUid") != null) f.put("replyUid", in.getStringExtra("replyUid"));
        if (in.getStringExtra("replyBox") != null) f.put("replyBox", in.getStringExtra("replyBox"));
        List<Uri> us = new ArrayList<>(picked);
        toast("보내는 중…");
        run(() -> {
            List<Api.Part> parts = new ArrayList<>();
            for (Uri u : us) {
                try (InputStream is = getContentResolver().openInputStream(u)) {
                    ByteArrayOutputStream o = new ByteArrayOutputStream();
                    byte[] buf = new byte[16384];
                    int n;
                    while (is != null && (n = is.read(buf)) > 0) o.write(buf, 0, n);
                    String mime = getContentResolver().getType(u);
                    parts.add(new Api.Part("files", nameOf(u), mime == null ? "application/octet-stream" : mime, o.toByteArray()));
                }
            }
            return Api.multipart("/api/webmail/send", f, parts);
        }, j -> {
            sending = false;
            toast("보냈습니다" + (Api.s(j, "note").isEmpty() ? "" : " — " + Api.s(j, "note")));
            finish();
        }, e -> {
            sending = false;
            return false;
        });
    }
}
