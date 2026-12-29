"""한일 판금 전개 — Windows 화면.

왼쪽에 3D 형상, 오른쪽에 전개도, 아래에 절곡 목록을 보여 준다.
파일을 창에 끌어다 놓아도 열린다.
"""
from __future__ import annotations

import math
import re
import os
import time
import sys
import traceback

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSettings, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QFont, QIcon, QPainter, QPainterPath,
                           QPen, QPixmap)
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog,
                               QHBoxLayout, QHeaderView, QLabel, QMainWindow, QMessageBox,
                               QSplitter, QTableWidget, QTableWidgetItem, QToolBar, QVBoxLayout,
                               QWidget, QListWidget, QTabWidget, QPushButton)

from . import __version__, version_text, dxf_export, loader
from . import company, edition, report
from .bend_panel import BendPanel
from .history import History
from .history_dialog import HistoryDialog
from . import assembly_calc
from .gl_view import GLView, gl_available, mesh_parts, mesh_parts_cached
from . import dims as dimsmod
from .drawing import (DARK, FlatTransform, assembly_polylines, paint_assembly, paint_dimensions,
                      paint_flat, paint_legend, paint_summary, solid_polylines, view_rotation)
from .unfolder import AUTO, MODE_NAMES, UnfoldError, unfold
from .setup_guide import CONTACT_EMAIL

APP_NAME = company.PRODUCT          # 판 (전체 / 전개 전용) 에 따라
CAD_GLOB = "*.CATPart *.CATProduct *.sldprt *.sldasm *.ipt *.iam *.prt *.x_t *.x_b *.sat *.jt"
MESH_GLOB = ("*.stl *.obj *.ply *.glb *.gltf *.3mf *.off *.amf *.3ds *.dae *.x3d *.wrl *.vrml *.iv *.3dxml "
             "*.blend *.fbx *.usd *.usda *.usdc *.usdz")
SERP_GLOB = "*.3dm *.skp *.serp"
OPEN_FILTER = (f"도면 (*.stp *.step *.igs *.iges *.brep *.dxf *.dwg {MESH_GLOB} {CAD_GLOB} {SERP_GLOB});;"
               "3D 도면 (*.stp *.step *.igs *.iges *.brep);;"
               f"메시 · Blender ({MESH_GLOB});;"
               f"Rhino · SketchUp · ModraUp — Serpentine3D 로 열기 ({SERP_GLOB});;"
               f"CAD 고유 형식 — STEP 으로 바꿔 열기 ({CAD_GLOB});;"
               "2D 도면 — 블랭크 (*.dxf *.dwg);;STEP (*.stp *.step);;모든 파일 (*.*)")

BG = QColor(32, 34, 38)
CUT = QColor(235, 235, 235)
BEND = QColor(255, 200, 40)
NOTE = QColor(120, 220, 120)
EDGE3D = QColor(150, 200, 255)


# ---------------------------------------------------------------- 3D 보기

class ModelView(QWidget):
    """마우스로 돌려 보는 선 모델."""

    enlargeRequested = Signal()

    def mouseDoubleClickEvent(self, _):
        self.enlargeRequested.emit()

    def __init__(self):
        super().__init__()
        self.lines = []
        self.center = np.zeros(3)
        self.extent = 1.0
        self.yaw, self.pitch = math.radians(-35), math.radians(25)
        self.zoom = 1.0
        self._drag = None
        self.setMinimumSize(300, 300)

    def set_solid(self, solid):
        self.lines = solid_polylines(solid) if solid is not None else []
        if self.lines:
            allp = np.vstack(self.lines)
            lo, hi = allp.min(0), allp.max(0)
            self.center = (lo + hi) / 2
            self.extent = float(np.linalg.norm(hi - lo)) or 1.0
        self.zoom = 1.0
        self.update()

    def _rot(self):
        return view_rotation(self.yaw, self.pitch)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), BG)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.lines:
            p.setPen(QColor(150, 150, 150))
            p.drawText(self.rect(), Qt.AlignCenter, "3D 형상")
            return
        R = self._rot()
        s = 0.85 * min(self.width(), self.height()) / self.extent * self.zoom
        cx, cy = self.width() / 2, self.height() / 2
        p.setPen(QPen(EDGE3D, 1.2))
        for pts in self.lines:
            q = (pts - self.center) @ R.T
            path = QPainterPath(QPointF(cx + s * q[0, 0], cy - s * q[0, 1]))
            for x, y, _z in q[1:]:
                path.lineTo(cx + s * x, cy - s * y)
            p.drawPath(path)
        p.setPen(QColor(150, 150, 150))
        p.drawText(8, self.height() - 8, "끌어서 돌리기 · 휠로 확대")

    def mousePressEvent(self, ev):
        self._drag = ev.position()

    def mouseMoveEvent(self, ev):
        if self._drag is None:
            return
        d = ev.position() - self._drag
        self._drag = ev.position()
        self.yaw += d.x() * 0.01
        self.pitch = max(-1.55, min(1.55, self.pitch + d.y() * 0.01))
        self.update()

    def mouseReleaseEvent(self, _):
        self._drag = None

    def wheelEvent(self, ev):
        self.zoom *= 1.15 ** (ev.angleDelta().y() / 120)
        self.update()


# ---------------------------------------------------------------- 전개도 보기

class AssemblyView(QWidget):
    """조립품 전체. 부품마다 번호 풍선이 붙고, 풍선(또는 부품 목록)을 누르면 그 부품을 고른다."""

    partClicked = Signal(int)
    enlargeRequested = Signal()

    def mouseDoubleClickEvent(self, _):
        self.enlargeRequested.emit()

    def __init__(self):
        super().__init__()
        self.parts = []
        self.highlight = None
        self.yaw, self.pitch = math.radians(-35), math.radians(25)
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self._drag = None
        self._moved = False
        self._hits = []
        self.show_numbers = True
        self.setMinimumSize(300, 300)

    def set_parts(self, parts):
        self.parts = parts
        self.zoom, self.pan = 1.0, QPointF(0, 0)
        self.update()

    def set_highlight(self, idx):
        self.highlight = idx
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), DARK.bg)
        if not self.parts:
            p.setPen(QColor(150, 150, 150))
            p.drawText(self.rect(), Qt.AlignCenter, "조립품 전체")
            return
        self._hits = paint_assembly(p, self.parts, QRectF(self.rect()), DARK, self.highlight,
                                    self.yaw, self.pitch, self.zoom, (self.pan.x(), self.pan.y()),
                                    balloons=self.show_numbers)
        p.setPen(QColor(150, 150, 150))
        p.setFont(QFont(self.font()))
        p.drawText(8, self.height() - 8, "번호를 누르면 그 부품 · 왼쪽 끌기 돌리기 · 오른쪽 끌기 이동 · 휠 확대")

    def mousePressEvent(self, ev):
        self._drag = (ev.position(), ev.button())
        self._moved = False

    def mouseMoveEvent(self, ev):
        if self._drag is None:
            return
        d = ev.position() - self._drag[0]
        if abs(d.x()) + abs(d.y()) > 2:
            self._moved = True
        self._drag = (ev.position(), self._drag[1])
        if self._drag[1] == Qt.RightButton or ev.modifiers() & Qt.ShiftModifier:
            self.pan += d
        else:
            self.yaw += d.x() * 0.01
            self.pitch = max(-1.55, min(1.55, self.pitch + d.y() * 0.01))
        self.update()

    def mouseReleaseEvent(self, ev):
        if self._drag is not None and not self._moved:
            pos = ev.position()
            best = None
            for idx, c, r in self._hits:
                d = math.hypot(pos.x() - c.x(), pos.y() - c.y())
                if d <= r * 1.3 and (best is None or d < best[0]):
                    best = (d, idx)
            if best:
                self.partClicked.emit(best[1])
        self._drag = None

    def wheelEvent(self, ev):
        self.zoom *= 1.15 ** (ev.angleDelta().y() / 120)
        self.update()


