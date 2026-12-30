"""원가계산서 — 완성차 (현대·기아) 외주원가 계산 기준의 구조 [1][2][3] 와 국가계약 예정가격 작성기준 [4] 두 방식.

  재료비      = 투입 중량 × 재료 단가 − 스크랩 회수               투입 중량 = (NET + 스크랩) × (1 + LOSS율)
                스크랩 회수 = (투입 ÷ (1 + LOSS율) − NET) × 회수율 × 스크랩 단가   (완성차 기준 회수율 100 % [3])
  재료관리비  = 재료비 × 재료관리비율                              (완성차 구조 [1][2], 예 1 % [2])
  노무비      = 임률 ÷ 3600 × 인원 × C/T × (1 + ET율)             ET율 (비가동) 11 % [3] · 임률 = 직접 + 간접 노무 임률
  경비        = 직접 설비 경비 × (1 + 간접경비율) × C/T × (1 + ET율)   (기계 임률의 기계 몫 = 상각·이자·공간·전력·보수)
  가공비      = 노무비 + 경비
  불량비      = 가공비 × 불량률                                    (재료 회수 가능한 프레스 부품 [1]; 예정가격 방식은 (재료비+가공비) × 불량률)
  일반관리비  = 가공비 × 일반관리비율                               (완성차: 가공비 기준, 업종별 12 ~ 35 % [1])
                예정가격 방식: 제조원가 × 일반관리비율 (조립금속 7 % 상한 [4])
  이윤        = (가공비 + 일반관리비) × 이윤율                       (완성차: 재료비 제외 [1]; 예정가격: (노무비+경비+관리비) × 25 % 상한 [4])
  총원가      = 재료비 + 재료관리비 + 가공비 + 불량비 + 일반관리비 + 이윤
  납품 단가   = 총원가 + 금형 상각비 + 운반비 + 포장(Pallet)비
  금형 상각   = 금형비 ÷ min(금형 수명 타수, 총 생산 수량)  — 완성차 기준: 연 5 만 개 이상 상각 (단가 포함), 미만 일시불 [1];
                신차 금형 5 년 상각 [3]
  원재료 연동 = 조정 단가 = 직전 단가 + (비교 시점 기준 가격 − 기준 시점 기준 가격) × 원재료 중량 × 반영 비율
                (납품대금 연동제, 중소벤처기업부 표준 연동계약서 가이드북 2023.9 [5]) — 철강 시세 민감도 표가 이 식

[1] 완성차 외주원가 계산 기준 (전직 완성차 원가 교육 자료, korea-autonews.com 「자동차의 원가관리 방법 · 재료비 · 노무비 · 경비 · 일반관리비」)
[2] 한국경영혁신연구회 「COST TABLE 작성 기법」 · 구매 담당자용 코스트 테이블 원가계산 (forzacoree 2020)
[3] 1 차 협력사 「외주원가관리지침 (표준, 자동차산업)」: 스크랩 회수율 100 %, ET율 11 %, 협력사 임률 = 고객사 임률의 80 %, 금형 상각 신차 5 년
[4] 기획재정부 계약예규 「예정가격 작성기준」 제785호 (2025.5.1): 별표 3 일반관리비율 조립금속 7 %, 이윤 25 % 상한
[5] 중소벤처기업부 「표준 연동계약서 가이드북」 (2023.9), 상생협력법 · 하도급법 납품대금 연동제 (2023.10.4 시행)
[6] 중소기업중앙회 「2025 년 하반기 중소제조업 직종별 임금조사」 (2025.8 조사, 2026.1 적용): 판금원 102,749 · 절곡원 116,368 · 용접원 120,717 ·
    레이저광선원 127,884 · 금형원 122,187 · 부품조립원 105,323 원/일 (8 h, 기본급 + 통상 수당)
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import production as prod

BASIS = ["현대·기아 외주원가 (관리비·이윤 가공비 기준)", "예정가격 (국가계약, 제조원가 기준)"]

# 중소기업중앙회 직종별 노임 (원/일, 8 h) [6] — 임률 어림: 일급 ÷ 8 × (1 + 법정 복리·상여·퇴직 부가율) × (1 + 간접노무비율)
KBIZ_WAGE_2025H2 = {"판금원": 102_749, "제관원": 119_354, "용접원": 120_717, "금형원": 122_187, "절곡원": 116_368,
                    "절단원": 110_951, "레이저광선원": 127_884, "머시닝센터조작원": 115_470, "부품조립원": 105_323,
                    "제품검사원": 105_278, "포장원": 100_635, "작업반장": 139_712}


def labor_rate_from_wage(daily, extra_pct=35.0, indirect_pct=15.0):
    """일급 (원/일) → 견적 노무 임률 (원/h): ÷ 8 × (1 + 부가율) × (1 + 간접노무비율)."""
    return daily / 8.0 * (1 + extra_pct / 100) * (1 + indirect_pct / 100)


DEFAULTS = {
    "basis": 0,               # 0 현대·기아 외주원가 구조, 1 예정가격 (국가계약) 구조
    "labor_rate": 30_000,     # 노무 임률 원/시간 (직접 + 간접 노무, 복리·상여·퇴직 포함) — [6] 판금원 102,749/일 → 약 20,000 원/h
    "indirect_labor_pct": 0.0,  # 간접노무비율 (%) — 임률에 이미 넣었으면 0
    "et_pct": 11.0,           # ET율 (비가동 시간 비율, %) [3]
    "indirect_exp_pct": 0.0,  # 간접경비율 (%) — 완성차 예: 400 t 이상 프레스 40 · 미만 60 (기계 임률에 공간·보수가 이미 있으면 0)
    "loss_pct": 1.0,          # 재료 LOSS율 (%) — 코일 끝·셋업 손실
    "scrap_recovery_pct": 100.0,  # 스크랩 회수율 (%) [3]
    "mat_mgmt_pct": 1.0,      # 재료관리비율 (%) [2]
    "overhead_pct": 20.0,     # 일반관리비율 (%) — 완성차 방식은 가공비 기준 (업종별 12 ~ 35 % [1], 교육 예 20 % [2]); 예정가격 방식은 제조원가 기준 7 % [4]
    "profit_pct": 15.0,       # 이윤율 (%) — 완성차 방식 (가공비 + 관리비) 기준 (교육 예 15 % [2]); 예정가격 25 % 상한 [4]
    "packing": 50,            # 포장 · Pallet 비 원/개
    "freight_kg": 80,         # 운반비 원/kg
    "include_die": 2,         # 금형 상각: 0 따로 (일시불) · 1 단가에 포함 · 2 완성차 기준 (연 5 만 개 이상 포함, 미만 일시불) [1]
    "die_min_annual": 50_000,  # 금형 상각 기준 연간 수량 [1]
    "die_years": 5,           # 금형 상각 연수 (신차 금형 5 년 [3])
    "die_life": 0,            # 금형 수명 (타수, 0 이면 연수만) — 상각 = 금형비 ÷ min(수명, 총 생산 수량)
    "cr_pct": 3.0,            # 연차별 단가 인하 %
    "years": 4,               # 연차표 연수
    "qty_list": "10000,50000,100000,300000",
}

NAMES = {
    "basis": "원가 구조 (0 현대·기아 외주원가 · 1 예정가격)", "labor_rate": "노무 임률 (원/시간, 직접+간접)",
    "indirect_labor_pct": "간접노무비율 (%)", "et_pct": "ET율 비가동 (%)", "indirect_exp_pct": "간접경비율 (%)",
    "loss_pct": "재료 LOSS율 (%)", "scrap_recovery_pct": "스크랩 회수율 (%)", "mat_mgmt_pct": "재료관리비율 (%)",
    "overhead_pct": "일반관리비율 (%)", "profit_pct": "이윤율 (%)",
    "packing": "포장 · Pallet 비 (원/개)", "freight_kg": "운반비 (원/kg)",
    "include_die": "금형 상각 (0 일시불 · 1 포함 · 2 연 5만 개 이상 포함)", "die_min_annual": "금형 상각 기준 연간 수량",
    "die_years": "금형 상각 연수", "die_life": "금형 수명 (타수, 0 = 연수만)",
    "cr_pct": "연차 단가 인하 (%)", "years": "연차표 연수",
    "qty_list": "수량별 단가표 (개/년, 쉼표)",
}


def params(rates):
    p = dict(DEFAULTS)
    saved = dict(rates.get("costsheet") or {})
    if "basis" not in saved and "profit_base" in saved:          # 예전 설정: 이윤 기준 → 구조
        saved["basis"] = int(saved.pop("profit_base"))
    p.update(saved)
    return p


@dataclass
class PartSheet:
    no: int
    name: str
    qty: int
    spec: str
    raw: float = 0.0          # 원재료비 (투입 중량 × 단가)
    scrap: float = 0.0        # 스크랩 회수 (−)
    material: float = 0.0     # 재료비 계
    mat_mgmt: float = 0.0     # 재료관리비
    labor: float = 0.0        # 노무비 (ET · 간접 노무 포함)
    expense: float = 0.0      # 경비 (ET · 간접 경비 포함)
    process: float = 0.0      # 가공비 계
    defect: float = 0.0       # 불량비
    overhead: float = 0.0
    profit: float = 0.0
    logistics: float = 0.0
    die: float = 0.0          # 금형 상각
    weight: float = 0.0
    net_kg: float = 0.0
    input_kg: float = 0.0
    formula: dict = field(default_factory=dict)   # 항목별 산식 글

    @property
    def manufacturing(self):
        return self.material + self.mat_mgmt + self.process + self.defect

    @property
    def total_cost(self):
        return self.manufacturing + self.overhead + self.profit

    @property
    def price(self):
        return self.total_cost + self.logistics + self.die


@dataclass
class CostSheet:
    title: str
    annual: int
    parts: list
    subs: float               # 부재료 (세트당)
    extra: float              # 조립·용접·도장 (세트당)
    p: dict
    rates: dict
    sub_overhead: float = 0.0
    sub_profit: float = 0.0
    notes: list = field(default_factory=list)

    @property
    def set_price(self):
        return math.ceil((sum(ps.price * ps.qty for ps in self.parts) + self.subs + self.extra
                          + self.sub_overhead + self.sub_profit) / 10) * 10

    def total(self, key):
        return sum(getattr(ps, key) * ps.qty for ps in self.parts)


def compute(q, mat_factor=1.0) -> CostSheet:
    """견적(quote.Quote) → 원가계산서. mat_factor: 원재료 단가 배수 (철강 시세 민감도 · 연동)."""
    rates = q.rates
    p = params(rates)
    pp = prod.params(rates)
    oem = int(p.get("basis", 0)) == 0
    oh, pf = float(p["overhead_pct"]) / 100, float(p["profit_pct"]) / 100
    defect = pp["defect_pct"] / 100
    et = 1 + float(p["et_pct"]) / 100
    loss = float(p["loss_pct"]) / 100
    recov = float(p["scrap_recovery_pct"]) / 100
    k_il, k_ie = 1 + float(p["indirect_labor_pct"]) / 100, 1 + float(p["indirect_exp_pct"]) / 100
    mat_price = rates["material"]
    scrap_price = float(rates.get("scrap_kg", 0))
    rows = []
    for pc in q.parts:
        code = pc.spec.split()[0] if pc.spec else ""
        price = float(mat_price.get(code, 0)) * mat_factor
        ps = PartSheet(pc.no, pc.name, pc.qty, pc.spec, weight=pc.weight)
        net = float(pc.weight or 0.0)
        gross = float(pc.gross_kg or net)
        if pc.material_override is None and price:
            # 투입 중량 = (NET + 스크랩) × (1 + LOSS율); 스크랩 = 투입 ÷ (1 + LOSS) − NET
            inp = gross * (1 + loss)
            ps.raw = inp * price
            scrap_kg = max(inp / (1 + loss) - net, 0.0)
            ps.scrap = -scrap_kg * recov * scrap_price
            ps.material = ps.raw + ps.scrap
            ps.net_kg, ps.input_kg = net, inp
            ps.formula["raw"] = f"투입 {inp:.3f} kg (NET {net:.3f} + 스크랩 {scrap_kg:.3f}) × (1 + LOSS {loss:.0%}) × {price:,.0f} 원/kg"
            ps.formula["scrap"] = f"스크랩 {scrap_kg:.3f} kg × 회수율 {recov:.0%} × {scrap_price:,.0f} 원/kg"
        else:                                              # 직접 넣은 재료비 · 기계 가공 부품
            ps.material = ps.raw = pc.material * (mat_factor if pc.material_override is None else 1.0)
            ps.net_kg, ps.input_kg = net, gross
        ps.mat_mgmt = ps.material * float(p["mat_mgmt_pct"]) / 100 if oem else 0.0
        # 가공비: 견적의 공정비 (기계 임률 = 기계 몫 + 사람 몫) 를 노무 · 경비로 나눈 뒤 ET · 간접 비율
        crew_s = 0.0
        for o in pc.opc:
            crew_s += o.seconds * prod._crew(pp, o.kind, pc.method, pc.n_ops)
        labor0 = min(crew_s / 3600 * float(p["labor_rate"]), pc.process_cost)
        exp0 = pc.process_cost - labor0
        ps.labor = labor0 * et * k_il
        ps.expense = exp0 * et * k_ie
        ps.process = ps.labor + ps.expense
        ps.formula["labor"] = (f"{crew_s:.1f} 초 × 인원 ÷ 3600 × {float(p['labor_rate']):,.0f} 원/h × ET (1 + {float(p['et_pct']):g} %)"
                               + (f" × 간접 노무 (1 + {float(p['indirect_labor_pct']):g} %)" if k_il != 1 else ""))
        ps.formula["expense"] = (f"기계 몫 {exp0:,.0f} × ET (1 + {float(p['et_pct']):g} %)"
                                 + (f" × 간접 경비 (1 + {float(p['indirect_exp_pct']):g} %)" if k_ie != 1 else ""))
        ps.defect = (ps.process if oem else ps.material + ps.process) * defect
        if oem:
            ps.overhead = ps.process * oh
            ps.profit = (ps.process + ps.overhead) * pf
        else:
            ps.overhead = ps.manufacturing * oh
            ps.profit = (ps.process + ps.overhead) * pf          # 노무비 + 경비 + 일반관리비 [4]
        ps.logistics = float(p["packing"]) + pc.weight * float(p["freight_kg"])
        ps.die = _die_amortized(p, pc.die_cost, q.annual * pc.qty)
        rows.append(ps)
    cs = CostSheet(q.title, q.annual, rows, q.sub_total, q.extra, p, rates)
    if oem:
        cs.sub_overhead = q.extra * oh                            # 외주 부재료에는 관리비 · 이윤을 얹지 않음 (외주재료관리비는 재료관리비율로)
        cs.sub_profit = (q.extra + cs.sub_overhead) * pf
        cs.sub_overhead += q.sub_total * float(p["mat_mgmt_pct"]) / 100
    else:
        cs.sub_overhead = (q.sub_total + q.extra) * oh
        cs.sub_profit = (q.extra + cs.sub_overhead) * pf
    mode = int(p["include_die"])
    if q.die_total:
        amort = any(ps.die for ps in rows)
        if not amort:
            cs.notes.append(f"금형비 {q.die_total:,.0f} 원은 단가에 넣지 않고 따로 청구 (일시불)"
                            + (f" — 연 {q.annual:,} 세트 < {int(p['die_min_annual']):,} 개 (완성차 기준 [1])" if mode == 2 else ""))
        else:
            life = int(p.get("die_life", 0) or 0)
            cs.notes.append(f"금형비 {q.die_total:,.0f} 원을 {p['die_years']:g} 년 × 연 {q.annual:,} 세트"
                            + (f" (금형 수명 {life:,} 타가 더 적으면 수명)" if life else "") + " 로 나눠 단가에 넣음"
                            + (" — 완성차 기준: 연 5 만 개 이상 상각 [1]" if mode == 2 else ""))
    cs.notes.append("구조: " + BASIS[0 if oem else 1] + f" · 일반관리비 {p['overhead_pct']:g} % · 이윤 {p['profit_pct']:g} % · "
                    f"ET율 {p['et_pct']:g} % · 스크랩 회수율 {p['scrap_recovery_pct']:g} % · LOSS {p['loss_pct']:g} % · "
                    f"불량률 {pp['defect_pct']:g} %")
    tot_kg = sum(ps.input_kg * ps.qty for ps in rows)
    if tot_kg:
        cs.notes.append(f"원재료 연동 (납품대금 연동제 [5]): 조정 단가 = 직전 단가 + (비교 시점 − 기준 시점 원재료 단가, 원/kg) × "
                        f"세트당 투입 {tot_kg:.3f} kg × 반영 비율 — 아래 철강 시세 민감도 표")
    return cs


def _die_amortized(p, die_cost, annual_pcs):
    """금형 상각 (원/개): 0 이면 단가에 넣지 않음."""
    if not die_cost:
        return 0.0
    mode = int(p["include_die"])
    if mode == 0 or (mode == 2 and annual_pcs < float(p.get("die_min_annual", 50_000))):
        return 0.0
    total = max(annual_pcs * max(float(p["die_years"]), 0.1), 1.0)
    life = float(p.get("die_life", 0) or 0)
    if life > 0:
        total = min(total, life)
    return die_cost / total


ROWS = [("원재료비 (투입 중량 × 단가)", "raw"), ("스크랩 회수", "scrap"), ("재료비 계", "material"), ("재료관리비", "mat_mgmt"),
        ("노무비", "labor"), ("경비 (설비 상각·전력·보수)", "expense"), ("가공비 계", "process"), ("불량비", "defect"),
        ("제조원가", "manufacturing"), ("일반관리비", "overhead"), ("이윤", "profit"), ("총원가", "total_cost"),
        ("포장 · 운반비", "logistics"), ("금형 상각비", "die"), ("납품 단가 (개당)", "price")]


SOURCES = [
    "[1] 완성차 외주원가 계산 기준 (korea-autonews.com 원가관리 연재): 총원가 = 재료비 + 재료관리비 + 가공비 + 일반관리비 + 이윤, "
    "부품 단가 = 총원가 + 금형 상각 + 운반비 + Pallet 비 + 불량비; 관리비 · 이윤은 가공비 기준; 연 5 만 개 이상 금형 상각",
    "[2] 한국경영혁신연구회 「COST TABLE 작성 기법」: 투입 재료비 · 스크랩 회수 · 설비 시간당 경비 (상각 · 건물 · 전력 · 수선) 산식, 교육 예 관리비 20 % · 이윤 15 % · 재료관리비 1 %",
    "[3] 1 차 협력사 「외주원가관리지침 (표준, 자동차산업)」: 스크랩 회수율 100 %, ET율 11 %, 협력사 임률 = 고객사 임률의 80 %, 신차 금형 5 년 상각",
    "[4] 기획재정부 계약예규 「예정가격 작성기준」 (2025.5.1): 일반관리비 조립금속 7 % 상한 (제조원가 기준), 이윤 (노무비 + 경비 + 관리비) × 25 % 상한",
    "[5] 중소벤처기업부 「표준 연동계약서 가이드북」 (2023.9): 조정 단가 = 직전 단가 + (비교 − 기준 원재료 가격) × 중량 × 반영 비율",
    "[6] 중소기업중앙회 「2025 하반기 중소제조업 직종별 임금조사」: 판금원 102,749 · 절곡원 116,368 · 용접원 120,717 · 레이저광선원 127,884 원/일",
]


def sheet_rows(cs):
    """세로 = 원가 항목, 가로 = 부품 (개당) + 세트 합계."""
    out = []
    for label, key in ROWS:
        row = [label] + [float(getattr(ps, key)) for ps in cs.parts] + [float(cs.total(key))]
        out.append(row)
    out.append(["부재료 (세트당)"] + [""] * len(cs.parts) + [float(cs.subs)])
    out.append(["조립·용접·도장 (세트당)"] + [""] * len(cs.parts) + [float(cs.extra)])
    out.append(["부재료·조립 관리비·이윤"] + [""] * len(cs.parts) + [float(cs.sub_overhead + cs.sub_profit)])
    out.append(["세트 판매 단가"] + [""] * len(cs.parts) + [float(cs.set_price)])
    return out


def sheet_head(cs):
    return ["항목"] + [f"{ps.no}. {ps.name} (×{ps.qty})" for ps in cs.parts] + ["세트 합계"]


def qty_table(builder, cs_p, base_q):
    """수량별 단가: builder(annual) → Quote (공정·금형 형식이 수량에 따라 바뀜)."""
    out = []
    for a in [int(float(x)) for x in str(cs_p["qty_list"]).replace(" ", "").split(",") if x]:
        try:
            q = builder(a)
        except Exception:
            continue
        c = compute(q)
        methods = ", ".join(sorted({pc.method.split(" (")[0] for pc in q.parts}))
        out.append([a, float(c.set_price), float(q.die_total), float(c.set_price * a), methods])
    return out


QTY_HEAD = ["연간 수량", "세트 단가", "금형비", "연 매출", "공정 방식"]


def year_table(cs):
    p = cs.p
    out = []
    for y in range(1, int(p["years"]) + 1):
        price = cs.set_price * (1 - p["cr_pct"] / 100) ** (y - 1)
        cum = 1 - (1 - p["cr_pct"] / 100) ** (y - 1)
        out.append([f"{y} 년차", float(price), float(price * cs.annual), f"−{cum:.1%} (처음 단가 대비)"
                    if y > 1 else "기준"])
    return out


YEAR_HEAD = ["연차", "세트 단가", "연 매출", "인하"]


def sensitivity(q):
    base = compute(q).set_price
    out = []
    for f in (0.8, 0.9, 1.0, 1.1, 1.2):
        v = compute(q, f).set_price
        out.append([f"{(f - 1) * 100:+.0f} %", float(v), float(v - base), (v - base) / base if base else 0.0])
    return out


SENS_HEAD = ["철강 (원재료) 단가", "세트 단가", "차이", "차이 %"]


# ---------------------------------------------------------------- 저장

def add_sheets(wb, cs, q, qty=None, title="", first=False):
    from openpyxl.styles import Font, PatternFill
    hf, hfill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F4E8C")
    bold = Font(bold=True)

    def table(ws, r0, head, rows, pct=(), bold_rows=()):
        for j, h in enumerate(head, 1):
            c = ws.cell(r0, j, h)
            c.font, c.fill = hf, hfill
            ws.column_dimensions[c.column_letter].width = max(ws.column_dimensions[c.column_letter].width or 0,
                                                              14, min(len(str(h)) * 2 + 2, 40))
        for i, row in enumerate(rows, r0 + 1):
            for j, v in enumerate(row, 1):
                c = ws.cell(i, j, v)
                if isinstance(v, float):
                    c.number_format = "0.0%" if j - 1 in pct else "#,##0"
                if row[0] in bold_rows:
                    c.font = bold
        return r0 + len(rows) + 2

    ws = wb.active if first else wb.create_sheet("원가계산서")
    ws.title = "원가계산서"
    ws["A1"] = f"원가계산서 — {title or cs.title}  (연 {cs.annual:,} 세트, 단위 원)"
    ws["A1"].font = Font(bold=True, size=13)
    r = table(ws, 3, sheet_head(cs), sheet_rows(cs),
              bold_rows=("재료비 계", "가공비 계", "제조원가", "총원가", "납품 단가 (개당)", "세트 판매 단가"))
    for n in cs.notes:
        ws.cell(r, 1, n)
        r += 1
    r += 1
    ws.cell(r, 1, "산식 (부품별)").font = bold
    r += 1
    for ps in cs.parts:
        for key, label in (("raw", "원재료비"), ("scrap", "스크랩 회수"), ("labor", "노무비"), ("expense", "경비")):
            if ps.formula.get(key):
                ws.cell(r, 1, f"{ps.no}. {ps.name} — {label}")
                ws.cell(r, 2, ps.formula[key])
                r += 1
    r += 1
    for line in SOURCES:
        ws.cell(r, 1, line)
        r += 1
    ws2 = wb.create_sheet("수량·연차·시세")
    r2 = 1
    if qty:
        ws2.cell(r2, 1, "수량별 단가표").font = bold
        r2 = table(ws2, r2 + 1, QTY_HEAD, qty)
    ws2.cell(r2, 1, f"연차별 단가 (연 {cs.p['cr_pct']:g} % 인하)").font = bold
    r2 = table(ws2, r2 + 1, YEAR_HEAD, year_table(cs))
    ws2.cell(r2, 1, "철강 시세 민감도").font = bold
    table(ws2, r2 + 1, SENS_HEAD, sensitivity(q), pct=(3,))
    ws3 = wb.create_sheet("원가 조건")
    for k, v in cs.p.items():
        ws3.append([NAMES.get(k, k), v])
    ws3.column_dimensions["A"].width = 40
    return []


def save_xlsx(cs, q, path, qty=None, title=""):
    from openpyxl import Workbook

    from .company import stamp_workbook
    wb = Workbook()
    add_sheets(wb, cs, q, qty, title, first=True)
    stamp_workbook(wb)
    wb.save(path)


def save_pdf(cs, q, path, qty=None, title=""):
    from PySide6.QtCore import QMarginsF, QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen

    from . import process as pr
    from .report import _brand, _font, ensure_gui, version_text
    ensure_gui()
    pdf = QPdfWriter(path)
    pdf.setResolution(300)
    pdf.setPageLayout(QPageLayout(QPageSize(QPageSize.A3), QPageLayout.Landscape, QMarginsF(0, 0, 0, 0)))
    pdf.setTitle(f"원가계산서 - {title or cs.title}")
    pdf.setCreator(f"한일 판금 전개 {version_text()}")
    k = 300 / 25.4
    W, H, m = 420.0, 297.0, 12.0

    def R(x, y, w, h):
        return QRectF(x * k, y * k, w * k, h * k)

    p = QPainter(pdf)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QColor(20, 20, 20))
    p.setFont(_font(16, True))
    p.drawText(R(m, m, W - 2 * m, 9), Qt.AlignLeft | Qt.AlignVCenter,
               f"원가계산서 — {title or cs.title}  (연 {cs.annual:,} 세트, 단위 원)")
    p.setFont(_font(8))
    _brand(p, R(m, m + 1.5, W - 2 * m, 6))
    p.setPen(QPen(QColor(20, 20, 20), 0.4 * k))
    p.drawLine(QPointF(m * k, (m + 10) * k), QPointF((W - m) * k, (m + 10) * k))
    y = m + 15
    head = sheet_head(cs)
    n_parts = min(len(head) - 2, 8)                   # 부품이 많으면 앞 8 개 + 합계
    idx = list(range(1, 1 + n_parts)) + [len(head) - 1]
    shown = [head[0]] + [head[i] for i in idx]
    cw = (W - 2 * m - 58) / max(len(shown) - 1, 1)
    rows = []
    for r in sheet_rows(cs):
        rows.append([r[0]] + [(f"{r[i]:,.0f}" if isinstance(r[i], float) else str(r[i])) for i in idx])
    y = pr._table(p, R, k, m, y, [(shown[0], 58)] + [(h_[:18], cw) for h_ in shown[1:]], rows, 8, maxy=H - 80)
    p.setFont(_font(9))
    p.setPen(QColor(30, 30, 30))
    for n in cs.notes:
        p.drawText(R(m, y, W - 2 * m, 5), Qt.AlignLeft | Qt.AlignVCenter, n)
        y += 5
    y += 3
    x = m
    if qty:
        pr._table(p, R, k, x, y, [(h_, w_) for h_, w_ in zip(QTY_HEAD, (24, 26, 28, 32, 50))],
                  [[f"{a:,}", f"{b:,.0f}", f"{c:,.0f}", f"{d:,.0f}", e] for a, b, c, d, e in qty], 8, maxy=H - m - 3)
        x += 166
    pr._table(p, R, k, x, y, [(h_, w_) for h_, w_ in zip(YEAR_HEAD, (20, 26, 32, 28))],
              [[a, f"{b:,.0f}", f"{c:,.0f}", d] for a, b, c, d in year_table(cs)], 8, maxy=H - m - 3)
    x += 112
    pr._table(p, R, k, x, y, [(h_, w_) for h_, w_ in zip(SENS_HEAD, (34, 24, 22, 18))],
              [[a, f"{b:,.0f}", f"{c:+,.0f}", f"{d:+.1%}"] for a, b, c, d in sensitivity(q)], 8, maxy=H - m - 3)
    p.end()
