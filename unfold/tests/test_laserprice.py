"""레이저 절단 · 절곡 단가 뽑기."""
import openpyxl
import pytest

import models
from hanil_unfold import assembly_calc, bendcalc as bc, laserprice as lp, loader, metrics
from hanil_unfold.unfolder import unfold

ST = bc.BendSettings(material="SPCC")


def test_price_one_tray_time_and_table():
    """트레이 (t1.6, 절곡 4): 레이저 시간 = 절단 ÷ 속도 + 피어싱 + 로딩, 절곡 두 방식, 재료 포함 · 제외, 관리비 · 이윤."""
    r = unfold(models.tray(), settings=ST)
    m = metrics.compute(r, ST.mat.density)
    rates = lp.load(None)
    p = lp.price_one(1, "tray", 2, r, m, "SPCC", rates)
    assert p.bends == len(r.bends) == 4 and p.pierce == m.pierce and p.cut_m == pytest.approx(m.cut_length / 1000)
    from hanil_unfold import costing as cs
    sp = cs.laser_speed({"speed_1mm": 35.0}, r.thickness)
    sec = m.cut_length / 1000 / sp * 60 + m.pierce * (0.5 + 0.1 * r.thickness) + 20
    assert p.laser_sec == pytest.approx(sec)
    assert p.laser_won == pytest.approx(sec * 80_000 / 3600 + sec / 60 * 300 + 5 * 80_000 / 60 / 100)
    assert p.bend_won == pytest.approx(4 * 18 * 35_000 / 3600 + 10 * 35_000 / 60 / 100)
    assert p.material_won == pytest.approx(m.rect_weight_kg * 1300 - (m.rect_weight_kg - m.weight_kg) * 300)
    assert p.unit == pytest.approx((p.laser_won + p.bend_won + p.material_won) * 1.1 * 1.1) and p.total == pytest.approx(p.unit * 2)
    rates["bend"]["mode"] = "table"
    rates["material"]["include"] = False
    q = lp.price_one(1, "tray", 1, r, m, "SPCC", rates)
    assert q.material_won == 0 and q.bend_won == pytest.approx(4 * 500 + q.bend_m * 300 + 4 * r.thickness * 150)
    rates["material"]["include"] = True
    rates["material"]["price_kg"] = 2000
    assert lp.material_price("SPCC", rates) == 2000 and lp.material_price("SUS304", lp.load(None)) == 4500
    assert lp.load('{"laser": {"rate": 99000}, "junk": 1}')["laser"]["rate"] == 99000
    assert lp.load("bad json")["laser"]["rate"] == 80_000


def test_price_parts_and_xlsx(tmp_path):
    """조립품: 같은 부품은 묶여 한 줄 (세트당 개수), 체결품 · 제외 · 판금 아닌 것은 빠짐, 엑셀 두 시트."""
    path = models.nested_assembly_step(str(tmp_path / "n.stp"))
    m = loader.load(path, use_cache=False)
    parts = assembly_calc.compute_all(m, ST, skip=set(m.hardware))
    rows, tot = lp.price_parts(m, parts, ST, set(m.hardware), lp.load(None))
    names = {r.name: r for r in rows}
    assert "SIDE PANEL" in names and names["SIDE PANEL"].qty == 2 and "BRACKET" in names and names["BRACKET"].qty == 4
    assert "NUT M8" not in names and "BOSS" not in names
    assert tot["unit_sum"] == pytest.approx(sum(r.total for r in rows)) and tot["parts"] == sum(r.qty for r in rows)
    out = lp.save_xlsx(rows, tot, lp.load(None), str(tmp_path / "p.xlsx"), "n")
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == ["레이저·절곡 단가", "단가 기준"]
    ws = wb["레이저·절곡 단가"]
    assert [ws.cell(4, j).value for j in range(1, 4)] == ["품번", "부품명", "세트당"]
    assert ws.cell(5 + len(rows), 1).value == "합계" and ws.cell(5 + len(rows), 14).value == round(tot["unit_sum"])


def test_dialog(tmp_path):
    from hanil_unfold.laser_dialog import LaserPriceDialog
    path = models.nested_assembly_step(str(tmp_path / "n2.stp"))
    m = loader.load(path, use_cache=False)
    parts = assembly_calc.compute_all(m, ST, skip=set(m.hardware))
    d = LaserPriceDialog(m, parts, ST, set(m.hardware), "n")
    assert d.table.rowCount() == len(d.rows) >= 3 and "합계" in d.sum.text()
    d.mode.setCurrentIndex(0)                    # 시간 × 임률 (저장된 값과 무관하게)
    d.inc.setChecked(True)
    before = d.tot["unit_sum"]
    d.mode.setCurrentIndex(1)                    # 회당 단가표
    assert d.rates["bend"]["mode"] == "table" and d.tot["unit_sum"] != before
    d.inc.setChecked(False)
    assert all(r.material_won == 0 for r in d.rows)
    d.close()


