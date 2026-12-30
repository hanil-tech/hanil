"""3D 도면 파일을 읽어 솔리드 목록으로 돌려준다.

읽을 수 있는 형식: STEP(.stp/.step), IGES(.igs/.iges), OpenCASCADE BREP(.brep)

CATIA(.CATPart), NX(.prt), 솔리드웍스(.sldprt), DWG 는 각 회사 고유 형식이라
무료 라이브러리로는 열 수 없다. 이 경우 어떻게 STEP 으로 저장하는지 안내 문구를 돌려준다.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

from OCP.BRep import BRep_Builder
from OCP.BRepTools import BRepTools
from OCP.IFSelect import IFSelect_RetDone
from OCP.IGESControl import IGESControl_Reader
from OCP.ShapeFix import ShapeFix_Shape
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS, TopoDS_Shape


class UnsupportedFormat(Exception):
    """직접 열 수 없는 형식. 메시지에 변환 방법이 들어 있다."""


# 확장자별 안내. 사용자가 그대로 따라 할 수 있게 메뉴 이름까지 적는다.
_CONVERT_HELP = {
    ".catpart": "CATIA 파일(.CATPart)",
    ".catproduct": "CATIA 조립 파일(.CATProduct)",
    ".prt": "NX 파일(.prt)",
    ".sldprt": "솔리드웍스 파일(.sldprt)",
    ".sldasm": "솔리드웍스 조립 파일(.sldasm)",
    ".x_t": "Parasolid 파일(.x_t)",
    ".x_b": "Parasolid 파일(.x_b)",
    ".sat": "ACIS 파일(.sat)",
}

CONVERT_GUIDE = """\
{name}은(는) 만든 회사 고유 형식이라 이 프로그램이 바로 읽을 수 없습니다.
이 PC 에 그 CAD (CATIA · 솔리드웍스 · 인벤터) 가 깔려 있으면 자동으로 STEP 을 만들어 열고,
[설정·도움말 → CAD 변환기 설정] 에 변환 명령을 넣어 두면 그것으로 바꿉니다.
둘 다 없으면 쓰시는 CAD 에서 STEP 으로 저장한 뒤 그 파일을 열어 주세요.

  · 솔리드웍스 : 파일 → 다른 이름으로 저장 → 파일 형식 "STEP AP214 (*.step)"
  · NX         : 파일 → 내보내기 → STEP  (또는 STEP214)
  · CATIA      : File → Save As → 형식 "stp"
  · AutoCAD    : 3D 솔리드를 STEP 으로 내보내기 (EXPORT 또는 STEPOUT 명령)

