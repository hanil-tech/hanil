import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from models import profile_part, rotated, tray  # noqa: E402

from hanil_unfold import assembly_calc, bom, loader  # noqa: E402
from hanil_unfold import bendcalc as bc  # noqa: E402




class FakeModel:
    def __init__(self, shapes):
        self.raw_solids = [loader.list_solids(s)[0] for s in shapes]
        self.solids = self.raw_solids
        self.names = [f"부품 {i + 1}" for i in range(len(shapes))]


@pytest.fixture(scope="module")
def assy():
    t = tray()
    br = profile_part([("L", 50), ("B", 90, 2), ("L", 30)], 2.0, 40)
    m = FakeModel([t, br, rotated(t), br])         # 트레이 2 (하나는 돌려 놓음), 브래킷 2
    parts = assembly_calc.compute_all(m, bc.BendSettings())
    return m, parts


def test_bom_groups_identical_parts_even_when_rotated(assy):
    m, parts = assy
    items = bom.build(m, parts, 7.85)
    assert [(it.no, it.qty, it.indices) for it in items] == [(1, 2, [0, 2]), (2, 2, [1, 3])]
    assert items[0].kind == "판금" and items[0].numbers == "1, 3"
    assert items[0].blank_area == pytest.approx(parts[0].metrics.blank_area)
    assert bom.compress([1, 2, 3, 5, 7, 8]) == "1~3, 5, 7~8"


def test_bom_excel_and_pdf(assy, tmp_path):
    import openpyxl
    m, parts = assy
    items = bom.build(m, parts, 7.85, excluded={1, 3})
    bom.save_xlsx(items, str(tmp_path / "b.xlsx"), "t.stp", "SPCC")
    wb = openpyxl.load_workbook(tmp_path / "b.xlsx")
    ws = wb["BOM"]
    assert len(ws._images) == 3                     # 로고 + 품목 2
    assert "제외" in [ws.cell(r, 14).value for r in range(1, ws.max_row + 1) if ws.cell(r, 14).value][-1]
    assert wb["두께별 소요량"].cell(2, 3).value == 2  # 제외한 브래킷 빼고 트레이 2개
    bom.save_pdf(items, str(tmp_path / "b.pdf"), "t.stp", "SPCC")
    assert (tmp_path / "b.pdf").stat().st_size > 2000














def test_multilevel_bom_from_step_assembly(tmp_path):
    import openpyxl
    from models import nested_assembly_step
    path = nested_assembly_step(str(tmp_path / "nested.stp"))
    m = loader.load(path, use_cache=False)
    assert m.paths and m.paths[0][0][0] == "TRUCK BOX"
    parts = assembly_calc.compute_all(m, bc.BendSettings())
    rows = bom.build_tree(m, parts, 7.85, material="SPCC")
    by = {r.name: r for r in rows if r.kind != "rm"}
    assert rows[0].level == 0 and rows[0].name == "TRUCK BOX" and rows[0].category == "완제품"
    sa = by["SIDE PANEL ASSY"]
    assert (sa.level, sa.qty, sa.total, sa.category) == (1, 2, 2, "반제품 (조립품)")
    assert (by["SIDE PANEL"].level, by["SIDE PANEL"].qty, by["SIDE PANEL"].total) == (2, 1, 2)
    assert (by["BRACKET"].qty, by["BRACKET"].total) == (2, 4)       # BRACKET #2 도 같은 부품
    assert by["NUT M8"].category == "표준품" and by["NUT M8"].procure == "구매" and by["NUT M8"].total == 8
    assert by["W1"].category.startswith("표준품") and by["W1"].spec == "Ø16.0 × 1.6"
    assert by["BOSS"].category == "자작 부품 (선반 가공)"
    assert by["FLOOR PLATE"].category == "자작 부품 (판재)" and by["FLOOR PLATE"].level == 1
    rms = [r for r in rows if r.kind == "rm"]
    assert {r.code for r in rms} == {"RM-SPCC-T1.6", "RM-SPCC-T2", "RM-SPCC-T3.2", "RM-SPCC-RB30"}
    floor_rm = next(r for r in rms if r.code == "RM-SPCC-T3.2")
    assert floor_rm.total == pytest.approx(400 * 300 * 3.2 * 7.85e-6, rel=1e-3)
    summ = {c: kg for c, _, _, kg, _ in bom.material_summary(rows)}
    side_rm = next(r for r in rms if r.tree_no == "1.1-R")
    assert summ["RM-SPCC-T1.6"] == pytest.approx(side_rm.total, rel=1e-6)
    out = tmp_path / "t.xlsx"
    bom.save_tree_xlsx(rows, str(out), "nested.stp", "SPCC")
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == ["BOM (계층)", "부품 합계", "원자재 소요량", "구매·표준품", "분류 기준"]
    # 계층은 시트 안의 레벨 칸 (레벨 0 · 1 · 2 …) 에 번호로 — 엑셀 바깥 접기 막대 (아웃라인) 는 쓰지 않음
    wt = wb["BOM (계층)"]
    hr = next(r for r in range(1, 12) if wt.cell(r, 1).value == "레벨 0")
    heads = [wt.cell(hr, j).value for j in range(1, 8)]
    n_lv = max(r.level for r in rows) + 1
    assert heads[:n_lv] == [f"레벨 {i}" for i in range(n_lv)] and heads[n_lv] == "품번"
    body = {wt.cell(r, n_lv + 1).value: [wt.cell(r, j).value for j in range(1, n_lv + 1)] for r in range(hr + 1, wt.max_row + 1)}
    assert body["A00"][0] == "0" and body["A00"][1:] == [None] * (n_lv - 1)
    assert body["SA01"][1] == "1" and body["SA01"][0] is None
    assert all(wt.row_dimensions[r].outline_level in (0, None) for r in range(hr + 1, wt.max_row + 1))
    buy = [wb["구매·표준품"].cell(r, 2).value for r in range(2, wb["구매·표준품"].max_row + 1)]
    assert set(buy) == {"NUT M8", "W1"}
    bom.save_tree_pdf(rows, str(tmp_path / "t.pdf"), "nested.stp", "SPCC")
    assert (tmp_path / "t.pdf").stat().st_size > 2000


