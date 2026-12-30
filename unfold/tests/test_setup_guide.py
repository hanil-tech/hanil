"""설치 · 설정 안내 — 모든 도구에 받는 곳 · 지정법이 있고, 도움말 HTML · README 가 같은 글을 쓴다."""
from hanil_unfold import setup_guide


def test_guide_contents():
    names = [t["name"] for t in setup_guide.TOOLS]
    assert any("FieldCraft" in n for n in names) and any("Serpentine3D" in n for n in names) and any("Blender" in n for n in names)
    for t in setup_guide.TOOLS:
        assert t["why"] and t["get"] and t["set"] and t["check"], t["name"]
    h = setup_guide.html()
    assert "tangency-labs/fieldcraft" in h and "mailto:" + setup_guide.CONTACT_EMAIL in h
    md = setup_guide.markdown()
    assert md.startswith("## 설치") and setup_guide.CONTACT_EMAIL in md
    assert setup_guide.CONTACT_EMAIL in open("README.md", encoding="utf-8").read()
    rows = setup_guide.status()
    assert {n for n, _ in rows} >= {"FieldCraft", "Serpentine3D", "Blender"}
