"""CAD 고유 형식 (CATIA · 솔리드웍스 · 인벤터 · NX · Creo · Parasolid …) 을 STEP 으로 바꿔 연다.

OpenCASCADE 는 STEP · IGES · BREP 만 읽으므로 고유 형식은 두 길로 STEP 을 만든다:
  1) 외부 변환 명령 (설정 [CAD 변환기 설정]): "{in}" → "{out}" 자리를 채워 실행 — CAD Exchanger · Datakit CrossCad · 3D-Tool 같은
     변환기, 또는 회사 스크립트. 어떤 형식이든 변환기가 지원하면 된다.
  2) 그 PC 에 깔린 CAD 를 COM 자동화로 (윈도우, pywin32): CATIA V5 (CATIA.Application — ExportData "stp"),
     솔리드웍스 (SldWorks.Application — 열어서 STEP 으로 저장), 인벤터 (Inventor.Application — SaveAs .stp).
     CAD 가 깔려 있고 라이선스가 있는 PC 에서만 된다 (CAD 가 없으면 STEP 으로 저장해 달라는 안내).
바꾼 STEP 은 보관 폴더 (AppData/Local/HanilUnfold/cache/converted) 에 두고 같은 파일이면 다시 쓴다."""
from __future__ import annotations

import hashlib
import os
import shlex
import shutil
import subprocess
import sys

CATIA_EXT = (".catpart", ".catproduct", ".cgr")
SOLIDWORKS_EXT = (".sldprt", ".sldasm")
INVENTOR_EXT = (".ipt", ".iam")
OTHER_EXT = (".prt", ".asm", ".x_t", ".x_b", ".sat", ".jt", ".3dxml", ".model", ".par", ".psm", ".dgn")
CAD_EXTENSIONS = CATIA_EXT + SOLIDWORKS_EXT + INVENTOR_EXT + OTHER_EXT

USER_COMMAND = ""        # 앱 설정 [CAD 변환기 설정] 의 명령 틀, 예: "C:\\Program Files\\CAD Exchanger\\bin\\ExchangerConv.exe" -i "{in}" -e "{out}"
TIMEOUT_SEC = 1800


class ConvertError(Exception):
    """바꾸지 못함 (까닭 글). 호출한 쪽이 STEP 으로 저장해 달라는 안내에 붙인다."""


def is_cad(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in CAD_EXTENSIONS


def converted_dir():
    from .loader import cache_root
    return os.path.join(cache_root(), "converted")


def converted_path(path: str) -> str:
    """원본 경로 · 크기 · 수정 시각으로 정해지는 STEP 보관 경로."""
    try:
        st = os.stat(path)
        key = f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}"
    except OSError:
        key = os.path.abspath(path)
    h = hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]
    base = os.path.splitext(os.path.basename(path))[0]
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in base)[:40]
    return os.path.join(converted_dir(), f"{safe}_{h}.stp")


def _ok(out):
    return os.path.isfile(out) and os.path.getsize(out) > 100


# ---------------------------------------------------------------- 1) 외부 명령

