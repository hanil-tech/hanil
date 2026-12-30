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
QUICK_SEC = 180               # 그 밖의 명령 (열기 · 면 읽기)
PICTURE_SEC = 90              # 그림 한 장 — 넘기면 그림은 포기하고 수치만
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

    def screenshot(self, timeout: float | None = None, **args) -> bytes:
        err, j, imgs = self.tool("screenshot", args, timeout=timeout)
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
    def facing(self):
        """면이 향한 쪽 — 위 · 아래 · 옆 (+X/−X/+Y/−Y)."""
        nx, ny, nz = self.normal
        if abs(nz) > 0.7:
            return "위" if nz > 0 else "아래"
        if abs(nx) >= abs(ny):
            return "옆 +X" if nx > 0 else "옆 −X"
        return "옆 +Y" if ny > 0 else "옆 −Y"

    @property
    def label(self):
        kind = "구멍" if self.hole else "절곡 R" if self.bend else "면"
        n = self.name.split(":")[-1]
        side = "" if self.hole or self.bend or not any(self.normal) else f" · {self.facing}"
        return (f"{kind} {n} — 중심 ({self.point[0]:.0f}, {self.point[1]:.0f}, {self.point[2]:.0f})"
                + (f" · {self.area:,.0f} mm²" if self.area else "") + side)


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
    height = (bbox[1][2] - bbox[0][2]) if bbox else 0.0
    if not holes and clamp and height > 0 and clamp[0].point[2] > bbox[0][2] + 0.5 * height:
        # 큰 수평 면이 맨 위에만 있는 부품 (그레이팅 덮개: 윗판 아래로 리브) — 윗판은 짐을 받는 쪽이니 구속은 가장 낮은 작은 면들 (리브 밑)
        low = [f for f in flats if abs(f.normal[2]) > 0.7 and f.point[2] < bbox[0][2] + max(0.05 * height, 0.5)]
        # 덮개는 틀 위에 가장자리로 얹히므로 — 테두리 가까운 (평면 크기의 8 % 안) 밑면만 받친다. 없으면 밑면 모두
        lx, ly = bbox[1][0] - bbox[0][0], bbox[1][1] - bbox[0][1]
        edge = max(0.08 * max(lx, ly), 30.0)
        rim = [f for f in low if f.point[0] < bbox[0][0] + edge or f.point[0] > bbox[1][0] - edge
               or f.point[1] < bbox[0][1] + edge or f.point[1] > bbox[1][1] - edge]
        if rim or low:
            clamp = sorted(rim or low, key=lambda f: -f.area)[:40]
    zc = [f.point[2] for f in clamp]
    # 하중: 구속 면과 같은 판의 반대쪽 (높이가 거의 같은 면 — 눌러 봐야 판 두께만 눌림) 은 빼고, 가장 높은 수평 면들 (테두리 · 플랜지).
    # 같은 높이 (0.5 mm 안) 에 여러 면이 있으면 모두 — 쟁반 테두리처럼 여러 조각일 때.
    cand = [f for f in flats if abs(f.normal[2]) > 0.7 and f not in clamp
            and not any(abs(f.point[2] - z) < max(0.05 * height, 0.5) for z in zc)]
    if not cand:
        cand = [f for f in pool if f not in clamp] or [f for f in big if f not in clamp] or [f for f in flats if f not in clamp]
    if not cand:
        return clamp, []
    top = max(f.point[2] for f in cand)
    load = [f for f in cand if f.point[2] > top - 0.5]
    if sum(f.area for f in load) < 0.02 * amax:                  # 너무 작은 조각뿐이면 그냥 가장 넓은 후보
        load = [max(cand, key=lambda f: f.area)]
    return clamp, load


def default_size(bbox, thickness: float) -> float:
    """메시 크기 어림: 대각선의 1/40 과 판 두께 × 1.5 중 큰 값 (2 차 요소 1 ~ 2 겹), 1 ~ 20 mm."""
    diag = math.dist(bbox[0], bbox[1]) if bbox else 100.0
    return round(min(20.0, max(1.0, diag / 40.0, (thickness or 1.0) * 1.5)), 1)


MIDSURFACE_MAX_FACES = 300                                   # 이보다 면이 많으면 FieldCraft 중립면이 10 분 넘게 걸린다 (1,454 면 부품에서 확인)
SOLID_ONLY = ("heat", "thermal", "impact")                  # 쉘로 풀지 않는 종류 (열전도 · 열응력 · 명시적 낙하)
PROPOSE_SEC = 120                                            # 벽 목록 묻기 — 이것도 넘기면 중립면은 가망이 없다
MID_SEC = 420                                                # 중립면 시간 제한 — 넘으면 사면체 (한계 올림) 로
SHELL_KIND = "tri3"                                          # quad4 는 작은 절곡 R 위에서 뒤틀려 (warped) 풀이가 거부된다


def pick_element(bbox, thickness: float, size: float, kind: str = "static") -> str:
    """자동 고름: 열 · 낙하는 솔리드. 요소가 판 두께의 2.5 배보다 크거나 (사면체가 두께를 못 나눔) 부품이 800 mm 를 넘으면 쉘."""
    if kind in SOLID_ONLY:
        return "solid"
    diag = math.dist(bbox[0], bbox[1]) if bbox else 100.0
    if thickness and size > 2.5 * thickness:
        return "shell"
    if diag > 800.0:
        return "shell"
    return "solid"


def grid_surface_help(msg: str) -> str:
    """격자 (finite cell) 풀이가 '표면이 솔리드를 못 닫는다' 고 거절했을 때 — 어디가 문제인지와 고치는 법을 한국어로.
    FieldCraft 는 부품 표면이 닫힌 한 겹이어야 셀 안팎을 가른다: 모서리 하나에 면 4 장 (두 몸체가 면·선으로 겹치거나 맞닿음),
    꼭짓점에서 떨어진 두 겹이 만남 (바 끝이 점으로만 닿음) 이면 못 푼다."""
    import re as _re
    spots = _re.findall(r"at \(([-\d.]+), ([-\d.]+), ([-\d.]+)\) mm", msg)
    m = _re.search(r"(\d+) defects", msg)
    n = m.group(1) if m else "여러"
    where = ""
    if spots:
        pts = [f"({float(x):g}, {float(y):g}, {float(z):g})" for x, y, z in spots[:3]]
        where = "\n문제 자리 (mm, 처음 몇 곳): " + " · ".join(pts) + ("  …" if len(spots) > 3 else "")
    why = []
    if "shared by 4" in msg or "shared by 3" in msg:
        why.append("모서리 하나에 면이 3 ~ 4 장 붙어 있음 — 부품 둘이 면끼리 포개지거나 (예: 바가 윗판을 뚫고 지나가며 옆면이 윗판 구멍 벽과 겹침) 선으로만 맞닿음")
    if "separate sheets" in msg or "vertex joins" in msg:
        why.append("꼭짓점 하나에서 떨어진 두 겹이 만남 — 바 끝이 다른 바에 점으로만 닿음 (갈매기바 끝 등)")
    if not why:
        why.append("부품 표면이 닫힌 한 겹이 아님 — 몸체가 겹치거나 점 · 선으로만 닿음")
    return (f"격자 (finite cell) 풀이가 이 부품을 못 받음: 표면이 솔리드를 닫지 못함 (결함 {n} 곳).{where}\n"
            f"원인: {' / '.join(why)}.\n\n"
            "→ 고치는 법 (CAD 에서, 셋 중 하나):\n"
            "  1) 겹치는 부품을 하나로 합치기 (Boolean 합집합) 한 뒤 STEP 으로 다시 내보내기\n"
            "  2) 점 · 선으로만 닿는 부품은 0.5 ~ 1 mm 겹치게 늘리거나, 맞닿는 자리에서 0.5 mm 띄우기\n"
            "  3) 윗판 · 덮개판을 뚫고 지나가는 바는 그 판 아래에서 끊기 (판 두께만큼 짧게)\n"
            "그 뒤 [해석] 을 다시 실행. 부품 하나만 고르려면 [모델] 을 '솔리드' 로 바꾸고 메시를 키워 보는 방법도 있다.\n\n"
            f"FieldCraft 원문: {msg[:400]}")


def default_size_for(bbox, thickness: float, element: str) -> float:
    """쉘은 두께와 무관하게 대각선의 1/80 (3 ~ 40 mm — 삼각 판 요소는 싸서 촘촘히), 솔리드는 default_size."""
    diag = math.dist(bbox[0], bbox[1]) if bbox else 100.0
    if element == "grid":
        return round(max(4.0, 1.2 * (thickness or 1.0), min(20.0, diag / 70.0)), 1)      # 셀: 두께의 1.2 배 ~ 대각선/70
    if element == "shell":
        return round(min(40.0, max(3.0, diag / 80.0)), 1)
    return default_size(bbox, thickness)


