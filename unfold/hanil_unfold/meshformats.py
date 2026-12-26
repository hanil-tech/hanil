"""모델링 · 뷰어 쪽 3D 파일을 Blender 없이 바로 읽는다 (삼각형 메시로).

  Collada .dae · X3D .x3d · VRML .wrl .vrml · OpenInventor .iv · AMF .amf · 3D Studio .3ds · CATIA 3DXML (.3dxml, 삼각형 표현)
  · USD 텍스트 .usda (.usdz 안의 .usda) · FBX 텍스트 (ASCII) .fbx

모두 자체 파서라 외부 프로그램이 필요 없다. 바이너리 FBX · .blend · .usdc 는 못 읽으니 Blender (blenderbridge) 로 넘긴다.
각 함수는 ([(이름, V[n,3], F[m,3])], mm 배율 또는 None) 을 준다 — meshload.read_mesh 와 같은 꼴.
"""
from __future__ import annotations

import io
import os
import re
import struct
import zipfile

import numpy as np

NATIVE_EXTENSIONS = (".dae", ".x3d", ".wrl", ".vrml", ".iv", ".amf", ".3ds", ".3dxml", ".usda", ".usdz", ".fbx")


class FormatError(Exception):
    pass


# ------------------------------------------------------------------------------------------- 공통
def _fan(idx):
    """다각형 꼭짓점 번호 → 부채꼴 삼각형들."""
    out = []
    for k in range(1, len(idx) - 1):
        out.append((idx[0], idx[k], idx[k + 1]))
    return out


def _polys_from_stream(indices, sep=-1):
    """-1 로 끝나는 다각형 나열 (VRML · X3D) → 삼각형."""
    F, cur = [], []
    for i in indices:
        if i == sep:
            if len(cur) >= 3:
                F += _fan(cur)
            cur = []
        else:
            cur.append(i)
    if len(cur) >= 3:
        F += _fan(cur)
    return F


def _pack(name, V, F):
    V = np.asarray(V, dtype=float).reshape(-1, 3)
    F = np.asarray(F, dtype=np.int64).reshape(-1, 3)
    if len(F) == 0 or len(V) == 0:
        return None
    F = F[(F >= 0).all(axis=1) & (F < len(V)).all(axis=1)]
    if len(F) == 0:
        return None
    used, inv = np.unique(F.ravel(), return_inverse=True)
    return (name, V[used], inv.reshape(F.shape))