def run_command(template: str, src: str, out: str, progress=None):
    if not template or "{out}" not in template:
        raise ConvertError("변환 명령에 {out} 자리가 없습니다 (설정 [CAD 변환기 설정])")
    cmd = template.replace("{in}", src).replace("{out}", out)
    if progress:
        progress("외부 변환기로 STEP 만드는 중…")
    try:
        args = shlex.split(cmd, posix=(os.name != "nt")) if os.name != "nt" else cmd
        r = subprocess.run(args, capture_output=True, text=True, timeout=TIMEOUT_SEC,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except FileNotFoundError as e:
        raise ConvertError(f"변환기를 찾을 수 없습니다: {e}") from e
    except subprocess.TimeoutExpired as e:
        raise ConvertError(f"변환기가 {TIMEOUT_SEC // 60} 분 안에 끝나지 않았습니다") from e
    if not _ok(out):
        tail = ((r.stderr or "") + (r.stdout or "")).strip()[-600:]
        raise ConvertError(f"변환기가 STEP 을 만들지 못했습니다 (종료 코드 {r.returncode})\n{tail}")
    return out


# ---------------------------------------------------------------- 2) CAD COM 자동화 (윈도우)

def _com():
    if sys.platform != "win32":
        raise ConvertError("CAD 자동 변환은 윈도우에서 CAD 가 깔린 PC 에서만 됩니다")
    try:
        import pythoncom  # noqa: F401
        import win32com.client  # noqa: F401
    except ImportError as e:
        raise ConvertError("pywin32 가 없어 CAD 자동화를 쓸 수 없습니다") from e
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    return win32com.client


def _dispatch(wc, progid, name):
    try:
        return wc.GetActiveObject(progid)
    except Exception:  # noqa: BLE001
        pass
    try:
        return wc.Dispatch(progid)
    except Exception as e:  # noqa: BLE001
        raise ConvertError(f"이 PC 에서 {name} 를 찾지 못했습니다 ({progid}) — {name} 가 깔려 있어야 자동 변환이 됩니다") from e


def via_catia(src, out, progress=None):
    wc = _com()
    if progress:
        progress("CATIA 로 STEP 만드는 중… (CATIA 가 켜집니다)")
    app = _dispatch(wc, "CATIA.Application", "CATIA V5")
    was_visible = None
    try:
        was_visible = app.Visible
        app.Visible = False
    except Exception:  # noqa: BLE001
        pass
    doc = app.Documents.Open(src)
    try:
        doc.ExportData(out, "stp")
    finally:
        try:
            doc.Close()
        except Exception:  # noqa: BLE001
            pass
        if was_visible is not None:
            try:
                app.Visible = was_visible
            except Exception:  # noqa: BLE001
                pass
    if not _ok(out):
        raise ConvertError("CATIA 가 STEP 을 만들지 못했습니다 (STEP 내보내기 라이선스 · 파일 확인)")
    return out


def via_solidworks(src, out, progress=None):
    wc = _com()
    if progress:
        progress("솔리드웍스로 STEP 만드는 중… (솔리드웍스가 켜집니다)")
    sw = _dispatch(wc, "SldWorks.Application", "솔리드웍스")
    kind = 1 if src.lower().endswith(".sldprt") else 2          # swDocPART = 1, swDocASSEMBLY = 2
    doc = sw.OpenDoc6(src, kind, 1, "", 0, 0)                   # swOpenDocOptions_Silent = 1
    if doc is None:
        raise ConvertError("솔리드웍스가 파일을 열지 못했습니다")
    try:
        ok = doc.SaveAs3(out, 0, 0)
        if not ok and not _ok(out):
            raise ConvertError("솔리드웍스가 STEP 으로 저장하지 못했습니다")
    finally:
        try:
            sw.CloseDoc(doc.GetTitle())
        except Exception:  # noqa: BLE001
            pass
    return out


def via_inventor(src, out, progress=None):
    wc = _com()
    if progress:
        progress("인벤터로 STEP 만드는 중… (인벤터가 켜집니다)")
    inv = _dispatch(wc, "Inventor.Application", "인벤터")
    doc = inv.Documents.Open(src, False)
    try:
        doc.SaveAs(out, True)
    finally:
        try:
            doc.Close(True)
        except Exception:  # noqa: BLE001
            pass
    if not _ok(out):
        raise ConvertError("인벤터가 STEP 을 만들지 못했습니다")
    return out


COM_BACKENDS = {ext: via_catia for ext in CATIA_EXT}
COM_BACKENDS.update({ext: via_solidworks for ext in SOLIDWORKS_EXT})
COM_BACKENDS.update({ext: via_inventor for ext in INVENTOR_EXT})


def backend_name(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in CATIA_EXT:
        return "CATIA V5"
    if ext in SOLIDWORKS_EXT:
        return "솔리드웍스"
    if ext in INVENTOR_EXT:
        return "인벤터"
    return ""


# ---------------------------------------------------------------- 들머리

def convert_to_step(path: str, progress=None, command: str | None = None, use_cache=True) -> str:
    """CAD 고유 형식 → STEP 경로. 보관된 것이 있으면 그것, 아니면 외부 명령 → CAD 자동화 순으로.
    실패하면 ConvertError (까닭들)."""
    out = converted_path(path)
    if use_cache and _ok(out):
        return out
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".part.stp"
    if os.path.exists(tmp):
        os.remove(tmp)
    ext = os.path.splitext(path)[1].lower()
    reasons = []
    cmd = command if command is not None else USER_COMMAND
    if cmd:
        try:
            run_command(cmd, path, tmp, progress)
            shutil.move(tmp, out)
            return out
        except ConvertError as e:
            reasons.append(f"외부 변환기: {e}")
    fn = COM_BACKENDS.get(ext)
    if fn is not None:
        try:
            fn(path, tmp, progress)
            shutil.move(tmp, out)
            return out
        except ConvertError as e:
            reasons.append(str(e))
        except Exception as e:  # noqa: BLE001
            reasons.append(f"{backend_name(path)} 자동화 오류: {e}")
    else:
        reasons.append("이 형식은 CAD 자동화가 없어 외부 변환기 (설정 [CAD 변환기 설정]) 가 있어야 합니다")
    if os.path.exists(tmp):
        try:
            os.remove(tmp)
        except OSError:
            pass
    raise ConvertError("\n".join(reasons))
