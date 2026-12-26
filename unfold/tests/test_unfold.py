import math
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from models import drill, flat_length, profile_part, rotated, tube  # noqa: E402

from hanil_unfold import dxf_export, loader  # noqa: E402
from hanil_unfold.unfolder import Arc, Polyline, unfold  # noqa: E402

K = 0.44


def solid(shape):
    return loader.list_solids(shape)[0]


def long_side(r):
    return max(r.size)


def full_circles(r):
    return [e for e in r.entities if isinstance(e, Arc) and e.full]


@pytest.mark.parametrize("steps,t,width", [
    ([("L", 50), ("B", 90, 2), ("L", 30)], 2.0, 40),                         # ㄱ자
    ([("L", 40), ("B", 90, 1.5), ("L", 60), ("B", 90, 1.5), ("L", 40)], 1.6, 100),  # ㄷ자
    ([("L", 30), ("B", 90, 3), ("L", 50), ("B", -90, 3), ("L", 30)], 3.2, 80),  # Z자 (반대 방향)
    ([("L", 70), ("B", 45, 5), ("L", 20), ("B", -120, 2), ("L", 25)], 2.3, 55),  # 각도 여러 가지
    ([("L", 60), ("B", 170, 1), ("L", 15)], 1.0, 30),                        # 거의 접힘(헤밍)
])
def test_flat_length_matches_hand_calculation(steps, t, width):
    r = unfold(solid(profile_part(steps, t, width)), k_factor=K)
    assert r.thickness == pytest.approx(t, abs=1e-6)
    assert long_side(r) == pytest.approx(flat_length(steps, t, K), abs=1e-4)
    assert min(r.size) == pytest.approx(width, abs=1e-6)
    assert len(r.bends) == sum(1 for s in steps if s[0] == "B")
    assert not r.warnings


def test_bend_table():
    steps = [("L", 30), ("B", 90, 3), ("L", 50), ("B", -60, 4), ("L", 30)]
    r = unfold(solid(profile_part(steps, 2.0, 80)), k_factor=0.5)
    angles = sorted(round(b.angle_deg, 6) for b in r.bends)
    assert angles == [60.0, 90.0]
    by_angle = {round(b.angle_deg): b for b in r.bends}
    assert by_angle[90].inner_radius == pytest.approx(3)
    assert by_angle[60].inner_radius == pytest.approx(4)
    # 반대 방향으로 꺾었으니 위/아래가 서로 달라야 한다.
    assert by_angle[90].direction != by_angle[60].direction
    for b in r.bends:
        assert b.length == pytest.approx(80, abs=1e-4)
        assert b.allowance == pytest.approx(math.radians(b.angle_deg) * (b.inner_radius + 0.5 * 2.0))


def test_k_factor_changes_length():
    steps = [("L", 50), ("B", 90, 2), ("L", 30)]
    part = solid(profile_part(steps, 2.0, 40))
    for k in (0.3, 0.5):
        assert long_side(unfold(part, k_factor=k)) == pytest.approx(flat_length(steps, 2.0, k), abs=1e-4)


def test_given_thickness_is_used():
    steps = [("L", 50), ("B", 90, 2), ("L", 30)]
    r = unfold(solid(profile_part(steps, 2.0, 40)), k_factor=K, thickness=2.0)
    assert r.thickness == 2.0


def test_orientation_does_not_matter():
    steps = [("L", 40), ("B", 90, 1.5), ("L", 60), ("B", 90, 1.5), ("L", 40)]
    part = rotated(profile_part(steps, 1.6, 100))
    r = unfold(solid(part), k_factor=K)
    assert long_side(r) == pytest.approx(flat_length(steps, 1.6, K), abs=1e-4)
    assert min(r.size) == pytest.approx(100, abs=1e-4)


