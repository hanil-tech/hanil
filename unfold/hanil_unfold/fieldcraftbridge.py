"""FieldCraft (오픈소스 유한요소 해석, Rust) 로 부품 강도 해석.

이 PC 에 깔린 FieldCraft 의 명령줄 `fieldcraft-cli mcp` 를 화면 없이 띄우고, 표준 입출력의 JSON-RPC (MCP 프로토콜) 로
명령을 보낸다 — AI 는 전혀 쓰지 않고, 해석 프로그램을 원격 조종하는 통신 규약으로만 쓴다 (Blender 연동처럼 외부 프로그램).

순서 (FieldCraft 의 fieldcraft-modelling 스킬 — 단위 · 재질 · 요소 · 구속 · 하중 · 결과 검증 — 을 따른다):
  model.units mm-t-s-N-MPa → geometry.open (STEP) → geometry.bodies · geometry.centre (면 이름 · 중심 · 구멍 판별)
  → mesh.tet.generate (2 차 사면체 tet10: 굽힘 응력에 1 차 tet4 는 너무 뻣뻣함) → model.material.create (E · ν · 밀도)
  → model.set.create (몸체 · 구속 면 · 하중 면) → model.section.create (solid) → model.boundary_condition.create (fixed)
  → model.load.create (force, total 분배) → model.step.create (static) → model.check → solve.static
  → results.reactions (반력 = 하중: 평형 검증) → results.export.csv (최대 응력 · 변위 절점 좌표) → 그림 (von Mises · 변위 · 단면).

FieldCraft: https://github.com/tangency-labs/fieldcraft (MIT / Apache-2.0). 윈도우: fieldcraft-<버전>-windows-x64.zip 을 풀면
fieldcraft-cli.exe 가 있다. 설정 [FieldCraft 위치] 에서 고르거나, PATH · FIELDCRAFT_CLI 환경 변수로 찾는다.
"""
from __future__ import annotations

import base64
import csv
import glob
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field

FIELDCRAFT_URL = "https://github.com/tangency-labs/fieldcraft/releases/latest"
MIN_VERSION = (0, 11, 0)          # STEP 을 geometry.open 으로 바로 여는 첫 판 (0.8 은 SolidCraft 설계만)
USER_CLI = ""                     # 앱 설정 [FieldCraft 위치]
TIMEOUT_SEC = 1800            # 메시 · 풀기
QUICK_SEC = 180               # 그 밖의 명령 (열기 · 면 읽기 · 그림)
PROBE_MAX = 10000

# 탄성 계수 E (MPa) · 푸아송비 — 재질 코드별 (diecalc.YIELD_E 의 E GPa 와 같은 값)
POISSON = {"steel": 0.30, "sus": 0.30, "al": 0.33, "cu": 0.34}


class FieldCraftError(Exception):
    pass


def find_cli(user_path: str = "") -> str:
    """fieldcraft-cli 실행 파일 경로. 없으면 ""."""
    exe = "fieldcraft-cli.exe" if sys.platform == "win32" else "fieldcraft-cli"
    cands = [user_path or USER_CLI, os.environ.get("FIELDCRAFT_CLI", ""), shutil.which("fieldcraft-cli") or ""]
    for c in list(cands):
        if c and os.path.isdir(c):                      # 폴더를 골랐으면 그 안 (bin/) 에서
            cands += [os.path.join(c, exe), os.path.join(c, "bin", exe)]
    from .toolinstall import fieldcraft_home             # 프로그램 안 [받아서 설치] · 설치 프로그램 "같이 받기" 가 푸는 곳
    cands += [os.path.join(fieldcraft_home(), exe), os.path.join(fieldcraft_home(), "bin", exe)]
    if sys.platform == "win32":
        roots = [os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("LOCALAPPDATA", ""),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs"), os.path.expanduser("~"),
                 os.path.expanduser("~/Downloads"), os.path.expanduser("~/Desktop"), "C:\\"]
        for root in roots:
            if root:
                cands += sorted(glob.glob(os.path.join(root, "fieldcraft*", exe)), reverse=True)
                cands += sorted(glob.glob(os.path.join(root, "FieldCraft*", exe)), reverse=True)
                cands += sorted(glob.glob(os.path.join(root, "fieldcraft*", "bin", exe)), reverse=True)
    elif sys.platform == "darwin":
        cands += ["/Applications/FieldCraft.app/Contents/MacOS/fieldcraft-cli"]
    else:
        cands += ["/usr/bin/fieldcraft-cli", "/usr/local/bin/fieldcraft-cli"]
        cands += sorted(glob.glob(os.path.expanduser("~/fieldcraft*/bin/fieldcraft-cli")), reverse=True)
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return ""


