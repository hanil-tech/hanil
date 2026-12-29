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
    f = fb.analyze(step, body, material="SPCC", clamp=clamp, size=8.0, order="linear", cli=real_cli, kind="frequency",
                   opts={"modes": 3}, pictures=False, bbox=bbox)
    assert f.kind == "frequency" and len(f.modes) == 3 and f.modes[0]["frequency"] > 10 and f.rows and f.judge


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


def test_analyses_catalogue_and_thermal_data():
    """해석 종류 10 가지 (FieldCraft 0.11.0 명령 기준) 와 재질별 열 물성."""
    keys = [a[0] for a in fb.ANALYSES]
    assert keys == ["static", "plastic", "frequency", "buckle", "harmonic", "psd", "heat", "thermal", "transient", "impact"]
    for k in keys:
        assert fb.ANALYSIS_BY_KEY[k][1] and fb.ANALYSIS_BY_KEY[k][2]
    assert fb.thermal("SPCC")[0] == 50.0 and fb.thermal("SUS304")[0] == 16.0 and fb.thermal("AL5052")[2] == 23e-6
    assert fb.material_kind("C1100") == "cu"
    for k in ("hardening", "modes", "psd_g2hz", "t_hot", "film", "end_ms", "drop_mm"):
        assert k in fb.DEFAULTS


def test_result_rows_and_judge_override():
    """rows · judge 가 있으면 정적 안전율 판정 대신 쓰인다 (다른 해석 종류)."""
    r = fb.FeaResult("b", 10, 5, 1.0, "linear", "SPCC", 205000, 210, (0, 0, -1), ["F1"], ["F2"], kind="frequency")
    assert r.verdict()[0] == "안전"                     # max_vm 0 → 안전율 무한
    r.judge = ("공진 위험", "까닭")
    assert r.verdict() == ("공진 위험", "까닭") and r.label == "고유 진동수"
    assert fb._stress_judge(100, 305)[0] == "안전" and fb._stress_judge(400, 305)[0] == "항복 초과"


def test_analyze_rejects_missing_faces_per_kind():
    """종류별 필요한 면 · 힘이 없으면 FieldCraft 를 띄우기 전에 거절."""
    with pytest.raises(fb.FieldCraftError, match="구속 면"):
        fb.analyze("x.step", "b", material="SPCC", force=(0, 0, -1), clamp=[], load=["F1"], size=1, kind="frequency", cli="/nonexistent")
    with pytest.raises(fb.FieldCraftError, match="뜨거운 면"):
        fb.analyze("x.step", "b", material="SPCC", clamp=["F1"], load=[], size=1, kind="heat", cli="/nonexistent")
    with pytest.raises(fb.FieldCraftError, match="하중이 0"):
        fb.analyze("x.step", "b", material="SPCC", force=(0, 0, 0), clamp=["F1"], load=["F2"], size=1, kind="buckle", cli="/nonexistent")


def test_suggest_skips_other_side_of_clamp_plate():
    """쟁반: 바닥 바깥면 고정이면 하중은 바닥 안쪽면 (같은 판) 이 아니라 가장 높은 테두리 면들."""
    import sys
    sys.path.insert(0, os.path.dirname(__file__))
    import models
    occ = fb._occ_faces(models.tray())
    faces = [fb.FaceInfo(f"F{i}", o["point"], False, o["area"], o["normal"], bend=bool(o["span"])) for i, o in enumerate(occ)]
    pts = [o["point"] for o in occ]
    bbox = [[min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]]
    clamp, load = fb.suggest(faces, bbox)
    assert len(clamp) == 1 and clamp[0].area == max(f.area for f in faces)
    assert load and all(abs(f.point[2] - bbox[1][2]) < 0.6 for f in load) and clamp[0] not in load


@pytest.mark.skipif(os.environ.get("QT_QPA_PLATFORM", "offscreen") != "offscreen", reason="화면 없는 Qt")
def test_dialog_kind_switch_shows_fields():
    """해석 종류를 바꾸면 그 종류의 칸만 보이고 면 그룹 제목이 바뀐다."""
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from hanil_unfold.fea_dialog import FeaDialog
    from hanil_unfold import bendcalc as bc
    import sys
    sys.path.insert(0, os.path.dirname(__file__))
    import models
    dlg = FeaDialog(models.tray(), bc.BendSettings(), "쟁반", 1.6, None, cli="/nonexistent")
    assert dlg.kind.count() == len(fb.ANALYSES)
    dlg.kind.setCurrentIndex([dlg.kind.itemData(i) for i in range(dlg.kind.count())].index("heat"))
    app.processEvents()
    assert "뜨거운 면" in dlg.load_box.title() and dlg.form.isRowVisible(dlg.opt["t_hot"]) and not dlg.form.isRowVisible(dlg.opt["modes"])
    assert not dlg.form.isRowVisible(dlg.force_row)
    dlg.kind.setCurrentIndex([dlg.kind.itemData(i) for i in range(dlg.kind.count())].index("impact"))
    app.processEvents()
    assert not dlg.load_box.isEnabled() and not dlg.clamp_box.isEnabled() and dlg.order.currentIndex() == 1
    assert "낙하 충격" in dlg.run_btn.text()
