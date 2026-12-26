"""메시 파일 (STL · OBJ · PLY · glTF/GLB · 3MF · OFF · DAE · X3D · WRL · AMF · 3DS · 3DXML · USDA · FBX 텍스트) → 판금 솔리드.

Blender 같은 모델링 프로그램은 면을 삼각형 그물 (메시) 로만 저장한다. 그대로는 평면 · 원통을 모르니
전개할 수 없어, 여기서 되살린다:
  1. 삼각형을 꼭짓점 공유 B-rep 껍질로 만들고 (BRepBuilderAPI_MakeShapeOnMesh)
  2. 같은 평면의 삼각형을 한 면으로 합친 다음 (ShapeUpgrade_UnifySameDomain)
  3. 절곡 R 이 잘게 쪼개진 띠 (좁은 평면이 같은 각으로 연달아 꺾임) 를 찾아 원통면 하나로 바꾼다.
     → 전개기가 보통 STEP 처럼 절곡 R · 각도 · 전개 길이를 계산한다.
닫힌 껍질은 솔리드로, 열린 껍질 (두께 없이 그린 판) 은 loader 가 두께를 줘 솔리드로 만든다.

단위: STL · OBJ · PLY 에는 단위가 없다. Blender 기본은 m 라, 부품 크기가 3 보다 작으면 m 로 보고 1000 배.
"""
from __future__ import annotations

import math
import os
import re
import struct
import zipfile

import numpy as np
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeSolid,
                                BRepBuilderAPI_MakeWire)
from OCP.BRepGProp import BRepGProp
from OCP.BRepLib import BRepLib
from OCP.BRepTools import BRepTools_ReShape
from OCP.GC import GC_MakeArcOfCircle
from OCP.Geom import Geom_CylindricalSurface
from OCP.GeomAbs import GeomAbs_Line, GeomAbs_Plane
from OCP.gp import gp_Ax3, gp_Dir, gp_Pnt
from OCP.GProp import GProp_GProps
from OCP.Poly import Poly_Triangle, Poly_Triangulation
from OCP.ShapeFix import ShapeFix_Face, ShapeFix_Shape, ShapeFix_Solid
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_FORWARD, TopAbs_SHELL
from OCP.TopExp import TopExp, TopExp_Explorer
from OCP.TopoDS import TopoDS, TopoDS_Compound, TopoDS_Shape
from OCP.collections import (IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher as _E2F,
                             IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as _ShapeMap)

from .meshformats import NATIVE_EXTENSIONS, FormatError, read_native  # noqa: E402

MESH_EXTENSIONS = (".stl", ".obj", ".ply", ".glb", ".gltf", ".3mf", ".off") + NATIVE_EXTENSIONS
MAX_TRIANGLES = 250_000          # 이보다 많으면 (조각 · 스캔 데이터) 판금이 아니라고 보고 거절
WELD_TOL = 1e-4                  # 같은 점으로 볼 거리 (mm)
METER_IF_SMALLER_THAN = 3.0      # 부품 전체 크기가 이보다 작으면 단위가 m (3 mm 짜리 판금 부품은 없다)

# 원통 되살리기
FACET_MIN_DEG, FACET_MAX_DEG = 0.3, 45.0   # 띠 조각 사이 꺾임각 범위 (더 크면 진짜 절곡 모서리)
AXIS_TOL_DEG = 1.0                         # 띠 모서리가 평행하다고 볼 각
CIRCLE_TOL_RATIO = 0.02                    # 원 맞춤 오차 허용 (R 의 비율, 최소 0.02 mm)


class MeshError(Exception):
    pass


