"""강도 해석 창 — 지금 부품을 FieldCraft (오픈소스 유한요소) 로 정적 해석.

하중 · 구속 면을 고르고 [해석] 을 누르면 뒤 스레드에서 STEP → 메시 → 풀기 → 그림을 받아,
응력 · 변위 · 안전율 그림과 수치 표 (최대 응력 · 처짐 · 반력 평형 · 메시 품질) 를 보여 준다.
"""
from __future__ import annotations

import math
import os
import tempfile

import time

from PySide6.QtCore import Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
                               QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QTabWidget,
                               QTextEdit, QVBoxLayout, QWidget)

from . import bendcalc as bc
from . import fieldcraftbridge as fb
from .die_dialog import _table
from .setup_guide import CONTACT_EMAIL

VERDICT_COLOR = {"안전": QColor(60, 160, 80), "주의": QColor(220, 150, 0), "위험": QColor(220, 50, 50),
                 "항복 초과": QColor(160, 0, 0)}
DIRECTIONS = [("아래로 (−Z)", (0, 0, -1)), ("위로 (+Z)", (0, 0, 1)), ("+X", (1, 0, 0)), ("−X", (-1, 0, 0)),
              ("+Y", (0, 1, 0)), ("−Y", (0, -1, 0)), ("하중 면 안쪽으로 (법선 반대)", None)]
GRAVITY = 9.80665


