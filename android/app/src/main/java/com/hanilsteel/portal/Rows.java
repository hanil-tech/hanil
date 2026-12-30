package com.hanilsteel.portal;

// 📋 목록 한 벌 — 포털이 준 줄(JSON)들을 카드처럼 보여 준다. 끝까지 내리면 「더 불러오기」를 부른다.

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.util.LruCache;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.widget.ImageView;

import androidx.annotation.NonNull;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import org.json.JSONObject;

import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.List;

final class Rows extends RecyclerView.Adapter<Rows.VH> {

    interface Binder {
        View make(Context c);

        void bind(View v, JSONObject row, int pos);
    }

    interface Click {
        void on(JSONObject row, int pos);
    }

    static final class VH extends RecyclerView.ViewHolder {
        VH(View v) {
            super(v);
        }
    }

    final List<JSONObject> data = new ArrayList<>();
    final Binder binder;
    Click click;
    Runnable more;          // 끝 가까이 오면 한 번 부른다(다 불렀으면 null 로)
    int selected = -1;

    Rows(Binder b) {
        binder = b;
    }

    static RecyclerView list(Context c, Rows rows) {
        RecyclerView rv = new RecyclerView(c);
        rv.setLayoutManager(new LinearLayoutManager(c));
        rv.setAdapter(rows);
        rv.setClipToPadding(false);
        int p = Ui.dp(c, 10);
        rv.setPadding(p, Ui.dp(c, 4), p, Ui.dp(c, 24));
        return rv;
    }

    void set(List<JSONObject> rows) {
        data.clear();
        data.addAll(rows);
        selected = -1;
        notifyDataSetChanged();
    }

    void append(List<JSONObject> rows) {
        int at = data.size();
        data.addAll(rows);
        notifyItemRangeInserted(at, rows.size());
    }

    void changed(int pos) {
        if (pos >= 0 && pos < data.size()) notifyItemChanged(pos);
    }

    @NonNull
    @Override
    public VH onCreateViewHolder(@NonNull ViewGroup parent, int type) {
        View v = binder.make(parent.getContext());
        RecyclerView.LayoutParams lp = new RecyclerView.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = Ui.dp(parent.getContext(), 6);
        v.setLayoutParams(lp);
        return new VH(v);
    }

    @Override
    public void onBindViewHolder(@NonNull VH h, int pos) {
        JSONObject o = data.get(pos);
        binder.bind(h.itemView, o, pos);
        h.itemView.setSelected(pos == selected);
        h.itemView.setOnClickListener(v -> {
            int p = h.getBindingAdapterPosition();
            if (p < 0 || click == null) return;
            int old = selected;
            selected = p;
            changed(old);
            changed(p);
            click.on(data.get(p), p);
        });
        if (more != null && pos >= data.size() - 5) {
            Runnable m = more;
            more = null;
            h.itemView.post(m);
        }
    }

    @Override
    public int getItemCount() {
        return data.size();
    }

    /** 목록 한 줄의 바탕 — 고른 줄은 옅은 파랑 */
    static void rowBg(View v, boolean sel) {
        Ui.pressable(v, sel ? Ui.ACC_BG : Ui.CARD, 12, sel ? Ui.ACC : Ui.LINE);
    }

    // ── 🖼 그림(품목 사진 등) — 로그인 쿠키를 붙여 받고 기억해 둔다 ──────
    static final LruCache<String, Bitmap> IMG = new LruCache<String, Bitmap>(24 * 1024 * 1024) {
        @Override
        protected int sizeOf(String k, Bitmap b) {
            return b.getByteCount();
        }
    };

    static void img(ImageView iv, String path, int maxPx) {
        iv.setTag(path);
        if (path == null || path.isEmpty()) {
            iv.setImageDrawable(null);
            return;
        }
        Bitmap hit = IMG.get(path + "@" + maxPx);
        if (hit != null) {
            iv.setImageBitmap(hit);
            return;
        }
        iv.setImageDrawable(null);
        Api.IO.execute(() -> {
            Bitmap b = fetch(path, maxPx);
            if (b != null) IMG.put(path + "@" + maxPx, b);
            iv.post(() -> {
                if (path.equals(iv.getTag()) && b != null) iv.setImageBitmap(b);
            });
        });
    }

    static Bitmap fetch(String path, int maxPx) {
        HttpURLConnection c = null;
        try {
            String u = Api.url(path);
            c = (HttpURLConnection) new URL(u).openConnection();
            c.setConnectTimeout(6000);
            c.setReadTimeout(20000);
            c.setRequestProperty("User-Agent", Api.ua());
            String ck = CookieManager.getInstance().getCookie(u);
            if (ck != null) c.setRequestProperty("Cookie", ck);
            if (c.getResponseCode() != 200 || "1".equals(c.getHeaderField("X-Img-Missing"))) return null;
            byte[] data;
            try (InputStream in = c.getInputStream()) {
                java.io.ByteArrayOutputStream o = new java.io.ByteArrayOutputStream();
                byte[] buf = new byte[16384];
                int n;
                while ((n = in.read(buf)) > 0) o.write(buf, 0, n);
                data = o.toByteArray();
            }
            BitmapFactory.Options op = new BitmapFactory.Options();
            op.inJustDecodeBounds = true;
            BitmapFactory.decodeByteArray(data, 0, data.length, op);
            int s = 1;
            while (op.outWidth / (s * 2) >= maxPx && op.outHeight / (s * 2) >= maxPx) s *= 2;
            op = new BitmapFactory.Options();
            op.inSampleSize = s;
            return BitmapFactory.decodeByteArray(data, 0, data.length, op);
        } catch (Exception e) {
            return null;
        } finally {
            if (c != null) c.disconnect();
        }
    }
}
