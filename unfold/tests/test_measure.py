"""전개도 치수 찍기: 선 · 구멍 · 호를 한 번 눌러 바로 길이 · Ø · R."""
import math

import pytest

import models
from hanil_unfold import bendcalc as bc
from hanil_unfold.drawing import Arc, Line, dim_text, pick_entity
from hanil_unfold.unfolder import unfold


def test_pick_line_hole_and_nothing():
    r = unfold(models.channel_holes(), settings=bc.BendSettings(material="SPCC"))
    lines = [e for e in r.entities if isinstance(e, Line)]
    e = max(lines, key=lambda e: math.dist(e.p1, e.p2))
    mid = ((e.p1[0] + e.p2[0]) / 2, (e.p1[1] + e.p2[1]) / 2)
    d = pick_entity(r, mid, 0.5)
    assert d is not None and math.dist(d[0], d[1]) == pytest.approx(math.dist(e.p1, e.p2)) and d[2] == ""
    assert dim_text(d[0], d[1], d[2]).startswith(f"{math.dist(e.p1, e.p2):.2f}")
    holes = [e for e in r.entities if isinstance(e, Arc) and e.full]
    assert holes
    h = holes[0]
    q = (h.center[0] + h.radius * 0.999, h.center[1])
    d = pick_entity(r, q, 0.3)
    assert d is not None and d[2].startswith("Ø") and math.dist(d[0], d[1]) == pytest.approx(2 * h.radius)
    assert dim_text(d[0], d[1], d[2]) == d[2]
    x0, y0, x1, y1 = r.bbox
    assert pick_entity(r, (x1 + 50, y1 + 50), 1.0) is None


def test_flat_view_click_on_edge_adds_dimension():
    """치수 찍기 켜고 선 위를 한 번 누르면 바로 치수가 하나, 빈 곳을 누르면 첫 점만 (두 점 거리)."""
    from PySide6.QtCore import QPointF
    from hanil_unfold.app import FlatView
    r = unfold(models.channel_holes(), settings=bc.BendSettings(material="SPCC"))
    v = FlatView()
    v.resize(800, 600)
    v.set_result(r)
    v.fit()
    v.set_measure(True)
    lines = [e for e in r.entities if isinstance(e, Line)]
    e = max(lines, key=lambda e: math.dist(e.p1, e.p2))
    mid = ((e.p1[0] + e.p2[0]) / 2 + 0.3 * (e.p2[0] - e.p1[0]), (e.p1[1] + e.p2[1]) / 2 + 0.3 * (e.p2[1] - e.p1[1]))
    pos = v._pt(mid)
    v._measure_click(QPointF(pos.x(), pos.y()), False)
    assert len(v.user_dims) == 1 and v._m_first is None
    assert math.dist(v.user_dims[0][0], v.user_dims[0][1]) == pytest.approx(math.dist(e.p1, e.p2), abs=1e-6)
    x0, y0, x1, y1 = r.bbox
    far = v._pt((x1 + 30, y1 + 30))
    v._measure_click(QPointF(far.x(), far.y()), False)
    assert len(v.user_dims) == 1 and v._m_first is not None
    v.close()