def cli_version(cli: str) -> tuple:
    try:
        out = subprocess.run([cli, "--version"], capture_output=True, text=True, timeout=30,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return tuple(int(x) for x in out.strip().split()[-1].split("-")[0].split(".")[:3])
    except Exception:
        return ()


def elastic(code: str, mill_e_gpa: float = 0.0):
    """재질 코드 → (E MPa, ν, 밀도 t/mm³, 항복 MPa)."""
    from . import bendcalc as bc
    from . import diecalc as dc
    ys, e_gpa = dc.YIELD_E.get(code, (210, 205))
    if mill_e_gpa:
        e_gpa = mill_e_gpa
    m = bc.MATERIAL_BY_CODE.get(code)
    if m and m.yield_mpa:
        ys = m.yield_mpa
    dens = (m.density if m else 7.85) * 1e-9
    kind = "sus" if code.startswith("SUS") else "al" if code.startswith("AL") else "cu" if code.startswith("C") else "steel"
    return e_gpa * 1000.0, POISSON[kind], dens, float(ys)


# ---------------------------------------------------------------- MCP 통신

def log_path() -> str:
    """FieldCraft 통신 기록 (명령 · 응답 요약 · FieldCraft 의 오류 출력) — 안 될 때 이 파일을 보면 된다."""
    from .loader import cache_root
    d = os.path.dirname(cache_root())
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "fieldcraft.log")