def _face_points(fc, body: str, names: list, known: dict | None = None) -> dict:
    """면 이름 → 중심점. known (FaceInfo 에서 온 것) 에 없는 것만 FieldCraft 에 묻는다 (중립면을 만들기 전에 불러야 한다)."""
    pts = dict(known or {})
    ask = [n for n in names if n not in pts]
    if ask:
        err, j, _ = fc.tool("batch", {"commands": [{"command": "geometry.centre", "params": {"geometry": [{"body": body, "face": n}]}} for n in ask]})
        rs = (j or {}).get("results", []) if not err else []
        for k, n in enumerate(ask):
            r = rs[k] if k < len(rs) else {}
            r = r.get("result", r) if isinstance(r, dict) else {}
            if r.get("point"):
                pts[n] = tuple(r["point"])
    return pts


def _midsurface(fc, body: str, thickness: float, names: list, points: dict):
    """솔리드 → 중립면 (geometry.midsurface). → (중립면 몸체, {솔리드 면 이름: [geometry 항목]}, 두께, 경고).

    벽 (두 면이 마주 보는 판) 의 면은 중립면의 면 `mid:a&b` 로, 판의 얇은 끝 (rim, 절곡 끝 · 플랜지 끝) 은 중립면의 가장자리 (edge) 로 간다
    — 중심이 가장 가까운 변 (거리 < 두께 × 2 + 1 mm).
    """
    args = {"name": "Mid", "body": body}
    if thickness:
        args["max_thickness"] = float(thickness) * 1.6 + 0.5
    warn = []
    try:                                                   # 먼저 벽 목록만 (빠름) — 또렷한 벽만 넘겨 결정이 필요한 벽에서 멈추지 않게
        prop = fc.execute("geometry.midsurface.propose", dict(body=body, **({"max_thickness": args["max_thickness"]} if thickness else {})),
                          timeout=PROPOSE_SEC)
        clear = [{"a": w["a"], "b": w["b"]} for w in prop.get("walls", []) if w.get("clear")]
        unclear = [w for w in prop.get("walls", []) if not w.get("clear")]
        if clear and len(clear) < len(prop.get("walls", [])):
            args["walls"] = clear
            warn.append(f"결정이 필요한 벽 {len(unclear)} 개는 빼고 또렷한 벽 {len(clear)} 개로 중립면을 만들었다")
        if not thickness and prop.get("max_thickness"):
            args["max_thickness"] = float(prop["max_thickness"])
    except FieldCraftError as e:
        if "응답하지 않았습니다" in str(e):
            raise FieldCraftError("벽 목록을 묻는 데만 2 분이 넘음 (면이 너무 많은 부품)") from e
        _log(f"midsurface.propose: {e}")
    m = fc.execute("geometry.midsurface", args, timeout=MID_SEC)
    mid = m["body"]
    unc = m.get("uncovered") or []
    n_sheets = len(m.get("sheets") or [])
    if unc and (len(unc) > 2 * max(n_sheets, 1) or len(unc) > 12):
        fc.execute("geometry.midsurface.delete", {"name": "Mid"})
        raise FieldCraftError(f"중립면이 부품을 다 덮지 못함 — 벽 {n_sheets} 개를 만들었지만 면 {len(unc)} 개가 벽이 아님 (복잡한 곡면 · 두께가 다른 곳)")
    wall = {}
    for sh in m.get("sheets", []):
        for f in sh.get("faces", []):
            wall.setdefault(sh["a"], []).append(f)
            wall.setdefault(sh["b"], []).append(f)
    ths = [float(t.get("thickness", 0)) for t in m.get("thicknesses", []) if t.get("thickness")]
    th = max(ths) if ths else float(thickness or 1.0)
    if len(set(round(t, 2) for t in ths)) > 1:
        warn.append(f"두께가 여러 가지 ({', '.join(f'{t:g}' for t in sorted(set(round(t, 2) for t in ths)))} mm) — 가장 두꺼운 {th:g} mm 로 풀었다")
    geom = {}
    rims = [n for n in names if n not in wall]
    if rims:
        bd = next((b for b in fc.execute("geometry.bodies") if b.get("name") == mid), {})
        edges = bd.get("edges", [])
        cents = []
        for i in range(0, len(edges), 50):
            chunk = edges[i:i + 50]
            err, j, _ = fc.tool("batch", {"commands": [{"command": "geometry.centre", "params": {"geometry": [{"body": mid, "edge": e["name"]}]}}
                                                        for e in chunk]})
            rs = (j or {}).get("results", []) if not err else []
            for k, e in enumerate(chunk):
                r = rs[k] if k < len(rs) else {}
                r = r.get("result", r) if isinstance(r, dict) else {}
                cents.append((e["name"], tuple(r.get("point") or ()), float(e.get("length", 0) or 0)))
        for n in rims:
            c = tuple(points.get(n) or ())
            best = min(((math.dist(c, ec), en) for en, ec, _ in cents if ec and c), default=None)
            if best and best[0] <= th * 2 + 1.0:
                geom[n] = [{"body": mid, "edge": best[1]}]
            else:
                warn.append(f"면 {n} 은 중립면에 짝이 없어 (벽도 끝도 아님) 빠졌다")
    for n in names:
        if n in wall:
            geom[n] = [{"body": mid, "face": f} for f in wall[n]]
    return mid, geom, th, warn


# ---------------------------------------------------------------- 해석

# ---------------------------------------------------------------- 해석 종류

# FieldCraft 0.11.0 이 푸는 해석 가운데 판금 부품에 뜻이 있는 것. (유체 · 전자기 · 공동 공진은 부품 강도가 아니라 뺐다.)
# 각 항목: (키, 이름, 한 줄 설명, 하중 면 쓰나, 구속 면 쓰나, 힘 (N) 쓰나)
ANALYSES = [
    ("static",    "정적 강도",      "하중을 걸어 응력 · 처짐 · 안전율 (선형 탄성)",                        True,  True,  True),
    ("plastic",   "소성 · 대변형",  "항복 뒤 영구 변형까지 — 비선형 (소성 + 큰 변형)",                     True,  True,  True),
    ("frequency", "고유 진동수",    "공진 주파수와 모드 모양 (구속만, 하중 없음)",                          False, True,  False),
    ("buckle",    "좌굴",           "눌러서 꺾이는 임계 하중 (선형 좌굴, 하중 배수 λ)",                    True,  True,  True),
    ("harmonic",  "조화 진동 응답", "진동수를 훑으며 가진할 때 주파수별 진폭 (공진 봉우리)",               True,  True,  True),
    ("psd",       "랜덤 진동 (PSD)", "차량 · 운송 진동 스펙트럼에서 3σ 응력 · 변위 (모드 중첩)",            False, True,  False),
    ("heat",      "열전도",         "뜨거운 면 온도 → 온도 분포 · 열 흐름 (정상 상태)",                    True,  True,  False),
    ("thermal",   "열응력",         "온도 차 · 열팽창이 만드는 응력 · 변형 (열 + 구조 연성)",              True,  True,  False),
    ("transient", "과도 응답",      "갑자기 건 하중의 시간 응답 (진동 · 최대 변위, 암시적 동해석)",        True,  True,  True),
    ("impact",    "낙하 충격",      "높이에서 바닥에 떨어질 때 응력 · 소성 (명시적 동해석, 오래 걸림)",    False, False, False),
]
ANALYSIS_BY_KEY = {a[0]: a for a in ANALYSES}

# 열 물성 (mm-t-s-N-MPa: 열전도율 mW/mm/K = W/m/K 와 수치 같음, 비열 mJ/t/K = J/kg/K × 1e6, 팽창 1/K)
# 출처: ASM Handbook Vol.1 / Engineering ToolBox 대표값 — 탄소강 50 W/mK · 460 J/kgK · 12e-6, 스테인리스 304 16 · 500 · 17e-6,
#       알루미늄 5052 ~ 200 · 900 · 23e-6, 구리 390 · 385 · 17e-6 (https://www.engineeringtoolbox.com/thermal-conductivity-metals-d_858.html)
THERMAL = {"steel": (50.0, 460.0e6, 12e-6), "sus": (16.0, 500.0e6, 17e-6), "al": (200.0, 900.0e6, 23e-6), "cu": (390.0, 385.0e6, 17e-6)}
G_MM = 9810.0                 # 중력 mm/s²
GRAVITY = 9.80665             # N → kgf


def material_kind(code: str) -> str:
    return "sus" if code.startswith("SUS") else "al" if code.startswith("AL") else "cu" if code.startswith("C") else "steel"


def thermal(code: str):
    """재질 코드 → (열전도율 mW/mm/K, 비열 mJ/t/K, 선팽창 계수 1/K)."""
    return THERMAL[material_kind(code)]