class FlatView(QWidget):
    """전개도. 휠로 확대, 끌어서 이동, 두 번 눌러 맞춤.

    오른쪽 단추 메뉴: 색칠 켜기/끄기, 색 바꾸기, 이 부품 제외 (전체 계산·철판 배치 합계에서 뺀다)."""

    excludeToggled = Signal(bool)
    SNAP_PX = 12            # 이 픽셀 안에 끝점·원 중심이 있으면 거기에 붙는다
    exportRequested = Signal()
    fldRequested = Signal()
    FILL = QColor(70, 130, 200, 110)

    def __init__(self, settings=None):
        super().__init__()
        self.settings = settings
        self.fill_on = (settings.value("flat_fill", "true") == "true") if settings else True
        c = QColor(settings.value("flat_fill_color", "")) if settings else QColor()
        self.fill_color = c if c.isValid() else QColor(self.FILL)
        self.excluded = False
        self._fill_cache = None
        # 보이기 설정: 연속 치수, 구멍 번호·지름, 절곡 번호, 요약 상자
        self.show = {}
        for key in ("chain", "holes", "bends", "summary"):
            self.show[key] = (settings.value(f"flat_show_{key}", "true") == "true") if settings else True
        self.holes_auto_hidden = False
        # 치수 찍기
        self.measure = False
        self.user_dims = []          # [(p1, p2)] 전개도 좌표 (mm)
        self._m_first = None
        self._hover = None           # (점, 붙었나)
        self._snaps = None
        self._press = None
        self._shift = False
        self.setFocusPolicy(Qt.StrongFocus)
        self.result = None
        self.dims = None
        self.show_dims = True
        self.scale = 1.0
        self.offset = QPointF(0, 0)
        self._drag = None
        self.setMinimumSize(300, 300)
        self._build_buttons()

    MANY_HOLES = 60       # 구멍이 이보다 많으면 번호·지름은 처음에 숨긴다 (글씨가 겹쳐 안 보이므로)
    TOGGLES = [("chain", "치수", "절곡선까지 연속 치수 (끄면 전체 크기만)"),
               ("holes", "구멍", "구멍 번호·지름·좌표 글씨"),
               ("bends", "절곡", "절곡 번호 B1, B2 …"),
               ("summary", "요약", "두께·크기·면적·무게 상자")]

    def _build_buttons(self):
        from PySide6.QtWidgets import QToolButton
        self.buttons = {}
        mb = QToolButton(self)
        mb.setText("치수 찍기")
        mb.setToolTip("두 점을 눌러 거리 치수 (끝점·구멍 중심에 붙음). Shift: 수평/수직, Esc: 취소, "
                      "Ctrl+Z: 마지막 지우기, 오른쪽 단추: 모두 지우기")
        mb.setCheckable(True)
        mb.setStyleSheet("QToolButton{color:#ddd;background:rgba(40,44,52,210);border:1px solid #556;"
                         "border-radius:3px;padding:1px 6px;} QToolButton:checked{background:#c0408f;color:white;}")
        mb.toggled.connect(self.set_measure)
        self.measure_btn = mb
        style = ("QToolButton{color:#ddd;background:rgba(40,44,52,210);border:1px solid #556;"
                 "border-radius:3px;padding:1px 6px;} QToolButton:hover{background:#7a2050;}")
        self.undo_btn = QToolButton(self)
        self.undo_btn.setText("지우기")
        self.undo_btn.setToolTip("마지막에 찍은 치수 지우기 (Ctrl+Z). 치수 위에 커서를 두고 Delete 를 누르면 그 치수만")
        self.undo_btn.setStyleSheet(style)
        self.undo_btn.clicked.connect(self.undo_dim)
        self.clear_btn = QToolButton(self)
        self.clear_btn.setText("모두 지우기")
        self.clear_btn.setToolTip("찍은 치수 모두 지우기")
        self.clear_btn.setStyleSheet(style)
        self.clear_btn.clicked.connect(self.clear_dims)
        self._hot_dim = None         # 커서 아래 치수 번호
        for key, label, tip in self.TOGGLES:
            b = QToolButton(self)
            b.setText(label)
            b.setToolTip(f"{tip} 보이기 / 숨기기")
            b.setCheckable(True)
            b.setChecked(self.show[key])
            b.setStyleSheet("QToolButton{color:#ddd;background:rgba(40,44,52,210);border:1px solid #556;"
                            "border-radius:3px;padding:1px 6px;} QToolButton:checked{background:#2f6fb0;color:white;}")
            b.toggled.connect(lambda on, k=key: self.set_show(k, on))
            self.buttons[key] = b
        self._place_buttons()

    def _place_buttons(self):
        x = self.width() - 6
        for key, _, _ in reversed(self.TOGGLES):
            b = self.buttons[key]
            b.adjustSize()
            x -= b.width()
            b.move(x, 6)
            x -= 3
        self.measure_btn.adjustSize()
        x -= 8 + self.measure_btn.width()
        self.measure_btn.move(x, 6)
        has = bool(self.user_dims)
        for b in (self.undo_btn, self.clear_btn):
            b.setVisible(has)
        # 지우기 단추는 [치수 찍기] 바로 밑에
        self.undo_btn.adjustSize()
        self.clear_btn.adjustSize()
        self.undo_btn.move(x, 6 + self.measure_btn.height() + 3)
        self.clear_btn.move(x + self.undo_btn.width() + 3, 6 + self.measure_btn.height() + 3)

    # ---- 치수 찍기

    def set_measure(self, on):
        self.measure = on
        self._m_first = None
        self._hover = None
        self._hover_ent = None
        self.setMouseTracking(on or bool(self.user_dims))
        self.setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)
        if self.measure_btn.isChecked() != on:
            self.measure_btn.setChecked(on)
        if on:
            self.setFocus()
        self.update()

    def _to_flat(self, pos):
        return ((pos.x() - self.offset.x()) / self.scale, (self.offset.y() - pos.y()) / self.scale)

    def _snap(self, pos):
        """화면 점 → (전개도 점, 붙었나)."""
        if self._snaps is None and self.result is not None:
            from .drawing import snap_points
            self._snaps = snap_points(self.result)
        raw = self._to_flat(pos)
        if self._snaps is not None and len(self._snaps):
            d = np.hypot(self._snaps[:, 0] - raw[0], self._snaps[:, 1] - raw[1]) * self.scale
            k = int(np.argmin(d))
            if d[k] <= self.SNAP_PX:
                return (float(self._snaps[k, 0]), float(self._snaps[k, 1])), True
        return raw, False

    def _constrained(self, a, b, shift):
        if not shift:
            return b
        return (b[0], a[1]) if abs(b[0] - a[0]) >= abs(b[1] - a[1]) else (a[0], b[1])

    def _pick(self, pos):
        """커서 아래 선·구멍·호 (붙는 점이 아닐 때) → 바로 찍을 치수."""
        from .drawing import pick_entity
        if self.result is None or self.scale <= 0:
            return None
        return pick_entity(self.result, self._to_flat(pos), self.SNAP_PX / self.scale)

    def _measure_click(self, pos, shift):
        pt, snapped = self._snap(pos)
        if self._m_first is None:
            if not snapped:
                ent = self._pick(pos)
                if ent is not None:                  # 선 한 번 누르면 그 선 길이 · 구멍은 Ø · 호는 R
                    self.user_dims.append(ent)
                    self._hover_ent = None
                    self.setMouseTracking(True)
                    self._place_buttons()
                    self.update()
                    return
            self._m_first = pt
        else:
            b = self._constrained(self._m_first, pt, shift)
            if math.dist(self._m_first, b) > 1e-6:
                self.user_dims.append((self._m_first, b))
                self.setMouseTracking(True)       # 치수 위에 커서를 두면 강조 (Delete 로 지우기)
            self._m_first = None
            self._place_buttons()
        self.update()

    def undo_dim(self):
        if self._m_first is not None:
            self._m_first = None
        elif self.user_dims:
            self.user_dims.pop()
        self._dims_changed()

    def clear_dims(self):
        self.user_dims.clear()
        self._m_first = None
        self._dims_changed()

    def delete_dim(self, k):
        if 0 <= k < len(self.user_dims):
            del self.user_dims[k]
        self._dims_changed()

    def _dims_changed(self):
        self._hot_dim = None
        self._place_buttons()
        self.update()

    def _dim_at(self, pos, tol=7):
        """커서 아래 찍은 치수 번호 (선에서 tol 픽셀 안이거나 길이 글씨 위), 없으면 None."""
        best, bd = None, tol
        for k, d in enumerate(self.user_dims):
            a, b = d[0], d[1]
            A, B = self._pt(a), self._pt(b)
            ax, ay, bx, by = A.x(), A.y(), B.x(), B.y()
            dx, dy = bx - ax, by - ay
            L2 = dx * dx + dy * dy
            t = 0.0 if L2 < 1e-9 else max(0.0, min(1.0, ((pos.x() - ax) * dx + (pos.y() - ay) * dy) / L2))
            d = math.hypot(pos.x() - (ax + t * dx), pos.y() - (ay + t * dy))
            mx, my = (ax + bx) / 2, (ay + by) / 2
            if abs(pos.x() - mx) < 60 and my - 24 < pos.y() < my:
                d = min(d, 2.0)                       # 길이 글씨 위
            if d < bd:
                best, bd = k, d
        return best

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Escape:
            if self._m_first is not None:
                self._m_first = None
                self.update()
            elif self.measure:
                self.set_measure(False)
        elif ev.key() == Qt.Key_Z and ev.modifiers() & Qt.ControlModifier:
            self.undo_dim()
        elif ev.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self._hot_dim is not None:
            self.delete_dim(self._hot_dim)
        else:
            super().keyPressEvent(ev)

    def set_show(self, key, on, remember=True):
        self.show[key] = on
        if key == "holes":
            self.holes_auto_hidden = False
        if remember and self.settings:
            self.settings.setValue(f"flat_show_{key}", "true" if on else "false")
        b = self.buttons.get(key)
        if b is not None and b.isChecked() != on:
            b.blockSignals(True)
            b.setChecked(on)
            b.blockSignals(False)
        self.update()

    def set_result(self, result, dims=None, excluded=False):
        self.result = result
        self.dims = dims
        self.excluded = excluded
        self._fill_cache = None
        self._snaps = None
        self.user_dims = []
        self._m_first = None
        self._hot_dim = None
        self._place_buttons()
        # 구멍이 아주 많으면 번호 글씨는 처음에 숨긴다 (저장한 설정은 그대로)
        many = dims is not None and len(dims.holes) > self.MANY_HOLES
        want = self.settings.value("flat_show_holes", "true") == "true" if self.settings else True
        self.set_show("holes", want and not many, remember=False)
        self.holes_auto_hidden = want and many
        self.fit()

    def set_excluded(self, on):
        self.excluded = on
        self.update()

    def _fill_shape(self):
        """색칠할 모양: 닫힌 외곽이면 (외곽 − 구멍) 경로, 끊긴 외곽이면 격자 그림."""
        if self._fill_cache is not None:
            return self._fill_cache
        from . import metrics as mt
        from .nesting import NestPart, _rasterize
        r = self.result
        lps = sorted(mt.loops(r.entities), key=mt.polygon_area, reverse=True)
        if lps and mt._encloses(lps[0], r.bbox):
            self._fill_cache = ("path", lps)
        else:
            try:
                part = NestPart.from_result("", r)
                x0, y0, x1, y1 = r.bbox
                res = max(x1 - x0, y1 - y0) / 700 or 1.0
                m, origin = _rasterize(part, 0, res, conservative=False)
                self._fill_cache = ("mask", (m, origin, res))
            except Exception:
                self._fill_cache = ("none", None)
        return self._fill_cache

    def _paint_fill(self, p, tf):
        kind, data = self._fill_shape()
        col = QColor(120, 120, 120, 90) if self.excluded else self.fill_color
        if kind == "path":
            path = QPainterPath()
            path.setFillRule(Qt.OddEvenFill)
            from PySide6.QtGui import QPolygonF
            for lp in data:
                path.addPolygon(QPolygonF([tf.pt(q) for q in lp]))
                path.closeSubpath()
            p.fillPath(path, col)
        elif kind == "mask":
            from PySide6.QtGui import QImage
            m, (ox, oy), res = data
            h, w = m.shape
            rgba = np.zeros((h, w, 4), np.uint8)
            rgba[m] = (col.red(), col.green(), col.blue(), col.alpha())
            rgba = np.ascontiguousarray(rgba[::-1])          # 그림은 위가 +y
            img = QImage(rgba.data, w, h, 4 * w, QImage.Format_RGBA8888).copy()
            tl = tf.pt((ox, oy + h * res))
            p.drawImage(QRectF(tl.x(), tl.y(), w * res * tf.scale, h * res * tf.scale), img)

    def contextMenuEvent(self, ev):
        if self.result is None:
            return
        from PySide6.QtWidgets import QColorDialog, QMenu
        m = QMenu(self)
        hot = self._dim_at(QPointF(ev.pos()))
        if hot is not None:
            from .drawing import dim_text
            a_, b_ = self.user_dims[hot][0], self.user_dims[hot][1]
            m.addAction(f"이 치수 지우기  ({dim_text(a_, b_).split('  ')[0]})", lambda: self.delete_dim(hot))
            m.addSeparator()
        a = m.addAction("색칠")
        a.setCheckable(True)
        a.setChecked(self.fill_on)
        a.toggled.connect(self._set_fill)

        def pick():
            c = QColorDialog.getColor(self.fill_color, self, "전개도 색",
                                      QColorDialog.ShowAlphaChannel)
            if c.isValid():
                self.fill_color = c
                if self.settings:
                    self.settings.setValue("flat_fill_color", c.name(QColor.HexArgb))
                self._set_fill(True)

        m.addAction("색 바꾸기…", pick)
        m.addSeparator()
        for key, label, tip in self.TOGGLES:
            t = m.addAction(f"{tip}")
            t.setCheckable(True)
            t.setChecked(self.show[key])
            t.toggled.connect(lambda on, k=key: self.set_show(k, on))
        m.addSeparator()
        md = m.addAction("치수 찍기")
        md.setCheckable(True)
        md.setChecked(self.measure)
        md.toggled.connect(self.set_measure)
        u = m.addAction("마지막 찍은 치수 지우기  (Ctrl+Z)", self.undo_dim)
        u.setEnabled(bool(self.user_dims))
        c = m.addAction(f"찍은 치수 모두 지우기 ({len(self.user_dims)}개)", self.clear_dims)
        c.setEnabled(bool(self.user_dims))
        m.addSeparator()
        if self.result is not None and self.result.forming is not None:
            m.addAction("성형 한계도 (FLD) 보기…", self.fldRequested.emit)
        m.addAction("이 부품만 STEP 으로 저장…", self.exportRequested.emit)
        x = m.addAction("이 부품 제외 (전체 계산·철판 배치에서 뺌)")
        x.setCheckable(True)
        x.setChecked(self.excluded)
        x.toggled.connect(self.excludeToggled.emit)
        m.addSeparator()
        m.addAction("맞춤", self.fit)
        m.exec(ev.globalPos())

    def _set_fill(self, on):
        self.fill_on = on
        if self.settings:
            self.settings.setValue("flat_fill", "true" if on else "false")
        self.update()

    def set_show_dims(self, on):
        self.show_dims = on
        self.fit()

    def fit(self):
        if self.result is None:
            self.update()
            return
        x0, y0, x1, y1 = self.result.bbox
        w, h = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
        # 치수선과 요약 상자 자리를 남긴다
        room = 0.70 if self.show_dims else 0.85
        self.scale = room * min(self.width() / w, self.height() / h)
        self.offset = QPointF(self.width() / 2 - self.scale * (x0 + x1) / 2,
                              self.height() / 2 + self.scale * (y0 + y1) / 2)
        self.update()

    def resizeEvent(self, ev):
        self.fit()
        self._place_buttons()
        super().resizeEvent(ev)

    def _pt(self, p):
        return QPointF(self.offset.x() + self.scale * p[0], self.offset.y() - self.scale * p[1])

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), BG)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.result
        if r is None:
            p.setPen(QColor(150, 150, 150))
            p.drawText(self.rect(), Qt.AlignCenter,
                       "STEP 파일을 열거나 이 창에 끌어다 놓으세요")
            return

        tf = FlatTransform(self.scale, self.offset.x(), self.offset.y())
        f = QFont(self.font())
        f.setPointSize(9)
        p.setFont(f)
        if self.fill_on and r.forming is None:
            self._paint_fill(p, tf)
        paint_flat(p, r, tf, DARK, labels=self.show["bends"])
        if self.excluded:
            fx = QFont(self.font())
            fx.setPointSize(16)
            fx.setBold(True)
            p.setFont(fx)
            p.setPen(QColor(230, 120, 60))
            p.drawText(self.rect().adjusted(0, 0, 0, -30), Qt.AlignHCenter | Qt.AlignBottom,
                       "제외한 부품 (전체 계산·철판 배치에서 빠짐)")
            p.setFont(f)
        if r.forming is not None:
            paint_legend(p, QRectF(self.width() - 280, self.height() - 50, 260, 12), DARK)

        p.setPen(QColor(150, 150, 150))
        p.drawText(8, 18, r.settings_text)
        if self.show_dims and self.dims is not None:
            paint_dimensions(p, r, tf, DARK, self.dims, chains_on=self.show["chain"],
                             holes_on=self.show["holes"])
        if self.show["summary"] and self.dims is not None:
            paint_summary(p, self.dims.summary_lines(), 8, 26, DARK)
        if self.user_dims or self.measure:
            from .drawing import paint_user_dims
            prev = None
            if self.measure and self._m_first is not None and self._hover is not None:
                prev = (self._m_first, self._constrained(self._m_first, self._hover[0], self._shift))
            elif self.measure and self._m_first is None and getattr(self, "_hover_ent", None) is not None:
                prev = self._hover_ent                 # 커서 아래 선 · 구멍 미리 보기 (누르면 찍힘)
            paint_user_dims(p, self.user_dims, tf, DARK, preview=prev, hot=self._hot_dim)
            if self.measure and self._hover is not None:
                q = tf.pt(self._hover[0])
                p.setPen(QPen(QColor(255, 230, 0) if self._hover[1] else QColor(255, 120, 200), 1.5))
                p.setBrush(Qt.NoBrush)
                if self._hover[1]:
                    p.drawRect(QRectF(q.x() - 5, q.y() - 5, 10, 10))
                else:
                    p.drawLine(QPointF(q.x() - 6, q.y()), QPointF(q.x() + 6, q.y()))
                    p.drawLine(QPointF(q.x(), q.y() - 6), QPointF(q.x(), q.y() + 6))
            if self.measure:
                p.setPen(QColor(255, 150, 210))
                p.drawText(self.rect().adjusted(0, 0, -8, -24), Qt.AlignRight | Qt.AlignBottom,
                           "치수 찍기: 선·구멍을 누르면 바로 길이·Ø, 두 점을 누르면 거리 (노란 네모 = 끝점·중심에 붙음) · "
                           "Shift 수평/수직 · Esc 취소 · Ctrl+Z 지우기")
        if self.holes_auto_hidden and self.dims is not None:
            p.setPen(QColor(220, 170, 80))
            p.drawText(self.rect().adjusted(0, 34, -8, 0), Qt.AlignRight | Qt.AlignTop,
                       f"구멍 {len(self.dims.holes)}개 — 번호·지름은 [구멍] 을 눌러 보기")
        p.setPen(QColor(150, 150, 150))
        p.drawText(8, self.height() - 8, "휠로 확대 · 끌어서 이동 · 두 번 눌러 맞춤 · 오른쪽 단추: 색칠 · 제외")

    def mousePressEvent(self, ev):
        self._drag = ev.position() if ev.button() == Qt.LeftButton else None
        self._press = ev.position() if ev.button() == Qt.LeftButton else None

    def mouseMoveEvent(self, ev):
        self._shift = bool(ev.modifiers() & Qt.ShiftModifier)
        if self.user_dims and self._drag is None:
            hot = self._dim_at(ev.position())
            if hot != self._hot_dim:
                self._hot_dim = hot
                self.update()
        if self.measure and self.result is not None:
            self._hover = self._snap(ev.position())
            self._hover_ent = None if (self._hover[1] or self._m_first is not None) else self._pick(ev.position())
            self.update()
        if self._drag is None:
            return
        self.offset += ev.position() - self._drag
        self._drag = ev.position()
        self.update()

    def mouseReleaseEvent(self, ev):
        clicked = self._press is not None and \
            (ev.position() - self._press).manhattanLength() < 4
        self._drag = None
        self._press = None
        if clicked and self.measure and self.result is not None:
            self._measure_click(ev.position(), bool(ev.modifiers() & Qt.ShiftModifier))

    def mouseDoubleClickEvent(self, _):
        if not self.measure:          # 치수 찍는 중에는 두 번 누름이 점 찍기와 겹치므로 맞춤 안 함
            self.fit()

    def wheelEvent(self, ev):
        k = 1.15 ** (ev.angleDelta().y() / 120)
        pos = ev.position()
        self.offset = pos + (self.offset - pos) * k
        self.scale *= k
        self.update()


