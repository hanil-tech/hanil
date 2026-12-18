"""메시 (STL · OBJ · PLY · 3MF) 와 Blender 형식 열기."""
import math
import os
import zipfile

import numpy as np
import pytest
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.StlAPI import StlAPI_Writer

import models
from hanil_unfold import blenderbridge, loader, meshload, unfolder


def _stl(shape, path, ascii_=False):
    BRepMesh_IncrementalMesh(shape, 0.05, False, 0.3, True)
    w = StlAPI_Writer()
    w.ASCIIMode = ascii_
    w.Write(shape, str(path))
    return str(path)


def _flat_size(result):
    P = np.array(list(unfolder._entity_points(result.entities)))
    return P.max(0) - P.min(0)


def test_faceted_bracket_recovers_bend(tmp_path):
    """절곡 R 을 12 조각 평면으로 그린 ㄱ자 STL → 원통 2 개 (안 · 밖) 되살려 절곡 1 개, R2 · 90°."""
    path = _stl(models.faceted_bracket(), tmp_path / "bracket.stl")
    m = loader.load(path, use_cache=False)
    assert len(m.solids) == 1
    assert "원통" in m.note and "2 곳" in m.note
    solid = m.solids[0]
    assert BRepCheck_Analyzer(solid).IsValid()
    r = unfolder.unfold(solid)
    assert len(r.bends) == 1
    b = r.bends[0]
    assert b.kind == "원통" and abs(b.model_radius - 2.0) < 0.02 and abs(b.angle_deg - 90) < 0.1
    assert abs(_flat_size(r)[1] - 50.0) < 0.05 and abs(b.length - 50.0) < 0.05


@pytest.mark.parametrize("n_seg,slant", [(6, 20.0), (12, -15.0)])
def test_slanted_ends(tmp_path, n_seg, slant):
    """끝을 비스듬히 자른 띠도 원통으로 (옆선은 원통 위 곡선)."""
    path = _stl(models.faceted_bracket(n_seg=n_seg, slant_deg=slant), tmp_path / "s.stl", ascii_=True)
    parts, scale, n_cyl = meshload.brep_parts(path)
    assert n_cyl == 2 and scale == 1.0 and parts[0][2] is True
    assert BRepCheck_Analyzer(parts[0][1]).IsValid()
    r = unfolder.unfold(parts[0][1])
    assert len(r.bends) == 1 and abs(r.bends[0].model_radius - 2.0) < 0.02


def test_sharp_mesh_unfolds_as_sharp_bends(tmp_path):
    path = _stl(models.sharp_channel(), tmp_path / "c.stl")
    m = loader.load(path, use_cache=False)
    r = unfolder.unfold(m.solids[0])
    assert len(r.bends) == 2 and all(b.kind == "날카로운 모서리" for b in r.bends)
    assert np.allclose(_flat_size(r), _flat_size(unfolder.unfold(models.sharp_channel())), atol=0.05)


def _obj_from_stl(stl, obj, names, scale=1.0, offsets=((0, 0, 0),)):
    ((_, V, F),), _ = meshload.read_mesh(stl)
    base = 0
    with open(obj, "w") as f:
        for name, off in zip(names, offsets):
            f.write(f"o {name}\n")
            for p in V * scale + np.array(off) * scale:
                f.write(f"v {p[0]:.6f} {p[1]:.6f} {p[2]:.6f}\n")
            for a, b, c in F + 1 + base:
                f.write(f"f {a}//{a} {b}//{b} {c}//{c}\n")
            base += len(V)
    return str(obj)


def test_obj_objects_and_meter_units(tmp_path):
    """OBJ 의 o 이름이 부품 이름이 되고, m 단위 (Blender 기본) 로 그린 파일은 1000 배로 연다."""
    stl = _stl(models.faceted_bracket(), tmp_path / "b.stl")
    obj = _obj_from_stl(stl, tmp_path / "two.obj", ["브라켓A", "브라켓B"], scale=0.001, offsets=((0, 0, 0), (200, 0, 0)))
    m = loader.load(obj, use_cache=False)
    assert m.names == ["브라켓A", "브라켓B"]
    assert "1000 배" in m.note
    r = unfolder.unfold(m.solids[1])
    assert len(r.bends) == 1 and abs(r.bends[0].model_radius - 2.0) < 0.02


