"""Blender 로 여는 형식 (.blend · FBX · Collada · USD · X3D) → OBJ.

이 PC 에 깔린 Blender 를 화면 없이 (-b) 돌려 장면의 메시를 OBJ 로 내보내고, 그 OBJ 를 meshload 가 읽는다.
Blender 의 장면 단위 (m · mm) 를 보고 mm 로 맞춘다. 바꾼 OBJ 는 cadconvert 의 보관 폴더에 남는다.
"""
from __future__ import annotations

import glob
import os
import shutil
import subprocess
import sys
import tempfile

BLENDER_EXTENSIONS = (".blend", ".fbx", ".dae", ".usd", ".usda", ".usdc", ".usdz", ".x3d", ".wrl")
USER_BLENDER = ""            # 앱 설정 [Blender 위치] 에서 고른 실행 파일
TIMEOUT_SEC = 900


class BlenderError(Exception):
    pass


def is_blender_file(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in BLENDER_EXTENSIONS


def find_blender(user_path: str = "") -> str:
    """Blender 실행 파일 경로. 없으면 ""."""
    cands = [user_path or USER_BLENDER, os.environ.get("BLENDER_EXE", ""), shutil.which("blender") or ""]
    if sys.platform == "win32":
        for root in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                     os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     os.environ.get("ProgramW6432", r"C:\Program Files")):
            cands += sorted(glob.glob(os.path.join(root, "Blender Foundation", "Blender*", "blender.exe")), reverse=True)
            cands += glob.glob(os.path.join(root, "Steam", "steamapps", "common", "Blender", "blender.exe"))
        local = os.environ.get("LOCALAPPDATA", "")
        if local:
            cands.append(os.path.join(local, "Microsoft", "WindowsApps", "blender.exe"))
    elif sys.platform == "darwin":
        cands += ["/Applications/Blender.app/Contents/MacOS/Blender"]
        cands += glob.glob(os.path.expanduser("~/Applications/Blender*.app/Contents/MacOS/Blender"))
    else:
        cands += ["/usr/bin/blender", "/snap/bin/blender", "/usr/local/bin/blender"]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return ""


# Blender 안에서 도는 스크립트. 인자: -- <원본> <OBJ 출력>
_SCRIPT = r'''
import bpy, sys, os
argv = sys.argv[sys.argv.index("--") + 1:]
src, out = argv[0], argv[1]
ext = os.path.splitext(src)[1].lower()
if ext != ".blend":
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=src)
    elif ext == ".dae":
        bpy.ops.wm.collada_import(filepath=src)
    elif ext in (".usd", ".usda", ".usdc", ".usdz"):
        bpy.ops.wm.usd_import(filepath=src)
    elif ext in (".x3d", ".wrl"):
        bpy.ops.import_scene.x3d(filepath=src)
    else:
        raise SystemExit("unsupported " + ext)
# 장면 단위 → mm. scale_length: 1 BU 가 몇 m 인지 (mm 장면이면 0.001)
us = bpy.context.scene.unit_settings
scale = 1000.0 * (us.scale_length if us.system != "NONE" else 1.0)
# 숨긴 것 · 메시 아닌 것은 빼고, 수정자 (Solidify · Bevel) 는 적용한 결과로
for ob in list(bpy.data.objects):
    if ob.type != "MESH":
        ob.hide_set(True)
kw = dict(filepath=out, apply_modifiers=True, export_materials=False, export_uv=False, export_normals=False,
          export_triangulated_mesh=True, forward_axis="Y", up_axis="Z", global_scale=scale, export_eval_mode="DAG_EVAL_VIEWPORT")
try:
    bpy.ops.wm.obj_export(**kw)
except AttributeError:   # Blender 3.2 이전
    bpy.ops.export_scene.obj(filepath=out, use_materials=False, use_uvs=False, use_normals=False, use_triangles=True,
                             axis_forward="Y", axis_up="Z", global_scale=scale, use_mesh_modifiers=True)
print("HANIL_OBJ_OK")
'''


def to_obj(path: str, progress=None, blender: str | None = None, use_cache: bool = True) -> str:
    """Blender 형식 → OBJ 경로 (보관 폴더). Blender 가 없거나 실패하면 BlenderError."""
    from .cadconvert import converted_path
    out = os.path.splitext(converted_path(path))[0] + ".obj"
    if use_cache and os.path.isfile(out) and os.path.getsize(out) > 0:
        return out
    exe = find_blender(blender or "")
    if not exe:
        raise BlenderError(
            "이 PC 에서 Blender 를 찾지 못했습니다. Blender (blender.org, 무료) 를 설치하거나 "
            "[설정·도움말 → Blender 위치 설정] 에서 blender.exe 를 골라 주세요.\n"
            "또는 Blender 에서 File → Export → STL / OBJ / glTF 로 저장한 파일을 열어 주세요.")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if progress:
        progress(f"Blender 로 {os.path.basename(path)} 읽는 중…")
    fd, script = tempfile.mkstemp(suffix=".py", prefix="hanil_blender_")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(_SCRIPT)
    tmp = out + ".part.obj"
    ext = os.path.splitext(path)[1].lower()
    cmd = [exe, "-b"] + ([path] if ext == ".blend" else ["--factory-startup"]) + ["--python", script, "--", path, tmp]
    try:
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_SEC, creationflags=flags,
                             encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        raise BlenderError(f"Blender 가 {TIMEOUT_SEC // 60} 분 안에 끝나지 않았습니다") from None
    finally:
        try:
            os.remove(script)
        except OSError:
            pass
    if "HANIL_OBJ_OK" not in (res.stdout or "") or not os.path.isfile(tmp):
        tail = "\n".join(((res.stderr or "") + "\n" + (res.stdout or "")).strip().splitlines()[-8:])
        raise BlenderError(f"Blender 가 OBJ 를 만들지 못했습니다:\n{tail}")
    shutil.move(tmp, out)
    return out
