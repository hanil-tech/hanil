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


def _fake_result(kind="static", vm=100.0, u=0.5, name="b"):
    r = fb.FeaResult(name, 1000, 500, 2.0, "quadratic", "SPCC", 205000, 210, (0, 0, -500), ["F6"], ["F1", "F13"], max_vm=vm, max_u=u,
                     applied=(0, 0, -500), reaction=(0, 0, 500), times={"mesh": 3, "solve": 2}, version="0.11.0", kind=kind)
    import struct, zlib
    def png(w=4, h=3):   # 아주 작은 진짜 PNG
        raw = b"".join(b"\x00" + b"\xff\x00\x00" * w for _ in range(h))
        def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
        return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    r.images = {"응력 von Mises": png(), "변위 (과장)": png()}
    return r


def test_report_rows_compare_and_store(tmp_path, monkeypatch):
    """수치 표 · 두 결과 비교 (숫자 차이 · %) · 보관함 저장 · 읽기."""
    from hanil_unfold import fea_report as fr
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    a, b = _fake_result(vm=100.0, u=0.5), _fake_result(vm=80.0, u=0.4)
    rows = fr.result_rows(a)
    assert rows[0][0] == "판정" and rows[0][1] == "안전" and any(r[0].startswith("최대 von Mises") for r in rows)
    cmp = {r[0]: r for r in fr.compare_rows(a, b)}
    assert cmp["최대 von Mises 응력"][3].startswith("-20") and "(-20.0 %)" in cmp["최대 von Mises 응력"][3]
    assert cmp["판정"][3] == "같음"
    assert fr.first_number("1,715.7 Hz") == 1715.7 and fr.first_number("—") is None
    p = fr.store_save(a, "쟁반", 1.6)
    assert os.path.exists(p)
    ents = fr.store_entries()
    assert ents and ents[0]["name"] == "쟁반" and "정적 강도" in ents[0]["label"] and "t1.6" in ents[0]["label"]
    r2, name, th, _ = fr.store_load(p)
    assert name == "쟁반" and th == 1.6 and r2.max_vm == 100.0 and r2.images["응력 von Mises"][:4] == b"\x89PNG" and r2.verdict() == a.verdict()
    for _ in range(3):
        fr.store_save(b, "x", 2.0, keep=2)
    assert len(fr.store_list_files()) == 2
    # 다른 종류끼리도 비교된다 (항목 이름이 다르면 '—')
    f = _fake_result(kind="frequency")
    f.rows = [["1 차 모드", "1,715.7 Hz", ""]]
    f.judge = ("1 차 1,716 Hz", "")
    cmp2 = {r[0]: r for r in fr.compare_rows(a, f)}
    assert cmp2["1 차 모드"][1] == "—" and cmp2["1 차 모드"][2] == "1,715.7 Hz"


def test_report_pdf_docx(tmp_path):
    """PDF 와 Word 문서가 실제로 만들어진다 (그림 포함)."""
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from hanil_unfold import fea_report as fr
    a, b = _fake_result(vm=100.0), _fake_result(vm=150.0)
    pdf = fr.save_pdf(a, str(tmp_path / "a.pdf"), "쟁반")
    assert os.path.getsize(pdf) > 2000 and open(pdf, "rb").read(5) == b"%PDF-"
    cp = fr.save_compare_pdf(a, b, str(tmp_path / "c.pdf"), "A", "B")
    assert os.path.getsize(cp) > 2000
    docx = pytest.importorskip("docx")
    d = fr.save_docx(a, str(tmp_path / "a.docx"), "쟁반")
    doc = docx.Document(d)
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "정적 강도 해석 보고서" in text and len(doc.inline_shapes) == 2 and doc.tables
    cd = fr.save_compare_docx(a, b, str(tmp_path / "c.docx"), "A", "B")
    assert docx.Document(cd).tables


def test_gif_from_pngs_and_store_movies(tmp_path, monkeypatch):
    """PNG 몇 장 → 반복 GIF, 보관함에 동영상도 같이 저장 · 복원."""
    from hanil_unfold import fea_report as fr
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    a = _fake_result()
    gif = fb._gif(list(a.images.values()) * 3)
    assert gif[:6] in (b"GIF89a", b"GIF87a") and len(gif) > 50
    a.movies = {"변형 흔들기 (응력)": gif}
    p = fr.store_save(a, "쟁반", 1.6)
    r2, *_ = fr.store_load(p)
    assert r2.movies["변형 흔들기 (응력)"] == gif


def test_pick_element_and_sizes():
    """자동 고름: 작은 부품 솔리드, 두께에 비해 큰 요소 · 큰 부품은 쉘, 열 · 낙하는 늘 솔리드."""
    small = ((0, 0, 0), (100, 80, 30))
    big = ((0, 0, 0), (3000, 390, 50))
    assert fb.pick_element(small, 1.6, 3.6) == "solid"
    assert fb.pick_element(small, 1.6, 20.0) == "shell"
    assert fb.pick_element(big, 1.6, 20.0) == "shell"
    assert fb.pick_element(big, 1.6, 20.0, "heat") == "solid" and fb.pick_element(big, 1.6, 20.0, "impact") == "solid"
    assert fb.default_size_for(big, 1.6, "shell") == 37.8 and fb.default_size_for(small, 1.6, "shell") == 3.0
    assert fb.default_size_for(small, 1.6, "solid") == fb.default_size(small, 1.6)


def test_suggest_grating_cover_top_plate_is_load():
    """큰 수평 면이 맨 위 (윗판) 뿐이고 아래는 작은 리브 밑면들 → 테두리 리브 밑 구속, 윗판 하중."""
    top = fb.FaceInfo("F1:face:170", (497, 195, 50), area=318135, normal=(0, 0, 1))
    ribs = [fb.FaceInfo(f"F1:face:{i}", (50 + i * 40, 195, 0), area=2000, normal=(0, 0, -1)) for i in range(10)]
    sides = [fb.FaceInfo("F1:face:2", (3, 195, 22), area=17490, normal=(-1, 0, 0))]
    clamp, load = fb.suggest([top] + ribs + sides, ((0, 0, 0), (995, 390, 50)))
    # 테두리 (8 % = 80 mm 안) 리브 밑면만 받친다: x=50 과 x=410 중 50 만 → 끝 리브
    assert [f.name for f in clamp] == ["F1:face:0"] and load == [top]


def test_grid_surface_help_explains_defects_in_korean():
    from hanil_unfold.fieldcraftbridge import grid_surface_help
    msg = ("solve.static.grid: body `x`: its surface cannot bound a solid: invalid boundary surface: 48 defects; "
           "edge 6038–6039 at (147.3, 233.615, 43.4) mm is shared by 4 triangles; edge 6064–6080 at (147.3, 185.462, 43.4) mm is shared by 4 triangles")
    out = grid_surface_help(msg)
    assert "결함 48 곳" in out and "(147.3, 233.615, 43.4)" in out
    assert "면이 3 ~ 4 장" in out and "고치는 법" in out and "Boolean" in out
    assert "FieldCraft 원문" in out
    out2 = grid_surface_help("its surface cannot bound a solid: invalid boundary surface: 2 defects; vertex 12 at (1, 2, 3) mm joins separate sheets")
    assert "점으로만 닿음" in out2
