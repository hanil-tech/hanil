"""받아서 설치 — 압축 풀기 (맨 위 폴더 벗김 · 경로 검사) · 주소 · 찾기 경로. 실제 내려받기는 하지 않는다."""
import os
import tarfile
import zipfile

import pytest

from hanil_unfold import fieldcraftbridge as fb
from hanil_unfold import toolinstall as ti


def test_urls_and_sizes():
    assert ti.fieldcraft_url("0.11.0").endswith("/v0.11.0/fieldcraft-0.11.0-" + ("windows-x64.zip" if os.name == "nt" else
                                                                                 "linux-x86_64.tar.gz"))
    assert ti.SERP_SETUP_URL.endswith("Serpentine3D-Setup-x86_64.exe")
    assert set(ti.INSTALLERS) == {"fieldcraft", "serp3d", "blender"} and set(ti.SIZES) == set(ti.INSTALLERS)


def test_extract_strips_top_folder(tmp_path):
    z = tmp_path / "fc.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("fieldcraft-0.11.0-windows-x64/fieldcraft-cli.exe", b"MZ")
        f.writestr("fieldcraft-0.11.0-windows-x64/NOTICE", b"n")
    dest = tmp_path / "fieldcraft"
    ti._extract_flat(str(z), str(dest))
    assert (dest / "fieldcraft-cli.exe").read_bytes() == b"MZ" and not (tmp_path / "fieldcraft.new").exists()
    t = tmp_path / "fc.tar.gz"
    with tarfile.open(t, "w:gz") as f:
        p = tmp_path / "bin"
        p.mkdir()
        (p / "fieldcraft-cli").write_bytes(b"ELF")
        f.add(p, arcname="fieldcraft-0.11.0-linux-x86_64/bin")
    ti._extract_flat(str(t), str(dest))
    assert (dest / "bin" / "fieldcraft-cli").exists() and not (dest / "fieldcraft-cli.exe").exists()   # 예전 것은 지움
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as f:
        f.writestr("../evil.exe", b"x")
    with pytest.raises(ti.InstallError):
        ti._extract_flat(str(bad), str(tmp_path / "x"))


def test_install_fieldcraft_with_fake_download(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(fb, "USER_CLI", "")
    monkeypatch.delenv("FIELDCRAFT_CLI", raising=False)
    monkeypatch.setattr(fb.shutil, "which", lambda *_: None)
    exe = "fieldcraft-cli.exe" if os.name == "nt" else "fieldcraft-cli"

    def fake_download(url, dest, progress=None, timeout=0):
        name = os.path.basename(url)
        if name.endswith(".zip"):
            with zipfile.ZipFile(dest, "w") as f:
                f.writestr(f"top/{exe}", b"MZ")
        else:
            d = tmp_path / "src" / "bin"
            d.mkdir(parents=True)
            (d / exe).write_bytes(b"ELF")
            with tarfile.open(dest, "w:gz") as f:
                f.add(tmp_path / "src", arcname="top")
        progress(1, 1)
        return dest
    monkeypatch.setattr(ti, "_download", fake_download)
    path = ti.install_fieldcraft(progress=lambda g, t: None, version="0.11.0")
    assert os.path.isfile(path) and path.startswith(ti.fieldcraft_home())
    assert fb.find_cli("") == path                      # 프로그램이 그 자리를 저절로 찾는다
    assert not os.listdir(ti.tools_dir()) == []


def test_fieldcraft_latest_falls_back(monkeypatch):
    monkeypatch.setattr(ti.urllib.request, "build_opener", lambda *a: (_ for _ in ()).throw(OSError("no net")))
    assert ti.fieldcraft_latest() == ti.FIELDCRAFT_FALLBACK


def test_setup_iss_has_download_tasks():
    iss = open(os.path.join(os.path.dirname(__file__), "..", "packaging", "setup.iss"), encoding="utf-8").read()
    assert 'Name: "fieldcraft"' in iss and 'Name: "serp3d"' in iss and "CreateDownloadPage" in iss
    assert "tools\\fieldcraft" in iss and "/VERYSILENT" in iss


def test_setup_iss_oda_optional():
    iss = open(os.path.join(os.path.dirname(__file__), "..", "packaging", "setup.iss"), encoding="utf-8").read()
    assert 'Name: "oda"' in iss and "{src}\\{#OdaMsi}" in iss and "msiexec" in iss
    assert "Source: \"{#OdaSetup}\"" not in iss                        # 설치 파일 안에는 넣지 않는다 (ODA 재배포 제한)
    assert not os.path.exists(os.path.join(os.path.dirname(__file__), "..", "vendor", "ODAFileConverter-Setup.msi"))
