"""인터넷에서 모은 2D 레이저 절단 · 절곡 **참고 시세** (2026-12 조사) — [레이저·절곡·용접 견적] 창의 [인터넷 시세로 채우기].

국내 업체는 두께별 m 당 단가표를 공개하지 않고 (도면 받아 견적 · 임률은 회사 비밀), 공개된 숫자는 대부분 해외 (달러 · 유로) 가이드라
달러 표를 환율로 바꿔 쓰고, 국내 판금 업체가 밝힌 **어림 규칙** (가공비 = 자재비의 몇 배) 은 따로 둔다. 값은 모두 참고용 —
창에서 회사 값으로 고치면 그대로 저장된다.

출처 (검색 요약, 2026-12):
  [1] zemlaser.com/laser-cutting-cost-per-meter — 연강 1 mm 0.3 ~ 0.5 $/m … 20 mm 8 ~ 14 $/m, SUS 는 질소 절단이라 연강의 1.5 ~ 2 배
  [2] getlaserquote.com/blog/how-much-does-laser-cutting-cost — SUS304 3 mm 2.40 $/m · 6 mm 4.60 $/m · AL5052 3 mm 2.80 $/m (질소)
  [3] jushunmetal.com (유럽 2026) — 연강 3 mm 0.4 ~ 0.8 €/m (산소 · 공기), SUS 8 mm 질소 2 ~ 5 €/m
  [4] cncprotolabs.com/blog/laser-cutting-sheet-metal-cost — 절단 0.45 ~ 5.5 $/m (1 ~ 12 mm), 기계 임률 60 ~ 150 $/h
  [5] lyah-machining.com/sheet-metal-laser-cutting-price — 연강 1 mm 4.72 $/m · 6 mm 11.81 $/m (재료 · 준비 포함 업체 견적 수준)
  [6] axhera.com/brake-press/cost-guide, cncprotolabs.com/blog/sheet-metal-bending-cost, homeguide.com — 절곡 0.4 ~ 3.5 $/회
      (단순 0.5 ~ 1.5, 여러 번 1.5 ~ 3.5), 절곡기 임률 75 ~ 135 $/h, 준비 15 ~ 45 분 (10 ~ 60 $/건)
  [7] artizono.com/laser-cutting-cost, kirinlaser.com — 3 ~ 6 kW 파이버 임률 60 ~ 90 $/h (감가 · 전기 · 소모품)
  [8] dk-metal.co.kr/products_7.htm (동경판금) — 국내 어림: 레이저 가공비 ≈ 철판 자재비 × 3 ~ 4, 절곡 가공비 ≈ 철판 값 × 2.5 ~ 3,
      SUS 는 철판의 약 2 배
  [9] makeit.ai.kr/guide/sheet-bending, baro-order.com — 절곡은 한 번 누를 때마다 1 공수 (ㄷ 2 · ㅁ 4), 2 m 넘거나 두꺼우면 2 인 1 조로 약 2 배
  [10] kmong.com/gig/629577 — 소형 (300×300, 1.2 ~ 2 t, 재료 포함) 절곡 2 회 이하 7,000 원 · 4 회 이하 10,000 원 · 5 회 이상 15,000 원"""
from __future__ import annotations

import bisect

SURVEY = "2026-12"
FX_DEFAULT = 1_400.0          # 원/$ (창에서 바꿈)

