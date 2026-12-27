package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   🎨 화면 조각 — 글자·카드·단추·칩을 한 모양으로 만든다(모든 앱 화면이 같이 쓴다)
// ════════════════════════════════════════════════════════════════════
//   ⭐ 폰은 한 줄로, 패드(짧은 변 600dp 이상)는 목록 | 자세히 두 칸으로(isWide).
//   ⚠ 글자 크기는 현장(장갑·햇빛)에서도 읽히게 기본 15sp, 숫자는 크게.

import android.app.Activity;
import android.content.Context;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.content.res.ColorStateList;
import android.text.InputType;
import android.text.TextUtils;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.text.DecimalFormat;

final class Ui {
    private static final class R_ {
        static final int ms_mail = com.hanilsteel.portal.R.drawable.ms_mail, ms_approval = com.hanilsteel.portal.R.drawable.ms_approval,
                ms_inventory_2 = com.hanilsteel.portal.R.drawable.ms_inventory_2, ms_move_to_inbox = com.hanilsteel.portal.R.drawable.ms_move_to_inbox,
                ms_local_shipping = com.hanilsteel.portal.R.drawable.ms_local_shipping, ms_search = com.hanilsteel.portal.R.drawable.ms_search,
                ms_architecture = com.hanilsteel.portal.R.drawable.ms_architecture, ms_edit_note = com.hanilsteel.portal.R.drawable.ms_edit_note, ms_domain = com.hanilsteel.portal.R.drawable.ms_domain,
                ms_factory = com.hanilsteel.portal.R.drawable.ms_factory, ms_trending_up = com.hanilsteel.portal.R.drawable.ms_trending_up,
                ms_shopping_cart = com.hanilsteel.portal.R.drawable.ms_shopping_cart, ms_chat = com.hanilsteel.portal.R.drawable.ms_chat,
                ms_language = com.hanilsteel.portal.R.drawable.ms_language, ms_contact_page = com.hanilsteel.portal.R.drawable.ms_contact_page,
                ms_refresh = com.hanilsteel.portal.R.drawable.ms_refresh, ms_more_vert = com.hanilsteel.portal.R.drawable.ms_more_vert,
                ms_download = com.hanilsteel.portal.R.drawable.ms_download, ms_attach_file = com.hanilsteel.portal.R.drawable.ms_attach_file,
                ms_qr_code_scanner = com.hanilsteel.portal.R.drawable.ms_qr_code_scanner,
                ms_home = com.hanilsteel.portal.R.drawable.ms_home, ms_settings = com.hanilsteel.portal.R.drawable.ms_settings;
    }

    /*  🎨 2026-12-25 사용자 「디자인 클래식하게 · AI 티 안 나게 · 상용 프로그램처럼」
     *   ⭐ 업무용 프로그램 색: 짙은 남색 머리띠 · 흰 판 · 가는 회색 줄 · 한 가지 파랑. 알록달록한 파스텔을 뺐다.
     *   ⭐ 모서리는 4dp(둥근 알약 모양 X) · 그림 글자(이모지) 대신 선 아이콘(Material Symbols) · 글자만으로 또렷하게. */
    //  🎨 2026-12-25 2차(사용자가 고른 「A안 · 그룹웨어형」) — 흰 머리띠 · 검은 글씨 · 파랑 하나 · 옅은 회색 바탕 · 아래 탭
    //  🎨 색 — 밝은 화면 / 🌙 어두운 화면(2026-12-26). theme() 가 화면을 만들기 전에 고른다
    static boolean dark;
    static int INK, ACC, ACC_BG, BG, CARD, LINE, TEXT, MUTE, ICON, RED, RED_BG, ORANGE, ORANGE_BG, GREEN, GREEN_BG, YELLOW_BG;
    static int ON_ACC, SOFT, OFF_BG, OFF_FG, SEP, LABEL, TAB_OFF, HINT, FAINT;

    static {
        palette(false);
    }

