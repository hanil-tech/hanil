"""강도 해석 창 — 지금 부품을 FieldCraft (오픈소스 유한요소) 로 정적 해석.

하중 · 구속 면을 고르고 [해석] 을 누르면 뒤 스레드에서 STEP → 메시 → 풀기 → 그림을 받아,
응력 · 변위 · 안전율 그림과 수치 표 (최대 응력 · 처짐 · 반력 평형 · 메시 품질) 를 보여 준다.
"""
from __future__ import annotations

import math
import os
import tempfile

import time

from PySide6.QtCore import QBuffer, QByteArray, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QMovie, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLineEdit,
                               QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QTabWidget,
                               QTextEdit, QVBoxLayout, QWidget)

from . import bendcalc as bc
from . import fea_report as fr
from . import fieldcraftbridge as fb
from .die_dialog import _table
from .setup_guide import CONTACT_EMAIL

VERDICT_COLOR_EXTRA = {"붕괴": "#c03030", "파단 위험": "#c03030", "영구 변형": "#d06000", "국부 소성": "#a08000", "탄성 범위": "#208040",
                       "탄성 (튕김)": "#208040", "구속 부족": "#c03030", "공진 위험": "#c03030", "공진": "#c03030", "공진 피함": "#208040",
                       "증폭": "#a08000", "잔잔함": "#208040", "좌굴": "#c03030", "모름": "#777777", "항복 언저리": "#a08000"}
VERDICT_COLOR = {"안전": QColor(60, 160, 80), "주의": QColor(220, 150, 0), "위험": QColor(220, 50, 50),
                 "항복 초과": QColor(160, 0, 0)}
VERDICT_COLOR.update({k: QColor(v) for k, v in VERDICT_COLOR_EXTRA.items()})
DIRECTIONS = [("아래로 (−Z)", (0, 0, -1)), ("위로 (+Z)", (0, 0, 1)), ("+X", (1, 0, 0)), ("−X", (-1, 0, 0)),
              ("+Y", (0, 1, 0)), ("−Y", (0, -1, 0)), ("하중 면 안쪽으로 (법선 반대)", None)]
GRAVITY = 9.80665