# 두께 (mm) → $/m. 연강 = 산소 절단 ([1][3][4] 가운데 값), SUS · AL = 질소 ([1][2][3]). 사이는 직선 보간, 밖은 끝값.
CUT_USD_PER_M = {
    "steel": [(1, 0.45), (2, 0.65), (3, 0.85), (4, 1.1), (6, 1.6), (8, 2.3), (10, 3.2), (12, 4.4), (16, 7.0), (20, 11.0), (25, 16.0)],
    "sus":   [(1, 0.9), (2, 1.5), (3, 2.4), (4, 3.1), (6, 4.6), (8, 6.5), (10, 9.0), (12, 12.0), (16, 18.0), (20, 26.0)],
    "al":    [(1, 1.1), (2, 1.9), (3, 2.8), (4, 3.6), (6, 5.2), (8, 7.5), (10, 10.5), (12, 14.0), (16, 21.0), (20, 30.0)],
}
CUT_SOURCES = {"steel": "[1][3][4] 연강 산소", "sus": "[1][2][3] SUS 질소", "al": "[2] 알루미늄 질소"}
PIERCE_USD = 0.05             # 피어싱 1 곳 ($) — [4] 계산기류의 피어싱 요율 어림
LASER_RATE_USD_H = (60.0, 90.0)      # [7]
BEND_USD = {"simple": (0.5, 1.5), "multi": (1.5, 3.5)}   # [6] 1 회
BEND_RATE_USD_H = (75.0, 135.0)      # [6]
BEND_SETUP_MIN = (15.0, 45.0)        # [6]
KR_RULES = {"laser_x_material": (3.0, 4.0), "bend_x_material": (2.5, 3.0), "sus_x_steel": 2.0}   # [8]
KR_SMALL_PART = [(2, 7_000), (4, 10_000), (99, 15_000)]                                          # [10]


def family(code: str) -> str:
    from .diecalc import _family
    f = _family(code or "")
    if f in ("sus", "sus_aus"):
        return "sus"
    if f == "al":
        return "al"
    return "steel"


def cut_usd_per_m(code: str, t: float) -> float:
    pts = CUT_USD_PER_M[family(code)]
    xs = [p[0] for p in pts]
    if t <= xs[0]:
        return pts[0][1]
    if t >= xs[-1]:
        return pts[-1][1]
    i = bisect.bisect_right(xs, t)
    (x0, y0), (x1, y1) = pts[i - 1], pts[i]
    return y0 + (y1 - y0) * (t - x0) / (x1 - x0)


def cut_won_per_m(code: str, t: float, fx: float = FX_DEFAULT) -> float:
    return cut_usd_per_m(code, t) * fx


def bend_won(fx: float = FX_DEFAULT, multi: bool = False) -> float:
    lo, hi = BEND_USD["multi" if multi else "simple"]
    return (lo + hi) / 2 * fx


def table_rows(fx: float = FX_DEFAULT):
    """(두께, 연강 원/m, SUS 원/m, AL 원/m) — 창의 참고표."""
    ts = sorted({p[0] for pts in CUT_USD_PER_M.values() for p in pts})
    return [(t, round(cut_won_per_m("SPCC", t, fx)), round(cut_won_per_m("SUS304", t, fx)), round(cut_won_per_m("AL5052", t, fx)))
            for t in ts]


def apply(rates: dict, fx: float = FX_DEFAULT) -> dict:
    """laserprice 단가 dict 에 참고 시세를 넣는다 (m 당 단가표 방식 + 절곡 회당 단가표 + 임률)."""
    L = rates.setdefault("laser", {})
    L["mode"] = "table"
    L["fx"] = fx
    L["per_m_steel"] = {str(t): round(v * fx) for t, v in CUT_USD_PER_M["steel"]}
    L["per_m_sus"] = {str(t): round(v * fx) for t, v in CUT_USD_PER_M["sus"]}
    L["per_m_al"] = {str(t): round(v * fx) for t, v in CUT_USD_PER_M["al"]}
    L["pierce_won"] = round(PIERCE_USD * fx)
    L["rate"] = round(sum(LASER_RATE_USD_H) / 2 * fx, -3)
    B = rates.setdefault("bend", {})
    B["mode"] = "table"
    B["per_bend"] = round(bend_won(fx), -2)
    B["per_m"] = round(bend_won(fx, True) - bend_won(fx), -2)     # 긴 절곡 (1 m) 은 '여러 번 · 큰 것' 값으로
    B["per_mm_t"] = 0.0
    B["rate"] = round(sum(BEND_RATE_USD_H) / 2 * fx, -3)
    B["setup_min"] = sum(BEND_SETUP_MIN) / 2
    rates["market_applied"] = SURVEY
    return rates