# ---------------------------------------------------------------- 주 화면

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME}  v{__version__}  —  {company.MAKER}")
        self.resize(1300, 820)
        self.setAcceptDrops(True)
        self.settings = QSettings("Hanil", "SheetUnfold")

        self.model = None
        self.result = None
        self.record_id = None
        self.history = History(self.settings.value("history_dir") or None)
        from . import dxf2d
        dxf2d.USER_CONVERTER = self.settings.value("dwg_converter", "") or ""
        from . import cadconvert
        cadconvert.USER_COMMAND = self.settings.value("cad_converter_cmd", "") or ""
        from . import blenderbridge
        blenderbridge.USER_BLENDER = self.settings.value("blender_exe", "") or ""
        from . import fieldcraftbridge, serpbridge
        fieldcraftbridge.USER_CLI = self.settings.value("fieldcraft_cli", "") or ""
        serpbridge.USER_SERP = self.settings.value("serp3d_exe", "") or ""
        if not edition.unfold_only():
            from . import calibration, flcdata
            calibration.load(self.history.calib)    # 실적 보정 계수 (전체판)
            flcdata.load(self.settings)             # 재질별 실측 FLC

        self._build_toolbar()

        # 그래픽 카드(OpenGL)를 쓸 수 있으면 3D 를 그래픽 카드로 그린다 (큰 조립품도 부드럽게).
        self.use_gl = self.settings.value("use_gl", "true") == "true" and gl_available()
        if self.use_gl:
            self.model_view = GLView(balloons=False, hint="끌어서 돌리기 · 오른쪽 끌기 이동 · 휠로 확대 · 두 번 눌러 크게 보기")
            self.assembly_view = GLView(
                hint="부품·번호를 누르면 그 부품 · 오른쪽 단추: 숨기기 메뉴 · 왼쪽 끌기 돌리기 · "
                     "오른쪽 끌기 이동 · 휠 확대 · 두 번 눌러 크게 보기")
        else:
            self.model_view = ModelView()
            self.assembly_view = AssemblyView()
        self.assembly_view.partClicked.connect(self.select_part)
        self.part_list = QListWidget()
        self.part_list.currentRowChanged.connect(
            lambda row: row >= 0 and row != self.solid_box.currentIndex() and self.select_part(row))
        from PySide6.QtWidgets import QAbstractItemView
        self.part_list.setSelectionMode(QAbstractItemView.ExtendedSelection)      # Ctrl · Shift 로 여럿 골라 한꺼번에 제외
        self.part_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.part_list.customContextMenuRequested.connect(self._part_menu)
        # 오른쪽 단추는 부품을 바꾸지 않고 (전개가 돌아 메뉴가 묻히지 않게) 메뉴만 띄운다
        self.part_list.viewport().installEventFilter(self)
        self.part_list.setToolTip("오른쪽 단추: 제외 · 다시 포함 · 숨기기 · 이것만 보기 (Ctrl · Shift 로 여럿 고름)")
        if hasattr(self.assembly_view, "hide_part"):
            self.assembly_view.hiddenChanged.connect(self._mark_hidden)
            self.assembly_view.exportRequested.connect(self.export_part_step)
        side = QWidget()
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(self.part_list, 1)
        row = QHBoxLayout()
        self.calc_all_btn = QPushButton("전체 계산")
        self.calc_all_btn.setToolTip("모든 부품을 전개해 두께·면적·무게를 구하고 두께별로 합칩니다")
        self.calc_all_btn.clicked.connect(self.calc_all)
        self.calc_xlsx_btn = QPushButton("엑셀로")
        self.calc_xlsx_btn.clicked.connect(self.save_assembly_xlsx)
        self.calc_xlsx_btn.setEnabled(False)
        row.addWidget(self.calc_all_btn)
        row.addWidget(self.calc_xlsx_btn)
        sl.addLayout(row)
        self.all_balloons_box = QCheckBox("번호 모두 보기")
        self.all_balloons_box.setToolTip("끄면 고른 부품 번호만 보입니다 (부품이 많을 때)")
        self.all_balloons_box.toggled.connect(self._balloons_toggled)
        self.hide_balloons_box = QCheckBox("번호 숨기기")
        self.hide_balloons_box.setToolTip("조립품 그림의 번호 풍선을 모두 숨깁니다")
        self.hide_balloons_box.toggled.connect(self._hide_balloons)
        nb = QHBoxLayout()
        nb.addWidget(self.all_balloons_box)
        nb.addWidget(self.hide_balloons_box)
        sl.addLayout(nb)
        if hasattr(self.assembly_view, "btn_num"):     # 3D 화면 위 [번호] 단추와 같이 움직임
            self.assembly_view.btn_num.toggled.connect(lambda on: self.hide_balloons_box.setChecked(not on))
        self.assy_summary = QLabel("[전체 계산] 을 누르면 모든 부품의\n두께·면적·무게 합계가 나옵니다.")
        self.assy_summary.setWordWrap(True)
        self.assy_summary.setTextInteractionFlags(Qt.TextSelectableByMouse)
        sl.addWidget(self.assy_summary)
        side.setMaximumWidth(320)
        self.assy_parts_result = None
        assy = QSplitter(Qt.Horizontal)
        assy.addWidget(self.assembly_view)
        assy.addWidget(side)
        assy.setSizes([520, 260])
        self.left_tabs = QTabWidget()
        self.left_tabs.addTab(self.model_view, "부품 3D")
        self.left_tabs.addTab(assy, "조립품 전체 (번호)")
        self.flat_view = FlatView(self.settings)
        self.flat_view.excludeToggled.connect(self._exclude_current)
        self.flat_view.exportRequested.connect(lambda: self.export_part_step())
        self.flat_view.fldRequested.connect(self.show_fld)
        self.excluded = set()          # 전체 계산·철판 배치에서 뺄 부품 번호 (0부터)
        views = QSplitter(Qt.Horizontal)
        self.views_split = views
        self._big = None              # 3D 크게 보기 창
        for v in (self.model_view, self.assembly_view):
            if hasattr(v, "enlargeRequested"):
                v.enlargeRequested.connect(self.toggle_big_3d)
        views.addWidget(self.left_tabs)
        views.addWidget(self.flat_view)
        views.setSizes([620, 700])

        self.table = QTableWidget(0, len(TABLE_COLUMNS))
        self.table.setHorizontalHeaderLabels(TABLE_COLUMNS)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)

        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
        self.info.linkActivated.connect(lambda link: self.show_fld() if link == "fld" else
                                        self.show_formsim() if link == "sim" and not edition.unfold_only() else None)

        bottom = QWidget()
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(6, 0, 6, 6)
        self.bend_panel = BendPanel(self.settings)
        self.bend_panel.changed.connect(self.run_unfold)
        self.dim_table = QTableWidget(0, 2)
        self.dim_table.setHorizontalHeaderLabels(["항목", "값 (mm)"])
        self.dim_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.dim_table.horizontalHeader().setStretchLastSection(True)
        self.dim_table.verticalHeader().setVisible(False)
        self.dim_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.bottom_tabs = QTabWidget()
        self.bottom_tabs.addTab(self.dim_table, "치수 · 면적")
        self.bottom_tabs.addTab(self.table, "절곡")
        bl.addWidget(self.bottom_tabs, 5)
        bl.addWidget(self.bend_panel, 0)
        bl.addWidget(self.info, 2)

        split = QSplitter(Qt.Vertical)
        split.addWidget(views)
        split.addWidget(bottom)
        split.setSizes([540, 280])
        self.setCentralWidget(split)

        self._set_info("STEP 파일을 여세요. (솔리드웍스·NX·CATIA 에서 STEP 으로 저장)")
        # 상태 표시줄 오른쪽에 늘 버전을 보인다
        ver = QLabel(f"버전 {version_text(long=True)}")
        ver.setStyleSheet("color: #888; padding-right: 8px;")
        from PySide6.QtGui import QPixmap
        brand = QPushButton(QIcon(QPixmap.fromImage(company.logo_image(36))), " " + company.MAKER)
        brand.setIconSize(QPixmap.fromImage(company.logo_image(18)).size())
        brand.setFlat(True)
        brand.setCursor(Qt.PointingHandCursor)
        brand.setToolTip(f"회사 홈페이지 열기  {company.HOMEPAGE}")
        brand.setStyleSheet("QPushButton{color:#555; font-weight:bold; border:none; padding:0 6px;}"
                            "QPushButton:hover{color:#1f4e8c; text-decoration:underline;}")
        brand.clicked.connect(company.open_homepage)
        self.statusBar().addPermanentWidget(brand)
        self.statusBar().addPermanentWidget(ver)
        self._update_actions()

    # ---- 화면 구성

    def _build_toolbar(self):
        tb = QToolBar("작업 줄")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextOnly)

        self.act_open = QAction("열기", self, shortcut="Ctrl+O", triggered=self.open_dialog)
        self.act_open.setToolTip("3D 도면 (STEP·IGES) 또는 2D 도면 (DXF·DWG — 블랭크 윤곽을 평판으로)")
        self.act_cad_conv = QAction("CAD 변환기 설정 (CATIA · 솔리드웍스 …)", self, triggered=self.pick_cad_converter)
        self.act_cad_conv.setToolTip("CATPart · sldprt 같은 CAD 고유 형식을 STEP 으로 바꾸는 명령 — 비워 두면 이 PC 에 깔린 CATIA · 솔리드웍스 · "
                                     "인벤터를 자동으로 씀")
        self.act_blender = QAction("Blender 위치 설정 (.blend · FBX 열기)", self, triggered=self.pick_blender)
        self.act_blender.setToolTip("Blender 파일 · FBX · DAE · USD 는 이 PC 의 Blender 로 메시를 뽑아 연다 — 보통은 저절로 찾고, 못 찾을 때만 고르면 됨")
        self.act_dwg_conv = QAction("DWG 변환기 위치", self, triggered=self.pick_dwg_converter)
        self.act_dwg_conv.setToolTip("DWG 를 여는 무료 ODA File Converter (ODAFileConverter.exe) 가 기본 폴더가 아닌 곳에 있을 때")
        self.act_save = QAction("전개도 저장 (DXF·DWG·STEP)", self, shortcut="Ctrl+S", triggered=self.save_dxf)
        self.act_batch = QAction("여러 파일 한꺼번에", self, triggered=self.batch)
        self.act_help = QAction("도움말", self, triggered=self.show_help)
        self.act_setup = QAction("설치 · 설정 안내 (받을 프로그램)", self, triggered=self.show_setup_guide)
        self.act_setup.setToolTip("같이 쓰는 무료 프로그램 (FieldCraft · Serpentine3D · Blender · ODA File Converter) 받는 곳과 위치 지정법, "
                                  "지금 PC 에서 찾았는지, 문의 메일")
        self.act_about = QAction("프로그램 정보", self, triggered=self.show_about)
        self.act_about.setToolTip("제작사 · 버전 · 저작권")
        self.act_update = QAction("업데이트 확인", self, triggered=lambda: self.check_update(manual=True))
        self.act_update.setToolTip("서버의 최신 버전을 확인해 받아 설치 (켤 때마다 자동으로도 확인)")
        self.act_die_cost = QAction("금형비 계산", self, shortcut="Ctrl+Shift+K", triggered=self.show_die_cost)
        self.act_die_cost.setToolTip("지금 부품의 금형비: 자동 공정 설계 → 금형 형식·공정수 → 설계·강재(또는 주물)·인서트·"
                                     "가공·표준 부품·조립·트라이 — 큰 금형은 주물(FC300·FCD)로 자동 계산")
        self.act_pdf = QAction("보고서 PDF", self, triggered=lambda: self.save_report("pdf"))
        self.act_xlsx = QAction("보고서 엑셀", self, triggered=lambda: self.save_report("xlsx"))
        self.act_history = QAction("전개 기록", self, shortcut="Ctrl+H", triggered=self.show_history)
        self.act_assy = QAction("조립도 PDF", self, triggered=self.save_assembly_pdf)
        self.act_nest = QAction("철판 배치", self, shortcut="Ctrl+N", triggered=self.show_nesting)
        self.act_bom = QAction("BOM", self, shortcut="Ctrl+B", triggered=self.save_bom)
        self.act_laser = QAction("레이저·절곡·용접 견적", self, shortcut="Ctrl+L", triggered=self.show_laser_price)
        self.act_laser.setToolTip("부품마다 레이저 절단 · 절곡 단가 (재료 포함 · 제외) + 조립품 용접선을 찾아 용접 견적, 엑셀")
        self.act_quote = QAction("견적", self, shortcut="Ctrl+E", triggered=self.show_quote)
        self.act_quote.setToolTip("도면(3D)으로 공정수·재료비·가공비·부자재를 계산해 견적서 초안 (엑셀·PDF)")
        self.act_die = QAction("금형 검토", self, shortcut="Ctrl+K", triggered=self.show_die)
        self.act_fea = QAction("강도 · 진동 · 열 해석", self, shortcut="Ctrl+Shift+M", triggered=self.show_fea)
        self.act_fea.setToolTip("지금 부품을 유한요소로 푼다 — 정적 강도 · 소성 · 고유 진동수 · 좌굴 · 조화 · 랜덤 진동 · 열전도 · 열응력 · 과도 · 낙하 충격 "
                                "(오픈소스 FieldCraft 로, 이 PC 에서) — "
                                "구멍 · 바닥 면 고정, 하중 면 · 크기 · 방향을 골라 실행. 그림: von Mises · 변위 · 안전율 · 단면")
        self.act_fieldcraft = QAction("FieldCraft 위치 설정 (강도 해석)", self, triggered=self.pick_fieldcraft)
        self.act_fieldcraft.setToolTip("강도 해석은 무료 오픈소스 FieldCraft (fieldcraft-cli.exe) 로 푼다 — 보통은 저절로 찾고, 못 찾을 때만 고르면 됨")
        self.act_serp = QAction("Serpentine3D 위치 설정 (Rhino · SketchUp 열기)", self, triggered=self.pick_serp)
        self.act_serp.setToolTip("Rhino .3dm · SketchUp .skp (ModraUp 포함) 는 이 PC 의 Serpentine3D (오픈소스) 로 STEP 을 만들어 연다")
        self.act_sim = QAction("성형 해석", self, shortcut="Ctrl+M", triggered=self.show_formsim)
        self.act_sim.setToolTip("제품 3D 위에 성형성 존(파단·위험·얇아짐·주름)·두께·변형률, 성형 한계도, "
                                "절곡 균열·스프링백, 프레스 하중 — 엑셀·PDF")
        self.act_process = QAction("금형 공정", self, shortcut="Ctrl+J", triggered=lambda: self.show_die(4))
        self.act_process.setToolTip("3D 를 보고 문헌 규칙으로 금형 형식·공정 순서를 자동으로 "
                                    "순차 금형 스트립 공정도 — PDF·DXF")
        self.act_die.setToolTip("지금 부품의 전단·굽힘 하중, 클리어런스, 스프링백, 설계 규칙, "
                                "스트립 배치, 원통 드로잉 공정 (프레스 금형 교재 계산)")
        self.act_bom.setToolTip("부품표: 같은 부품끼리 묶어 품번·수량·재질·두께·전개 크기·무게 (엑셀·PDF)")
        self.act_zip = QAction("ZIP 만들기", self, triggered=self.make_zip)
        self.act_zip.setToolTip("지금 연 3D 파일을 압축(.zip) 해서 보내기 쉽게 만듭니다")
        self.act_nest.setToolTip("전개한 부품을 1219 × 2438 같은 철판 위에 늘어놓아 필요한 장 수를 셉니다")
        self.act_part_pkg = QAction("부품 한 번에 분석", self, shortcut="Ctrl+Shift+P", triggered=self.show_part_package)
        self.act_part_pkg.setToolTip("도면에서 부품 하나를 골라 전개 · 성형 해석 · 금형 검토·공정 설계·공정도 · 금형 견적 · "
                                     "원가계산서 · 생산 계획 · 품질 문서를 한 폴더에 (첫 장 한 쪽 요약)")
        self.act_prod = QAction("생산 견적", self, triggered=lambda: self.show_quote(tab="생산 견적"))
        self.act_prod.setToolTip("받은 수량을 우리 설비로 만들 수 있나: 기계별 부하율·필요 대수, 인원, 사이클타임·하루 생산량, "
                                 "코일·소재 소요, 금형 제작 → 양산 일정 (간트)")
        self.act_costsheet = QAction("원가계산서", self, triggered=lambda: self.show_quote(tab="원가계산서"))
        self.act_costsheet.setToolTip("현대·기아 외주원가 구조 원가계산서 (투입 중량·스크랩 회수·재료관리비·노무비·경비·불량비·관리비·이윤·포장운반·금형 상각), "
                                      "수량별 단가표, 연차별 단가 인하, 철강 시세 민감도")
        self.act_items = QAction("아이템 대장", self, shortcut="Ctrl+I", triggered=self.show_items)
        self.act_items.setToolTip("받은 아이템 (견적 요청): 고객·차종·품번·도면 Rev·연간 수량·양산 시기·견적 마감·상태, "
                                  "견적 리비전 비교, 수주율")
        self.act_quality = QAction("품질 문서", self, triggered=lambda: self.show_quote(tab="품질 문서"))
        self.act_quality.setToolTip("수주 후 양산 승인 (PPAP) 초안: 공정 흐름도 (PFD) · PFMEA (AIAG-VDA AP) · 관리계획서")
        self.act_inspect = QAction("검사 성적서", self, shortcut="Ctrl+Shift+I", triggered=self.show_inspection)
        self.act_inspect.setToolTip("도면 치수·보통 공차 (JIS B 0408 · ISO 2768) 로 검사 항목 → 측정값 넣어 합격·불합격, "
                                    "Cp·Cpk, 초도품 (ISIR)·정기·출하 성적서 엑셀·PDF (회차마다 시트로 이력)")
        self.act_calib = QAction("실적 보정", self, triggered=self.show_calibration)
        self.act_calib.setToolTip("시험 타발·양산에서 잰 스프링백·두께·프레스 하중·공정 시간·금형비를 예측과 견줘 "
                                  "보정 계수를 맞추고 다음 계산부터 곱함")
        self.act_doc_log = QAction("견적·금형 기록", self, triggered=self.show_doc_log)
        self.act_doc_log.setToolTip("저장한 생산 견적서·금형 견적서·금형 검토 기록 (찾기·메모·엑셀)")
        self.act_quit = QAction("끝내기", self, triggered=self.close)
        self.act_package = QAction("전체 분석", self, shortcut="Ctrl+Shift+A", triggered=lambda: self.show_quote(True))
        self.act_package.setToolTip("3D 조립품 → 부품 분리 → 전개 → 자재비 → 부품별 공정도 → 생산 견적 → 금형 견적을 "
                                    "한 폴더에 (견적 창에서 수량을 넣고 [전체 분석])")
        tb.setObjectName("작업 줄")
        self._build_ribbon()
        self.addToolBarBreak()
        self.addToolBar(tb)
        tb.addWidget(QLabel("  전개 방식 "))
        self.mode_box = QComboBox()
        for key, name in MODE_NAMES.items():
            self.mode_box.addItem(name, key)
        i = self.mode_box.findData(self.settings.value("mode", AUTO))
        self.mode_box.setCurrentIndex(max(0, i))
        self.mode_box.setToolTip("자동: 평면·원통·원뿔로만 된 판금은 정확 전개,\n"
                                 "자동차 부품처럼 자유곡면이 있으면 성형품 근사 전개")
        self.mode_box.currentIndexChanged.connect(self._mode_changed)
        tb.addWidget(self.mode_box)

        tb.addWidget(QLabel(" 부품 "))
        self.solid_box = QComboBox()
        self.solid_box.setMinimumWidth(240)
        self.solid_box.setMaxVisibleItems(25)
        self.solid_box.currentIndexChanged.connect(lambda _: self.run_unfold())
        tb.addWidget(self.solid_box)

        tb.addWidget(QLabel("  두께 "))
        self.t_auto = QCheckBox("자동")
        self.t_auto.setChecked(True)
        self.t_auto.toggled.connect(self._thickness_mode)
        tb.addWidget(self.t_auto)
        self.t_spin = QDoubleSpinBox()
        self.t_spin.setRange(0.01, 100.0)
        self.t_spin.setDecimals(3)
        self.t_spin.setSuffix(" mm")
        self.t_spin.setEnabled(False)
        self.t_spin.editingFinished.connect(self.run_unfold)
        tb.addWidget(self.t_spin)

        self.laser_btn = QPushButton("원가 계산하기")
        self.laser_btn.setToolTip("지금 전개한 부품 하나: 레이저 + 절곡기로 만들지, 프레스 금형으로 만들지 자동 판정 (성형면 · 수량 · 크기) 하고 "
                                  "그 원가 — 레이저 절단 · 절곡 · 재료 또는 프레스 공정 · 재료 · 금형비 (두 공법 비교, 손익 분기 수량)")
        self.laser_btn.setEnabled(False)
        self.laser_btn.clicked.connect(self.show_auto_cost)
        tb.addWidget(self.laser_btn)
        self.notes_box = QCheckBox("DXF 에 절곡 글씨 넣기")
        self.notes_box.setChecked(self.settings.value("notes", "true") == "true")
        self.dims_box = QCheckBox("치수")
        self.dims_box.setToolTip("전개도에 기본 치수(전체·절곡선 위치·구멍)와 두께·면적 요약을 표시하고\n"
                                 "DXF 의 DIM 레이어에도 넣습니다")
        self.dims_box.setChecked(self.settings.value("dims_on", "true") == "true")
        self.dims_box.toggled.connect(self._dims_toggled)
        tb.addWidget(self.dims_box)
        self.gl_box = QCheckBox("그래픽 가속")
        self.gl_box.setToolTip("3D 를 그래픽 카드(OpenGL)로 그립니다. 큰 조립품이 훨씬 빠릅니다.\n"
                               "화면이 깨지거나 원격 데스크톱이면 끄세요 (다시 시작하면 적용).")
        self.gl_box.setChecked(self.settings.value("use_gl", "true") == "true")
        self.gl_box.toggled.connect(self._gl_toggled)
        self.history_box = QCheckBox("전개 기록 남기기")
        self.history_box.setToolTip("전개한 부품의 수치와 DXF 사본을 자동으로 쌓아 둡니다.\n"
                                    "같은 날 같은 부품을 다시 전개하면 최신 값으로 갱신합니다.")
        self.history_box.setChecked(self.settings.value("history_on", "true") == "true")
        self.history_box.toggled.connect(
            lambda on: self.settings.setValue("history_on", "true" if on else "false"))
        self._fill_ribbon_options()

    # ---- 큰 분류 (리본): 파일 · 전개 · 네스팅 · BOM · 금형 · 견적 · 기록 · 설정·도움말
    CATEGORIES = [
        ("파일", "3D 도면(STEP·IGES·STL …)을 열고, 여러 파일을 한꺼번에 전개하거나 압축합니다."),
        ("전개", "판금 정확 전개 · 성형품 근사 전개 → 전개도 DXF, 보고서, 조립도 · 제품 성형 해석"),
        ("네스팅", "전개한 부품을 철판(1219 × 2438 등)에 늘어놓아 장 수·사용률을 셉니다."),
        ("BOM", "같은 부품끼리 묶은 부품표(다단계 BOM), 도면 PDF 와 맞춘 AI BOM"),
        ("금형", "하중·클리어런스·스프링백·설계 규칙, 자동 공정 설계, 금형 공정도"),
        ("견적", "아이템 대장 → 원가·견적서 → 생산 견적 (설비 부하·인원·일정) · 원가계산서 · 금형 견적서"),
        ("해석", "강도 · 진동 · 열 해석 (정적 · 소성 · 고유 진동수 · 좌굴 · 조화 · 랜덤 진동 · 열 · 과도 · 낙하, FieldCraft 유한요소) · "
                 "제품 성형 해석 (성형성 · 두께 · 스프링백) · 검사 성적서"),
        ("품질", "성형 해석, 수주 후 양산 승인 문서 초안 — 공정 흐름도 · PFMEA · 관리계획서"),
        ("기록", "전개 기록, 견적·금형 기록 — 찾기·메모·엑셀로 내보내기"),
        ("설정·도움말", "그래픽 가속, 도움말·바뀐 것"),
    ]

    def _build_ribbon(self):
        from PySide6.QtWidgets import QMenuBar, QTabWidget
        groups = {
            "파일": [self.act_open, self.act_part_pkg, self.act_package, self.act_batch, self.act_zip],
            "전개": [self.act_save, self.act_pdf, self.act_xlsx, self.act_laser, self.act_sim, self.act_assy],
            "네스팅": [self.act_nest],
            "BOM": [self.act_bom],
            "금형": [self.act_part_pkg, self.act_sim, self.act_die, self.act_process, self.act_die_cost],
            "견적": [self.act_laser, self.act_items, self.act_part_pkg, self.act_package, self.act_quote, self.act_prod, self.act_costsheet,
                   self.act_die_cost, self.act_doc_log],
            "해석": [self.act_fea, self.act_sim, self.act_die, self.act_inspect, self.act_fieldcraft],
            "품질": [self.act_sim, self.act_quality, self.act_inspect],
            "기록": [self.act_history, self.act_doc_log, self.act_items, self.act_calib],
            "설정·도움말": [self.act_help, self.act_setup, self.act_cad_conv, self.act_blender, self.act_serp, self.act_fieldcraft,
                       self.act_dwg_conv, self.act_update, self.act_about],
        }
        if edition.unfold_only():                    # 전개 전용판: 전개에 쓰는 것만
            groups = {
                "파일": [self.act_open, self.act_batch, self.act_zip],
                "전개": [self.act_save, self.act_pdf, self.act_xlsx, self.act_laser, self.act_assy],
                "해석": [self.act_fea, self.act_fieldcraft],
                "기록": [self.act_history],
                "설정·도움말": [self.act_help, self.act_setup, self.act_cad_conv, self.act_blender, self.act_serp, self.act_fieldcraft,
                           self.act_dwg_conv, self.act_update, self.act_about],
            }
        self.ribbon = QTabWidget()
        self.ribbon.setDocumentMode(True)
        self.ribbon.setStyleSheet("QTabBar::tab { padding: 5px 16px; font-weight: bold; }"
                                  "QToolButton { padding: 3px 10px; }")
        self.ribbon_bars = {}
        menubar = QMenuBar(self)
        for name, hint in self.CATEGORIES:
            if name not in groups:
                continue
            if edition.unfold_only():
                hint = hint.replace(" · 제품 성형 해석", "")
                if name == "해석":
                    hint = "강도 · 진동 · 열 해석 — 정적 · 소성 · 고유 진동수 · 좌굴 · 조화 · 랜덤 진동 · 열 · 과도 · 낙하 충격 (오픈소스 FieldCraft 유한요소, 이 PC 에서)"
            bar = QToolBar()
            bar.setToolButtonStyle(Qt.ToolButtonTextOnly)
            for act in groups[name]:
                bar.addAction(act)
            self.ribbon_bars[name] = bar
            page = QWidget()
            lay = QHBoxLayout(page)
            lay.setContentsMargins(4, 0, 4, 2)
            lay.addWidget(bar)
            lay.addStretch(1)
            tip = QLabel(hint)
            tip.setStyleSheet("color:#888")
            lay.addWidget(tip)
            self.ribbon.addTab(page, name)
            menu = menubar.addMenu(name)
            for act in groups[name]:
                menu.addAction(act)
            if name == "파일":
                menu.addSeparator()
                menu.addAction(self.act_quit)
        self.setMenuBar(menubar)
        for acts in groups.values():                 # 단축키는 어느 분류를 보고 있어도
            for act in acts:
                if act not in self.actions():
                    self.addAction(act)
        # 분류 탭 오른쪽 끝에 늘 제작사 (어느 탭을 보고 있어도)
        corner = QPushButton(QIcon(QPixmap.fromImage(company.logo_image(40))), "  " + company.MAKER)
        corner.setIconSize(QPixmap.fromImage(company.logo_image(20)).size())
        corner.setFlat(True)
        corner.setCursor(Qt.PointingHandCursor)
        corner.setToolTip(f"{company.NAME} — 프로그램 정보")
        corner.setStyleSheet("QPushButton{color:#1f4e8c; font-weight:bold; font-size:13px; border:none; padding:2px 10px;}"
                             "QPushButton:hover{text-decoration:underline;}")
        corner.clicked.connect(self.show_about)
        self.ribbon.setCornerWidget(corner, Qt.TopRightCorner)
        self.ribbon.setCurrentIndex(min(int(self.settings.value("ribbon_tab", 1)), self.ribbon.count() - 1))
        self.ribbon.currentChanged.connect(lambda i: self.settings.setValue("ribbon_tab", i))
        holder = QToolBar("분류")
        holder.setObjectName("분류")
        holder.setMovable(False)
        holder.addWidget(self.ribbon)
        self.addToolBar(holder)

    def _fill_ribbon_options(self):
        """분류에 맞는 설정 상자: 전개 → DXF 절곡 글씨, 기록 → 전개 기록 남기기, 설정 → 그래픽 가속."""
        self.ribbon_bars["전개"].addSeparator()
        self.ribbon_bars["전개"].addWidget(self.notes_box)
        self.ribbon_bars["기록"].addSeparator()
        self.ribbon_bars["기록"].addWidget(self.history_box)
        self.ribbon_bars["설정·도움말"].addSeparator()
        self.ribbon_bars["설정·도움말"].addWidget(self.gl_box)

    def show_doc_log(self):
        from .doc_history_dialog import DocHistoryDialog
        DocHistoryDialog(self.history, open_source=self._open_part, parent=self).exec()

    def _gl_toggled(self, on):
        self.settings.setValue("use_gl", "true" if on else "false")
        QMessageBox.information(self, "그래픽 가속",
                                "프로그램을 다시 시작하면 적용됩니다." + (
                                    "" if not on or gl_available() else
                                    "\n\n이 PC 는 OpenGL 2.1 을 쓸 수 없어 예전 방식으로 그립니다."))

    def _dims_toggled(self, on):
        self.settings.setValue("dims_on", "true" if on else "false")
        self.flat_view.set_show_dims(on)

    def _mode_changed(self, _):
        self.settings.setValue("mode", self.mode_box.currentData())
        self.run_unfold()

    def _thickness_mode(self, auto):
        self.t_spin.setEnabled(not auto)
        self.run_unfold()

    def _update_actions(self):
        for act in (self.act_save, self.act_pdf, self.act_xlsx):
            act.setEnabled(self.result is not None)
        self.laser_btn.setEnabled(self.result is not None)
        if self.result is not None:
            try:                                           # 전개하자마자 레이저 원가 어림을 상태줄에
                from . import laserprice as lp
                from . import metrics as mt
                st = self.bend_panel.settings()
                rates = lp.load(self.settings.value("laser_rates", ""))
                p = lp.price_one(0, "", 1, self.result, mt.compute(self.result, st.mat.density), st.mat.code, rates)
                self.statusBar().showMessage(f"레이저 원가 어림 {p.unit:,.0f} 원/개 ({st.mat.code} · 레이저 {p.laser_won:,.0f} · 절곡 {p.bend_won:,.0f}"
                                             f" · 재료 {p.material_won:,.0f}, 로트 {rates.get('lot', 1)}) — [레이저 원가 계산] 으로 재질별 표", 12000)
            except Exception:  # noqa: BLE001
                pass
        self.act_assy.setEnabled(self.model is not None)
        self.act_nest.setEnabled(self.model is not None)
        self.act_bom.setEnabled(self.model is not None)
        self.act_die.setEnabled(self.result is not None)
        self.act_sim.setEnabled(self.result is not None)
        self.act_inspect.setEnabled(self.result is not None)
        self.act_fea.setEnabled(self.model is not None)
        self.act_die_cost.setEnabled(self.result is not None)
        self.act_quote.setEnabled(self.model is not None)
        self.act_package.setEnabled(self.model is not None)
        for a in (self.act_prod, self.act_costsheet, self.act_quality, self.act_part_pkg):
            a.setEnabled(self.model is not None)
        self.act_process.setEnabled(self.result is not None)
        self.act_zip.setEnabled(self.model is not None)
        self.solid_box.setEnabled(self.model is not None and len(self.model.solids) > 1)

    def show_fld(self):
        """성형 한계도 (FLD) 창."""
        r = self.result
        if r is None or r.forming is None:
            return
        img = report.render_fld(r.forming, 900, 700)
        dlg = QDialog(self)
        dlg.setWindowTitle("성형 한계도 (FLD)")
        lab = QLabel()
        lab.setPixmap(QPixmap.fromImage(img))
        note = QLabel("점 하나 = 메시 삼각형 하나의 (부 변형률, 주 변형률). 빨간 선(FLC)을 넘으면 터질 위험, "
                      "보라 점은 두꺼워지는 곳(주름 가능). FLC 는 Keeler 식·재료 대표값이므로 "
                      "금형 확정 전에는 성형 해석·시험으로 확인하세요.")
        note.setWordWrap(True)
        lay = QVBoxLayout(dlg)
        lay.addWidget(lab)
        lay.addWidget(note)
        dlg.exec()

    def _set_info(self, text, error=False):
        color = "#e06060" if error else "inherit"
        self.info.setText(f"<div style='color:{color}'>{text}</div>")

    # ---- 파일 열기

    def open_dialog(self):
        start = self.settings.value("last_dir", "")
        path, _ = QFileDialog.getOpenFileName(self, "3D 도면 열기", start, OPEN_FILTER)
        if path:
            self.open_file(path)

    def _open_flat(self, path):
        """2D 도면 (DXF·DWG): 윤곽을 찾아 가져오기 창 → 평판 부품. 취소하면 None."""
        from . import dxf2d
        from .flat_import_dialog import FlatImportDialog
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            fd = dxf2d.read(path)
        except dxf2d.DwgConverterMissing as e:
            QApplication.restoreOverrideCursor()
            box = QMessageBox(QMessageBox.Information, "DWG 변환기가 필요합니다", str(e), parent=self)
            pick = box.addButton("변환기 위치 고르기…", QMessageBox.ActionRole)
            box.addButton(QMessageBox.Close)
            box.exec()
            if box.clickedButton() is pick and self.pick_dwg_converter():
                return self._open_flat(path)
            return None
        finally:
            if QApplication.overrideCursor() is not None:
                QApplication.restoreOverrideCursor()
        dlg = FlatImportDialog(fd, float(self.settings.value("flat_t", 1.0)), self.bend_panel.settings().material, self)
        if not dlg.exec() or not dlg.parts():
            return None
        self.settings.setValue("flat_t", dlg.thickness())
        from .bend_panel import BendPanel
        BendPanel._select(self.bend_panel.material, dlg.material())
        return loader.load(path, flat={"thickness": dlg.thickness(), "parts": dlg.parts(), "drawing": fd})

    def pick_cad_converter(self):
        """CAD 고유 형식 → STEP 변환 명령 틀 ({in} · {out} 자리)."""
        from PySide6.QtWidgets import QInputDialog
        from . import cadconvert
        cur = self.settings.value("cad_converter_cmd", "") or ""
        text, ok = QInputDialog.getMultiLineText(
            self, "CAD 변환기 설정",
            "CATPart · CATProduct · sldprt · sldasm · ipt · iam · prt · x_t · sat … 를 STEP 으로 바꾸는 명령을 적으세요.\n"
            "{in} 자리에 원본 파일, {out} 자리에 만들 STEP 경로가 들어갑니다. 예:\n"
            '  "C:\\Program Files\\CAD Exchanger\\bin\\ExchangerConv.exe" -i "{in}" -e "{out}"\n'
            "비워 두면 이 PC 에 깔린 CATIA V5 · 솔리드웍스 · 인벤터를 자동으로 써서 STEP 을 만듭니다 (CAD 가 켜졌다 꺼짐).\n"
            f"바꾼 STEP 은 {cadconvert.converted_dir()} 에 남습니다.", cur)
        if ok:
            self.settings.setValue("cad_converter_cmd", text.strip())
            cadconvert.USER_COMMAND = text.strip()
        return ok

    def pick_blender(self):
        from . import blenderbridge
        start = self.settings.value("blender_exe", "") or blenderbridge.find_blender() or "C:/Program Files/Blender Foundation"
        exe, _ = QFileDialog.getOpenFileName(self, "Blender 실행 파일 (blender.exe)", start, "실행 파일 (*.exe);;모든 파일 (*)")
        if exe:
            self.settings.setValue("blender_exe", exe)
            blenderbridge.USER_BLENDER = exe
        return bool(exe)

    def pick_dwg_converter(self):
        from . import dxf2d
        exe, _ = QFileDialog.getOpenFileName(self, "ODA File Converter (ODAFileConverter.exe) 또는 dwg2dxf",
                                             self.settings.value("dwg_converter", "") or "C:/Program Files/ODA",
                                             "실행 파일 (*.exe);;모든 파일 (*)")
        if exe:
            self.settings.setValue("dwg_converter", exe)
            dxf2d.USER_CONVERTER = exe
        return bool(exe)

    def open_file(self, path):
        self.settings.setValue("last_dir", os.path.dirname(path))
        if os.path.splitext(path)[1].lower() in loader.FLAT_EXTENSIONS:
            try:
                model = self._open_flat(path)
            except Exception as e:
                QMessageBox.warning(self, "2D 도면 열기 실패", str(e))
                return
            if model is None:
                return
            self._show_model(model, path)
            return
        model = self._load_with_progress(path)
        if model is None:
            return
        if model.surface_t:
            model = self._ask_surface_thickness(path, model)
            if model is None:
                return
        if getattr(model, "note", ""):
            self.statusBar().showMessage("메시 파일: " + model.note, 15000)
        self._show_model(model, path)

    def _load_with_progress(self, path, sheet_thickness=None):
        """파일을 뒤 스레드에서 읽는 동안 진행 창을 보인다 (큰 조립품도 창이 멈추지 않음). 그물 (3D 화면) 도 같이 만든다.
        실패하면 안내하고 None."""
        from PySide6.QtWidgets import QProgressDialog
        size_mb = os.path.getsize(path) / 1e6 if os.path.isfile(path) else 0.0
        dlg = QProgressDialog(f"{os.path.basename(path)} 읽는 중… ({size_mb:.1f} MB)", None, 0, 0, self)
        dlg.setWindowTitle("도면 열기")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(300)
        dlg.setCancelButton(None)
        worker = _LoadThread(path, sheet_thickness, self.use_gl)
        worker.progress.connect(dlg.setLabelText)
        loop_done = []
        worker.finished.connect(lambda: loop_done.append(True))
        worker.start()
        while not loop_done:
            QApplication.processEvents()
            worker.wait(30)
        dlg.close()
        if worker.error is not None:
            kind, msg = worker.error
            if kind == "unsupported":
                ext = os.path.splitext(path)[1].lower()
                blender = ext in loader.BLENDER_EXTENSIONS
                serp = ext in loader.SERP_EXTENSIONS
                title = "Blender 가 필요합니다" if blender else "Serpentine3D 가 필요합니다" if serp else "STEP 으로 저장해 주세요"
                box = QMessageBox(QMessageBox.Information, title, msg, parent=self)
                pick = box.addButton("Blender 위치 고르기…" if blender else "Serpentine3D 위치 고르기…" if serp else "CAD 변환기 설정…",
                                     QMessageBox.ActionRole)
                box.addButton(QMessageBox.Close)
                box.exec()
                picker = self.pick_blender if blender else self.pick_serp if serp else self.pick_cad_converter
                if box.clickedButton() is pick and picker():
                    return self._load_with_progress(path, sheet_thickness)
            else:
                QMessageBox.warning(self, "열기 실패", msg)
            return None
        self._preloaded = (worker.model, worker.polylines, worker.meshes)
        if worker.big:
            self.statusBar().showMessage(f"큰 파일 ({size_mb:.0f} MB, 부품 {len(worker.model.solids)} 개): 3D 음영을 생략하고 선만 그립니다 "
                                         "(메모리 · 그래픽 카드 보호)", 20000)
        return worker.model

    def _ask_surface_thickness(self, path, model):
        """두께 없는 곡면 판금 파일: 판 두께를 물어 그 두께로 다시 연다 (곡면 = 판 두께 가운데 면)."""
        from PySide6.QtWidgets import QInputDialog
        last = float(self.settings.value("surface_t", model.surface_t) or model.surface_t)
        n = getattr(model, "surface_parts", 0)
        what = (f"이 조립품의 부품 {n} 개가 솔리드 없이 판 한 겹 (곡면) 으로만 그려져 있습니다 (문틀 · 펜더 같은 차체 판).\n"
                if n else "이 파일에는 솔리드 없이 판 한 겹 (곡면) 만 들어 있습니다.\n")
        t, ok = QInputDialog.getDouble(
            self, "곡면만 있는 판금 부품",
            what + "곡면을 판 두께의 가운데 면으로 보고 두껍게 만들어 엽니다. 판 두께 (mm):", last, 0.1, 30.0, 2)
        if not ok:
            return None
        self.settings.setValue("surface_t", t)
        if abs(t - model.surface_t) < 1e-9:
            return model
        return self._load_with_progress(path, sheet_thickness=t)

    def _show_model(self, model, path):
        self.model = model
        self.setWindowTitle(f"{APP_NAME}  v{__version__} — {os.path.basename(path)}  —  {company.MAKER}")
        self.solid_box.blockSignals(True)
        self.part_list.blockSignals(True)
        self.solid_box.clear()
        self.part_list.clear()
        for i in range(len(model.solids)):
            self.solid_box.addItem(model.label(i))
            self.part_list.addItem(model.label(i))
        # 볼트 · 너트 · 와셔 같은 체결품은 기본으로 제외 (전체 계산 · 철판 배치 · 견적에서 뺌, 목록에 [제외: 너트])
        hw = model.hardware or {}
        self.excluded = set(hw) if self.auto_hardware() else set()
        first = next((i for i in range(len(model.solids)) if i not in self.excluded), 0)
        self.solid_box.setCurrentIndex(first)
        self.solid_box.blockSignals(False)
        self.part_list.blockSignals(False)

        pre = getattr(self, "_preloaded", None)
        if pre and pre[0] is model and pre[1] is not None:
            self.assembly_parts, self.assembly_meshes = pre[1], pre[2]
        else:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                self.assembly_parts = assembly_polylines(model.raw_solids)
                if self.use_gl:
                    self.assembly_meshes = mesh_parts_cached(model.raw_solids, model.cache_dir)
            finally:
                QApplication.restoreOverrideCursor()
        self._preloaded = None
        if self.use_gl:
            self.assembly_view.set_parts(self.assembly_meshes, self.assembly_parts)
        else:
            self.assembly_view.set_parts(self.assembly_parts)
        self.assy_parts_result = None
        self._mark_excluded()
        if hw:
            kinds = {}
            for k in hw.values():
                kinds[k] = kinds.get(k, 0) + 1
            self.statusBar().showMessage("체결품 " + " · ".join(f"{k} {n}" for k, n in kinds.items())
                                         + (" 자동 제외 (부품 목록 오른쪽 단추로 되돌림)" if self.auto_hardware()
                                            else " 발견 (자동 제외 꺼짐)"), 15000)
        self.calc_xlsx_btn.setEnabled(False)
        self.assy_summary.setText("[전체 계산] 을 누르면 모든 부품의\n두께·면적·무게 합계가 나옵니다.")
        # 부품이 많으면 번호는 고른 부품만 (화면이 번호로 덮이지 않게)
        self.all_balloons_box.blockSignals(True)
        self.all_balloons_box.setChecked(len(model.solids) <= 40)
        self.all_balloons_box.blockSignals(False)
        self._balloons_toggled(self.all_balloons_box.isChecked())
        # 부품이 여럿이면 조립품 전체부터 보여 준다
        self.left_tabs.setCurrentIndex(1 if len(model.solids) > 1 else 0)
        self.t_auto.setChecked(True)
        self.run_unfold()

    def calc_all(self):
        if self.model is None:
            return
        from PySide6.QtWidgets import QProgressDialog
        n = len(self.model.solids)
        dlg = QProgressDialog("부품을 전개하는 중…", "그만", 0, n, self)
        dlg.setWindowTitle("조립품 전체 계산")
        dlg.setMinimumDuration(0)

        def progress(i, total, name):
            dlg.setValue(i)
            dlg.setLabelText(f"{i + 1} / {total}  {name}")
            QApplication.processEvents()
            return not dlg.wasCanceled()

        settings = self.bend_panel.settings()
        thickness = None if self.t_auto.isChecked() else self.t_spin.value()
        parts = assembly_calc.compute_all(self.model, settings, self.mode_box.currentData(),
                                          thickness, progress, skip=self.excluded)
        dlg.setValue(n)
        self.assy_parts_result = parts
        self.calc_xlsx_btn.setEnabled(bool(parts))
        for p in parts:
            item = self.part_list.item(p.index)
            if p.ok:
                item.setText(f"{self.model.label(p.index)}   t{p.thickness:.2f} · "
                             f"{p.metrics.blank_area / 1e6:.4f} m² · {p.metrics.weight_kg:.3f} kg")
            else:
                item.setText(f"{self.model.label(p.index)}   — 펼칠 수 없음")
                item.setToolTip(p.error)
        self._fill_summary()
        self._mark_excluded()

    def _included_parts(self):
        return [p for p in (self.assy_parts_result or []) if p.index not in self.excluded]

    def _fill_summary(self):
        settings = self.bend_panel.settings()
        parts = self._included_parts()
        groups, total = assembly_calc.summarize(parts, settings.mat.code)
        lines = [f"<b>전체 {len(parts)}개</b> · 전개 {total.count}개 · "
                 f"펼칠 수 없음 {len(parts) - total.count}개"
                 + (f" · <span style='color:#d07030'>제외 {len(self.excluded)}개</span>" if self.excluded else ""),
                 f"<b>블랭크 면적 합계</b> {total.blank_area / 1e6:.4f} m²",
                 f"<b>블랭크 무게 합계</b> {total.weight_kg:.3f} kg "
                 f"(사각 원판 {total.rect_weight_kg:.3f} kg)",
                 f"<b>절단 길이 합계</b> {total.cut_length / 1000:.2f} m", "<b>두께별</b>"]
        for g in groups:
            lines.append(f"t{g.thickness:g} × {g.count}개 · {g.blank_area / 1e6:.4f} m² · "
                         f"{g.weight_kg:.3f} kg")
        lines.append(f"<span style='color:#999'>재질 {settings.mat.code} 기준 무게</span>")
        self.assy_summary.setText("<br>".join(lines))

    def show_part_package(self):
        from .part_package_dialog import PartPackageDialog
        if self.model is None:
            QMessageBox.information(self, "부품 한 번에 분석", "먼저 3D 도면을 여세요.")
            return

        def select(i):
            if self.solid_box.currentIndex() != i:
                self.solid_box.setCurrentIndex(i)
            name = self.model.names[i] if self.model.names else ""
            if not name:
                name = os.path.splitext(os.path.basename(self.model.path))[0] + (
                    f"_{i + 1}" if len(self.model.solids) > 1 else "")
            return self.result, self.current_solid(), name
        PartPackageDialog(self.model, max(self.solid_box.currentIndex(), 0), select, self.bend_panel.settings, self,
                          history=self.history if self.history_box.isChecked() else None,
                          items_db=self.history).exec()

    def show_calibration(self):
        """실적 보정 창 (지금 부품이 있으면 예측값을 넣을 수 있음)."""
        from . import quote as qt_
        from .calibration_dialog import CalibrationDialog
        name = ""
        if self.model is not None and self.result is not None:
            idx = max(self.solid_box.currentIndex(), 0)
            name = (self.model.names[idx] if self.model.names else "") or os.path.splitext(os.path.basename(self.model.path))[0]
        try:
            machines = [m["name"] for m in qt_.load_rates(self.settings.value("quote_rates", ""))["costing"]["machines"]]
        except Exception:
            machines = []
        CalibrationDialog(self.history.calib, self.result, self.bend_panel.settings(), name, machines, self).exec()
        self.refresh_after_calibration()

    def refresh_after_calibration(self):
        from . import calibration
        msg = calibration.summary()
        self.statusBar().showMessage(f"실적 보정: {msg}" if msg else "실적 보정: 쓰는 계수 없음", 8000)

    def show_items(self):
        from .items_dialog import ItemsDialog

        def quote_item(path, rid):
            if not self.model or os.path.abspath(self.model.path) != os.path.abspath(path):
                self.open_file(path)
            self.show_quote(item_id=rid)
        ItemsDialog(self.history, self, quote_item, self.model.path if self.model else "").exec()

    def show_auto_cost(self):
        """[원가 계산하기]: 지금 전개한 부품 — 레이저 + 절곡기 / 프레스 금형 자동 판정과 원가."""
        if self.result is None:
            QMessageBox.information(self, "원가 계산", "먼저 부품을 전개하세요.")
            return
        from .auto_cost_dialog import AutoCostDialog
        idx = max(0, self.solid_box.currentIndex())
        name = self.model.names[idx] if self.model is not None and self.model.names else os.path.basename(self.model.path if self.model else "부품")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            dlg = AutoCostDialog(self.result, self.bend_panel.settings(), name, self,
                                 history=self.history if self.history_box.isChecked() else None,
                                 source_path=self.model.path if self.model else "")
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            QMessageBox.warning(self, "원가 계산", str(e))
            return
        finally:
            QApplication.restoreOverrideCursor()
        dlg.exec()

    def show_laser_part(self):
        """지금 전개한 부품 하나의 레이저 원가 (재질별 표)."""
        if self.result is None:
            QMessageBox.information(self, "레이저 원가", "먼저 부품을 전개하세요.")
            return
        from .laser_dialog import LaserPartDialog
        idx = max(0, self.solid_box.currentIndex())
        name = self.model.names[idx] if self.model is not None and self.model.names else os.path.basename(self.model.path if self.model else "부품")
        LaserPartDialog(self.result, name, self.bend_panel.settings().mat.code, self).exec()

    def show_laser_price(self):
        """레이저 · 절곡 · 용접 견적 창. [전체 계산] 을 안 했으면 먼저 한다."""
        from .laser_dialog import LaserPriceDialog
        if self.model is None:
            QMessageBox.information(self, "레이저 · 절곡 · 용접 견적", "먼저 3D 도면을 여세요.")
            return
        if not self.assy_parts_result:
            self.calc_all()
            if not self.assy_parts_result:
                return
        try:
            dlg = LaserPriceDialog(self.model, self.assy_parts_result, self.bend_panel.settings(), self.excluded,
                                   os.path.splitext(os.path.basename(self.model.path))[0], self)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            QMessageBox.warning(self, "레이저 · 절곡 · 용접 견적", str(e))
            return
        dlg.exec()

    def show_quote(self, package=False, tab=None, item_id=None):
        """견적 창. 아직 [전체 계산] 을 안 했으면 먼저 한다. package: 전체 분석 단추를 앞에 (수량 넣고 누름)."""
        from .quote_dialog import QuoteDialog
        if self.model is None:
            QMessageBox.information(self, "견적", "먼저 3D 도면을 여세요.")
            return
        if not self.assy_parts_result:
            self.calc_all()
            if not self.assy_parts_result:
                return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            dlg = QuoteDialog(self.model, self.assy_parts_result, self.bend_panel.settings(), self.excluded,
                              os.path.splitext(os.path.basename(self.model.path))[0], self,
                              history=self.history if self.history_box.isChecked() else None,
                              items_db=self.history)
        except Exception as e:
            traceback.print_exc()
            QMessageBox.warning(self, "견적", str(e))
            return
        finally:
            QApplication.restoreOverrideCursor()
        if item_id is not None:
            dlg.select_item(item_id)
        if tab:
            for i in range(dlg.tabs.count()):
                if dlg.tabs.tabText(i) == tab:
                    dlg.tabs.setCurrentIndex(i)
        if package is True:
            dlg.setWindowTitle(dlg.windowTitle() + " — 전체 분석: 수량·생산량·수신을 넣고 [전체 분석 (한 번에)] 를 누르세요")
            dlg.pkg_btn.setFocus()
            dlg.pkg_btn.setDefault(True)
        dlg.exec()

    def show_die(self, tab=0):
        """금형 검토 창 (지금 부품). tab: 처음 보일 탭 (4 = 금형 공정도)."""
        from .die_dialog import DieDialog
        if self.result is None:
            QMessageBox.information(self, "금형 검토", "먼저 부품을 전개하세요.")
            return
        idx = max(self.solid_box.currentIndex(), 0)
        name = self.model.names[idx] if self.model and self.model.names else ""
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            dlg = DieDialog(self.result, self.bend_panel.settings(), name, self,
                            history=self.history if self.history_box.isChecked() else None,
                            source_path=self.model.path if self.model else "", solid=self.current_solid())
        finally:
            QApplication.restoreOverrideCursor()
        dlg.tabs.setCurrentIndex(tab if isinstance(tab, int) else 0)
        dlg.exec()

    def show_formsim(self):
        """성형 해석 창 (지금 부품)."""
        from .formsim_dialog import FormSimDialog
        if self.result is None:
            QMessageBox.information(self, "성형 해석", "먼저 부품을 전개하세요.")
            return
        idx = max(self.solid_box.currentIndex(), 0)
        name = self.model.names[idx] if self.model and self.model.names else ""
        from .formsim_dialog import REANALYZE
        while True:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                dlg = FormSimDialog(self.result, self.bend_panel.settings(), name, self,
                                    history=self.history if self.history_box.isChecked() else None,
                                    source_path=self.model.path if self.model else "", solid=self.current_solid())
            finally:
                QApplication.restoreOverrideCursor()
            if dlg.exec() != REANALYZE:          # FLC 를 바꾸면 다시 해석해 다시 연다
                break

    def show_fea(self):
        """강도 해석 창 (지금 부품) — FieldCraft 유한요소."""
        from .fea_dialog import FeaDialog
        solid = self.current_solid()
        if solid is None:
            QMessageBox.information(self, "강도 해석", "먼저 3D 파일을 여세요.")
            return
        idx = max(self.solid_box.currentIndex(), 0)
        name = self.model.names[idx] if self.model and self.model.names else ""
        t = self.result.thickness if self.result is not None else (0.0 if self.t_auto.isChecked() else self.t_spin.value())
        dlg = FeaDialog(solid, self.bend_panel.settings(), name, t, self, cli=self.settings.value("fieldcraft_cli", "") or "",
                        source_path=self.model.path if self.model else "")
        dlg.exec()

    def pick_fieldcraft(self):
        from . import fieldcraftbridge
        start = self.settings.value("fieldcraft_cli", "") or fieldcraftbridge.find_cli() or "C:/Program Files"
        exe, _ = QFileDialog.getOpenFileName(self, "FieldCraft 명령줄 (fieldcraft-cli.exe)", start,
                                             "FieldCraft (fieldcraft-cli*);;모든 파일 (*)")
        if exe:
            found = fieldcraftbridge.find_cli(exe)
            if not found:
                QMessageBox.warning(self, "FieldCraft", "fieldcraft-cli 를 찾지 못했습니다.\n\n" + fieldcraftbridge.INSTALL_HINT)
                return False
            self.settings.setValue("fieldcraft_cli", found)
            fieldcraftbridge.USER_CLI = found
        return bool(exe)

    def pick_serp(self):
        from . import serpbridge
        start = self.settings.value("serp3d_exe", "") or serpbridge.find_serp()[0] or "C:/Program Files/Serpentine3D"
        exe, _ = QFileDialog.getOpenFileName(self, "Serpentine3D 실행 파일 (serp3d.exe 또는 serp3d-batch)", start,
                                             "Serpentine3D (serp3d*);;모든 파일 (*)")
        if exe:
            self.settings.setValue("serp3d_exe", exe)
            serpbridge.USER_SERP = exe
        return bool(exe)

    def show_inspection(self):
        """검사 성적서 창 (지금 부품)."""
        from . import formsim, inspection
        from .inspection_dialog import InspectionDialog
        if self.result is None:
            QMessageBox.information(self, "검사 성적서", "먼저 부품을 전개하세요.")
            return
        idx = max(self.solid_box.currentIndex(), 0)
        name = self.model.names[idx] if self.model and self.model.names else ""
        name = name or os.path.splitext(os.path.basename(self.model.path))[0]
        r, st, solid = self.result, self.bend_panel.settings(), self.current_solid()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            fa = formsim.analyze(r, st) if r.mode == "forming" else None

            def rebuild(cls):
                return inspection.build(r, st, solid, fa, name, cls)
            ins = rebuild("B")
            dlg = InspectionDialog(ins, self, history=self.history if self.history_box.isChecked() else None,
                                   items_db=self.history, source_path=self.model.path if self.model else "")
            dlg.rebuild = rebuild
        finally:
            QApplication.restoreOverrideCursor()
        dlg.exec()

    def show_die_cost(self):
        """금형비 계산 창 (지금 부품)."""
        from .die_cost_dialog import DieCostDialog
        if self.result is None:
            QMessageBox.information(self, "금형비 계산", "먼저 부품을 전개하세요.")
            return
        idx = max(self.solid_box.currentIndex(), 0)
        name = self.model.names[idx] if self.model and self.model.names else ""
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            dlg = DieCostDialog(self.result, self.bend_panel.settings(), name, self,
                                history=self.history if self.history_box.isChecked() else None,
                                source_path=self.model.path if self.model else "")
        except Exception as e:
            traceback.print_exc()
            QMessageBox.warning(self, "금형비 계산", str(e))
            return
        finally:
            QApplication.restoreOverrideCursor()
        dlg.exec()

    # ---- 자동 업데이트

    def update_url(self):
        from . import updater
        return str(self.settings.value("update_url", "") or "").strip() or updater.DEFAULT_URL

    def check_update(self, manual=False):
        """서버의 hanil-unfold.json 을 뒤 스레드에서 읽어 새 버전이면 설치를 권한다. manual: 단추로 눌렀을 때 (결과를 늘 보임)."""
        from . import updater
        if not manual and str(self.settings.value("auto_update", "1")) not in ("1", "true", "True"):
            return
        url = self.update_url()
        worker = _UpdateCheckThread(url)
        self._update_worker = worker
        worker.done.connect(lambda info, err: self._update_checked(info, err, manual))
        worker.start()
        if manual:
            self.statusBar().showMessage("업데이트 확인 중…", 5000)
        del updater

    def _update_checked(self, info, err, manual):
        from . import updater
        if err:
            if manual:
                QMessageBox.warning(self, "업데이트 확인", f"서버에 연결하지 못했습니다.\n{err}\n\n주소: {self.update_url()}\n"
                                    f"기록: {updater.log_path()}")
            else:
                self.statusBar().showMessage(f"업데이트 확인 못 함 ({err})", 8000)
            return
        newer = updater.is_newer(info)
        skipped = str(self.settings.value("update_skip", "")) == updater.label(info)
        if not newer or (skipped and not manual):
            if manual:
                self._update_dialog(info, newer=False)
            elif skipped:
                self.statusBar().showMessage(f"새 버전 {updater.label(info)} 은 건너뛰기로 해 두었습니다 — [설정·도움말 → 업데이트 확인]", 10000)
            return
        self._update_dialog(info, newer=True)

    def _update_dialog(self, info, newer):
        from PySide6.QtWidgets import QCheckBox, QDialogButtonBox, QFormLayout, QLineEdit, QTextEdit

        from . import updater
        dlg = QDialog(self)
        dlg.setWindowTitle("업데이트")
        lay = QVBoxLayout(dlg)
        if newer:
            head = (f"<b style='font-size:14px'>새 버전 {updater.label(info)} 이 있습니다</b> "
                    f"<span style='color:#888'>(지금 {version_text()})</span><br>{info.get('date', '')}")
        else:
            head = (f"<b style='font-size:14px'>최신 버전을 쓰고 있습니다</b> <span style='color:#888'>(지금 {version_text()} · "
                    f"서버 {updater.label(info)})</span>")
        lab = QLabel(head)
        lab.setTextFormat(Qt.RichText)
        lay.addWidget(lab)
        notes = QTextEdit()
        notes.setReadOnly(True)
        notes.setPlainText(str(info.get("notes", "")) or "(바뀐 내용 설명 없음)")
        notes.setMaximumHeight(160)
        lay.addWidget(notes)
        form = QFormLayout()
        auto = QCheckBox("켤 때마다 자동으로 확인")
        auto.setChecked(str(self.settings.value("auto_update", "1")) in ("1", "true", "True"))
        url = QLineEdit(self.update_url())
        url.setToolTip("회사 서버를 쓰려면 같은 꼴의 hanil-unfold.json 주소로 바꿉니다")
        form.addRow(auto)
        form.addRow("서버 주소", url)
        lay.addLayout(form)
        bb = QDialogButtonBox()
        b_install = bb.addButton("지금 설치", QDialogButtonBox.AcceptRole) if newer else None
        b_skip = bb.addButton("이 버전 건너뛰기", QDialogButtonBox.DestructiveRole) if newer else None
        b_later = bb.addButton("나중에" if newer else "닫기", QDialogButtonBox.RejectRole)
        lay.addWidget(bb)
        result = {"what": "later"}

        def save():
            self.settings.setValue("auto_update", "1" if auto.isChecked() else "0")
            self.settings.setValue("update_url", url.text().strip() if url.text().strip() != updater.DEFAULT_URL else "")
        if b_install is not None:
            b_install.clicked.connect(lambda: (result.update(what="install"), dlg.accept()))
            b_skip.clicked.connect(lambda: (result.update(what="skip"), dlg.reject()))
        b_later.clicked.connect(dlg.reject)
        dlg.exec()
        save()
        if result["what"] == "skip":
            self.settings.setValue("update_skip", updater.label(info))
        elif result["what"] == "install":
            self._install_update(info)

    def _install_update(self, info):
        """설치 파일 받기 (진행 창) → sha256 확인 → 조용히 설치하고 프로그램 끝냄 (설치가 끝나면 다시 켜짐)."""
        from PySide6.QtWidgets import QProgressDialog

        from . import updater
        try:
            a = updater.asset(info)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "업데이트", str(e))
            return
        dlg = QProgressDialog(f"설치 파일 받는 중… {a.get('name', '')}", "그만", 0, 100, self)
        dlg.setWindowTitle("업데이트")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        worker = _DownloadThread(a["url"], a.get("sha256", ""))
        worker.progress.connect(lambda got, total: (dlg.setValue(int(100 * got / total)) if total else None,
                                                    dlg.setLabelText(f"설치 파일 받는 중… {got / 1e6:.0f} / {total / 1e6:.0f} MB")))
        dlg.canceled.connect(worker.cancel)
        worker.start()
        while not worker.wait(30):
            QApplication.processEvents()
        dlg.close()
        if worker.error:
            if "그만" not in worker.error:
                QMessageBox.warning(self, "업데이트", f"설치 파일을 받지 못했습니다.\n{worker.error}")
            return
        if QMessageBox.question(self, "업데이트", f"받았습니다. 지금 설치하고 프로그램을 다시 켤까요?\n({worker.path})\n\n"
                                "모든 사용자용으로 깔린 프로그램이면 관리자 확인 창이 한 번 뜹니다.",
                                QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            updater.install(worker.path, updater.app_exe())
        except Exception as e:  # noqa: BLE001
            QMessageBox.information(self, "업데이트", str(e))
            return
        QApplication.instance().quit()

    def show_about(self):
        """프로그램 정보: 로고 · 이름 · 제작사 · 버전 · 홈페이지 · 저작권."""
        dlg = QDialog(self)
        dlg.setWindowTitle(f"프로그램 정보 — {company.NAME}")
        lab = QLabel()
        lab.setPixmap(company.splash_pixmap(f"버전 {version_text(long=True)}"))
        info = QLabel(f"<b style='font-size:15px'>{company.PRODUCT}</b> (HanilUnfold) {version_text(long=True)}<br>"
                      f"<b style='font-size:15px'>{company.MAKER}</b><br>"
                      f"<a href='{company.HOMEPAGE}'>{company.HOMEPAGE}</a><br>"
                      f"문의: <a href='mailto:{CONTACT_EMAIL}'>{CONTACT_EMAIL}</a> (궁금한 점 · 안 되는 것은 메일로)<br><br>"
                      f"<span style='color:#888'>{company.COPYRIGHT}<br>"
                      "이 프로그램과 계산 방법, 화면, 보고서 양식의 저작권은 제작사에 있습니다.</span>")
        info.setOpenExternalLinks(True)
        info.setTextFormat(Qt.RichText)
        ok = QPushButton("닫기")
        ok.clicked.connect(dlg.accept)
        lay = QVBoxLayout(dlg)
        lay.addWidget(lab)
        lay.addWidget(info)
        lay.addWidget(ok, 0, Qt.AlignRight)
        dlg.exec()

    def show_nesting(self):
        """철판 배치 창. 조립품이면 [전체 계산] 결과의 모든 부품, 아니면 지금 부품."""
        from .nest_dialog import NestDialog
        if self.model is None:
            QMessageBox.information(self, "철판 배치", "먼저 3D 도면을 여세요.")
            return
        if len(self.model.solids) > 1 and not self.assy_parts_result:
            ans = QMessageBox.question(
                self, "철판 배치",
                f"부품이 {len(self.model.solids)}개입니다. 모든 부품을 전개해서 배치할까요?\n"
                "[아니요] 를 누르면 지금 고른 부품만 배치합니다.",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Yes)
            if ans == QMessageBox.Cancel:
                return
            if ans == QMessageBox.Yes:
                self.calc_all()
        if self.assy_parts_result and len(self.model.solids) > 1:
            items = [(p.index + 1, p.name, p.result) for p in self._included_parts() if p.ok]
        elif self.result is not None:
            idx = max(self.solid_box.currentIndex(), 0)
            items = [(idx + 1, self.model.names[idx] if self.model.names else
                      os.path.basename(self.model.path), self.result)]
        else:
            items = []
        if not items:
            QMessageBox.information(self, "철판 배치", "전개한 부품이 없습니다.")
            return
        st = self.bend_panel.settings()
        dlg = NestDialog(items, st.mat.code, st.mat.density, os.path.basename(self.model.path), self)
        dlg.exec()

    def save_bom(self):
        """BOM (부품표) 을 엑셀 또는 PDF 로. 아직 [전체 계산] 을 안 했으면 먼저 한다."""
        from . import bom
        if self.model is None:
            return
        if not self.assy_parts_result:
            self.calc_all()
            if not self.assy_parts_result:
                return
        base = os.path.splitext(self.model.path)[0] + "_BOM.xlsx"
        path, flt = QFileDialog.getSaveFileName(self, "BOM 저장", base, "엑셀 (*.xlsx);;PDF (*.pdf)")
        if not path:
            return
        st = self.bend_panel.settings()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            items = bom.build(self.model, self.assy_parts_result, st.mat.density, self.excluded, st.mat.code)
            rows = bom.build_tree(self.model, self.assy_parts_result, st.mat.density, self.excluded,
                                  st.mat.code, items=items)
            name = os.path.basename(self.model.path)
            if path.lower().endswith(".pdf"):
                bom.save_tree_pdf(rows, path, name, st.mat.code, st.mat.density)
            else:
                if not path.lower().endswith(".xlsx"):
                    path += ".xlsx"
                bom.save_tree_xlsx(rows, path, name, st.mat.code, st.mat.density)
        except Exception as e:
            traceback.print_exc()
            QMessageBox.warning(self, "BOM 저장 실패", str(e))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.statusBar().showMessage(f"BOM {len(items)} 품목을 저장했습니다: {path}", 8000)
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def save_assembly_xlsx(self):
        if not self.assy_parts_result:
            return
        base = os.path.splitext(self.model.path)[0] + "_assembly.xlsx"
        path, _ = QFileDialog.getSaveFileName(self, "조립품 합계 엑셀", base, "엑셀 (*.xlsx)")
        if not path:
            return
        assembly_calc.save_xlsx(path, self.model, self._included_parts(),
                                self.bend_panel.settings().mat.code)
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _hide_balloons(self, hide):
        v = self.assembly_view
        if hasattr(v, "btn_num"):
            v.btn_num.blockSignals(True)
            v.btn_num.setChecked(not hide)
            v.btn_num.blockSignals(False)
            v.set_balloons_visible(not hide)
        else:
            v.show_numbers = not hide
            v.update()
        self.all_balloons_box.setEnabled(not hide)

    def _balloons_toggled(self, on):
        if hasattr(self.assembly_view, "set_all_balloons"):
            self.assembly_view.set_all_balloons(on)

    def make_zip(self):
        """지금 연 3D 파일 전체를 압축. 다 되면 그 폴더를 열어 파일을 바로 끌어다 보낼 수 있게."""
        if self.model is None:
            return
        src = self.model.path
        base = os.path.splitext(src)[0] + ".zip"
        path, _ = QFileDialog.getSaveFileName(self, "ZIP 만들기", base, "압축 파일 (*.zip)")
        if not path:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            loader.zip_file(src, path)
        except Exception as e:
            traceback.print_exc()
            QMessageBox.warning(self, "ZIP 실패", str(e))
            return
        finally:
            QApplication.restoreOverrideCursor()
        a, b = os.path.getsize(src) / 1e6, os.path.getsize(path) / 1e6
        QMessageBox.information(self, "ZIP 만들기",
                                f"{os.path.basename(src)}  {a:,.1f} MB → {os.path.basename(path)}  {b:,.1f} MB\n\n"
                                "저장한 폴더를 엽니다. 이 .zip 파일을 보내면 됩니다.\n"
                                "(그래도 크면 문제 부품에서 오른쪽 단추 → '이 부품만 STEP 으로 저장')")
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    def export_part_step(self, idx=None):
        """부품 하나만 STEP (또는 압축 .zip) 으로 — 큰 조립품에서 떼어 보내기."""
        if self.model is None:
            return
        if idx is None:
            idx = max(0, self.solid_box.currentIndex())
        name = self.model.names[idx] if self.model.names else f"part_{idx + 1}"
        safe = "".join(c if c not in '\\/:*?"<>|' else "_" for c in name)
        base = os.path.join(os.path.dirname(self.model.path),
                            f"{os.path.splitext(os.path.basename(self.model.path))[0]}_{idx + 1}_{safe}.zip")
        path, _ = QFileDialog.getSaveFileName(self, f"{idx + 1}번 부품만 저장", base,
                                              "압축 STEP (*.zip);;STEP (*.stp *.step)")
        if not path:
            return
        try:
            loader.save_step(self.model.raw_solids[idx], path, name)
        except Exception as e:
            traceback.print_exc()
            QMessageBox.warning(self, "저장 실패", str(e))
            return
        kb = os.path.getsize(path) / 1024
        self.statusBar().showMessage(f"{idx + 1}번 부품을 저장했습니다 ({kb:,.0f} KB): {path}", 10000)

    def set_excluded(self, idx, on):
        """부품을 전체 계산·철판 배치 합계에서 빼거나 다시 넣는다."""
        if on:
            self.excluded.add(idx)
        else:
            self.excluded.discard(idx)
        if idx == max(0, self.solid_box.currentIndex()):
            self.flat_view.set_excluded(on)
        self._mark_excluded()
        if self.assy_parts_result:
            self._fill_summary()

    def set_excluded_many(self, rows, on):
        for r in rows:
            if on:
                self.excluded.add(r)
            else:
                self.excluded.discard(r)
        cur = max(0, self.solid_box.currentIndex())
        self.flat_view.set_excluded(cur in self.excluded)
        self._mark_excluded()
        if self.assy_parts_result:
            self._fill_summary()
        self.statusBar().showMessage(f"{len(rows)} 개 부품을 {'제외' if on else '다시 포함'}했습니다", 6000)

    def _exclude_current(self, on):
        if self.model is not None:
            self.set_excluded(max(0, self.solid_box.currentIndex()), on)

    def _mark_excluded(self):
        hw = (self.model.hardware if self.model is not None else None) or {}
        for i in range(self.part_list.count()):
            it = self.part_list.item(i)
            t = re.sub(r"  \[제외[^\]]*\]$", "", it.text())
            it.setText(t + ((f"  [제외: {hw[i]}]" if i in hw else "  [제외]") if i in self.excluded else ""))

    def auto_hardware(self):
        return str(self.settings.value("auto_exclude_hardware", "1")) in ("1", "true", "True")

    def _toggle_auto_hardware(self, on):
        self.settings.setValue("auto_exclude_hardware", "1" if on else "0")
        if self.model is None:
            return
        hw = self.model.hardware or {}
        if on:
            self.excluded |= set(hw)
        else:
            self.excluded -= set(hw)
        self._mark_excluded()
        self.flat_view.set_excluded(max(0, self.solid_box.currentIndex()) in self.excluded)
        if self.assy_parts_result:
            self._fill_summary()

    def eventFilter(self, obj, ev):
        from PySide6.QtCore import QEvent
        if obj is self.part_list.viewport() and ev.type() == QEvent.MouseButtonPress and ev.button() == Qt.RightButton:
            it = self.part_list.itemAt(ev.position().toPoint())
            if it is not None and not it.isSelected():
                self.part_list.blockSignals(True)
                self.part_list.clearSelection()
                it.setSelected(True)
                self.part_list.blockSignals(False)
            self._part_menu(ev.position().toPoint())
            return True
        return super().eventFilter(obj, ev)

    def _selected_rows(self):
        rows = sorted({self.part_list.row(i) for i in self.part_list.selectedItems()})
        return rows

    def _part_menu(self, pos):
        from PySide6.QtWidgets import QMenu
        item = self.part_list.itemAt(pos)
        v = self.assembly_view
        m = QMenu(self)
        can_hide = hasattr(v, "hide_part")
        rows = self._selected_rows()
        if item is not None and self.part_list.row(item) not in rows:
            rows = [self.part_list.row(item)]
        if len(rows) > 1:                                 # 여럿 골랐을 때: 한꺼번에
            n = len(rows)
            m.addAction(f"선택한 {n}개 제외 (전체 계산·철판 배치에서 뺌)", lambda: self.set_excluded_many(rows, True))
            m.addAction(f"선택한 {n}개 다시 포함", lambda: self.set_excluded_many(rows, False))
            if can_hide:
                m.addAction(f"선택한 {n}개 숨기기", lambda: [v.hide_part(r) for r in rows])
            m.addSeparator()
        if item is not None:
            idx = self.part_list.row(item)
            if idx in self.excluded:
                m.addAction("다시 포함 (전체 계산·철판 배치)", lambda: self.set_excluded(idx, False))
            else:
                m.addAction("제외 (전체 계산·철판 배치에서 뺌)", lambda: self.set_excluded(idx, True))
            m.addAction("이 부품 전개 (고르기)", lambda: self.select_part(idx))
            m.addSeparator()
            if can_hide:
                if idx in v.hidden:
                    m.addAction("보이기", lambda: v.show_part(idx))
                else:
                    m.addAction("숨기기", lambda: v.hide_part(idx))
                m.addAction("이것만 보기", lambda: v.isolate(idx))
                m.addSeparator()
            m.addAction("이 부품만 STEP 으로 저장…", lambda: self.export_part_step(idx))
        m.addSeparator()
        ah = m.addAction("볼트·너트·와셔 자동 제외")
        ah.setCheckable(True)
        ah.setChecked(self.auto_hardware())
        ah.toggled.connect(self._toggle_auto_hardware)
        if can_hide:
            m.addAction("모두 보이기", v.show_all)
        self._popup_menu(m, self.part_list.mapToGlobal(pos))

    def _popup_menu(self, m, global_pos):
        """메뉴 띄우기 (시험에서는 바꿔 끼워 막히지 않게)."""
        m.exec(global_pos)

    def _mark_hidden(self):
        """숨긴 부품은 목록에서 흐리게."""
        hidden = self.assembly_view.hidden
        for i in range(self.part_list.count()):
            it = self.part_list.item(i)
            it.setForeground(QColor(150, 150, 150) if i in hidden else self.part_list.palette().text().color())
            f = it.font()
            f.setItalic(i in hidden)
            it.setFont(f)

    def select_part(self, idx):
        if self.model is not None and 0 <= idx < len(self.model.solids):
            self.solid_box.setCurrentIndex(idx)

    def current_solid(self):
        if self.model is None:
            return None
        return self.model.solids[max(0, self.solid_box.currentIndex())]

    # ---- 전개

    def run_unfold(self):
        if self.model is None:
            return
        idx = max(0, self.solid_box.currentIndex())
        self.assembly_view.set_highlight(idx)
        self.part_list.blockSignals(True)
        self.part_list.setCurrentRow(idx)
        self.part_list.blockSignals(False)
        thickness = None if self.t_auto.isChecked() else self.t_spin.value()
        # 부품 꺼내기 (형상 보정) · 전개 (성형품은 원스텝 해석이라 몇 초 ~ 십몇 초) 를 뒤 스레드에서 — 창이 멈추지 않고,
        # 오래 걸리면 진행 창의 [그만] 으로 끊는다
        name = self.model.label(idx)
        worker = _UnfoldThread(self.model, idx, thickness, self.bend_panel.settings(), self.mode_box.currentData())
        worker.start()
        dlg = None
        t0 = time.monotonic()
        while not worker.wait(30):
            if dlg is None and time.monotonic() - t0 > 0.6:
                from PySide6.QtWidgets import QProgressDialog
                dlg = QProgressDialog(f"{name} 전개 중… (성형품은 원스텝 해석이라 몇 초 걸립니다)", "그만", 0, 0, self)
                dlg.setWindowTitle("전개")
                dlg.setWindowModality(Qt.WindowModal)
                dlg.setMinimumDuration(0)
                dlg.show()
            QApplication.processEvents()
            if dlg is not None and dlg.wasCanceled():
                worker.abandon()                         # 결과는 버림 (스레드는 끝날 때까지 뒤에서)
                break
        if dlg is not None:
            dlg.close()
        if worker.abandoned:
            self.result = None
            self._set_info("전개를 그만두었습니다. 부품을 다시 고르면 다시 전개합니다.", error=True)
            self.dims = None
            self.flat_view.set_result(None, None, excluded=idx in self.excluded)
            self._fill_table()
            self._fill_dims()
            self._update_actions()
            return
        solid = worker.solid
        if solid is not None:
            if self.use_gl:
                self.model_view.set_parts(worker.mesh or mesh_parts([solid]), worker.lines or [solid_polylines(solid, iso=False)])
            else:
                self.model_view.set_solid(solid)
        self.result = worker.result
        if worker.error is not None:
            kind, msg = worker.error
            if kind == "unfold":
                self._set_info(f"전개하지 못했습니다.<br>{msg}", error=True)
            else:
                self._set_info(f"전개 중 오류가 났습니다.<br>{msg}<br>"
                               "판금(두께 일정, 평면+원통 절곡) 형상인지 확인해 주세요.", error=True)

        self.dims = None
        if self.result is not None:
            try:
                self.dims = dimsmod.compute(self.result, self.bend_panel.settings().mat.density)
            except Exception:
                traceback.print_exc()
        self.flat_view.show_dims = self.dims_box.isChecked()
        self.flat_view.set_result(self.result, self.dims, excluded=idx in self.excluded)
        self._fill_table()
        self._fill_dims()
        self._update_actions()
        self.record_id = None
        if self.result is not None and self.history_box.isChecked():
            try:
                self.record_id = self.history.record(
                    self.model.path, self.result, self.bend_panel.settings(),
                    part_index=self.solid_box.currentIndex() + 1, part_count=len(self.model.solids),
                    part_name=self.model.names[self.solid_box.currentIndex()])
            except Exception:
                traceback.print_exc()
        if self.result is not None:
            r = self.result
            if self.t_auto.isChecked():
                self.t_spin.blockSignals(True)
                self.t_spin.setValue(r.thickness)
                self.t_spin.blockSignals(False)
            w, h = r.size
            m = report.ReportData("", self.model.path, r, self.bend_panel.settings()).metrics
            lines = [
                "<b>성형품 근사 전개</b>" if r.mode == "forming" else "<b>판금 정확 전개</b>",
                f"<b>전개 크기</b> {w:.2f} × {h:.2f} mm",
                f"<b>블랭크</b> {m.blank_area:,.0f} mm² · {m.weight_kg:.3f} kg · 수율 {m.yield_ratio:.0%}",
                f"<b>두께</b> {r.thickness:.3f} mm" + (" (자동 측정)" if thickness is None else ""),
                f"<b>절곡 조건</b> {r.settings_text}",
                f"<b>절곡</b> {len(r.bends)}곳",
                "<span style='color:#999'>UP = 전개도를 보는 쪽으로 세움, "
                "DOWN = 반대쪽으로 세움</span>",
            ]
            rec = self.model.recognized.get(idx, (0, 0))
            lines.insert(0, f"<b>{self.model.label(idx)}</b>")
            if rec[0]:
                lines.append(f"<span style='color:#999'>자유곡면으로 저장된 면 {rec[0]}개를 "
                             "평면·원통·원뿔로 되돌려 계산했습니다.</span>")
            for txt in r.rolled:
                lines.append(txt)
            if not edition.unfold_only():
                try:
                    from . import formsim
                    lines.append(formsim.summary_html(formsim.analyze(r, self.bend_panel.settings())))
                except Exception:
                    traceback.print_exc()
            for wmsg in r.warnings:
                lines.append(f"<span style='color:#e0a040'>⚠ {wmsg}</span>")
            for amsg in getattr(r, "advice", []):
                lines.append(f"<span style='color:#5fa8ff'>ⓘ {amsg}</span>")
            self._set_info("<br>".join(lines))

    def _fill_dims(self):
        rows = self.dims.rows() if self.dims else []
        self.dim_table.setRowCount(len(rows))
        for i, (k, v) in enumerate(rows):
            self.dim_table.setItem(i, 0, QTableWidgetItem(k))
            self.dim_table.setItem(i, 1, QTableWidgetItem(v))

    def _fill_table(self):
        bends = self.result.bends if self.result else []
        self.table.setRowCount(len(bends))
        for row, b in enumerate(bends):
            vals = [f"B{b.number}", "UP (위)" if b.direction == "UP" else "DOWN (아래)",
                    f"{b.angle_deg:.2f}", f"{b.model_radius:.2f}", b.radius_text, f"{b.k:.3f}",
                    _num(b.deduction), _num(b.deduction90), f"{b.allowance:.3f}",
                    f"{b.length:.2f}", b.source]
            for col, v in enumerate(vals):
                item = QTableWidgetItem(v)
                item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, col, item)

    # ---- 저장

    def _default_dxf_name(self):
        base = os.path.splitext(self.model.path)[0]
        if len(self.model.solids) > 1:
            base += f"_{self.solid_box.currentIndex() + 1}"
        return base + "_flat.dxf"

    def save_dxf(self):
        if self.result is None:
            return
        path, flt = QFileDialog.getSaveFileName(
            self, "전개도 저장 (DXF · DWG · STEP)", self._default_dxf_name(),
            "DXF (*.dxf);;DWG — AutoCAD 2018 (*.dwg);;STEP 평판 솔리드 (*.step);;STEP 전개도 선 (*.stp)")
        if not path:
            return
        self.settings.setValue("notes", "true" if self.notes_box.isChecked() else "false")
        ext = os.path.splitext(path)[1].lower()
        if not ext:
            ext = ".dwg" if "DWG" in flt else ".step" if "솔리드" in flt else ".stp" if "선" in flt else ".dxf"
            path += ext
        try:
            from . import drawfmt, dxf2d
            if ext == ".step":                                   # 평판 솔리드 (바깥 − 구멍, 두께)
                drawfmt.flat_step(self.result, path, os.path.splitext(os.path.basename(path))[0])
            else:
                dxf_path = path if ext == ".dxf" else os.path.splitext(path)[0] + ".dxf"
                dxf_export.save(self.result, dxf_path,
                                part_name=os.path.splitext(os.path.basename(self.model.path))[0],
                                notes=self.notes_box.isChecked(), dims=self.dims_box.isChecked(),
                                density=self.bend_panel.settings().mat.density,
                                user_dims=self.flat_view.user_dims)
                if ext == ".dwg":
                    try:
                        drawfmt.dxf_to_dwg(dxf_path, path, dxf2d.USER_CONVERTER)
                    except dxf2d.DwgConverterMissing as e:
                        QMessageBox.information(self, "DWG", str(e))
                        path = dxf_path
                elif ext == ".stp":                              # 전개도 선 (STEP 와이어)
                    drawfmt.dxf_to_step(dxf_path, path)
        except Exception as e:
            QMessageBox.warning(self, "저장 실패", str(e))
            return
        self._note_export(path)
        self.statusBar().showMessage(f"저장했습니다: {path}", 8000)

    def _note_export(self, path):
        if self.record_id is not None:
            try:
                self.history.add_export(self.record_id, path)
            except Exception:
                traceback.print_exc()

    def show_history(self):
        HistoryDialog(self.history, open_source=self._open_part,
                      change_folder=self._change_history_folder, parent=self).exec()

    def _change_history_folder(self, folder):
        self.history.close()
        self.history = History(folder)
        self.settings.setValue("history_dir", folder)
        from . import calibration
        calibration.load(self.history.calib)
        return self.history

    def _open_part(self, path, part_index):
        self.open_file(path)
        if self.model is not None and 1 <= part_index <= len(self.model.solids):
            self.solid_box.setCurrentIndex(part_index - 1)

    def _report_data(self):
        name = os.path.splitext(os.path.basename(self.model.path))[0]
        return report.ReportData(
            name, self.model.path, self.result, self.bend_panel.settings(), self.current_solid(),
            solid_index=self.solid_box.currentIndex() + 1, solid_count=len(self.model.solids),
            part_title=self.model.names[self.solid_box.currentIndex()],
            user_dims=list(self.flat_view.user_dims))

    def save_assembly_pdf(self):
        if self.model is None:
            return
        base = os.path.splitext(self.model.path)[0] + "_assembly.pdf"
        path, _ = QFileDialog.getSaveFileName(self, "조립도 PDF 저장", base, "PDF (*.pdf)")
        if not path:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            report.save_assembly_pdf(self.model, path, parts=self.assembly_parts,
                                     yaw=getattr(self.assembly_view, "yaw", None),
                                     pitch=getattr(self.assembly_view, "pitch", None))
        except Exception as e:
            traceback.print_exc()
            QMessageBox.warning(self, "조립도 저장 실패", str(e))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.statusBar().showMessage(f"조립도를 저장했습니다: {path}", 8000)
        if QMessageBox.question(self, "조립도", "저장했습니다. 지금 열어 볼까요?") == QMessageBox.Yes:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def save_report(self, kind):
        if self.result is None:
            return
        base = self._default_dxf_name().replace("_flat.dxf", "_report")
        filt = "PDF (*.pdf)" if kind == "pdf" else "엑셀 (*.xlsx)"
        path, _ = QFileDialog.getSaveFileName(self, "보고서 저장", f"{base}.{kind}", filt)
        if not path:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            d = self._report_data()
            (report.save_pdf if kind == "pdf" else report.save_xlsx)(d, path)
        except Exception as e:
            traceback.print_exc()
            QMessageBox.warning(self, "보고서 저장 실패", str(e))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self._note_export(path)
        self.statusBar().showMessage(f"보고서를 저장했습니다: {path}", 8000)
        if QMessageBox.question(self, "보고서", "저장했습니다. 지금 열어 볼까요?") == QMessageBox.Yes:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def batch(self):
        start = self.settings.value("last_dir", "")
        paths, _ = QFileDialog.getOpenFileNames(self, "전개할 파일 고르기", start, OPEN_FILTER)
        if not paths:
            return
        out_dir = QFileDialog.getExistingDirectory(self, "DXF 를 저장할 폴더", os.path.dirname(paths[0]))
        if not out_dir:
            return
        thickness = None if self.t_auto.isChecked() else self.t_spin.value()
        with_reports = QMessageBox.question(
            self, "보고서", "DXF 와 함께 부품별 보고서(PDF·엑셀)와\n"
                           "전체 부품 목록(엑셀)도 만들까요?") == QMessageBox.Yes
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            text = batch_convert(paths, out_dir, self.bend_panel.settings(), thickness,
                                 self.notes_box.isChecked(), mode=self.mode_box.currentData(),
                                 reports=with_reports,
                                 history=self.history if self.history_box.isChecked() else None,
                                 progress=lambda: QApplication.processEvents())
        finally:
            QApplication.restoreOverrideCursor()
        QMessageBox.information(self, "한꺼번에 전개 결과", text)

    def toggle_big_3d(self):
        """3D 화면(부품 3D · 조립품 전체)을 큰 창으로 띄우거나, 큰 창이면 닫고 제자리로."""
        from PySide6.QtWidgets import QDialog
        if self._big is not None:
            self._big.close()
            return
        dlg = QDialog(self)
        name = os.path.basename(self.model.path) if self.model else ""
        dlg.setWindowTitle(f"3D 크게 보기 — {name}   (두 번 누르거나 Esc 로 닫기)")
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(0, 0, 0, 0)
        sizes = self.views_split.sizes()
        lay.addWidget(self.left_tabs)          # 원래 자리에서 옮겨 온다

        def back(_=None):
            self.views_split.insertWidget(0, self.left_tabs)
            self.views_split.setSizes(sizes)
            self.left_tabs.show()
            self._big = None

        dlg.finished.connect(back)
        self._big = dlg
        scr = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        dlg.setGeometry(scr)
        dlg.showMaximized()

    def show_help(self):
        from .changes import text as changes_text
        from PySide6.QtGui import QPixmap
        box = QMessageBox(self)
        box.setWindowTitle("도움말")
        box.setIconPixmap(QPixmap.fromImage(company.logo_image(48)))
        from . import setup_guide
        box.setText(HELP_TEXT.format(version=version_text(long=True)) + f"\n\n{company.MAKER}   {company.HOMEPAGE}"
                    + f"\n{setup_guide.CONTACT_LINE}"
                    + "\n\n같이 쓰는 프로그램 (FieldCraft · Serpentine3D · Blender · DWG 변환기) 받는 곳과 설정은 "
                    "[설정·도움말 → 설치 · 설정 안내] 에 있습니다."
                    + "\n\n최근 바뀐 것\n" + changes_text(limit=3))
        box.exec()

    def show_setup_guide(self):
        """설치 · 설정 안내: 같이 받을 프로그램 · 위치 지정법 · 지금 PC 에서 찾았는지 · 문의 메일."""
        from PySide6.QtWidgets import QTextBrowser
        from . import setup_guide, toolinstall
        dlg = QDialog(self)
        dlg.setWindowTitle("설치 · 설정 안내")
        dlg.resize(900, 720)
        rows = "".join(f"<tr><td><b>{n}</b></td><td style='color:{'#2a7' if p != '못 찾음' else '#c33'}'>{p}</td></tr>"
                       for n, p in setup_guide.status())
        view = QTextBrowser()
        view.setOpenExternalLinks(True)
        view.setHtml(setup_guide.html() + f"<h3>이 PC 에서 찾은 것</h3><table cellpadding='4'>{rows}</table>")
        from . import toolinstall_ui
        lay = QVBoxLayout(dlg)
        lay.addWidget(view, 1)
        inst = QHBoxLayout()
        inst.addWidget(QLabel("<b>받아서 설치</b> (공식 배포처에서 받아 내 계정에 설치):"))
        for key in ("fieldcraft", "serp3d", "blender"):
            b = QPushButton(toolinstall_ui.LABELS[key] + f"  {toolinstall.SIZES.get(key, '')}")
            b.clicked.connect(lambda _=False, k=key: (toolinstall_ui.install(dlg, k, self.settings), dlg.accept(), self.show_setup_guide()))
            inst.addWidget(b)
        oda = QPushButton("ODA File Converter 설치 (회사 폴더의 MSI)")
        oda.setToolTip("ODA 사용권이 재배포를 제한해 프로그램이 받아 주지 않습니다 — 회사가 받아 둔 MSI 를 골라 설치합니다")
        oda.clicked.connect(lambda: (toolinstall_ui.install_oda(dlg, self.settings), dlg.accept(), self.show_setup_guide()))
        inst.addWidget(oda)
        inst.addStretch(1)
        lay.addLayout(inst)
        btns = QHBoxLayout()
        btns.addWidget(QLabel("<b>이미 깔려 있으면 위치만</b>:"))
        for text, fn in (("FieldCraft 위치…", self.pick_fieldcraft), ("Serpentine3D 위치…", self.pick_serp),
                         ("Blender 위치…", self.pick_blender), ("DWG 변환기 위치…", self.pick_dwg_converter)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, f=fn: (f(), dlg.accept(), self.show_setup_guide()))
            btns.addWidget(b)
        btns.addStretch(1)
        ok = QPushButton("닫기")
        ok.clicked.connect(dlg.accept)
        btns.addWidget(ok)
        lay.addLayout(btns)
        dlg.exec()

    # ---- 끌어다 놓기

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        urls = ev.mimeData().urls()
        if urls:
            self.open_file(urls[0].toLocalFile())


