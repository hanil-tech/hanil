"""도면의 용접 기호 읽기 — DXF · DWG (글자 · 삼각형 기호) 와 PDF (글자) 에서 용접 기호를 찾아 용접 원가에 넣는다.

표기 규칙 (KS B ISO 2553 = ISO 2553, 미국 AWS A2.4):
  · 기준선 (실선) 과 화살표 — 기호가 실선 쪽이면 화살표 쪽, 점선 (ISO) 쪽 / 기준선 위 (AWS) 면 반대쪽
  · 필릿 크기는 기호 왼쪽: ISO 는 a (목 두께) · z (다리 길이) 글자를 앞에 (a5, z7, z = a·√2), AWS 는 숫자만 (다리 길이, 6 △)
  · 길이는 기호 오른쪽: 없으면 이음 전체. 단속 용접 ISO n × l (e): 개수 × 한 개 길이 (사이 틈 e — 피치는 l + e),
    AWS 길이-피치 50-150 (피치 = 중심 간 거리). 양쪽에 어긋나게 쓰면 지그재그 단속
  · 보조 기호: 접점의 ○ 전둘레 용접, 깃발 현장 용접, 꼬리의 숫자는 ISO 4063 용접법 (135 MAG · 111 피복 아크 · 141 TIG)
  · 용접 금속 무게 = 다리² ÷ 2 (덧살 10 % 더함) × 길이 × 7.85 — 아크 시간 = 무게 ÷ 용착 속도 (kg/h)
  출처: ISO 2553 · AWS A2.4 해설 (koyda.com/guides/welding-symbols, steelcalculator.app/reference/weld-symbol-chart,
  spawacz.waw.pl/en/welding-symbols, weldfabworld.com/fillet-weld-consumable-calculation)."""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field

# 글자로 쓰인 기호 (도면 글꼴 · PDF 추출) → 종류
TEXT_SYMBOLS = {"△": "필릿", "▲": "필릿", "▷": "필릿", "◁": "필릿", "▽": "필릿", "▼": "필릿", "V": "V 맞대기",
                "Y": "V 맞대기 (루트면)", "U": "U 맞대기", "J": "J 맞대기", "II": "I 맞대기", "‖": "I 맞대기", "⊔": "플러그",
                "○": "스폿", "◯": "스폿"}
PROCESS = {"135": "MAG", "136": "FCAW", "131": "MIG", "111": "피복 아크", "141": "TIG", "121": "SAW", "CO2": "MAG", "MAG": "MAG",
           "MIG": "MIG", "TIG": "TIG", "SAW": "SAW", "SMAW": "피복 아크", "GMAW": "MAG", "GTAW": "TIG"}
SIZE = re.compile(r"(?<![\w.])(?P<pre>[azsAZS])\s*(?P<size>\d+(?:[.,]\d+)?)(?!\d)")
INTER_ISO = re.compile(r"(?P<n>\d+)\s*[x×X*]\s*(?P<l>\d+(?:[.,]\d+)?)\s*\(\s*(?P<e>\d+(?:[.,]\d+)?)\s*\)")
INTER_AWS = re.compile(r"(?<![\w.])(?P<l>\d+(?:[.,]\d+)?)\s*-\s*(?P<p>\d+(?:[.,]\d+)?)(?![\w.])")
LEN = re.compile(r"(?:[△▲▷◁▽▼]|\bL\s*=?)\s*(?P<len>\d{2,5})(?!\d)|(?P<len2>\d{2,5})\s*(?:mm)?\s*(?:길이|long)")
SITE = re.compile(r"현장|site|field", re.I)
AROUND = re.compile(r"전\s*둘레|all\s*around|all-around|둘레", re.I)
BOTH = re.compile(r"양\s*면|양쪽|both\s*sides?", re.I)
STAGGER = re.compile(r"지그재그|천조|staggered|stagger", re.I)
KEYWORDS = re.compile(r"용접|weld|필릿|fillet|맞대기|butt|groove|플러그|plug|spot|스폿|seam|심", re.I)


