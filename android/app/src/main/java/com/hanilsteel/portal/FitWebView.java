package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   📜 내용 길이만큼 늘어나는 WebView — 바깥 ScrollView 하나로 끝까지 내려가게
// ════════════════════════════════════════════════════════════════════
//   사용자 「전자 결제나 메일이 길면 화면이 다 안 보여」(2026-12-21)
//   ⚠ 고정 높이 WebView 를 ScrollView 안에 두면 손가락 끌기를 ScrollView 가 가져가
//     WebView 속은 안 내려간다 — 긴 문서·긴 메일의 아랫부분을 볼 길이 없었다.
//   ⭐ 그래서 WebView 를 **내용 높이만큼** 키운다. 그림이 늦게 뜨거나 확대해도 그릴 때마다 다시 잰다.
//   ⚠ 100vh 처럼 「창 높이」에 맞추는 페이지는 끝없이 커질 수 있어 상한(MAX_DP)을 둔다.

import android.content.Context;
import android.graphics.Canvas;
import android.view.ViewGroup;
import android.webkit.WebView;

public class FitWebView extends WebView {

    static final int MAX_DP = 40000;
    final int minPx, maxPx;

    public FitWebView(Context c, int minDp) {
        super(c);
        minPx = Ui.dp(c, minDp);
        maxPx = Ui.dp(c, MAX_DP);
        setVerticalScrollBarEnabled(false);
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        fit();
    }

    void fit() {
        int want = Math.max(minPx, Math.min(maxPx, computeVerticalScrollRange()));
        ViewGroup.LayoutParams lp = getLayoutParams();
        if (lp == null || Math.abs(lp.height - want) <= 2) return;
        lp.height = want;
        post(() -> setLayoutParams(lp));
    }
}
