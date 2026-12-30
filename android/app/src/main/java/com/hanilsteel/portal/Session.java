package com.hanilsteel.portal;

// 👤 지금 로그인한 사람 — 첫 화면(/api/app/home)에서 받은 것을 다른 화면들이 같이 본다

import org.json.JSONArray;
import org.json.JSONObject;

final class Session {
    static volatile JSONObject home = new JSONObject();

    private Session() {}

    static void set(JSONObject h) {
        home = h == null ? new JSONObject() : h;
    }

    static JSONObject user() {
        JSONObject u = home.optJSONObject("user");
        return u == null ? new JSONObject() : u;
    }

    static boolean admin() {
        return user().optBoolean("isAdmin");
    }

    static String name() {
        String n = Api.s(user(), "name");
        return n.isEmpty() ? Api.s(user(), "username") : n;
    }

    /** 그 메뉴가 앱에 보이고 권한도 있나(다른 화면에서 「재고 보기」 같은 단추를 낼지) */
    static boolean can(String key) {
        JSONArray m = Api.arr(home, "menus");
        for (int i = 0; i < m.length(); i++) {
            JSONObject o = m.optJSONObject(i);
            if (o != null && key.equals(o.optString("key"))) return o.optBoolean("can", true);
        }
        return false;
    }
}