# 해석별 입력 기본값 (창의 칸과 1:1)
DEFAULTS = {
    "hardening": 0.0,          # MPa — 0 이면 E/100 (양선형 경화 어림)
    "modes": 6,                # 고유 진동수 · 좌굴 모드 수
    "excite_hz": 0.0,          # 가진 주파수 (알면 — 공진 여부 판단), 0 = 모름
    "start_hz": 10.0, "stop_hz": 2000.0, "points": 40, "damping": 0.03,   # 조화 · PSD (구조 감쇠 η / 임계 감쇠비 ζ)
    "psd_g2hz": 0.04, "psd_lo": 20.0, "psd_hi": 2000.0,                   # 랜덤 진동 — MIL-STD-810 일반 운송 대표값 0.04 g²/Hz
    "t_hot": 120.0, "t_amb": 20.0, "film": 10.0,                         # 열 — 뜨거운 면 °C · 주변 °C · 대류 계수 W/m²K
    "end_ms": 20.0, "inc_ms": 0.1, "beta": 1e-5,                         # 과도 — 시간 ms · 증분 ms · 강성 비례 감쇠 s
    "drop_mm": 500.0, "impact_ms": 1.0,                                  # 낙하 높이 mm · 해석 시간 ms
    "thickness": 0.0,                                                    # 판 두께 mm (명시적 해석의 질량 조정 기준) — 창이 채움
}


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
    movies: dict = field(default_factory=dict)   # 이름 → GIF bytes (변형 흔들기 · 모드 진동 · 시간 프레임)
    element: str = "solid"                        # solid (사면체) | shell (중립면 쉘 tri3) | grid (격자 finite cell, 메시 없이)
    thickness: float = 0.0                        # 쉘 두께 (mm)
    times: dict = field(default_factory=dict)
    version: str = ""
    kind: str = "static"
    opts: dict = field(default_factory=dict)
    rows: list = field(default_factory=list)      # 정적 말고 다른 해석의 수치 표 [항목, 값, 비고]
    judge: tuple = ()                             # (판정 낱말, 까닭) — 비어 있으면 정적 안전율 판정
    modes: list = field(default_factory=list)     # 고유 진동수 · 좌굴 모드 [{mode, frequency|load_factor, …}]
    extra: dict = field(default_factory=dict)

    @property
    def label(self):
        return ANALYSIS_BY_KEY.get(self.kind, ANALYSES[0])[1]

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
        if self.judge:
            return tuple(self.judge)
        s = self.safety
        if s >= 2.0:
            return "안전", f"최대 von Mises {self.max_vm:,.1f} MPa 는 항복 {self.yield_mpa:,.0f} MPa 의 1/{s:.1f} — 여유 있음"
        if s >= 1.2:
            return "주의", f"안전율 {s:.2f} — 하중 변동 · 용접 · 구멍 가장자리 응력 집중을 보고 판단"
        if s >= 1.0:
            return "위험", f"안전율 {s:.2f} — 항복에 가깝다 (국부 소성 가능)"
        return "항복 초과", f"최대 응력이 항복 강도의 {1 / s:.1f} 배 — 두께 · 리브 · 지지를 바꿔야 함"


def _stress_judge(max_vm, yield_mpa, what="최대 응력"):
    s = yield_mpa / max_vm if max_vm > 0 else float("inf")
    if s >= 2.0:
        return "안전", f"{what} {max_vm:,.1f} MPa — 항복 {yield_mpa:,.0f} MPa 의 1/{s:.1f}"
    if s >= 1.2:
        return "주의", f"{what} {max_vm:,.1f} MPa — 안전율 {s:.2f}"
    if s >= 1.0:
        return "위험", f"{what} {max_vm:,.1f} MPa — 항복에 가깝다 (안전율 {s:.2f})"
    return "항복 초과", f"{what} {max_vm:,.1f} MPa 가 항복 {yield_mpa:,.0f} MPa 의 {1 / s:.1f} 배"


def _val(d, key):
    v = (d.get(key) or {}) if isinstance(d, dict) else {}
    return float(v.get("value", 0.0) or 0.0), int(v.get("node", 0) or 0)