def test_holes_become_circles_at_right_place():
    t = 2.0
    steps = [("L", 50), ("B", 90, 2), ("L", 30)]
    part = profile_part(steps, t, 40)
    part = drill(part, 20, 0, 15, 8, axis=(0, 1, 0))          # 첫 플랜지 (기준면)
    part = drill(part, 0, 2 + t + 20, 25, 6, axis=(1, 0, 0))  # 세운 플랜지, 접선에서 20mm
    r = unfold(solid(part), k_factor=K)
    holes = sorted(full_circles(r), key=lambda a: a.radius)
    assert [round(h.radius, 6) for h in holes] == [3.0, 4.0]

    flat = flat_length(steps, t, K)
    big, small = holes[1], holes[0]
    # 기준면 구멍: 시작 끝에서 20
    xs = sorted([big.center[0], flat - big.center[0]])
    assert xs[0] == pytest.approx(20, abs=1e-4)
    # 세운 플랜지 구멍: 첫 플랜지 50 + 절곡 여유 + 20
    bend = math.radians(90) * (2 + K * t)
    expected = 50 + bend + 20
    assert expected == pytest.approx(
        small.center[0] if abs(small.center[0] - expected) < 1 else flat - small.center[0], abs=1e-4)


def test_hole_across_bend_is_drawn():
    t = 2.0
    part = profile_part([("L", 50), ("B", 90, 4), ("L", 30)], t, 40)
    part = drill(part, 52, 2, 20, 6, axis=(1, -1, 0))  # 절곡부를 비스듬히 지나는 구멍
    r = unfold(solid(part), k_factor=K)
    assert any(isinstance(e, Polyline) for e in r.entities)
    assert not r.warnings


def test_tube_unrolls_to_rectangle():
    R, t, L = 50.0, 3.0, 120.0
    r = unfold(solid(tube(R, t, L)), k_factor=0.5)
    assert r.thickness == pytest.approx(t, abs=1e-6)
    w, h = sorted(r.size)
    assert w == pytest.approx(L, abs=1e-4)
    assert h == pytest.approx(2 * math.pi * (R - t + 0.5 * t), abs=1e-3)


def test_step_round_trip_and_dxf(tmp_path):
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    steps = [("L", 40), ("B", 90, 1.5), ("L", 60), ("B", 90, 1.5), ("L", 40)]
    part = drill(profile_part(steps, 1.6, 100), 0, 30, 50, 10, axis=(1, 0, 0))
    path = str(tmp_path / "part.step")
    w = STEPControl_Writer()
    w.Transfer(part, STEPControl_AsIs)
    w.Write(path)

    model = loader.load(path)
    assert len(model.solids) == 1
    r = unfold(model.solids[0], k_factor=K)
    assert long_side(r) == pytest.approx(flat_length(steps, 1.6, K), abs=1e-3)

    out = str(tmp_path / "flat.dxf")
    dxf_export.save(r, out, part_name="part")

    import ezdxf
    doc = ezdxf.readfile(out)
    msp = doc.modelspace()
    layers = {e.dxf.layer for e in msp}
    assert {"CUT", "BEND"} <= layers
    assert len(msp.query("CIRCLE")) == 1
    assert len(msp.query('LINE[layer=="BEND"]')) == 2


@pytest.mark.parametrize("ext", [".CATPart", ".sldprt", ".prt"])
def test_native_cad_files_explain_how_to_convert(tmp_path, ext):
    p = tmp_path / ("a" + ext)
    p.write_bytes(b"x")
    with pytest.raises(loader.UnsupportedFormat) as err:
        loader.load(str(p))
    assert "STEP" in str(err.value)


def test_tray_with_four_flanges():
    from models import tray
    t, r_in = 1.6, 1.6
    r = unfold(solid(tray(100, 80, 30, t, r_in)), k_factor=K)
    allowance = math.pi / 2 * (r_in + K * t)
    h, w = sorted(r.size)
    assert w == pytest.approx(100 + 2 * (allowance + 30), abs=1e-4)
    assert h == pytest.approx(80 + 2 * (allowance + 30), abs=1e-4)
    assert len(r.bends) == 4
    assert {b.direction for b in r.bends} == {r.bends[0].direction}


# ---------------------------------------------------------------- R 없이 꺾은 모서리

