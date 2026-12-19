"""자동 업데이트 — 서버 (기본: GitHub Release `unfold-latest`) 의 hanil-unfold.json 을 읽어 새 버전이 있으면 설치 파일을
받아 조용히 설치한다. 회사 서버를 쓰려면 같은 꼴의 json 과 설치 파일을 HTTP 로 두고 [업데이트 확인] 창에서 주소만 바꾼다.

hanil-unfold.json 꼴:
  {"version": "1.57.0", "build": 90, "date": "2026-10-29", "commit": "abc1234", "notes": "…",
   "assets": {"full": {"name": "HanilUnfold-Setup.exe", "url": "https://…/HanilUnfold-Setup.exe", "sha256": "…", "size": 1234},
              "lite": {…}}}
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

from . import BUILD_NUMBER, __version__, edition

DEFAULT_URL = "https://github.com/hanil-tech/hanil/releases/download/unfold-latest/hanil-unfold.json"
TIMEOUT = 8.0


def log_path() -> str:
    from .loader import cache_root
    return os.path.join(os.path.dirname(cache_root()), "update.log")


def log(msg: str) -> None:
    """업데이트 과정을 update.log 에 남긴다 (안 될 때 보라고) — 실패해도 조용히."""
    try:
        import datetime
        os.makedirs(os.path.dirname(log_path()), exist_ok=True)
        with open(log_path(), "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} [{__version__} 빌드 {BUILD_NUMBER or 0}] {msg}\n")
    except Exception:  # noqa: BLE001
        pass


def current() -> tuple[tuple[int, ...], int]:
    """(버전 숫자 묶음, 빌드 번호) — 개발판은 빌드 0."""
    return _vtuple(__version__), int(BUILD_NUMBER) if str(BUILD_NUMBER).isdigit() else 0


def _vtuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:3]) or (0,)


def fetch(url: str = DEFAULT_URL, timeout: float = TIMEOUT) -> dict:
    """서버의 hanil-unfold.json. 실패하면 예외 (URLError · ValueError)."""
    req = urllib.request.Request(url, headers={"User-Agent": f"HanilUnfold/{__version__}", "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
    except Exception as e:  # noqa: BLE001
        log(f"확인 실패 {url}: {e!r}")
        raise
    info = json.loads(data.decode("utf-8"))
    if not isinstance(info, dict) or "version" not in info or "assets" not in info:
        raise ValueError("업데이트 정보 (hanil-unfold.json) 꼴이 다릅니다")
    log(f"확인: 서버 {info.get('version')} 빌드 {info.get('build')} — 새 버전 {is_newer(info)}")
    return info


def is_newer(info: dict, cur=None) -> bool:
    """서버 버전이 지금 것보다 새것인지 — 버전 숫자, 같으면 빌드 번호."""
    v_cur, b_cur = cur or current()
    v_new = _vtuple(info.get("version", "0"))
    try:
        b_new = int(info.get("build", 0) or 0)
    except (TypeError, ValueError):
        b_new = 0
    if v_new != v_cur:
        return v_new > v_cur
    return b_new > b_cur


def asset(info: dict) -> dict:
    """이 판 (전체 · 전개 전용) 에 맞는 설치 파일 정보."""
    key = "lite" if edition.unfold_only() else "full"
    a = (info.get("assets") or {}).get(key) or {}
    if not a.get("url"):
        raise ValueError(f"설치 파일 ({key}) 주소가 없습니다")
    return a


def label(info: dict) -> str:
    b = info.get("build")
    return f"{info.get('version', '?')}" + (f" (빌드 {b})" if b else "")


def download(url: str, dest: str | None = None, sha256: str = "", progress=None, timeout: float = 60.0) -> str:
    """설치 파일 받기 (조각으로, progress(받은 바이트, 전체 바이트) 가 False 면 그만). sha256 이 있으면 맞는지 본다."""
    dest = dest or os.path.join(tempfile.gettempdir(), os.path.basename(url.split("?")[0]) or "HanilUnfold-Setup.exe")
    req = urllib.request.Request(url, headers={"User-Agent": f"HanilUnfold/{__version__}"})
    h = hashlib.sha256()
    tmp = dest + ".part"
    with urllib.request.urlopen(req, timeout=timeout) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while True:
            chunk = r.read(1 << 18)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            got += len(chunk)
            if progress is not None and progress(got, total) is False:
                f.close()
                os.remove(tmp)
                raise InterruptedError("그만둠")
    if sha256 and h.hexdigest().lower() != sha256.lower():
        os.remove(tmp)
        log(f"받기 실패 sha256 다름: {url}")
        raise ValueError("받은 설치 파일이 서버 것과 다릅니다 (sha256) — 다시 받아 주세요")
    if os.path.exists(dest):
        os.remove(dest)
    os.replace(tmp, dest)
    log(f"받음: {dest} ({os.path.getsize(dest):,} 바이트)")
    return dest


def app_exe() -> str:
    """지금 실행 중인 프로그램 (설치한 exe). 개발판이면 ''."""
    return sys.executable if getattr(sys, "frozen", False) else ""


def install_scope(app: str) -> list[str]:
    """지금 깔린 자리에 맞는 Inno 설치 옵션 — Program Files 밑이면 모든 사용자 (/ALLUSERS, 관리자 확인 창이 뜸), 아니면
    내 계정 (/CURRENTUSER); 같은 폴더에 덮어 깔리게 /DIR. 안 맞추면 다른 폴더에 새로 깔려 켜는 건 옛 버전 그대로다."""
    if not app:
        return []
    import ntpath
    d = (ntpath if "\\" in app else os.path).dirname(app)
    pf = [os.environ.get(k, "") for k in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432")]
    low = d.lower()
    scope = "/ALLUSERS" if any(p and low.startswith(p.lower()) for p in pf) else "/CURRENTUSER"
    return [scope, f'/DIR="{d}"']


def install_command(setup_exe: str, relaunch: str = "") -> str:
    """Inno Setup 설치 파일을 조용히 (/SILENT) 돌리고 끝나면 프로그램을 다시 켜는 명령 (cmd 한 줄, 글 그대로).
    목록 (["cmd", "/c", …]) 으로 넘기면 파이썬이 따옴표를 \\" 로 바꿔 cmd 가 `\\` 를 찾는다는 오류를 내므로 글 하나로 넘긴다."""
    opts = " ".join(["/SILENT", "/SP-", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"] + install_scope(relaunch))
    cmd = f'cmd.exe /c start "" /wait "{setup_exe}" {opts}'
    if relaunch:
        cmd += f' & start "" "{relaunch}"'
    return cmd


def install(setup_exe: str, relaunch: str = "") -> None:
    """설치를 따로 띄운다 (이 프로그램은 바로 끝내야 파일을 바꿀 수 있음). 윈도우에서만."""
    if not sys.platform.startswith("win"):
        raise OSError("자동 설치는 윈도우에서만 됩니다 — 받은 파일을 직접 실행해 주세요: " + setup_exe)
    if not os.path.isfile(setup_exe):
        raise FileNotFoundError("설치 파일이 없습니다: " + setup_exe)
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    cmd = install_command(setup_exe, relaunch)
    log("설치 시작: " + cmd)
    subprocess.Popen(cmd, creationflags=flags, close_fds=True, cwd=os.path.dirname(setup_exe) or None)