def test_flat_file_bom_tree_has_root_and_parts(assy):
    m, parts = assy
    m.path = "flat.stp"
    rows = bom.build_tree(m, parts, 7.85, material="SPCC")
    assert rows[0].name == "flat" and rows[0].level == 0
    assert [r.level for r in rows if r.kind == "part"] == [1, 1]
    assert all(r.level == 2 for r in rows if r.kind == "rm")


def test_tube_classification():
    """사각 파이프 (□50×30×t2.3 L1000) 와 강관 (Ø48.6×t3.2 L800) 은 구매 자재 (각파이프 · 파이프) 로 — 환봉 · 가공품이 아님."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    sq = BRepAlgoAPI_Cut(BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 1000.0, 50.0, 30.0).Shape(),
                         BRepPrimAPI_MakeBox(gp_Pnt(-1, 2.3, 2.3), 1002.0, 45.4, 25.4).Shape()).Shape()
    info = bom.tube_section(sq)
    assert info == {"kind": "각관", "w": 30.0, "h": 50.0, "t": 2.3, "L": 1000.0}          # 단면 치수는 작은 것부터
    pipe = BRepAlgoAPI_Cut(BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 1, 0)), 24.3, 800.0).Shape(),
                           BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, -1, 0), gp_Dir(0, 1, 0)), 21.1, 802.0).Shape()).Shape()
    info2 = bom.tube_section(pipe)
    assert info2["kind"] == "원형관" and info2["w"] == pytest.approx(48.6, abs=0.1) and info2["t"] == pytest.approx(3.2, abs=0.05)
    assert bom.tube_section(BRepPrimAPI_MakeBox(100.0, 50.0, 3.0).Shape()) is None                 # 평판
    assert bom.tube_section(BRepAlgoAPI_Cut(BRepPrimAPI_MakeCylinder(10.0, 6.0).Shape(),
                                            BRepPrimAPI_MakeCylinder(4.0, 6.0).Shape()).Shape()) is None   # 너트 (짧음)
    it = bom.BomItem(no=1, name="SQ PIPE", indices=[0], kind="기타", solid=sq, weight=5.0)
    bom.classify(it, "SS275")
    assert it.category == "구매 자재 (각파이프)" and it.procure == "구매" and it.size_text.startswith("□30 × 50 × t2.3")
    assert it.rm["spec"] == "각파이프 □30 × 50 × t2.3" and "L1000" in it.process
    it2 = bom.BomItem(no=2, name="PIPE", indices=[1], kind="기타", solid=pipe, weight=3.0)
    bom.classify(it2, "SS275")
    assert it2.category == "구매 자재 (파이프)" and it2.rm["code"].startswith("RM-SS275-P48.6")
