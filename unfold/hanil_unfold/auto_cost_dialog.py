"""[원가 계산하기] 창: 부품 하나 → 레이저 + 절곡기 / 프레스 금형 자동 판정과 그 원가. 자세한 금형비 · 재질별 레이저 표로 이어진다."""
from __future__ import annotations

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSpinBox,
                               QTextBrowser, QVBoxLayout)

from . import autocost as ac_
from . import laserprice as lp
from . import quote as qt_


def _won(x):
    return f"{x:,.0f}"


class AutoCostDialog(QDialog):
    def __init__(self, result, settings, name="부품", parent=None, history=None, source_path=""):
        super().__init__(parent)
        self.setWindowTitle(f"원가 계산 — {name}")
        self.resize(1000, 720)
        self.result, self.settings, self.name = result, settings, name
        self.history, self.source_path = history, source_path
        self.st = QSettings("Hanil", "SheetUnfold")
        self.laser_rates = lp.load(self.st.value("laser_rates", ""))
        self.quote_rates = qt_.load_rates(self.st.value("quote_rates", ""))
        self.ac = None
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("연간 수량"))
        self.annual = QSpinBox()
        self.annual.setRange(1, 100_000_000)
        self.annual.setSingleStep(1_000)
        self.annual.setGroupSeparatorShown(True)
        self.annual.setValue(int(self.st.value("die_cost_annual", 100_000)))
        self.annual.setSuffix(" 개/년")
        self.annual.setToolTip("판정 기준: 5,000 개 미만은 레이저 + 절곡기, 그 위는 크기 · 절곡 수 · 수량으로 금형 형식 (성형품은 늘 프레스)")
        self.annual.valueChanged.connect(self.recalc)
        top.addWidget(self.annual)
        top.addSpacing(12)
        top.addWidget(QLabel("로트"))
        self.lot = QSpinBox()
        self.lot.setRange(1, 1_000_000)
        self.lot.setGroupSeparatorShown(True)
        self.lot.setValue(int(self.laser_rates.get("lot", 100)))
        self.lot.setSuffix(" 개")
        self.lot.setToolTip("한 번에 만드는 수량 (준비 시간을 나눔)")
        self.lot.valueChanged.connect(self.recalc)
        top.addWidget(self.lot)
        top.addStretch(1)
        self.verdict = QLabel()
        self.verdict.setTextFormat(Qt.RichText)
        self.verdict.setStyleSheet("font-size:15px; font-weight:bold; padding:4px 10px; border-radius:6px")
        top.addWidget(self.verdict)
        lay.addLayout(top)
        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(False)
        lay.addWidget(self.text, 1)
        bb = QHBoxLayout()
        bb.addWidget(QLabel("<span style='color:#888'>단가 기준: 레이저 · 절곡은 [레이저·절곡·용접 견적] 창, 프레스 · 금형은 [견적] 창의 설정</span>"))
        bb.addStretch(1)
        self.die_btn = QPushButton("금형비 자세히…")
        self.die_btn.clicked.connect(self.show_die)
        bb.addWidget(self.die_btn)
        lb = QPushButton("재질별 레이저 표…")
        lb.clicked.connect(self.show_laser)
        bb.addWidget(lb)
        xl = QPushButton("엑셀 저장…")
        xl.clicked.connect(self.save)
        bb.addWidget(xl)
        cl = QPushButton("닫기")
        cl.clicked.connect(self.accept)
        bb.addWidget(cl)
        lay.addLayout(bb)
        self.recalc()

    # ---- 계산

    def recalc(self, *_):
        self.st.setValue("die_cost_annual", int(self.annual.value()))
        try:
            self.ac = ac_.estimate(self.result, self.settings, self.name, int(self.annual.value()), int(self.lot.value()),
                                   self.laser_rates, self.quote_rates)
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            self.verdict.setText("계산 실패")
            self.text.setHtml(f"<pre>{e}</pre>")
            return
        ac = self.ac
        press = ac.kind == ac_.PRESS
        self.verdict.setStyleSheet(
            "font-size:15px; font-weight:bold; padding:4px 10px; border-radius:6px; color:white; background:"
            + ("#b4511f" if press else "#1f6fb4"))
        self.verdict.setText(f"판정: {ac.kind} — 개당 {_won(ac.unit)} 원" + (f" + 금형비 {_won(ac.die_cost)} 원" if press else ""))
        self.die_btn.setEnabled(ac.press is not None)
        self.text.setHtml(self._html(ac))

    def _html(self, ac):
        L = ac.laser
        h = [f"<h3 style='margin:4px 0'>{ac.name} — {self.settings.mat.code} t{self.result.thickness:g}</h3>",
             f"<p><b>판정 공법: {ac.kind}</b> &nbsp; <span style='color:#666'>{ac.method} — {ac.why}</span></p><ul>"]
        h += [f"<li>{r}</li>" for r in ac.reasons()]
        h.append("</ul>")
        laser_tab = ("<table cellpadding='4' style='border-collapse:collapse'>"
                     f"<tr><td>레이저 절단</td><td align=right><b>{_won(L.laser_won)}</b> 원</td>"
                     f"<td style='color:#666'>{L.cut_m:.2f} m · 피어싱 {L.pierce} 곳 · {L.laser_sec:.0f} 초</td></tr>"
                     f"<tr><td>절곡기</td><td align=right><b>{_won(L.bend_won)}</b> 원</td><td style='color:#666'>{L.bends} 회 · {L.bend_m:.2f} m</td></tr>"
                     f"<tr><td>재료</td><td align=right><b>{_won(L.material_won)}</b> 원</td>"
                     f"<td style='color:#666'>블랭크 {L.weight_kg:.3f} kg (사각 원판 {L.rect_kg:.3f} kg)</td></tr>"
                     f"<tr><td><b>개당</b></td><td align=right><b style='font-size:14px'>{_won(L.unit)}</b> 원</td>"
                     f"<td style='color:#666'>관리비 · 이윤 포함, 로트 {ac.lot:,} 개</td></tr></table>")
        press_tab = ""
        if ac.press is not None:
            p = ac.press
            rows = "".join(f"<tr><td>{o.op}</td><td>{o.machine}</td><td align=right>{o.tonf:.1f}</td>"
                           f"<td align=right>{o.seconds:.1f}</td><td align=right>{_won(o.cost)}</td></tr>" for o in p.opc)
            die_lines = ""
            if p.die is not None:
                die_lines = "".join(f"<tr><td colspan=2 style='color:#666'>{k}</td><td colspan=2 style='color:#888'>{f_}</td>"
                                    f"<td align=right>{_won(v)}</td></tr>" for k, f_, v in p.die.lines[:12])
            press_tab = (f"<p style='margin-bottom:2px'><b>{p.method}</b> — 공정 {p.n_ops} · 가장 큰 힘 {p.need_tonf:.1f} tf"
                         f" (연 {ac.press_annual:,} 개 기준)</p>"
                         "<table cellpadding='4' style='border-collapse:collapse'>"
                         "<tr style='background:#eee'><th>공정</th><th>기계</th><th>tf</th><th>초/개</th><th>원/개</th></tr>"
                         f"{rows}<tr><td colspan=4>재료 (원자재 {p.gross_kg:.3f} kg − 고철)</td><td align=right>{_won(p.material)}</td></tr>"
                         f"<tr><td colspan=4><b>개당 (관리비 · 이윤 포함, 금형비 제외)</b></td>"
                         f"<td align=right><b style='font-size:14px'>{_won(ac.press_unit)}</b></td></tr>"
                         f"<tr style='background:#eee'><th colspan=4 align=left>금형비</th><th>원</th></tr>{die_lines}"
                         f"<tr><td colspan=4><b>금형비 합계</b></td><td align=right><b>{_won(ac.die_cost)}</b></td></tr>"
                         f"<tr><td colspan=4>개당 금형비 분담 (÷ 연 {ac.press_annual:,} 개)</td><td align=right>{_won(ac.die_per_piece)}</td></tr>"
                         f"<tr><td colspan=4><b>개당 (금형비 포함)</b></td><td align=right><b>{_won(ac.press_unit_with_die)}</b></td></tr></table>")
        if ac.kind == ac_.PRESS:
            h.append("<h4 style='margin:10px 0 2px'>프레스 원가</h4>" + press_tab)
            h.append("<h4 style='margin:14px 0 2px; color:#666'>참고 — 레이저 + 절곡기로 만들면</h4>" + laser_tab)
        else:
            h.append("<h4 style='margin:10px 0 2px'>레이저 + 절곡기 원가</h4>" + laser_tab)
            if press_tab:
                h.append("<h4 style='margin:14px 0 2px; color:#666'>참고 — 프레스 금형을 만들면</h4>" + press_tab)
        return "".join(h)

    # ---- 단추

    def show_die(self):
        from .die_cost_dialog import DieCostDialog
        DieCostDialog(self.result, self.settings, self.name, self, history=self.history, source_path=self.source_path).exec()
        self.quote_rates = qt_.load_rates(self.st.value("quote_rates", ""))
        self.recalc()

    def show_laser(self):
        from .laser_dialog import LaserPartDialog
        LaserPartDialog(self.result, self.name, self.settings.mat.code, self).exec()
        self.laser_rates = lp.load(self.st.value("laser_rates", ""))
        self.recalc()

    def save(self):
        if self.ac is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "원가 엑셀", f"{self.name}_원가.xlsx", "엑셀 (*.xlsx)")
        if not path:
            return
        try:
            ac_.save_xlsx(self.ac, path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "엑셀 저장", str(e))