    static void palette(boolean d) {
        dark = d;
        INK = c(d, "#1B2433", "#E6E9EF");
        ACC = c(d, "#1E5BB8", "#7FAEF5");
        ACC_BG = c(d, "#EEF3FB", "#1C2A40");
        BG = c(d, "#F5F6F8", "#111418");
        CARD = c(d, "#FFFFFF", "#1B1F25");
        LINE = c(d, "#E1E4E8", "#2C323A");
        TEXT = c(d, "#14181F", "#E8EAED");
        MUTE = c(d, "#6B7280", "#9AA1AC");
        ICON = c(d, "#3A3F47", "#C4C9D0");
        RED = c(d, "#C5221F", "#F28B82");
        RED_BG = c(d, "#FDF1F0", "#3A1F1E");
        ORANGE = c(d, "#A15300", "#F0A85A");
        ORANGE_BG = c(d, "#FBF3EA", "#38291A");
        GREEN = c(d, "#1E7B45", "#6CC08D");
        GREEN_BG = c(d, "#EEF6F1", "#17301F");
        YELLOW_BG = c(d, "#FBF8EC", "#33301A");
        ON_ACC = c(d, "#FFFFFF", "#0E1A2E");     //  파랑 단추 위 글씨
        SOFT = c(d, "#EAF1FC", "#1E2D45");       //  첫 화면 메뉴 동그라미
        OFF_BG = c(d, "#F1F2F4", "#23272E");
        OFF_FG = c(d, "#A0A6B0", "#5E6570");
        SEP = c(d, "#EEF0F2", "#2A2F36");
        LABEL = c(d, "#2B2F36", "#D5D9DF");
        TAB_OFF = c(d, "#7A818C", "#8C939E");
        HINT = c(d, "#9CA3AF", "#6B7280");
        FAINT = c(d, "#98A1B0", "#6B7280");
    }

    private static int c(boolean d, String light, String night) {
        return Color.parseColor(d ? night : light);
    }

    /** 설정(자동 · 밝게 · 어둡게)대로 색을 고른다 — 화면 만들기 전에 */
    static void theme(Context ctx) {
        String m = ctx.getSharedPreferences("hanil", Context.MODE_PRIVATE).getString("theme", "auto");
        int want = "dark".equals(m) ? androidx.appcompat.app.AppCompatDelegate.MODE_NIGHT_YES
                : "light".equals(m) ? androidx.appcompat.app.AppCompatDelegate.MODE_NIGHT_NO
                : androidx.appcompat.app.AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM;
        if (androidx.appcompat.app.AppCompatDelegate.getDefaultNightMode() != want) androidx.appcompat.app.AppCompatDelegate.setDefaultNightMode(want);
        boolean d = "dark".equals(m) || (!"light".equals(m)
                && (ctx.getResources().getConfiguration().uiMode & android.content.res.Configuration.UI_MODE_NIGHT_MASK) == android.content.res.Configuration.UI_MODE_NIGHT_YES);
        if (d != dark) palette(d);
    }

    static final int R = 8;          //  모서리(dp) — 카드 8 · 아이콘 칸 12 는 box(…, 12) 로 직접

    /** 그림 글자(이모지)를 빼고 글자만 — 단추·칩·제목 같은 틀에 쓴다(✓ ✕ ● ○ 같은 표시는 남긴다) */
    static String clean(CharSequence cs) {
        if (cs == null) return "";
        String s = cs.toString();
        StringBuilder b = new StringBuilder(s.length());
        for (int i = 0; i < s.length(); ) {
            int cp = s.codePointAt(i);
            i += Character.charCount(cp);
            if (isPict(cp)) continue;
            b.appendCodePoint(cp);
        }
        return b.toString().replaceAll("^[\\s·]+", "").replaceAll("\\s{2,}", " ").trim();
    }

    static boolean isPict(int cp) {
        if (cp == 0xFE0F || cp == 0x200D || cp == 0x20E3) return true;
        if (cp >= 0x1F000) return true;
        if (cp >= 0x2600 && cp <= 0x27BF) return !(cp >= 0x2713 && cp <= 0x2717);
        if (cp >= 0x2300 && cp <= 0x23FF) return true;
        if (cp >= 0x2B00 && cp <= 0x2BFF) return true;
        if (cp == 0x24D8 || cp == 0x2139 || cp == 0x27F3) return true;
        return false;
    }

