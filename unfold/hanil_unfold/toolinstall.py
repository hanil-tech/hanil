"""같이 쓰는 프로그램 (FieldCraft · Serpentine3D · Blender) 을 프로그램 안에서 받아 설치한다.

받는 곳은 각 프로젝트의 공식 배포 주소 (GitHub Releases · winget) 이고, 설치 위치는
  FieldCraft   : %LOCALAPPDATA%\\HanilUnfold\\tools\\fieldcraft\\fieldcraft-cli.exe   (zip 을 풀기만 — 관리자 권한 불필요)
  Serpentine3D : 그 설치 프로그램을 조용히 (/VERYSILENT /CURRENTUSER) 돌림 → %LOCALAPPDATA%\\Programs\\Serpentine3D\\serp3d.exe
  Blender      : winget install BlenderFoundation.Blender (윈도우 10/11 기본 포함) — 없으면 내려받기 페이지를 연다
설치 프로그램 (Inno Setup, packaging/setup.iss) 에서도 같은 것을 "같이 받기" 로 고를 수 있다.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

FIELDCRAFT_REPO = "https://github.com/tangency-labs/fieldcraft"
FIELDCRAFT_FALLBACK = "0.11.0"                       # 최신 판을 못 알아내면 (인터넷 제한) 이 판
SERP_SETUP_URL = "https://github.com/chisomobanzi/Serpentine3D/releases/latest/download/Serpentine3D-Setup-x86_64.exe"
BLENDER_WINGET = "BlenderFoundation.Blender"
BLENDER_PAGE = "https://www.blender.org/download/"
ODA_PAGE = "https://www.opendesign.com/guestfiles/oda_file_converter"
SIZES = {"fieldcraft": "약 330 MB", "serp3d": "약 125 MB", "blender": "약 350 MB"}


class InstallError(Exception):
    pass


def tools_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "HanilUnfold", "tools")


def fieldcraft_home() -> str:
    return os.path.join(tools_dir(), "fieldcraft")


# ---------------------------------------------------------------- 받기

def _download(url: str, dest: str, progress=None, timeout: float = 60.0) -> str:
    from .updater import download
    try:
        return download(url, dest, progress=progress, timeout=timeout)
    except InterruptedError:
        raise
    except Exception as e:  # noqa: BLE001
        raise InstallError(f"받지 못했습니다: {url}\n{e}") from e


def fieldcraft_latest(timeout: float = 15.0) -> str:
    """GitHub 의 최신 FieldCraft 판 번호 (예 "0.11.0"). 못 알아내면 FIELDCRAFT_FALLBACK."""
    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    try:
        op = urllib.request.build_opener(_NoRedirect)
        req = urllib.request.Request(FIELDCRAFT_REPO + "/releases/latest", method="HEAD",
                                     headers={"User-Agent": "HanilUnfold"})
        try:
            op.open(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location", "") if e.code in (301, 302, 303, 307, 308) else ""
            m = re.search(r"/tag/v?(\d+\.\d+\.\d+)", loc)
            if m:
                return m.group(1)
    except Exception:  # noqa: BLE001
        pass
    return FIELDCRAFT_FALLBACK


def fieldcraft_url(version: str) -> str:
    if sys.platform == "win32":
        name = f"fieldcraft-{version}-windows-x64.zip"
    elif sys.platform == "darwin":
        name = f"fieldcraft-{version}-macos-arm64.tar.gz"
    else:
        name = f"fieldcraft-{version}-linux-x86_64.tar.gz"
    return f"{FIELDCRAFT_REPO}/releases/download/v{version}/{name}"


def _extract_flat(archive: str, dest: str):
    """zip · tar.gz 를 dest 에 푼다. 맨 위 폴더 하나 (fieldcraft-0.11.0-windows-x64/) 는 벗긴다."""
    tmp = dest + ".new"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    if archive.lower().endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():                   # zip-slip 방지
                if os.path.isabs(info.filename) or ".." in info.filename.replace("\\", "/").split("/"):
                    raise InstallError("압축 파일 안 경로가 이상합니다: " + info.filename)
            z.extractall(tmp)
    else:
        with tarfile.open(archive) as t:
            t.extractall(tmp, filter="data")
    items = os.listdir(tmp)
    root = os.path.join(tmp, items[0]) if len(items) == 1 and os.path.isdir(os.path.join(tmp, items[0])) else tmp
    shutil.rmtree(dest, ignore_errors=True)
    shutil.move(root, dest)
    shutil.rmtree(tmp, ignore_errors=True)


def install_fieldcraft(progress=None, version: str = "") -> str:
    """FieldCraft 를 받아 tools/fieldcraft 에 풀고 fieldcraft-cli 경로를 돌려준다. progress(받은, 전체) → False 면 그만."""
    version = version or fieldcraft_latest()
    url = fieldcraft_url(version)
    os.makedirs(tools_dir(), exist_ok=True)
    archive = os.path.join(tools_dir(), os.path.basename(url))
    _download(url, archive, progress)
    home = fieldcraft_home()
    try:
        _extract_flat(archive, home)
    except (zipfile.BadZipFile, tarfile.TarError, OSError) as e:
        raise InstallError(f"압축을 풀지 못했습니다: {e}") from e
    finally:
        try:
            os.remove(archive)
        except OSError:
            pass
    for cand in ("fieldcraft-cli.exe", "fieldcraft-cli", os.path.join("bin", "fieldcraft-cli")):
        p = os.path.join(home, cand)
        if os.path.isfile(p):
            if os.name != "nt":
                os.chmod(p, 0o755)
            return p
    raise InstallError("푼 폴더에 fieldcraft-cli 가 없습니다: " + home)


def install_serpentine(progress=None) -> str:
    """Serpentine3D 윈도우 설치 프로그램을 받아 조용히 설치 (내 계정, 관리자 권한 불필요) → serp3d.exe 경로."""
    if sys.platform != "win32":
        raise InstallError("Serpentine3D 자동 설치는 윈도우에서만 됩니다 — " + SERP_SETUP_URL.rsplit("/", 3)[0])
    os.makedirs(tools_dir(), exist_ok=True)
    setup = os.path.join(tools_dir(), "Serpentine3D-Setup-x86_64.exe")
    _download(SERP_SETUP_URL, setup, progress, timeout=120.0)
    try:
        r = subprocess.run([setup, "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES", "/CURRENTUSER"], timeout=1800)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise InstallError(f"Serpentine3D 설치 프로그램을 돌리지 못했습니다: {e}") from e
    finally:
        try:
            os.remove(setup)
        except OSError:
            pass
    if r.returncode != 0:
        raise InstallError(f"Serpentine3D 설치가 끝나지 않았습니다 (종료 코드 {r.returncode}) — 직접 설치해 주세요: " + SERP_SETUP_URL)
    from .serpbridge import find_serp
    exe, _ = find_serp()
    if not exe:
        raise InstallError("설치는 됐지만 serp3d.exe 를 찾지 못했습니다 — [Serpentine3D 위치 설정] 에서 골라 주세요")
    return exe


def winget_available() -> bool:
    return sys.platform == "win32" and bool(shutil.which("winget"))


def install_blender(progress=None) -> str:
    """winget 으로 Blender 설치 → blender.exe 경로. winget 이 없으면 InstallError (내려받기 페이지 안내)."""
    if not winget_available():
        raise InstallError("이 PC 에 winget 이 없어 자동 설치가 안 됩니다 — " + BLENDER_PAGE + " 에서 받아 설치한 뒤 "
                           "[Blender 위치 설정] 에서 blender.exe 를 고르세요.")
    if progress:
        progress(0, 0)
    try:
        r = subprocess.run(["winget", "install", "-e", "--id", BLENDER_WINGET, "--silent", "--disable-interactivity",
                            "--accept-package-agreements", "--accept-source-agreements"],
                           capture_output=True, text=True, timeout=3600,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as e:
        raise InstallError(f"winget 을 돌리지 못했습니다: {e}") from e
    if r.returncode not in (0, -1978335189, 0x8A15002B):   # 0x8A15002B = 이미 설치됨
        raise InstallError("winget 설치 실패:\n" + (r.stdout or r.stderr or "")[-600:])
    from .blenderbridge import find_blender
    exe = find_blender()
    if not exe:
        raise InstallError("설치는 됐지만 blender.exe 를 찾지 못했습니다 — [Blender 위치 설정] 에서 골라 주세요")
    return exe


def install_oda_from(msi_path: str, progress=None) -> str:
    """회사 폴더에 받아 둔 ODA File Converter MSI 를 조용히 (msiexec /passive) 설치 → ODAFileConverter.exe 경로.
    ODA 사용권이 재배포를 제한하므로 프로그램이 받아 주지는 않고, 회사가 받아 둔 파일을 고른다."""
    if sys.platform != "win32":
        raise InstallError("ODA File Converter 설치는 윈도우에서만 됩니다")
    if not os.path.isfile(msi_path):
        raise InstallError("MSI 파일이 없습니다: " + msi_path)
    if progress:
        progress(0, 0)
    try:
        r = subprocess.run(["msiexec.exe", "/i", msi_path, "/passive", "/norestart"], timeout=1800)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise InstallError(f"msiexec 를 돌리지 못했습니다: {e}") from e
    if r.returncode not in (0, 1641, 3010):             # 1641 · 3010 = 다시 시작 필요하지만 설치됨
        raise InstallError(f"ODA File Converter 설치가 끝나지 않았습니다 (msiexec 종료 코드 {r.returncode})")
    from .dxf2d import find_converter
    exe = find_converter()
    if not exe:
        raise InstallError("설치는 됐지만 ODAFileConverter.exe 를 찾지 못했습니다 — [DWG 변환기 위치] 에서 골라 주세요")
    return exe


INSTALLERS = {"fieldcraft": install_fieldcraft, "serp3d": install_serpentine, "blender": install_blender}