def _log(msg: str):
    try:
        with open(log_path(), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


class FieldCraft:
    """`fieldcraft-cli mcp` 한 세션. with 문으로 쓰면 끝날 때 닫는다.

    FieldCraft 의 오류 출력은 파이프가 아니라 기록 파일로 보낸다 (파이프를 비워 주지 않으면 윈도우에서 양쪽이 서로 기다리는
    교착이 생긴다). 응답은 뒤 스레드가 읽어 큐에 넣고, 명령마다 시간 제한을 둔다 — 넘기면 FieldCraft 를 끝내고 기록 파일 꼬리를
    담아 오류를 낸다.
    """

    def __init__(self, cli: str = "", timeout: float = TIMEOUT_SEC):
        import queue
        import threading
        self.cli = cli or find_cli()
        if not self.cli:
            raise FieldCraftError("FieldCraft 를 찾지 못했습니다. " + INSTALL_HINT)
        self.timeout = timeout
        self._n = 0
        self._q = queue.Queue()
        self._errf = open(log_path(), "a", encoding="utf-8", errors="replace")
        self._errf.write(f"\n{time.strftime('%Y-%m-%d %H:%M:%S')} ---- 시작 {self.cli}\n")
        self._errf.flush()
        try:
            self.p = subprocess.Popen([self.cli, "mcp", "--headless"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=self._errf, text=True, encoding="utf-8", errors="replace", bufsize=1,
                                      cwd=os.path.dirname(os.path.abspath(self.cli)),
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            raise FieldCraftError(f"FieldCraft 를 실행하지 못했습니다: {e}") from e
        self._reader = threading.Thread(target=self._pump, daemon=True)
        self._reader.start()
        r = self.call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                     "clientInfo": {"name": "HanilUnfold", "version": "1"}}, timeout=QUICK_SEC)
        self.server = (r.get("result") or {}).get("serverInfo", {})
        self.call("notifications/initialized", notify=True)

    def _pump(self):
        try:
            for line in self.p.stdout:
                self._q.put(line)
        except (OSError, ValueError):
            pass
        self._q.put(None)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(timeout=10)
        except Exception:
            try:
                self.p.kill()
            except Exception:
                pass
        try:
            self._errf.close()
        except Exception:
            pass

    def _tail(self, n=1200):
        try:
            self._errf.flush()
            with open(log_path(), encoding="utf-8", errors="replace") as f:
                f.seek(0, 2)
                size = f.tell()
                f.seek(max(0, size - n))
                return f.read()
        except OSError:
            return ""

    def call(self, method, params=None, notify=False, timeout: float | None = None):
        import queue
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notify:
            self._n += 1
            msg["id"] = self._n
        short = json.dumps(params, ensure_ascii=False)[:200] if params else ""
        _log(f"→ {method} {short}")
        try:
            self.p.stdin.write(json.dumps(msg) + "\n")
            self.p.stdin.flush()
        except (OSError, ValueError) as e:
            raise FieldCraftError(f"FieldCraft 가 끝났습니다.\n기록: {log_path()}\n{self._tail()}") from e
        if notify:
            return None
        limit = timeout or self.timeout
        t0 = time.time()
        while True:
            left = limit - (time.time() - t0)
            if left <= 0:
                _log(f"시간 초과 {limit:.0f} s: {method}")
                try:
                    self.p.kill()
                except Exception:
                    pass
                raise FieldCraftError(f"FieldCraft 가 {limit:.0f} 초 안에 응답하지 않았습니다 ({method}).\n"
                                      f"기록: {log_path()}\n{self._tail()}")
            try:
                line = self._q.get(timeout=min(left, 1.0))
            except queue.Empty:
                if self.p.poll() is not None:
                    raise FieldCraftError(f"FieldCraft 가 응답 없이 끝났습니다 (종료 코드 {self.p.returncode}).\n"
                                          f"기록: {log_path()}\n{self._tail()}")
                continue
            if line is None:
                raise FieldCraftError(f"FieldCraft 가 응답 없이 끝났습니다.\n기록: {log_path()}\n{self._tail()}")
            try:
                r = json.loads(line)
            except ValueError:
                _log("? " + line.strip()[:200])
                continue
            if r.get("id") == self._n:
                if "error" in r:
                    _log(f"← 오류 {r['error']}")
                    raise FieldCraftError(str(r["error"].get("message", r["error"])))
                _log(f"← {method} 응답 ({time.time() - t0:.1f} s)")
                return r

    def tool(self, name, args, timeout: float | None = None):
        """도구 호출 → (오류 여부, 글/JSON, 그림 bytes 목록). 보통 명령은 QUICK_SEC, 메시 · 풀기는 TIMEOUT_SEC."""
        r = self.call("tools/call", {"name": name, "arguments": args}, timeout=timeout or QUICK_SEC)
        res = r.get("result") or {}
        txt = "".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        imgs = [base64.b64decode(c["data"]) for c in res.get("content", []) if c.get("type") == "image" and c.get("data")]
        try:
            j = json.loads(txt)
        except ValueError:
            j = txt
        return bool(res.get("isError")), j, imgs

    def execute(self, command, params=None, timeout: float | None = None):
        err, j, _ = self.tool("execute", {"command": command, "params": params or {}}, timeout=timeout)
        if err:
            raise FieldCraftError(f"{command}: {j if isinstance(j, str) else json.dumps(j, ensure_ascii=False)[:600]}")
        return j

    def screenshot(self, **args) -> bytes:
        err, j, imgs = self.tool("screenshot", args)
        if err or not imgs:
            raise FieldCraftError(f"그림: {j}")
        return imgs[0]


INSTALL_HINT = (f"FieldCraft 는 무료 오픈소스 해석 프로그램입니다 — {FIELDCRAFT_URL} 에서 윈도우용 "
                "fieldcraft-<버전>-windows-x64.zip 을 받아 풀고, [설정 → FieldCraft 위치] 에서 fieldcraft-cli.exe 를 고르세요 "
                f"(0.{MIN_VERSION[1]}.0 이상).")


# ---------------------------------------------------------------- 면 정보

@dataclass
class FaceInfo:
    name: str                  # FieldCraft 면 이름 (F1:face:3)
    point: tuple               # 중심 (mm)
    hole: bool = False         # 원통 구멍 (한 바퀴 도는 원통면; OCC 로 못 맞추면 geometry.centre 가 circle 로 잡은 면)
    area: float = 0.0          # 우리 OCC 형상에서 맞춘 넓이 (mm²)
    normal: tuple = (0.0, 0.0, 0.0)
    bend: bool = False         # 절곡 R (부분 원통면)

    @property
    def label(self):
        kind = "구멍" if self.hole else "절곡 R" if self.bend else "면"
        n = self.name.split(":")[-1]
        return (f"{kind} {n} — 중심 ({self.point[0]:.0f}, {self.point[1]:.0f}, {self.point[2]:.0f})"
                + (f" · {self.area:,.0f} mm²" if self.area else ""))


def inspect(step_path: str, cli: str = "", occ_shape=None, progress=None) -> tuple:
    """STEP 을 열어 (몸체 이름, 면 목록, 경계 상자).

    면 중심 · 넓이 · 법선 · 구멍/절곡 R 은 우리 OCC 형상에서 바로 센다 — FieldCraft 의 geometry.centre 는 면 하나에 0.1 ~ 0.5 초라
    면이 수백 개인 부품은 몇 분이 걸린다. FieldCraft 의 면 번호 (F1:face:N) 는 STEP 의 면 순서 = OCC 탐색 순서와 같으므로
    (쟁반 · 오일 팬 · 브래킷으로 확인) 순서대로 맞추고, 그래도 면 몇 개만 FieldCraft 에 물어 맞는지 검산한다.
    검산이 어긋나거나 OCC 형상이 없으면 예전처럼 FieldCraft 에 모든 면의 중심을 (묶어서) 묻는다.
    """
    def say(msg):
        if progress:
            progress(msg)

    occ = _occ_faces(occ_shape) if occ_shape is not None else []
    with FieldCraft(cli) as fc:
        fc.execute("model.units", {"system": "mm-t-s-N-MPa"})
        say("FieldCraft 로 STEP 여는 중…")
        r = fc.execute("geometry.open", {"path": os.path.abspath(step_path), "model": "new"})
        bodies = fc.execute("geometry.bodies")
        if not bodies:
            raise FieldCraftError("STEP 에서 몸체를 찾지 못했습니다: " + json.dumps(r.get("warnings", []), ensure_ascii=False))
        b = bodies[0]
        names = [f["name"] for f in b.get("faces", [])]
        faces = []
        if occ and len(occ) == len(names):
            # 순서가 맞는지 면 몇 개만 검산 (양 끝 · 중간)
            n = len(names)
            idx = sorted(set([0, n - 1, n // 2, n // 4, 3 * n // 4][:max(1, min(5, n))]))
            say(f"면 {n} 개 — 순서 검산 중…")
            cmds = [{"command": "geometry.centre", "params": {"geometry": [{"body": b["name"], "face": names[i]}]}} for i in idx]
            err, j, _ = fc.tool("batch", {"commands": cmds}, timeout=QUICK_SEC)
            ok = not err and isinstance(j, dict) and len(j.get("results") or []) == len(idx)
            if ok:
                for i, res in zip(idx, j["results"]):
                    pt = tuple(res.get("point") or (1e9, 1e9, 1e9))
                    ref = occ[i]["axis_point"] if occ[i]["span"] else occ[i]["point"]
                    if math.dist(pt, ref) > 0.5:
                        ok = False
                        _log(f"면 순서 불일치 {names[i]}: FieldCraft {pt} / OCC {ref}")
                        break
            if ok:
                for name, o in zip(names, occ):
                    hole = bool(o["span"]) and o["span"] > 1.9 * math.pi
                    faces.append(FaceInfo(name, o["point"], hole, o["area"], o["normal"], bend=bool(o["span"]) and not hole))
        if not faces:
            # 느린 길: FieldCraft 에 모든 면 중심을 50 개씩 묶어 묻는다 (진행 표시)
            for k in range(0, len(names), 50):
                chunk = names[k:k + 50]
                say(f"FieldCraft 로 면 읽는 중… {k}/{len(names)}")
                cmds = [{"command": "geometry.centre", "params": {"geometry": [{"body": b["name"], "face": nm}]}} for nm in chunk]
                err, j, _ = fc.tool("batch", {"commands": cmds}, timeout=TIMEOUT_SEC)
                results = (j.get("results") if isinstance(j, dict) else None) or []
                for nm, res in zip(chunk, results):
                    faces.append(FaceInfo(nm, tuple(res.get("point", (0, 0, 0))), res.get("from") == "circle"))
                for nm in chunk[len(results):]:
                    faces.append(FaceInfo(nm, (0.0, 0.0, 0.0)))
            if occ:
                _match_occ(faces, occ)
    return b["name"], faces, b.get("bbox")


def _occ_faces(shape) -> list:
    """OCC 형상의 면을 탐색 순서대로: {point (중심), axis_point (원통이면 축 위 점), area, normal, span (원통이 도는 각, 아니면 0)}."""
    try:
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        from OCP.BRepGProp import BRepGProp
        from OCP.GProp import GProp_GProps
        from OCP.GeomAbs import GeomAbs_Cylinder
        from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopoDS import TopoDS
        from OCP.gp import gp_Pnt, gp_Vec
    except ImportError:
        return []
    out = []
    ex = TopExp_Explorer(shape, TopAbs_FACE)
    while ex.More():
        f = TopoDS.Face(ex.Current())
        ex.Next()
        g = GProp_GProps()
        BRepGProp.SurfaceProperties_s(f, g)
        c = g.CentreOfMass()
        pt = (c.X(), c.Y(), c.Z())
        n, span, axis_pt = (0.0, 0.0, 0.0), 0.0, pt
        try:
            ad = BRepAdaptor_Surface(f)
            if ad.GetType() == GeomAbs_Cylinder:
                span = abs(ad.LastUParameter() - ad.FirstUParameter())
                cyl = ad.Cylinder()
                p, d = cyl.Location(), cyl.Axis().Direction()
                t = sum((a - b) * k for a, b, k in zip(pt, (p.X(), p.Y(), p.Z()), (d.X(), d.Y(), d.Z())))
                axis_pt = (p.X() + d.X() * t, p.Y() + d.Y() * t, p.Z() + d.Z() * t)
            u = 0.5 * (ad.FirstUParameter() + ad.LastUParameter())
            v = 0.5 * (ad.FirstVParameter() + ad.LastVParameter())
            q, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
            ad.D1(u, v, q, du, dv)
            nv = du.Crossed(dv)
            if nv.Magnitude() > 1e-12:
                nv.Normalize()
                if f.Orientation() == TopAbs_REVERSED:
                    nv.Reverse()
                n = (nv.X(), nv.Y(), nv.Z())
        except Exception:
            pass
        out.append({"point": pt, "axis_point": axis_pt, "area": g.Mass(), "normal": n, "span": span})
    return out


def _match_occ(faces, occ):
    """(느린 길) FieldCraft 면 중심에 가장 가까운 OCC 면으로 넓이 · 법선 · 구멍/절곡 R 을 채운다."""
    for fi in faces:
        best = None
        for o in occ:
            ref = o["axis_point"] if o["span"] else o["point"]
            d = math.dist(ref, fi.point)
            if best is None or d < best[0]:
                best = (d, o)
        if best and best[0] < 1.0:
            o = best[1]
            fi.area, fi.normal = o["area"], o["normal"]
            if o["span"]:
                fi.hole = o["span"] > 1.9 * math.pi
                fi.bend = not fi.hole


def suggest(faces: list, bbox=None):
    """구속 면 · 하중 면 자동 고르기.

    구속: 구멍이 있으면 구멍 (볼트 체결), 없으면 가장 낮은 수평 큰 면 (바닥에 놓임).
    하중: 가장 높은 수평 큰 면 (위에서 누르는 짐). 수평 면 (법선 ±Z) 을 모르면 (OCC 로 못 맞춤) 넓이 · 높이로만 고른다.
    """
    holes = [f for f in faces if f.hole]
    flats = [f for f in faces if not f.hole and not f.bend]
    amax = max((f.area for f in flats), default=0.0)
    big = [f for f in flats if f.area >= 0.3 * amax] if amax else flats
    horiz = [f for f in big if abs(f.normal[2]) > 0.7]
    pool = horiz or big
    clamp = holes if holes else ([min(pool, key=lambda f: f.point[2])] if pool else [])
    rest = [f for f in pool if f not in clamp] or [f for f in big if f not in clamp] or pool
    load = [max(rest, key=lambda f: f.point[2])] if rest else []
    return clamp, load


def default_size(bbox, thickness: float) -> float:
    """메시 크기 어림: 대각선의 1/40 과 판 두께 × 1.5 중 큰 값 (2 차 요소 1 ~ 2 겹), 1 ~ 20 mm."""
    diag = math.dist(bbox[0], bbox[1]) if bbox else 100.0
    return round(min(20.0, max(1.0, diag / 40.0, (thickness or 1.0) * 1.5)), 1)


# ---------------------------------------------------------------- 해석

@dataclass
class FeaResult:
    body: str
    nodes: int
    elements: int
    size: float
    order: str
    material: str
    e_mpa: float
    yield_mpa: float
    force: tuple
    clamp: list
    load: list
    max_vm: float = 0.0
    vm_node: int = 0
    vm_point: tuple = ()
    max_u: float = 0.0
    u_node: int = 0
    u_point: tuple = ()
    applied: tuple = ()
    reaction: tuple = ()
    moment: tuple = ()
    min_jacobian: float = 0.0
    warnings: list = field(default_factory=list)
    images: dict = field(default_factory=dict)   # 이름 → PNG bytes
    times: dict = field(default_factory=dict)
    version: str = ""

    @property
    def safety(self):
        return self.yield_mpa / self.max_vm if self.max_vm > 0 else float("inf")

    @property
    def balance_err(self):
        """|반력 + 하중| / |하중| (평형 검증, 0 에 가까워야)."""
        f = math.sqrt(sum(a * a for a in self.applied)) if self.applied else 0.0
        if not f or not self.reaction:
            return 0.0
        return math.sqrt(sum((a + b) ** 2 for a, b in zip(self.applied, self.reaction))) / f

    def verdict(self):
        s = self.safety
        if s >= 2.0:
            return "안전", f"최대 von Mises {self.max_vm:,.1f} MPa 는 항복 {self.yield_mpa:,.0f} MPa 의 1/{s:.1f} — 여유 있음"
        if s >= 1.2:
            return "주의", f"안전율 {s:.2f} — 하중 변동 · 용접 · 구멍 가장자리 응력 집중을 보고 판단"
        if s >= 1.0:
            return "위험", f"안전율 {s:.2f} — 항복에 가깝다 (국부 소성 가능)"
        return "항복 초과", f"최대 응력이 항복 강도의 {1 / s:.1f} 배 — 두께 · 리브 · 지지를 바꿔야 함"


def analyze(step_path: str, body: str, *, material: str, force: tuple, clamp: list, load: list,
            size: float, order: str = "quadratic", e_mpa: float = 0.0, nu: float = 0.0, density: float = 0.0,
            yield_mpa: float = 0.0, cli: str = "", progress=None, pictures=True) -> FeaResult:
    """정적 강도 해석 한 번. clamp · load: FaceInfo 또는 면 이름 목록. force: 하중 벡터 (N, 합력)."""
    e0, nu0, d0, ys0 = elastic(material)
    e_mpa, nu, density, yield_mpa = e_mpa or e0, nu or nu0, density or d0, yield_mpa or ys0
    clamp_names = [f.name if isinstance(f, FaceInfo) else str(f) for f in clamp]
    load_names = [f.name if isinstance(f, FaceInfo) else str(f) for f in load]
    if not clamp_names or not load_names:
        raise FieldCraftError("구속 면과 하중 면을 하나씩 이상 고르세요.")
    if set(clamp_names) & set(load_names):
        raise FieldCraftError("구속 면과 하중 면이 겹칩니다.")

    def say(msg):
        if progress:
            progress(msg)

    times = {}
    with FieldCraft(cli) as fc:
        t = time.time()
        say("FieldCraft 로 STEP 여는 중…")
        fc.execute("model.units", {"system": "mm-t-s-N-MPa"})
        fc.execute("geometry.open", {"path": os.path.abspath(step_path), "model": "new"})
        say(f"2 차 사면체 메시 만드는 중 (크기 {size:g} mm)…")
        m = fc.execute("mesh.tet.generate", {"body": body, "order": order, "size": float(size)}, timeout=TIMEOUT_SEC)
        mb = (m.get("bodies") or [{}])[0]
        times["mesh"] = time.time() - t
        t = time.time()
        fc.execute("model.material.create", {"name": material, "elastic": {"type": "isotropic", "young": e_mpa, "poisson": nu},
                                             "density": density})
        try:
            fc.execute("model.material.strength", {"name": material, "yield": float(yield_mpa)})   # 안전율 등고선용
        except FieldCraftError:
            pass
        fc.execute("model.set.create", {"name": "All", "geometry": [{"body": body}]})
        fc.execute("model.set.create", {"name": "Clamp", "geometry": [{"body": body, "face": n} for n in clamp_names]})
        fc.execute("model.set.create", {"name": "Load", "geometry": [{"body": body, "face": n} for n in load_names]})
        fc.execute("model.section.create", {"name": "Solid", "set": "All", "material": material, "kind": {"type": "solid"}})
        fc.execute("model.boundary_condition.create", {"name": "Fix", "type": "fixed", "target": {"set": "Clamp"}})
        fc.execute("model.load.create", {"name": "F", "type": "force", "target": {"set": "Load"},
                                         "vector": [float(x) for x in force], "distribution": "total"})
        fc.execute("model.step.create", {"name": "Static", "procedure": {"type": "static"},
                                         "boundary_conditions": ["Fix"], "loads": ["F"]})
        chk = fc.execute("model.check")
        warnings = [d.get("message", "") for d in chk.get("diagnostics", [])]
        if chk.get("errors"):
            raise FieldCraftError("모델 검사 오류: " + "; ".join(warnings))
        say("정적 해석 푸는 중…")
        s = fc.execute("solve.static", {"step": "Static"}, timeout=TIMEOUT_SEC)
        times["solve"] = time.time() - t
        warnings += [str(w) for w in s.get("warnings", [])]
        res = FeaResult(body, int(mb.get("nodes", 0)), int(mb.get("elements", 0)), size, order, material, e_mpa, yield_mpa,
                        tuple(force), clamp_names, load_names, warnings=warnings, times=times,
                        version=str(fc.server.get("version", "")))
        res.max_vm = float((s.get("max_von_mises") or {}).get("value", 0.0))
        res.vm_node = int((s.get("max_von_mises") or {}).get("node", 0))
        res.max_u = float((s.get("max_displacement") or {}).get("value", 0.0))
        res.u_node = int((s.get("max_displacement") or {}).get("node", 0))
        res.applied = tuple(s.get("applied_total") or ())
        res.reaction = tuple(s.get("reaction_total") or ())
        try:
            rr = fc.execute("results.reactions", {"step": "Static"})
            res.moment = tuple((rr.get("total") or {}).get("moment") or ())
        except FieldCraftError:
            pass
        try:
            q = (mb.get("quality") or {}).get("mesh") or {}
            res.min_jacobian = float(q.get("min_scaled_jacobian", 0.0))
        except Exception:
            pass
        # 최대 응력 · 변위 절점의 좌표 (CSV 로 — 절점 응답에는 좌표가 없다)
        nodes = [n for n in (res.vm_node, res.u_node) if n]
        if nodes:
            fd, tmp = tempfile.mkstemp(suffix=".csv")
            os.close(fd)
            try:
                fc.execute("results.export.csv", {"what": "probe", "path": tmp, "step": "Static", "nodes": nodes})
                pts = _csv_points(tmp)
                res.vm_point = pts.get(res.vm_node, ())
                res.u_point = pts.get(res.u_node, ())
            except FieldCraftError:
                pass
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
        if pictures:
            t = time.time()
            say("결과 그림 만드는 중…")
            try:
                fc.execute("view.style", {"style": "shaded"})            # 요소 선을 빼야 색이 보인다
            except FieldCraftError:
                pass
            bbox = _bbox(fc, body)
            diag = math.dist(bbox[0], bbox[1]) if bbox else 100.0
            shots = [
                ("응력 von Mises", {"field": "von_mises", "deformed": True, "scale": "auto"}, {"view": "iso"}),
                ("응력 (뒤쪽)", {"field": "von_mises", "deformed": True, "scale": "auto"},
                 {"camera": {"yaw": 135, "pitch": 30, "fit": True}}),
                ("안전율 (항복 ÷ 응력)", {"field": "safety_factor", "deformed": False, "range": {"min": 0.0, "max": 5.0}},
                 {"view": "iso"}),
                ("변위 (과장)", {"field": "displacement", "deformed": True, "scale": "auto"}, {"view": "iso"}),
            ]
            if res.vm_point:
                shots.append(("최대 응력 자리 확대", {"field": "von_mises", "deformed": False},
                              {"camera": {"yaw": -45, "pitch": 30, "target": list(res.vm_point), "distance": diag * 0.35}}))
            for name, show, cam in shots:
                try:
                    err, j, _ = fc.tool("show_results", dict(step="Static", **show))
                    if err:
                        res.warnings.append(f"그림 {name}: {j}")
                        continue
                    res.images[name] = fc.screenshot(width=1000, height=680, **cam)
                except FieldCraftError as e:
                    res.warnings.append(f"그림 {name}: {e}")
            if res.vm_point:
                try:                                                # 최대 응력 자리를 지나는 단면
                    fc.tool("show_results", {"step": "Static", "field": "von_mises", "deformed": False})
                    res.images["응력 단면 (최대 자리)"] = fc.screenshot(width=1000, height=680, view="iso",
                                                                     section=f"y={res.vm_point[1]:.3f}")
                except FieldCraftError as e:
                    res.warnings.append(f"그림 단면: {e}")
            times["pictures"] = time.time() - t
    return res


def _bbox(fc, body):
    try:
        for b in fc.execute("geometry.bodies"):
            if b.get("name") == body:
                return b.get("bbox")
    except FieldCraftError:
        pass
    return None


def _csv_points(path):
    out = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:                                        # 열 이름은 "x [mm]" 처럼 단위가 붙는다
                col = {k.split()[0]: v for k, v in row.items() if k}
                out[int(float(col.get("node", "0")))] = (float(col["x"]), float(col["y"]), float(col["z"]))
            except (KeyError, ValueError, IndexError):
                continue
    return out


def write_step(shape, path: str):
    """우리 OCC 형상 하나를 STEP 으로 (FieldCraft 가 읽도록, mm)."""
    from .loader import save_step
    return save_step(shape, path)