def test_sharp_channel_unfolds_with_zero_radius_bends():
    from models import sharp_channel
    t, k = 3.2, 0.44
    r = unfold(solid(sharp_channel(t=t)), k_factor=k)
    bd = 2 * t * math.tan(math.pi / 4) - math.pi / 2 * k * t       # R0 90° 연신
    w, h = sorted(r.size)
    assert w == pytest.approx(40 + 100 + 40 - 2 * bd, abs=1e-3)
    assert h == pytest.approx(300, abs=1e-6)
    assert len(r.bends) == 2 and all(b.kind == "날카로운 모서리" for b in r.bends)
    assert all(b.deduction == pytest.approx(bd, abs=1e-6) for b in r.bends)
    from hanil_unfold import metrics
    m = metrics.compute(r, 7.85)
    assert m.pierce == 1 and m.blank_area == pytest.approx(w * h, rel=1e-6)
    assert not r.warnings


def test_sharp_hat_mixes_outer_and_inner_corners():
    from models import sharp_hat
    t, k = 2.0, 0.44
    r = unfold(solid(sharp_hat(t=t)), k_factor=k)
    ba = math.pi / 2 * k * t
    bd = 2 * t - ba
    # 바깥 겉면: 윗면 80 + 벽 (40 − t) × 2 + 날개 30 × 2, 볼록 모서리 2곳은 겹치고 오목 2곳은 벌어진다
    expect = 80 + 2 * (40 - t) + 2 * 30 - 2 * bd + 2 * ba
    assert max(r.size) == pytest.approx(expect, abs=1e-3)
    assert sorted(b.direction for b in r.bends) == ["DOWN", "DOWN", "UP", "UP"]


def test_welded_t_joint_is_not_folded_and_warns():
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    base = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 200, 100, 3).Shape()
    rib = BRepPrimAPI_MakeBox(gp_Pnt(0, 48.5, 3), 200, 3, 40).Shape()
    r = unfold(solid(BRepAlgoAPI_Fuse(base, rib).Shape()))
    assert r.thickness == pytest.approx(3.0)
    assert not r.bends
    assert r.coverage == pytest.approx(60000 / 84000, rel=1e-3)
    assert any("부피" in w for w in r.warnings)


def test_surface_only_iges_becomes_solids(tmp_path):
    """곡면만 담긴 IGES (솔리드 없음): 꿰매서 부품마다 솔리드로."""
    from OCP.BRep import BRep_Builder
    from OCP.IGESControl import IGESControl_Writer
    from OCP.Interface import Interface_Static
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS_Compound
    from models import tray, profile_part
    from hanil_unfold import loader

    comp = TopoDS_Compound()
    bld = BRep_Builder()
    bld.MakeCompound(comp)
    parts = [tray(), profile_part([("L", 50), ("B", 90, 2), ("L", 30)], 2.0, 40)]
    for shp in parts:
        e = TopExp_Explorer(shp, TopAbs_FACE)
        while e.More():
            bld.Add(comp, e.Current())     # 솔리드가 아니라 낱개 면으로
            e.Next()
    Interface_Static.SetIVal_s("write.iges.brep.mode", 0)   # 곡면(144/128) 으로 쓰기
    w = IGESControl_Writer("MM", 0)
    w.AddShape(comp)
    w.ComputeModel()
    path = str(tmp_path / "surf.igs")
    assert w.Write(path)
    m = loader.load(path, use_cache=False)
    assert len(m.solids) == 2
    sizes = sorted(round(max(unfold(s).size)) for s in m.solids)
    assert sizes[0] == pytest.approx(round(max(unfold(solid(parts[1])).size)), abs=1)


