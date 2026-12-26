"""Blender 없이 바로 읽는 3D 형식 (DAE · X3D · WRL · IV · AMF · 3DS · 3DXML · USDA · FBX 텍스트)."""
import struct
import zipfile

import numpy as np
import pytest
from OCP.BRepMesh import BRepMesh_IncrementalMesh

import models
from hanil_unfold import loader, meshformats, meshload, unfolder


@pytest.fixture(scope="module")
def tri():
    """ㄱ자 절곡 브래킷 (R2 · 90° · 12 조각) 삼각형 — Z 위 좌표 (mm)."""
    shape = models.faceted_bracket()
    BRepMesh_IncrementalMesh(shape, 0.05, False, 0.3, True)
    V, F = meshload._triangles_of(shape)
    return V, F


def _yup(V):
    """Z 위 (mm) → Y 위: 파서가 거꾸로 되돌리는지 보려고 내보낼 때 돌려 둔다."""
    return np.column_stack([V[:, 0], V[:, 2], -V[:, 1]])


def _check(path, scale_hint=None):
    parts, scale = meshload.read_mesh(str(path))
    assert len(parts) == 1
    name, V, F = parts[0]
    m = loader.load(str(path), use_cache=False)
    assert len(m.solids) == 1
    r = unfolder.unfold(m.solids[0])
    assert len(r.bends) == 1
    b = r.bends[0]
    assert b.kind == "원통" and abs(b.model_radius - 2.0) < 0.05 and abs(b.angle_deg - 90) < 0.2
    assert abs(r.thickness - 2.0) < 0.05
    return m


def test_collada(tmp_path, tri):
    V, F = tri
    Vy = _yup(V) / 1000.0                        # Y 위 · m 단위 (unit meter=1)
    pos = " ".join(f"{x:.6f}" for x in Vy.ravel())
    p = " ".join(str(i) for i in F.ravel())
    xml = f"""<?xml version="1.0"?>
<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1">
 <asset><unit name="meter" meter="1"/><up_axis>Y_UP</up_axis></asset>
 <library_geometries><geometry id="g1" name="bracket"><mesh>
  <source id="pos"><float_array id="pa" count="{Vy.size}">{pos}</float_array>
   <technique_common><accessor source="#pa" count="{len(Vy)}" stride="3"><param name="X" type="float"/><param name="Y" type="float"/><param name="Z" type="float"/></accessor></technique_common></source>
  <vertices id="vx"><input semantic="POSITION" source="#pos"/></vertices>
  <triangles count="{len(F)}"><input semantic="VERTEX" source="#vx" offset="0"/><p>{p}</p></triangles>
 </mesh></geometry></library_geometries>
 <library_visual_scenes><visual_scene id="s"><node id="n" name="BRKT"><matrix>1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1</matrix><instance_geometry url="#g1"/></node></visual_scene></library_visual_scenes>
 <scene><instance_visual_scene url="#s"/></scene>
</COLLADA>"""
    path = tmp_path / "b.dae"
    path.write_text(xml, encoding="utf-8")
    m = _check(path)
    assert m.names[0] == "b"                    # 부품 하나면 파일 이름


def test_collada_polylist_with_transform(tmp_path, tri):
    V, F = tri
    Vy = _yup(V) * 0.1                            # cm 단위 → unit meter=0.01
    pos = " ".join(f"{x:.6f}" for x in Vy.ravel())
    p = " ".join(str(i) for i in F.ravel())
    vc = " ".join("3" for _ in F)
    xml = f"""<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1">
 <asset><unit meter="0.01"/><up_axis>Y_UP</up_axis></asset>
 <library_geometries><geometry id="g1"><mesh>
  <source id="pos"><float_array id="pa" count="{Vy.size}">{pos}</float_array></source>
  <vertices id="vx"><input semantic="POSITION" source="#pos"/></vertices>
  <polylist count="{len(F)}"><input semantic="VERTEX" source="#vx" offset="0"/><vcount>{vc}</vcount><p>{p}</p></polylist>
 </mesh></geometry></library_geometries>
 <library_visual_scenes><visual_scene id="s"><node><translate>10 0 0</translate><instance_geometry url="#g1"/></node></visual_scene></library_visual_scenes>
</COLLADA>"""
    path = tmp_path / "b2.dae"
    path.write_text(xml, encoding="utf-8")
    _check(path)


