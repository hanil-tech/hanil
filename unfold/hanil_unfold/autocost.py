"""[원가 계산하기] — 부품 하나를 보고 **레이저 절단 + 절곡기** 로 만들지 **프레스 금형** 으로 만들지 자동으로 판정하고,
그에 맞는 원가 (레이저 · 절곡 · 재료 / 프레스 공정 · 재료 · 금형비) 를 낸다.

판정은 공정 설계 (procplan.die_type) 와 같은 규칙: 성형면 (드로잉 · 곡면) 이 있으면 프레스 금형, 연간 수량이 적으면 (5,000 개 미만)
금형비 회수가 어려워 레이저 + 절곡기, 그 위는 크기 · 절곡 수 · 수량으로 복합 / 단발 / 순차 / 트랜스퍼 금형.
두 공법 모두 계산해 두어 참고 단가와 손익 분기 수량 (금형비 ÷ 개당 차액) 도 보인다."""
from __future__ import annotations

import math
from dataclasses import dataclass

from . import bendcalc as bc
from . import laserprice as lp
from . import metrics as mt
from . import procplan as pp
from . import quote as qt_

LASER = "레이저 + 절곡기"
PRESS = "프레스 금형"
MIN_PRESS_QTY = 5_000          # procplan.die_type [T2] 와 같음


def part_item(result, name, density):
    """전개 결과 하나 → 견적 · 금형비 계산이 쓰는 BomItem."""
    from .bom import BomItem
    m = mt.compute(result, density)
    w, h = result.size
    return BomItem(no=1, name=name or "부품", indices=[0], kind="판금", thickness=result.thickness,
                   flat_w=w, flat_h=h, blank_area=m.blank_area, weight=m.weight_kg,
                   bends=len(result.bends), result=result, category="자작 부품(판금)", procure="자작")


@dataclass
class AutoCost:
    name: str
    method: str                 # 공정 설계가 고른 형식 글 (예: 순차(프로그레시브) 금형, 금형 없이 레이저 절단 + 절곡기)
    why: str                    # 그 근거 [T1]…
    kind: str                   # LASER / PRESS
    forming: bool
    annual: int
    lot: int
    laser: lp.PartPrice         # 레이저 + 절곡기 로 만들 때 (늘 계산)
    press: qt_.PartCost | None  # 프레스로 만들 때 (늘 계산 — 레이저 판정이면 press_annual 수량 기준)
    press_annual: int
    features: object
    overhead_pct: float = 0.0
    profit_pct: float = 0.0

    @property
    def die_cost(self):
        return self.press.die_cost if self.press is not None else 0.0

    @property
    def die_per_piece(self):
        return self.die_cost / max(self.press_annual, 1)

    @property
    def press_unit(self):
        """프레스 개당 (재료 + 공정, 관리비 · 이윤 포함, 금형비 제외)."""
        if self.press is None:
            return 0.0
        return self.press.unit * (1 + self.overhead_pct / 100) * (1 + self.profit_pct / 100)

    @property
    def press_unit_with_die(self):
        return self.press_unit + self.die_per_piece

    @property
    def unit(self):
        return self.laser.unit if self.kind == LASER else self.press_unit

    @property
    def break_even(self):
        """금형을 만드는 게 이득이 되는 수량 (금형비 ÷ 개당 차액). 레이저가 더 싸지 않으면 0."""
        diff = self.laser.unit - self.press_unit
        if self.press is None or diff <= 0 or self.die_cost <= 0:
            return 0
        return int(math.ceil(self.die_cost / diff))

    def reasons(self):
        f = self.features
        out = []
        if self.forming:
            out.append("성형면 (드로잉 · 곡면) 이 있어 절곡기로는 못 만듦 → 프레스 금형 (수량과 상관없이)")
        else:
            out.append(f"굽힘만 있는 판금 (절곡 {f.bends} 곳, 전개 긴 변 {f.max_dim:.0f} mm, 구멍 {len(f.holes)} 개)")
        if self.annual < MIN_PRESS_QTY and not self.forming:
            out.append(f"연간 {self.annual:,} 개 — {MIN_PRESS_QTY:,} 개 미만이면 금형비 회수가 어려움 → 레이저 + 절곡기")
        else:
            out.append(f"연간 {self.annual:,} 개 → {self.method} ({self.why})")
        if self.press is not None and self.die_cost > 0:
            if self.break_even:
                out.append(f"손익 분기: 금형비 {self.die_cost:,.0f} 원 ÷ 개당 차액 {self.laser.unit - self.press_unit:,.0f} 원 "
                           f"= 약 {self.break_even:,} 개 (이보다 많이 만들면 금형이 이득)")
            elif self.press_unit >= self.laser.unit:
                out.append("프레스 개당 공정비가 레이저보다 싸지 않아 금형을 만들 이득이 없음")
        return out