판금 부품 하나씩 저장하시면 가장 정확합니다.
"""

from .blenderbridge import BLENDER_EXTENSIONS  # noqa: E402
from .meshload import MESH_EXTENSIONS  # noqa: E402
from .serpbridge import SERP_EXTENSIONS  # noqa: E402

SUPPORTED_EXTENSIONS = ((".stp", ".step", ".igs", ".iges", ".brep", ".brp", ".dxf", ".dwg")
                        + MESH_EXTENSIONS + BLENDER_EXTENSIONS + SERP_EXTENSIONS)
FLAT_EXTENSIONS = (".dxf", ".dwg")          # 2D 도면 → 블랭크 평판 (dxf2d)


class LazySolids:
    """솔리드 목록. 처음 꺼낼 때 자유곡면 되돌리기(canonical)를 해 두고 다시 쓴다.

    부품이 100개 넘는 조립품도 여는 즉시 화면에 나오고, 고른 부품만 손질하게 하려는 것이다.
    """

    def __init__(self, raw):
        self.raw = list(raw)
        self._done = {}
        self.recognized = {}

    def __len__(self):
        return len(self.raw)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[k] for k in range(*i.indices(len(self)))]
        if i < 0:
            i += len(self.raw)
        if i not in self._done:
            from .canonical import canonicalize
            # 형상 보정(ShapeFix)도 꺼낼 때 한다 — 열 때 모든 부품을 고치면 큰 조립품이 느리다
            solid, changed, kept = canonicalize(_first_solid(_fix(self.raw[i])))
            self._done[i] = _outward(solid)
            self.recognized[i] = (changed, kept)
        return self._done[i]

    def __iter__(self):
        return (self[i] for i in range(len(self)))


def _outward(solid):
    """부피가 음수(면이 안쪽을 보는) 솔리드는 뒤집는다. 두께를 재는 빛이 바깥으로 나가지 않게."""
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    try:
        g = GProp_GProps()
        BRepGProp.VolumeProperties_s(solid, g)
        if g.Mass() < 0:
            return TopoDS.Solid(solid.Reversed()) if solid.ShapeType().name == "TopAbs_SOLID" \
                else solid.Reversed()
    except Exception:
        pass
    return solid


def _first_solid(shape):
    found = list_solids(shape)
    return found[0] if found else shape


@dataclass
class LoadedModel:
    path: str
    shape: TopoDS_Shape
    solids: LazySolids
    names: list = None          # 부품 이름 (STEP 의 제품 이름, 없으면 "부품 N")
    paths: list = None          # 부품마다 위 조립품들 [(이름, 놓인 자리 번호), ...] (STEP 조립 구조, 없으면 None)
    cache_dir: str = ""         # 다시 열 때 쓰는 보관 폴더 (메시 등도 여기에)
    from_cache: bool = False
    flat: object = None         # 2D 도면에서 만든 평판이면 dxf2d.FlatDrawing
    flat_thickness: float = 0.0
    surface_t: float = 0.0      # 두께 없는 곡면 (판 한 겹) 을 이 두께로 두껍게 만들어 열었으면 그 두께
    hardware: dict = None       # 부품 번호 → 체결품 종류 (볼트 · 너트 · 와셔 …, hardware.find) — 기본으로 제외할 것
    converted_from: str = ""    # CAD 고유 형식을 STEP 으로 바꿔 열었으면 그 STEP 경로 (cadconvert) · Blender 형식이면 OBJ
    note: str = ""              # 열 때 알려 줄 것 (메시 단위 짐작 · 되살린 원통 수 …)
    surface_parts: int = 0      # 조립품 안에서 곡면만 있어 두껍게 만든 부품 수 (0 이면 파일 전체가 그랬거나 없음)

    @property
    def recognized(self):
        """솔리드 번호 → (자유곡면에서 평면·원통·원뿔로 되돌린 면 수, 남은 자유곡면 수)"""
        return self.solids.recognized

    @property
    def raw_solids(self):
        """손질하지 않은 원래 솔리드 (조립품 전체 그림용, 빠름)"""
        return self.solids.raw

    def label(self, i):
        return f"{i + 1}. {self.names[i]}" if self.names else f"{i + 1}"


def load_flat(path, thickness=None, parts=None, drawing=None, converter=""):
    """2D 도면 (DXF·DWG) → 블랭크 평판 부품들. thickness 가 없으면 도면 글자의 두께, 그것도 없으면 1.0.
    parts: 쓸 부품 번호 (None = 테두리 빼고 모두). drawing: 이미 읽은 dxf2d.FlatDrawing."""
    from . import dxf2d
    fd = drawing or dxf2d.read(path, converter)
    t = thickness or fd.thickness or 1.0
    idx = [i for i, p in enumerate(fd.parts) if not p.frame] if parts is None else list(parts)
    if not idx:
        raise ValueError("도면에서 닫힌 블랭크 윤곽을 찾지 못했습니다.\n" + "\n".join(fd.warnings))
    solids, names = [], []
    for i in idx:
        p = fd.parts[i]
        sh = dxf2d.plate(p, t)
        s = list_solids(sh)
        if s:
            solids.append(s[0])
            names.append(p.name)
    if not solids:
        raise ValueError("평판을 만들지 못했습니다 (윤곽이 꼬였을 수 있음)")
    if len(solids) == 1:
        names = [os.path.splitext(os.path.basename(path))[0]]
    m = LoadedModel(path=path, shape=_compound(solids), solids=LazySolids(solids), names=names)
    m.flat = fd
    m.flat_thickness = t
    return m


SURFACE_T = 1.0     # 곡면만 있는 판금 파일의 기본 두께 (앱이 물어서 다시 연다)


def load(path: str, use_cache: bool = True, flat: dict | None = None,
         sheet_thickness: float | None = None, progress=None) -> LoadedModel:
    """flat: 2D 도면 옵션 {thickness, parts, drawing, converter} (DXF·DWG 일 때).
    sheet_thickness: 솔리드 없이 곡면 (판 한 겹) 만 있는 파일을 두껍게 만들 두께 (없으면 SURFACE_T)."""
    ext = os.path.splitext(path)[1].lower()
    if ext in FLAT_EXTENSIONS:
        if not os.path.isfile(path):
            raise FileNotFoundError(f"파일이 없습니다: {path}")
        return load_flat(path, **(flat or {}))

    if not os.path.isfile(path):
        raise FileNotFoundError(f"파일이 없습니다: {path}")
    from . import cadconvert
    if ext in BLENDER_EXTENSIONS and not (ext in MESH_EXTENSIONS and _native_mesh_ok(path)):
        # Blender · 바이너리 FBX · 바이너리 USD: 이 PC 의 Blender 로 OBJ (메시) 를 만들어 연다
        # (DAE · X3D · WRL · USDA · ASCII FBX 는 자체 파서로 바로 읽으니 여기 오지 않는다)
        from . import blenderbridge
        try:
            obj = blenderbridge.to_obj(path, progress=progress)
        except blenderbridge.BlenderError as e:
            raise UnsupportedFormat(f"{os.path.basename(path)} 은(는) Blender 형식입니다.\n\n{e}") from e
        m = load(obj, use_cache=use_cache, sheet_thickness=sheet_thickness, progress=progress)
        m.path = path
        m.converted_from = obj
        return m
    if ext in SERP_EXTENSIONS:
        # Rhino · SketchUp (ModraUp 포함) · Serpentine3D: 이 PC 의 Serpentine3D (오픈소스 NURBS 모델러) 로 STEP 을 만들어 연다
        from . import serpbridge
        try:
            step = serpbridge.to_step(path, progress=progress)
        except serpbridge.SerpError as e:
            raise UnsupportedFormat(f"{os.path.basename(path)} 은(는) Serpentine3D 로 여는 형식입니다 (Rhino · SketchUp).\n\n{e}") from e
        m = load(step, use_cache=use_cache, sheet_thickness=sheet_thickness, progress=progress)
        m.path = path
        m.converted_from = step
        return m
    if (ext in _CONVERT_HELP or cadconvert.is_cad(path)) and not (ext in MESH_EXTENSIONS and _native_mesh_ok(path)):
        # (.3dxml 에 삼각형 표현이 들어 있으면 위에서 자체 파서로 읽힌다)
        # CAD 고유 형식: 외부 변환기 또는 그 PC 의 CAD (CATIA · 솔리드웍스 · 인벤터) 로 STEP 을 만들어 연다
        try:
            step = cadconvert.convert_to_step(path, progress=progress)
        except cadconvert.ConvertError as e:
            name = _CONVERT_HELP.get(ext, f"{ext} 파일")
            raise UnsupportedFormat(CONVERT_GUIDE.format(name=name) + "\n\n[자동 변환을 해 보았지만]\n" + str(e)) from e
        m = load(step, use_cache=use_cache, sheet_thickness=sheet_thickness, progress=progress)
        m.path = path                                  # 이름 · 기록은 원래 파일로
        m.converted_from = step
        return m

    cdir = cache_dir_for(path) if use_cache else ""
    if cdir:
        cached = _read_cache(cdir)
        if cached is not None:
            solids, names, paths = cached
            m = LoadedModel(path=path, shape=_compound(solids), solids=LazySolids(solids),
                            names=names, paths=paths, cache_dir=cdir, from_cache=True)
            m.hardware = _find_hardware(names, solids)
            return m

    names = None
    paths = None
    surface_t = 0.0
    surface_parts = 0
    note = ""
    if ext in (".stp", ".step"):
        read = _read_step_parts(path, sheet_t=sheet_thickness)
        if read is not None:
            parts, n_sheet = read
            solids = [s for s, _, _ in parts]
            names = _part_names([n for _, n, _ in parts])
            paths = [list(map(list, pth)) for _, _, pth in parts]
            shape = _compound(solids)
            if n_sheet:
                surface_t = float(sheet_thickness or SURFACE_T)
                surface_parts = n_sheet
                cdir = ""                      # 두께에 따라 달라지므로 보관하지 않음
                note = f"두께 없는 곡면 부품 {n_sheet} 개를 {surface_t:g} mm 로 두껍게 함"
        else:
            shape = _read_step(path)
    elif ext in (".igs", ".iges"):
        shape = _read_iges(path)
    elif ext in (".brep", ".brp"):
        shape = _read_brep(path)
    elif ext in MESH_EXTENSIONS:
        # 삼각형 메시 (Blender · 3D 프린터 파일): 평면을 합치고 절곡 R 을 원통으로 되살려 솔리드로
        from . import meshload
        try:
            parts, scale, n_cyl = meshload.brep_parts(path, progress=progress)
        except meshload.MeshError as e:
            raise ValueError(f"메시 파일을 읽지 못했습니다: {e}") from e
        solids, names, notes = [], [], []
        t_open = float(sheet_thickness or SURFACE_T)
        for k, (name, shp, closed) in enumerate(parts, 1):
            nm = name or f"부품 {k}"
            if closed:
                solids.append(shp)
                names.append(nm)
            else:
                # 두께 없이 그린 판 (열린 메시): 가운데 면으로 보고 두께를 준다
                thick = sheets_from_surfaces(shp, t_open)
                if thick:
                    solids += thick
                    names += [nm] * len(thick)
                    surface_t = t_open
                    cdir = ""
        if surface_t:
            notes.append(f"두께 없는 메시를 {surface_t:g} mm 로 두껍게 함")
        if scale != 1.0:
            notes.append(f"단위를 {'m' if scale == 1000.0 else '?'} 로 보고 {scale:g} 배 (mm)")
        if n_cyl:
            notes.append(f"절곡 R {n_cyl} 곳을 원통으로 되살림")
        shape = _compound(solids) if solids else TopoDS_Shape()
        note = " · ".join(notes)
    else:
        raise UnsupportedFormat(
            f"알 수 없는 파일 형식입니다: {ext or '(확장자 없음)'}\n"
            "여는 형식: STEP · IGES · BREP · DXF/DWG · STL · OBJ · PLY · glTF · 3MF · AMF · 3DS · DAE · X3D · WRL · 3DXML · USD · FBX · "
            "Blender (.blend) · "
            "CAD 고유 형식 (CATIA · 솔리드웍스 · 인벤터 …)"
        )

    if names is None:
        shape = _fix(shape)
        solids = list_solids(shape)
        if not solids:
            # IGES 는 솔리드 없이 곡면만 담긴 경우가 많다: 곡면을 꿰매 닫힌 껍질마다 솔리드로
            solids = solids_from_surfaces(shape)
            if solids:
                shape = _compound(solids)
        if not solids:
            # 판금을 두께 없이 판 한 겹 (곡면) 으로 저장한 파일: 가운데 면으로 보고 두께를 줘 솔리드로
            solids = sheets_from_surfaces(shape, float(sheet_thickness or SURFACE_T))
            if solids:
                surface_t = float(sheet_thickness or SURFACE_T)
                shape = _compound(solids)
                cdir = ""                      # 두께에 따라 달라지므로 보관하지 않음
        names = [f"부품 {i + 1}" for i in range(len(solids))]
    if len(solids) == 1:
        # 부품 하나짜리 파일은 파일 이름이 곧 부품 이름 (제품 이름 칸에 변환기 이름이 든 파일이 많다)
        names = [os.path.splitext(os.path.basename(path))[0]]
    if not solids:
        raise ValueError(
            "파일 안에 솔리드(두께가 있는 3D 형상)가 없습니다.\n"
            "곡면(서피스)만 들어 있는 파일이면 CAD 에서 솔리드로 저장해 주세요."
        )
    if paths is not None and (len(paths) != len(solids) or not any(paths)):
        paths = None
    if cdir:
        _write_cache(cdir, solids, names, paths)
    # 평면·절곡 R 까지 자유곡면으로 저장된 파일은 부품을 꺼낼 때 원래 모양으로 되돌린다.
    m = LoadedModel(path=path, shape=shape, solids=LazySolids(solids), names=names,
                    paths=paths, cache_dir=cdir)
    m.surface_t = surface_t
    m.surface_parts = surface_parts
    m.note = note
    m.hardware = _find_hardware(names, solids)
    return m


def _find_hardware(names, solids):
    """볼트 · 너트 · 와셔 같은 체결품 (이름 · 모양) — 부품 하나짜리 파일은 보지 않는다 (그 부품을 보려고 연 것)."""
    if len(solids) < 2:
        return {}
    try:
        from . import hardware
        return hardware.find(names, solids)
    except Exception:  # noqa: BLE001
        return {}


# ---------------------------------------------------------------- 다시 열기 보관 (캐시)

CACHE_VERSION = "4"   # 1.65.2: 조립품의 곡면 부품을 살리게 되어 예전 보관본은 버린다


def cache_root():
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or os.path.expanduser("~/.cache")
    return os.path.join(base, "HanilUnfold", "cache")


def cache_dir_for(path):
    """파일 경로·크기·수정 시각이 같으면 같은 폴더. 파일이 바뀌면 새로 읽는다."""
    import hashlib
    try:
        st = os.stat(path)
    except OSError:
        return ""
    key = f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}|{CACHE_VERSION}"
    return os.path.join(cache_root(), hashlib.sha1(key.encode("utf-8")).hexdigest()[:20])


def _native_mesh_ok(path):
    """Blender 형식과 겹치는 확장자 (.dae .x3d .wrl .fbx .usda .usdz): 자체 파서로 읽히면 True (Blender 불필요)."""
    from . import meshformats
    try:
        meshformats.read_native(path)
        return True
    except Exception:  # noqa: BLE001 — 바이너리 FBX · usdc 등
        return False


def _read_cache(cdir):
    import json
    shape_path = os.path.join(cdir, "shape.bin")
    names_path = os.path.join(cdir, "names.json")
    if not (os.path.exists(shape_path) and os.path.exists(names_path)):
        return None
    try:
        from OCP.BinTools import BinTools
        shape = TopoDS_Shape()
        BinTools.Read_s(shape, shape_path)
        solids = list_solids(shape)
        with open(names_path, encoding="utf-8") as f:
            names = json.load(f)
        if not solids or len(names) != len(solids):
            return None
        paths = None
        pp = os.path.join(cdir, "paths.json")
        if os.path.exists(pp):
            with open(pp, encoding="utf-8") as f:
                paths = json.load(f)
            if paths is not None and len(paths) != len(solids):
                paths = None
        os.utime(cdir, None)       # 최근에 쓴 보관 폴더로 표시 (오래된 것부터 지운다)
        return solids, names, paths
    except Exception:
        return None


def _write_cache(cdir, solids, names, paths=None, keep=15):
    import json
    import shutil
    try:
        from OCP.BinTools import BinTools
        os.makedirs(cdir, exist_ok=True)
        BinTools.Write_s(_compound(solids), os.path.join(cdir, "shape.bin"))
        with open(os.path.join(cdir, "names.json"), "w", encoding="utf-8") as f:
            json.dump(names, f, ensure_ascii=False)
        with open(os.path.join(cdir, "paths.json"), "w", encoding="utf-8") as f:
            json.dump(paths, f, ensure_ascii=False)
        # 보관 폴더는 최근 keep 개만 남긴다
        root = cache_root()
        dirs = sorted((os.path.join(root, d) for d in os.listdir(root)),
                      key=lambda d: os.path.getmtime(d), reverse=True)
        for d in dirs[keep:]:
            shutil.rmtree(d, ignore_errors=True)
    except Exception:
        pass


def _fix(shape):
    fixer = ShapeFix_Shape(shape)
    fixer.Perform()
    return fixer.Shape()


def _compound(solids):
    from OCP.TopoDS import TopoDS_Compound
    comp = TopoDS_Compound()
    b = BRep_Builder()
    b.MakeCompound(comp)
    for s in solids:
        b.Add(comp, s)
    return comp


def _part_names(raw):
    """STEP 제품 이름을 부품 이름으로. 이름이 없거나 모두 같으면(한 덩어리로 저장된 파일) '부품 N'.
    같은 이름이 여러 번 나오면(같은 부품을 여러 개 조립) 뒤에 #2, #3 을 붙인다."""
    import re
    junk = re.compile(r"^\s*(open cascade.*|.*step translator.*|"
                      r"(shell|solid|body|part|unnamed|noname)\s*(\(\d+\)|\d+)?)\s*$", re.I)
    raw = ["" if not n or junk.match(n) else n for n in raw]
    if not raw or len(set(raw)) == 1 and len(raw) > 1 or not any(raw):
        return [f"부품 {i + 1}" for i in range(len(raw))]
    seen = {}
    out = []
    for i, n in enumerate(raw):
        n = n.strip() or f"부품 {i + 1}"
        seen[n] = seen.get(n, 0) + 1
        out.append(n if seen[n] == 1 else f"{n} #{seen[n]}")
    return out