# ----------------------------------------------------------------------------------------------- 읽기
def read_mesh(path: str) -> tuple[list, float | None]:
    """[(이름, V[n,3], F[m,3])], 파일에 정해진 단위 배율 (mm 로) 또는 None (단위 없음 → 짐작)."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".stl":
        return _read_stl(path), None
    if ext == ".obj":
        return _read_obj(path), None
    if ext == ".ply":
        return _read_ply(path), None
    if ext == ".off":
        return _read_off(path), None
    if ext == ".3mf":
        return _read_3mf(path)
    if ext in (".glb", ".gltf"):
        return _read_gltf(path), 1000.0          # glTF 는 m 가 규격
    if ext in NATIVE_EXTENSIONS:
        # Collada · X3D · VRML · AMF · 3DS · 3DXML · USD(텍스트) · FBX(텍스트): 자체 파서
        try:
            return read_native(path)
        except FormatError as e:
            raise MeshError(str(e)) from e
    raise MeshError(f"메시 형식이 아닙니다: {ext}")


def _read_stl(path):
    with open(path, "rb") as f:
        head = f.read(84)
    is_ascii = head[:5].lower() == b"solid" and not _binary_stl_size_ok(path, head)
    if is_ascii:
        txt = open(path, "r", encoding="utf-8", errors="replace").read()
        parts = []
        for m in re.finditer(r"solid\s*([^\n]*)\n(.*?)endsolid", txt, re.S):
            name = m.group(1).strip() or ""
            nums = re.findall(r"vertex\s+(\S+)\s+(\S+)\s+(\S+)", m.group(2))
            if not nums:
                continue
            V = np.array(nums, dtype=float)
            F = np.arange(len(V)).reshape(-1, 3)
            parts.append((name, V, F))
        if not parts:
            raise MeshError("STL 안에 삼각형이 없습니다")
        return parts
    with open(path, "rb") as f:
        f.seek(80)
        n = struct.unpack("<I", f.read(4))[0]
        rec = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
        data = np.fromfile(f, dtype=rec, count=n)
    V = data["v"].reshape(-1, 3).astype(float)
    F = np.arange(len(V)).reshape(-1, 3)
    return [("", V, F)]


def _binary_stl_size_ok(path, head):
    if len(head) < 84:
        return False
    n = struct.unpack("<I", head[80:84])[0]
    return os.path.getsize(path) == 84 + 50 * n


def _read_obj(path):
    parts, V = [], []
    cur_name, cur_F = "", []

    def flush():
        if cur_F:
            parts.append((cur_name, cur_F[:]))
        cur_F.clear()

    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("v "):
                V.append([float(x) for x in line.split()[1:4]])
            elif line.startswith("f "):
                idx = []
                for tok in line.split()[1:]:
                    i = int(tok.split("/")[0])
                    idx.append(i - 1 if i > 0 else len(V) + i)
                for k in range(1, len(idx) - 1):          # 다각형 → 부채꼴 삼각형
                    cur_F.append((idx[0], idx[k], idx[k + 1]))
            elif line.startswith(("o ", "g ")):
                flush()
                cur_name = line[2:].strip()
    flush()
    if not parts:
        raise MeshError("OBJ 안에 면 (f) 이 없습니다")
    V = np.array(V, dtype=float)
    out = []
    for name, F in parts:
        F = np.array(F, dtype=np.int64)
        used, inv = np.unique(F.ravel(), return_inverse=True)
        out.append((name, V[used], inv.reshape(F.shape)))
    return out


def _read_ply(path):
    with open(path, "rb") as f:
        header = []
        while True:
            line = f.readline()
            if not line:
                raise MeshError("PLY 머리글이 끝나지 않습니다")
            header.append(line.decode("ascii", "replace").strip())
            if header[-1] == "end_header":
                break
        fmt = next(h.split()[1] for h in header if h.startswith("format"))
        elements, cur = [], None
        for h in header:
            t = h.split()
            if t[0] == "element":
                cur = [t[1], int(t[2]), []]
                elements.append(cur)
            elif t[0] == "property" and cur is not None:
                cur[2].append(t[1:])
        tmap = {"char": "i1", "uchar": "u1", "int8": "i1", "uint8": "u1", "short": "i2", "ushort": "u2",
                "int16": "i2", "uint16": "u2", "int": "i4", "uint": "u4", "int32": "i4", "uint32": "u4",
                "float": "f4", "float32": "f4", "double": "f8", "float64": "f8"}
        endian = "<" if fmt == "binary_little_endian" else ">"
        V, F = None, []
        for name, count, props in elements:
            if fmt == "ascii":
                rows = [f.readline().split() for _ in range(count)]
                if name == "vertex":
                    ix = [i for i, p in enumerate(props) if p[-1] in ("x", "y", "z")]
                    V = np.array([[float(r[i]) for i in ix] for r in rows], dtype=float)
                elif name == "face":
                    for r in rows:
                        n = int(r[0])
                        idx = [int(x) for x in r[1:1 + n]]
                        F += [(idx[0], idx[k], idx[k + 1]) for k in range(1, n - 1)]
            else:
                if name == "vertex":
                    dt = np.dtype([(p[-1], endian + tmap[p[0]]) for p in props])
                    data = np.frombuffer(f.read(dt.itemsize * count), dtype=dt)
                    V = np.stack([data["x"], data["y"], data["z"]], axis=1).astype(float)
                elif name == "face":
                    lst = next(p for p in props if p[0] == "list")
                    cdt, idt = np.dtype(endian + tmap[lst[1]]), np.dtype(endian + tmap[lst[2]])
                    for _ in range(count):
                        n = int(np.frombuffer(f.read(cdt.itemsize), dtype=cdt)[0])
                        idx = np.frombuffer(f.read(idt.itemsize * n), dtype=idt).astype(int)
                        F += [(idx[0], idx[k], idx[k + 1]) for k in range(1, n - 1)]
                else:                                    # 다른 요소 (edge …) 는 건너뜀
                    size = 0
                    for p in props:
                        if p[0] == "list":
                            raise MeshError("PLY 의 알 수 없는 목록 요소")
                        size += np.dtype(tmap[p[0]]).itemsize
                    f.read(size * count)
    if V is None or not F:
        raise MeshError("PLY 안에 꼭짓점 · 면이 없습니다")
    return [("", V, np.array(F, dtype=np.int64))]


def _read_off(path):
    toks = open(path, "r", encoding="utf-8", errors="replace").read().split()
    if toks[0].upper().startswith("OFF"):
        toks = toks[1:]
    nv, nf = int(toks[0]), int(toks[1])
    pos = 3
    V = np.array(toks[pos:pos + 3 * nv], dtype=float).reshape(nv, 3)
    pos += 3 * nv
    F = []
    for _ in range(nf):
        n = int(toks[pos])
        idx = [int(x) for x in toks[pos + 1:pos + 1 + n]]
        pos += 1 + n
        F += [(idx[0], idx[k], idx[k + 1]) for k in range(1, n - 1)]
    return [("", V, np.array(F, dtype=np.int64))]


def _read_3mf(path):
    import xml.etree.ElementTree as ET
    units = {"micron": 0.001, "millimeter": 1.0, "centimeter": 10.0, "inch": 25.4, "foot": 304.8, "meter": 1000.0}
    parts, scale = [], 1.0
    with zipfile.ZipFile(path) as z:
        models = [n for n in z.namelist() if n.lower().endswith(".model")]
        if not models:
            raise MeshError("3MF 안에 3D 모델이 없습니다")
        for mname in models:
            root = ET.fromstring(z.read(mname))
            ns = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""
            scale = units.get(root.get("unit", "millimeter"), 1.0)
            objs = {}
            for o in root.iter(ns + "object"):
                mesh = o.find(ns + "mesh")
                if mesh is None:
                    continue
                V = np.array([[float(v.get("x")), float(v.get("y")), float(v.get("z"))]
                              for v in mesh.iter(ns + "vertex")], dtype=float)
                F = np.array([[int(t.get("v1")), int(t.get("v2")), int(t.get("v3"))]
                              for t in mesh.iter(ns + "triangle")], dtype=np.int64)
                if len(F):
                    objs[o.get("id")] = (o.get("name") or "", V, F)
            items = list(root.iter(ns + "item"))
            if not items:
                parts += objs.values()
            for it in items:
                ob = objs.get(it.get("objectid"))
                if ob is None:
                    continue
                name, V, F = ob
                tr = it.get("transform")
                if tr:
                    m = np.array(tr.split(), dtype=float).reshape(4, 3)
                    V = V @ m[:3] + m[3]
                parts.append((name, V, F))
    if not parts:
        raise MeshError("3MF 안에 삼각형 메시가 없습니다")
    return parts, scale


def _read_gltf(path):
    from OCP.Message import Message_ProgressRange
    from OCP.RWGltf import RWGltf_CafReader
    from OCP.TCollection import TCollection_AsciiString, TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopLoc import TopLoc_Location
    from OCP.XCAFDoc import XCAFDoc_DocumentTool
    from OCP.collections import Sequence_TDF_Label

    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    rd = RWGltf_CafReader()
    rd.SetDocument(doc)
    rd.SetDoublePrecision(True)
    if not rd.Perform(TCollection_AsciiString(path), Message_ProgressRange()):
        raise MeshError("glTF 를 읽지 못했습니다")
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    labels = Sequence_TDF_Label()
    st.GetFreeShapes(labels)
    parts = []
    for i in range(1, labels.Length() + 1):
        lab = labels.Value(i)
        shape = st.GetShape_s(lab)
        nm = TDataStd_Name()
        name = str(nm.Get().ToExtString()) if lab.FindAttribute(TDataStd_Name.GetID_s(), nm) else ""
        V, F = _triangles_of(shape)
        if len(F):
            parts.append((name, V, F))
    if not parts:
        raise MeshError("glTF 안에 삼각형 메시가 없습니다")
    return parts


def _triangles_of(shape):
    """OCC 형상에 든 삼각 분할을 모아 (V, F) 로."""
    from OCP.TopLoc import TopLoc_Location
    Vs, Fs, base = [], [], 0
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = TopoDS.Face(exp.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        exp.Next()
        if tri is None:
            continue
        trsf = loc.Transformation()
        n = tri.NbNodes()
        pts = np.empty((n, 3))
        for k in range(1, n + 1):
            p = tri.Node(k).Transformed(trsf)
            pts[k - 1] = (p.X(), p.Y(), p.Z())
        m = tri.NbTriangles()
        tris = np.empty((m, 3), dtype=np.int64)
        rev = face.Orientation() != TopAbs_FORWARD
        for k in range(1, m + 1):
            t = tri.Triangle(k)
            a, b, c = t.Value(1), t.Value(2), t.Value(3)
            tris[k - 1] = (a, c, b) if rev else (a, b, c)
        Vs.append(pts)
        Fs.append(tris - 1 + base)
        base += n
    if not Vs:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)
    return np.vstack(Vs), np.vstack(Fs)


# ----------------------------------------------------------------------------------------------- 정리
def weld(V, F, tol=WELD_TOL):
    """겹친 꼭짓점을 합치고, 찌그러진 (점 · 선) 삼각형을 뺀다."""
    key = np.round(V / tol).astype(np.int64)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    V2 = V[first]
    F2 = inv.reshape(-1)[F]
    ok = (F2[:, 0] != F2[:, 1]) & (F2[:, 1] != F2[:, 2]) & (F2[:, 0] != F2[:, 2])
    F2 = F2[ok]
    a = np.cross(V2[F2[:, 1]] - V2[F2[:, 0]], V2[F2[:, 2]] - V2[F2[:, 0]])
    F2 = F2[np.linalg.norm(a, axis=1) > tol * tol]
    return V2, F2


def components(V, F):
    """꼭짓점을 같이 쓰는 삼각형끼리 묶는다 → [(V_i, F_i)]."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    n = len(V)
    rows = np.concatenate([F[:, 0], F[:, 1], F[:, 2]])
    cols = np.concatenate([F[:, 1], F[:, 2], F[:, 0]])
    g = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n))
    k, lab = connected_components(g, directed=False)
    out = []
    for c in range(k):
        sel = lab[F[:, 0]] == c
        if not sel.any():
            continue
        Fc = F[sel]
        used, inv = np.unique(Fc.ravel(), return_inverse=True)
        out.append((V[used], inv.reshape(Fc.shape)))
    return out


