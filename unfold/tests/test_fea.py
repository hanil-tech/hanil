"""강도 해석 (FieldCraft) · Serpentine3D 연동 — 실행 파일 없이 도는 부분과, 있으면 실제 해석."""
import json
import os
import subprocess
import sys

import pytest

import models
from hanil_unfold import fieldcraftbridge as fb
from hanil_unfold import loader, serpbridge


def test_find_cli_and_elastic(tmp_path, monkeypatch):
    monkeypatch.setattr(fb, "USER_CLI", "")
    monkeypatch.delenv("FIELDCRAFT_CLI", raising=False)
    monkeypatch.setattr(fb.shutil, "which", lambda *_: None)
    assert fb.find_cli("") == ""
    exe = tmp_path / "bin" / ("fieldcraft-cli.exe" if sys.platform == "win32" else "fieldcraft-cli")
    exe.parent.mkdir()
    exe.write_bytes(b"")
    assert fb.find_cli(str(tmp_path)) == str(exe)           # 폴더를 골라도 bin/ 안에서 찾는다
    assert fb.find_cli(str(exe)) == str(exe)
    e, nu, dens, ys = fb.elastic("SPCC")
    assert e == 205000 and nu == 0.3 and abs(dens - 7.85e-9) < 1e-12 and ys == 210
    e, nu, dens, ys = fb.elastic("AL5052")
    assert e == 70000 and nu == 0.33 and ys == 195
    assert fb.elastic("SUS304")[0] == 193000


def test_suggest_faces_and_size():
    F = fb.FaceInfo
    faces = [F("F1:face:1", (50, 40, 0), False, 8000, (0, 0, -1)), F("F1:face:2", (50, 40, 1.6), False, 8000, (0, 0, 1)),
             F("F1:face:3", (0, 40, 15), False, 2400, (-1, 0, 0)), F("F1:face:4", (50, -2, 18), False, 2700, (0, -1, 0)),
             F("F1:face:5", (10, 10, 1), True, 30), F("F1:face:6", (50, 2, 2), False, 150, bend=True)]
    clamp, load = fb.suggest(faces, None)
    assert [f.name for f in clamp] == ["F1:face:5"]           # 구멍이 있으면 구멍 고정
    assert load[0].name == "F1:face:2"                        # 가장 높은 수평 큰 면 (쟁반 안쪽 바닥) 에 하중
    clamp, load = fb.suggest(faces[:4] + faces[5:], None)
    assert clamp[0].name == "F1:face:1" and load[0].name == "F1:face:2"   # 구멍 없으면 바깥 바닥 고정 (절곡 R 은 제외)
    assert "절곡 R 6" in faces[5].label
    assert fb.default_size([(0, 0, 0), (100, 80, 30)], 1.6) == 3.3
    assert fb.default_size([(0, 0, 0), (2000, 1000, 500)], 1.0) == 20.0
    assert "구멍 5" in faces[4].label and "2,400 mm²" in faces[2].label


def test_result_verdict_and_balance():
    r = fb.FeaResult("b", 10, 5, 3.0, "quadratic", "SPCC", 205000, 210, (0, 0, -500), ["a"], ["b"],
                     max_vm=42.0, applied=(0, 0, -500), reaction=(0, 0, 500.0))
    assert r.safety == 5.0 and r.verdict()[0] == "안전" and r.balance_err < 1e-12
    r.max_vm = 150
    assert r.verdict()[0] == "주의"
    r.max_vm = 300
    assert r.verdict()[0] == "항복 초과"
    from hanil_unfold.fea_dialog import report_text
    txt = report_text(r, "쟁반")
    assert "항복 초과" in txt and "FieldCraft" in txt


def test_csv_points(tmp_path):
    p = tmp_path / "probe.csv"
    p.write_text("node,x [mm],y [mm],z [mm],ux [mm]\n7,1.5,2,3,0\n9,0,0,0.5,0\n", encoding="utf-8")
    pts = fb._csv_points(str(p))
    assert pts[7] == (1.5, 2.0, 3.0) and pts[9][2] == 0.5


