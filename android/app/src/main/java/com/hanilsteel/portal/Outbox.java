package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   📦 보낼 함 — 연결이 끊겼을 때 입력한 것을 폰에 잠시 두었다가 연결되면 저절로 올린다
//   (2026-12-26 사용자 「모두 진행해」 중 「현장용 끊김 대비」)
// ════════════════════════════════════════════════════════════════════
//   ⭐ 쓰는 곳: 생산 실적 입력(/api/prodwork) · 찍어서 입고(/api/scanin/put).
//   ⭐ 넣는 때: 포털에 **아예 닿지 못했을 때만**(와이파이 끊김 · 연결 실패). 포털이 받은 뒤 대답이 늦은 것(시간 초과)은
//      두 번 들어갈 수 있어 넣지 않는다 — 그때는 예전처럼 「다시 해 주세요」.
//   ⭐ 올리는 때: 앱 화면이 다시 보일 때 · 알림 일꾼(30초마다)이 포털에 닿을 때.
//   ⭐ 포털이 거절하면(10분 안 같은 입고 · 남은 수량 초과 · 권한 …) 「못 올린 것」으로 남겨 사람이 보고 지우거나 다시 보낸다.

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONObject;

public final class Outbox {
    private Outbox() {
    }

    static final String PREF = "hanilOutbox";
    static final Object LOCK = new Object();
    static volatile boolean flushing;

    static JSONArray all(Context c) {
        try {
            return new JSONArray(c.getSharedPreferences(PREF, Context.MODE_PRIVATE).getString("q", "[]"));
        } catch (Exception e) {
            return new JSONArray();
        }
    }

    static void save(Context c, JSONArray a) {
        c.getSharedPreferences(PREF, Context.MODE_PRIVATE).edit().putString("q", a.toString()).apply();
    }

    /** 기다리는 것(아직 안 올림) 수 */
    static int waiting(Context c) {
        JSONArray a = all(c);
        int n = 0;
        for (int i = 0; i < a.length(); i++) if (a.optJSONObject(i) != null && a.optJSONObject(i).optString("err").isEmpty()) n++;
        return n;
    }

    /** 못 올린 것(포털이 거절) 수 */
    static int failed(Context c) {
        return all(c).length() - waiting(c);
    }

    static void add(Context c, String path, JSONObject body, String label) {
        synchronized (LOCK) {
            JSONArray a = all(c);
            try {
                a.put(new JSONObject().put("id", System.currentTimeMillis() + "-" + System.nanoTime()).put("path", path).put("body", body).put("label", label)
                        .put("at", new java.text.SimpleDateFormat("MM.dd HH:mm", java.util.Locale.KOREA).format(new java.util.Date())));
            } catch (Exception ignore) {
            }
            save(c, a);
        }
    }

    static void removeId(Context c, String id) {
        synchronized (LOCK) {
            JSONArray a = all(c), b = new JSONArray();
            for (int i = 0; i < a.length(); i++) {
                JSONObject o = a.optJSONObject(i);
                if (o == null || !id.equals(o.optString("id"))) b.put(a.opt(i));
            }
            save(c, b);
        }
    }

    static void remove(Context c, int idx) {
        synchronized (LOCK) {
            JSONArray a = all(c), b = new JSONArray();
            for (int i = 0; i < a.length(); i++) if (i != idx) b.put(a.opt(i));
            save(c, b);
        }
    }

    /** 못 올린 것을 다시 기다리는 줄로(force 를 붙여 — 사람이 보고 「그래도 보내기」 한 것) */
    static void retry(Context c, int idx, boolean force) {
        synchronized (LOCK) {
            JSONArray a = all(c);
            JSONObject o = a.optJSONObject(idx);
            if (o == null) return;
            try {
                o.remove("err");
                if (force && o.optJSONObject("body") != null) o.getJSONObject("body").put("force", 1);
            } catch (Exception ignore) {
            }
            save(c, a);
        }
    }

    /** 뒤에서 차례로 올린다. 다 끝나면(또는 아직 끊겨 있으면) done(올린 수) — 다른 스레드에서 부른다 */
    static int flush(Context c) {
        if (flushing) return 0;
        flushing = true;
        int sent = 0;
        try {
            while (true) {
                JSONObject item = null;
                synchronized (LOCK) {
                    JSONArray a = all(c);
                    for (int i = 0; i < a.length(); i++) {
                        JSONObject o = a.optJSONObject(i);
                        if (o != null && o.optString("err").isEmpty()) {
                            item = o;
                            break;
                        }
                    }
                }
                if (item == null) break;
                try {
                    Api.post(item.optString("path"), item.optJSONObject("body"));
                    removeId(c, item.optString("id"));
                    sent++;
                } catch (Api.Err e) {
                    if (e.code == 401 || e.code == 0) break;          //  로그인 풀림 · 아직 못 닿음 → 다음에
                    synchronized (LOCK) {
                        JSONArray a = all(c);
                        JSONObject o = null;
                        for (int i = 0; i < a.length(); i++) {
                            JSONObject x = a.optJSONObject(i);
                            if (x != null && item.optString("id").equals(x.optString("id"))) o = x;
                        }
                        if (o != null) try {
                            String m = e.getMessage() == null ? "" : e.getMessage();
                            o.put("err", m.isEmpty() ? "포털이 받지 않았습니다(" + e.code + ")" : m);
                            o.put("code", e.code);
                        } catch (Exception ignore) {
                        }
                        save(c, a);
                    }
                } catch (Exception e) {
                    break;                                              //  아직 끊겨 있다
                }
            }
        } finally {
            flushing = false;
        }
        return sent;
    }
}
