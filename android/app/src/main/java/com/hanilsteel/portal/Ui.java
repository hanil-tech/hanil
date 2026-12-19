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
    static final int INK = Color.parseColor("#1B2A4A");
    static final int ACC = Color.parseColor("#2954A5");
    static final int ACC_BG = Color.parseColor("#EEF3FD");
    static final int BG = Color.parseColor("#F4F6FA");
    static final int CARD = Color.WHITE;
    static final int LINE = Color.parseColor("#E3E8F0");
    static final int TEXT = Color.parseColor("#111827");
    static final int MUTE = Color.parseColor("#6B7280");
    static final int RED = Color.parseColor("#DC2626");
    static final int RED_BG = Color.parseColor("#FEF2F2");
    static final int ORANGE = Color.parseColor("#C2410C");
    static final int ORANGE_BG = Color.parseColor("#FFF7ED");
    static final int GREEN = Color.parseColor("#15803D");
    static final int GREEN_BG = Color.parseColor("#F0FDF4");
    static final int YELLOW_BG = Color.parseColor("#FEFCE8");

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
        g.setCornerRadius(dp(c, radiusDp));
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
        t.setText(s);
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
        return text(c, s, 16, TEXT, true);
    }

    static TextView mute(Context c, CharSequence s) {
        return text(c, s, 13, MUTE, false);
    }

    /** 단추 — primary 면 파란 바탕, 아니면 흰 바탕 파란 글자 */
    static TextView button(Context c, String label, boolean primary, View.OnClickListener on) {
        TextView b = text(c, label, 15, primary ? Color.WHITE : ACC, true);
        b.setGravity(Gravity.CENTER);
        b.setMinHeight(dp(c, 46));
        int ph = dp(c, 16);
        b.setPadding(ph, dp(c, 10), ph, dp(c, 10));
        pressable(b, primary ? ACC : Color.WHITE, 10, primary ? 0 : ACC);
        if (on != null) b.setOnClickListener(on);
        return b;
    }

    static TextView dangerButton(Context c, String label, View.OnClickListener on) {
        TextView b = button(c, label, false, on);
        b.setTextColor(RED);
        pressable(b, Color.WHITE, 10, RED);
        return b;
    }

    /** 고르는 칩(전체·안 읽음 …) */
    static TextView chip(Context c, String label, boolean on) {
        TextView t = one(c, label, 14, on ? Color.WHITE : TEXT, on);
        t.setGravity(Gravity.CENTER);
        t.setPadding(dp(c, 14), dp(c, 7), dp(c, 14), dp(c, 7));
        pressable(t, on ? ACC : Color.WHITE, 99, on ? 0 : LINE);
        return t;
    }

    static void chipOn(TextView t, boolean on) {
        t.setTextColor(on ? Color.WHITE : TEXT);
        t.setTypeface(Typeface.DEFAULT, on ? Typeface.BOLD : Typeface.NORMAL);
        pressable(t, on ? ACC : Color.WHITE, 99, on ? 0 : LINE);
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
        TextView t = one(c, s, 12, fg, true);
        t.setPadding(dp(c, 8), dp(c, 3), dp(c, 8), dp(c, 3));
        t.setBackground(box(bg, 6, 0, c));
        return t;
    }

    static EditText input(Context c, String hint) {
        EditText e = new EditText(c);
        e.setHint(hint);
        e.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        e.setTextColor(TEXT);
        e.setHintTextColor(Color.parseColor("#9CA3AF"));
        e.setSingleLine(true);
        e.setBackground(box(Color.WHITE, 10, LINE, c));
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
        TextView i = text(c, icon, 40, TEXT, false);
        i.setGravity(Gravity.CENTER);
        l.addView(i);
        TextView m = text(c, msg, 16, TEXT, true);
        m.setGravity(Gravity.CENTER);
        m.setPadding(0, dp(c, 10), 0, 0);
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