def per_m_from_rates(rates: dict, code: str, t: float) -> float:
    """저장된 m 당 표 (apply 가 넣은 것, 창에서 고칠 수 있음) 에서 보간. 표가 없으면 참고 시세."""
    L = rates.get("laser", {})
    tab = L.get({"steel": "per_m_steel", "sus": "per_m_sus", "al": "per_m_al"}[family(code)])
    if not tab:
        return cut_won_per_m(code, t, float(L.get("fx", FX_DEFAULT)))
    pts = sorted((float(k), float(v)) for k, v in tab.items())
    xs = [p[0] for p in pts]
    if t <= xs[0]:
        return pts[0][1]
    if t >= xs[-1]:
        return pts[-1][1]
    i = bisect.bisect_right(xs, t)
    (x0, y0), (x1, y1) = pts[i - 1], pts[i]
    return y0 + (y1 - y0) * (t - x0) / (x1 - x0)


def kr_check(material_won: float, code: str):
    """국내 어림 [8]: 재료비로 본 레이저 · 절곡 가공비 범위 (원) — 비교용."""
    k = KR_RULES["sus_x_steel"] if family(code) == "sus" else 1.0
    lo, hi = KR_RULES["laser_x_material"]
    blo, bhi = KR_RULES["bend_x_material"]
    return (material_won * lo * k, material_won * hi * k), (material_won * blo * k, material_won * bhi * k)


def sources_html():
    return ("<p><b>참고 시세 출처 (" + SURVEY + " 인터넷 조사)</b> — 국내 업체는 두께별 단가표를 공개하지 않아 해외 가이드의 달러 표를 환율로 바꿈. "
            "값은 참고용이며 회사 값으로 고쳐 쓰세요.</p><ul>"
            "<li><a href='https://zemlaser.com/laser-cutting-cost-per-meter/'>zemlaser — 2026 m 당 단가 가이드</a> (연강 1 mm 0.3 ~ 0.5 $/m, 20 mm 8 ~ 14 $/m, SUS 1.5 ~ 2 배)</li>"
            "<li><a href='https://getlaserquote.com/blog/how-much-does-laser-cutting-cost.html'>getlaserquote — SUS304 3 mm 2.4 · 6 mm 4.6, AL5052 3 mm 2.8 $/m</a></li>"
            "<li><a href='https://www.jushunmetal.com/blog/laser-cutting-sheet-metal-cost-per-meter-europe/'>jushunmetal — 유럽 2026 (연강 3 mm 0.4 ~ 0.8 €/m)</a></li>"
            "<li><a href='https://www.cncprotolabs.com/blog/laser-cutting-sheet-metal-cost'>cncprotolabs — 절단 0.45 ~ 5.5 $/m, 임률 60 ~ 150 $/h</a>, "
            "<a href='https://www.cncprotolabs.com/blog/sheet-metal-bending-cost'>절곡 회당 단가</a></li>"
            "<li><a href='https://www.lyah-machining.com/sheet-metal-laser-cutting-price/'>lyah-machining — 업체 견적 수준 (1 mm 4.72 $/m)</a></li>"
            "<li><a href='https://axhera.com/brake-press/cost-guide'>axhera — 절곡 0.4 ~ 3.5 $/회, 임률 75 ~ 135 $/h, 준비 15 ~ 45 분</a></li>"
            "<li><a href='https://artizono.com/laser-cutting-cost/'>artizono — 출력별 레이저 시간당 비용표</a></li>"
            "<li><a href='http://www.dk-metal.co.kr/products_7.htm'>동경판금 — 국내 어림: 레이저 가공비 ≈ 자재비 × 3 ~ 4, 절곡 ≈ × 2.5 ~ 3, SUS 2 배</a></li>"
            "<li><a href='https://makeit.ai.kr/guide/sheet-bending'>MakeIT — 절곡 공수 (ㄷ 2 · ㅁ 4), 2 m 넘으면 2 인 1 조 약 2 배</a>, "
            "<a href='https://makeit.ai.kr/guide/laser-cutting'>레이저 단가 요인</a></li>"
            "<li><a href='https://kmong.com/gig/629577'>크몽 판금 가공 — 소형 재료 포함 절곡 2 회 7,000 · 4 회 10,000 · 5 회+ 15,000 원</a></li></ul>")