def test_serp_find_and_loader(tmp_path, monkeypatch):
    monkeypatch.setattr(serpbridge, "USER_SERP", "")
    monkeypatch.delenv("SERP3D_EXE", raising=False)
    monkeypatch.setattr(serpbridge.shutil, "which", lambda *_: None)
    assert serpbridge.find_serp("") == ("", "")
    b = tmp_path / "serp3d-batch"
    b.write_bytes(b"")
    assert serpbridge.find_serp(str(b)) == (str(b), "batch")
    a = tmp_path / "serp3d.exe"
    a.write_bytes(b"")
    assert serpbridge.find_serp(str(a)) == (str(a), "app")
    assert serpbridge.is_serp_file("x.3DM") and ".skp" in loader.SUPPORTED_EXTENSIONS
    compile(serpbridge._SCRIPT, "serp_script", "exec")
    p = tmp_path / "part.skp"
    p.write_bytes(b"SKP")
    with pytest.raises(loader.UnsupportedFormat) as ei:
        loader.load(str(p), use_cache=False)
    assert "Serpentine3D" in str(ei.value)
    from hanil_unfold.app import OPEN_FILTER
    assert "*.3dm" in OPEN_FILTER and "*.skp" in OPEN_FILTER


def test_serp_batch_script_runs_with_fake_batch(tmp_path, monkeypatch):
    """serp3d-batch 를 흉내낸 스크립트로 변환 호출 · 보관 경로를 확인."""
    fake = tmp_path / ("serp3d-batch.cmd" if sys.platform == "win32" else "serp3d-batch")
    if sys.platform == "win32":
        fake.write_text("@echo off\r\ncopy /y \"%2\" \"%3\" >nul\r\n")
    else:
        fake.write_text("#!/bin/sh\ncp \"$2\" \"$3\"\n")
        fake.chmod(0o755)
    src = tmp_path / "m.3dm"
    src.write_bytes(b"x" * 500)
    from hanil_unfold import cadconvert
    monkeypatch.setattr(cadconvert, "converted_path", lambda p: str(tmp_path / "conv" / "m.stp"))
    out = serpbridge.to_step(str(src), exe=str(fake), use_cache=False)
    assert os.path.getsize(out) == 500


@pytest.fixture
def real_cli():
    cli = fb.find_cli(os.environ.get("FIELDCRAFT_CLI", ""))
    if not cli or fb.cli_version(cli) < fb.MIN_VERSION:
        pytest.skip("FieldCraft 0.11+ 없음")
    return cli


def test_real_fieldcraft_tray(real_cli, tmp_path):
    step = str(tmp_path / "tray.step")
    shape = models.tray()
    fb.write_step(shape, step)
    body, faces, bbox = fb.inspect(step, real_cli, shape)
    assert len(faces) >= 20 and sum(1 for f in faces if f.area) >= 10
    clamp, load = fb.suggest(faces, bbox)
    r = fb.analyze(step, body, material="SPCC", force=(0, 0, -500), clamp=clamp, load=load, size=8.0, cli=real_cli,
                   pictures=True)
    assert r.max_vm > 0 and r.max_u > 0 and r.balance_err < 1e-6
    assert r.vm_point and len(r.images) >= 4 and all(v[:4] == b"\x89PNG" for v in r.images.values())


def test_mcp_client_timeout_and_stderr_not_piped(tmp_path, monkeypatch):
    """응답이 없으면 제한 시간 뒤 오류 (교착 아님), FieldCraft 의 오류 출력은 기록 파일로 간다."""
    import stat
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    fake = tmp_path / "fieldcraft-cli"
    fake.write_text("#!/bin/sh\nwhile read line; do echo 'noise to stderr' >&2; done\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    if os.name == "nt":
        pytest.skip("셸 스크립트 흉내는 윈도우에서 돌지 않음")
    monkeypatch.setattr(fb, "QUICK_SEC", 1)
    t0 = __import__("time").time()
    with pytest.raises(fb.FieldCraftError) as ei:
        fc = fb.FieldCraft.__new__(fb.FieldCraft)
        fb.FieldCraft.__init__(fc, str(fake), timeout=1)
    assert __import__("time").time() - t0 < 130 and "응답하지 않았습니다" in str(ei.value) or "끝났습니다" in str(ei.value)
    assert os.path.exists(fb.log_path()) and "fieldcraft.log" in fb.log_path()
