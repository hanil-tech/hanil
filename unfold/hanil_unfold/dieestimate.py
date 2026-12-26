"""프레스 금형 제작 시간 (시간 단위) 어림 — 문헌 모델.

전개 형상 (외곽 둘레 · 크기 · 구멍 · 절곡선) 에서 공정 (스테이션) 마다 금형 제작 시간을 셈한다. 식과 계수는
  [1] Boothroyd · Dewhurst · Knight, Product Design for Manufacture and Assembly, 3판 (CRC, 2011), 9장 "Design for Sheet
      Metalworking" 9.2.2 ~ 9.2.7 — 전단 금형 Mpo = fd (28 + 1.03 Xp), 피어싱 23 + 0.03 LW + 0.6 Pp + 3 Np,
      굽힘 (18 + 0.023 LW) + 0.68 Lb + 5.8 Nb, 드로우 ×1.3, 순차 금형 = 단발 금형 합 × 2 (1.5 ~ 3), 판 두께 식 hp · fp.
  [2] Zenger, Methodology for Early Material/Process Cost Estimating for Product Design, URI 박사논문 (1989) — [1] 의 바탕 자료.
      캠 (90° 넘는 굽힘) 마다 +15 %, 조립·트라이 시간이 제작 포인트에 들어 있음.
  [3] Suchy, Handbook of Die Design 2판 (McGraw-Hill, 2006) 15장 — 설계 시간: 간단한 3~6 공정 금형 25~38 h, 복잡한 금형 40~58 h.
  [4] Jonsson · Stolt · Elgh (2020) 스웨덴 금형 6 사: 설계 16 % · 재료 30 % · 제작 57 % (검산 기준).
1 포인트 = CNC 와이어 컷 기준 금형 제작 1 시간 (다이 블록 · 펀치 · 리테이너 · 스트리퍼 가공 + 조립 + 트라이).
단위: 식은 cm (둘레 · 변), 두께 mm. 결과 시간에 임률 (원/시간) 을 곱해 원으로 — costing.die_quote.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

UTS_LOW_CARBON = 330.0        # 풀림 저탄소강 인장강도 MPa (U_lc, [1] 식 9.5 의 기준)
PROGRESSIVE_FACTOR = 2.0      # 순차 금형 = 단발 금형 합 × 2 ([1] 식 9.19; 아주 간단 1.5 ~ 아주 복잡 3)
F_LW_MAX = 11.0               # 평면 크기 보정 상한 ([1] 그림 9.9 범위)


@dataclass
class StationHours:
    op: str                   # 공정 이름 (procplan Step.op)
    kind: str                 # 전단 / 피어싱 / 굽힘 / 드로우 / 성형 / 캠 피어싱
    hours: float              # 제작 시간 (조립·트라이 포함)
    formula: str              # 산식 (보고용)


@dataclass
class DieHours:
    stations: list = field(default_factory=list)
    f_p: float = 1.0          # 판 두께 (수량 · 강도) 보정
    h_p: float = 25.0         # 다이 플레이트 두께 mm
    method_factor: float = 1.0
    method_note: str = ""
    design_hours: float = 0.0
    design_note: str = ""

    @property
    def making_hours(self):
        return sum(s.hours for s in self.stations) * self.f_p * self.method_factor

    @property
    def station_hours(self):
        return sum(s.hours for s in self.stations)


# ----------------------------------------------------------------------------------------- 기본 계수
def plate_thickness(t_mm, uts_mpa, volume):
    """다이 플레이트 두께 hp (mm) = 9 + 2.5 ln[(U/U_lc) V h²] ([1] 식 9.5; V 천 개, h mm). 25 mm 가 기준 (식 9.6)."""
    if not volume or volume <= 0:
        return 25.0
    x = max(uts_mpa / UTS_LOW_CARBON, 0.3) * (volume / 1000.0) * max(t_mm, 0.1) ** 2
    return max(9.0 + 2.5 * math.log(max(x, 1e-6)), 9.0)


def thickness_factor(h_p):
    """fp = max(0.5 + 0.02 hp, 0.75) ([1] 식 9.7) — 25 mm 면 1.0."""
    return max(0.5 + 0.02 * h_p, 0.75)


def complexity(perimeter_cm, L_cm, W_cm):
    """Xp = P / √(L W) ([1] 3판 정의; 원 = π, 보통 3 ~ 15)."""
    return perimeter_cm / math.sqrt(max(L_cm * W_cm, 1e-6))


def plan_factor(xp, LW_cm2):
    """평면 크기 보정 f_LW ([1] 그림 9.9 를 직선으로: 1 + (0.0025 + 0.0005 Xp) LW, 상한 11).
    그림의 읽은 점: Xp=π · 144 cm² → 1.5, 502 cm² → 3.6 (식: 1.6 · 3.0)."""
    return min(1.0 + (0.0025 + 0.0005 * xp) * LW_cm2, F_LW_MAX)


def shearing_hours(perimeter_cm, L_cm, W_cm, die_kind="블랭킹"):
    """외곽 전단 (블랭킹 · 노칭 · 분리): Mpo = fd (28 + 1.03 Xp), × f_LW ([1] 식 9.4 · 9.8).
    fd: 블랭킹 1.00 · 파트오프 0.91 · 컷오프 0.88."""
    fd = {"블랭킹": 1.0, "파트오프": 0.91, "컷오프": 0.88}.get(die_kind, 1.0)
    xp = complexity(perimeter_cm, L_cm, W_cm)
    mpo = fd * (28 + 1.03 * xp)
    f = plan_factor(xp, L_cm * W_cm)
    return mpo * f, f"Xp {xp:.1f} → {fd:g} × (28 + 1.03 Xp) = {mpo:.1f} h × f_LW {f:.2f} ({L_cm * W_cm:,.0f} cm²)"


def piercing_hours(L_cm, W_cm, n_punch, custom_perimeter_cm, n_custom):
    """피어싱 (구멍 · 홈): 23 + 0.03 LW (다이 블록 · 리테이너 · 스트리퍼) + 8 + 0.6 Pp + 3 Nc (특수 펀치)
    + 3 Ns (표준 펀치 · 다이 버튼) ([1] 식 9.9 ~ 9.11). LW: 구멍 전부를 감싸는 사각형 (cm)."""
    n_std = max(n_punch - n_custom, 0)
    base = 23 + 0.03 * L_cm * W_cm
    custom = (8 + 0.6 * custom_perimeter_cm + 3 * n_custom) if n_custom else 0.0
    std = 3 * n_std
    return base + custom + std, (f"23 + 0.03 × {L_cm * W_cm:,.0f} cm² = {base:.1f} h"
                                 + (f" + 특수 펀치 {n_custom} 개 (둘레 {custom_perimeter_cm:.0f} cm) {custom:.1f} h" if n_custom else "")
                                 + (f" + 표준 펀치 {n_std} 개 × 3 h" if n_std else ""))


def bending_hours(L_cm, W_cm, bend_length_cm, n_bends, depth_cm=0.0, n_over90=0):
    """굽힘 (와이핑) 금형: (18 + 0.023 LW) × (0.9 + 0.02 D; D > 5 cm 일 때) + 0.68 Lb + 5.8 Nb ([1] 식 9.13 ~ 9.15);
    90° 넘는 굽힘 (캠 · 토글) 마다 × 1.15 ([2])."""
    base = 18 + 0.023 * L_cm * W_cm
    depth = (0.9 + 0.02 * depth_cm) if depth_cm > 5.0 else 1.0
    punches = 0.68 * bend_length_cm + 5.8 * n_bends
    cam = 1.0 + 0.15 * n_over90
    h = (base * depth + punches) * cam
    return h, (f"(18 + 0.023 × {L_cm * W_cm:,.0f} cm²) = {base:.1f} h" + (f" × 깊이 {depth:.2f}" if depth != 1 else "")
               + f" + 절곡선 {bend_length_cm:.0f} cm × 0.68 + {n_bends} 곳 × 5.8 = {punches:.1f} h"
               + (f", 캠 {n_over90} 곳 × 1.15" if n_over90 else ""))


def drawing_hours(L_cm, W_cm):
    """드로우 (블랭크 홀더 있음): 원형 Xp = π → Mpo 31.2 h × f_LW × 1.3 ([1] 9.2.5, Harig +30 %)."""
    mpo = 28 + 1.03 * math.pi
    f = plan_factor(math.pi, L_cm * W_cm)
    return mpo * f * 1.3, f"31.2 h × f_LW {f:.2f} × 1.3 (블랭크 홀더)"


def forming_hours(L_cm, W_cm, perimeter_cm, n_features=1):
    """플랜지 · 리스트라이크 · 엠보스 · 비드: 피어싱 금형 식에 성형 펀치 둘레를 넣는다 ([1] 9.2.6)."""
    h = 23 + 0.03 * L_cm * W_cm + 8 + 0.6 * perimeter_cm + 3 * n_features
    return h, f"23 + 0.03 × {L_cm * W_cm:,.0f} cm² + 8 + 0.6 × 둘레 {perimeter_cm:.0f} cm + 3 × {n_features}"


def design_hours(n_stations, progressive):
    """설계 시간 ([3]: 간단한 3~6 공정 순차 금형 — 스트립 레이아웃 10~12 h + 부품도·BOM 15~26 h; 복잡한 금형 20~28 + 20~30 h).
    공정 수로 직선 보간: 12 + 6 × 공정 수 (순차는 스트립 레이아웃 +10 h)."""
    h = 12.0 + 6.0 * max(n_stations, 1) + (10.0 if progressive else 0.0)
    return h, f"12 + 6 × {n_stations} 공정" + (" + 스트립 레이아웃 10" if progressive else "")


# ----------------------------------------------------------------------------------------- 형상 → 공정 시간
def _perimeter(pts):
    return sum(math.dist(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))) if len(pts) > 1 else 0.0


def _is_round(pts, tol=0.03):
    if len(pts) < 8:
        return False
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    rs = [math.hypot(p[0] - cx, p[1] - cy) for p in pts]
    rm = sum(rs) / len(rs)
    return rm > 0 and max(abs(r - rm) for r in rs) <= tol * rm + 0.05


def hole_stats(holes):
    """(구멍 수, 특수 (원 아닌) 구멍 수, 특수 구멍 둘레 합 cm, 구멍 전부를 감싸는 사각형 (L, W) cm)."""
    if not holes:
        return 0, 0, 0.0, (0.0, 0.0)
    n_custom, per = 0, 0.0
    xs, ys = [], []
    for h in holes:
        pts = list(h)
        xs += [p[0] for p in pts]
        ys += [p[1] for p in pts]
        if not _is_round(pts):
            n_custom += 1
            per += _perimeter(pts) / 10.0
    L = (max(xs) - min(xs)) / 10.0 if xs else 0.0
    W = (max(ys) - min(ys)) / 10.0 if ys else 0.0
    return len(holes), n_custom, per, (max(L, 1.0), max(W, 1.0))


def estimate(result, ops, method, outline=None, holes=(), uts_mpa=UTS_LOW_CARBON, volume=None,
             progressive_factor=PROGRESSIVE_FACTOR, depth_mm=0.0) -> DieHours:
    """전개 결과 + 공정 이름들 → 공정별 금형 제작 시간.
    ops 는 procplan 의 Step.op ("노칭 · 외곽", "피어싱 1", "절곡", "DR 드로우", "FL 플랜지", "RST 리스트라이크",
    "캠 피어싱", "후 피어싱", "분리", "TR/PI 트림·피어스" …). method 는 금형 형식 ("순차" · "복합" · "트랜스퍼" · "단발")."""
    w, h = result.size
    t = result.thickness
    L_cm, W_cm = max(w, 1.0) / 10.0, max(h, 1.0) / 10.0
    if outline is not None and len(outline) > 2:
        P_cm = _perimeter(list(outline)) / 10.0
    else:
        P_cm = 2 * (L_cm + W_cm)
    n_h, n_custom, per_custom, (hL, hW) = hole_stats(holes)
    if n_h == 0:                                   # 구멍을 못 찾았으면 (전개도에 없음) 부품 크기로
        hL, hW = L_cm, W_cm
    bends = [b for b in getattr(result, "bends", [])]
    Lb_cm = sum(b.length for b in bends) / 10.0
    n_over90 = sum(1 for b in bends if b.angle_deg > 90.5)
    out = DieHours()
    work = [o for o in ops if "분리" not in o] or ["노칭 · 외곽"]
    bend_done = False
    for op in work:
        name = op.strip()
        if name.startswith("DR") or "드로" in name:
            hrs, f = drawing_hours(L_cm, W_cm)
            out.stations.append(StationHours(name, "드로우", hrs, f))
        elif name.startswith("FL") or name.startswith("RST") or "플랜지" in name or "리스트라이크" in name:
            hrs, f = forming_hours(L_cm, W_cm, P_cm, 1)
            out.stations.append(StationHours(name, "성형", hrs, f))
        elif "피어스" in name and "트림" in name:
            hrs1, f1 = shearing_hours(P_cm, L_cm, W_cm, "블랭킹")
            hrs2, f2 = piercing_hours(hL, hW, n_h, per_custom, n_custom) if n_h else (0.0, "")
            out.stations.append(StationHours(name, "전단", hrs1 + hrs2, f1 + (" + 피어스 " + f2 if n_h else "")))
        elif "캠" in name:
            hrs, f = piercing_hours(hL, hW, max(n_h, 1), per_custom, n_custom)
            hrs *= 1.3                                                  # 캠 유닛 (측면 피어싱)
            out.stations.append(StationHours(name, "캠 피어싱", hrs, f + " × 1.3 (캠)"))
        elif "피어싱" in name or "피어스" in name:
            hrs, f = piercing_hours(hL, hW, max(n_h, 1), per_custom, n_custom)
            out.stations.append(StationHours(name, "피어싱", hrs, f))
        elif "절곡" in name or "굽힘" in name or "벤딩" in name or "헤밍" in name:
            n_b = len(bends) if not bend_done else 1
            hrs, f = bending_hours(L_cm, W_cm, Lb_cm if not bend_done else Lb_cm / max(len(bends), 1),
                                   max(n_b, 1), depth_mm / 10.0, n_over90 if not bend_done else 0)
            bend_done = True
            out.stations.append(StationHours(name, "굽힘", hrs, f))
        else:                                                           # 노칭 · 외곽 · 블랭킹 · 컷오프
            kind = "컷오프" if "컷오프" in name else ("파트오프" if "파트오프" in name else "블랭킹")
            hrs, f = shearing_hours(P_cm, L_cm, W_cm, kind)
            out.stations.append(StationHours(name, "전단", hrs, f))
    out.h_p = plate_thickness(t, uts_mpa, volume)
    out.f_p = thickness_factor(out.h_p) if volume else 1.0
    n = len(out.stations)
    if "순차" in (method or ""):
        k = progressive_factor
        # 공정이 많으면 (스트립 · 파일럿 · 리프터) 복잡 쪽으로: 4 공정 이하 ×k·0.75, 8 공정 이상 ×k·1.25 (1.5 ~ 3 범위 [1])
        k *= 0.75 if n <= 4 else (1.25 if n >= 8 else 1.0)
        out.method_factor, out.method_note = k, f"순차 금형: 단발 합 × {k:.2f} ([1] 식 9.19, 공정 {n})"
    elif "복합" in (method or ""):
        out.method_factor, out.method_note = 1.3, "복합 금형: 단발 합 × 1.3 (한 벌에 겹침)"
    elif "트랜스퍼" in (method or ""):
        out.method_factor, out.method_note = 1.15, "트랜스퍼: 공정마다 한 벌 + 이송 핑거 자리 × 1.15"
    else:
        out.method_factor, out.method_note = 1.0, "단발 금형: 공정마다 한 벌"
    out.design_hours, out.design_note = design_hours(n, "순차" in (method or ""))
    return out
