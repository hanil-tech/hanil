"""CAD 고유 형식 (CATPart …) → STEP 변환 경로: 외부 명령 틀, 보관, 실패 안내, 로더 연결."""
import os
import shutil
import sys

import pytest

import models
from hanil_unfold import cadconvert as cc, loader


def _fake_converter(tmp_path):
    """{in} 을 무시하고 트레이 STEP 을 {out} 에 쓰는 가짜 변환기 (파이썬 스크립트)."""
    src = models.nested_assembly_step(str(tmp_path / "src.stp"))
    script = tmp_path / "conv.py"
    script.write_text(f"import shutil, sys\nshutil.copy({src!r}, sys.argv[2])\n", encoding="utf-8")
    return f'"{sys.executable}" "{script}" "{{in}}" "{{out}}"'


def test_convert_with_external_command_and_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(loader, "cache_root", lambda: str(tmp_path / "cache"))
    cat = tmp_path / "bracket.CATPart"
    cat.write_bytes(b"not really catia")
    assert cc.is_cad(str(cat)) and cc.backend_name(str(cat)) == "CATIA V5"
    cmd = _fake_converter(tmp_path)
    out = cc.convert_to_step(str(cat), command=cmd)
    assert out.endswith(".stp") and os.path.getsize(out) > 100 and os.path.dirname(out) == cc.converted_dir()
    # 보관된 것은 명령 없이도 다시 쓴다
    assert cc.convert_to_step(str(cat), command="") == out
    # 로더: CATPart 를 열면 STEP 으로 바꿔 읽고 이름은 원래 파일
    monkeypatch.setattr(cc, "USER_COMMAND", cmd)
    m = loader.load(str(cat), use_cache=False)
    assert len(m.solids) >= 2 and m.path == str(cat) and m.converted_from == out


def test_convert_failure_explains(tmp_path, monkeypatch):
    monkeypatch.setattr(loader, "cache_root", lambda: str(tmp_path / "cache"))
    sld = tmp_path / "x.sldprt"
    sld.write_bytes(b"x")
    with pytest.raises(cc.ConvertError) as e:
        cc.convert_to_step(str(sld), command=f'"{sys.executable}" -c "import sys; sys.exit(3)" "{{in}}" "{{out}}"')
    msg = str(e.value)
    assert "외부 변환기" in msg and ("종료 코드 3" in msg)
    assert ("솔리드웍스" in msg) or ("윈도우" in msg)        # COM 자동화도 시도해 본 까닭이 붙음
    with pytest.raises(cc.ConvertError, match="{out}"):
        cc.run_command("noplaceholder", "a", "b")
    with pytest.raises(cc.ConvertError, match="외부 변환기"):
        cc.convert_to_step(str(tmp_path / "y.x_t"), command="")   # 자동화 없는 형식
    monkeypatch.setattr(cc, "USER_COMMAND", "")
    (tmp_path / "y.x_t").write_bytes(b"x")
    with pytest.raises(loader.UnsupportedFormat) as e2:
        loader.load(str(tmp_path / "y.x_t"))
    assert "STEP" in str(e2.value) and "자동 변환" in str(e2.value)