@dataclass
class WeldSpec:
    text: str                      # 읽은 글자 그대로
    kind: str = "필릿"
    a: float = 0.0                 # 목 두께 mm (ISO a)
    z: float = 0.0                 # 다리 길이 mm (ISO z · AWS 크기)
    length: float = 0.0            # 용접 길이 합 mm (단속이면 n × l), 0 = 이음 전체 (모름)
    n: int = 0                     # 단속 개수
    seg: float = 0.0               # 단속 한 개 길이
    pitch: float = 0.0             # 중심 간 거리
    sides: int = 1
    around: bool = False
    site: bool = False
    staggered: bool = False
    process: str = ""
    pos: tuple | None = None       # 도면 좌표 (x, y)
    source: str = ""
    notes: list = field(default_factory=list)

    @property
    def leg(self) -> float:
        """다리 길이 (없고 목 두께만 있으면 z = a·√2)."""
        return self.z or (self.a * math.sqrt(2.0) if self.a else 0.0)

    def label(self) -> str:
        out = self.kind
        if self.z:
            out += f" z{self.z:g}"
        elif self.a:
            out += f" a{self.a:g}"
        if self.n:
            out += f" {self.n}×{self.seg:g}" + (f"(피치 {self.pitch:g})" if self.pitch else "")
        elif self.length:
            out += f" L{self.length:g}"
        if self.sides == 2:
            out += " 양면"
        if self.around:
            out += " 전둘레"
        if self.site:
            out += " 현장"
        if self.process:
            out += f" {self.process}"
        return out


def _num(s):
    return float(str(s).replace(",", "."))


def parse_text(text: str, source: str = "", pos=None) -> WeldSpec | None:
    """글자 한 덩이에서 용접 기호를 읽는다 — 크기 (a5 · z6 · 6), 단속 (3×50(100) · 50-150), 길이, 보조 (양면 · 전둘레 · 현장),
    용접법 (135 · MAG …). 용접과 상관없는 글자면 None."""
    if not text:
        return None
    t = str(text).replace("Ⅹ", "x").replace("×", "x").strip()
    spec = WeldSpec(text=t, source=source, pos=pos)
    found = False
    for sym, kind in TEXT_SYMBOLS.items():
        if sym in t and (len(sym) > 1 or not sym.isalpha() or re.search(r"(^|[\s\d])" + re.escape(sym) + r"($|[\s\d])", t)):
            spec.kind = kind
            found = True
            break
    m = SIZE.search(t)
    if m:
        v = _num(m.group("size"))
        if 0.5 <= v <= 30:
            if m.group("pre").lower() == "a":
                spec.a = v
            else:
                spec.z = v
            found = True
    m = INTER_ISO.search(t)
    if m:
        spec.n, spec.seg = int(m.group("n")), _num(m.group("l"))
        e = _num(m.group("e"))
        spec.pitch = spec.seg + e                         # ISO: (e) 는 용접 사이 틈 → 피치 = l + e
        spec.length = spec.n * spec.seg
        found = True
    else:
        m = INTER_AWS.search(t)
        if m and (found or KEYWORDS.search(t)):
            spec.seg, spec.pitch = _num(m.group("l")), _num(m.group("p"))
            spec.length = 0.0                             # 개수는 이음 길이를 알아야 — 길이 ÷ 피치
            found = True
        else:
            m = LEN.search(t)
            if m:
                spec.length = _num(m.group("len") or m.group("len2"))
                found = True
    if not spec.z and not spec.a and found and spec.kind == "필릿":
        m2 = re.search(r"(?<![\w.(])(\d{1,2}(?:[.,]\d)?)\s*(?=[△▲▷◁▽▼])", t)     # AWS: 숫자 △ (다리 길이)
        if m2:
            spec.z = _num(m2.group(1))
    if SITE.search(t):
        spec.site, found = True, True
    if AROUND.search(t):
        spec.around, found = True, True
    if BOTH.search(t):
        spec.sides, found = 2, True
    if STAGGER.search(t):
        spec.staggered, found = True, True
    for key, name in PROCESS.items():
        if re.search(r"(?<![\w])" + re.escape(key) + r"(?![\w])", t):
            spec.process = name
            found = found or bool(spec.z or spec.a or KEYWORDS.search(t))
            break
    if not found and KEYWORDS.search(t) and re.search(r"\d", t):
        found = True
    return spec if found else None


def _triangles(msp, max_side=12.0):
    """DXF 선분 세 개로 된 작은 삼각형 (필릿 기호) 의 자리 — (x, y, 밑변 길이)."""
    import numpy as np
    segs = []
    for e in msp:
        try:
            if e.dxftype() == "LINE":
                a, b = e.dxf.start, e.dxf.end
                segs.append(((a.x, a.y), (b.x, b.y)))
            elif e.dxftype() == "LWPOLYLINE":
                pts = [tuple(p[:2]) for p in e.get_points("xy")]
                if e.closed and len(pts) == 3:
                    segs += [(pts[0], pts[1]), (pts[1], pts[2]), (pts[2], pts[0])]
                elif len(pts) == 4 and math.dist(pts[0], pts[3]) < 1e-6:
                    segs += [(pts[0], pts[1]), (pts[1], pts[2]), (pts[2], pts[3])]
        except Exception:  # noqa: BLE001
            continue
    short = [(a, b) for a, b in segs if 0.5 < math.dist(a, b) <= max_side]
    out = []
    used = set()
    for i, (a1, b1) in enumerate(short):
        for j in range(i + 1, len(short)):
            if j in used:
                continue
            a2, b2 = short[j]
            share = [p for p in (a1, b1) if any(math.dist(p, q) < 0.05 for q in (a2, b2))]
            if not share:
                continue
            p1 = a1 if math.dist(a1, share[0]) > 0.05 else b1
            p2 = a2 if math.dist(a2, share[0]) > 0.05 else b2
            for k in range(j + 1, len(short)):
                if k in used:
                    continue
                a3, b3 = short[k]
                if (math.dist(a3, p1) < 0.05 and math.dist(b3, p2) < 0.05) or (math.dist(a3, p2) < 0.05 and math.dist(b3, p1) < 0.05):
                    used |= {i, j, k}
                    xs = [share[0][0], p1[0], p2[0]]
                    ys = [share[0][1], p1[1], p2[1]]
                    out.append((float(np.mean(xs)), float(np.mean(ys)), max(math.dist(p1, p2), math.dist(a1, b1))))
                    break
    return out


