package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   🏠 폰 홈 화면 위젯 — 결재 대기 · 안 읽은 메일 (2026-12-26 사용자 「모두 진행해」 중 위젯)
// ════════════════════════════════════════════════════════════════════
//   ⭐ 숫자는 앱(첫 화면)과 알림 일꾼(ChatWatch)이 셀 때마다 여기로 밀어 넣는다 — 위젯이 따로 포털에 묻지 않는다.
//   ⭐ 「결재 대기」를 누르면 전자결재, 「안 읽은 메일」을 누르면 메일, 나머지는 첫 화면.

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.widget.RemoteViews;

public class HomeWidget extends AppWidgetProvider {

    /** 숫자를 새로 알린다(-1 이면 그 칸은 그대로) */
    static void push(Context c, int appr, int mail) {
        try {
            SharedPreferences sp = c.getSharedPreferences("hanilWidget", Context.MODE_PRIVATE);
            SharedPreferences.Editor ed = sp.edit();
            if (appr >= 0) ed.putInt("appr", appr);
            if (mail >= 0) ed.putInt("mail", mail);
            ed.putLong("at", System.currentTimeMillis()).apply();
            AppWidgetManager m = AppWidgetManager.getInstance(c);
            int[] ids = m.getAppWidgetIds(new ComponentName(c, HomeWidget.class));
            if (ids != null && ids.length > 0) draw(c, m, ids);
        } catch (Exception ignore) {
        }
    }

    @Override
    public void onUpdate(Context c, AppWidgetManager m, int[] ids) {
        draw(c, m, ids);
    }

    static void draw(Context c, AppWidgetManager m, int[] ids) {
        SharedPreferences sp = c.getSharedPreferences("hanilWidget", Context.MODE_PRIVATE);
        int appr = sp.getInt("appr", -1), mail = sp.getInt("mail", -1);
        long at = sp.getLong("at", 0);
        RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.widget_home);
        v.setTextViewText(R.id.w_appr_n, appr < 0 ? "–" : String.valueOf(appr));
        v.setTextViewText(R.id.w_mail_n, mail < 0 ? "–" : (mail > 999 ? "999+" : String.valueOf(mail)));
        v.setTextViewText(R.id.w_time, at == 0 ? "" : new java.text.SimpleDateFormat("HH:mm", java.util.Locale.KOREA).format(new java.util.Date(at)) + " 기준");
        v.setOnClickPendingIntent(R.id.w_root, pi(c, MainActivity.class, 1));
        v.setOnClickPendingIntent(R.id.w_appr, pi(c, ApprActivity.class, 2));
        v.setOnClickPendingIntent(R.id.w_mail, pi(c, MailActivity.class, 3));
        m.updateAppWidget(ids, v);
    }

    static PendingIntent pi(Context c, Class<?> k, int code) {
        Intent i = new Intent(c, k).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        return PendingIntent.getActivity(c, 9100 + code, i, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }
}