def test_material_table_and_part_dialog():
    """재질마다: 스테인리스 · 알루미늄은 절단 속도 비로 레이저 시간이 길고, 밀도 · 원/kg 으로 재료비가 다름. 부품 창."""
    from hanil_unfold.laser_dialog import LaserPartDialog
    r = unfold(models.tray(), settings=ST)
    rows = lp.material_table(r, ["SPCC", "SUS304", "AL5052"], lp.load(None), name="tray")
    by = {c: (p, sp) for c, m, p, sp in rows}
    assert by["SUS304"][1] == pytest.approx(by["SPCC"][1] * 0.7) and by["AL5052"][1] == pytest.approx(by["SPCC"][1] * 0.8)
    assert by["SUS304"][0].laser_sec > by["SPCC"][0].laser_sec and by["SUS304"][0].material_won > by["SPCC"][0].material_won
    assert by["AL5052"][0].weight_kg < by["SPCC"][0].weight_kg / 2                      # 밀도 2.68 / 7.85
    d = LaserPartDialog(r, "tray", "SPCC")
    assert d.table.rowCount() == len(lp.TABLE_CODES) and d.table.item(0, 0).text().startswith("SPCC") and "개당" in d.head.text()
    d.inc.setChecked(False)
    assert all(p.material_won == 0 for _, _, p, _ in d.rows)
    d.close()


def test_market_rates_fill_and_per_m_mode():
    """인터넷 참고 시세: 두께 보간 · 재질 묶음, 단가에 넣으면 레이저 = 절단 m × 원/m + 피어싱, 절곡 = 회당."""
    from hanil_unfold import marketrate as mr
    assert mr.cut_usd_per_m("SPCC", 3) == pytest.approx(0.85) and mr.cut_usd_per_m("SUS304", 6) == pytest.approx(4.6)
    assert mr.cut_usd_per_m("AL5052", 3) == pytest.approx(2.8) and mr.cut_usd_per_m("SPCC", 5) == pytest.approx((1.1 + 1.6) / 2)
    assert mr.cut_usd_per_m("SPCC", 0.5) == 0.45 and mr.cut_usd_per_m("SPCC", 40) == 16.0
    assert mr.cut_won_per_m("SUS430", 3, 1000) == pytest.approx(2400) and mr.family("SECC") == "steel"
    rows = mr.table_rows(1400)
    assert rows[0][0] == 1 and rows[0][1] == 630 and all(r[2] > r[1] for r in rows)
    r = unfold(models.tray(), settings=ST)
    m = metrics.compute(r, ST.mat.density)
    rates = mr.apply(lp.load(None), 1400)
    assert rates["laser"]["mode"] == "table" and rates["bend"]["mode"] == "table" and rates["market_applied"] == mr.SURVEY
    assert rates["laser"]["per_m_sus"]["3"] == 3360 and rates["bend"]["per_bend"] == 1400
    p = lp.price_one(1, "tray", 1, r, m, "SPCC", rates, lot=100)
    per_m = mr.per_m_from_rates(rates, "SPCC", r.thickness)
    assert per_m == pytest.approx(mr.cut_won_per_m("SPCC", r.thickness, 1400))
    assert p.laser_won == pytest.approx(p.cut_m * per_m + p.pierce * 70 + 5 * rates["laser"]["rate"] / 60 / 100)
    assert p.bend_won == pytest.approx(4 * 1400 + p.bend_m * rates["bend"]["per_m"])
    (llo, lhi), (blo, bhi) = mr.kr_check(1000, "SUS304")
    assert (llo, lhi) == (6000, 8000) and (blo, bhi) == (5000, 6000)
    # 회사 표로 고친 값이 우선
    rates["laser"]["per_m_steel"] = {"1": 1000, "3": 3000}
    assert mr.per_m_from_rates(rates, "SPCC", 2.0) == 2000
    # 저장 · 다시 읽기에 표가 남음
    again = lp.load(lp.dump(rates))
    assert again["laser"]["per_m_steel"]["3"] == 3000 and again["laser"]["mode"] == "table"


def test_dialog_fill_market(tmp_path):
    from hanil_unfold.laser_dialog import LaserPriceDialog
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QMessageBox
    import unittest.mock as um
    QSettings("Hanil", "SheetUnfold").setValue("laser_rates", "")
    path = models.nested_assembly_step(str(tmp_path / "n.stp"))
    model = loader.load(path)
    parts = assembly_calc.compute_all(model, ST)
    d = LaserPriceDialog(model, parts, ST, set(), "n")
    before = d.tot["laser"]
    assert d.lmode.currentData() == "time" and d.market_table.rowCount() >= 10
    with um.patch.object(QMessageBox, "information", lambda *a, **k: None):
        d.fx.setValue(1300)
        d.fill_market()
    assert d.lmode.currentData() == "table" and d.mode.currentData() == "table" and d.rates["laser"]["fx"] == 1300
    assert d.rates["laser"]["per_m_steel"]["3"] == round(0.85 * 1300) and d.tot["laser"] > 0 and d.tot["laser"] != before
    saved = lp.load(QSettings("Hanil", "SheetUnfold").value("laser_rates", ""))
    assert saved["laser"]["mode"] == "table" and saved["laser"]["per_m_sus"]
    d.close()
    QSettings("Hanil", "SheetUnfold").setValue("laser_rates", "")