class _Worker(QThread):
    progress = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(self.progress.emit))
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class FeaDialog(QDialog):
    def __init__(self, solid, settings: bc.BendSettings, name: str, thickness: float, parent=None, cli: str = "",
                 source_path: str = ""):
        super().__init__(parent)
        self.solid, self.bend, self.part_name, self.thickness = solid, settings, name, thickness or 1.0
        self.cli = fb.find_cli(cli)                       # 설정 경로가 사라졌으면 다시 찾고, 없으면 설치 안내
        self.step = ""
        self.body = ""
        self.faces: list[fb.FaceInfo] = []
        self.bbox = None
        self.res: fb.FeaResult | None = None
        self.worker = None
        self._t0 = 0.0
        self._msg = ""
        self._tick = QTimer(self)                      # 오래 걸리는 동안 지난 시간을 보여 멈춘 게 아님을 알게
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._show_elapsed)
        self.setWindowTitle(f"강도 해석 — {name or '부품'}  (FieldCraft 유한요소)")
        self.resize(1180, 760)
        self._build()
        if not self.cli:
            self._no_fieldcraft()
        else:
            self._inspect()

    # ---- 화면

    def _build(self):
        root = QHBoxLayout(self)
        left = QVBoxLayout()
        root.addLayout(left, 0)
        form = QFormLayout()
        self.mat = QComboBox()
        for m in bc.MATERIALS:
            self.mat.addItem(f"{m.code} — {m.name}", m.code)
        i = self.mat.findData(self.bend.material)
        self.mat.setCurrentIndex(max(i, 0))
        self.mat.currentIndexChanged.connect(self._mat_changed)
        form.addRow("재질", self.mat)
        self.e_lab = QLabel()
        form.addRow("E · ν · 항복", self.e_lab)
        self._mat_changed()
        self.force = QDoubleSpinBox()
        self.force.setRange(0.1, 1e7)
        self.force.setDecimals(1)
        self.force.setSuffix(" N")
        self.force.setValue(500.0)
        self.force.setToolTip("하중 면 전체에 나눠 거는 합력. 1 kgf = 9.81 N (50 kg 짐 ≈ 490 N)")
        self.kg = QLabel()
        self.force.valueChanged.connect(lambda v: self.kg.setText(f"≈ {v / GRAVITY:,.1f} kgf"))
        self.force.valueChanged.emit(self.force.value())
        row = QHBoxLayout()
        row.addWidget(self.force)
        row.addWidget(self.kg)
        form.addRow("하중 (합력)", row)
        self.direction = QComboBox()
        for label, _ in DIRECTIONS:
            self.direction.addItem(label)
        form.addRow("방향", self.direction)
        self.size = QDoubleSpinBox()
        self.size.setRange(0.3, 50.0)
        self.size.setDecimals(1)
        self.size.setSuffix(" mm")
        self.size.setToolTip("사면체 요소 크기 — 작을수록 정확하지만 오래 걸린다 (두께의 1 ~ 2 배 권장)")
        form.addRow("메시 크기", self.size)
        self.order = QComboBox()
        self.order.addItems(["2 차 (tet10, 권장 — 굽힘에 정확)", "1 차 (tet4, 빠른 어림)"])
        form.addRow("요소", self.order)
        left.addLayout(form)

        self.load_box = QGroupBox("하중 면 (힘을 받는 면 — 여러 개 가능)")
        lb = QVBoxLayout(self.load_box)
        self.load_list = QListWidget()
        self.load_list.setSelectionMode(QListWidget.MultiSelection)
        lb.addWidget(self.load_list)
        left.addWidget(self.load_box, 1)
        self.clamp_box = QGroupBox("구속 면 (고정 — 볼트 구멍 · 바닥 · 용접 면)")
        cb = QVBoxLayout(self.clamp_box)
        self.clamp_list = QListWidget()
        self.clamp_list.setSelectionMode(QListWidget.MultiSelection)
        cb.addWidget(self.clamp_list)
        left.addWidget(self.clamp_box, 1)
        tip = QLabel("면 이름은 FieldCraft 번호. 구멍 · 절곡 R 은 따로 표시, 넓은 면은 넓이가 같이 나온다. 자동 고름: 구멍이 있으면 구멍 고정, "
                     "없으면 가장 낮은 수평 면 (바닥) 고정 · 가장 높은 수평 면에 하중.")
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#666")
        left.addWidget(tip)
        btns = QHBoxLayout()
        self.run_btn = QPushButton("해석 실행")
        self.run_btn.setDefault(True)
        self.run_btn.clicked.connect(self._run)
        btns.addWidget(self.run_btn)
        self.auto_btn = QPushButton("면 자동 고름")
        self.auto_btn.clicked.connect(self._auto_pick)
        btns.addWidget(self.auto_btn)
        self.save_btn = QPushButton("그림 · 보고서 저장")
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self._save)
        btns.addWidget(self.save_btn)
        left.addLayout(btns)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        left.addWidget(self.status)

        right = QVBoxLayout()
        root.addLayout(right, 1)
        self.verdict = QLabel("하중 · 구속 면을 고르고 [해석 실행]")
        f = QFont()
        f.setPointSize(13)
        f.setBold(True)
        self.verdict.setFont(f)
        self.verdict.setWordWrap(True)
        right.addWidget(self.verdict)
        self.tabs = QTabWidget()
        right.addWidget(self.tabs, 1)
        self.num_tab = QWidget()
        QVBoxLayout(self.num_tab)
        self.tabs.addTab(self.num_tab, "수치")
        self.note = QTextEdit()
        self.note.setReadOnly(True)
        self.note.setMaximumHeight(110)
        right.addWidget(self.note)
        self.note.setHtml(self._about())

    def _about(self):
        return ("<b>어떻게 푸는가</b> — 부품을 STEP 으로 넘겨 FieldCraft 가 2 차 사면체 요소로 나누고 선형 탄성 정적 해석 "
                "(mm · N · MPa) 을 푼다. 구속 면은 완전 고정, 하중은 하중 면에 고르게 나눈 합력. "
                "판단: 안전율 = 재질 항복 강도 ÷ 최대 von Mises 응력 (2 이상 안전 · 1.2 ~ 2 주의 · 1 미만 항복). "
                "반력 합 = 하중 합이면 평형이 맞은 것. 응력 집중부 (구멍 가장자리 · 급한 모서리) 는 메시를 줄여 다시 확인. "
                f"<a href='https://github.com/tangency-labs/fieldcraft'>FieldCraft</a> 오픈소스 (MIT/Apache-2.0)"
                + (f" {self.res.version}" if self.res and self.res.version else ""))

    def _mat_changed(self):
        code = self.mat.currentData()
        e, nu, dens, ys = fb.elastic(code)
        self.e_lab.setText(f"E {e / 1000:,.0f} GPa · ν {nu:.2f} · 항복 {ys:,.0f} MPa")

    def _no_fieldcraft(self):
        self.run_btn.setEnabled(False)
        self.auto_btn.setEnabled(False)
        self.verdict.setText("FieldCraft 가 없습니다")
        self.verdict.setStyleSheet("color:#c03030")
        box = QVBoxLayout()
        w = QWidget()
        w.setLayout(box)
        lab = QLabel("강도 해석은 무료 오픈소스 해석 프로그램 <b>FieldCraft</b> 를 이 PC 에 깔아야 됩니다 (AI 아님 · 쓸 때 인터넷 불필요).<br>"
                     "아래 <b>[지금 받아서 설치]</b> 를 누르면 공식 배포처에서 받아 내 계정 폴더에 풀어 바로 씁니다. 직접 하려면:<br><br>"
                     "1. <a href='https://github.com/tangency-labs/fieldcraft/releases/latest'>github.com/tangency-labs/fieldcraft/releases</a> "
                     "에서 <b>fieldcraft-&lt;버전&gt;-windows-x64.zip</b> 을 받는다 (0.11 이상)<br>"
                     "2. 아무 폴더에 푼다 (예: C:\\Program Files\\FieldCraft)<br>"
                     "3. 아래 [FieldCraft 위치] 에서 <b>fieldcraft-cli.exe</b> 를 고른다<br><br>"
                     "자세한 것은 [설정·도움말 → 설치 · 설정 안내]. 안 되면 메일로 물어보세요: "
                     f"<a href='mailto:{CONTACT_EMAIL}'>{CONTACT_EMAIL}</a>")
        lab.setOpenExternalLinks(True)
        lab.setWordWrap(True)
        box.addWidget(lab)
        row = QHBoxLayout()
        get = QPushButton("FieldCraft 지금 받아서 설치 (약 330 MB)")
        get.setDefault(True)
        get.clicked.connect(self._install_cli)
        row.addWidget(get)
        b = QPushButton("이미 있으면 위치 고르기…")
        b.clicked.connect(self._pick_cli)
        row.addWidget(b)
        row.addStretch(1)
        box.addLayout(row)
        box.addStretch(1)
        self.tabs.insertTab(0, w, "설치 안내")
        self.tabs.setCurrentIndex(0)

    def _install_cli(self):
        from . import toolinstall_ui
        p = self.parent()
        path = toolinstall_ui.install(self, "fieldcraft", p.settings if p is not None and hasattr(p, "settings") else None)
        if path:
            self._cli_ready(path)

    def _cli_ready(self, found):
        self.cli = found
        fb.USER_CLI = found
        self.tabs.removeTab(0)
        self.run_btn.setEnabled(True)
        self.auto_btn.setEnabled(True)
        self.verdict.setStyleSheet("")
        self.verdict.setText("하중 · 구속 면을 고르고 [해석 실행]")
        self._inspect()

    def _pick_cli(self):
        path, _ = QFileDialog.getOpenFileName(self, "fieldcraft-cli 실행 파일", "",
                                              "FieldCraft (fieldcraft-cli*);;모든 파일 (*)")
        if not path:
            return
        found = fb.find_cli(path)
        if not found:
            QMessageBox.warning(self, "FieldCraft", "fieldcraft-cli 를 찾지 못했습니다.")
            return
        p = self.parent()
        if p is not None and hasattr(p, "settings"):
            p.settings.setValue("fieldcraft_cli", found)
        self._cli_ready(found)

    # ---- 면 읽기

    def _inspect(self):
        self.status.setText("부품을 STEP 으로 넘겨 면을 읽는 중…")
        self.run_btn.setEnabled(False)
        fd, self.step = tempfile.mkstemp(suffix=".step", prefix="fea_")
        os.close(fd)
        solid, cli, step, shape = self.solid, self.cli, self.step, self.solid

        def job(say):
            say("STEP 저장…")
            fb.write_step(solid, step)
            say("FieldCraft 로 면 읽는 중…")
            return fb.inspect(step, cli, shape, progress=say)

        self._start(job, self._inspected)

    def _start(self, job, on_done):
        self._t0 = time.time()
        self._msg = ""
        self.worker = _Worker(job, self)
        self.worker.progress.connect(self._progress)
        self.worker.done.connect(lambda r: (self._tick.stop(), on_done(r)))
        self.worker.failed.connect(lambda m: (self._tick.stop(), self._failed(m)))
        self.worker.start()
        self._tick.start()

    def _progress(self, msg):
        self._msg = msg
        self._show_elapsed()

    def _show_elapsed(self):
        if self._msg:
            self.status.setText(f"{self._msg}  ({time.time() - self._t0:.0f} s)")

    def _inspected(self, r):
        self.body, self.faces, self.bbox = r
        self.size.setValue(fb.default_size(self.bbox, self.thickness))
        for lst in (self.load_list, self.clamp_list):
            lst.clear()
            for f in self.faces:
                it = QListWidgetItem(f.label)
                it.setData(Qt.UserRole, f.name)
                lst.addItem(it)
        self._auto_pick()
        self.run_btn.setEnabled(True)
        self.status.setText(f"면 {len(self.faces)} 개 (구멍 {sum(1 for f in self.faces if f.hole)} 개). 메시 크기 어림 "
                            f"{self.size.value():g} mm")

    def _auto_pick(self):
        clamp, load = fb.suggest(self.faces, self.bbox)
        names_c = {f.name for f in clamp}
        names_l = {f.name for f in load}
        for lst, names in ((self.load_list, names_l), (self.clamp_list, names_c)):
            for i in range(lst.count()):
                it = lst.item(i)
                it.setSelected(it.data(Qt.UserRole) in names)

    def _picked(self, lst):
        return [it.data(Qt.UserRole) for it in lst.selectedItems()]

    # ---- 해석

    def _run(self):
        clamp, load = self._picked(self.clamp_list), self._picked(self.load_list)
        if not clamp or not load:
            QMessageBox.information(self, "강도 해석", "하중 면과 구속 면을 하나씩 이상 고르세요.")
            return
        if set(clamp) & set(load):
            QMessageBox.information(self, "강도 해석", "구속 면과 하중 면이 겹칩니다.")
            return
        mag = self.force.value()
        d = DIRECTIONS[self.direction.currentIndex()][1]
        if d is None:                                   # 하중 면 법선 반대 (면을 누르는 방향)
            byname = {f.name: f for f in self.faces}
            n = [0.0, 0.0, 0.0]
            for nm in load:
                fi = byname.get(nm)
                if fi:
                    n = [a + b for a, b in zip(n, fi.normal)]
            L = math.sqrt(sum(a * a for a in n))
            d = tuple(-a / L for a in n) if L > 1e-9 else (0, 0, -1)
        force = tuple(mag * a for a in d)
        kw = dict(material=self.mat.currentData(), force=force, clamp=clamp, load=load, size=self.size.value(),
                  order="quadratic" if self.order.currentIndex() == 0 else "linear", cli=self.cli)
        step, body = self.step, self.body
        self.run_btn.setEnabled(False)
        self.verdict.setStyleSheet("")
        self.verdict.setText("해석 중… (메시 수십 초 · 풀기 수십 초)")
        self._start(lambda say: fb.analyze(step, body, progress=say, **kw), self._show)

    def _failed(self, msg):
        self.run_btn.setEnabled(bool(self.faces))
        self.status.setText("")
        self.verdict.setStyleSheet("color:#c03030")
        self.verdict.setText("해석 실패" if self.faces else "FieldCraft 와 통신 실패")
        box = QMessageBox(QMessageBox.Warning, "강도 해석", msg + f"\n\n기록 파일: {fb.log_path()}\n"
                          f"안 풀리면 이 파일을 메일로 보내 주세요: {CONTACT_EMAIL}", parent=self)
        if not self.faces:
            again = box.addButton("다시 시도", QMessageBox.AcceptRole)
            box.addButton("기록 파일 열기", QMessageBox.ActionRole).clicked.connect(
                lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(fb.log_path())))
            box.addButton(QMessageBox.Close)
            box.exec()
            if box.clickedButton() is again:
                self._inspect()
        else:
            box.exec()

    def _show(self, res: fb.FeaResult):
        self.res = res
        self.run_btn.setEnabled(True)
        self.save_btn.setEnabled(True)
        word, why = res.verdict()
        self.verdict.setText(f"{word} — 안전율 {res.safety:.2f}  ·  {why}")
        self.verdict.setStyleSheet(f"color:{VERDICT_COLOR.get(word, QColor(0, 0, 0)).name()}")
        while self.tabs.count():
            self.tabs.removeTab(0)
        for name, png in res.images.items():
            pm = QPixmap()
            pm.loadFromData(png, "PNG")
            lab = QLabel()
            lab.setPixmap(pm)
            lab.setAlignment(Qt.AlignCenter)
            sa = QScrollArea()
            sa.setWidget(lab)
            sa.setWidgetResizable(True)
            self.tabs.addTab(sa, name)
        self.tabs.addTab(self._numbers(res), "수치")
        self.tabs.setCurrentIndex(0)
        t = sum(res.times.values())
        self.status.setText(f"끝 — 절점 {res.nodes:,} · 요소 {res.elements:,} · 메시 {res.times.get('mesh', 0):.0f} s · "
                            f"풀기 {res.times.get('solve', 0):.0f} s (모두 {t:.0f} s)"
                            + (" · 경고: " + " / ".join(res.warnings[:3]) if res.warnings else ""))
        self.note.setHtml(self._about())

    def _numbers(self, res: fb.FeaResult):
        def pt(p):
            return f"({p[0]:.1f}, {p[1]:.1f}, {p[2]:.1f})" if p else "—"
        fmag = math.sqrt(sum(a * a for a in res.force))
        word, _ = res.verdict()
        rows = [
            ["최대 von Mises 응력", f"{res.max_vm:,.1f} MPa", f"절점 {res.vm_node} {pt(res.vm_point)}"],
            ["재질 항복 강도", f"{res.yield_mpa:,.0f} MPa", f"{res.material} · E {res.e_mpa / 1000:,.0f} GPa"],
            ["안전율 (항복 ÷ 최대 응력)", f"{res.safety:.2f}", word],
            ["최대 변위 (처짐)", f"{res.max_u:.3f} mm", f"절점 {res.u_node} {pt(res.u_point)}"],
            ["하중 (합력)", f"{fmag:,.1f} N  (≈ {fmag / GRAVITY:,.1f} kgf)", f"벡터 {pt(res.force)} · 면 {len(res.load)} 개"],
            ["반력 합 (구속 면)", pt(res.reaction) + " N", f"평형 오차 {res.balance_err * 100:.3f} % · 면 {len(res.clamp)} 개"],
            ["반력 모멘트", pt(res.moment) + " N·mm" if res.moment else "—", "원점 기준"],
            ["메시", f"{res.elements:,} 요소 · {res.nodes:,} 절점", f"{res.size:g} mm · {'2 차 tet10' if res.order == 'quadratic' else '1 차 tet4'}"
             + (f" · 최소 야코비 {res.min_jacobian:.2f}" if res.min_jacobian else "")],
            ["시간", " · ".join(f"{k} {v:.0f} s" for k, v in res.times.items()), ""],
        ]
        colors = [None, None, VERDICT_COLOR.get(word), None, None, None, None, None, None]
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(_table(["항목", "값", "비고"], rows, colors))
        if res.warnings:
            lab = QLabel("경고: " + " / ".join(res.warnings))
            lab.setWordWrap(True)
            lab.setStyleSheet("color:#a06000")
            lay.addWidget(lab)
        return w

    # ---- 저장

    def _save(self):
        if not self.res:
            return
        d = QFileDialog.getExistingDirectory(self, "그림 · 보고서를 저장할 폴더")
        if not d:
            return
        base = (self.part_name or "부품").replace("/", "_")
        for i, (name, png) in enumerate(self.res.images.items(), 1):
            safe = "".join(c if c.isalnum() else "_" for c in name).strip("_")
            with open(os.path.join(d, f"{base}_강도해석_{i}_{safe}.png"), "wb") as f:
                f.write(png)
        with open(os.path.join(d, f"{base}_강도해석.txt"), "w", encoding="utf-8") as f:
            f.write(report_text(self.res, self.part_name))
        QDesktopServices.openUrl(QUrl.fromLocalFile(d))

    def closeEvent(self, e):
        if self.worker and self.worker.isRunning():
            self.worker.wait(2000)
        if self.step and os.path.exists(self.step):
            try:
                os.remove(self.step)
            except OSError:
                pass
        super().closeEvent(e)