    /** 그림 글자를 모두 뺀다(앞뒤 정리 없이) — 앱이 만든 HTML 머리에 */
    static String stripPict(String s) {
        if (s == null) return "";
        StringBuilder b = new StringBuilder(s.length());
        for (int i = 0; i < s.length(); ) {
            int cp = s.codePointAt(i);
            i += Character.charCount(cp);
            if (!isPict(cp)) b.appendCodePoint(cp);
        }
        return b.toString();
    }

    /** 글 앞머리의 그림 글자만 뺀다 — 본문(메일 제목 등)은 그대로 두고 「📷 찍기」 같은 머리표만 */
    static CharSequence lead(CharSequence cs) {
        if (!(cs instanceof String)) return cs;
        String s = (String) cs;
        int i = 0;
        while (i < s.length()) {
            int cp = s.codePointAt(i);
            if (isPict(cp) || cp == ' ') i += Character.charCount(cp);
            else break;
        }
        return i == 0 ? s : s.substring(i);
    }

    /** 선 아이콘(Material Symbols) — 메뉴 열쇠 · 머리띠 단추 이름으로 */
    static int iconRes(String key) {
        switch (key == null ? "" : key) {
            case "mail": return R_.ms_mail;
            case "appr": return R_.ms_approval;
            case "stock": return R_.ms_inventory_2;
            case "in": return R_.ms_move_to_inbox;
            case "📥": return R_.ms_download;
            case "out": return R_.ms_local_shipping;
            case "items": case "🔍": case "search": return R_.ms_search;
            case "drawing": return R_.ms_architecture;
            case "prodwork": case "✍": case "✏️": return R_.ms_edit_note;
            case "prod": case "🏭": return R_.ms_factory;
            case "sales": return R_.ms_trending_up;
            case "purchase": return R_.ms_shopping_cart;
            case "chat": return R_.ms_chat;
            case "portal": return R_.ms_language;
            case "namecard": return R_.ms_contact_page;
            case "vendor": return R_.ms_domain;
            case "⟳": return R_.ms_refresh;
            case "⋮": return R_.ms_more_vert;
            case "⤓": return R_.ms_download;
            case "📎": return R_.ms_attach_file;
            case "qr": return R_.ms_qr_code_scanner;
            case "home": return R_.ms_home;
            case "settings": return R_.ms_settings;
            default: return 0;
        }
    }

    /** 채운 아이콘(둥근 Material Symbols) — 첫 화면 메뉴 칸 · 고른 아래 탭(2026-12-26 사용자가 고른 아이콘 ④안). 없으면 0 */
    static int iconFill(String key) {
        switch (key == null ? "" : key) {
            case "mail": return com.hanilsteel.portal.R.drawable.msf_mail;
            case "appr": return com.hanilsteel.portal.R.drawable.msf_approval;
            case "stock": return com.hanilsteel.portal.R.drawable.msf_inventory_2;
            case "in": return com.hanilsteel.portal.R.drawable.msf_move_to_inbox;
            case "out": return com.hanilsteel.portal.R.drawable.msf_local_shipping;
            case "items": return com.hanilsteel.portal.R.drawable.msf_search;
            case "search": return com.hanilsteel.portal.R.drawable.msf_search;
            case "drawing": return com.hanilsteel.portal.R.drawable.msf_architecture;
            case "prodwork": return com.hanilsteel.portal.R.drawable.msf_edit_note;
            case "prod": return com.hanilsteel.portal.R.drawable.msf_factory;
            case "sales": return com.hanilsteel.portal.R.drawable.msf_trending_up;
            case "purchase": return com.hanilsteel.portal.R.drawable.msf_shopping_cart;
            case "chat": return com.hanilsteel.portal.R.drawable.msf_chat;
            case "portal": return com.hanilsteel.portal.R.drawable.msf_language;
            case "namecard": return com.hanilsteel.portal.R.drawable.msf_contact_page;
            case "vendor": return com.hanilsteel.portal.R.drawable.msf_domain;
            case "qr": return com.hanilsteel.portal.R.drawable.msf_qr_code_scanner;
            case "home": return com.hanilsteel.portal.R.drawable.msf_home;
            case "settings": return com.hanilsteel.portal.R.drawable.msf_settings;
            default: return 0;
        }
    }