def test_x3d(tmp_path, tri):
    V, F = tri
    Vy = _yup(V)
    pts = " ".join(f"{x:.4f}" for x in Vy.ravel())
    idx = " ".join(f"{a} {b} {c} -1" for a, b, c in F)
    xml = f"""<?xml version="1.0"?><X3D profile="Interchange" version="3.3"><Scene>
<Transform DEF="Bracket" translation="0 0 0"><Shape><IndexedFaceSet coordIndex="{idx}"><Coordinate point="{pts}"/></IndexedFaceSet></Shape></Transform>
</Scene></X3D>"""
    path = tmp_path / "b.x3d"
    path.write_text(xml, encoding="utf-8")
    _check(path)


def test_vrml2(tmp_path, tri):
    V, F = tri
    Vy = _yup(V)
    pts = ",\n".join(f"{x:.4f} {y:.4f} {z:.4f}" for x, y, z in Vy)
    idx = ",\n".join(f"{a}, {b}, {c}, -1" for a, b, c in F)
    txt = f"""#VRML V2.0 utf8
# 시험용 브래킷
DEF Bracket Transform {{
  translation 0 0 0
  children [
    Shape {{
      appearance Appearance {{ material Material {{ diffuseColor 0.8 0.8 0.8 }} }}
      geometry IndexedFaceSet {{
        coord DEF C Coordinate {{ point [ {pts} ] }}
        coordIndex [ {idx} ]
        solid FALSE
      }}
    }}
  ]
}}
"""
    path = tmp_path / "b.wrl"
    path.write_text(txt, encoding="utf-8")
    _check(path)


def test_vrml1_inventor(tmp_path, tri):
    V, F = tri
    Vy = _yup(V)
    pts = ",\n".join(f"{x:.4f} {y:.4f} {z:.4f}" for x, y, z in Vy)
    idx = ",\n".join(f"{a}, {b}, {c}, -1" for a, b, c in F)
    txt = f"""#Inventor V2.1 ascii
Separator {{
  Material {{ diffuseColor 0.5 0.5 0.5 }}
  Coordinate3 {{ point [ {pts} ] }}
  IndexedFaceSet {{ coordIndex [ {idx} ] }}
}}
"""
    path = tmp_path / "b.iv"
    path.write_text(txt, encoding="utf-8")
    _check(path)


def test_amf(tmp_path, tri):
    V, F = tri
    verts = "".join(f"<vertex><coordinates><x>{x:.4f}</x><y>{y:.4f}</y><z>{z:.4f}</z></coordinates></vertex>" for x, y, z in V / 10)
    tris = "".join(f"<triangle><v1>{a}</v1><v2>{b}</v2><v3>{c}</v3></triangle>" for a, b, c in F)
    xml = f'<?xml version="1.0"?><amf unit="centimeter"><object id="1"><mesh><vertices>{verts}</vertices><volume>{tris}</volume></mesh></object></amf>'
    path = tmp_path / "b.amf"
    path.write_text(xml, encoding="utf-8")
    _check(path)


def _chunk(cid, payload):
    return struct.pack("<HI", cid, 6 + len(payload)) + payload


def test_3ds(tmp_path, tri):
    V, F = tri
    vb = struct.pack("<H", len(V)) + V.astype("<f4").tobytes()
    fb = struct.pack("<H", len(F)) + np.hstack([F, np.zeros((len(F), 1), dtype=np.int64)]).astype("<u2").tobytes()
    mesh = _chunk(0x4100, _chunk(0x4110, vb) + _chunk(0x4120, fb))
    obj = _chunk(0x4000, b"BRKT\0" + mesh)
    data = _chunk(0x4D4D, _chunk(0x0002, struct.pack("<I", 3)) + _chunk(0x3D3D, obj))
    path = tmp_path / "b.3ds"
    path.write_bytes(data)
    _check(path)