def test_save_one_part_as_step_and_zip(tmp_path):
    import zipfile
    from models import tray
    from hanil_unfold import loader
    s = solid(tray())
    p = loader.save_step(s, str(tmp_path / "one.stp"))
    z = loader.save_step(s, str(tmp_path / "one.zip"), name="부품 3 / TRAY")
    assert zipfile.ZipFile(z).namelist() == ["부품 3 _ TRAY.stp"]
    assert os.path.getsize(z) < os.path.getsize(p) / 3
    zipfile.ZipFile(z).extractall(tmp_path / "x")
    m = loader.load(str(tmp_path / "x" / "부품 3 _ TRAY.stp"), use_cache=False)
    assert max(unfold(m.solids[0]).size) == pytest.approx(max(unfold(s).size), abs=1e-3)


def test_zip_file(tmp_path):
    import zipfile
    from hanil_unfold import loader
    src = tmp_path / "a.stp"
    src.write_text("ISO-10303-21;\n" + "#1=CARTESIAN_POINT('',(0.,0.,0.));\n" * 2000)
    z = loader.zip_file(str(src))
    assert z.endswith("a.zip") and zipfile.ZipFile(z).namelist() == ["a.stp"]
    assert os.path.getsize(z) < os.path.getsize(src) / 10


def test_nearly_straight_curve_stays_polyline():
    """비스듬히 자른 끝이 절곡부를 지나며 생기는 R 수천 mm 호: 호로 맞추지 않고 폴리라인으로 둔다 (그릴 때 각도 반올림으로 끊겨 보이던 것)."""
    import math
    import numpy as np
    from hanil_unfold.unfolder import Arc, Polyline, _fit_primitives
    R, c = 4400.0, (4556.0, -329.6)
    a0, a1 = math.radians(175.34), math.radians(175.66)
    pts = [(c[0] + R * math.cos(a), c[1] + R * math.sin(a)) for a in np.linspace(a0, a1, 25)]
    out = _fit_primitives([Polyline(pts)])
    assert isinstance(out[0], Polyline)
    # 보통 크기의 호는 여전히 호로
    pts = [(10 + 4 * math.cos(a), 4 + 4 * math.sin(a)) for a in np.linspace(math.radians(270), math.radians(355), 25)]
    out = _fit_primitives([Polyline(pts)])
    assert isinstance(out[0], Arc) and abs(out[0].radius - 4.0) < 1e-6


def test_recognize_trimmed_periodic_bspline_does_not_crash():
    """잘라 낸 주기 B 스플라인 곡면 (관을 B 스플라인으로 저장한 STEP) 을 해석 곡면으로 바꾸려다 OCC 가 죽던 것:
    바탕 곡면으로 바꿔 넘긴다 (캐빈 NOB PIPE)."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.Geom import Geom_CylindricalSurface, Geom_RectangularTrimmedSurface
    from OCP.GeomConvert import GeomConvert
    from OCP.gp import gp_Ax3, gp_Dir, gp_Pnt
    from hanil_unfold import canonical
    cyl = Geom_CylindricalSurface(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 10.0)
    bs = GeomConvert.SurfaceToBSplineSurface_s(Geom_RectangularTrimmedSurface(cyl, 0, 2 * math.pi, 0, 30))
    bs.SetUPeriodic()
    trimmed = Geom_RectangularTrimmedSurface(bs, 0.0, 1.0, 0.01, 1.0) if bs.Bounds()[1] <= 1.0 else \
        Geom_RectangularTrimmedSurface(bs, bs.Bounds()[0], bs.Bounds()[1], bs.Bounds()[2] + 0.2, bs.Bounds()[3])
    face = BRepBuilderAPI_MakeFace(trimmed, 1e-6).Face()
    surf = canonical.recognize(face, 1e-3)            # 죽지 않고 원통이거나 None
    assert surf is None or "Cylindrical" in surf.DynamicType().Name()


def test_near_empty_body_gives_clear_error():
    """원본 CAD 에 남은 깨진 조각 (2.3 × 0.01 × 0.0004 mm) 은 '면 방향' 오류 대신 비어 있다는 말로."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    sliver = BRepPrimAPI_MakeBox(2.3, 0.01, 0.0004).Shape()
    from hanil_unfold.unfolder import UnfoldError
    with pytest.raises(UnfoldError, match="비어 있습니다"):
        unfold(sliver)