def analyze(step_path: str, body: str, *, material: str, force: tuple = (0, 0, 0), clamp: list = (), load: list = (),
            size: float, order: str = "quadratic", e_mpa: float = 0.0, nu: float = 0.0, density: float = 0.0,
            yield_mpa: float = 0.0, cli: str = "", progress=None, pictures=True, partial=None,
            kind: str = "static", opts: dict | None = None, bbox=None, movies=True, element: str = "auto",
            thickness: float = 0.0) -> FeaResult:
    """해석 한 번 — kind 로 종류를 고른다 (ANALYSES). clamp · load: FaceInfo 또는 면 이름 목록. force: 하중 벡터 (N, 합력).

    element: "solid" (2 차 사면체 — 작은 부품, 가장 정확), "shell" (중립면 + 쉘 quad4 — 얇고 큰 판금, 수십 배 빠름),
    "auto" (pick_element 로 고름). 사면체 메시가 한계 (Steiner 점) 로 실패하면 쉘로 다시 한다.

    흐름: STEP 열기 → 메시 → 재질 (탄성 · 항복 · 열 · 소성) → 집합 · 단면 · 구속 → 종류별 하중 · 단계 · 풀기 → 수치 (partial) → 그림.
    """
    o = dict(DEFAULTS)
    o.update(opts or {})
    _, label, _, use_load, use_clamp, use_force = ANALYSIS_BY_KEY.get(kind, ANALYSES[0])
    e0, nu0, d0, ys0 = elastic(material)
    e_mpa, nu, density, yield_mpa = e_mpa or e0, nu or nu0, density or d0, yield_mpa or ys0
    cond, cp, alpha = thermal(material)
    clamp_names = [f.name if isinstance(f, FaceInfo) else str(f) for f in clamp]
    load_names = [f.name if isinstance(f, FaceInfo) else str(f) for f in load]
    if use_clamp and not clamp_names:
        raise FieldCraftError("구속 면을 하나 이상 고르세요.")
    if use_load and not load_names:
        raise FieldCraftError("하중 면 (또는 뜨거운 면) 을 하나 이상 고르세요." if kind in ("heat", "thermal") else "하중 면을 하나 이상 고르세요.")
    if set(clamp_names) & set(load_names):
        raise FieldCraftError("구속 면과 하중 면이 겹칩니다.")
    if use_force and not any(force):
        raise FieldCraftError("하중이 0 입니다.")

    def say(msg):
        if progress:
            progress(msg)

    times = {}
    with FieldCraft(cli) as fc:
        t = time.time()
        say("FieldCraft 로 STEP 여는 중…")
        fc.execute("model.units", {"system": "mm-t-s-N-MPa"})
        fc.execute("geometry.open", {"path": os.path.abspath(step_path), "model": "new"})
        if bbox is None:
            bbox = _bbox(fc, body)
        n_body_faces = 0
        try:
            n_body_faces = len(next((b.get("faces", []) for b in fc.execute("geometry.bodies") if b.get("name") == body), []))
        except FieldCraftError:
            pass
        if kind == "impact" and order == "quadratic":
            order = "linear"                                   # 명시적 동해석은 1 차 요소 (2 차는 시간 증분이 너무 작다)
        if element == "auto":
            element = pick_element(bbox, thickness, size, kind)
        if element == "shell" and kind in SOLID_ONLY:
            element = "solid"
        warnings = []
        part_body = body                                     # 결과에 적을 원래 몸체 이름
        face_geom = None
        sh_thick = 0.0
        if element == "solid":
            say(f"{'2 차' if order == 'quadratic' else '1 차'} 사면체 메시 만드는 중 (크기 {size:g} mm)…")
            try:
                m = fc.execute("mesh.tet.generate", {"body": body, "order": order, "size": float(size)}, timeout=TIMEOUT_SEC)
            except FieldCraftError as e:
                if "limit reached" not in str(e) and "Steiner" not in str(e) or kind in SOLID_ONLY:
                    raise FieldCraftError(f"{e}\n\n→ 메시 크기를 키우거나 (지금 {size:g} mm), 얇고 큰 판금이면 [요소] 를 '쉘' 로 바꿔 보세요.") from e
                warnings.append(f"사면체 메시가 한계에 걸려 (얇은 판에 비해 요소가 너무 큼) 중립면 쉘로 풀었다 — {str(e)[:120]}")
                element = "shell"
        if element in ("shell", "grid") and n_body_faces > MIDSURFACE_MAX_FACES and kind == "static" or element == "grid":
            # 격자 (finite cell): 체적 메시 없이 부품 표면을 격자 셀에 묻어 푼다 — 슬롯 · 리브가 많아 사면체 · 중립면이 안 되는 부품 (정적만)
            if element != "grid":
                warnings.append(f"면이 {n_body_faces:,} 개로 많아 (슬롯 · 리브가 많은 부품) 중립면 · 사면체 대신 격자 (finite cell) 로 풀었다")
            element = "grid"
            # 셀 크기: 고른 메시 크기를 따르되 판 두께의 1.2 배 아래로는 안 내려간다 (5 mm 바 그레이팅은 6 mm 셀이 정밀, 15 mm 셀은 거칠다).
            # 강성 한계에 걸리면 아래에서 1.4 배씩 키워 다시 한다 (995 × 390 덮개: 13.4 → 18.8)
            size = max(4.0, 1.2 * float(thickness or 0.0), float(size))
            mb = {}
        elif element == "shell" and n_body_faces > MIDSURFACE_MAX_FACES:
            warnings.append(f"면이 {n_body_faces:,} 개로 많아 (슬롯 · 리브가 많은 부품) 중립면을 건너뛰고 사면체 (한계 올림) 로 풀었다 — 오래 걸린다")
            element = "solid"
            order = "linear"                                 # 수십만 요소 — 2 차면 절점이 네 배라 풀기가 너무 무겁다
            size = max(float(size), default_size(bbox, thickness))
            say(f"1 차 사면체 메시 (한계 올림, 크기 {size:g} mm — 면이 많아 몇 분 걸림)…")
            m = fc.execute("mesh.tet.generate", {"body": body, "order": order, "size": float(size), "max_steiner": 2000000,
                                                 "tolerance": max(0.05, float(size) / 10.0), "curvature_angle": 45}, timeout=TIMEOUT_SEC)
            mb = (m.get("bodies") or [{}])[0]
        elif element == "shell":
            say("중립면 (판 두께의 가운데 면) 만드는 중…")
            pts = _face_points(fc, body, clamp_names + load_names,
                               {f.name: f.point for f in list(clamp) + list(load) if isinstance(f, FaceInfo)})
            try:
                mid_body, face_geom, sh_thick, mid_warn = _midsurface(fc, body, thickness, clamp_names + load_names, pts)
            except FieldCraftError as e:
                # 중립면이 안 되는 부품 (벽 짝이 안 맞음 · 시간 초과) → 사면체로, 다만 한계를 올리고 테셀레이션을 거칠게
                warnings.append(f"중립면을 만들지 못해 사면체로 풀었다 (한계 올림) — {str(e)[:160]}")
                face_geom = None
                element = "solid"
                order = "linear"
                size = max(float(size), default_size(bbox, thickness))      # 쉘용 잔 크기 그대로면 사면체가 너무 많다
                say(f"중립면 실패 → 1 차 사면체 메시 (한계 올림, 크기 {size:g} mm)…")
                m = fc.execute("mesh.tet.generate", {"body": body, "order": order, "size": float(size), "max_steiner": 2000000,
                                                     "tolerance": max(0.05, float(size) / 10.0), "curvature_angle": 45},
                               timeout=TIMEOUT_SEC)
                mb = (m.get("bodies") or [{}])[0]
            else:
                warnings += mid_warn
                say(f"쉘 (tri3) 메시 만드는 중 (크기 {size:g} mm)…")
                m = fc.execute("mesh.shell", {"size": float(size), "kind": SHELL_KIND, "body": mid_body}, timeout=TIMEOUT_SEC)
                mb = {"nodes": m.get("nodes", 0), "elements": m.get("elements", 0)}
                body = mid_body
                order = "linear"
        else:
            mb = (m.get("bodies") or [{}])[0]
        times["mesh"] = time.time() - t

        def gitems(names):
            if face_geom is None:
                return [{"body": body, "face": n} for n in names]
            out = []
            for n in names:
                out += face_geom.get(n, [])
            return out
        t = time.time()
        fc.execute("model.material.create", {"name": material, "elastic": {"type": "isotropic", "young": e_mpa, "poisson": nu},
                                             "density": density,
                                             "thermal": {"conductivity": cond, "specific_heat": cp, "expansion": alpha,
                                                         "reference_temperature": float(o["t_amb"])}})
        try:
            fc.execute("model.material.strength", {"name": material, "yield": float(yield_mpa)})   # 안전율 등고선용
        except FieldCraftError:
            pass
        hard = float(o["hardening"]) or e_mpa / 100.0
        if kind in ("plastic", "impact"):
            fc.execute("model.material.plasticity", {"name": material, "plastic": {
                "type": "bilinear", "yield_stress": float(yield_mpa), "hardening_modulus": hard, "hardening": "isotropic"}})
        fc.execute("model.set.create", {"name": "All", "geometry": [{"body": body}]})
        for set_name, names in (("Clamp", clamp_names), ("Load", load_names)):
            if not names:
                continue
            g = gitems(names)
            if not g:
                raise FieldCraftError(f"{'구속' if set_name == 'Clamp' else '하중'} 면 ({', '.join(names[:4])}) 이 중립면에 옮겨지지 않았습니다 "
                                      "(벽도 판 끝도 아닌 면) — [모델] 을 '솔리드' 로 바꾸거나 다른 면을 고르세요.")
            fc.execute("model.set.create", {"name": set_name, "geometry": g})
        if element == "shell":
            fc.execute("model.section.create", {"name": "Shell", "set": "All", "material": material,
                                                "kind": {"type": "shell", "thickness": float(sh_thick)}})
        else:
            fc.execute("model.section.create", {"name": "Solid", "set": "All", "material": material, "kind": {"type": "solid"}})
        bcs, loads = [], []
        if clamp_names and kind != "heat":
            fc.execute("model.boundary_condition.create", {"name": "Fix", "type": "fixed", "target": {"set": "Clamp"}})
            bcs.append("Fix")
        if use_force:
            fc.execute("model.load.create", {"name": "F", "type": "force", "target": {"set": "Load"},
                                             "vector": [float(x) for x in force], "distribution": "total"})
            loads.append("F")
        if kind in ("heat", "thermal"):
            # 뜨거운 면: 온도 지정 (경계 조건), 식는 면 (구속 면): 대류로 열이 빠짐. film W/m²K → mW/mm²/K 는 ×1e-3
            fc.execute("model.boundary_condition.create", {"name": "Hot", "type": "temperature", "target": {"set": "Load"},
                                                           "value": float(o["t_hot"])})
            bcs.append("Hot")
            fc.execute("model.load.create", {"name": "Cool", "type": "convection", "set": "Clamp",
                                             "film": float(o["film"]) * 1e-3, "sink": float(o["t_amb"])})
            loads.append("Cool")

        res = FeaResult(part_body, int(mb.get("nodes", 0)), int(mb.get("elements", 0)), size, order, material, e_mpa, yield_mpa,
                        tuple(force), clamp_names, load_names, times=times, version=str(fc.server.get("version", "")),
                        kind=kind, opts=o, element=element, thickness=float(sh_thick))
        res.warnings += warnings
        try:
            q = (mb.get("quality") or {}).get("mesh") or {}
            res.min_jacobian = float(q.get("min_scaled_jacobian", 0.0))
        except Exception:
            pass
        fmag = math.sqrt(sum(float(a) ** 2 for a in force))
        shots = []                                           # (그림 이름, show_results 인자, screenshot 인자, 먼저 할 명령)
        step_name = "Static"

        def make_step(name, procedure, **extra):
            d = {"name": name, "procedure": procedure, "boundary_conditions": list(bcs), "loads": list(loads)}
            d.update(extra)
            fc.execute("model.step.create", d)

        def check():
            chk = fc.execute("model.check")
            res.warnings += [d.get("message", "") for d in chk.get("diagnostics", [])]
            if chk.get("errors"):
                raise FieldCraftError("모델 검사 오류: " + "; ".join(res.warnings))

        def points_of(step, nodes):
            nodes = [n for n in nodes if n]
            if not nodes:
                return {}
            fd, tmp = tempfile.mkstemp(suffix=".csv")
            os.close(fd)
            try:
                fc.execute("results.export.csv", {"what": "probe", "path": tmp, "step": step, "nodes": nodes})
                return _csv_points(tmp)
            except FieldCraftError:
                return {}
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)

        def take_static(s, step):
            res.max_vm, res.vm_node = _val(s, "max_von_mises")
            res.max_u, res.u_node = _val(s, "max_displacement")
            res.applied = tuple(s.get("applied_total") or ())
            res.reaction = tuple(s.get("reaction_total") or ())
            res.warnings += [str(w) for w in s.get("warnings", [])]
            pts = points_of(step, (res.vm_node, res.u_node))
            res.vm_point, res.u_point = pts.get(res.vm_node, ()), pts.get(res.u_node, ())

        def stress_shots(step, deformed=True):
            diag = math.dist(bbox[0], bbox[1]) if bbox else 100.0
            out = [("응력 von Mises", {"step": step, "field": "von_mises", "deformed": deformed, "scale": "auto"}, {"view": "iso"}, None),
                   # 처짐 등고선 — 변형 없이 띠 9 개, 판을 내려다보는 각도 (판 전체에 퍼진 처짐 모양이 한눈에)
                   ("처짐 (등고선)", {"step": step, "field": "displacement", "deformed": False}, {"camera": {"yaw": -35, "pitch": 40, "fit": True}},
                    ("view.isolate", {"items": [{"kind": "body", "name": body}]}),          # 하중 · 구속 기호 없이 판만
                    ("results.contour", {"step": step, "field": "displacement", "bands": 9})),
                   ("응력 (등고선)", {"step": step, "field": "von_mises", "deformed": False}, {"camera": {"yaw": -35, "pitch": 40, "fit": True}},
                    None, ("results.contour", {"step": step, "field": "von_mises", "bands": 9})),
                   ("응력 (뒤쪽)", {"step": step, "field": "von_mises", "deformed": deformed, "scale": "auto"},
                    {"camera": {"yaw": 135, "pitch": 30, "fit": True}}, ("view.show_all", {})),
                   ("안전율 (항복 ÷ 응력)", {"step": step, "field": "safety_factor", "deformed": False, "range": {"min": 0.0, "max": 5.0}},
                    {"view": "iso"}, None),
                   ("변위 (과장)", {"step": step, "field": "displacement", "deformed": True, "scale": "auto"}, {"view": "iso"}, None)]
            if res.vm_point:
                out.append(("최대 응력 자리 확대", {"step": step, "field": "von_mises", "deformed": False},
                            {"camera": {"yaw": -45, "pitch": 30, "target": list(res.vm_point), "distance": diag * 0.35}}, None))
                out.append(("응력 단면 (최대 자리)", {"step": step, "field": "von_mises", "deformed": False},
                            {"view": "iso", "section": f"y={res.vm_point[1]:.3f}"}, None))
            return out

        # ---------------- 종류별
        if kind == "static" and element == "grid":
            make_step("Static", {"type": "static"})
            for attempt in range(4):
                say(f"격자 (finite cell) 정적 해석 푸는 중 — 셀 {size:g} mm · 2 차 (메시 없이, 몇 분)…")
                try:
                    s = fc.execute("solve.static.grid", {"step": "Static", "body": body, "cell_size": float(size), "degree": 2, "refine": 1,
                                                         "max_factor_entries": 1000000000}, timeout=TIMEOUT_SEC)
                    break
                except FieldCraftError as e:
                    if "cannot bound a solid" in str(e) or "invalid boundary surface" in str(e):
                        raise FieldCraftError(grid_surface_help(str(e))) from e
                    if "limit reached" not in str(e) or attempt == 3:
                        raise
                    res.warnings.append(f"셀 {size:g} mm 는 한계 초과 — 셀을 키움")
                    size = round(float(size) * 1.4, 1)
            res.size = size
            res.max_vm = float((s.get("max_von_mises") or {}).get("value", 0.0) or 0.0)
            res.max_u = float((s.get("max_displacement") or {}).get("value", 0.0) or 0.0)
            res.vm_point = tuple((s.get("max_von_mises") or {}).get("at") or ())
            res.u_point = tuple((s.get("max_displacement") or {}).get("at") or ())
            res.applied = tuple(s.get("applied_total") or ())
            res.reaction = tuple(s.get("reaction_total") or ())
            res.warnings += [str(w) for w in s.get("warnings", [])]
            cells = s.get("cells") or {}
            res.elements = int(cells.get("cut", 0) or 0) + int(cells.get("inside", 0) or 0)
            res.nodes = int(s.get("dofs", 0) or 0) // 3
            res.order = "quadratic"
            try:
                rr = fc.execute("results.reactions", {"step": "Static"})
                res.moment = tuple((rr.get("total") or {}).get("moment") or ())
                if not res.reaction:
                    res.reaction = tuple((rr.get("total") or {}).get("force") or ())
            except FieldCraftError:
                pass
            shots = [sh for sh in stress_shots("Static") if not sh[0].startswith("안전율")]   # 격자 풀이에는 안전율 등고선이 없다

        elif kind == "static":
            make_step("Static", {"type": "static"})
            check()
            say("정적 해석 푸는 중…")
            s = fc.execute("solve.static", {"step": "Static"}, timeout=TIMEOUT_SEC)
            take_static(s, "Static")
            try:
                rr = fc.execute("results.reactions", {"step": "Static"})
                res.moment = tuple((rr.get("total") or {}).get("moment") or ())
            except FieldCraftError:
                pass
            shots = stress_shots("Static")

        elif kind == "plastic":
            step_name = "Plastic"
            make_step(step_name, {"type": "nonlinear_static", "nonlinear_geometry": True, "initial_increment": 0.1,
                                  "min_increment": 1e-4, "max_increment": 0.25, "max_increments": 60})
            check()
            say("비선형 (소성 · 대변형) 해석 푸는 중 — 하중을 조금씩 올리며…")
            s = fc.execute("solve.nonlinear", {"step": step_name}, timeout=TIMEOUT_SEC)
            take_static(s, step_name)
            peeq, peeq_node = _val(s, "max_plastic_strain")
            lf = float(s.get("load_factor", 1.0) or 0.0)
            res.extra.update(peeq=peeq, peeq_node=peeq_node, load_factor=lf, iterations=int(s.get("iterations", 0) or 0),
                             hardening=hard, frames=list(s.get("frames") or []))
            if lf < 0.999:
                res.judge = ("붕괴", f"하중의 {lf * 100:.0f} % 에서 더 못 버팀 (수렴 안 됨) — 소성 붕괴 또는 큰 변형 불안정")
            elif peeq <= 1e-6:
                res.judge = ("탄성 범위", f"영구 변형 없음 — 최대 응력 {res.max_vm:,.1f} MPa (항복 {yield_mpa:,.0f} MPa 미만)")
            elif peeq < 0.02:
                res.judge = ("국부 소성", f"소성 변형률 최대 {peeq * 100:.2f} % — 모서리 · 구멍 가장자리만 조금 항복, 보통 허용")
            elif peeq < 0.10:
                res.judge = ("영구 변형", f"소성 변형률 최대 {peeq * 100:.1f} % — 하중을 빼도 변형이 남음 (최대 변위 {res.max_u:.2f} mm)")
            else:
                res.judge = ("파단 위험", f"소성 변형률 최대 {peeq * 100:.0f} % — 연신율 수준, 찢어질 수 있음")
            res.rows = [
                ["최대 von Mises 응력 (소성 뒤)", f"{res.max_vm:,.1f} MPa", f"절점 {res.vm_node} · 항복 {yield_mpa:,.0f} MPa, 경화 {hard:,.0f} MPa"],
                ["최대 소성 변형률", f"{peeq * 100:.3f} %", f"절점 {peeq_node} · 0 이면 영구 변형 없음"],
                ["최대 변위", f"{res.max_u:.3f} mm", f"절점 {res.u_node} · 큰 변형 포함"],
                ["도달 하중 배수", f"{lf * 100:.0f} %", f"{fmag:,.1f} N 의 — 100 % 면 끝까지 버팀 · 뉴턴 반복 {res.extra['iterations']} 번"],
                ["반력 합", "(" + ", ".join(f"{x:,.1f}" for x in res.reaction) + ") N" if res.reaction else "—", f"평형 오차 {res.balance_err * 100:.3f} %"],
            ]
            shots = stress_shots(step_name)                    # (0.11.0 에는 소성 변형률 등고선이 없다 — 수치로만)

        elif kind == "frequency":
            step_name = "Modes"
            n = max(1, int(o["modes"]))
            make_step(step_name, {"type": "frequency", "modes": n})
            check()
            say(f"고유 진동수 {n} 개 구하는 중…")
            s = fc.execute("solve.frequency", {"step": step_name}, timeout=TIMEOUT_SEC)
            res.warnings += [str(w) for w in s.get("warnings", [])]
            res.modes = s.get("modes") or []
            f1 = float(res.modes[0]["frequency"]) if res.modes else 0.0
            ex = float(o["excite_hz"])
            near = [m for m in res.modes if ex and abs(float(m["frequency"]) - ex) <= 0.2 * ex]
            if not res.modes or f1 <= 0.5:
                res.judge = ("구속 부족", "0 Hz 모드 — 부품이 통째로 움직일 수 있음, 구속 면을 더 고르세요")
            elif near:
                res.judge = ("공진 위험", f"가진 {ex:g} Hz 의 ±20 % 안에 {len(near)} 차 모드 ({near[0]['frequency']:.0f} Hz) — 두께 · 리브 · 지지로 띄우기")
            elif ex:
                res.judge = ("공진 피함", f"1 차 고유 진동수 {f1:,.0f} Hz, 가진 {ex:g} Hz 와 20 % 이상 떨어짐")
            else:
                res.judge = ("1 차 " + f"{f1:,.0f} Hz", "엔진 · 모터 · 노면 가진 주파수와 20 % 이상 떨어지면 공진 걱정 없음")
            res.rows = []
            for mo in res.modes:
                fr = [x * 100 if x <= 1.0 else x for x in (mo.get("effective_mass_fraction") or [0, 0, 0])[:3]]
                res.rows.append([f"{mo['mode']} 차 모드", f"{float(mo['frequency']):,.1f} Hz",
                                 f"유효 질량 X {fr[0]:.0f} % · Y {fr[1]:.0f} % · Z {fr[2]:.0f} %"])
            res.extra.update(f1=f1, total_mass=float(s.get("total_mass", 0.0) or 0.0))
            res.rows.append(["질량", f"{res.extra['total_mass'] * 1000:.3f} kg", "밀도 × 부피"])
            shots = [(f"{k} 차 모드 {float(mo['frequency']):,.0f} Hz", {"step": step_name, "mode": int(mo["mode"])}, {"view": "iso"}, None)
                     for k, mo in enumerate(res.modes[:4], 1)]

        elif kind == "buckle":
            step_name = "Buckle"
            n = max(1, min(int(o["modes"]), 6))
            make_step(step_name, {"type": "buckle", "modes": n})
            check()
            say("좌굴 하중 배수 구하는 중…")
            s = fc.execute("solve.buckle", {"step": step_name}, timeout=TIMEOUT_SEC)
            res.warnings += [str(w) for w in s.get("warnings", [])]
            res.modes = s.get("modes") or []
            neg = ((s.get("buckling") or {}).get("negative") or [])
            lam = [float(m["load_factor"]) for m in res.modes]
            l1 = min([x for x in lam if x > 0], default=0.0)
            res.extra.update(lambda1=l1, critical=l1 * fmag, negative=neg)
            if not lam:
                res.judge = ("모름", "좌굴 모드를 못 찾음 — 하중 방향이 압축이 아닐 수 있음")
            elif l1 < 1.0:
                res.judge = ("좌굴", f"임계 하중 {l1 * fmag:,.0f} N 이 건 하중 {fmag:,.0f} N 보다 작음 (배수 {l1:.2f}) — 꺾임")
            elif l1 < 2.0:
                res.judge = ("주의", f"임계 하중 {l1 * fmag:,.0f} N = 건 하중의 {l1:.2f} 배 — 초기 굽음 · 편심이 있으면 더 일찍 꺾임 (보통 2 ~ 3 배 여유)")
            else:
                res.judge = ("안전", f"임계 하중 {l1 * fmag:,.0f} N = 건 하중의 {l1:.1f} 배")
            res.rows = [[f"{m['mode']} 차 좌굴", f"λ = {float(m['load_factor']):,.2f}",
                         f"임계 하중 {float(m['load_factor']) * fmag:,.0f} N (≈ {float(m['load_factor']) * fmag / GRAVITY:,.0f} kgf)"] for m in res.modes]
            res.rows.append(["건 하중", f"{fmag:,.1f} N", "벡터 (" + ", ".join(f"{x:g}" for x in force) + ")"])
            if neg:
                res.rows.append(["음수 배수", ", ".join(f"{float(x):.2f}" for x in neg[:3]), "하중을 반대로 걸 때의 좌굴"])
            shots = [(f"{k} 차 좌굴 모드 (λ {float(mo['load_factor']):,.1f})", {"step": step_name, "mode": int(mo["mode"])}, {"view": "iso"}, None)
                     for k, mo in enumerate(res.modes[:3], 1)]

        elif kind == "harmonic":
            step_name = "Shake"
            make_step(step_name, {"type": "harmonic", "start_hz": float(o["start_hz"]), "stop_hz": float(o["stop_hz"]),
                                  "points": max(2, int(o["points"])), "spacing": "log", "damping": {"structural": float(o["damping"])}})
            check()
            say(f"조화 응답 {int(o['points'])} 점 훑는 중 ({o['start_hz']:g} ~ {o['stop_hz']:g} Hz)…")
            s = fc.execute("solve.harmonic", {"step": step_name}, timeout=TIMEOUT_SEC)
            res.warnings += [str(w) for w in s.get("warnings", [])]
            pk = s.get("peak") or {}
            freqs = s.get("frequencies") or []
            amp, fpk, node = float(pk.get("amplitude", 0.0) or 0.0), float(pk.get("frequency", 0.0) or 0.0), int(pk.get("node", 0) or 0)
            res.max_u, res.u_node = amp, node
            res.extra.update(peak_hz=fpk, peak_amp=amp, n_freq=len(freqs))
            # 정적 처짐과 견줘 동적 증폭을 본다
            make_step("StaticRef", {"type": "static"})
            s0 = fc.execute("solve.static", {"step": "StaticRef"}, timeout=TIMEOUT_SEC)
            u0, _ = _val(s0, "max_displacement")
            q = amp / u0 if u0 > 0 else 0.0
            res.extra["static_u"] = u0
            res.extra["amplification"] = q
            if q >= 5:
                res.judge = ("공진", f"{fpk:,.0f} Hz 에서 진폭 {amp:.3f} mm — 정적 처짐의 {q:.0f} 배 (감쇠 η {o['damping']:g})")
            elif q >= 2:
                res.judge = ("증폭", f"{fpk:,.0f} Hz 에서 진폭 {amp:.3f} mm — 정적 처짐의 {q:.1f} 배")
            else:
                res.judge = ("잔잔함", f"가장 큰 진폭 {amp:.3f} mm ({fpk:,.0f} Hz) — 정적 처짐 {u0:.3f} mm 수준")
            res.rows = [
                ["가장 큰 진폭", f"{amp:.4f} mm", f"{fpk:,.1f} Hz · 절점 {node}"],
                ["정적 처짐 (같은 하중)", f"{u0:.4f} mm", f"동적 증폭 {q:.1f} 배"],
                ["훑은 범위", f"{o['start_hz']:g} ~ {o['stop_hz']:g} Hz", f"{len(freqs)} 점 (로그 간격) · 구조 감쇠 η {o['damping']:g}"],
                ["가진력", f"{fmag:,.1f} N", "F cos(ωt) 로 하중 면에"],
            ]
            try:                                               # 봉우리 주파수의 프레임으로 그림
                k = min(range(len(freqs)), key=lambda i: abs(freqs[i] - fpk)) if freqs else 0
                shots = [(f"진폭 — {fpk:,.0f} Hz (봉우리)", {"step": step_name, "field": "amplitude", "deformed": True, "scale": "auto"},
                          {"view": "iso"}, ("results.frame", {"step": step_name, "frame": k}))]
            except Exception:
                shots = []

        elif kind == "psd":
            step_name = "Modes"
            n = max(3, int(o["modes"]) if int(o["modes"]) > 6 else 10)
            make_step(step_name, {"type": "frequency", "modes": n})
            check()
            say(f"고유 진동수 {n} 개 먼저 구하는 중…")
            s = fc.execute("solve.frequency", {"step": step_name}, timeout=TIMEOUT_SEC)
            res.warnings += [str(w) for w in s.get("warnings", [])]
            res.modes = s.get("modes") or []
            d = tuple(force) if any(force) else (0.0, 0.0, 1.0)
            g2 = float(o["psd_g2hz"]) * G_MM * G_MM                      # g²/Hz → (mm/s²)²/Hz
            say("랜덤 진동 (PSD) 모드 중첩 중…")
            p = fc.execute("solve.psd", {"step": step_name, "direction": [float(x) for x in d], "damping": float(o["damping"]),
                                         "psd": [[float(o["psd_lo"]), g2], [float(o["psd_hi"]), g2]], "max_modes": n}, timeout=TIMEOUT_SEC)
            res.warnings += [str(w) for w in p.get("warnings", [])]
            vm3, vm_node = _val(p, "max_von_mises_3sigma")
            u3, u_node = _val(p, "max_displacement_3sigma")
            vm1, _ = _val(p, "max_von_mises_1sigma")
            grms = float(p.get("input_rms_acceleration", 0.0) or 0.0) / G_MM
            res.max_vm, res.vm_node, res.max_u, res.u_node = vm3, vm_node, u3, u_node
            res.extra.update(grms=grms, vm1=vm1, modes_used=int(p.get("modes_used", 0) or 0))
            res.judge = _stress_judge(vm3, yield_mpa, "3σ von Mises")
            f1 = float(res.modes[0]["frequency"]) if res.modes else 0.0
            res.rows = [
                ["3σ von Mises 응력", f"{vm3:,.2f} MPa", f"절점 {vm_node} · 1σ {vm1:,.2f} MPa · 항복 {yield_mpa:,.0f} MPa → 안전율 {res.safety:.2f}"],
                ["3σ 상대 변위", f"{u3:.4f} mm", f"절점 {u_node}"],
                ["입력", f"{o['psd_g2hz']:g} g²/Hz, {o['psd_lo']:g} ~ {o['psd_hi']:g} Hz", f"실효 가속도 {grms:.2f} g rms · 방향 ({', '.join(f'{x:g}' for x in d)})"],
                ["감쇠 · 모드", f"ζ {o['damping']:g} · {res.extra['modes_used']} 개 씀", f"1 차 고유 진동수 {f1:,.0f} Hz"],
            ]
            shots = [(f"1 차 모드 {f1:,.0f} Hz", {"step": step_name, "mode": 1}, {"view": "iso"}, None)]

        elif kind == "heat":
            step_name = "Heat"
            make_step(step_name, {"type": "heat_transfer"})
            check()
            say("열전도 (정상 상태) 푸는 중…")
            s = fc.execute("solve.heat", {"step": step_name}, timeout=TIMEOUT_SEC)
            res.warnings += [str(w) for w in s.get("warnings", []) if "is not active" not in str(w)]
            tmax, tmax_node = _val(s, "max_temperature")
            tmin, tmin_node = _val(s, "min_temperature")
            flow = abs(float(s.get("heat_removed", 0.0) or 0.0)) / 1000.0            # mW → W
            res.extra.update(tmax=tmax, tmin=tmin, flow_w=flow)
            res.judge = (f"{tmin:,.0f} ~ {tmax:,.0f} °C", f"식는 면 쪽이 {tmin:,.1f} °C — 열 {flow:,.1f} W 가 대류로 빠짐 (h {o['film']:g} W/m²K)")
            res.rows = [
                ["최고 온도", f"{tmax:,.1f} °C", f"절점 {tmax_node} · 뜨거운 면 지정 {o['t_hot']:g} °C"],
                ["최저 온도", f"{tmin:,.1f} °C", f"절점 {tmin_node} · 주변 {o['t_amb']:g} °C"],
                ["온도 차", f"{tmax - tmin:,.1f} °C", "부품 안에서"],
                ["빠지는 열", f"{flow:,.2f} W", f"식는 면 대류 h {o['film']:g} W/m²K"],
                ["열전도율", f"{cond:g} W/m·K", f"{material} 대표값"],
            ]
            shots = [("온도 분포", {"step": step_name, "field": "temperature"}, {"view": "iso"}, None),       # 열 단계엔 변위가 없다 (deformed 금지)
                     ("온도 (뒤쪽)", {"step": step_name, "field": "temperature"}, {"camera": {"yaw": 135, "pitch": 30, "fit": True}}, None)]

        elif kind == "thermal":
            step_name = "Thermo"
            make_step(step_name, {"type": "coupled_temperature_displacement"})
            check()
            say("열 + 구조 (열응력) 푸는 중…")
            s = fc.execute("solve.static", {"step": step_name}, timeout=TIMEOUT_SEC)
            take_static(s, step_name)
            tmax, _ = _val(s, "max_temperature")
            res.extra.update(tmax=tmax, alpha=alpha)
            res.judge = _stress_judge(res.max_vm, yield_mpa, "열응력 최대")
            res.rows = [
                ["최대 von Mises 열응력", f"{res.max_vm:,.1f} MPa", f"절점 {res.vm_node} · 항복 {yield_mpa:,.0f} MPa → 안전율 {res.safety:.2f}"],
                ["최대 열변형 (변위)", f"{res.max_u:.3f} mm", f"절점 {res.u_node}"],
                ["온도", f"{o['t_amb']:g} → {tmax:,.0f} °C", f"뜨거운 면 {o['t_hot']:g} °C · 식는 면 대류 h {o['film']:g} W/m²K"],
                ["선팽창 계수", f"{alpha * 1e6:.0f} ×10⁻⁶ /K", f"{material} 대표값 — 구속이 팽창을 막을수록 응력이 큼"],
            ]
            shots = stress_shots(step_name) + [("온도 분포", {"step": step_name, "field": "temperature", "deformed": False}, {"view": "iso"}, None)]

        elif kind == "transient":
            step_name = "Dyn"
            end, inc = float(o["end_ms"]) / 1000.0, max(float(o["inc_ms"]) / 1000.0, 1e-6)
            make_step(step_name, {"type": "implicit_dynamic", "end_time": end, "increment": inc, "damping": {"beta": float(o["beta"])}})
            check()
            say(f"과도 응답 {int(round(end / inc))} 증분 푸는 중 ({o['end_ms']:g} ms)…")
            s = fc.execute("solve.implicit_dynamic", {"step": step_name}, timeout=TIMEOUT_SEC)
            res.warnings += [str(w) for w in s.get("warnings", [])]
            res.max_u, res.u_node = _val(s, "max_displacement")
            en = s.get("energy") or {}
            make_step("StaticRef", {"type": "static"})
            s0 = fc.execute("solve.static", {"step": "StaticRef"}, timeout=TIMEOUT_SEC)
            u0, _ = _val(s0, "max_displacement")
            vm0, _ = _val(s0, "max_von_mises")
            q = res.max_u / u0 if u0 > 0 else 0.0
            res.max_vm = vm0 * q                                   # 동적 증폭을 곱한 응력 어림 (선형)
            res.extra.update(static_u=u0, static_vm=vm0, amplification=q, energy=en, increments=int(s.get("increments", 0) or 0),
                             frames=int(s.get("frames", 0) or 0))
            word, why = _stress_judge(res.max_vm, yield_mpa, "동적 최대 응력 (어림)")
            res.judge = (word, f"동적 증폭 {q:.2f} 배 — {why}")
            res.rows = [
                ["최대 변위 (시간 중)", f"{res.max_u:.4f} mm", f"절점 {res.u_node} · 정적 {u0:.4f} mm → 증폭 {q:.2f} 배 (갑자기 걸면 이론상 2 배까지)"],
                ["동적 최대 응력 (어림)", f"{res.max_vm:,.1f} MPa", f"정적 {vm0:,.1f} MPa × 증폭 · 안전율 {res.safety:.2f}"],
                ["시간 · 증분", f"{o['end_ms']:g} ms · {o['inc_ms']:g} ms", f"{res.extra['increments']} 증분 · 강성 감쇠 β {o['beta']:g} s"],
                ["에너지", f"외부 {float(en.get('external', 0) or 0):.3g} · 운동 {float(en.get('kinetic', 0) or 0):.3g} mJ", f"감쇠 소산 {float(en.get('viscous', 0) or 0):.3g} mJ"],
            ]
            shots = [("변위 (마지막 순간)", {"step": step_name, "field": "displacement", "deformed": True, "scale": "auto"}, {"view": "iso"}, None)]

        elif kind == "impact":
            step_name = "Drop"
            h = float(o["drop_mm"])
            v = math.sqrt(2.0 * G_MM * max(h, 0.0))
            zmin = bbox[0][2] if bbox else 0.0
            # 안정 증분 ≈ 요소 최소 길이 ÷ 음속. 판 두께 크기의 보통 요소는 건드리지 않고 (목표 = 그보다 조금 작게)
            # 납작한 sliver 요소만 질량을 보태 증분을 맞춘다 — 그래야 몇 분 안에 끝난다 (더해진 질량은 응답에 적힌다).
            c = math.sqrt(e_mpa / density) if density > 0 else 5.1e6
            tref = float(o["thickness"]) or min(size, 2.0)
            target = 0.4 * min(tref, size) / c
            make_step(step_name, {"type": "explicit_dynamic", "end_time": float(o["impact_ms"]) / 1000.0,
                                  "initial_velocities": [{"set": "All", "velocity": [0.0, 0.0, -v]}],
                                  "rigid_walls": [{"set": "All", "point": [0.0, 0.0, zmin - 0.01], "normal": [0.0, 0.0, 1.0]}],
                                  "mass_scaling": {"target_increment": target}})
            check()
            say(f"낙하 충격 (명시적 동해석) 푸는 중 — {h:g} mm → {v / 1000:.2f} m/s, {o['impact_ms']:g} ms…")
            s = fc.execute("solve.explicit", {"step": step_name}, timeout=TIMEOUT_SEC)
            s.pop("history", None)
            res.warnings += [str(w) for w in s.get("warnings", [])]
            # 명시적 해석 응답에는 최대값이 없다 — 마지막 프레임의 등고선 범위 · 시간 기록의 벽 반력에서 읽는다
            res.max_vm, res.vm_node = _frame_max(fc, step_name, "von_mises")
            res.max_u, res.u_node = _frame_max(fc, step_name, "displacement")
            peeq, peeq_node = 0.0, 0                           # 0.11.0: 소성 변형률 등고선 없음 → 에너지로 어림 (소성 일 > 0 이면 영구 변형)
            en = s.get("energy") or {}
            plastic_e = float(en.get("plastic", 0.0) or 0.0)
            res.extra["plastic_energy"] = plastic_e
            peak = 0.0
            try:
                hist = fc.execute("solve.history", {"step": step_name, "every": 1})
                peak = max((abs(float(f[2])) for f in hist.get("constraint_force") or [] if len(f) == 3), default=0.0)
            except (FieldCraftError, ValueError, TypeError):
                pass
            ms = s.get("mass_scaling") or {}
            added = float(ms.get("fraction", 0.0) or 0.0) * 100
            res.extra.update(v=v, peeq=peeq, peak_force=peak, increments=int(s.get("increments", 0) or 0), added_mass_pct=added,
                             target_increment=target, frames=int(s.get("frames", 0) or 0))
            if added > 20:
                res.warnings.append(f"질량 조정으로 질량이 {added:.0f} % 늘었음 — 메시를 더 고르게 (두께 2 배 크기) 하면 줄어든다")
            kin0 = 0.5 * float(s.get("total_mass", 0.0) or 0.0) * v * v
            if kin0 > 0 and plastic_e > 0.2 * kin0:
                res.judge = ("영구 변형", f"낙하 에너지의 {plastic_e / kin0 * 100:.0f} % 가 소성 일로 — 찌그러짐이 남음")
            elif plastic_e > 0:
                res.judge = ("국부 소성", f"낙하 에너지의 {plastic_e / kin0 * 100:.1f} % 만 소성 일 — 모서리 자국 수준")
            elif res.max_vm >= yield_mpa:
                res.judge = ("항복 언저리", f"최대 응력 {res.max_vm:,.1f} MPa 가 항복 {yield_mpa:,.0f} MPa 에 닿음 — 소성 변형률은 아직 0 (자국 안 남을 정도)")
            else:
                res.judge = ("탄성 (튕김)", f"최대 응력 {res.max_vm:,.1f} MPa — 항복 {yield_mpa:,.0f} MPa 미만, 영구 변형 없음")
            res.rows = [
                ["낙하", f"{h:g} mm → {v / 1000:.2f} m/s", "바닥: 부품 가장 낮은 점 아래의 강체 평면 (−Z 로 떨어짐)"],
                ["최대 von Mises 응력", f"{res.max_vm:,.1f} MPa", f"절점 {res.vm_node}"],
                ["소성 일", f"{plastic_e:,.1f} mJ", f"낙하 운동 에너지 {kin0:,.1f} mJ 의 {plastic_e / kin0 * 100 if kin0 else 0:.1f} % — 0 이면 영구 변형 없음"],
                ["최대 변위", f"{res.max_u:.3f} mm", f"절점 {res.u_node}"],
                ["풀이", f"{res.extra['increments']:,} 증분 · {o['impact_ms']:g} ms", f"1 차 요소 중앙 차분 · 증분 {target * 1e6:.2f} µs 로 질량 조정 "
                 f"(+{added:.1f} %) — 마지막 순간 값 (정밀 충돌 해석 아님)"],
            ]
            if peak:
                res.rows.insert(1, ["바닥 최대 반력", f"{peak:,.0f} N", "강체 벽"])
            shots = [("응력 von Mises (마지막 순간)", {"step": step_name, "field": "von_mises", "deformed": True, "scale": "auto"}, {"view": "iso"}, None),
                     ("변위 (마지막 순간)", {"step": step_name, "field": "displacement", "deformed": True, "scale": "auto"}, {"view": "iso"}, None)]
        else:
            raise FieldCraftError(f"모르는 해석 종류: {kind}")

        times["solve"] = time.time() - t
        if partial:
            partial(res)                                     # 수치는 먼저 — 그림은 (윈도우에서 렌더링이 느리거나 안 될 수 있어) 뒤에
        if pictures and shots:
            t = time.time()
            try:
                fc.execute("view.style", {"style": "shaded"})            # 요소 선을 빼야 색이 보인다
            except FieldCraftError:
                pass
            for k, shot in enumerate(shots):
                name, show, cam, pre = shot[:4]
                post = shot[4] if len(shot) > 4 else None                 # show_results 뒤에 할 명령 (등고선 띠 수 등)
                say(f"결과 그림 만드는 중… {k + 1}/{len(shots)}")
                try:
                    if pre:
                        fc.execute(pre[0], pre[1])
                    err, j, _ = fc.tool("show_results", show)
                    if err:
                        res.warnings.append(f"그림 {name}: {j}")
                        continue
                    if post:
                        try:
                            fc.execute(post[0], post[1])
                        except FieldCraftError as e:
                            res.warnings.append(f"그림 {name} 등고선: {e}")
                    res.images[name] = fc.screenshot(width=1000, height=680, timeout=PICTURE_SEC, **cam)
                    if partial:
                        partial(res)
                except FieldCraftError as e:
                    res.warnings.append(f"그림 {name}: {e}")
                    if "응답하지 않았습니다" in str(e) or "끝났습니다" in str(e):
                        res.warnings.append("그림 찍기가 멈춰 나머지 그림은 건너뜀 — 수치는 모두 나왔습니다")
                        break
            times["pictures"] = time.time() - t
        if pictures and movies:
            t = time.time()
            try:
                _movies(fc, res, step_name, bbox, say)
            except FieldCraftError as e:
                res.warnings.append(f"동영상: {e}")
            times["movie"] = time.time() - t
            if partial and res.movies:
                partial(res)
    return res


