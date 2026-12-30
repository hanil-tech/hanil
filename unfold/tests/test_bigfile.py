"""큰 파일 보호: 삼각형 상한에 맞춰 더 성기게, 큰 파일은 음영 그물 생략, 뒤 스레드 스택 키움."""
import numpy as np

import models
from hanil_unfold import gl_view


def test_mesh_parts_respects_triangle_cap():
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeSphere
    sph = BRepPrimAPI_MakeSphere(50.0).Shape()
    fine = gl_view.mesh_parts([sph], deflection=0.05, max_tris=0)
    n_fine = len(fine[0][0]) // 3
    capped = gl_view.mesh_parts([sph], deflection=0.05, max_tris=400)
    n_cap = len(capped[0][0]) // 3
    assert n_fine > 2000 and n_cap < n_fine / 4 and n_cap > 0
    assert gl_view._triangle_total([sph]) == n_cap


def test_load_thread_big_file_skips_shading(tmp_path, monkeypatch):
    from hanil_unfold import app
    path = models.nested_assembly_step(str(tmp_path / "n.stp"))
    monkeypatch.setattr(app, "BIG_FILE_PARTS", 2)        # 부품 2 개부터 '큰 파일' 로
    w = app._LoadThread(path, None, True)
    assert w.stackSize() == app.THREAD_STACK
    w.run()
    assert w.error is None and w.big and w.polylines is not None
    assert all(len(v) == 0 and len(n) == 0 for v, n in w.meshes) and len(w.meshes) == len(w.model.solids)
    monkeypatch.setattr(app, "BIG_FILE_PARTS", 2500)
    w2 = app._LoadThread(path, None, True)
    w2.run()
    assert not w2.big and any(len(v) for v, _ in w2.meshes)
    # 선만 있는 부품도 3D 화면이 받는다 (빈 삼각형 + 선분)
    v = gl_view.GLView(balloons=False)
    v.set_parts(w.meshes, w.polylines)
    assert len(v.parts) == len(w.meshes) and v.radius > 0 and isinstance(v.parts[0][2], np.ndarray)
    v.close()
