"""[받아서 설치] 단추 — 진행 창을 띄우고 뒤 스레드에서 toolinstall 을 돌린 뒤 설정 (위치) 에 적는다."""
from __future__ import annotations

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QFileDialog, QMessageBox, QProgressDialog

from . import toolinstall as ti

LABELS = {"fieldcraft": "FieldCraft (강도 해석)", "serp3d": "Serpentine3D (Rhino · SketchUp)", "blender": "Blender"}
SETTING_KEYS = {"fieldcraft": "fieldcraft_cli", "serp3d": "serp3d_exe", "blender": "blender_exe"}


class _InstallThread(QThread):
    progress = Signal(int, int)
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, key, parent=None):
        super().__init__(parent)
        self.key = key
        self.stop = False

    def run(self):
        def prog(got, total):
            self.progress.emit(int(got), int(total))
            return not self.stop
        try:
            self.done.emit(ti.INSTALLERS[self.key](prog))
        except InterruptedError:
            self.failed.emit("")
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


def _remember(key: str, path: str, settings):
    if settings is not None:
        settings.setValue(SETTING_KEYS[key], path)
    if key == "fieldcraft":
        from . import fieldcraftbridge
        fieldcraftbridge.USER_CLI = path
    elif key == "serp3d":
        from . import serpbridge
        serpbridge.USER_SERP = path
    else:
        from . import blenderbridge
        blenderbridge.USER_BLENDER = path


def install(parent, key: str, settings=None) -> str:
    """받아서 설치하고 경로를 돌려준다 (실패 · 그만두면 ""). 창이 멈추지 않게 진행 창 + 스레드."""
    name = LABELS[key]
    if key == "blender" and not ti.winget_available():
        if QMessageBox.question(parent, name, "이 PC 에 winget 이 없어 자동 설치가 안 됩니다.\n\nBlender 내려받기 페이지를 열까요? "
                                "받아 설치한 뒤 [Blender 위치 설정] 에서 blender.exe 를 고르면 됩니다.") == QMessageBox.Yes:
            QDesktopServices.openUrl(QUrl(ti.BLENDER_PAGE))
        return ""
    if QMessageBox.question(parent, name, f"{name} 을(를) 공식 배포처에서 받아 설치합니다 ({ti.SIZES.get(key, '')}).\n"
                            "인터넷이 되어야 하고 몇 분 걸립니다. 계속할까요?") != QMessageBox.Yes:
        return ""
    dlg = QProgressDialog(f"{name} 받는 중…", "그만", 0, 100, parent)
    dlg.setWindowTitle("받아서 설치")
    dlg.setWindowModality(Qt.WindowModal)
    dlg.setMinimumDuration(0)
    dlg.setAutoClose(False)
    dlg.setAutoReset(False)
    th = _InstallThread(key, parent)
    result = {"path": "", "err": None}

    def on_progress(got, total):
        if total:
            dlg.setMaximum(100)
            dlg.setValue(min(100, int(got * 100 / total)))
            dlg.setLabelText(f"{name} 받는 중… {got / 1e6:,.0f} / {total / 1e6:,.0f} MB")
        else:
            dlg.setMaximum(0)
            dlg.setLabelText(f"{name} 설치 중… (winget / 압축 풀기)")

    def on_done(path):
        result["path"] = path
        dlg.close()

    def on_failed(msg):
        result["err"] = msg
        dlg.close()

    th.progress.connect(on_progress)
    th.done.connect(on_done)
    th.failed.connect(on_failed)
    dlg.canceled.connect(lambda: setattr(th, "stop", True))
    th.start()
    dlg.exec()
    th.wait(5000) if th.isRunning() and th.stop else th.wait()
    if result["path"]:
        _remember(key, result["path"], settings)
        QMessageBox.information(parent, name, f"설치했습니다.\n{result['path']}")
        return result["path"]
    if result["err"]:
        QMessageBox.warning(parent, name, result["err"])
    return ""


def install_oda(parent, settings=None) -> str:
    """회사 폴더의 ODA File Converter MSI 를 골라 설치 (재배포 제한 때문에 프로그램이 받아 주지 않는다)."""
    start = settings.value("oda_msi_dir", "") if settings is not None else ""
    path, _ = QFileDialog.getOpenFileName(parent, "ODA File Converter 설치 파일 (회사 공유 폴더의 ODAFileConverter….msi)",
                                          start or "", "MSI 설치 파일 (*.msi);;모든 파일 (*)")
    if not path:
        return ""
    if settings is not None:
        import os
        settings.setValue("oda_msi_dir", os.path.dirname(path))
    try:
        exe = ti.install_oda_from(path)
    except ti.InstallError as e:
        QMessageBox.warning(parent, "ODA File Converter", str(e))
        return ""
    if settings is not None:
        settings.setValue("dwg_converter", exe)
    from . import dxf2d
    dxf2d.USER_CONVERTER = exe
    QMessageBox.information(parent, "ODA File Converter", f"설치했습니다.\n{exe}")
    return exe