def guess_scale(parts) -> float:
    """단위 없는 파일의 배율: 부품들의 크기가 METER_IF_SMALLER_THAN (mm 로는 있을 수 없이 작음) 보다 작으면 m 로 보고 1000."""
    sizes = [float((V.max(axis=0) - V.min(axis=0)).max()) for _, V, _ in parts if len(V)]
    return 1000.0 if sizes and float(np.median(sizes)) < METER_IF_SMALLER_THAN else 1.0


# ----------------------------------------------------------------------------------------------- B-rep
def shell_from_triangles(V, F) -> TopoDS_Shape:
    """삼각형 → 모서리 · 꼭짓점을 함께 쓰는 (꿰맨) 껍질. 모든 모서리에 삼각형이 둘이면 닫힘 표시."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.gp import gp_Pln, gp_Vec
    from OCP.TopoDS import TopoDS_Shell, TopoDS_Wire
    from OCP.TopAbs import TopAbs_REVERSED

    verts = [BRepBuilderAPI_MakeVertex(gp_Pnt(float(x), float(y), float(z))).Vertex() for x, y, z in V]
    pairs = np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1)
    uniq, inv, counts = np.unique(pairs, axis=0, return_inverse=True, return_counts=True)
    inv = inv.reshape(-1)
    edges = []
    for a, b in uniq:
        mk = BRepBuilderAPI_MakeEdge(verts[int(a)], verts[int(b)])
        edges.append(mk.Edge())
    n = len(F)
    e_of = (inv[:n], inv[n:2 * n], inv[2 * n:])        # 삼각형별 (ij, jk, ki) 모서리 번호
    bld = BRep_Builder()
    shell = TopoDS_Shell()
    bld.MakeShell(shell)
    N = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    for t in range(n):
        i, j, k = (int(x) for x in F[t])
        wire = TopoDS_Wire()
        bld.MakeWire(wire)
        for a, b, ek in ((i, j, e_of[0][t]), (j, k, e_of[1][t]), (k, i, e_of[2][t])):
            e = edges[int(ek)]
            bld.Add(wire, e if a < b else e.Oriented(TopAbs_REVERSED))
        wire.Closed(True)
        nx, ny, nz = N[t]
        pln = gp_Pln(gp_Pnt(*map(float, V[i])), gp_Dir(float(nx), float(ny), float(nz)))
        mk = BRepBuilderAPI_MakeFace(pln, wire, True)
        if not mk.IsDone():
            raise MeshError("삼각형을 면으로 만들지 못했습니다")
        bld.Add(shell, mk.Face())
    shell.Closed(bool((counts == 2).all()))
    return shell


def unify(shape, angle_deg=0.5):
    u = ShapeUpgrade_UnifySameDomain(shape, True, True, False)
    u.SetAngularTolerance(math.radians(angle_deg))
    u.SetLinearTolerance(1e-3)
    u.Build()
    return u.Shape()


def _faces(shape):
    m = _ShapeMap()
    TopExp.MapShapes_s(shape, TopAbs_FACE, m)
    return [TopoDS.Face(m.FindKey(i)) for i in range(1, m.Extent() + 1)]


def _edges_of(face):
    m = _ShapeMap()
    TopExp.MapShapes_s(face, TopAbs_EDGE, m)
    return [TopoDS.Edge(m.FindKey(i)) for i in range(1, m.Extent() + 1)]


def _p(pnt):
    return np.array((pnt.X(), pnt.Y(), pnt.Z()))


def _face_normal(face):
    """면의 진짜 (FORWARD) 평면 법선. 평면이 아니면 None."""
    ad = BRepAdaptor_Surface(face, False)
    if ad.GetType() != GeomAbs_Plane:
        return None
    d = ad.Plane().Axis().Direction()
    n = np.array((d.X(), d.Y(), d.Z()))
    return n


def _oriented_normal(face):
    n = _face_normal(face)
    if n is None:
        return None
    return -n if face.Orientation() != TopAbs_FORWARD else n


def _edge_dir_pts(edge):
    """직선 모서리의 (FORWARD 기준 시작점, 끝점, 단위 방향). 직선이 아니면 None."""
    c = BRepAdaptor_Curve(edge)
    if c.GetType() != GeomAbs_Line:
        return None
    e = TopoDS.Edge(edge.Oriented(TopAbs_FORWARD))
    a = _p(BRep_Tool.Pnt_s(TopExp.FirstVertex_s(e)))
    b = _p(BRep_Tool.Pnt_s(TopExp.LastVertex_s(e)))
    d = b - a
    ln = np.linalg.norm(d)
    if ln < 1e-9:
        return None
    return a, b, d / ln


def _fit_circle(P2):
    """최소제곱 원 맞춤 (Kåsa) → (cx, cy, r, 최대 오차)."""
    x, y = P2[:, 0], P2[:, 1]
    A = np.column_stack([x, y, np.ones(len(x))])
    b = x * x + y * y
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    cx, cy = sol[0] / 2, sol[1] / 2
    r = math.sqrt(max(sol[2] + cx * cx + cy * cy, 0.0))
    err = np.abs(np.hypot(x - cx, y - cy) - r).max()
    return cx, cy, r, err


def recover_cylinders(shape) -> tuple[TopoDS_Shape, int]:
    """잘게 쪼개진 절곡 R 띠를 원통면으로 바꾼다. (바뀐 형상, 되살린 원통 수)"""
    faces = _faces(shape)
    e2f = _E2F()
    TopExp.MapShapesAndAncestors_s(shape, TopAbs_EDGE, TopAbs_FACE, e2f)

    def face_index(f):
        for i, g in enumerate(faces):
            if g.IsSame(f):
                return i
        return -1

    normals = [_oriented_normal(f) for f in faces]
    face_edges = [_edges_of(f) for f in faces]

    # 모서리 → (두 면 번호, 꺾임각, 방향)
    bend_edges = {}            # key: edge 번호 (e2f 색인) → (fi, fj, theta, dir, edge)
    for k in range(1, e2f.Extent() + 1):
        edge = TopoDS.Edge(e2f.FindKey(k))
        lst = e2f.FindFromIndex(k)
        if lst.Extent() != 2:
            continue
        it = iter(lst)
        fa, fb = next(it), next(it)
        i, j = face_index(fa), face_index(fb)
        if i < 0 or j < 0 or normals[i] is None or normals[j] is None:
            continue
        dp = _edge_dir_pts(edge)
        if dp is None:
            continue
        cosang = float(np.clip(np.dot(normals[i], normals[j]), -1, 1))
        theta = math.degrees(math.acos(cosang))
        if FACET_MIN_DEG <= theta <= FACET_MAX_DEG:
            bend_edges[k] = (i, j, theta, dp[2], edge)

    def edge_key(e):
        return e2f.FindIndex(e)

    # 띠 조각: 모서리 4 개, 그중 꺾임 모서리 2 개가 평행
    facet = {}
    for i, f in enumerate(faces):
        if normals[i] is None or len(face_edges[i]) != 4:
            continue
        bks = [edge_key(e) for e in face_edges[i] if edge_key(e) in bend_edges]
        if len(bks) != 2:
            continue
        d1, d2 = bend_edges[bks[0]][3], bend_edges[bks[1]][3]
        if abs(np.dot(d1, d2)) < math.cos(math.radians(AXIS_TOL_DEG)):
            continue
        facet[i] = bks

    used = set()
    reshape = BRepTools_ReShape()
    builder = BRep_Builder()
    n_cyl = 0
    for start in sorted(facet):
        if start in used:
            continue
        # 띠를 양쪽으로 넓힌다
        chain = [start]
        ends = []
        for side in (0, 1):
            cur, via = start, facet[start][side]
            while True:
                i, j, _, _, _ = bend_edges[via]
                nxt = j if i == cur else i
                if nxt in facet and nxt not in chain and nxt not in used:
                    chain.insert(0, nxt) if side == 0 else chain.append(nxt)
                    a, b = facet[nxt]
                    via = b if a == via else a
                    cur = nxt
                else:
                    ends.append((via, nxt))         # (띠와 플랜지 사이 모서리, 플랜지 면)
                    break
        if len(chain) < 2 or any(f in used for f in chain):
            continue
        ok = _replace_chain(faces, face_edges, bend_edges, chain, ends, e2f, reshape, builder)
        used.update(chain)
        if ok:
            n_cyl += 1
    if n_cyl == 0:
        return shape, 0
    out = reshape.Apply(shape)
    fix = ShapeFix_Shape(out)
    fix.SetPrecision(0.01)
    fix.SetMaxTolerance(0.5)
    fix.Perform()
    return fix.Shape(), n_cyl


LAST_REASON = ""


def _fail(msg):
    global LAST_REASON
    LAST_REASON = msg
    return False


def _replace_chain(faces, face_edges, bend_edges, chain, ends, e2f, reshape, builder) -> bool:
    (ek_start, _), (ek_end, _) = ends
    ops = []                     # 다 되면 한꺼번에 reshape 에 넣는다 (중간에 실패하면 아무것도 안 바꿈)
    axis = bend_edges[ek_start][3]
    # 모든 띠 모서리 (플랜지 쪽 둘 + 조각 사이) 의 끝점으로 원 맞춤
    edge_keys = [ek_start]
    for f in chain:
        for k in facet_keys(face_edges[f], e2f, bend_edges):
            if k not in edge_keys:
                edge_keys.append(k)
    if ek_end not in edge_keys:
        edge_keys.append(ek_end)
    pts = []
    for k in edge_keys:
        dp = _edge_dir_pts(bend_edges[k][4])
        if dp is None or abs(np.dot(dp[2], axis)) < math.cos(math.radians(AXIS_TOL_DEG)):
            return _fail('띠 모서리가 평행하지 않음')
        pts += [dp[0], dp[1]]
    P = np.array(pts)
    # 축에 수직인 평면 좌표
    u = np.cross(axis, [1.0, 0, 0])
    if np.linalg.norm(u) < 0.1:
        u = np.cross(axis, [0, 1.0, 0])
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    P2 = np.column_stack([P @ u, P @ v])
    cx, cy, r, err = _fit_circle(P2)
    if r < 0.05 or err > max(0.02, CIRCLE_TOL_RATIO * r):
        return _fail('원 맞춤 오차')
    center = cx * u + cy * v                      # 축 위 (축 방향 성분 0) 의 한 점

    # 옆 모서리 (축 방향 양 끝): 조각마다 2 개, 끝 좌표 (축 방향) 가 같은 것끼리 묶음
    sides = {0: [], 1: []}
    v_vals = {0: [], 1: []}
    for f in chain:
        others = [e for e in face_edges[f] if e2f.FindIndex(e) not in bend_edges]
        if len(others) != 2:
            return _fail('조각의 옆 모서리가 2 개가 아님')
        dps = [_edge_dir_pts(e) for e in others]
        if any(d is None for d in dps):
            return _fail('옆 모서리가 직선이 아님')
        mids = [float(((d[0] + d[1]) / 2) @ axis) for d in dps]
        order = np.argsort(mids)
        for s, oi in zip((0, 1), order):
            sides[s].append(others[oi])
            d = dps[oi]
            v_vals[s] += [float(d[0] @ axis), float(d[1] @ axis)]
    sp = _edge_dir_pts(bend_edges[ek_start][4])
    ep = _edge_dir_pts(bend_edges[ek_end][4])
    # 원통 좌표계: 이음매 (u=0) 가 호 바깥을 향하게 X 방향을 호 가운데의 반대로
    c_mid = center + axis * float(np.mean(v_vals[0] + v_vals[1]))
    m0 = (sp[0] + sp[1]) / 2 - c_mid
    m1 = (ep[0] + ep[1]) / 2 - c_mid
    m0 -= axis * (m0 @ axis)
    m1 -= axis * (m1 @ axis)
    xm = m0 / np.linalg.norm(m0) + m1 / np.linalg.norm(m1)
    if np.linalg.norm(xm) < 1e-6:
        return _fail('호 가운데 점 없음')
    xdir = -xm / np.linalg.norm(xm)
    ydir = np.cross(axis, xdir)
    surf = Geom_CylindricalSurface(gp_Ax3(gp_Pnt(*center), gp_Dir(*axis), gp_Dir(*xdir)), r)
    tol = max(err, 1e-4) * 1.5

    new_edges = {}
    for s in (0, 1):
        # 옆선의 점들을 플랜지 시작 쪽부터 차례로
        chain_pts = []
        for e in sides[s]:
            dp = _edge_dir_pts(e)
            if not chain_pts:
                sp_side = min((sp[0], sp[1]), key=lambda q: min(np.linalg.norm(q - dp[0]), np.linalg.norm(q - dp[1])))
                chain_pts.append(sp_side)
            last = chain_pts[-1]
            nxt = dp[1] if np.linalg.norm(dp[0] - last) < np.linalg.norm(dp[1] - last) else dp[0]
            chain_pts.append(nxt)
        p_start, p_end = chain_pts[0], chain_pts[-1]
        first = sides[s][0]
        fdp = _edge_dir_pts(first)
        goes_from_start = np.linalg.norm(fdp[0] - p_start) < np.linalg.norm(fdp[1] - p_start)
        pts_ord = chain_pts if goes_from_start else chain_pts[::-1]
        fe = TopoDS.Edge(first.Oriented(TopAbs_FORWARD))
        last_e = TopoDS.Edge(sides[s][-1].Oriented(TopAbs_FORWARD))
        cand = [TopExp.FirstVertex_s(fe), TopExp.LastVertex_s(fe), TopExp.FirstVertex_s(last_e), TopExp.LastVertex_s(last_e)]

        def nearest(q):
            return min(cand, key=lambda vv: np.linalg.norm(_p(BRep_Tool.Pnt_s(vv)) - q))
        va, vb = nearest(pts_ord[0]), nearest(pts_ord[-1])     # 첫 옆 모서리의 FORWARD 방향 순서
        vv = np.array([float(q @ axis) for q in chain_pts])
        if vv.max() - vv.min() <= max(0.02, 0.002 * r):
            # 축에 수직인 끝: 정확한 원호
            vt = float(vv.mean())
            c3 = center + axis * vt
            a0, a1 = pts_ord[0] - c3, pts_ord[-1] - c3
            mid = a0 / np.linalg.norm(a0) + a1 / np.linalg.norm(a1)
            if np.linalg.norm(mid) < 1e-6:
                return _fail('원호 생성 실패')
            p_mid = c3 + mid / np.linalg.norm(mid) * r
            arc = GC_MakeArcOfCircle(gp_Pnt(*pts_ord[0]), gp_Pnt(*p_mid), gp_Pnt(*pts_ord[-1]))
            if not arc.IsDone():
                return _fail('곡선 보간 실패')
            mk = BRepBuilderAPI_MakeEdge(arc.Value(), va, vb)
        else:
            # 비스듬한 끝: 원통 위 (u, v) 점들을 지나는 곡선
            from OCP.Geom2dAPI import Geom2dAPI_Interpolate
            from OCP.gp import gp_Pnt2d
            from OCP.collections import HArray1_gp_Pnt2d
            uv = []
            prev_u = None
            for q in pts_ord:
                d = q - center
                d -= axis * (d @ axis)
                u = math.atan2(float(d @ ydir), float(d @ xdir)) % (2 * math.pi)
                if prev_u is not None and abs(u - prev_u) > math.pi:
                    u += 2 * math.pi if u < prev_u else -2 * math.pi
                prev_u = u
                uv.append((u, float(q @ axis)))
            arr = HArray1_gp_Pnt2d(1, len(uv))
            for i, (u, v_) in enumerate(uv, 1):
                arr.SetValue(i, gp_Pnt2d(u, v_))
            ip = Geom2dAPI_Interpolate(arr, False, 1e-6)
            ip.Perform()
            if not ip.IsDone():
                return _fail('모서리 생성 실패')
            mk = BRepBuilderAPI_MakeEdge(ip.Curve(), surf, va, vb)
            if mk.IsDone():
                BRepLib.BuildCurves3d_s(mk.Edge(), tol)
        if not mk.IsDone():
            return _fail('원통 X 방향 없음')
        e_new = mk.Edge()
        builder.UpdateVertex(va, tol)
        builder.UpdateVertex(vb, tol)
        new_edges[s] = e_new
        ops.append((fe, e_new))
        ops += [(e, None) for e in sides[s][1:]]

    # 원통면
    e_start = TopoDS.Edge(bend_edges[ek_start][4].Oriented(TopAbs_FORWARD))
    e_end = TopoDS.Edge(bend_edges[ek_end][4].Oriented(TopAbs_FORWARD))
    wire = BRepBuilderAPI_MakeWire()
    for e in (e_start, new_edges[0], e_end, new_edges[1]):
        wire.Add(e)
    if not wire.IsDone():
        return _fail('둘레 wire 실패')
    mkf = BRepBuilderAPI_MakeFace(surf, wire.Wire(), True)
    if not mkf.IsDone():
        return _fail('원통면 생성 실패')
    face = mkf.Face()
    ff = ShapeFix_Face(face)
    ff.SetPrecision(tol)
    ff.Perform()
    face = ff.Face()
    # 방향: 첫 조각의 진짜 법선과 원통의 바깥 방향 비교
    f1 = faces[chain[0]]
    n1 = _face_normal(f1)
    g = GProp_GProps()
    BRepGProp.SurfaceProperties_s(f1, g)
    cm = _p(g.CentreOfMass())
    radial = cm - center
    radial -= axis * (radial @ axis)
    if np.dot(n1, radial) < 0:
        face = TopoDS.Face(face.Reversed())
    ops.append((TopoDS.Face(f1.Oriented(TopAbs_FORWARD)), face))
    ops += [(faces[f], None) for f in chain[1:]]
    for old, new in ops:
        if new is None:
            reshape.Remove(old)
        else:
            reshape.Replace(old, new)
    return True


def facet_keys(edges, e2f, bend_edges):
    return [e2f.FindIndex(e) for e in edges if e2f.FindIndex(e) in bend_edges]


def _is_closed(shell_or_shape) -> bool:
    exp = TopExp_Explorer(shell_or_shape, TopAbs_SHELL)
    closed = False
    while exp.More():
        if not BRep_Tool.IsClosed_s(TopoDS.Shell(exp.Current())):
            return False
        closed = True
        exp.Next()
    return closed


def to_solid(shape):
    exp = TopExp_Explorer(shape, TopAbs_SHELL)
    mk = BRepBuilderAPI_MakeSolid()
    while exp.More():
        mk.Add(TopoDS.Shell(exp.Current()))
        exp.Next()
    fix = ShapeFix_Solid(mk.Solid())
    fix.Perform()
    so = fix.Solid()
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(so, g)
    if g.Mass() < 0:
        so = so.Reversed()
    return so


def brep_parts(path: str, progress=None):
    """메시 파일 → [(이름, 형상, 닫힘?)], 배율, 되살린 원통 수. 형상은 솔리드 (닫힘) 또는 껍질 (열림)."""
    parts, scale = read_mesh(path)
    total = sum(len(F) for _, _, F in parts)
    if total == 0:
        raise MeshError("삼각형이 없습니다")
    if total > MAX_TRIANGLES:
        raise MeshError(f"삼각형이 {total:,} 개로 너무 많습니다 (최대 {MAX_TRIANGLES:,}). "
                        "조각 · 스캔 데이터가 아니라면 모델링 프로그램에서 면 수를 줄여 (Decimate) 저장해 주세요.")
    if scale is None:
        scale = guess_scale(parts)
    out, n_cyl_total = [], 0
    k = 0
    for name, V, F in parts:
        V = V * scale
        V, F = weld(V, F)
        for Vc, Fc in components(V, F):
            if len(Fc) < 4:
                continue
            k += 1
            if progress:
                progress(f"메시 → 판금 되살리기 {k} (삼각형 {len(Fc):,} 개)…")
            shell = shell_from_triangles(Vc, Fc)
            shell = unify(shell)
            try:
                shell, n_cyl = recover_cylinders(shell)
            except Exception:   # noqa: BLE001 — 되살리기가 안 되면 평면 조각 그대로 (날카로운 절곡으로 전개)
                n_cyl = 0
            n_cyl_total += n_cyl
            closed = _is_closed(shell)
            if closed:
                try:
                    shape = to_solid(shell)
                except Exception:  # noqa: BLE001
                    shape, closed = shell, False
            else:
                shape = shell
            out.append((name, shape, closed))
    return out, scale, n_cyl_total