def test_3dxml_tessellated(tmp_path, tri):
    V, F = tri
    pos = " ".join(f"{x:.4f} {y:.4f} {z:.4f}" if False else f"{x:.4f}" for x in V.ravel())
    strips = ",".join(f"{a} {b} {c}" for a, b, c in F)      # 삼각형 하나짜리 스트립 = 삼각형
    rep = f"""<?xml version="1.0"?>
<XMLRepresentation xmlns="http://www.3ds.com/xsd/3DXML" version="1.2">
 <Root id="1" xsi:type="BagRepType" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <Rep id="2" xsi:type="PolygonalRepType">
   <Faces><Face id="3" strips="{strips}"/></Faces>
   <VertexBuffer><Positions>{pos}</Positions></VertexBuffer>
  </Rep>
 </Root>
</XMLRepresentation>"""
    path = tmp_path / "b.3dxml"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Manifest.xml", '<?xml version="1.0"?><Manifest><Root>b.3dxml</Root></Manifest>')
        z.writestr("b.3dxml", '<Model_3dxml xmlns="http://www.3ds.com/xsd/3DXML"/>')
        z.writestr("BRKT.3DRep", rep)
    _check(path)


def test_usda_and_usdz(tmp_path, tri):
    V, F = tri
    Vy = _yup(V) / 10.0                           # cm (metersPerUnit 0.01)
    pts = ", ".join(f"({x:.5f}, {y:.5f}, {z:.5f})" for x, y, z in Vy)
    idx = ", ".join(str(i) for i in F.ravel())
    cnt = ", ".join("3" for _ in F)
    txt = f"""#usda 1.0
(
    metersPerUnit = 0.01
    upAxis = "Y"
)
def Xform "Root"
{{
    def Mesh "Bracket"
    {{
        int[] faceVertexCounts = [{cnt}]
        int[] faceVertexIndices = [{idx}]
        point3f[] points = [{pts}]
    }}
}}
"""
    path = tmp_path / "b.usda"
    path.write_text(txt, encoding="utf-8")
    _check(path)
    zpath = tmp_path / "b.usdz"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_STORED) as z:
        z.writestr("b.usda", txt)
    _check(zpath)


def test_fbx_ascii(tmp_path, tri):
    V, F = tri
    Vy = _yup(V) / 10.0                           # cm (UnitScaleFactor 1)
    verts = ",".join(f"{x:.5f}" for x in Vy.ravel())
    idx = ",".join(f"{a},{b},{-c - 1}" for a, b, c in F)
    txt = f"""; FBX 7.4.0 project file
FBXHeaderExtension:  {{
    FBXHeaderVersion: 1003
}}
GlobalSettings:  {{
    Version: 1000
    Properties70:  {{
        P: "UpAxis", "int", "Integer", "",1
        P: "UnitScaleFactor", "double", "Number", "",1
    }}
}}
Objects:  {{
    Geometry: 1234, "Geometry::Bracket", "Mesh" {{
        Vertices: *{Vy.size} {{
            a: {verts}
        }}
        PolygonVertexIndex: *{F.size} {{
            a: {idx}
        }}
        GeometryVersion: 124
    }}
}}
"""
    path = tmp_path / "b.fbx"
    path.write_text(txt, encoding="utf-8")
    _check(path)


def test_binary_fbx_goes_to_blender(tmp_path, monkeypatch):
    path = tmp_path / "bin.fbx"
    path.write_bytes(b"Kaydara FBX Binary  \x00\x1a\x00" + b"\0" * 64)
    monkeypatch.setattr("hanil_unfold.blenderbridge.find_blender", lambda *a, **k: None)
    monkeypatch.setattr("hanil_unfold.blenderbridge.USER_BLENDER", "")
    with pytest.raises(loader.UnsupportedFormat, match="Blender"):
        loader.load(str(path), use_cache=False)


def test_extensions_listed():
    for ext in meshformats.NATIVE_EXTENSIONS:
        assert ext in loader.SUPPORTED_EXTENSIONS
    from hanil_unfold import app
    for ext in (".dae", ".x3d", ".wrl", ".amf", ".3ds", ".3dxml", ".usda", ".fbx", ".iv"):
        assert f"*{ext}" in app.MESH_GLOB