def estimate(result, settings: bc.BendSettings, name="부품", annual=100_000, lot=None, laser_rates=None,
             quote_rates=None) -> AutoCost:
    """부품 하나 → 판정 + 두 공법 원가. laser_rates: laserprice.load(...), quote_rates: quote.load_rates(...)."""
    laser_rates = laser_rates if laser_rates is not None else lp.load(None)
    quote_rates = quote_rates if quote_rates is not None else qt_.load_rates(None)
    lot = int(lot or laser_rates.get("lot", 100) or 100)
    mat = settings.mat
    rt = pp.route(result, settings, annual)
    f = rt.features
    forming = bool(getattr(f, "forming", False))
    kind = LASER if "레이저" in rt.die_type else PRESS
    m = mt.compute(result, mat.density)
    laser = lp.price_one(1, name, 1, result, m, mat.code, laser_rates, lot=lot)
    item = part_item(result, name, mat.density)
    press_annual = annual
    pc = qt_.part_cost(item, settings, quote_rates, annual, lot=lot)
    if "레이저" in pc.method:                       # 레이저 판정 — 참고로 금형을 만들 때의 수량 기준으로 다시
        press_annual = max(annual, MIN_PRESS_QTY)
        pc = qt_.part_cost(item, settings, quote_rates, press_annual, lot=lot)
        if "레이저" in pc.method:
            pc = None
    return AutoCost(name, rt.die_type, rt.die_reason, kind, forming, int(annual), lot, laser, pc, press_annual, f,
                    float(quote_rates.get("overhead_pct", 0) or 0), float(quote_rates.get("profit_pct", 0) or 0))


def rows(ac: AutoCost):
    """엑셀 · 글로 내는 (항목, 값, 비고) 줄들."""
    out = [("부품", ac.name, ""), ("판정", ac.kind, f"{ac.method} — {ac.why}"), ("연간 수량", ac.annual, ""), ("로트", ac.lot, "")]
    for r in ac.reasons():
        out.append(("근거", r, ""))
    L = ac.laser
    out += [("레이저 절단", round(L.laser_won), f"{L.cut_m:.2f} m · 피어싱 {L.pierce} · {L.laser_sec:.0f} 초"),
            ("절곡기", round(L.bend_won), f"{L.bends} 회 · {L.bend_m:.2f} m"),
            ("재료 (레이저)", round(L.material_won), f"블랭크 {L.weight_kg:.3f} kg (사각 {L.rect_kg:.3f})"),
            ("레이저 + 절곡기 개당", round(L.unit), "관리비 · 이윤 포함")]
    if ac.press is not None:
        p = ac.press
        for o in p.opc:
            out.append((f"프레스 공정 · {o.op}", round(o.cost), f"{o.machine} · {o.tonf:.1f} tf · {o.seconds:.1f} 초/개"))
        out += [("재료 (프레스)", round(p.material), f"원자재 {p.gross_kg:.3f} kg"),
                ("프레스 개당", round(ac.press_unit), f"관리비 · 이윤 포함, 금형비 제외 (연 {ac.press_annual:,} 개 기준)"),
                ("금형비", round(ac.die_cost), f"{p.method} · 공정 {p.n_ops} · {p.die.stations if p.die else 0} 스테이션" if p.die else ""),
                ("금형비 개당 분담", round(ac.die_per_piece), f"÷ 연 {ac.press_annual:,} 개"),
                ("프레스 개당 (금형비 포함)", round(ac.press_unit_with_die), "")]
        if ac.break_even:
            out.append(("손익 분기 수량", ac.break_even, "이보다 많으면 금형이 이득"))
    out.append(("▶ 개당 원가 (판정 공법)", round(ac.unit), ac.kind))
    return out


def save_xlsx(ac: AutoCost, path):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "원가 판정"
    ws["A1"] = f"원가 계산 — {ac.name} (판정: {ac.kind})"
    ws["A1"].font = Font(bold=True, size=13)
    for j, h in enumerate(("항목", "값", "비고"), 1):
        ws.cell(3, j, h).font = Font(bold=True)
    for i, (k, v, n) in enumerate(rows(ac), 4):
        ws.cell(i, 1, k)
        ws.cell(i, 2, v)
        ws.cell(i, 3, n)
        if k.startswith("▶"):
            for j in (1, 2, 3):
                ws.cell(i, j).font = Font(bold=True)
    for col, wd in zip("ABC", (30, 16, 70)):
        ws.column_dimensions[col].width = wd
    wb.save(path)
