"""원가계산서 — 완성차 (현대·기아) 외주원가 구조."""
import pytest

from hanil_unfold import bendcalc as bc, costsheet as cst, loader, quote as q


@pytest.fixture
def quote(tmp_path):
    from models import nested_assembly_step
    from hanil_unfold import assembly_calc
    path = tmp_path / "truck.step"
    nested_assembly_step(str(path))
    m = loader.load(str(path), use_cache=False)
    st = bc.BendSettings(material="SPCC")
    rates = q.load_rates(None)
    parts = assembly_calc.compute_all(m, st)
    qt = q.build(m, parts, st, rates, sets=1, annual=100_000)
    qt.parts = [p for p in qt.parts if p.die is not None][:1] or qt.parts[:1]
    return qt, rates


def test_oem_structure(quote):
    qt, rates = quote
    cs = cst.compute(qt)
    ps = cs.parts[0]
    p = cs.p
    # 재료: 투입 = 사각 원판 × (1 + LOSS), 스크랩 = (투입 ÷ (1+LOSS) − NET) × 회수율 × 단가
    assert ps.input_kg == pytest.approx(ps.input_kg) and ps.input_kg > ps.net_kg
    assert ps.scrap < 0 and ps.material == pytest.approx(ps.raw + ps.scrap)
    assert ps.mat_mgmt == pytest.approx(ps.material * p["mat_mgmt_pct"] / 100)
    # 가공비 = 노무 + 경비 (ET 11 % 포함) → 견적 공정비 × 1.11
    pc = qt.parts[0]
    assert ps.process == pytest.approx(pc.process_cost * 1.11, rel=1e-6)
    # 관리비 · 이윤은 가공비 기준 (재료비 제외), 불량비는 가공비 × 불량률
    assert ps.overhead == pytest.approx(ps.process * p["overhead_pct"] / 100)
    assert ps.profit == pytest.approx((ps.process + ps.overhead) * p["profit_pct"] / 100)
    assert ps.defect == pytest.approx(ps.process * 0.02)
    assert ps.total_cost == pytest.approx(ps.material + ps.mat_mgmt + ps.process + ps.defect + ps.overhead + ps.profit)
    assert ps.price == pytest.approx(ps.total_cost + ps.logistics + ps.die)
    # 금형: 연 10 만 개 ≥ 5 만 → 5 년 상각으로 단가에 포함
    assert ps.die == pytest.approx(pc.die_cost / (100_000 * pc.qty * 5))
    assert any("연동" in n for n in cs.notes) and any("완성차 기준" in n for n in cs.notes)
    assert ps.formula["raw"].startswith("투입") and "회수율" in ps.formula["scrap"]
    labels = [r[0] for r in cst.sheet_rows(cs)]
    assert "재료관리비" in labels and "총원가" in labels and "납품 단가 (개당)" in labels


def test_die_threshold_and_public_basis(quote):
    qt, rates = quote
    rates["costsheet"] = {"include_die": 2}
    qt.annual = 20_000                                  # 연 2 만 개 < 5 만 → 일시불
    cs = cst.compute(qt)
    assert cs.parts[0].die == 0 and any("일시불" in n for n in cs.notes)
    rates["costsheet"] = {"include_die": 1, "die_years": 3, "die_life": 30_000}
    cs = cst.compute(qt)
    assert cs.parts[0].die == pytest.approx(qt.parts[0].die_cost / 30_000)       # 수명 3 만 타 < 2 만 × 2 × 3 년
    # 예정가격 구조: 관리비는 제조원가 기준, 불량비는 (재료 + 가공) × 불량률, 재료관리비 없음
    rates["costsheet"] = {"basis": 1, "overhead_pct": 7, "profit_pct": 25}
    cs = cst.compute(qt)
    ps = cs.parts[0]
    assert ps.mat_mgmt == 0 and ps.defect == pytest.approx((ps.material + ps.process) * 0.02)
    assert ps.overhead == pytest.approx(ps.manufacturing * 0.07)
    assert ps.profit == pytest.approx((ps.process + ps.overhead) * 0.25)
    # 예전 설정 키 (profit_base) 도 읽힌다
    rates["costsheet"] = {"profit_base": 1}
    assert int(cst.params(rates)["basis"]) == 1


def test_wage_to_rate():
    r = cst.labor_rate_from_wage(cst.KBIZ_WAGE_2025H2["판금원"])
    assert 19_000 < r < 21_000