TABLE_COLUMNS = ["번호", "방향", "각도(°)", "모델 R", "실제 R", "K", "연신",
                 "90° 연신", "펼친 길이", "절곡선 길이", "근거"]


def _num(x):
    return "-" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.3f}"


def batch_convert(paths, out_dir, settings, thickness, notes, mode=AUTO, reports=False,
                  progress=None, history=None):
    ok, failed, items = 0, [], []
    for path in paths:
        name = os.path.splitext(os.path.basename(path))[0]
        try:
            flat = {"thickness": thickness or None} if os.path.splitext(path)[1].lower() in loader.FLAT_EXTENSIONS else None
            model = loader.load(path, flat=flat)
            for i, solid in enumerate(model.solids, 1):
                r = unfold(solid, thickness=thickness, settings=settings, mode=mode)
                suffix = f"_{i}" if len(model.solids) > 1 else ""
                base = os.path.join(out_dir, f"{name}{suffix}")
                dxf_export.save(r, base + "_flat.dxf", part_name=name, notes=notes,
                                density=settings.mat.density)
                if history is not None:
                    rid = history.record(path, r, settings, i, len(model.solids),
                                         part_name=model.names[i - 1])
                    history.add_export(rid, base + "_flat.dxf")
                if reports:
                    d = report.ReportData(name, path, r, settings, solid, i, len(model.solids),
                                          part_title=model.names[i - 1])
                    report.save_pdf(d, base + "_report.pdf")
                    report.save_xlsx(d, base + "_report.xlsx")
                    items.append(d)
                ok += 1
        except Exception as e:
            failed.append(f"{os.path.basename(path)}: {str(e).splitlines()[0]}")
        if progress:
            progress()
    text = f"DXF {ok}개를 만들었습니다.\n저장 위치: {out_dir}"
    if reports:
        # 조립품이면 번호 풍선이 달린 조립도도 함께
        for path in paths:
            try:
                model = loader.load(path)
                if len(model.solids) > 1:
                    name = os.path.splitext(os.path.basename(path))[0]
                    report.save_assembly_pdf(model, os.path.join(out_dir, f"{name}_assembly.pdf"))
            except Exception:
                pass
    if items:
        list_path = os.path.join(out_dir, "parts_list.xlsx")
        report.save_parts_list(items, list_path)
        text += f"\n보고서 {len(items)}건과 부품 목록(parts_list.xlsx)도 만들었습니다."
    if failed:
        text += "\n\n실패한 파일:\n" + "\n".join(failed)
    return text