def _read_step_parts(path, sheet_t=None):
    """조립 구조를 살려 읽는다: ([(솔리드, 부품 이름, 위 조립품 경로)], 두께 없는 곡면 부품 수). 실패하면 None (일반 읽기로).

    솔리드 없이 곡면 (서피스) 으로만 그린 부품도 버리지 않는다: 닫힌 껍질이면 솔리드로, 아니면 판 두께 가운데 면으로 보고
    sheet_t (없으면 SURFACE_T) 만큼 두껍게 — 캐빈 · 차체 조립품의 문틀 · 펜더가 서피스로 들어오는 일이 많다.

    경로는 ((조립품 이름, 놓인 자리 번호), ...) — 같은 하위 조립품을 두 번 놓으면 이름은 같고 번호가 다르다."""
    try:
        from OCP.collections import Sequence_TDF_Label
        from OCP.STEPCAFControl import STEPCAFControl_Reader
        from OCP.TCollection import TCollection_ExtendedString
        from OCP.TDataStd import TDataStd_Name
        from OCP.TDF import TDF_Label
        from OCP.TDocStd import TDocStd_Document
        from OCP.TopLoc import TopLoc_Location
        from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ShapeTool
    except ImportError:
        return None

    def name_of(label):
        attr = TDataStd_Name()
        if label.FindAttribute(TDataStd_Name.GetID_s(), attr):
            return attr.Get().ToExtString()
        return ""

    try:
        doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
        reader = STEPCAFControl_Reader()
        reader.SetNameMode(True)
        # 이름만 쓴다. 색·레이어·치수 주석 같은 것은 읽지 않아 빠르게
        for flag in ("SetColorMode", "SetLayerMode", "SetPropsMode", "SetSHUOMode",
                     "SetGDTMode", "SetMatMode", "SetViewMode"):
            try:
                getattr(reader, flag)(False)
            except Exception:
                pass
        if reader.ReadFile(path) != IFSelect_RetDone:
            raise ValueError("STEP 파일을 읽지 못했습니다. 파일이 손상되었을 수 있습니다.")
        if not reader.Transfer(doc):
            return None
        tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
        out = []

        counter = [0]
        n_sheet = [0]
        n_solid = [0]

        def walk(label, loc, name, path, depth=0):
            if depth > 50:
                return
            if XCAFDoc_ShapeTool.IsAssembly_s(label):
                counter[0] += 1
                here = path + ((name or name_of(label) or "조립품", counter[0]),)
                comps = Sequence_TDF_Label()
                XCAFDoc_ShapeTool.GetComponents_s(label, comps, False)
                for i in range(1, comps.Length() + 1):
                    comp = comps.Value(i)
                    ref = TDF_Label()
                    XCAFDoc_ShapeTool.GetReferredShape_s(comp, ref)
                    walk(ref, loc.Multiplied(XCAFDoc_ShapeTool.GetLocation_s(comp)),
                         name_of(ref) or name_of(comp), here, depth + 1)
            else:
                shape = XCAFDoc_ShapeTool.GetShape_s(label)
                if not loc.IsIdentity():
                    shape = shape.Moved(loc)
                sols = list_solids(shape)
                n_solid[0] += len(sols)
                if not sols and TopExp_Explorer(shape, TopAbs_FACE).More():
                    # 곡면만 있는 부품: 닫힌 껍질 → 솔리드, 아니면 두께를 줘서
                    sols = solids_from_surfaces(shape)
                    if not sols:
                        sols = sheets_from_surfaces(shape, float(sheet_t or SURFACE_T))
                        if sols:
                            n_sheet[0] += 1
                for s in sols:
                    out.append((s, name or name_of(label), path))

        free = Sequence_TDF_Label()
        tool.GetFreeShapes(free)
        for i in range(1, free.Length() + 1):
            label = free.Value(i)
            walk(label, TopLoc_Location(), name_of(label), ())
        if not n_solid[0]:
            return None          # 솔리드가 하나도 없는 파일 (곡면 조각들뿐): 일반 읽기가 조각을 다 꿰매 판 하나로 만든다
        return (out, n_sheet[0]) if out else None
    except ValueError:
        raise
    except Exception:
        return None


