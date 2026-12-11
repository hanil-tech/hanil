"""도면 용접 기호 읽기 (ISO 2553 · AWS A2.4 표기) 와 용접 금속 기준 원가."""
import math

import ezdxf
import pytest

from hanil_unfold import weldcalc as wc
from hanil_unfold import weldsym as ws


@pytest.mark.parametrize("text, kind, a, z, length, n, pitch, sides, flags", [
    ("a5", "필릿", 5, 0, 0, 0, 0, 1, ""),
    ("z6 3×50(100)", "필릿", 0, 6, 150, 3, 150, 1, ""),                 # ISO: (e) 는 틈 → 피치 150
    ("6 △ 50-150 현장", "필릿", 0, 6, 0, 0, 150, 1, "site"),             # AWS: 다리 6, 길이-피치
    ("a4 △ 전둘레 135", "필릿", 4, 0, 0, 0, 0, 1, "around,MAG"),
    ("z5 양면 L=300", "필릿", 0, 5, 300, 0, 0, 2, ""),
    ("V 맞대기 a6", "V 맞대기", 6, 0, 0, 0, 0, 1, ""),
    ("TIG 141 z4", "필릿", 0, 4, 0, 0, 0, 1, "TIG"),
])
def test_parse_text(text, kind, a, z, length, n, pitch, sides, flags):
    sp = ws.parse_text(text)
    assert sp is not None and sp.kind == kind and sp.a == a and sp.z == z and sp.length == length and sp.n == n
    assert sp.pitch == pitch and sp.sides == sides
    assert sp.site == ("site" in flags) and sp.around == ("around" in flags)
    if "MAG" in flags or "TIG" in flags:
        assert sp.process in flags
    if a and not z:
        assert sp.leg == pytest.approx(a * math.sqrt(2))


def test_parse_text_ignores_plain_text():
    for t in ("BRACKET", "100", "SPCC t1.6", "M8", "", "2026-11-28"):
        assert ws.parse_text(t) is None, t


def test_from_dxf_text_and_triangle(tmp_path):
    """DXF: 글자 z5 옆에 작은 삼각형 (필릿 기호) 과 기준선, 다른 곳엔 a3 3×40(60) 글자, 상관없는 글자는 무시."""
    doc = ezdxf.new()
    msp = doc.modelspace()
    msp.add_line((0, 0), (40, 0))                                   # 기준선
    msp.add_line((40, 0), (60, -15))                                # 화살표 선
    msp.add_lwpolyline([(10, 0), (16, 0), (16, 5)], close=True)     # 필릿 삼각형 (한 변 6)
    msp.add_text("z5", dxfattribs={"height": 3}).set_placement((3, 1))
    msp.add_text("a3 3x40(60)", dxfattribs={"height": 3}).set_placement((200, 100))
    msp.add_text("PLATE 300×200", dxfattribs={"height": 3}).set_placement((200, 50))
    msp.add_text("부품 번호 1", dxfattribs={"height": 3}).set_placement((0, 80))
    p = tmp_path / "weld.dxf"
    doc.saveas(p)
    specs = ws.from_dxf(str(p))
    by = {s.text: s for s in specs}
    assert "z5" in by and by["z5"].kind == "필릿" and by["z5"].z == 5 and "삼각형 기호 옆" in by["z5"].notes
    assert "a3 3x40(60)" in by and by["a3 3x40(60)"].a == 3 and by["a3 3x40(60)"].n == 3 and by["a3 3x40(60)"].length == 120
    assert not any("PLATE" in k or "부품" in k for k in by)
    seams = wc.seams_from_symbols(specs, default_t=2.0, seam_length=500.0)
    s5 = next(s for s in seams if s.name_b == "z5")
    assert s5.length == 500.0 and s5.leg == 5.0 and s5.kind == "필릿"
    costs, tot = wc.cost(seams, {"dep_rate": 2.5, "arc_ratio": 1.0, "tack_sec": 0, "grind_sec_per_m": 0, "setup_min": 0,
                                 "rate": 36_000, "wire_won_kg": 0, "consumable_per_m": 0}, lot=1)
    c5 = next(c for c in costs if c.seam is s5)
    kg = ws.deposit_kg_per_m(5.0) * 0.5
    assert c5.arc_sec == pytest.approx(kg / 2.5 * 3600) and c5.won == pytest.approx(c5.total_sec * 10)
    assert ws.deposit_kg_per_m(6.0) == pytest.approx(0.5 * 36 * 1.1 * 1000 * 7.85e-6)


def test_from_pdf_text(tmp_path):
    """PDF (글자) 에서 용접 기호 줄만 — 스캔 그림은 못 읽음."""
    from PySide6.QtCore import QMarginsF, QPointF
    from PySide6.QtGui import QFont, QPageSize, QPainter, QPdfWriter
    from hanil_unfold.report import ensure_gui
    ensure_gui()
    p = tmp_path / "d.pdf"
    w = QPdfWriter(str(p))
    w.setPageSize(QPageSize(QPageSize.A4))
    w.setPageMargins(QMarginsF(10, 10, 10, 10))
    pt = QPainter(w)
    pt.setFont(QFont("DejaVu Sans", 12))
    for i, line in enumerate(["SIDE PANEL ASSY", "WELD z6 2x100(50) both sides", "a4 fillet 135", "t3.2 SS275"]):
        pt.drawText(QPointF(100, 300 + 200 * i), line)
    pt.end()
    specs = ws.from_pdf(str(p))
    texts = " | ".join(s.text for s in specs)
    assert any(s.z == 6 and s.n == 2 and s.sides == 2 for s in specs), texts
    assert any(s.a == 4 and s.process == "MAG" for s in specs), texts
    assert not any("SIDE PANEL" in s.text for s in specs)