HELP_TEXT = """\
한일 판금 전개  {version}
제작사 : 한일특장(주)

1. [열기] 로 STEP(.stp) 파일을 엽니다. 창에 끌어다 놓아도 됩니다.
   솔리드웍스·NX·CATIA 파일은 각 프로그램에서 STEP 으로 저장해서 여세요.
2. 아래 [절곡 조건] 에서 계산 방법을 고릅니다. 바꾸면 바로 다시 전개됩니다.
     · K 계수 직접 입력
     · 재질별 K 표 (문헌) — 재질·가공 방식(에어/바텀/코이닝)·R 로 K 결정
     · DIN 6935 공식
   [상형 R · 하형 V 로 실제 R 계산] 을 켜면 모델 R 대신 실제 절곡 R 로
   연신을 다시 계산합니다 (도면의 바깥 치수는 그대로 유지).
   [연신 표] 에서 재질별 두께 × 상형 R 연신을 보고, 현장에서 잰 값을 넣으면
   그 값이 먼저 쓰입니다.
3. 두께는 자동으로 잽니다. 다르면 [자동] 을 끄고 직접 넣으세요.
4. [DXF 저장] 을 누르면 레이저 가공용 DXF 가 만들어집니다.
   전개한 부품은 [전개 기록] 에 자동으로 쌓입니다 (수치 + DXF 사본).
   기록 창에서 찾기, 메모, 엑셀로 내보내기, 원본 다시 열기를 할 수 있습니다.
   [보고서 PDF] · [보고서 엑셀] 은 전개도·치수·무게·절단 길이·절곡 표를 담은 보고서를 만듭니다.
     CUT  레이어 : 절단선 (외곽, 구멍)
     BEND 레이어 : 절곡선
     NOTE 레이어 : 절곡 번호·방향·각도 (가공기로 보낼 때 끄세요)

전개 길이 = 바깥 치수 합 − Σ 연신
연신 = 2·tan(θ/2)·(R + t) − θ·(R + K·t)

전개할 수 있는 형상: 두께가 일정한 판금 부품.
  · 어떤 각도의 절곡이든 (30°, 45°, 120°, 헤밍), 비스듬한 절곡선
  · 원통 절곡, 말아 만든 관, 원뿔(깔때기)·원뿔 절곡

자동차 부품처럼 자유곡면이 있는 성형품은 [전개 방식: 자동] 에서 저절로
"성형품 근사 전개" 로 바뀝니다. 블랭크 모양·크기·무게와 두께 변화 색 지도를
보여 줍니다 (파랑 = 두꺼워짐·주름, 빨강 = 얇아짐·터짐). 근사값이므로
금형 블랭크는 트라이아웃이나 성형 해석으로 확정하세요.
용접으로 붙인 조립품은 부품마다 따로 저장해서 여세요.
"""