def test_open_mesh_is_thickened(tmp_path):
    """두께 없이 그린 판 (열린 메시): 가운데 면으로 보고 판 두께를 준다 (surface_t) → 전개 가능."""
    # ㄱ자 가운데 면: 수평 60, R 3 (가운데), 수직 30, 폭 50 — 조각 8 개
    pts = [(-60.0, 0.0), (0.0, 0.0)]
    rm = 3.0
    for k in range(1, 8):
        a = -math.pi / 2 + math.pi / 2 * k / 8
        pts.append((rm * math.cos(a), rm + rm * math.sin(a)))
    pts += [(rm, rm), (rm, 30.0)]
    V, F = [], []
    for i, (x, y) in enumerate(pts):
        V += [(x, y, 0.0), (x, y, 50.0)]
        if i:
            a, b, c, d = 2 * i - 2, 2 * i - 1, 2 * i, 2 * i + 1
            F += [(a, c, b), (b, c, d)]
    obj = tmp_path / "open.obj"
    with open(obj, "w") as f:
        f.write("o 판\n")
        for p in V:
            f.write("v %.4f %.4f %.4f\n" % p)
        for a, b, c in F:
            f.write(f"f {a + 1} {b + 1} {c + 1}\n")
    m = loader.load(str(obj), use_cache=False, sheet_thickness=2.0)
    assert m.surface_t == 2.0 and len(m.solids) >= 1
    r = unfolder.unfold(m.solids[0], thickness=2.0)
    assert len(r.bends) == 1 and abs(r.bends[0].angle_deg - 90) < 0.5


def test_ply_and_3mf_readers(tmp_path):
    stl = _stl(models.faceted_bracket(), tmp_path / "b.stl")
    ((_, V, F),), _ = meshload.read_mesh(stl)
    # PLY (ascii)
    ply = tmp_path / "b.ply"
    with open(ply, "w") as f:
        f.write(f"ply\nformat ascii 1.0\nelement vertex {len(V)}\nproperty float x\nproperty float y\nproperty float z\n"
                f"element face {len(F)}\nproperty list uchar int vertex_indices\nend_header\n")
        for p in V:
            f.write("%.5f %.5f %.5f\n" % tuple(p))
        for t in F:
            f.write("3 %d %d %d\n" % tuple(t))
    ((_, V2, F2),), _ = meshload.read_mesh(str(ply))
    assert len(V2) == len(V) and len(F2) == len(F)
    # 3MF (단위 cm → 10 배)
    xml = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<model unit="centimeter" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">',
           '<resources><object id="1" name="케이스" type="model"><mesh><vertices>']
    xml += [f'<vertex x="{p[0]:.5f}" y="{p[1]:.5f}" z="{p[2]:.5f}"/>' for p in V]
    xml += ['</vertices><triangles>'] + [f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in F]
    xml += ['</triangles></mesh></object></resources><build><item objectid="1"/></build></model>']
    p3 = tmp_path / "b.3mf"
    with zipfile.ZipFile(p3, "w") as z:
        z.writestr("3D/3dmodel.model", "\n".join(xml))
    parts, scale = meshload.read_mesh(str(p3))
    assert scale == 10.0 and parts[0][0] == "케이스" and len(parts[0][2]) == len(F)


def test_blender_file_without_blender(tmp_path, monkeypatch):
    """Blender 가 없으면 설치 · 내보내기 안내와 함께 UnsupportedFormat (앱이 위치 고르기 단추를 보인다)."""
    monkeypatch.setattr(blenderbridge, "find_blender", lambda *_: "")
    monkeypatch.setattr(blenderbridge, "USER_BLENDER", "")
    p = tmp_path / "part.blend"
    p.write_bytes(b"BLENDER")
    with pytest.raises(loader.UnsupportedFormat) as ei:
        loader.load(str(p), use_cache=False)
    assert "Blender" in str(ei.value) and "STL" in str(ei.value)
    assert ".fbx" in blenderbridge.BLENDER_EXTENSIONS and blenderbridge.is_blender_file("a.FBX")
    compile(blenderbridge._SCRIPT, "blender_script", "exec")     # Blender 안에서 돌 스크립트 문법


def test_app_filter_lists_mesh_formats():
    from hanil_unfold.app import OPEN_FILTER
    assert "*.blend" in OPEN_FILTER and "*.stl" in OPEN_FILTER and "*.3mf" in OPEN_FILTER