def solids_from_surfaces(shape, tolerances=(0.01, 0.05, 0.1, 0.5)) -> list:
    """곡면(면)만 있는 형상을 꿰매(sewing) 닫힌 껍질마다 솔리드로 만든다.

    작은 허용 오차부터 시도해, 열린 껍질이 남지 않는 첫 값을 쓴다 (모두 남으면 닫힌 것이 가장 많은 값).
    열린 껍질(구멍 난 곡면)은 버린다."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.ShapeFix import ShapeFix_Solid
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SHELL

    if not TopExp_Explorer(shape, TopAbs_FACE).More():
        return []
    best = None
    for tol in tolerances:
        sw = BRepBuilderAPI_Sewing(tol)
        sw.Add(shape)
        sw.Perform()
        closed, n_open = [], 0
        exp = TopExp_Explorer(sw.SewedShape(), TopAbs_SHELL)
        while exp.More():
            sh = TopoDS.Shell(exp.Current())
            if BRep_Tool.IsClosed_s(sh):
                closed.append(sh)
            else:
                n_open += 1
            exp.Next()
        if best is None or len(closed) > len(best[0]):
            best = (closed, n_open)
        if closed and n_open == 0:
            break
    solids = []
    for sh in best[0]:
        try:
            mk = BRepBuilderAPI_MakeSolid(sh)
            fix = ShapeFix_Solid(mk.Solid())
            fix.Perform()               # 면 방향(안·밖) 바로잡기
            for so in list_solids(fix.Solid()):
                g = GProp_GProps()
                BRepGProp.VolumeProperties_s(so, g)
                if g.Mass() < 0:        # 안팎이 뒤집힌 껍질
                    so = TopoDS.Solid(so.Reversed())
                solids.append(so)
        except Exception:
            continue
    return solids


def sheets_from_surfaces(shape, t, tolerances=(0.01, 0.05, 0.1)) -> list:
    """두께 없는 판금 곡면 (열린 껍질) → 솔리드: 곡면을 꿰매 껍질마다, 곡면을 판 두께 가운데 면으로 보고
    양쪽으로 t/2 씩 (−t/2 로 옮긴 면에서 t 만큼) 두껍게 한다. 못 하면 빈 목록."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing
    from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeOffsetShape, BRepOffsetAPI_MakeThickSolid
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SHELL

    if not TopExp_Explorer(shape, TopAbs_FACE).More():
        return []
    for tol in tolerances:
        sw = BRepBuilderAPI_Sewing(tol)
        sw.Add(shape)
        sw.Perform()
        sewed = sw.SewedShape()
        shells = []
        exp = TopExp_Explorer(sewed, TopAbs_SHELL)
        while exp.More():
            shells.append(TopoDS.Shell(exp.Current()))
            exp.Next()
        if not shells:                       # 꿰맬 이웃이 없는 면 하나
            exp = TopExp_Explorer(sewed, TopAbs_FACE)
            while exp.More():
                shells.append(exp.Current())
                exp.Next()
        out = []
        for sh in shells:
            try:
                off = BRepOffsetAPI_MakeOffsetShape()
                off.PerformBySimple(sh, -t / 2)
                mk = BRepOffsetAPI_MakeThickSolid()
                mk.MakeThickSolidBySimple(off.Shape(), t)
                out += [_outward(s) for s in list_solids(mk.Shape())]
            except Exception:
                continue
        if out:
            return out
    return []