class _UpdateCheckThread(QThread):
    done = Signal(object, str)

    def __init__(self, url):
        super().__init__()
        self.url = url

    def run(self):
        from . import updater
        try:
            self.done.emit(updater.fetch(self.url), "")
        except Exception as e:  # noqa: BLE001
            self.done.emit(None, str(e))


class _DownloadThread(QThread):
    progress = Signal(int, int)

    def __init__(self, url, sha256):
        super().__init__()
        self.url, self.sha256 = url, sha256
        self.path, self.error, self._stop = "", "", False

    def cancel(self):
        self._stop = True

    def run(self):
        from . import updater
        try:
            self.path = updater.download(self.url, None, self.sha256,
                                         progress=lambda got, total: (self.progress.emit(got, total), not self._stop)[1])
        except Exception as e:  # noqa: BLE001
            self.error = str(e) or "그만둠"


class _UnfoldThread(QThread):
    """부품 꺼내기 (형상 보정) → 3D 그물 · 선 → 전개. error = ("unfold" | "fail", 글) 또는 None."""

    def __init__(self, model, idx, thickness, settings, mode):
        super().__init__()
        self.setStackSize(THREAD_STACK)
        self.model, self.idx, self.thickness, self.settings_, self.mode = model, idx, thickness, settings, mode
        self.solid = self.result = self.mesh = self.lines = None
        self.error = None
        self.abandoned = False

    def abandon(self):
        self.abandoned = True

    def run(self):
        try:
            self.solid = self.model.solids[self.idx]
        except Exception as e:  # noqa: BLE001
            self.error = ("fail", str(e))
            return
        try:
            self.mesh = mesh_parts([self.solid])
            self.lines = [solid_polylines(self.solid, iso=False)]
        except Exception:  # noqa: BLE001
            self.mesh = self.lines = None
        try:
            self.result = unfold(self.solid, thickness=self.thickness, settings=self.settings_, mode=self.mode)
        except UnfoldError as e:
            self.error = ("unfold", str(e))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.error = ("fail", str(e))