    static android.widget.ImageView icon(Context c, int res, int color, int sizeDp) {
        android.widget.ImageView v = new android.widget.ImageView(c);
        v.setImageResource(res);
        v.setColorFilter(color);
        v.setLayoutParams(new LinearLayout.LayoutParams(dp(c, sizeDp), dp(c, sizeDp)));
        return v;
    }

    private Ui() {}

    static int dp(Context c, float v) {
        return Math.round(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, c.getResources().getDisplayMetrics()));
    }

    /** 패드이거나 가로로 넓은 화면 — 목록과 자세히를 나란히 */
    static boolean isWide(Context c) {
        Configuration cf = c.getResources().getConfiguration();
        return cf.smallestScreenWidthDp >= 600 || cf.screenWidthDp >= 840;
    }

    static boolean isTablet(Context c) {
        return c.getResources().getConfiguration().smallestScreenWidthDp >= 600;
    }

    static GradientDrawable box(int fill, int radiusDp, int stroke, Context c) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fill);
        g.setCornerRadius(dp(c, radiusDp >= 99 ? 99 : Math.min(radiusDp, 12)));
        if (stroke != 0) g.setStroke(dp(c, 1), stroke);
        return g;
    }

    static void pressable(View v, int fill, int radiusDp, int stroke) {
        Context c = v.getContext();
        v.setBackground(new RippleDrawable(ColorStateList.valueOf(Color.parseColor("#22000000")),
                box(fill, radiusDp, stroke, c), box(Color.WHITE, radiusDp, 0, c)));
        v.setClickable(true);
        v.setFocusable(true);
    }

    static TextView text(Context c, CharSequence s, float sp, int color, boolean bold) {
        TextView t = new TextView(c);
        t.setText(lead(s));
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        t.setTextColor(color);
        if (bold) t.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        t.setLineSpacing(0, 1.1f);
        return t;
    }

    static TextView one(Context c, CharSequence s, float sp, int color, boolean bold) {
        TextView t = text(c, s, sp, color, bold);
        t.setSingleLine(true);
        t.setEllipsize(TextUtils.TruncateAt.END);
        return t;
    }

    static LinearLayout vbox(Context c) {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.VERTICAL);
        return l;
    }

    static LinearLayout hbox(Context c) {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.HORIZONTAL);
        l.setGravity(Gravity.CENTER_VERTICAL);
        return l;
    }

    static LinearLayout.LayoutParams lp(int w, int h) {
        return new LinearLayout.LayoutParams(w, h);
    }

    static LinearLayout.LayoutParams weight(float w) {
        return new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, w);
    }

    static LinearLayout.LayoutParams fillW() {
        return new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
    }

    static LinearLayout.LayoutParams margins(Context c, int l, int t, int r, int b) {
        LinearLayout.LayoutParams p = fillW();
        p.setMargins(dp(c, l), dp(c, t), dp(c, r), dp(c, b));
        return p;
    }

    /** 흰 카드(둥근 모서리 · 옅은 테두리) */
    static LinearLayout card(Context c) {
        LinearLayout l = vbox(c);
        l.setBackground(box(CARD, 12, LINE, c));
        int p = dp(c, 14);
        l.setPadding(p, p, p, p);
        return l;
    }

    static View add(LinearLayout parent, View v, int topMarginDp) {
        LinearLayout.LayoutParams p = fillW();
        p.topMargin = dp(parent.getContext(), topMarginDp);
        parent.addView(v, p);
        return v;
    }

    static TextView title(Context c, CharSequence s) {
        return text(c, clean(s), 16, TEXT, true);
    }

    static TextView mute(Context c, CharSequence s) {
        return text(c, s, 13, MUTE, false);
    }

    /** 단추 — primary 면 파란 바탕, 아니면 흰 바탕 파란 글자 */
    static TextView button(Context c, String label, boolean primary, View.OnClickListener on) {
        TextView b = text(c, clean(label), 15, primary ? ON_ACC : ACC, true);
        b.setGravity(Gravity.CENTER);
        b.setMinHeight(dp(c, 46));
        int ph = dp(c, 16);
        b.setPadding(ph, dp(c, 10), ph, dp(c, 10));
        pressable(b, primary ? ACC : CARD, 10, primary ? 0 : ACC);
        if (on != null) b.setOnClickListener(on);
        return b;
    }

    static TextView dangerButton(Context c, String label, View.OnClickListener on) {
        TextView b = button(c, label, false, on);
        b.setTextColor(RED);
        pressable(b, CARD, 10, RED);
        return b;
    }

    /** 고르는 칩(전체·안 읽음 …) */
    static TextView chip(Context c, String label, boolean on) {
        TextView t = one(c, clean(label), 14, on ? ON_ACC : TEXT, on);
        t.setGravity(Gravity.CENTER);
        t.setPadding(dp(c, 14), dp(c, 7), dp(c, 14), dp(c, 7));
        pressable(t, on ? ACC : CARD, R, on ? 0 : LINE);
        return t;
    }

    /** 밑줄 탭(전자결재 「결재할 문서 · 진행 중 · 완료」) — 고른 것은 파랑 글씨 + 굵은 밑줄 */
    static TextView tab(Context c, String label, boolean on) {
        TextView t = one(c, clean(label), 15, on ? ACC : MUTE, on);
        t.setGravity(Gravity.CENTER);
        t.setPadding(dp(c, 6), dp(c, 12), dp(c, 6), dp(c, 12));
        tabOn(t, on);
        return t;
    }

    static void tabOn(TextView t, boolean on) {
        Context c = t.getContext();
        t.setTextColor(on ? ACC : MUTE);
        t.setTypeface(Typeface.DEFAULT, on ? Typeface.BOLD : Typeface.NORMAL);
        GradientDrawable line = new GradientDrawable();
        line.setColor(on ? ACC : Color.TRANSPARENT);
        android.graphics.drawable.LayerDrawable ld = new android.graphics.drawable.LayerDrawable(new android.graphics.drawable.Drawable[]{new android.graphics.drawable.ColorDrawable(CARD), line});
        ld.setLayerGravity(1, Gravity.BOTTOM);
        ld.setLayerHeight(1, dp(c, on ? 3 : 0));
        t.setBackground(new RippleDrawable(ColorStateList.valueOf(Color.parseColor("#14000000")), ld, null));
        t.setClickable(true);
    }

    static void chipOn(TextView t, boolean on) {
        t.setTextColor(on ? ON_ACC : TEXT);
        t.setTypeface(Typeface.DEFAULT, on ? Typeface.BOLD : Typeface.NORMAL);
        pressable(t, on ? ACC : CARD, R, on ? 0 : LINE);
    }

    /** 가로로 밀리는 칩 줄 */
    static HorizontalScrollView chipRow(Context c, LinearLayout inner) {
        HorizontalScrollView h = new HorizontalScrollView(c);
        h.setHorizontalScrollBarEnabled(false);
        inner.setOrientation(LinearLayout.HORIZONTAL);
        h.addView(inner);
        return h;
    }

    static void addChip(LinearLayout row, TextView chip) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        p.rightMargin = dp(row.getContext(), 8);
        row.addView(chip, p);
    }

    /** 작은 딱지(상태·경고) */
    static TextView tag(Context c, String s, int fg, int bg) {
        TextView t = one(c, clean(s), 12, fg, true);
        t.setPadding(dp(c, 7), dp(c, 2), dp(c, 7), dp(c, 2));
        t.setBackground(box(bg, 3, fg & 0x40FFFFFF, c));
        return t;
    }

    static EditText input(Context c, String hint) {
        EditText e = new EditText(c);
        e.setHint(hint);
        e.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        e.setTextColor(TEXT);
        e.setHintTextColor(HINT);
        e.setSingleLine(true);
        e.setBackground(box(CARD, 10, LINE, c));
        int p = dp(c, 12);
        e.setPadding(p, dp(c, 10), p, dp(c, 10));
        e.setMinHeight(dp(c, 46));
        return e;
    }

    static EditText number(Context c, String hint, boolean decimal) {
        EditText e = input(c, hint);
        e.setInputType(InputType.TYPE_CLASS_NUMBER | (decimal ? InputType.TYPE_NUMBER_FLAG_DECIMAL : 0));
        e.setGravity(Gravity.END | Gravity.CENTER_VERTICAL);
        e.setSelectAllOnFocus(true);
        return e;
    }

    /** 이름 : 값 한 줄 */
    static LinearLayout kv(Context c, String k, CharSequence v) {
        LinearLayout r = hbox(c);
        r.setPadding(0, dp(c, 5), 0, dp(c, 5));
        r.setGravity(Gravity.TOP);
        TextView a = text(c, k, 14, MUTE, false);
        r.addView(a, new LinearLayout.LayoutParams(dp(c, 92), ViewGroup.LayoutParams.WRAP_CONTENT));
        TextView b = text(c, v, 15, TEXT, false);
        b.setTextIsSelectable(true);
        r.addView(b, weight(1));
        return r;
    }

    /** 큰 숫자 칸(요약 카드 안) */
    static LinearLayout stat(Context c, String label, String value, int color) {
        LinearLayout l = vbox(c);
        l.setPadding(dp(c, 10), dp(c, 8), dp(c, 10), dp(c, 8));
        l.setBackground(box(BG, 10, 0, c));
        l.addView(one(c, label, 12.5f, MUTE, false));
        l.addView(one(c, value, 20, color, true));
        return l;
    }

    /** 숫자 칸 여러 개를 한 줄(폰) 또는 넓게 */
    static LinearLayout statRow(Context c, View... cells) {
        LinearLayout r = hbox(c);
        for (int i = 0; i < cells.length; i++) {
            LinearLayout.LayoutParams p = weight(1);
            if (i > 0) p.leftMargin = dp(c, 8);
            r.addView(cells[i], p);
        }
        return r;
    }

    static View line(Context c) {
        View v = new View(c);
        v.setBackgroundColor(LINE);
        v.setLayoutParams(new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 1));
        return v;
    }

    /** 비었음·오류 안내(가운데) */
    static LinearLayout empty(Context c, String icon, String msg, String sub) {
        LinearLayout l = vbox(c);
        l.setGravity(Gravity.CENTER);
        int p = dp(c, 28);
        l.setPadding(p, p, p, p);
        TextView m = text(c, clean(msg), 16, TEXT, true);
        m.setGravity(Gravity.CENTER);
        l.addView(m);
        if (sub != null && !sub.isEmpty()) {
            TextView s = text(c, sub, 14, MUTE, false);
            s.setGravity(Gravity.CENTER);
            s.setPadding(0, dp(c, 6), 0, 0);
            l.addView(s);
        }
        return l;
    }

    static final DecimalFormat NUM = new DecimalFormat("#,##0.##");
    static final DecimalFormat INT = new DecimalFormat("#,##0");

    static String num(double v) {
        return NUM.format(v);
    }

    static String won(double v) {
        if (Math.abs(v) >= 100000000) return NUM.format(Math.round(v / 1000000.0) / 100.0) + "억";
        if (Math.abs(v) >= 10000) return INT.format(Math.round(v / 10000.0)) + "만";
        return INT.format(v);
    }

    static String size(double b) {
        if (b >= 1048576) return NUM.format(Math.round(b / 104857.6) / 10.0) + "MB";
        if (b >= 1024) return INT.format(Math.round(b / 1024)) + "KB";
        return INT.format(b) + "B";
    }

    static void hideKeyboard(Activity a) {
        View v = a.getCurrentFocus();
        if (v == null) return;
        android.view.inputmethod.InputMethodManager im = (android.view.inputmethod.InputMethodManager) a.getSystemService(Context.INPUT_METHOD_SERVICE);
        if (im != null) im.hideSoftInputFromWindow(v.getWindowToken(), 0);
    }
}
