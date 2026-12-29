"""Serpentine3D (오픈소스 NURBS 모델러, OpenCASCADE) 로 Rhino (.3dm) · SketchUp (.skp) · .serp 를 STEP 으로 바꿔 연다.

Serpentine3D 는 Rhino 와 SketchUp 파일을 정확한 B-rep 으로 읽는다 (SketchUp 은 OpenSKP 로, 면이 닫히면 솔리드로).
ModraUp (SketchUp 호환 모델러) 으로 만든 것도 .skp 로 저장하면 이 길로 열린다.

두 길:
  1) 소스 설치 (pip) 의 `serp3d-batch` — 화면 없이 스크립트 한 번: doc.import_(원본) → doc.export(STEP).
  2) 설치판 (윈도우 serp3d.exe) 은 배치 명령이 없다 — 실행 중인 Serpentine3D 의 로컬 RPC (~/.serpentine3d/rpc.port,
     JSON 한 줄씩) 로 import_file → export_file 을 보낸다. 떠 있지 않으면 띄우고 포트 파일이 생길 때까지 기다린다.
     (MCP 서버 serp3d-mcp 가 쓰는 것과 같은 통로 — AI 는 쓰지 않는다.)

Serpentine3D: https://github.com/chisomobanzi/Serpentine3D (오픈소스). 바꾼 STEP 은 cadconvert 보관 폴더에 둔다.
"""
from __future__ import annotations

import glob
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

SERP_EXTENSIONS = (".3dm", ".skp", ".serp")
SERP_URL = "https://github.com/chisomobanzi/Serpentine3D/releases/latest"
USER_SERP = ""                 # 앱 설정 [Serpentine3D 위치] — serp3d.exe 또는 serp3d-batch
PORT_FILE = os.path.expanduser("~/.serpentine3d/rpc.port")
TIMEOUT_SEC = 900
START_WAIT_SEC = 90


class SerpError(Exception):
    pass


def is_serp_file(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in SERP_EXTENSIONS


def find_serp(user_path: str = "") -> tuple:
    """(실행 파일, 종류) — 종류 "batch" (serp3d-batch) 또는 "app" (serp3d GUI). 없으면 ("", "")."""
    cands = []
    for c in (user_path or USER_SERP, os.environ.get("SERP3D_EXE", "")):
        if c:
            cands.append(c)
    cands += [shutil.which("serp3d-batch") or "", shutil.which("serp3d") or ""]
    if sys.platform == "win32":
        for root in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
            if root:
                cands += glob.glob(os.path.join(root, "Serpentine3D", "serp3d.exe"))
                cands += glob.glob(os.path.join(root, "Serpentine3D*", "serp3d*.exe"))
    elif sys.platform == "darwin":
        cands += ["/Applications/Serpentine3D.app/Contents/MacOS/serp3d"]
    else:
        cands += glob.glob(os.path.expanduser("~/Applications/Serpentine3D*.AppImage")) + glob.glob("/opt/Serpentine3D*/serp3d")
    for c in cands:
        if c and os.path.isfile(c):
            base = os.path.basename(c).lower()
            return c, ("batch" if "batch" in base else "app")
    return "", ""


_SCRIPT = r'''
import sys
src, out = args[0], args[1]
doc.import_(src)
doc.export(out)
'''


def _run_batch(exe: str, src: str, out: str, progress=None):
    if progress:
        progress("Serpentine3D 로 STEP 만드는 중…")
    fd, script = tempfile.mkstemp(suffix=".py", prefix="serp_conv_")
    os.close(fd)
    with open(script, "w", encoding="utf-8") as f:
        f.write(_SCRIPT)
    try:
        r = subprocess.run([exe, script, src, out], capture_output=True, text=True, timeout=TIMEOUT_SEC,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as e:
        raise SerpError("Serpentine3D 변환이 너무 오래 걸려 멈췄습니다") from e
    finally:
        if os.path.exists(script):
            os.remove(script)
    if r.returncode != 0:
        raise SerpError("serp3d-batch 오류: " + (r.stderr or r.stdout or "").strip()[-600:])


class _Rpc:
    """실행 중인 Serpentine3D 의 로컬 RPC (JSON 한 줄씩, serp3d-mcp 와 같은 통로)."""

    def __init__(self, port: int):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=TIMEOUT_SEC)
        self.buf = b""
        self.n = 0

    def call(self, method, **params):
        self.n += 1
        self.sock.sendall((json.dumps({"method": method, "params": params, "id": self.n}) + "\n").encode("utf-8"))
        while b"\n" not in self.buf:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise SerpError("Serpentine3D 연결이 끊겼습니다")
            self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        resp = json.loads(line)
        if "error" in resp:
            raise SerpError(str(resp["error"]))
        return resp.get("result")

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def _port() -> int:
    try:
        with open(PORT_FILE, encoding="utf-8") as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return 0


def _alive(port: int) -> bool:
    if not port:
        return False
    try:
        s = socket.create_connection(("127.0.0.1", port), timeout=2)
        s.close()
        return True
    except OSError:
        return False


def _run_app(exe: str, src: str, out: str, progress=None):
    port = _port()
    if not _alive(port):
        if progress:
            progress("Serpentine3D 띄우는 중 (처음엔 조금 걸립니다)…")
        try:
            if os.path.exists(PORT_FILE):
                os.remove(PORT_FILE)
        except OSError:
            pass
        try:
            subprocess.Popen([exe], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        except OSError as e:
            raise SerpError(f"Serpentine3D 를 실행하지 못했습니다: {e}") from e
        t0 = time.time()
        while time.time() - t0 < START_WAIT_SEC:
            time.sleep(1.0)
            port = _port()
            if _alive(port):
                break
        else:
            raise SerpError("Serpentine3D 가 뜨지 않았습니다 (RPC 포트 파일 없음) — 직접 띄운 뒤 다시 여세요")
    if progress:
        progress("Serpentine3D 로 STEP 만드는 중…")
    rpc = _Rpc(port)
    try:
        rpc.call("import_file", path=os.path.abspath(src), zoom_extents=True)
        rpc.call("export_file", path=os.path.abspath(out), selected_only=False)
    finally:
        rpc.close()


def to_step(path: str, progress=None, exe: str = "", use_cache=True) -> str:
    """Rhino · SketchUp · .serp → STEP 경로 (보관 폴더). 실패하면 SerpError."""
    from . import cadconvert
    out = cadconvert.converted_path(path)
    if use_cache and cadconvert._ok(out):
        return out
    found, kind = find_serp(exe)
    if not found:
        raise SerpError("Serpentine3D 를 찾지 못했습니다. 무료 오픈소스 모델러입니다 — " + SERP_URL +
                        " 에서 받아 설치하고 [설정 → Serpentine3D 위치] 에서 serp3d.exe 를 고르세요. "
                        "(Rhino 가 있으면 STEP 으로 저장해 열어도 됩니다)")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".part.stp"
    if os.path.exists(tmp):
        os.remove(tmp)
    if kind == "batch":
        _run_batch(found, path, tmp, progress)
    else:
        _run_app(found, path, tmp, progress)
    if not cadconvert._ok(tmp):
        raise SerpError("Serpentine3D 가 STEP 을 만들지 못했습니다 (빈 장면이거나 읽지 못한 파일)")
    shutil.move(tmp, out)
    return out