THREAD_STACK = 256 * 1024 * 1024     # 뒤 스레드 스택 (윈도우 기본 1 MB — 큰 STEP 의 깊은 재귀에서 모자람; 예약만 하므로 메모리를 먹지 않음)
BIG_FILE_MB = 150.0                  # 이보다 큰 파일 · 많은 부품은 3D 음영 그물을 만들지 않는다 (선만)
BIG_FILE_PARTS = 2500


class _LoadThread(QThread):
    """파일 읽기 + 조립품 선 · 그물 만들기를 뒤에서. error = (종류, 글) 또는 None."""
    progress = Signal(str)

    def __init__(self, path, sheet_thickness, use_gl):
        super().__init__()
        self.path, self.sheet_thickness, self.use_gl = path, sheet_thickness, use_gl
        self.model = self.polylines = self.meshes = None
        self.error = None
        self.big = False                                 # 큰 파일: 3D 음영 그물 생략 (선만), 곡선 점 줄임
        self.setStackSize(THREAD_STACK)                  # OpenCASCADE 의 깊은 재귀가 기본 1 MB 스택을 넘어 죽지 않게

    def run(self):
        try:
            self.model = loader.load(self.path, sheet_thickness=self.sheet_thickness, progress=self.progress.emit)
        except loader.UnsupportedFormat as e:
            self.error = ("unsupported", str(e))
            return
        except Exception as e:  # noqa: BLE001
            self.error = ("fail", str(e))
            return
        if self.model.surface_t and self.sheet_thickness is None:
            return                                   # 두께를 물은 뒤 다시 읽는다
        try:
            n = len(self.model.solids)
            size_mb = os.path.getsize(self.path) / 1e6 if os.path.isfile(self.path) else 0.0
            self.big = size_mb >= BIG_FILE_MB or n >= BIG_FILE_PARTS
            self.progress.emit(f"부품 {n} 개 — 조립품 그림 만드는 중…" + (" (큰 파일: 간단히)" if self.big else ""))
            self.polylines = assembly_polylines(self.model.raw_solids, samples=4 if self.big else 10)
            if self.use_gl:
                if self.big:                             # 음영 그물은 생략 — 선만으로 보여 메모리 · 그래픽 카드를 아낌
                    empty = np.zeros((0, 3), np.float32)
                    self.meshes = [(empty, empty) for _ in range(n)]
                else:
                    self.progress.emit(f"부품 {n} 개 — 3D 그물 만드는 중…")
                    self.meshes = mesh_parts_cached(self.model.raw_solids, self.model.cache_dir)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            self.polylines = self.meshes = None