def report_text(res: fb.FeaResult, name: str = "") -> str:
    word, why = res.verdict()
    fmag = math.sqrt(sum(a * a for a in res.force))
    lines = [f"강도 해석 — {name}", f"판정: {word} (안전율 {res.safety:.2f}) — {why}", "",
             f"재질 {res.material}: E {res.e_mpa:,.0f} MPa, 항복 {res.yield_mpa:,.0f} MPa",
             f"하중 {fmag:,.1f} N {tuple(round(x, 1) for x in res.force)} → 면 {', '.join(res.load)}",
             f"구속 (고정) 면 {', '.join(res.clamp)}",
             f"최대 von Mises {res.max_vm:,.2f} MPa (절점 {res.vm_node} {res.vm_point})",
             f"최대 변위 {res.max_u:.4f} mm (절점 {res.u_node} {res.u_point})",
             f"반력 합 {tuple(round(x, 1) for x in res.reaction)} N, 평형 오차 {res.balance_err * 100:.4f} %",
             f"메시 {res.elements:,} 요소 / {res.nodes:,} 절점, 크기 {res.size:g} mm, {res.order}",
             "", "풀이: FieldCraft (https://github.com/tangency-labs/fieldcraft) 선형 탄성 정적 해석, mm-t-s-N-MPa"]
    if res.warnings:
        lines += ["", "경고: " + " / ".join(res.warnings)]
    return "\n".join(lines) + "\n"
