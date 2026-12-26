"""금형 제작 시간 모델 (dieestimate) — Boothroyd·Dewhurst·Knight 3판 9장의 보기와 맞는지."""
import math

import pytest

from hanil_unfold import dieestimate as de


def test_plate_thickness_base_case():
    # [1] 식 9.6: (U/U_lc) V h² = 625 → hp = 25 mm → fp = 1.0
    V = 625 / (1.0 * 1.0 ** 2) * 1000       # h = 1 mm, 저탄소강
    assert de.plate_thickness(1.0, de.UTS_LOW_CARBON, V) == pytest.approx(25.0, abs=0.15)
    assert de.thickness_factor(25.0) == pytest.approx(1.0)
    assert de.thickness_factor(5.0) == 0.75                 # 하한
    assert de.plate_thickness(1.0, 330, None) == 25.0       # 수량 모르면 기준


def test_shearing_points_book_example():
    # 3판 보기: 원형 블랭크 Xp = π → Mpo = 28 + 1.03 π = 31.2 h; 144 cm² 에서 f_LW ≈ 1.5
    h, f = de.shearing_hours(math.pi * 12, 12, 12)
    assert "Xp 3.1" in f
    assert h == pytest.approx(31.2 * de.plan_factor(math.pi, 144), rel=0.01)
    assert 1.4 < de.plan_factor(math.pi, 144) < 1.7
    assert 2.8 < de.plan_factor(math.pi, 501.8) < 3.8
    assert de.plan_factor(15, 1900) == de.F_LW_MAX


def test_piercing_and_bending_formulas():
    h, _ = de.piercing_hours(10, 10, 4, 0.0, 0)             # 23 + 3 + 12
    assert h == pytest.approx(38.0)
    h, _ = de.piercing_hours(10, 10, 2, 10.0, 1)            # 23 + 3 + (8 + 6 + 3) + 3
    assert h == pytest.approx(46.0)
    # 3판 보기 (9.2.4): 44 × 24 cm, 절곡선 76 cm, 5 곳 → 42.3 + 80.7 h (깊이 12 cm 배수 1.14 는 base 에만)
    h, _ = de.bending_hours(44, 24, 76, 5, depth_cm=12)
    base = 18 + 0.023 * 44 * 24
    assert h == pytest.approx(base * (0.9 + 0.02 * 12) + 0.68 * 76 + 5.8 * 5, rel=1e-6)
    h2, _ = de.bending_hours(44, 24, 76, 5, depth_cm=12, n_over90=2)
    assert h2 == pytest.approx(h * 1.3)


def test_estimate_progressive_vs_single(simple_result):
    r, outline, holes = simple_result
    ops = ["피어싱", "노칭 · 외곽", "절곡", "분리"]
    single = de.estimate(r, ops, "단발", outline, holes)
    prog = de.estimate(r, ops, "순차", outline, holes, volume=100_000)
    assert len(single.stations) == 3 and "분리" not in [s.op for s in single.stations]
    assert single.method_factor == 1.0 and prog.method_factor == pytest.approx(1.5)   # 3 공정 ≤ 4 → 2 × 0.75
    assert prog.making_hours > single.making_hours
    assert prog.design_hours == 12 + 18 + 10
    kinds = [s.kind for s in prog.stations]
    assert kinds == ["피어싱", "전단", "굽힘"]
    assert prog.stations[0].formula.startswith("23 + 0.03")


def test_hole_stats_round_vs_custom():
    circ = [(10 * math.cos(a), 10 * math.sin(a)) for a in [i * 2 * math.pi / 36 for i in range(36)]]
    slot = [(0, 0), (30, 0), (30, 8), (0, 8)]
    n, nc, per, (L, W) = de.hole_stats([circ, slot])
    assert n == 2 and nc == 1 and per == pytest.approx(7.6)
    assert L == pytest.approx(4.0) and W == pytest.approx(2.0)


@pytest.fixture
def simple_result():
    from hanil_unfold import bendcalc as bc, loader
    from hanil_unfold.nesting import NestPart
    from hanil_unfold.unfolder import unfold
    import models
    r = unfold(loader.list_solids(models.tray())[0], settings=bc.BendSettings(material="SPCC"))
    np_ = NestPart.from_result("p", r)
    return r, np_.outer, list(np_.holes)
