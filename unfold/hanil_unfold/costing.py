"""공정별 힘(톤수) → 사용 기계 → 공정 시간 × 기계 임률, 그리고 금형 견적.

기계 목록·임률·금형 단가는 사용자가 [견적 → 기계·임률 / 금형 단가] 에서 바꾼다 (아래는 예시값).

톤수
  · 전단 (블랭킹·노칭·트림·피어싱·분리)  P = L·t·τ,  τ = 인장강도 × 0.8
  · 굽힘 (에어)                           F = 1.33·σb·L·t²/V  (바텀 ×2, 코이닝 ×5)
  · 드로우 (자유곡면 성형품, 어림)         F = 블랭크 둘레 × t × σb × 0.7 + 블랭크 홀더 (그 30 %)
  · 순차·트랜스퍼 금형은 모든 공정을 한 프레스에서 → 공정 힘의 합, 단발(탠덤)은 공정마다
  · 기계 선택: 필요 톤수 × 여유 (기본 1.3) 이상인 가장 작은 기계, 절곡기는 절곡 길이 ≤ 기계 길이
시간
  · 프레스: 1 타 = 60 / SPM 초 (순차·트랜스퍼는 부품당 1 타, 단발은 공정마다 1 타)
  · 절곡기: 절곡 1 회 초 (손 다루기 포함)
  · 레이저: 절단 길이 / 속도(두께별) + 피어싱 시간
  · 준비(금형 교환·세팅) 분 × 임률 ÷ 로트 수량
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

import numpy as np

from . import bendcalc as bc
from . import diecalc as dc

PRESS, BRAKE, LASER, MACHINING = "프레스", "절곡기", "레이저", "가공기"

# 예시 기계 (회사 기계로 바꿀 것). capacity: 프레스·절곡기 톤, 레이저 최대 두께 mm
DEFAULT_MACHINES = [
    {"name": "프레스 60톤", "kind": PRESS, "capacity": 60, "length": 0, "stroke": 120, "rate": 40000, "spm": 35, "setup_min": 30},
    {"name": "프레스 110톤", "kind": PRESS, "capacity": 110, "length": 0, "stroke": 150, "rate": 50000, "spm": 30, "setup_min": 40},
    {"name": "프레스 200톤", "kind": PRESS, "capacity": 200, "length": 0, "stroke": 200, "rate": 70000, "spm": 22, "setup_min": 60},
    {"name": "프레스 300톤", "kind": PRESS, "capacity": 300, "length": 0, "stroke": 250, "rate": 90000, "spm": 18, "setup_min": 60},
    {"name": "프레스 500톤", "kind": PRESS, "capacity": 500, "length": 0, "stroke": 300, "rate": 130000, "spm": 12, "setup_min": 90},
    {"name": "프레스 800톤", "kind": PRESS, "capacity": 800, "length": 0, "stroke": 400, "rate": 200000, "spm": 10, "setup_min": 120},
    {"name": "절곡기 100톤 3m", "kind": BRAKE, "capacity": 100, "length": 3100, "rate": 35000, "spm": 0,
     "setup_min": 10, "sec_per_op": 18},
    {"name": "절곡기 220톤 4m", "kind": BRAKE, "capacity": 220, "length": 4100, "rate": 45000, "spm": 0,
     "setup_min": 15, "sec_per_op": 25},
    {"name": "절곡기 400톤 6m", "kind": BRAKE, "capacity": 400, "length": 6100, "rate": 70000, "spm": 0,
     "setup_min": 20, "sec_per_op": 40},
    {"name": "파이버 레이저 6kW", "kind": LASER, "capacity": 25, "length": 0, "rate": 80000, "spm": 0,
     "setup_min": 5, "speed_1mm": 35},
    {"name": "선반·MCT", "kind": MACHINING, "capacity": 0, "length": 0, "rate": 45000, "spm": 0,
     "setup_min": 30, "sec_per_kg": 240},
]

# 금형 견적 단가 (예시값)
DEFAULT_DIE = {
    "design_per_station": 400_000,      # 설계 (공정당)
    "steel_kg": 2_800,                  # 다이 세트·플레이트 (SM45C·SS) 원/kg
    "insert_kg_per_station": 15,        # 펀치·다이 인서트 (SKD11) kg/공정
    "insert_steel_kg": 12_000,          # SKD11 원/kg
    "heat_kg": 3_500,                   # 열처리 원/kg (인서트)
    "machining_per_station": 1_500_000,  # 와이어컷·MCT·연삭 (공정당)
    "std_parts_base": 600_000,          # 가이드 포스트·부시·볼트 (금형 1 벌)
    "std_parts_per_station": 250_000,   # 펀치·스프링·리프터 (공정당)
    "assembly_base": 1_000_000,         # 조립·트라이 (1 벌)
    "assembly_per_station": 250_000,
    "drawing_factor": 1.8,              # 드로우·성형 공정은 가공·트라이가 더 듦 (배수)
    "plate_thickness": 320,             # 다이 세트 전체 두께 mm (윗형 + 아랫형)
    "margin": 90,                       # 스트립·부품 둘레 여유 mm
    "overhead_pct": 10.0,
    "profit_pct": 10.0,
    # 강판 다이 세트 금형의 제작·설계는 "문헌 시간 모델 × 임률" (dieestimate: Boothroyd·Dewhurst·Knight 3판 9장, Zenger 1989,
    # Suchy 금형 설계 핸드북 15장) — 공정마다 외곽 둘레·크기·구멍 수·절곡선 길이로 시간을 세고 임률을 곱한다.
    "hour_model": 1,                    # 1 문헌 시간 모델, 0 예전 방식 (공정당 고정 금액)
    "making_rate": 45_000,              # 금형 제작 임률 원/시간 (와이어 컷·MCT·연삭·조립·트라이 평균, 2024 중소 금형 업체)
    "design_rate": 50_000,              # 설계 임률 원/시간
    "progressive_factor": 2.0,          # 순차 금형 = 단발 금형 합 × 이 값 (1.5 아주 간단 ~ 3 아주 복잡)
    # 대형 금형은 다이 몸체를 주물(회주철 FC300=GC300, 드로우 펀치·누르개는 구상흑연주철 FCD)로 만든다.
    # 견적은 "금형 무게 × kg 단가 + 금형 가공" (다이 베이스 + 공구실 비용, aPriori·현장 관례). 단가는 업체 견적으로 고칠 것.
    "structure": 0,                     # 0 자동 (크기·무게로), 1 강판 다이 세트, 2 주물
    "cast_size_mm": 1500,               # 단발·트랜스퍼 금형 몸체 긴 변이 이 값을 넘으면 주물 (OEM 금형 표준 1,500 mm 경계)
    "cast_kg_limit": 2000,              # 강판 다이 세트 1 벌 무게가 이 값을 넘으면 주물 (주물 홀더 1.5 ~ 3 t 부터)
    "std_dieset_mm": 600,               # 이 크기 (긴 변 × 400) 까지는 시판 표준 다이 세트 (카탈로그 최대 24 × 16 in)
    "cast_thin_mm": 1.5,                # 트랜스퍼 성형 금형: 판 두께가 이보다 얇고 몸체가 1,000 mm 를 넘으면 주물로 해도 됨
    "cast_kg": 3_000,                   # FC300 (GC300) 주물 원/kg
    "cast_fcd_kg": 4_000,               # FCD 주물 원/kg (고순도 선철 — FC 보다 비쌈)
    "pattern_kg": 600,                  # 발포(스티로폼) 모형 원/kg (주물 무게당, 주물값의 약 20 %)
    "cast_fill": 0.35,                  # 외형 덩어리 대비 실제 주물 무게 (리브·빈 곳 구조)
    "cast_margin": 200,                 # 주물 금형 둘레 여유 mm (가이드·스토퍼·쿠션 핀 자리)
    "nc_hours_m2": 40,                  # 형면 NC 가공 시간 (형면 1 m² · 면 하나당, 황삭~정삭)
    "nc_rate": 90_000,                  # NC 가공 임률 원/시간
    "edge_kg_m": 28,                    # 트림·피어스 칼날 인서트 (60×60 SKD11) kg/m
}

SAFETY = 1.3

# ---------------------------------------------------------------- 기계 임률 계산
# 독일 Maschinenstundensatz (VDI 3258 의 틀): 감가상각 + 계산상 이자 (투자액의 절반에 이자율) + 공간 + 전력 + 보수,
# 1 년 가동 시간으로 나눔. 일본 チャージ (加工費レート) 도 같은 틀 — 사람 몫 (노무 임률 × 인원) 을 더해
# 견적의 기계 임률 (원/시간, 사람 포함) 이 된다.
RATE_DEFAULTS = {
    "price": 300_000_000,     # 기계 값 (원)
    "years": 10,              # 감가상각 연수
    "interest_pct": 5.0,      # 계산상 이자율 (투자액의 절반에)
    "area_m2": 30,            # 차지 넓이 (통로 몫 포함)
    "rent_m2": 80_000,        # 공간 값 원/m²·년
    "power_kw": 30,           # 모터 정격
    "load": 0.5,              # 평균 부하율
    "kwh": 150,               # 전기 원/kWh
    "maint_pct": 3.0,         # 보수비 (기계 값의 %/년)
    "hours": 3_600,           # 1 년 가동 시간 (240 일 × 2 교대 × 8 h × 가동 94 %)
    "wage": 30_000,           # 노무 임률 원/시간
    "crew": 1.0,              # 인원
}
RATE_NAMES = {
    "price": "기계 값 (원)", "years": "감가상각 (년)", "interest_pct": "이자율 (%, 투자액 절반에)",
    "area_m2": "넓이 (m²)", "rent_m2": "공간 값 (원/m²·년)", "power_kw": "전력 (kW)", "load": "평균 부하율",
    "kwh": "전기 (원/kWh)", "maint_pct": "보수비 (%/년)", "hours": "1 년 가동 (h)", "wage": "노무 임률 (원/h)",
    "crew": "인원",
}


def machine_rate(p):
    """(합계 원/시간, [(항목, 원/시간, 산식)]) — 기계 몫 + 사람 몫."""
    q = dict(RATE_DEFAULTS)
    q.update(p or {})
    h = max(q["hours"], 1)
    rows = [
        ("감가상각", q["price"] / max(q["years"], 1) / h, f"{q['price']:,.0f} ÷ {q['years']:g} 년 ÷ {h:,.0f} h"),
        ("계산상 이자", q["price"] / 2 * q["interest_pct"] / 100 / h,
         f"{q['price']:,.0f} ÷ 2 × {q['interest_pct']:g} % ÷ {h:,.0f} h"),
        ("공간", q["area_m2"] * q["rent_m2"] / h, f"{q['area_m2']:g} m² × {q['rent_m2']:,.0f} ÷ {h:,.0f} h"),
        ("전력", q["power_kw"] * q["load"] * q["kwh"], f"{q['power_kw']:g} kW × {q['load']:g} × {q['kwh']:g} 원"),
        ("보수", q["price"] * q["maint_pct"] / 100 / h, f"{q['price']:,.0f} × {q['maint_pct']:g} % ÷ {h:,.0f} h"),
    ]
    machine = sum(r[1] for r in rows)
    rows.append(("기계 몫 합계", machine, "Maschinenstundensatz"))
    rows.append(("사람 몫", q["wage"] * q["crew"], f"{q['wage']:,.0f} × {q['crew']:g} 명"))
    total = machine + q["wage"] * q["crew"]
    return total, rows


def default_costing():
    return {"machines": copy.deepcopy(DEFAULT_MACHINES), "die": dict(DEFAULT_DIE), "safety": SAFETY}


@dataclass
class OpCost:
    op: str
    kind: str              # 프레스 / 절곡기 / 레이저 / 가공기
    force_n: float         # 공정 힘 (N)
    machine: str = ""
    seconds: float = 0.0   # 부품당
    cost: float = 0.0      # 원/개 (준비 포함)
    note: str = ""

    @property
    def tonf(self):
        return self.force_n / dc.TON


def default_stroke(capacity):
    """프레스 행정 어림 (mm) — 표에 행정이 없을 때."""
    return float(np.interp(capacity, [60, 110, 200, 300, 500, 800], [120, 150, 200, 250, 300, 400]))


RATED_ANGLE = 30.0     # 크랭크 프레스 정격 톤수 각도 (하사점 앞 30°, ISO)


def press_factor(m, height):
    """하사점 위 height mm 에서 쓸 수 있는 힘 / 정격 톤수. 크랭크 F(α) = P · sin 30° / sin α (α > 30°)
    (α: 하사점에서 잰 크랭크 각, h = S/2 · (1 − cos α)). 미국 The Fabricator 「Understanding press tonnage」."""
    S = float(m.get("stroke") or default_stroke(m.get("capacity", 100)))
    if height <= 0 or S <= 0:
        return 1.0
    if height >= S:
        return 0.0
    a = math.degrees(math.acos(1 - 2 * height / S))
    if a <= RATED_ANGLE:
        return 1.0
    return math.sin(math.radians(RATED_ANGLE)) / math.sin(math.radians(min(a, 90.0)))


def pick(machines, kind, need_ton=0.0, length=0.0, height=0.0, depth=0.0):
    """조건에 맞는 가장 작은 기계 (없으면 가장 큰 것, 주의 표시용 False).
    프레스에 height (힘이 가장 큰 때 하사점 위 높이) 를 주면 톤수 곡선으로 깎은 힘, depth 를 주면
    행정 ≥ 2 × 깊이 (부품을 빼내는 관례) 도 본다."""
    cands = [m for m in machines if m["kind"] == kind]
    if not cands:
        return None, False

    def fits(m):
        if m["capacity"] * (press_factor(m, height) if kind == PRESS else 1.0) < need_ton:
            return False
        if kind == PRESS and depth and float(m.get("stroke") or default_stroke(m["capacity"])) < 2 * depth:
            return False
        return not length or not m.get("length") or m["length"] >= length
    ok = [m for m in cands if fits(m)]
    if ok:
        return min(ok, key=lambda m: (m["capacity"], m.get("length", 0))), True
    return max(cands, key=lambda m: (m["capacity"], m.get("length", 0))), False


# 6 kW 파이버 레이저 연강 절단 속도 어림 (m/분): 얇은 판은 질소·공기 고속, 5 mm 넘으면 산소 절단.
# 제조사 표 (IPG·machinemfg O2 표 6 mm 1.4~3.2, 10 mm 0.75~2.1, 20 mm 0.4~0.75) 와 현장 예
# (6 kW 3 mm 약 15 m/분) 의 가운데. 기계마다 다르므로 [1 mm 속도] 로 비례 조정.
LASER_6KW = [(0.5, 45.0), (1, 35.0), (2, 22.0), (3, 14.0), (4, 7.0), (5, 3.6), (6, 2.6), (8, 2.0),
             (10, 1.5), (12, 1.2), (16, 0.85), (20, 0.6), (25, 0.45)]


def laser_speed(m, t):
    """m/분. 6 kW 표를 두께로 (로그) 보간하고, 기계의 1 mm 속도 / 35 로 비례."""
    xs = [math.log(a) for a, _ in LASER_6KW]
    ys = [math.log(b) for _, b in LASER_6KW]
    v = math.exp(float(np.interp(math.log(max(t, 0.5)), xs, ys)))
    return v * m.get("speed_1mm", 35) / 35.0


def _setup_cost(m, lot):
    return m.get("setup_min", 0) * m["rate"] / 60 / max(lot, 1)


def _cal_sec(m, sec):
    """(실적 보정한 시간, 비고 글) — 기계 이름별 공정 시간 계수."""
    from . import calibration
    k, note = calibration.factor("cycle", m["name"] if m else None)
    return sec * k, (f" · {note}" if note else "")


def op_costs(item, settings: bc.BendSettings, method, ops, cut_len, pierce, costing, lot):
    """부품 하나의 공정별 힘·기계·시간·비용 목록."""
    mat = settings.mat
    t = item.thickness or 0.0
    tau = dc.shear_strength(mat)
    machines = costing["machines"]
    sf = costing.get("safety", SAFETY)
    r = item.result
    out = []
    if r is None or method == "기계 가공":
        m, ok = pick(machines, MACHINING)
        sec = item.weight * (m.get("sec_per_kg", 240) if m else 240)
        cost = (sec * m["rate"] / 3600 + _setup_cost(m, lot)) if m else 0.0
        out.append(OpCost("기계 가공", MACHINING, 0.0, m["name"] if m else "-", sec, cost,
                          "무게 비례 어림 — 확인"))
        return out
    bends = list(r.bends)
    v = settings.die_v if settings.die_v > 0 else bc.default_die_v(t)

    def bend_n(b):
        return dc.bend_force(mat, b.length, t, v, settings.process)

    if "레이저" in method:
        m, ok = pick(machines, LASER, t)
        if m:
            sp = laser_speed(m, t)
            sec = cut_len / 1000 / sp * 60 + pierce * (0.5 + 0.1 * t) + 20     # + 올리고 내리기 20 초
            sec, cal = _cal_sec(m, sec)
            out.append(OpCost("레이저 절단", LASER, 0.0, m["name"], sec,
                              sec * m["rate"] / 3600 + _setup_cost(m, lot),
                              f"{cut_len / 1000:.2f} m @ {sp:.1f} m/분, 피어싱 {pierce}" + ("" if ok else " ⚠ 두께 초과")
                              + cal))
        for b in bends:
            f = bend_n(b)
            m, ok = pick(machines, BRAKE, f / dc.TON * sf, b.length)
            sec, cal = _cal_sec(m, m.get("sec_per_op", 20) if m else 20)
            out.append(OpCost(f"절곡 B{b.number}", BRAKE, f, m["name"] if m else "-", sec,
                              (sec * m["rate"] / 3600 + _setup_cost(m, lot)) if m else 0.0,
                              f"길이 {b.length:.0f} · {f / dc.TON:.1f} tf" + ("" if ok else " ⚠ 용량 초과") + cal))
        return out

    # 금형: 공정별 힘
    rep = dc.review(r, settings, strip=False)
    blank_n = rep.loads[0].force_n
    pierce_n = rep.loads[1].force_n
    strip_n = 0.10 * (blank_n + pierce_n)
    n_pierce = max(sum("피어싱" in o or "PI" in o for o in ops), 1)
    bend_total = sum(bend_n(b) for b in bends)
    n_bend = max(sum(o.startswith("절곡") or "예비 굽힘" in o for o in ops), 1)
    forming = r.forming is not None
    draw_n = 0.0
    depth = h_peak = 0.0
    if forming:
        draw_n = rep.loads[0].length * t * mat.tensile_mpa * 0.7 * 1.3     # + 홀더 30 %
        try:
            from .formsim import press_direction
            fi = r.forming
            z, _ = press_direction(fi.V, fi.F)
            if z is not None:
                depth = float(np.ptp(fi.V @ z))
        except Exception:
            depth = 0.0
        # 드로잉력이 가장 큰 때: 펀치가 펀치 R + 다이 R (≈ 10 t) 만큼 들어간 뒤 → 하사점 위 깊이 − 10 t
        h_peak = max(0.5 * depth, depth - 10 * t) if depth > 3 * t else 0.0
    forces = []
    for o in ops:
        if o.startswith("DR"):
            f = draw_n
        elif "피어싱" in o or "PI" in o:
            f = pierce_n / n_pierce + (strip_n / 2 if "1" in o or o == "피어싱" else 0)
        elif "노칭" in o or "외곽" in o or "트림" in o or "TR" in o or "블랭킹" in o:
            f = blank_n + strip_n / 2
        elif o.startswith("절곡") or "굽힘" in o:
            f = bend_total / n_bend
        elif o.startswith("FL") or o.startswith("RST"):
            f = 0.3 * draw_n
        elif "분리" in o:
            f = 0.05 * blank_n
        else:
            f = 0.0
        forces.append(f)
    from . import calibration
    k_ton, _ = calibration.factor("tonnage", "드로잉" if draw_n else "전단·굽힘")     # 실적 보정 (하중 모니터)
    forces = [f * k_ton for f in forces]
    one_press = "순차" in method or "트랜스퍼" in method or "복합" in method
    def curve_note(m):
        if not h_peak or not m:
            return ""
        fac = press_factor(m, h_peak)
        S = float(m.get("stroke") or default_stroke(m["capacity"]))
        return f" · 깊이 {depth:.0f} mm: 하사점 위 {h_peak:.0f} mm 에서 쓸 수 있는 힘 {fac:.0%} (행정 {S:.0f})"

    if one_press:
        total = sum(forces)
        m, ok = pick(machines, PRESS, total / dc.TON * sf, height=h_peak if draw_n else 0.0,
                     depth=depth if draw_n else 0.0)
        spm = (m.get("spm") or 20) if m else 20
        if "트랜스퍼" in method:
            spm *= 0.6
        sec, cal = _cal_sec(m, 60 / spm)
        cost = (sec * m["rate"] / 3600 + _setup_cost(m, lot)) if m else 0.0
        for i, (o, f) in enumerate(zip(ops, forces)):
            out.append(OpCost(o, PRESS, f, m["name"] if m else "-", sec if i == 0 else 0.0,
                              cost if i == 0 else 0.0,
                              (f"한 프레스에서 전 공정 합 {total / dc.TON:.1f} tf × {sf:g}" + curve_note(m)
                               + ("" if ok else " ⚠ 용량 초과") + cal + (f" · 하중 실적 보정 ×{k_ton:.2f}" if k_ton != 1 else ""))
                              if i == 0 else "같은 프레스"))
    else:
        for o, f in zip(ops, forces):
            drawing = o.startswith("DR")
            m, ok = pick(machines, PRESS, f / dc.TON * sf, height=h_peak if drawing else 0.0,
                         depth=depth if drawing else 0.0)
            spm = (m.get("spm") or 20) if m else 20
            sec, cal = _cal_sec(m, 60 / spm * 1.5)            # 단발: 넣고 빼기 포함
            out.append(OpCost(o, PRESS, f, m["name"] if m else "-", sec,
                              (sec * m["rate"] / 3600 + _setup_cost(m, lot)) if m else 0.0,
                              (curve_note(m).lstrip(" ·") if drawing else "") + ("" if ok else " ⚠ 용량 초과") + cal))
    return out


# ---------------------------------------------------------------- 금형 견적

@dataclass
class DieQuote:
    part_no: int
    part_name: str
    die_type: str
    stations: int
    size: tuple              # (길이, 폭, 두께) mm
    lines: list = field(default_factory=list)      # (항목, 산식, 금액)
    sets: int = 1            # 금형 벌 수 (단발 탠덤은 공정마다 한 벌)
    ops: list = field(default_factory=list)        # 공정 이름
    plan: object = None      # 순차 금형이면 process.ProcessPlan (간략도의 스트립)
    outline: object = None   # 전개 외곽 (간략도의 블랭크)
    holes: list = field(default_factory=list)     # 전개 구멍들
    press_tonf: float = 0.0
    steel_kg: float = 0.0
    insert_kg: float = 0.0
    structure: str = "강판"   # "강판" (다이 세트·플레이트) / "주물" (FC300·FCD 몸체)
    cast_kg: float = 0.0
    reason: str = ""          # 주물로 한 까닭
    body_class: str = "강판 제작"   # 표준 다이 세트 / 강판 제작 / 주물
    basis: str = ""           # 판정 근거 (크기 기준 · 출처)

    @property
    def cost(self):
        return sum(x[2] for x in self.lines)


def die_quote(item, method, ops, costing, settings: bc.BendSettings, plan=None, press_tonf=0.0, annual=None):
    """금형 1 벌(순차·복합·트랜스퍼) 또는 공정별 단발 금형들의 합.
    plan: 순차 금형의 스트립 공정도 (있으면 금형 길이·폭을 실제 피치·스트립 폭으로).
    annual: 연간 수량 (판 두께·수명 보정 fp 에 씀; 없으면 1.0)."""
    d = costing["die"]
    r = item.result
    if r is None or "레이저" in method or method == "기계 가공":
        return None
    w, h = r.size
    t = r.thickness
    n = max(len([o for o in ops if "분리" not in o]), 1)
    forming = any(o.startswith("DR") or o.startswith("FL") or o.startswith("RST") for o in ops)
    k_form = d["drawing_factor"] if forming else 1.0
    mg = d["margin"]
    if "순차" in method and plan is not None:
        L = len(plan.stations) * plan.pitch + 2 * mg
        W = plan.strip_width + 2 * mg
        sets = 1
    elif "순차" in method:
        pitch = max(w, h) + 2 * t
        L = n * pitch + 2 * mg
        W = min(w, h) + 2 * mg + 40          # 캐리어 몫
        sets = 1
    elif "복합" in method:
        L, W, sets = w + 2 * mg, h + 2 * mg, 1
    elif "트랜스퍼" in method:
        L, W, sets = n * (max(w, h) + 2 * mg), min(w, h) + 2 * mg, 1
    else:   # 단발 (탠덤): 공정마다 한 벌
        L, W, sets = w + 2 * mg, h + 2 * mg, n
    T = d["plate_thickness"]
    steel_kg = L * W * T * 7.85e-6 * 0.55 * (sets if sets > 1 else 1)     # 빈 곳 빼고 55 %
    insert_kg = d["insert_kg_per_station"] * n * max(t / 2, 0.6)
    mode = int(d.get("structure", 0))
    per_set = steel_kg / max(sets, 1)
    # 금형 몸체 하나의 크기: 순차·복합은 금형 전체, 트랜스퍼·탠덤은 공정 하나
    one = max(L, W) if ("순차" in method or "복합" in method) else max(w, h) + 2 * mg
    body_class, reason, basis = die_structure(d, method, one, min(L, W) if ("순차" in method or "복합" in method)
                                              else min(w, h) + 2 * mg, per_set, t, forming)
    cast = body_class == "주물"
    if cast:
        n_form = sum(1 for o in ops if o.startswith(("DR", "FL", "RST")))
        lines, L, W, T, cast_kg, insert_kg = _cast_lines(d, r, n, sets, k_form, n_form, w, h, t)
        steel_kg = 0.0
    else:
        cast_kg = 0.0
        hours = None
        if int(d.get("hour_model", 1)):
            hours = _hour_model_lines(d, item, r, ops, method, n, sets, L, W, T, steel_kg, insert_kg, settings, annual)
        if hours is not None:
            lines = hours
        else:
            lines = [
            ("설계", f"{n} 공정 × {d['design_per_station']:,}", n * d["design_per_station"] * (1 if sets == 1 else 1.2)),
            ("다이 세트·플레이트", f"{L:.0f}×{W:.0f}×{T:.0f} mm{' × ' + str(sets) + ' 벌' if sets > 1 else ''} ≈ "
                               f"{steel_kg:,.0f} kg × {d['steel_kg']:,}", steel_kg * d["steel_kg"]),
            ("인서트 (SKD11)", f"{insert_kg:,.0f} kg × {d['insert_steel_kg']:,}", insert_kg * d["insert_steel_kg"]),
            ("열처리", f"{insert_kg:,.0f} kg × {d['heat_kg']:,}", insert_kg * d["heat_kg"]),
            ("가공 (와이어·MCT·연삭)", f"{n} 공정 × {d['machining_per_station']:,}" + (f" × {k_form:g}" if k_form != 1 else ""),
             n * d["machining_per_station"] * k_form),
            ("표준 부품", f"{sets} 벌 × {d['std_parts_base']:,} + {n} × {d['std_parts_per_station']:,}",
             sets * d["std_parts_base"] + n * d["std_parts_per_station"]),
            ("조립·트라이", f"{sets} × {d['assembly_base']:,} + {n} × {d['assembly_per_station']:,}"
                         + (f" × {k_form:g}" if k_form != 1 else ""),
             (sets * d["assembly_base"] + n * d["assembly_per_station"]) * k_form),
            ]
    sub = sum(x[2] for x in lines)
    oh = sub * d["overhead_pct"] / 100
    pf = (sub + oh) * d["profit_pct"] / 100
    lines += [(f"일반관리비 {d['overhead_pct']:g} %", "", oh), (f"이윤 {d['profit_pct']:g} %", "", pf)]
    from . import calibration
    key = calibration.die_key("주물" if cast else "강판", method)
    k_die, note = calibration.factor("die_cost", key)
    if k_die != 1.0:                                 # 실적 보정: 실제 금형비 / 견적 (따로 줄로 보임)
        tot = sum(x[2] for x in lines)
        lines.append((f"실적 보정 ×{k_die:.2f}", note, (k_die - 1) * tot))
    outline, holes = None, []
    try:
        from .nesting import NestPart
        np_ = NestPart.from_result("p", r)
        outline, holes = np_.outer, list(np_.holes)
    except ValueError:
        pass
    return DieQuote(item.no, item.name, method, n, (L, W, T), lines, sets, list(ops), plan, outline, holes,
                    press_tonf, steel_kg, insert_kg, "주물" if cast else "강판", cast_kg, reason, body_class, basis)


def _hour_model_lines(d, item, r, ops, method, n, sets, L, W, T, steel_kg, insert_kg, settings, annual):
    """강판 금형 내역 — 문헌 시간 모델 (dieestimate) × 임률. 못 세면 None (예전 방식으로)."""
    from . import dieestimate as de
    outline, holes = None, []
    try:
        from .nesting import NestPart
        np_ = NestPart.from_result("p", r)
        outline, holes = np_.outer, list(np_.holes)
    except Exception:  # noqa: BLE001
        pass
    depth = 0.0
    try:
        from OCP.Bnd import Bnd_Box
        from OCP.BRepBndLib import BRepBndLib
        if getattr(item, "solid", None) is not None:
            bb = Bnd_Box()
            BRepBndLib.Add_s(item.solid, bb, False)
            mn, mx = bb.CornerMin(), bb.CornerMax()
            depth = min(mx.X() - mn.X(), mx.Y() - mn.Y(), mx.Z() - mn.Z())      # 세워진 높이 (가장 짧은 변)
    except Exception:  # noqa: BLE001
        depth = 0.0
    try:
        dh = de.estimate(r, ops, method, outline, holes, uts_mpa=float(getattr(settings.mat, "tensile_mpa", 0) or de.UTS_LOW_CARBON),
                         volume=annual, progressive_factor=float(d.get("progressive_factor", 2.0)), depth_mm=depth)
    except Exception:  # noqa: BLE001
        return None
    if not dh.stations:
        return None
    rate, drate = d.get("making_rate", 45_000), d.get("design_rate", 50_000)
    lines = [("설계", f"{dh.design_hours:.0f} h ({dh.design_note}) × {drate:,}", dh.design_hours * drate),
             ("다이 세트·플레이트", f"{L:.0f}×{W:.0f}×{T:.0f} mm{' × ' + str(sets) + ' 벌' if sets > 1 else ''} ≈ "
                               f"{steel_kg:,.0f} kg × {d['steel_kg']:,}", steel_kg * d["steel_kg"]),
             ("인서트 (SKD11)", f"{insert_kg:,.0f} kg × {d['insert_steel_kg']:,}", insert_kg * d["insert_steel_kg"]),
             ("열처리", f"{insert_kg:,.0f} kg × {d['heat_kg']:,}", insert_kg * d["heat_kg"])]
    mult = dh.f_p * dh.method_factor
    tail = ((f" × fp {dh.f_p:.2f}" if dh.f_p != 1 else "") + (f" × {dh.method_factor:.2f}" if dh.method_factor != 1 else "")
            + f" × {rate:,}")
    for st_ in dh.stations:
        lines.append((f"제작 · {st_.op} ({st_.kind})", f"{st_.formula} = {st_.hours:.1f} h{tail}", st_.hours * mult * rate))
    note = dh.method_note + (f" · 플레이트 {dh.h_p:.0f} mm (연 {annual:,} 개) → fp {dh.f_p:.2f}" if annual else "")
    lines.append(("  (제작 시간 합)", f"{dh.station_hours:.0f} h × {mult:.2f} = {dh.station_hours * mult:,.0f} h — {note}", 0.0))
    lines.append(("표준 부품", f"{sets} 벌 × {d['std_parts_base']:,} + {n} × {d['std_parts_per_station']:,}",
                  sets * d["std_parts_base"] + n * d["std_parts_per_station"]))
    return lines


STRUCTURE_SOURCES = (
    "[1] Paquin, Die Design Fundamentals (Industrial Press) 17장: 표준 다이 세트 3×3 ~ 45×60 in, 주철 (semi-steel) 카탈로그 세트는 "
    "25×14 in 까지, 큰 강판 세트는 크기 제한 없음",
    "[2] Danly/Anchor Danly 카탈로그 (ANSI B5.25): 강판 표준 세트 24×16 in (610×406 mm) 까지, 그 위는 주문 강판 (최대 3,000×9,000 mm)",
    "[3] MatcorMatsu Die Standards (2026) · Adient Global Tooling Standards (2012) · RVI Tooling Standards: 순차 금형은 강판 (주물 금지), "
    "트랜스퍼 금형은 판 1.5 mm 이상 강판 · 1.5 mm 미만은 주물 허용; 3,000 mm · 15 t 넘으면 분할",
    "[4] Camaco Die Design & Build Standards Rev D (2023): 다이 슈 두께 금형 길이 1,500 mm 미만 75 mm · 이상 100 mm, 주물 슈는 G-2500 (GC250)",
    "[5] SME Die Design Handbook · Suchy Handbook of Die Design 2판 3장: 주철 슈는 강판의 1.15 배 두께, 큰 구멍이 있으면 강판; "
    "대형 비정형 금형은 보통 주철 + 화염 경화",
    "[6] MISUMI 프레스 금형 강좌 · 日刊工業 プレス技術 2025.4: 주철 FC250/300 은 다이 세트와 중·대형 성형·드로잉 금형, 강판 SS/SC 는 플레이트·다이 세트",
    "[7] 일본 주물 금형 홀더 실적 (友鉄工業 · 虹技): 최소 1,200×750 mm · 1.5 t, 보통 2 ~ 6 t, 최대 4,500 mm · 12 t",
    "[8] 中小企業総合事業団 プログレッシブプレス金型設計マニュアル (2001): 순차 금형 홀더는 SS41 (SS400) 압연강",
)


def die_structure(d, method, long_mm, short_mm, per_set_kg, t, forming):
    """금형 몸체 판정 → (등급, 주물 까닭, 근거 한 줄). 등급: "표준 다이 세트" · "강판 제작" · "주물".
    기준 (출처는 STRUCTURE_SOURCES):
      · 순차 (프로그레시브) 금형: 크기와 상관없이 강판 [3][8]
      · 몸체 긴 변 ≤ std_dieset_mm (600) 이고 짧은 변 ≤ 400: 시판 표준 다이 세트 [1][2]
      · 단발·트랜스퍼·복합: 긴 변 > cast_size_mm (1,500) 또는 1 벌 무게 > cast_kg_limit (2 t) 이면 주물 [3][4][7]
      · 트랜스퍼·탠덤 성형 금형이 판 t < cast_thin_mm (1.5) 이고 긴 변 > 1,000 이면 주물 (허용 · 리브 일체 주물이 쌈) [3][6]
    structure 단가가 1 (강판) · 2 (주물) 이면 그대로."""
    mode = int(d.get("structure", 0))
    std_mm = float(d.get("std_dieset_mm", 600))
    size_mm = float(d.get("cast_size_mm", 1500))
    kg_lim = float(d.get("cast_kg_limit", 2000))
    thin = float(d.get("cast_thin_mm", 1.5))
    prog = "순차" in (method or "")
    if mode == 2:
        return "주물", "직접 고름", "금형 몸체를 주물로 직접 고름"
    if mode == 1:
        cls = "표준 다이 세트" if (long_mm <= std_mm and short_mm <= std_mm * 2 / 3) else "강판 제작"
        return cls, "", f"금형 몸체를 강판으로 직접 고름 ({cls})"
    if prog:
        cls = "표준 다이 세트" if (long_mm <= std_mm and short_mm <= std_mm * 2 / 3) else "강판 제작"
        return cls, "", (f"순차 금형은 크기와 상관없이 강판 (OEM 금형 표준 · 일본 순차 금형 설계 매뉴얼 [3][8]) — 몸체 {long_mm:,.0f}×{short_mm:,.0f} mm"
                         + (f" ≤ {std_mm:,.0f}×{std_mm * 2 / 3:,.0f} 표준 세트 [1][2]" if cls == "표준 다이 세트" else ", 강판 제작"))
    if long_mm > size_mm:
        why = f"금형 몸체 긴 변 {long_mm:,.0f} mm > {size_mm:,.0f} mm"
        return "주물", why, why + " — 외판·구조재 단발/트랜스퍼 금형은 1,500 mm 부근부터 주물 몸체 (OEM 금형 표준 [3][4], 주물 홀더 실적 1.2 m · 1.5 t 부터 [7])"
    if per_set_kg > kg_lim:
        why = f"강판 다이 세트 1 벌 {per_set_kg:,.0f} kg > {kg_lim:,.0f} kg"
        return "주물", why, why + " — 그 무게의 강판보다 리브 일체 주물이 싸고 가벼움 [6][7]"
    if forming and t < thin and long_mm > 1000 and not ("복합" in (method or "")):
        why = f"판 두께 {t:g} mm < {thin:g} mm 성형 금형, 몸체 {long_mm:,.0f} mm > 1,000 mm"
        return "주물", why, why + " — 얇은 판 트랜스퍼·탠덤 성형 금형은 주물 허용 (MatcorMatsu [3], MISUMI 중·대형 성형 금형 주철 [6])"
    if long_mm <= std_mm and short_mm <= std_mm * 2 / 3:
        return "표준 다이 세트", "", f"몸체 {long_mm:,.0f}×{short_mm:,.0f} mm ≤ {std_mm:,.0f}×{std_mm * 2 / 3:,.0f} mm: 시판 표준 강판 다이 세트 (카탈로그 최대 24×16 in [1][2])"
    return "강판 제작", "", (f"몸체 {long_mm:,.0f}×{short_mm:,.0f} mm · {per_set_kg:,.0f} kg: 표준 세트보다 크고 주물 경계 ({size_mm:,.0f} mm · {kg_lim:,.0f} kg) "
                         "아래 — 강판 (SS400·S45C) 제작 다이 세트 [2][4][5]")


def cast_size(d, w, h):
    """주물 금형 1 벌의 (길이, 폭, 닫힌 높이) mm. 높이는 짧은 변의 0.45 배를 350~1100 mm 로 (자동차 라인 금형 관례)."""
    mg = max(d.get("cast_margin", 200), d["margin"])
    L, W = max(w, h) + 2 * mg, min(w, h) + 2 * mg
    H = min(max(0.45 * W, 350.0), 1100.0)
    return L, W, H


def _cast_lines(d, r, n, sets, k_form, n_form, w, h, t):
    """주물 금형: 공정마다 한 벌 (탠덤·트랜스퍼 라인 금형) — 윗형·아랫형 FC300, 드로우·성형 공정은
    펀치와 누르개(블랭크 홀더)를 FCD 로. 무게 = 외형 덩어리 × 7.2 t/m³ × 채움 비 (리브 구조)."""
    L, W, H = cast_size(d, w, h)
    fill = d.get("cast_fill", 0.35)
    body = L * W * H * 7.2e-6 * fill                    # 윗형 + 아랫형 (FC300)
    n_dies = max(n, sets)
    n_form = min(n_form, n_dies)                        # 드로우·플랜지·리스트라이크 공정
    fcd = body * 0.35 * n_form                          # 펀치 + 누르개 (FCD)
    fc = body * n_dies
    cast_kg = fc + fcd
    from . import metrics as mt
    try:
        edge = mt.compute(r, 7.85).cut_length / 1000    # 트림·피어스 칼날 길이 m
    except Exception:
        edge = 2 * (w + h) / 1000
    n_trim = max(1, n_dies - n_form)
    insert_kg = edge * d.get("edge_kg_m", 28) * n_trim
    face = w * h * 1e-6 * 1.3                           # 형면 m² (덧살 30 %)
    # 성형 금형은 펀치·다이·누르개 3 면을 형면대로, 트림·피어스 금형은 패드·받침 2 면을 반만큼
    n_faces = 3 * n_form + 1.0 * (n_dies - n_form)
    nc_h = d.get("nc_hours_m2", 40) * face * n_faces
    s_ = 1.5                                            # 대형 금형: 설계·표준 부품·조립 배수
    lines = [
        ("설계 (대형)", f"{n_dies} 벌 × {d['design_per_station']:,} × {s_:g}", n_dies * d["design_per_station"] * s_),
        ("주물 FC300 (윗형·아랫형)", f"{L:.0f}×{W:.0f}×{H:.0f} mm × 7.2 × 채움 {fill:g} ≈ {body:,.0f} kg × {n_dies} 벌 "
                                 f"= {fc:,.0f} kg × {d['cast_kg']:,}", fc * d["cast_kg"]),
    ]
    if fcd:
        lines.append(("주물 FCD (펀치·누르개)", f"{fcd:,.0f} kg × {d['cast_fcd_kg']:,} ({n_form} 공정)", fcd * d["cast_fcd_kg"]))
    lines += [
        ("발포 모형", f"{cast_kg:,.0f} kg × {d['pattern_kg']:,}", cast_kg * d["pattern_kg"]),
        ("칼날 인서트 (SKD11)", f"칼날 {edge:,.2f} m × {d.get('edge_kg_m', 28):g} kg/m × {n_trim} = {insert_kg:,.0f} kg × "
                             f"{d['insert_steel_kg']:,}", insert_kg * d["insert_steel_kg"]),
        ("열처리 (칼날·형면 화염 경화)", f"{insert_kg:,.0f} kg × {d['heat_kg']:,} + 형면 {face:.2f} m²", insert_kg * d["heat_kg"]
         + face * n_dies * 1_000_000),
        ("형면 NC 가공", f"{d.get('nc_hours_m2', 40):g} h/m² × {face:.2f} m² × {n_faces:g} 면 (성형 {n_form} 벌 × 3, "
                       f"트림·피어스 {n_dies - n_form} 벌 × 2 × ½) = {nc_h:,.0f} h × {d.get('nc_rate', 90000):,}",
         nc_h * d.get("nc_rate", 90000)),
        ("가공 (와이어·연삭·사상)", f"{n_dies} 벌 × {d['machining_per_station']:,}", n_dies * d["machining_per_station"]),
        ("표준 부품 (가이드·쿠션 핀·스토퍼)", f"{n_dies} 벌 × ({d['std_parts_base']:,} + {d['std_parts_per_station']:,}) × {s_:g}",
         n_dies * (d["std_parts_base"] + d["std_parts_per_station"]) * s_),
        ("조립·트라이", f"{n_dies} × ({d['assembly_base']:,} + {d['assembly_per_station']:,}) × {s_:g}"
                     + (f" × {k_form:g}" if k_form != 1 else ""),
         n_dies * (d["assembly_base"] + d["assembly_per_station"]) * s_ * k_form),
    ]
    return lines, L, W, H, cast_kg, insert_kg


DIE_NAMES = {
    "design_per_station": "설계 (원/공정)", "steel_kg": "다이 세트 강재 (원/kg)",
    "insert_kg_per_station": "인서트 무게 (kg/공정, t2 기준)", "insert_steel_kg": "SKD11 (원/kg)",
    "heat_kg": "열처리 (원/kg)", "machining_per_station": "가공 (원/공정)", "std_parts_base": "표준 부품 (원/벌)",
    "std_parts_per_station": "표준 부품 (원/공정)", "assembly_base": "조립·트라이 (원/벌)",
    "assembly_per_station": "조립·트라이 (원/공정)", "drawing_factor": "성형 공정 배수",
    "plate_thickness": "다이 세트 두께 (mm)", "margin": "둘레 여유 (mm)", "overhead_pct": "일반관리비 (%)",
    "profit_pct": "이윤 (%)",
    "hour_model": "강판 금형 산출 (1 문헌 시간 모델 · 0 공정당 고정액)", "making_rate": "금형 제작 임률 (원/시간)",
    "design_rate": "설계 임률 (원/시간)", "progressive_factor": "순차 금형 배수 (단발 합 ×, 1.5~3)",
    "structure": "금형 몸체", "cast_size_mm": "주물로: 금형 긴 변 넘으면 (mm)",
    "cast_kg_limit": "주물로: 강판 세트 무게 넘으면 (kg)", "std_dieset_mm": "표준 다이 세트: 긴 변 이하 (mm, 짧은 변 ⅔)",
    "cast_thin_mm": "트랜스퍼 성형 주물 허용: 판 두께 미만 (mm)", "cast_kg": "주물 FC300 (원/kg)",
    "cast_fcd_kg": "주물 FCD (원/kg)", "pattern_kg": "발포 모형 (원/kg)", "cast_fill": "주물 채움 비 (리브 구조)",
    "cast_margin": "주물 금형 둘레 여유 (mm)", "nc_hours_m2": "형면 NC 시간 (h/m²·면)",
    "nc_rate": "NC 임률 (원/시간)", "edge_kg_m": "칼날 인서트 (kg/m)",
}
STRUCTURES = ["자동 (크기·무게로)", "강판 다이 세트", "주물 (FC300·FCD)"]

MACHINE_COLS = [("name", "기계 이름"), ("kind", "종류"), ("capacity", "용량 (톤 / 레이저 최대 t)"),
                ("stroke", "행정 mm (프레스)"),
                ("length", "길이 mm (절곡기)"), ("rate", "임률 원/시간"), ("spm", "SPM (프레스)"),
                ("setup_min", "준비 분"), ("sec_per_op", "1 회 초 (절곡기)"), ("speed_1mm", "1 mm 속도 m/분 (레이저)"),
                ("sec_per_kg", "초/kg (가공기)")]