MOVIE_SIZE = (720, 480)
MOVIE_FRAMES = 14


def _gif(frames: list, duration_ms=110) -> bytes:
    """PNG bytes 목록 → 반복 GIF (Pillow)."""
    import io

    from PIL import Image
    ims = [Image.open(io.BytesIO(b)).convert("RGB").convert("P", palette=Image.ADAPTIVE, colors=128) for b in frames]
    out = io.BytesIO()
    ims[0].save(out, format="GIF", save_all=True, append_images=ims[1:], duration=duration_ms, loop=0, optimize=False)
    return out.getvalue()


def _movies(fc, res: FeaResult, step: str, bbox, say):
    """해석 종류별 짧은 동영상 (GIF) 을 res.movies 에 넣는다.

    변형 흔들기: results.deformed 의 배율을 0 → 최대 → 0 으로 (최대 = 가장 큰 변위가 모델의 1/10 로 보이는 배율).
    모드: 1 차 (· 2 차) 모드를 같은 식으로 흔든다. 시간 해석 (과도 · 낙하 · 소성 증분 · 조화 주파수) 은 프레임을 차례로.
    """
    diag = math.dist(bbox[0], bbox[1]) if bbox else 100.0
    n = MOVIE_FRAMES
    swing = [0.5 - 0.5 * math.cos(2 * math.pi * k / n) for k in range(n)]      # 0 → 1 → 0 부드럽게

    def shot():
        return fc.screenshot(width=MOVIE_SIZE[0], height=MOVIE_SIZE[1], view="iso", timeout=PICTURE_SEC)

    def sweep(name, show, max_disp):
        if max_disp <= 0:
            return
        auto = 0.1 * diag / max_disp
        err, j, _ = fc.tool("show_results", show)
        if err:
            return
        frames = []
        for k, a in enumerate(swing):
            say(f"동영상 만드는 중… {name} {k + 1}/{n}")
            fc.execute("results.deformed", {"step": step, "show": True, "scale": auto * a})
            frames.append(shot())
        res.movies[name] = _gif(frames)

    def frames_movie(name, show, idx, pre_key="frame"):
        err, j, _ = fc.tool("show_results", show)
        if err:
            return
        frames = []
        for k, i in enumerate(idx):
            say(f"동영상 만드는 중… {name} {k + 1}/{len(idx)}")
            fc.execute("results.frame", {"step": step, pre_key: i})
            frames.append(shot())
        if len(frames) >= 2:
            res.movies[name] = _gif(frames, 160)

    kind = res.kind
    if kind in ("static", "thermal"):
        sweep("변형 흔들기 (응력)", {"step": step, "field": "von_mises", "deformed": True}, res.max_u)
    elif kind == "plastic":
        fr = res.extra.get("frames") or []
        if len(fr) >= 3:
            frames_movie("하중 올리기 (증분별 응력)", {"step": step, "field": "von_mises", "deformed": True}, list(range(len(fr))))
        else:
            sweep("변형 흔들기 (응력)", {"step": step, "field": "von_mises", "deformed": True}, res.max_u)
    elif kind in ("frequency", "buckle", "psd"):
        for k, mo in enumerate(res.modes[:2], 1):
            r = fc.execute("results.modes", {"step": step, "mode": int(mo["mode"])})
            mx = float((((r.get("contour") or {}).get("range") or {}).get("max") or {}).get("value", 0.0) or 0.0)
            what = f"{float(mo.get('frequency', 0)):,.0f} Hz" if "frequency" in mo else f"λ {float(mo.get('load_factor', 0)):,.1f}"
            sweep(f"{k} 차 모드 진동 ({what})", {"step": step, "mode": int(mo["mode"])}, mx)
    elif kind == "harmonic":
        nf = int(res.extra.get("n_freq", 0))
        if nf >= 2:
            idx = sorted(set(round(i * (nf - 1) / min(nf - 1, 15)) for i in range(min(nf, 16))))
            frames_movie("주파수 훑기 (진폭)", {"step": step, "field": "amplitude", "deformed": True}, idx)
    elif kind in ("transient", "impact"):
        nf = int(res.extra.get("frames", 0))
        if nf >= 2:
            idx = sorted(set(round(i * (nf - 1) / min(nf - 1, 20)) for i in range(min(nf, 21))))
            frames_movie("시간 흐름 (변위)" if kind == "transient" else "충돌 순간들 (응력)",
                         {"step": step, "field": "displacement" if kind == "transient" else "von_mises", "deformed": True}, idx)


def _frame_max(fc, step, fld):
    """(명시적 · 과도 단계) 마지막 프레임에서 한 등고선 값의 최대 → (값, 절점)."""
    try:
        err, j, _ = fc.tool("show_results", {"step": step, "field": fld, "deformed": False})
        if err:
            return 0.0, 0
        r = fc.execute("results.frame", {"step": step})
        mx = ((r.get("contour") or {}).get("range") or {}).get("max") or {}
        return float(mx.get("value", 0.0) or 0.0), int(mx.get("node", 0) or 0)
    except (FieldCraftError, ValueError, TypeError):
        return 0.0, 0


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