class _Worker(QThread):
    progress = Signal(str)
    partial = Signal(object)                # 수치가 나오자마자 (그림은 뒤에 하나씩)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(self.progress.emit, self.partial.emit))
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
        self.form = form
        self.kind = QComboBox()
        for key, name, desc, *_ in fb.ANALYSES:
            self.kind.addItem(f"{name} — {desc}", key)
        self.kind.setToolTip("FieldCraft 0.11.0 이 푸는 해석 가운데 판금 부품에 뜻이 있는 10 가지")
        self.kind.currentIndexChanged.connect(self._kind_changed)
        form.addRow("해석 종류", self.kind)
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
        self.force_row = row
        self.direction = QComboBox()
        for label, _ in DIRECTIONS:
            self.direction.addItem(label)
        form.addRow("방향", self.direction)
        self.size = QDoubleSpinBox()
        self.size.setRange(0.3, 100.0)
        self.size.setDecimals(1)
        self.size.setSuffix(" mm")
        self.size.setToolTip("사면체 요소 크기 — 작을수록 정확하지만 오래 걸린다 (두께의 1 ~ 2 배 권장)")
        form.addRow("메시 크기", self.size)
        self.element = QComboBox()
        self.element.addItem("자동 — 작은 부품은 솔리드, 얇고 큰 판금은 쉘", "auto")
        self.element.addItem("솔리드 — 사면체 (두께를 요소로 나눔, 가장 정확, 작은 부품)", "solid")
        self.element.addItem("쉘 — 중립면 + 판 요소 (얇고 큰 판금, 수십 배 빠름)", "shell")
        self.element.addItem("격자 — 메시 없이 격자 셀로 (슬롯 · 리브가 많아 메시가 안 되는 부품, 정적만)", "grid")
        self.element.setToolTip("쉘: 판 두께의 가운데 면을 만들어 삼각 판 요소 (tri3) 로 푼다 — 1 m 넘는 패널 · 두께에 비해 큰 부품에 적합. "
                                "열전도 · 열응력 · 낙하 충격은 늘 솔리드. 사면체 메시가 한계에 걸리면 쉘로 자동 전환.")
        self.element.currentIndexChanged.connect(self._element_changed)
        form.addRow("모델", self.element)
        self.order = QComboBox()
        self.order.addItems(["2 차 (tet10, 권장 — 굽힘에 정확)", "1 차 (tet4, 빠른 어림)"])
        form.addRow("요소", self.order)

        def spin(lo, hi, val, dec=1, suffix="", tip=""):
            w = QDoubleSpinBox()
            w.setRange(lo, hi)
            w.setDecimals(dec)
            w.setValue(val)
            if suffix:
                w.setSuffix(" " + suffix)
            if tip:
                w.setToolTip(tip)
            return w
        D = fb.DEFAULTS
        self.opt = {
            "hardening": spin(0, 50000, D["hardening"], 0, "MPa", "양선형 경화 계수 (항복 뒤 기울기). 0 이면 E/100 으로 어림"),
            "modes": spin(1, 30, D["modes"], 0, "개", "구할 모드 (고유 진동수 · 좌굴) 수"),
            "excite_hz": spin(0, 100000, D["excite_hz"], 1, "Hz", "알고 있는 가진 주파수 (엔진 rpm/60 · 모터 등). 0 = 모름 — ±20 % 안에 모드가 있으면 공진 위험"),
            "start_hz": spin(0.1, 100000, D["start_hz"], 1, "Hz"), "stop_hz": spin(1, 200000, D["stop_hz"], 1, "Hz"),
            "points": spin(2, 400, D["points"], 0, "점", "훑을 주파수 점 수 (로그 간격) — 많을수록 오래 걸림"),
            "damping": spin(0.001, 0.5, D["damping"], 3, "", "조화: 구조 감쇠 η · 랜덤: 임계 감쇠비 ζ (용접 강 구조 0.02 ~ 0.05)"),
            "psd_g2hz": spin(0.0001, 10, D["psd_g2hz"], 4, "g²/Hz", "가속도 스펙트럼 밀도 (평탄). MIL-STD-810 일반 운송 0.04, 트럭 0.015 ~ 0.04"),
            "psd_lo": spin(1, 10000, D["psd_lo"], 0, "Hz"), "psd_hi": spin(2, 20000, D["psd_hi"], 0, "Hz"),
            "t_hot": spin(-200, 1500, D["t_hot"], 0, "°C", "뜨거운 면 (하중 면 자리에 고른 면) 에 지정하는 온도"),
            "t_amb": spin(-100, 500, D["t_amb"], 0, "°C", "주변 온도 — 응력 0 인 기준 온도이자 대류의 주변 온도"),
            "film": spin(0.1, 10000, D["film"], 1, "W/m²K", "식는 면 (구속 면 자리에 고른 면) 의 대류 열전달 계수 — 자연 대류 5 ~ 15, 바람 25 ~ 100, 물 500 ~"),
            "end_ms": spin(0.1, 10000, D["end_ms"], 1, "ms", "해석할 시간"), "inc_ms": spin(0.001, 100, D["inc_ms"], 3, "ms", "시간 증분 — 1 차 고유 주기의 1/20 이하"),
            "beta": spin(0, 1, D["beta"], 6, "s", "강성 비례 (Rayleigh β) 감쇠 — 0 이면 감쇠 없음"),
            "drop_mm": spin(1, 20000, D["drop_mm"], 0, "mm", "떨어지는 높이 → 바닥 닿는 속도 √(2gh)"),
            "impact_ms": spin(0.05, 50, D["impact_ms"], 2, "ms", "충돌 뒤 볼 시간 — 길수록 오래 걸림 (명시적 동해석은 증분이 µs 단위)"),
        }
        self.opt_rows = {
            "hardening": "경화 계수", "modes": "모드 수", "excite_hz": "가진 주파수", "start_hz": "시작 주파수", "stop_hz": "끝 주파수",
            "points": "주파수 점 수", "damping": "감쇠", "psd_g2hz": "PSD 세기", "psd_lo": "PSD 시작", "psd_hi": "PSD 끝",
            "t_hot": "뜨거운 면 온도", "t_amb": "주변 온도", "film": "대류 계수", "end_ms": "시간", "inc_ms": "증분", "beta": "감쇠 β",
            "drop_mm": "낙하 높이", "impact_ms": "해석 시간",
        }
        for key, label in self.opt_rows.items():
            form.addRow(label, self.opt[key])
        left.addLayout(form)

        self.face_find = QLineEdit()
        self.face_find.setPlaceholderText("면 찾기 — 번호 · '위' '아래' '옆' · 구멍 · 절곡 (목록은 넓은 면부터)")
        self.face_find.setClearButtonEnabled(True)
        self.face_find.textChanged.connect(self._filter_faces)
        left.addWidget(self.face_find)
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
        self.save_btn = QPushButton("문서 저장 (PDF · Word · 그림)")
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self._save)
        btns.addWidget(self.save_btn)
        left.addLayout(btns)
        cmp_box = QGroupBox("두 결과 비교 — 지금 결과 (A) 와 보관함의 결과 (B)")
        cl = QHBoxLayout(cmp_box)
        self.cmp_pick = QComboBox()
        self.cmp_pick.setToolTip("해석이 끝날 때마다 결과가 보관함 (%LOCALAPPDATA%\\HanilUnfold\\fea_results) 에 남는다 — 다른 부품 · 두께 · 재질 · "
                                 "해석 종류와도 비교할 수 있다")
        cl.addWidget(self.cmp_pick, 1)
        self.cmp_btn = QPushButton("비교")
        self.cmp_btn.clicked.connect(self._compare)
        cl.addWidget(self.cmp_btn)
        self.cmp_save_btn = QPushButton("비교 문서 저장")
        self.cmp_save_btn.setEnabled(False)
        self.cmp_save_btn.clicked.connect(self._save_compare)
        cl.addWidget(self.cmp_save_btn)
        left.addWidget(cmp_box)
        self.cmp_with = None                           # (FeaResult, 이름) — 비교 대상 B
        self._refresh_store()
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
        self._kind_changed()

    # 해석 종류별로 쓰는 칸 · 면 그룹 제목 · 설명
    OPT_LABELS = {
        "hardening": "경화 계수 (MPa)", "modes": "모드 수", "excite_hz": "가진 주파수 (Hz)", "start_hz": "시작 주파수 (Hz)",
        "stop_hz": "끝 주파수 (Hz)", "points": "주파수 점 수", "damping": "감쇠", "psd_g2hz": "PSD 세기 (g²/Hz)", "psd_lo": "PSD 시작 (Hz)",
        "psd_hi": "PSD 끝 (Hz)", "t_hot": "뜨거운 면 온도 (°C)", "t_amb": "주변 온도 (°C)", "film": "대류 계수 (W/m²K)", "end_ms": "시간 (ms)",
        "inc_ms": "증분 (ms)", "beta": "감쇠 β (s)", "drop_mm": "낙하 높이 (mm)", "impact_ms": "해석 시간 (ms)",
    }
    KIND_FIELDS = {
        "static": [], "plastic": ["hardening"], "frequency": ["modes", "excite_hz"], "buckle": ["modes"],
        "harmonic": ["start_hz", "stop_hz", "points", "damping"], "psd": ["psd_g2hz", "psd_lo", "psd_hi", "damping", "modes"],
        "heat": ["t_hot", "t_amb", "film"], "thermal": ["t_hot", "t_amb", "film"], "transient": ["end_ms", "inc_ms", "beta"],
        "impact": ["drop_mm", "impact_ms"],
    }
    KIND_BOXES = {
        "heat": ("뜨거운 면 (온도를 지정할 면)", "식는 면 (대류로 열이 빠지는 면)"),
        "thermal": ("뜨거운 면 (온도를 지정할 면)", "구속 면 (고정 — 식는 면이기도 함)"),
        "frequency": ("하중 면 — 안 씀 (구속만으로 구함)", "구속 면 (고정 — 볼트 구멍 · 바닥 · 용접 면)"),
        "psd": ("하중 면 — 안 씀 (바닥 가진은 방향만)", "구속 면 (고정 — 진동이 들어오는 자리)"),
        "impact": ("하중 면 — 안 씀 (자유 낙하)", "구속 면 — 안 씀 (떨어져서 바닥에 부딪힘)"),
    }
    KIND_ABOUT = {
        "static": "부품을 STEP 으로 넘겨 FieldCraft 가 2 차 사면체 요소로 나누고 선형 탄성 정적 해석 (mm · N · MPa) 을 푼다. 구속 면은 완전 고정, "
                  "하중은 하중 면에 고르게 나눈 합력. 판단: 안전율 = 재질 항복 강도 ÷ 최대 von Mises 응력 (2 이상 안전 · 1.2 ~ 2 주의 · 1 미만 항복). "
                  "반력 합 = 하중 합이면 평형이 맞은 것. 응력 집중부 (구멍 가장자리 · 급한 모서리) 는 메시를 줄여 다시 확인.",
        "plastic": "하중을 0 에서 100 % 까지 조금씩 올리며 뉴턴 반복으로 푼다 (큰 변형 + von Mises 소성, 양선형 경화). 항복을 넘긴 곳의 "
                   "소성 변형률이 남는 변형의 크기. 하중을 다 못 올리고 멈추면 (도달 배수 < 100 %) 소성 붕괴 · 불안정. 연신율 (강 20 ~ 40 %) 에 가까우면 찢어짐.",
        "frequency": "구속만 두고 (K − ω²M) φ = 0 을 풀어 고유 진동수와 모드 모양을 구한다. 유효 질량 비율이 큰 모드가 그 방향 가진에 크게 "
                     "응답하는 모드. 가진 주파수 (엔진 rpm ÷ 60 × 기통 수 ÷ 2, 모터 rpm ÷ 60, 노면 1 ~ 30 Hz) 와 20 % 이상 떨어뜨리는 것이 원칙.",
        "buckle": "건 하중을 선형 예하중으로 두고 (K + λ K_σ) φ = 0 의 λ 를 구한다. 임계 하중 = λ × 건 하중. 얇은 판은 초기 굽음 · 편심 때문에 "
                  "이론값보다 일찍 꺾이므로 λ 2 ~ 3 이상 권장. 하중이 압축이 아니면 λ 가 크거나 음수.",
        "harmonic": "하중을 F cos(ωt) 로 걸고 주파수를 훑으며 정상 상태 진폭을 직접 푼다 (구조 감쇠 η). 봉우리가 고유 진동수. 정적 처짐 대비 "
                    "증폭이 5 배 넘으면 공진 — 감쇠 (고무 · 제진재) 또는 강성으로 피한다.",
        "psd": "먼저 고유 진동수를 구하고, 바닥 가속도 PSD (g²/Hz, 평탄) 아래의 응답을 모드 중첩 (Miles · Crandall) 으로 더해 1σ · 3σ 응력 · 변위를 "
               "구한다. 3σ 응력이 항복 아래면 운송 · 주행 진동에 견딤 (피로는 따로). 방향은 [방향] 칸 (힘 벡터 방향 = 가진 방향).",
        "heat": "뜨거운 면 온도를 고정하고 식는 면에서 대류 (h, 주변 온도) 로 열이 빠지는 정상 상태 열전도. 재질 열전도율은 대표값 "
                "(강 50 · 스테인리스 16 · 알루미늄 200 · 구리 390 W/m·K). 복사 · 다른 면의 대류는 넣지 않음 → 온도 차가 실제보다 작게 나올 수 있음.",
        "thermal": "열전도와 구조를 함께 풀어 (열 → 열팽창 → 구속이 막아 생기는 응력) 열응력과 열변형을 구한다. 선팽창 계수 대표값 "
                   "(강 12 · 스테인리스 17 · 알루미늄 23 ×10⁻⁶/K). 구속이 셀수록, 온도 차가 클수록 응력이 큼. 안전율은 항복 기준.",
        "transient": "하중을 t = 0 에 갑자기 걸고 HHT-α (뉴마크) 로 시간 응답을 푼다 (선형). 갑자기 건 하중은 이론상 정적의 2 배까지 흔들린다. "
                     "최대 변위 ÷ 정적 처짐 = 동적 증폭, 응력 어림 = 정적 응력 × 증폭. 증분은 1 차 고유 주기의 1/20 이하.",
        "impact": "부품 전체에 √(2gh) 의 아래 방향 속도를 주고 가장 낮은 점 아래의 강체 바닥에 부딪히게 한다 (명시적 중앙 차분, 1 차 요소, 소성 포함). "
                  "마지막 순간의 응력 · 소성 변형률 · 바닥 반력을 본다. 증분이 µs 라 오래 걸림 — 메시를 크게 (두께 2 배) 하고 시간은 1 ~ 2 ms 로.",
    }

    def _kind_changed(self):
        key = self.kind.currentData()
        _, name, desc, use_load, use_clamp, use_force = fb.ANALYSIS_BY_KEY[key]
        show = set(self.KIND_FIELDS.get(key, []))
        for k, w in self.opt.items():
            self.form.setRowVisible(w, k in show)
        self.form.setRowVisible(self.force_row, use_force or key == "psd")
        self.form.setRowVisible(self.direction, use_force or key == "psd")
        if key == "psd":
            self.form.labelForField(self.direction).setText("가진 방향")
        else:
            self.form.labelForField(self.direction).setText("방향")
        lt, ct = self.KIND_BOXES.get(key, ("하중 면 (힘을 받는 면 — 여러 개 가능)", "구속 면 (고정 — 볼트 구멍 · 바닥 · 용접 면)"))
        self.load_box.setTitle(lt)
        self.clamp_box.setTitle(ct)
        self.load_box.setEnabled(use_load)
        self.clamp_box.setEnabled(use_clamp)
        self.run_btn.setText(f"{name} 실행")
        self.setWindowTitle(f"해석 — {self.part_name or '부품'} · {name}  (FieldCraft 유한요소)")
        if key == "impact" and self.order.currentIndex() == 0:
            self.order.setCurrentIndex(1)
        self.note.setHtml(self._about())

    def _about(self):
        key = self.kind.currentData() if hasattr(self, "kind") else "static"
        name = fb.ANALYSIS_BY_KEY[key][1]
        return (f"<b>{name} — 어떻게 푸는가</b> — " + self.KIND_ABOUT.get(key, "")
                + f" <a href='https://github.com/tangency-labs/fieldcraft'>FieldCraft</a> 오픈소스 (MIT/Apache-2.0)"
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

        def job(say, partial=None):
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
        self.worker.partial.connect(self._show_partial)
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
        self._element_changed()
        biggest = max((f.area for f in self.faces), default=0.0)
        for lst in (self.load_list, self.clamp_list):
            lst.clear()
            for f in sorted(self.faces, key=lambda f: -f.area):          # 넓은 면부터 — 1,000 면 부품에서 윗판 · 바닥이 맨 위에
                it = QListWidgetItem(f.label + (" · 가장 넓음" if f.area == biggest and biggest else ""))
                it.setData(Qt.UserRole, f.name)
                lst.addItem(it)
        self._filter_faces()
        self._auto_pick()
        self.run_btn.setEnabled(True)
        self.status.setText(f"면 {len(self.faces)} 개 (구멍 {sum(1 for f in self.faces if f.hole)} 개). 메시 크기 어림 "
                            f"{self.size.value():g} mm")

    def _filter_faces(self):
        """찾기 글로 두 목록을 거른다 (고른 것은 늘 보임)."""
        words = [w for w in self.face_find.text().lower().split() if w]
        for lst in (self.load_list, self.clamp_list):
            for i in range(lst.count()):
                it = lst.item(i)
                text = it.text().lower()
                it.setHidden(bool(words) and not it.isSelected() and not all(w in text for w in words))

    def _auto_pick(self):
        clamp, load = fb.suggest(self.faces, self.bbox)
        names_c = {f.name for f in clamp}
        names_l = {f.name for f in load}
        for lst, names in ((self.load_list, names_l), (self.clamp_list, names_c)):
            for i in range(lst.count()):
                it = lst.item(i)
                it.setSelected(it.data(Qt.UserRole) in names)

    def _element_changed(self):
        """모델 (자동 · 솔리드 · 쉘) 에 맞는 메시 크기 어림과 요소 차수 칸."""
        if not self.bbox:
            return
        el = self.element.currentData()
        if el == "auto":
            el = fb.pick_element(self.bbox, self.thickness, fb.default_size(self.bbox, self.thickness), self.kind.currentData() or "static")
        self.size.setValue(fb.default_size_for(self.bbox, self.thickness, el))
        self.order.setEnabled(el not in ("shell", "grid"))
        self.size.setToolTip("쉘 요소 크기 — 판 위의 삼각 요소 한 변 (대각선의 1/80 어림)" if el == "shell"
                             else "사면체 요소 크기 — 작을수록 정확하지만 오래 걸린다 (두께의 1 ~ 2 배 권장)")

    def _picked(self, lst):
        return [it.data(Qt.UserRole) for it in lst.selectedItems()]

    # ---- 해석

    def _run(self):
        key = self.kind.currentData()
        _, kname, _, use_load, use_clamp, use_force = fb.ANALYSIS_BY_KEY[key]
        clamp, load = self._picked(self.clamp_list), self._picked(self.load_list)
        if use_clamp and not clamp:
            QMessageBox.information(self, kname, "구속 면을 하나 이상 고르세요.")
            return
        if use_load and not load:
            QMessageBox.information(self, kname, ("뜨거운 면" if key in ("heat", "thermal") else "하중 면") + "을 하나 이상 고르세요.")
            return
        if use_clamp and use_load and set(clamp) & set(load):
            QMessageBox.information(self, kname, "구속 면과 하중 면이 겹칩니다.")
            return
        if not use_load:
            load = []
        if not use_clamp:
            clamp = []
        mag = self.force.value() if (use_force or key == "psd") else 0.0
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
        force = tuple(mag * a for a in d) if (use_force or key == "psd") else (0.0, 0.0, 0.0)
        opts = {k: w.value() for k, w in self.opt.items()}
        opts["thickness"] = self.thickness
        kw = dict(material=self.mat.currentData(), force=force, clamp=clamp, load=load, size=self.size.value(),
                  order="quadratic" if self.order.currentIndex() == 0 else "linear", cli=self.cli, kind=key, opts=opts,
                  bbox=self.bbox, element=self.element.currentData(), thickness=self.thickness)
        step, body = self.step, self.body
        self.run_btn.setEnabled(False)
        self.verdict.setStyleSheet("")
        self.verdict.setText(f"{kname} 해석 중… (메시 수십 초 · 풀기 수십 초" + (" — 낙하 충격은 몇 분" if key == "impact" else "") + ")")
        self._start(lambda say, partial: fb.analyze(step, body, progress=say, partial=partial, **kw), self._show)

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

    def _show_partial(self, res: fb.FeaResult):
        """풀기가 끝나자마자 수치 (와 지금까지의 그림) 를 보여 준다 — 그림 찍기가 느려도 결과는 바로 본다."""
        cur = self.tabs.tabText(self.tabs.currentIndex()) if self.tabs.count() else ""
        self._fill(res)
        self.run_btn.setEnabled(False)
        for i in range(self.tabs.count()):
            if self.tabs.tabText(i) == (cur or "수치"):
                self.tabs.setCurrentIndex(i)
        self._msg = "결과 그림 만드는 중…"

    def _show(self, res: fb.FeaResult):
        self._fill(res)
        self.tabs.setCurrentIndex(0)
        try:
            fr.store_save(res, self.part_name or "부품", self.thickness)
            self._refresh_store()
        except OSError:
            pass
        if self.cmp_with:
            self._show_compare()
        t = sum(res.times.values())
        self.status.setText("끝 — " + (f"격자 셀 {res.elements:,}" if res.element == "grid" else f"절점 {res.nodes:,} · 요소 {res.elements:,}")
                            + f" · 메시 {res.times.get('mesh', 0):.0f} s · "
                            f"풀기 {res.times.get('solve', 0):.0f} s (모두 {t:.0f} s)"
                            + (" · 경고: " + " / ".join(res.warnings[:3]) if res.warnings else ""))

    def _fill(self, res: fb.FeaResult):
        self.res = res
        self.run_btn.setEnabled(True)
        self.save_btn.setEnabled(True)
        word, why = res.verdict()
        if res.kind == "static":
            self.verdict.setText(f"{word} — 안전율 {res.safety:.2f}  ·  {why}")
        else:
            self.verdict.setText(f"{res.label}: {word}  ·  {why}")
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
        for name, gif in res.movies.items():
            self.tabs.addTab(self._movie_widget(gif), "▶ " + name)
        self.tabs.addTab(self._numbers(res), "수치")
        self.note.setHtml(self._about())

    def _movie_widget(self, gif: bytes):
        """GIF 를 되풀이 재생하는 라벨 (QMovie)."""
        lab = QLabel()
        lab.setAlignment(Qt.AlignCenter)
        buf = QBuffer(lab)
        buf.setData(QByteArray(gif))
        buf.open(QBuffer.ReadOnly)
        mv = QMovie(buf, b"gif", lab)
        mv.setCacheMode(QMovie.CacheAll)
        lab.setMovie(mv)
        lab._movie, lab._buf = mv, buf
        mv.start()
        sa = QScrollArea()
        sa.setWidget(lab)
        sa.setWidgetResizable(True)
        return sa

    def _numbers(self, res: fb.FeaResult):
        rows = fr.result_rows(res)
        word = rows[0][1]
        colors = [VERDICT_COLOR.get(word)] + [None] * (len(rows) - 1)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(_table(["항목", "값", "비고"], rows, colors))
        if res.warnings:
            lab = QLabel("경고: " + " / ".join(res.warnings))
            lab.setWordWrap(True)
            lab.setStyleSheet("color:#a06000")
            lay.addWidget(lab)
        return w

    # ---- 비교

    def _refresh_store(self):
        self.cmp_pick.clear()
        try:
            self.entries = fr.store_entries()
        except OSError:
            self.entries = []
        for e in self.entries:
            self.cmp_pick.addItem(e["label"], e["path"])
        self.cmp_btn.setEnabled(bool(self.entries))
        if not self.entries:
            self.cmp_pick.addItem("(보관함이 비어 있음 — 해석을 한 번 하면 쌓인다)")

    def _compare(self):
        if not self.res:
            QMessageBox.information(self, "비교", "먼저 지금 부품의 해석을 끝내세요 (A).")
            return
        path = self.cmp_pick.currentData()
        if not path:
            return
        try:
            other, name, th, _ = fr.store_load(path)
        except (OSError, ValueError, TypeError) as e:
            QMessageBox.warning(self, "비교", f"보관함 결과를 읽지 못했습니다: {e}")
            return
        self.cmp_with = (other, name or "B")
        self._show_compare()

    def _show_compare(self):
        a, (b, name_b) = self.res, self.cmp_with
        name_a = self.part_name or "지금 부품"
        for i in range(self.tabs.count()):
            if self.tabs.tabText(i) == "비교":
                self.tabs.removeTab(i)
                break
        w = QWidget()
        lay = QVBoxLayout(w)
        head = QLabel(f"<b>A</b> {name_a} — {a.label} · {a.material} &nbsp;&nbsp; <b>B</b> {name_b} — {b.label} · {b.material}")
        head.setWordWrap(True)
        lay.addWidget(head)
        rows = fr.compare_rows(a, b)
        colors = []
        for k, va, vb, diff in rows:
            colors.append(QColor(200, 60, 60) if (k == "판정" and va != vb) else None)
        lay.addWidget(_table(["항목", "A", "B", "차이 (B − A)"], rows, colors))
        pairs = fr.paired_images(a, b)
        if pairs:
            sa = QScrollArea()
            sa.setWidgetResizable(True)
            inner = QWidget()
            il = QVBoxLayout(inner)
            for title, (pa, pb) in pairs.items():
                il.addWidget(QLabel(f"<b>{title}</b> — 왼쪽 A · 오른쪽 B"))
                row = QHBoxLayout()
                for png in (pa, pb):
                    lab = QLabel("—")
                    if png:
                        pm = QPixmap()
                        pm.loadFromData(png, "PNG")
                        lab.setPixmap(pm.scaledToWidth(330, Qt.SmoothTransformation))
                    lab.setAlignment(Qt.AlignCenter)
                    row.addWidget(lab)
                il.addLayout(row)
            sa.setWidget(inner)
            lay.addWidget(sa, 1)
        self.tabs.addTab(w, "비교")
        self.tabs.setCurrentWidget(w)
        self.cmp_save_btn.setEnabled(True)

    def _save_compare(self):
        if not (self.res and self.cmp_with):
            return
        d = QFileDialog.getExistingDirectory(self, "비교 문서를 저장할 폴더")
        if not d:
            return
        b, name_b = self.cmp_with
        name_a = self.part_name or "부품"
        base = "".join(c if c.isalnum() else "_" for c in f"비교_{name_a}_vs_{name_b}").strip("_")[:80]
        made = []
        try:
            made.append(fr.save_compare_pdf(self.res, b, os.path.join(d, base + ".pdf"), name_a, name_b))
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "비교 문서", f"PDF 를 만들지 못했습니다: {e}")
        try:
            made.append(fr.save_compare_docx(self.res, b, os.path.join(d, base + ".docx"), name_a, name_b))
        except ImportError:
            pass
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "비교 문서", f"Word 문서를 만들지 못했습니다: {e}")
        with open(os.path.join(d, base + ".txt"), "w", encoding="utf-8") as f:
            f.write(fr.compare_text(self.res, b, name_a, name_b))
        QDesktopServices.openUrl(QUrl.fromLocalFile(d))

    # ---- 저장

    def _save(self):
        if not self.res:
            return
        d = QFileDialog.getExistingDirectory(self, "그림 · 보고서를 저장할 폴더")
        if not d:
            return
        base = "".join(c if c.isalnum() else "_" for c in (self.part_name or "부품")).strip("_")[:60]
        for i, (name, png) in enumerate(self.res.images.items(), 1):
            safe = "".join(c if c.isalnum() else "_" for c in name).strip("_")
            with open(os.path.join(d, f"{base}_{self.res.label}_{i}_{safe}.png"), "wb") as f:
                f.write(png)
        for name, gif in self.res.movies.items():
            safe = "".join(c if c.isalnum() else "_" for c in name).strip("_")
            with open(os.path.join(d, f"{base}_{self.res.label}_동영상_{safe}.gif"), "wb") as f:
                f.write(gif)
        with open(os.path.join(d, f"{base}_{self.res.label}.txt"), "w", encoding="utf-8") as f:
            f.write(report_text(self.res, self.part_name))
        try:
            fr.save_pdf(self.res, os.path.join(d, f"{base}_{self.res.label}.pdf"), self.part_name)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "문서 저장", f"PDF 를 만들지 못했습니다: {e}")
        try:
            fr.save_docx(self.res, os.path.join(d, f"{base}_{self.res.label}.docx"), self.part_name)
        except ImportError:
            pass                                       # python-docx 가 없으면 PDF 만
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "문서 저장", f"Word 문서를 만들지 못했습니다: {e}")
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
    if res.rows:
        lines = [f"{res.label} 해석 — {name}", f"판정: {word} — {why}", ""]
        lines += [f"{a}: {b}" + (f"  ({c})" if c else "") for a, b, c in res.rows]
        lines += ["", f"재질 {res.material}: E {res.e_mpa:,.0f} MPa, 항복 {res.yield_mpa:,.0f} MPa",
                  f"하중 면 {', '.join(res.load) or '—'} / 구속 면 {', '.join(res.clamp) or '—'}",
                  f"메시 {res.elements:,} 요소 / {res.nodes:,} 절점, 크기 {res.size:g} mm, {res.order}",
                  "입력: " + ", ".join(f"{k}={v:g}" for k, v in res.opts.items() if k in FeaDialog.KIND_FIELDS.get(res.kind, [])),
                  "", "풀이: FieldCraft (https://github.com/tangency-labs/fieldcraft) " + res.version + ", mm-t-s-N-MPa"]
        if res.warnings:
            lines += ["", "경고: " + " / ".join(res.warnings)]
        return "\n".join(lines) + "\n"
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
