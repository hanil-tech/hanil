"""[원가 계산하기]: 레이저 + 절곡기 / 프레스 금형 자동 판정과 두 공법 원가."""
import math

import pytest

import models
from hanil_unfold import autocost as ac_, bendcalc as bc
from hanil_unfold.unfolder import unfold

ST = bc.BendSettings(material="SPCC")


def test_tray_small_qty_laser_big_qty_press(tmp_path):
    r = unfold(models.tray(), settings=ST)
    a = ac_.estimate(r, ST, "tray", annual=1_000, lot=100)
    assert a.kind == ac_.LASER and not a.forming and a.unit == pytest.approx(a.laser.unit) and a.laser.bends == 4
    # 참고용 프레스 원가는 금형을 만들 만한 수량 (5,000) 기준으로 같이 낸다
    assert a.press is not None and a.press_annual == 5_000 and a.die_cost > 0 and "금형" in a.press.method
    assert a.press_unit == pytest.approx(a.press.unit * 1.1 * 1.1)
    assert any("미만" in s for s in a.reasons())
    if a.laser.unit > a.press_unit:
        assert a.break_even == math.ceil(a.die_cost / (a.laser.unit - a.press_unit))
    b = ac_.estimate(r, ST, "tray", annual=200_000, lot=2_000)
    assert b.kind == ac_.PRESS and "순차" in b.method and b.press_annual == 200_000
    assert b.unit == pytest.approx(b.press_unit) and b.die_per_piece == pytest.approx(b.die_cost / 200_000)
    assert b.press_unit_with_die > b.press_unit > 0 and b.laser.unit > 0
    rows = ac_.rows(b)
    assert rows[-1][0].startswith("▶") and rows[-1][1] == round(b.unit)
    assert any(k == "금형비" and v == round(b.die_cost) for k, v, _ in rows)
    p = tmp_path / "a.xlsx"
    ac_.save_xlsx(b, str(p))
    import openpyxl
    ws = openpyxl.load_workbook(p)["원가 판정"]
    assert ws["A1"].value.startswith("원가 계산") and "프레스" in ws["A1"].value


def test_forming_part_is_press_even_for_few():
    r = unfold(models.drawn_cup(), settings=ST)
    a = ac_.estimate(r, ST, "cup", annual=300, lot=30)
    assert a.forming and a.kind == ac_.PRESS and a.press is not None and a.die_cost > 0
    assert any("성형면" in s for s in a.reasons())


def test_auto_cost_dialog_switches_with_quantity():
    from hanil_unfold.auto_cost_dialog import AutoCostDialog
    r = unfold(models.tray(), settings=ST)
    d = AutoCostDialog(r, ST, "tray")
    d.annual.setValue(1_000)
    assert d.ac.kind == ac_.LASER and "레이저" in d.verdict.text() and "참고 — 프레스" in d.text.toHtml()
    d.annual.setValue(300_000)
    assert d.ac.kind == ac_.PRESS and "프레스" in d.verdict.text() and "금형비" in d.verdict.text()
    d.close()