def from_dxf(path: str, converter: str = "") -> list[WeldSpec]:
    """DXF · DWG 의 글자 (TEXT · MTEXT · 블록 속성) 에서 용접 기호를 읽고, 가까운 삼각형 기호가 있으면 필릿으로 확정한다."""
    import ezdxf
    p = path
    if path.lower().endswith(".dwg"):
        from . import dxf2d
        p = dxf2d.dwg_to_dxf(path, converter)
    doc = ezdxf.readfile(p)
    msp = doc.modelspace()
    texts = []
    for e in msp:
        try:
            if e.dxftype() == "TEXT":
                texts.append((e.dxf.text, (e.dxf.insert.x, e.dxf.insert.y)))
            elif e.dxftype() == "MTEXT":
                texts.append((e.plain_text(), (e.dxf.insert.x, e.dxf.insert.y)))
            elif e.dxftype() == "INSERT":
                nm = (e.dxf.name or "").upper()
                vals = [a.dxf.text for a in e.attribs if a.dxf.text]
                if vals and ("WELD" in nm or "용접" in nm or any(parse_text(v) for v in vals)):
                    texts.append((" ".join(vals), (e.dxf.insert.x, e.dxf.insert.y)))
        except Exception:  # noqa: BLE001
            continue
    tris = _triangles(msp)
    out = []
    base = os.path.basename(path)
    for txt, pos in texts:
        spec = parse_text(txt, base, pos)
        if spec is None:
            continue
        if tris and min(math.dist(pos, (x, y)) for x, y, _ in tris) < 25.0:
            if spec.kind not in TEXT_SYMBOLS.values() or spec.kind == "필릿":
                spec.kind = "필릿"
                spec.notes.append("삼각형 기호 옆")
        out.append(spec)
    # 삼각형만 있고 글자가 없으면 (크기 없는 필릿) 도 한 줄
    for x, y, side in tris:
        if not any(s.pos and math.dist(s.pos, (x, y)) < 25.0 for s in out):
            out.append(WeldSpec(text="△ (크기 없음)", kind="필릿", pos=(x, y), source=base, notes=["삼각형 기호만"]))
    return out


def from_pdf(path: str) -> list[WeldSpec]:
    """PDF 글자 (벡터 글자만 — 스캔 그림은 못 읽음) 에서 용접 기호 줄을 읽는다."""
    try:
        from pypdf import PdfReader
    except ImportError as e:       # 배포본에는 들어 있음 (requirements.txt) — 없으면 까닭을 알려 줌
        raise RuntimeError("PDF 글자를 읽는 pypdf 라이브러리가 없습니다 (pip install pypdf)") from e
    out = []
    base = os.path.basename(path)
    for i, page in enumerate(PdfReader(path).pages, 1):
        try:
            txt = page.extract_text() or ""
        except Exception:  # noqa: BLE001
            continue
        for line in txt.splitlines():
            line = line.strip()
            if not line or len(line) > 80:
                continue
            spec = parse_text(line, f"{base} p{i}")
            if spec is not None and (spec.z or spec.a or spec.n or spec.length or spec.kind != "필릿" or KEYWORDS.search(line)):
                out.append(spec)
    return out


def read(path: str, converter: str = "") -> list[WeldSpec]:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        return from_pdf(path)
    if ext in (".dxf", ".dwg"):
        return from_dxf(path, converter)
    raise ValueError("DXF · DWG · PDF 만 읽습니다")


def deposit_kg_per_m(leg: float, reinforcement: float = 1.1, density: float = 7.85) -> float:
    """다리 z 의 필릿 용접 금속 kg/m = z²/2 × 덧살 × 밀도 (weldfabworld · AWI 계산기와 같은 식)."""
    return 0.5 * leg * leg * reinforcement * 1000.0 * density * 1e-6