def _floats(text):
    return np.array(re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", text), dtype=float)


def _ints(text):
    return [int(x) for x in re.findall(r"[-+]?\d+", text)]


def _apply(M, V):
    """4×4 (행 벡터 기준 아님: 열 우선 Collada/USD 둘 다 위에서 맞춰 넘김) 변환."""
    if M is None:
        return V
    Vh = np.hstack([V, np.ones((len(V), 1))])
    return (M @ Vh.T).T[:, :3]


_LAST = {}            # 마지막으로 읽은 파일 (경로, 수정 시각) → 결과: loader 가 판별 뒤 바로 다시 읽을 때 두 번 파싱하지 않게


def read_native(path):
    key = (os.path.abspath(path), os.path.getmtime(path))
    if _LAST.get("key") == key:
        return _LAST["value"]
    value = _read_native(path)
    _LAST.clear()
    _LAST.update(key=key, value=value)
    return value


def _read_native(path):
    ext = os.path.splitext(path)[1].lower()
    fn = {".dae": read_collada, ".x3d": read_x3d, ".wrl": read_vrml, ".vrml": read_vrml, ".iv": read_vrml,
          ".amf": read_amf, ".3ds": read_3ds, ".3dxml": read_3dxml, ".usda": read_usda, ".usdz": read_usdz,
          ".fbx": read_fbx_ascii}.get(ext)
    if fn is None:
        raise FormatError(f"지원하지 않는 형식: {ext}")
    parts, scale = fn(path)
    parts = [p for p in (_pack(*x) for x in parts) if p is not None]
    if not parts:
        raise FormatError("파일 안에 삼각형 메시가 없습니다")
    return parts, scale


# ------------------------------------------------------------------------------------------- Collada
def _strip_ns(tag):
    return tag.split("}")[-1]


def read_collada(path):
    import xml.etree.ElementTree as ET
    root = ET.parse(path).getroot()
    for el in root.iter():
        el.tag = _strip_ns(el.tag)
    scale = 1000.0
    asset = root.find("asset")
    if asset is not None and asset.find("unit") is not None:
        scale = float(asset.find("unit").get("meter", "1")) * 1000.0
    up = (asset.findtext("up_axis") if asset is not None else None) or "Y_UP"
    geoms = {}
    for g in root.iter("geometry"):
        mesh = g.find("mesh")
        if mesh is None:
            continue
        sources = {}
        for s in mesh.findall("source"):
            fa = s.find("float_array")
            if fa is not None and fa.text:
                sources["#" + s.get("id")] = _floats(fa.text)
        verts = mesh.find("vertices")
        vmap = {}
        if verts is not None:
            for inp in verts.findall("input"):
                if inp.get("semantic") == "POSITION":
                    vmap["#" + verts.get("id")] = inp.get("source")
        F_all = []
        V = None
        for prim in list(mesh):
            if prim.tag not in ("triangles", "polylist", "polygons", "trifans", "tristrips"):
                continue
            inputs = prim.findall("input")
            stride = max([int(i.get("offset", 0)) for i in inputs] + [0]) + 1
            voff = 0
            for i in inputs:
                if i.get("semantic") == "VERTEX":
                    voff = int(i.get("offset", 0))
                    src = vmap.get(i.get("source"), i.get("source"))
                    arr = sources.get(src)
                    if arr is not None:
                        V = arr.reshape(-1, 3)
            if V is None:
                continue
            if prim.tag == "polylist":
                vc = _ints(prim.findtext("vcount") or "")
                p = _ints(prim.findtext("p") or "")
                pos = 0
                for n in vc:
                    idx = [p[(pos + k) * stride + voff] for k in range(n)]
                    pos += n
                    F_all += _fan(idx)
            elif prim.tag == "triangles":
                p = _ints(prim.findtext("p") or "")
                idx = p[voff::stride]
                F_all += list(np.array(idx[: len(idx) // 3 * 3]).reshape(-1, 3).tolist())
            elif prim.tag == "polygons":
                for pe in prim.findall("p"):
                    p = _ints(pe.text or "")
                    F_all += _fan(p[voff::stride])
            elif prim.tag == "trifans":
                for pe in prim.findall("p"):
                    F_all += _fan(_ints(pe.text or "")[voff::stride])
            elif prim.tag == "tristrips":
                for pe in prim.findall("p"):
                    s = _ints(pe.text or "")[voff::stride]
                    for k in range(len(s) - 2):
                        F_all.append((s[k], s[k + 1], s[k + 2]) if k % 2 == 0 else (s[k + 1], s[k], s[k + 2]))
        if V is not None and F_all:
            geoms["#" + g.get("id")] = (g.get("name") or g.get("id") or "", V, F_all)

    def node_matrix(node):
        M = np.eye(4)
        for el in node:
            if el.tag == "matrix":
                M = M @ _floats(el.text).reshape(4, 4)
            elif el.tag == "translate":
                T = np.eye(4)
                T[:3, 3] = _floats(el.text)[:3]
                M = M @ T
            elif el.tag == "scale":
                S = np.eye(4)
                S[0, 0], S[1, 1], S[2, 2] = _floats(el.text)[:3]
                M = M @ S
            elif el.tag == "rotate":
                x, y, z, a = _floats(el.text)[:4]
                M = M @ _axis_angle(np.array([x, y, z]), np.radians(a))
        return M

    parts = []
    nodes_by_id = {n.get("id"): n for n in root.iter("node") if n.get("id")}

    def walk(node, M, depth=0):
        if depth > 32:
            return
        M = M @ node_matrix(node)
        for ig in node.findall("instance_geometry"):
            g = geoms.get(ig.get("url"))
            if g:
                name, V, F = g
                parts.append((node.get("name") or name, _apply(M, V), F))
        for inode in node.findall("instance_node"):
            tgt = nodes_by_id.get((inode.get("url") or "").lstrip("#"))
            if tgt is not None:
                walk(tgt, M, depth + 1)
        for child in node.findall("node"):
            walk(child, M, depth + 1)

    scene = root.find("library_visual_scenes")
    if scene is not None:
        for vs in scene.findall("visual_scene"):
            for n in vs.findall("node"):
                walk(n, np.eye(4))
    if not parts:                                   # 장면이 없으면 기하 그대로
        parts = list(geoms.values())
    if up == "Z_UP":
        pass
    elif up == "X_UP":
        parts = [(n, V[:, [1, 2, 0]], F) for n, V, F in parts]
    else:                                           # Y_UP → Z 위로
        parts = [(n, np.column_stack([V[:, 0], -V[:, 2], V[:, 1]]), F) for n, V, F in parts]
    return parts, scale


def _axis_angle(axis, ang):
    n = np.linalg.norm(axis)
    if n == 0:
        return np.eye(4)
    x, y, z = axis / n
    c, s, C = np.cos(ang), np.sin(ang), 1 - np.cos(ang)
    R = np.array([[c + x * x * C, x * y * C - z * s, x * z * C + y * s],
                  [y * x * C + z * s, c + y * y * C, y * z * C - x * s],
                  [z * x * C - y * s, z * y * C + x * s, c + z * z * C]])
    M = np.eye(4)
    M[:3, :3] = R
    return M


# ------------------------------------------------------------------------------------------- X3D
def read_x3d(path):
    import xml.etree.ElementTree as ET
    root = ET.parse(path).getroot()
    for el in root.iter():
        el.tag = _strip_ns(el.tag)
    defs = {}
    parts = []

    def transform_matrix(el):
        M = np.eye(4)
        T = np.eye(4)
        T[:3, 3] = _floats(el.get("translation", "0 0 0"))[:3]
        M = M @ T
        r = _floats(el.get("rotation", "0 0 1 0"))
        if len(r) == 4:
            M = M @ _axis_angle(r[:3], r[3])
        S = np.eye(4)
        s = _floats(el.get("scale", "1 1 1"))
        if len(s) == 3:
            S[0, 0], S[1, 1], S[2, 2] = s
        return M @ S

    def mesh_of(shape):
        for ifs in shape.iter("IndexedFaceSet"):
            if ifs.get("USE") and ifs.get("USE") in defs:
                return defs[ifs.get("USE")]
            coord = ifs.find("Coordinate")
            if coord is None:
                continue
            if coord.get("USE") and coord.get("USE") in defs:
                V = defs[coord.get("USE")]
            else:
                V = _floats(coord.get("point", "")).reshape(-1, 3)
                if coord.get("DEF"):
                    defs[coord.get("DEF")] = V
            F = _polys_from_stream(_ints(ifs.get("coordIndex", "")))
            if ifs.get("DEF"):
                defs[ifs.get("DEF")] = (V, F)
            return V, F
        for its in shape.iter("IndexedTriangleSet"):
            coord = its.find("Coordinate")
            if coord is None:
                continue
            V = _floats(coord.get("point", "")).reshape(-1, 3)
            idx = _ints(its.get("index", ""))
            return V, np.array(idx[: len(idx) // 3 * 3]).reshape(-1, 3).tolist()
        for ts in shape.iter("TriangleSet"):
            coord = ts.find("Coordinate")
            if coord is None:
                continue
            V = _floats(coord.get("point", "")).reshape(-1, 3)
            return V, np.arange(len(V) // 3 * 3).reshape(-1, 3).tolist()
        return None

    def walk(el, M, name, depth=0):
        if depth > 64:
            return
        for child in el:
            if child.tag == "Transform":
                walk(child, M @ transform_matrix(child), child.get("DEF") or name, depth + 1)
            elif child.tag in ("Group", "Scene", "Collision", "Switch", "LOD", "Anchor", "Billboard", "StaticGroup"):
                walk(child, M, child.get("DEF") or name, depth + 1)
            elif child.tag == "Shape":
                m = mesh_of(child)
                if m is not None and len(m[1]):
                    parts.append((child.get("DEF") or name, _apply(M, m[0]), m[1]))
            elif child.tag == "Inline":
                sub = os.path.join(os.path.dirname(path), child.get("url", "").split()[0].strip('"')) if child.get("url") else ""
                if sub and os.path.isfile(sub) and sub.lower().endswith(".x3d"):
                    sp, _ = read_x3d(sub)
                    parts.extend((n, _apply(M, V), F) for n, V, F in sp)
            else:
                walk(child, M, name, depth + 1)

    walk(root, np.eye(4), "")
    # X3D 도 Y 위 (규격): Z 위로 돌린다
    parts = [(n, np.column_stack([V[:, 0], -V[:, 2], V[:, 1]]), F) for n, V, F in parts]
    return parts, None            # 규격은 m 지만 mm 로 내보내는 프로그램이 많아 크기로 짐작


# ------------------------------------------------------------------------------------------- VRML · Inventor
_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|[\[\]{}]|[^\s\[\]{},]+')


def _tokens_vrml(text):
    text = re.sub(r"#[^\n]*", "", text)            # 주석
    return _TOKEN.findall(text)


def read_vrml(path):
    text = open(path, "r", encoding="utf-8", errors="replace").read()
    toks = _tokens_vrml(text)
    defs = {}
    parts = []
    pos = [0]

    def peek():
        return toks[pos[0]] if pos[0] < len(toks) else None

    def nxt():
        t = peek()
        pos[0] += 1
        return t

    def read_block(open_tok, close_tok):
        """여는 괄호 다음부터 짝 닫는 괄호까지 토큰을 돌려준다 (괄호 포함 안 함)."""
        depth, out = 1, []
        while pos[0] < len(toks):
            t = nxt()
            if t == open_tok:
                depth += 1
            elif t == close_tok:
                depth -= 1
                if depth == 0:
                    return out
            out.append(t)
        return out

    def parse_node(name_hint, M):
        """노드 이름 토큰을 읽은 뒤 호출. 메시면 parts 에 넣는다."""
        node_type = nxt()
        if node_type == "DEF":
            dname = nxt()
            res = parse_node(dname, M)
            defs[dname] = res
            return res
        if node_type == "USE":
            dname = nxt()
            res = defs.get(dname)
            if res is not None and isinstance(res, tuple) and res[0] == "mesh":
                parts.append((name_hint, _apply(M, res[1]), res[2]))
            return res
        if peek() != "{":
            return None
        nxt()
        body = read_block("{", "}")
        return handle_node(node_type, body, name_hint, M)

    def handle_node(node_type, body, name_hint, M):
        # 하위 토큰을 다시 걸으며 좌표·인덱스·자식 노드를 찾는다
        if node_type in ("Transform", "Separator", "Group", "Collision", "Switch", "LOD", "Anchor", "Billboard",
                         "TransformSeparator"):
            sub = _Sub(body)
            Mt = np.eye(4)
            while sub.more():
                t = sub.nxt()
                if t == "translation":
                    v = sub.floats(3)
                    T = np.eye(4)
                    T[:3, 3] = v
                    Mt = Mt @ T
                elif t == "rotation":
                    v = sub.floats(4)
                    Mt = Mt @ _axis_angle(v[:3], v[3])
                elif t == "scaleFactor" or t == "scale":
                    v = sub.floats(3)
                    S = np.eye(4)
                    S[0, 0], S[1, 1], S[2, 2] = v
                    Mt = Mt @ S
                elif t == "children" or t == "child":
                    pass
                elif t == "[":
                    inner = sub.block("[", "]")
                    _walk_children(inner, name_hint, M @ Mt)
                elif t == "DEF":
                    dname = sub.nxt()
                    typ = sub.nxt()
                    if sub.peek() == "{":
                        sub.nxt()
                        b = sub.block("{", "}")
                        res = handle_node(typ, b, dname, M @ Mt)
                        defs[dname] = res
                elif t == "USE":
                    res = defs.get(sub.nxt())
                    if isinstance(res, tuple) and res[0] == "mesh":
                        parts.append((name_hint, _apply(M @ Mt, res[1]), res[2]))
                elif sub.peek() == "{":
                    sub.nxt()
                    b = sub.block("{", "}")
                    handle_node(t, b, name_hint, M @ Mt)
            return None
        if node_type == "Shape":
            sub = _Sub(body)
            while sub.more():
                t = sub.nxt()
                if t == "DEF":
                    dname = sub.nxt()
                    typ = sub.nxt()
                    if sub.peek() == "{":
                        sub.nxt()
                        res = handle_node(typ, sub.block("{", "}"), dname, M)
                        defs[dname] = res
                elif t == "USE":
                    res = defs.get(sub.nxt())
                    if isinstance(res, tuple) and res[0] == "mesh":
                        parts.append((name_hint, _apply(M, res[1]), res[2]))
                elif sub.peek() == "{":
                    sub.nxt()
                    handle_node(t, sub.block("{", "}"), name_hint, M)
            return None
        if node_type == "IndexedFaceSet":
            sub = _Sub(body)
            V, idx = None, None
            while sub.more():
                t = sub.nxt()
                if t in ("coord", "Coordinate3", "Coordinate"):
                    # VRML2: coord DEF x Coordinate { point [...] }  / VRML1: Coordinate3 는 형제 노드 (아래 _walk_children 에서)
                    if sub.peek() == "DEF":
                        sub.nxt()
                        dname = sub.nxt()
                        typ = sub.nxt()
                        if sub.peek() == "{":
                            sub.nxt()
                            V = _coord_points(sub.block("{", "}"))
                            defs[dname] = ("coord", V)
                    elif sub.peek() == "USE":
                        sub.nxt()
                        r = defs.get(sub.nxt())
                        if isinstance(r, tuple) and r[0] == "coord":
                            V = r[1]
                    elif sub.peek() == "Coordinate" or sub.peek() == "Coordinate3":
                        sub.nxt()
                        if sub.peek() == "{":
                            sub.nxt()
                            V = _coord_points(sub.block("{", "}"))
                    elif sub.peek() == "{":
                        sub.nxt()
                        V = _coord_points(sub.block("{", "}"))
                elif t == "coordIndex":
                    if sub.peek() == "[":
                        sub.nxt()
                        idx = [int(x) for x in sub.block("[", "]")]
                    else:
                        idx = [int(sub.nxt())]
                elif sub.peek() == "{":
                    sub.nxt()
                    sub.block("{", "}")
                elif sub.peek() == "[":
                    sub.nxt()
                    sub.block("[", "]")
            if V is None and _last_coord[0] is not None:
                V = _last_coord[0]
            if V is not None and idx:
                F = _polys_from_stream(idx)
                if F:
                    parts.append((name_hint, _apply(M, V), F))
                    return ("mesh", V, F)
            return None
        if node_type == "Coordinate3":                   # VRML 1.0: 좌표가 따로 앞에 나옴
            V = _coord_points(body)
            _last_coord[0] = V
            return ("coord", V)
        if node_type in ("Coordinate",):
            V = _coord_points(body)
            return ("coord", V)
        # 그 밖의 노드: 안에 든 노드만 계속 찾는다
        _walk_children(body, name_hint, M)
        return None

    def _walk_children(body, name_hint, M):
        sub = _Sub(body)
        while sub.more():
            t = sub.nxt()
            if t == "DEF":
                dname = sub.nxt()
                typ = sub.nxt()
                if sub.peek() == "{":
                    sub.nxt()
                    res = handle_node(typ, sub.block("{", "}"), dname, M)
                    defs[dname] = res
            elif t == "USE":
                res = defs.get(sub.nxt())
                if isinstance(res, tuple) and res[0] == "mesh":
                    parts.append((name_hint, _apply(M, res[1]), res[2]))
            elif t == "[":
                _walk_children(sub.block("[", "]"), name_hint, M)
            elif sub.peek() == "{":
                sub.nxt()
                handle_node(t, sub.block("{", "}"), name_hint, M)

    _last_coord = [None]
    _walk_children(toks, "", np.eye(4))
    if not parts:
        raise FormatError("VRML 안에 IndexedFaceSet 이 없습니다")
    parts = [(n, np.column_stack([V[:, 0], -V[:, 2], V[:, 1]]), F) for n, V, F in parts]   # Y 위 → Z 위
    return parts, None


class _Sub:
    def __init__(self, toks):
        self.t, self.i = toks, 0

    def more(self):
        return self.i < len(self.t)

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def nxt(self):
        v = self.peek()
        self.i += 1
        return v

    def floats(self, n):
        out = []
        while len(out) < n and self.more():
            tok = self.peek()
            try:
                out.append(float(tok))
                self.i += 1
            except ValueError:
                break
        while len(out) < n:
            out.append(0.0 if len(out) < 3 or n == 3 else 0.0)
        return np.array(out[:n], dtype=float)

    def block(self, o, c):
        depth, out = 1, []
        while self.more():
            tok = self.nxt()
            if tok == o:
                depth += 1
            elif tok == c:
                depth -= 1
                if depth == 0:
                    return out
            out.append(tok)
        return out


def _coord_points(body):
    toks = [t for t in body if t not in ("point", "[", "]")]
    vals = []
    for t in toks:
        try:
            vals.append(float(t))
        except ValueError:
            pass
    return np.array(vals[: len(vals) // 3 * 3], dtype=float).reshape(-1, 3)


# ------------------------------------------------------------------------------------------- AMF
def read_amf(path):
    import xml.etree.ElementTree as ET
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            inner = [n for n in z.namelist() if n.lower().endswith(".amf")] or z.namelist()
            root = ET.fromstring(z.read(inner[0]))
    else:
        root = ET.parse(path).getroot()
    units = {"micron": 0.001, "millimeter": 1.0, "centimeter": 10.0, "inch": 25.4, "feet": 304.8, "meter": 1000.0}
    scale = units.get((root.get("unit") or "millimeter").lower(), 1.0)
    parts = []
    for obj in root.iter("object"):
        for mesh in obj.iter("mesh"):
            V = [[float(v.findtext("coordinates/x")), float(v.findtext("coordinates/y")), float(v.findtext("coordinates/z"))]
                 for v in mesh.iter("vertex")]
            F = []
            name = obj.get("id") or ""
            for vol in mesh.iter("volume"):
                nm = vol.findtext("metadata")
                if nm:
                    name = nm
                for tri in vol.iter("triangle"):
                    F.append((int(tri.findtext("v1")), int(tri.findtext("v2")), int(tri.findtext("v3"))))
            if V and F:
                parts.append((name, V, F))
    return parts, scale


# ------------------------------------------------------------------------------------------- 3DS
def read_3ds(path):
    data = open(path, "rb").read()
    if len(data) < 6 or struct.unpack_from("<H", data, 0)[0] != 0x4D4D:
        raise FormatError("3DS 파일이 아닙니다")
    parts = []

    def chunks(start, end):
        p = start
        while p + 6 <= end:
            cid, ln = struct.unpack_from("<HI", data, p)
            if ln < 6:
                break
            yield cid, p + 6, min(p + ln, end)
            p += ln

    def read_object(s, e):
        name_end = data.index(b"\0", s)
        name = data[s:name_end].decode("latin-1", "replace")
        for cid, cs, ce in chunks(name_end + 1, e):
            if cid == 0x4100:               # 삼각형 메시
                V, F, M = None, None, None
                for sid, ss, se in chunks(cs, ce):
                    if sid == 0x4110:
                        n = struct.unpack_from("<H", data, ss)[0]
                        V = np.frombuffer(data, dtype="<f4", count=n * 3, offset=ss + 2).astype(float).reshape(-1, 3)
                    elif sid == 0x4120:
                        n = struct.unpack_from("<H", data, ss)[0]
                        arr = np.frombuffer(data, dtype="<u2", count=n * 4, offset=ss + 2).reshape(-1, 4)
                        F = arr[:, :3].astype(np.int64)
                    elif sid == 0x4160:
                        M = np.frombuffer(data, dtype="<f4", count=12, offset=ss).astype(float)
                if V is not None and F is not None and len(F):
                    parts.append((name, V, F))       # 4160 은 이미 적용된 좌표의 기준축 — 좌표 그대로 씀

    for cid, s, e in chunks(0, len(data)):
        if cid == 0x4D4D:
            for sid, ss, se in chunks(s, e):
                if sid == 0x3D3D:
                    for oid, os_, oe in chunks(ss, se):
                        if oid == 0x4000:
                            read_object(os_, oe)
    return parts, None


# ------------------------------------------------------------------------------------------- 3DXML (CATIA 조립 삼각형 표현)
def read_3dxml(path):
    import xml.etree.ElementTree as ET
    parts = []
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        reps = [n for n in names if n.lower().endswith((".3drep", ".3dxml"))]
        for n in reps:
            try:
                root = ET.fromstring(z.read(n))
            except ET.ParseError:
                continue
            for el in root.iter():
                el.tag = _strip_ns(el.tag)
            base = os.path.splitext(os.path.basename(n))[0]
            for rep in list(root.iter("Rep")) + list(root.iter("Representation")):
                V = None
                pos = rep.find(".//VertexBuffer/Positions")
                if pos is None or not pos.text:
                    continue
                V = _floats(pos.text).reshape(-1, 3)
                F = []
                for f in rep.iter("Faces"):
                    for face in f.iter("Face"):
                        tri = face.get("triangles")
                        if tri:
                            idx = _ints(tri)
                            F += list(np.array(idx[: len(idx) // 3 * 3]).reshape(-1, 3).tolist())
                        strips = face.get("strips")
                        if strips:
                            for s in strips.split(","):
                                st = _ints(s)
                                for k in range(len(st) - 2):
                                    F.append((st[k], st[k + 1], st[k + 2]) if k % 2 == 0 else (st[k + 1], st[k], st[k + 2]))
                        fans = face.get("fans")
                        if fans:
                            for s in fans.split(","):
                                F += _fan(_ints(s))
                if F:
                    parts.append((base, V, F))
                    break
    if not parts:
        raise FormatError("3DXML 안에 삼각형 표현 (3DRep) 이 없습니다 — CATIA 에서 '3DXML (tessellated)' 로 저장해 주세요")
    return parts, 1.0


# ------------------------------------------------------------------------------------------- USD (텍스트)
def read_usda(path):
    return _parse_usda(open(path, "r", encoding="utf-8", errors="replace").read())


def read_usdz(path):
    with zipfile.ZipFile(path) as z:
        usda = [n for n in z.namelist() if n.lower().endswith(".usda")]
        if not usda:
            raise FormatError("USDZ 안이 바이너리 (.usdc) 라 Blender 가 필요합니다")
        parts, scale = [], None
        for n in usda:
            try:
                p, s = _parse_usda(z.read(n).decode("utf-8", "replace"))
            except FormatError:
                continue
            parts += p
            scale = scale or s
        return parts, scale


def _parse_usda(text):
    if not text.lstrip().startswith("#usda"):
        raise FormatError("USD 텍스트 (.usda) 가 아닙니다 — 바이너리 USD 는 Blender 로 엽니다")
    m = re.search(r"metersPerUnit\s*=\s*([-+0-9.eE]+)", text)
    scale = float(m.group(1)) * 1000.0 if m else 10.0            # USD 기본은 cm
    up = re.search(r'upAxis\s*=\s*"([XYZ])"', text)
    up = up.group(1) if up else "Y"
    parts = []
    for mm in re.finditer(r'def\s+Mesh\s+"([^"]+)"\s*(?:\([^)]*\))?\s*\{', text):
        name = mm.group(1)
        # 짝 괄호까지
        i, depth = mm.end(), 1
        while i < len(text) and depth:
            c = text[i]
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            i += 1
        body = text[mm.end():i]
        pts = re.search(r"point3f\[\]\s+points\s*(?:\.timeSamples)?\s*=\s*\[(.*?)\]", body, re.S)
        cnt = re.search(r"int\[\]\s+faceVertexCounts\s*=\s*\[(.*?)\]", body, re.S)
        idx = re.search(r"int\[\]\s+faceVertexIndices\s*=\s*\[(.*?)\]", body, re.S)
        if not (pts and cnt and idx):
            continue
        V = _floats(pts.group(1)).reshape(-1, 3)
        counts, inds = _ints(cnt.group(1)), _ints(idx.group(1))
        F, p = [], 0
        for n in counts:
            F += _fan(inds[p:p + n])
            p += n
        if F:
            parts.append((name, V, F))
    if up == "Y":
        parts = [(n, np.column_stack([V[:, 0], -V[:, 2], V[:, 1]]), F) for n, V, F in parts]
    return parts, scale


# ------------------------------------------------------------------------------------------- FBX (ASCII)
def read_fbx_ascii(path):
    head = open(path, "rb").read(32)
    if head.startswith(b"Kaydara FBX Binary"):
        raise FormatError("바이너리 FBX 라 Blender 가 필요합니다 (FBX 를 ASCII 로 저장하면 바로 열립니다)")
    text = open(path, "r", encoding="utf-8", errors="replace").read()
    m = re.search(r'"UnitScaleFactor".*?,\s*([-+0-9.eE]+)\s*}', text)
    scale = float(m.group(1)) * 10.0 if m else 10.0          # FBX 기본 단위 cm
    parts = []
    for gm in re.finditer(r'Geometry:\s*\d+,\s*"Geometry::([^"]*)"\s*,\s*"Mesh"\s*\{', text):
        i, depth = gm.end(), 1
        while i < len(text) and depth:
            c = text[i]
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            i += 1
        body = text[gm.end():i]
        v = re.search(r"Vertices:\s*\*\d+\s*\{\s*a:\s*([^}]*)\}", body, re.S)
        f = re.search(r"PolygonVertexIndex:\s*\*\d+\s*\{\s*a:\s*([^}]*)\}", body, re.S)
        if not (v and f):
            continue
        V = _floats(v.group(1)).reshape(-1, 3)
        F, cur = [], []
        for i_ in _ints(f.group(1)):
            if i_ < 0:
                cur.append(-i_ - 1)
                if len(cur) >= 3:
                    F += _fan(cur)
                cur = []
            else:
                cur.append(i_)
        if F:
            parts.append((gm.group(1), V, F))
    if not parts:
        # FBX 6.x 텍스트: Model: "Model::이름", "Mesh" { Vertices: x,y,z,... PolygonVertexIndex: ... }
        for gm in re.finditer(r'Model:\s*"Model::([^"]*)"\s*,\s*"Mesh"\s*\{', text):
            i, depth = gm.end(), 1
            while i < len(text) and depth:
                c = text[i]
                depth += (c == "{") - (c == "}")
                i += 1
            body = text[gm.end():i]
            v = re.search(r"Vertices:\s*([^A-Za-z]*)", body)
            f = re.search(r"PolygonVertexIndex:\s*([^A-Za-z]*)", body)
            if not (v and f):
                continue
            V = _floats(v.group(1)).reshape(-1, 3)
            F, cur = [], []
            for i_ in _ints(f.group(1)):
                if i_ < 0:
                    cur.append(-i_ - 1)
                    if len(cur) >= 3:
                        F += _fan(cur)
                    cur = []
                else:
                    cur.append(i_)
            if F:
                parts.append((gm.group(1), V, F))
    parts = [(n, np.column_stack([V[:, 0], -V[:, 2], V[:, 1]]), F) for n, V, F in parts]   # Y 위 → Z 위
    return parts, scale