def list_solids(shape: TopoDS_Shape) -> list:
    solids = []
    exp = TopExp_Explorer(shape, TopAbs_SOLID)
    while exp.More():
        solids.append(TopoDS.Solid(exp.Current()))
        exp.Next()
    return solids


def _read_step(path: str) -> TopoDS_Shape:
    reader = STEPControl_Reader()
    if reader.ReadFile(path) != IFSelect_RetDone:
        raise ValueError("STEP 파일을 읽지 못했습니다. 파일이 손상되었을 수 있습니다.")
    reader.TransferRoots()
    return reader.OneShape()


def _read_iges(path: str) -> TopoDS_Shape:
    reader = IGESControl_Reader()
    if reader.ReadFile(path) != IFSelect_RetDone:
        raise ValueError("IGES 파일을 읽지 못했습니다. 파일이 손상되었을 수 있습니다.")
    reader.TransferRoots()
    return reader.OneShape()


def _read_brep(path: str) -> TopoDS_Shape:
    shape = TopoDS_Shape()
    if not BRepTools.Read_s(shape, path, BRep_Builder()):
        raise ValueError("BREP 파일을 읽지 못했습니다.")
    return shape


def step_write(writer, path):
    """STEP 쓰기를 임시 영문 경로에 한 뒤 옮긴다 — 윈도우에서 한글 · 띄어쓰기 폴더로 바로 쓰면 OpenCASCADE 쓰기 쪽이
    죽는 일이 있어 (읽기는 됨). writer 는 STEPControl_Writer 또는 STEPCAFControl_Writer. 실패하면 ValueError."""
    import shutil
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".stp")
    os.close(fd)
    try:
        if writer.Write(tmp) != IFSelect_RetDone:
            raise ValueError("STEP 파일을 쓰지 못했습니다.")
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        shutil.move(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return path


def save_step(shapes, path, name=""):
    """솔리드(들)만 STEP 으로 저장. path 가 .zip 이면 STEP 을 압축해 넣는다 (보내기 쉽게, 보통 1/10).

    큰 조립품에서 문제 부품 하나만 떼어 보내거나 다른 CAD 로 넘길 때 쓴다."""
    import tempfile
    import zipfile
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    shapes = shapes if isinstance(shapes, (list, tuple)) else [shapes]
    w = STEPControl_Writer()
    for sh in shapes:
        w.Transfer(sh, STEPControl_AsIs)
    zipped = path.lower().endswith(".zip")
    target = path
    if zipped:
        fd, target = tempfile.mkstemp(suffix=".stp")
        os.close(fd)
    step_write(w, target)
    if zipped:
        inner = (re.sub(r'[\\/:*?"<>|]+', "_", name).strip() or "part") + ".stp"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            z.write(target, inner)
        os.remove(target)
    return path


def zip_file(src, dst=None):
    """파일 하나를 최대 압축으로 .zip 에 넣는다 (STEP·IGES 는 글자 파일이라 보통 1/5~1/10). dst 경로를 돌려준다."""
    import zipfile
    dst = dst or os.path.splitext(src)[0] + ".zip"
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.write(src, os.path.basename(src))
    return dst
