"""SolidCraft (다른 CAD) 가 만든 판금 STEP 을 열어 전개 — 두께·절곡 각·R·전개 크기가 SolidCraft 의 전개 (flat pattern) 와 같다.

STEP 과 스크립트: tests/data/solidcraft (SolidCraft 0.23 solidcraft-cli 로 만듦, reference.json 에 그쪽 결과)."""
import json
import os

import pytest

from hanil_unfold import bendcalc as bc
from hanil_unfold import diecalc as dc
from hanil_unfold import formsim as fs
from hanil_unfold import loader
from hanil_unfold.unfolder import unfold

D = os.path.join(os.path.dirname(__file__), "data", "solidcraft")
REF = json.load(open(os.path.join(D, "reference.json"), encoding="utf-8"))["cases"]


@pytest.mark.parametrize("name", sorted(REF))
def test_solidcraft_sheet_step(name):
    ref = REF[name]
    m = loader.load(os.path.join(D, name + ".step"), use_cache=False)
    assert len(m.solids) == 1
    r = unfold(m.solids[0], k_factor=ref["k_factor"])
    assert r.mode == "sheet" and r.thickness == pytest.approx(ref["thickness"], abs=1e-6)
    assert sorted(r.size) == pytest.approx(sorted(ref["flat_size_mm"]), abs=1e-4)
    assert sorted(b.angle_deg for b in r.bends) == pytest.approx(sorted(b["angle_deg"] for b in ref["bends"]), abs=1e-6)
    assert sorted(b.inner_radius for b in r.bends) == pytest.approx(sorted(b["radius"] for b in ref["bends"]), abs=1e-6)
    assert sorted(b.allowance for b in r.bends) == pytest.approx(sorted(b["allowance"] for b in ref["bends"]), abs=1e-6)
    st = bc.BendSettings(material="SPCC", k=ref["k_factor"])
    assert dc.review(r, st, strip=False).press_tonf > 0 and fs.analyze(r, st).verdict


def test_assembly_surface_parts_are_kept(tmp_path):
    """조립품 안의 곡면 (서피스) 전용 부품도 버리지 않는다: 닫힌 껍질은 솔리드로, 열린 판은 두께를 줘서 (surface_t)."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pln, gp_Pnt, gp_Dir
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_AsIs
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopLoc import TopLoc_Location
    from OCP.XCAFDoc import XCAFDoc_DocumentTool
    from hanil_unfold import loader

    doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())

    def named(label, name):
        TDataStd_Name.Set_s(label, TCollection_ExtendedString(name))
        return label

    solid = named(st.AddShape(BRepPrimAPI_MakeBox(100, 60, 3).Shape(), False), "BASE")
    face = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(0, 0, 50), gp_Dir(0, 0, 1)), 0, 120, 0, 80).Face()
    sheet = named(st.AddShape(face, False), "FENDER SURF")
    top = named(st.NewShape(), "CAB")
    st.AddComponent(top, solid, TopLoc_Location())
    st.AddComponent(top, sheet, TopLoc_Location())
    st.UpdateAssemblies()
    w = STEPCAFControl_Writer()
    w.Transfer(doc, STEPControl_AsIs)
    path = str(tmp_path / "cab.stp")
    assert w.Write(path) == IFSelect_RetDone

    m = loader.load(path, use_cache=False, sheet_thickness=1.5)
    assert sorted(m.names) == ["BASE", "FENDER SURF"]
    assert m.surface_t == 1.5 and m.surface_parts == 1 and "곡면 부품 1 개" in m.note
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    i = m.names.index("FENDER SURF")
    b = Bnd_Box()
    BRepBndLib.Add_s(m.raw_solids[i], b, False)
    lo, hi = b.CornerMin(), b.CornerMax()
    assert abs((hi.Z() - lo.Z()) - 1.5) < 0.05 and abs((hi.X() - lo.X()) - 120) < 0.1