def _warm_imports():
    """무거운 모듈 (scipy · 성형 해석 · 치수 · 보고서) 을 창이 뜬 뒤 뒤에서 미리 읽어 두어 첫 파일 열기가 바로 되게."""
    try:
        from . import canonical, dims, forming, formsim, metrics, unfolder  # noqa: F401
        import scipy.sparse, scipy.spatial  # noqa: F401
    except Exception:  # noqa: BLE001
        pass


def _crash_log():
    """프로그램이 죽으면 (파이썬 밖, OpenCASCADE 안) 어디서 죽었는지 crash.log 에 남긴다 — 보고용."""
    try:
        import faulthandler
        d = os.path.join(loader.cache_root(), "..")
        os.makedirs(d, exist_ok=True)
        f = open(os.path.join(d, "crash.log"), "a", encoding="utf-8")
        f.write(f"\n=== {version_text(long=True)} {__import__('datetime').datetime.now():%Y-%m-%d %H:%M} ===\n")
        f.flush()
        faulthandler.enable(file=f, all_threads=True)
        return f
    except Exception:  # noqa: BLE001
        return None


def main():
    app = QApplication(sys.argv)
    _crash_file = _crash_log()  # noqa: F841 — 열어 둔 채로 (faulthandler 가 쓴다)
    app.setApplicationName(APP_NAME)
    icon = os.path.join(os.path.dirname(__file__), "icon.ico")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))
    from PySide6.QtWidgets import QSplashScreen
    splash = QSplashScreen(company.splash_pixmap(f"버전 {version_text(long=True)}"))
    splash.show()
    app.processEvents()
    w = MainWindow()
    w.show()
    QTimer.singleShot(1200, lambda: splash.finish(w))
    import threading
    threading.Thread(target=_warm_imports, daemon=True).start()
    QTimer.singleShot(4000, w.check_update)          # 켜고 4 초 뒤 서버의 새 버전 확인 (자동 업데이트)
    if len(sys.argv) > 1 and os.path.exists(sys.argv[1]):
        w.open_file(sys.argv[1])
    sys.exit(app.exec())
