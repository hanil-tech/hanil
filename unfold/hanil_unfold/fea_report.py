"""해석 결과 문서 (PDF · Word) 와 두 결과 비교, 결과 보관함.

- result_rows(res): 수치 표 [항목, 값, 비고] — 창의 [수치] 탭과 문서가 같은 표를 쓴다.
- save_pdf / save_docx: 한 결과를 문서로 (판정 · 입력 · 수치 표 · 그림 · 경고 · 풀이 설명).
- compare_rows(a, b): 두 결과를 항목별로 나란히 + 차이 (값 글에서 첫 숫자를 읽어 B − A 와 %).
- save_compare_pdf / save_compare_docx: 비교 문서 (표 + 같은 이름의 그림을 좌우로).
- Store: 결과 보관함 (%LOCALAPPDATA%\\HanilUnfold\\fea_results\\*.json, 그림은 base64) — 프로그램을 껐다 켜도 남아,
  다른 부품 · 다른 두께 · 다른 재질로 돌린 결과와 비교할 수 있다.
"""
from __future__ import annotations

import base64
import dataclasses
import json
import math
import os
import re
import time

from . import fieldcraftbridge as fb

GRAVITY = fb.GRAVITY
_NUM = re.compile(r"[-+]?\d[\d,]*\.?\d*(?:[eE][-+]?\d+)?")


# ---------------------------------------------------------------- 수치 표

def _pt(p):
    return f"({p[0]:.1f}, {p[1]:.1f}, {p[2]:.1f})" if p else "—"


def result_rows(res: fb.FeaResult) -> list:
    """[항목, 값, 비고] 목록 — 첫 줄은 판정."""
    word, why = res.verdict()
    fmag = math.sqrt(sum(a * a for a in res.force))
    common = [
        ["재질", f"{res.material}", f"E {res.e_mpa / 1000:,.0f} GPa · 항복 {res.yield_mpa:,.0f} MPa"],
        ["면", f"{'뜨거운' if res.kind in ('heat', 'thermal') else '하중'} {len(res.load)} 개 · 구속 {len(res.clamp)} 개",
         ", ".join(res.load[:4]) + (" …" if len(res.load) > 4 else "")],
        ["메시", f"격자 셀 {res.elements:,} 개" if res.element == "grid" else f"{res.elements:,} 요소 · {res.nodes:,} 절점",
         f"{res.size:g} mm · " + (f"쉘 tri3 (중립면, 두께 {res.thickness:g} mm)" if res.element == "shell" else
                                 "격자 finite cell (셀 2 차, 메시 없이)" if res.element == "grid" else
                                 ('2 차 tet10' if res.order == 'quadratic' else '1 차 tet4'))
         + (f" · 최소 야코비 {res.min_jacobian:.2f}" if res.min_jacobian else "")],
        ["시간", " · ".join(f"{k} {v:.0f} s" for k, v in res.times.items()), ""],
    ]
    if res.rows:
        return [["판정", word, why]] + [list(r) for r in res.rows] + common
    return [
        ["판정", word, why],
        ["최대 von Mises 응력", f"{res.max_vm:,.1f} MPa", f"절점 {res.vm_node} {_pt(res.vm_point)}"],
        ["재질 항복 강도", f"{res.yield_mpa:,.0f} MPa", f"{res.material} · E {res.e_mpa / 1000:,.0f} GPa"],
        ["안전율 (항복 ÷ 최대 응력)", f"{res.safety:.2f}", word],
        ["최대 변위 (처짐)", f"{res.max_u:.3f} mm", f"절점 {res.u_node} {_pt(res.u_point)}"],
        ["하중 (합력)", f"{fmag:,.1f} N  (≈ {fmag / GRAVITY:,.1f} kgf)", f"벡터 {_pt(res.force)} · 면 {len(res.load)} 개"],
        ["반력 합 (구속 면)", _pt(res.reaction) + " N", f"평형 오차 {res.balance_err * 100:.3f} % · 면 {len(res.clamp)} 개"],
        ["반력 모멘트", _pt(res.moment) + " N·mm" if res.moment else "—", "원점 기준"],
    ] + common[2:]


def input_rows(res: fb.FeaResult) -> list:
    """이 해석에 쓴 입력 (종류별 칸) [이름, 값]."""
    from .fea_dialog import FeaDialog
    names = FeaDialog.OPT_LABELS
    out = []
    fmag = math.sqrt(sum(a * a for a in res.force))
    if fmag:
        out.append(["하중 (합력)", f"{fmag:,.1f} N (≈ {fmag / GRAVITY:,.1f} kgf) · 방향 {_pt(tuple(x / fmag for x in res.force))}"])
    for k in FeaDialog.KIND_FIELDS.get(res.kind, []):
        v = res.opts.get(k)
        if v is not None:
            out.append([names.get(k, k), f"{v:g}"])
    return out


# ---------------------------------------------------------------- 문서 (HTML → PDF)

def _esc(s):
    import html
    return html.escape(str(s))


def _html_table(head, rows, widths=None):
    th = "".join(f"<th style='background:#e8eef5;border:1px solid #999;padding:4px'>{_esc(h)}</th>" for h in head)
    body = ""
    for r in rows:
        body += "<tr>" + "".join(f"<td style='border:1px solid #bbb;padding:4px;vertical-align:top'>{_esc(c)}</td>" for c in r) + "</tr>"
    return f"<table cellspacing='0' width='100%' style='border-collapse:collapse;font-size:9.5pt'><tr>{th}</tr>{body}</table>"


def _header_html(title, sub=""):
    from .report import version_text
    return (f"<table width='100%'><tr><td style='font-size:17pt;font-weight:bold'>{_esc(title)}</td>"
            f"<td align='right' style='font-size:9pt;color:#444'>제작사 : 한일특장(주)<br/>{time.strftime('%Y-%m-%d %H:%M')} · 한일 판금 전개 "
            f"{_esc(version_text())}</td></tr></table>"
            + (f"<div style='color:#444;font-size:10pt'>{_esc(sub)}</div>" if sub else "") + "<hr/>")


def _about(kind):
    from .fea_dialog import FeaDialog
    return FeaDialog.KIND_ABOUT.get(kind, "")


def report_html(res: fb.FeaResult, name: str = "", images: dict | None = None) -> str:
    """한 결과의 HTML. images: 그림 이름 → 자원 이름 (img src); None 이면 그림 없이."""
    word, why = res.verdict()
    color = {"안전": "#3c9a50", "주의": "#c08000", "위험": "#c03030", "항복 초과": "#a00000"}.get(word, "#303030")
    h = _header_html(f"{res.label} 해석 보고서 — {name or res.body}", f"FieldCraft 유한요소 {res.version} · mm · N · MPa")
    h += f"<p style='font-size:13pt;font-weight:bold;color:{color}'>판정: {_esc(word)}</p><p>{_esc(why)}</p>"
    ins = input_rows(res)
    if ins:
        h += "<h3>입력</h3>" + _html_table(["항목", "값"], ins)
    h += "<h3>결과</h3>" + _html_table(["항목", "값", "비고"], result_rows(res))
    if images:
        h += "<h3>그림</h3>"
        for title, src in images.items():
            h += f"<p><b>{_esc(title)}</b><br/><img src='{src}' width='640'/></p>"
    if res.warnings:
        h += "<h3>경고</h3><ul>" + "".join(f"<li>{_esc(w)}</li>" for w in res.warnings) + "</ul>"
    h += f"<h3>어떻게 풀었나</h3><p style='font-size:9.5pt;color:#333'>{_esc(_about(res.kind))}</p>"
    h += ("<p style='font-size:8.5pt;color:#666'>풀이 엔진: FieldCraft (https://github.com/tangency-labs/fieldcraft, MIT/Apache-2.0). "
          "이 보고서는 유한요소 어림이며 실제 시험을 대신하지 않는다.</p>")
    return h


def _pdf_from_html(html_text: str, path: str, resources: dict, title: str):
    from PySide6.QtCore import QMarginsF, QUrl
    from PySide6.QtGui import QImage, QPageLayout, QPageSize, QPdfWriter, QTextDocument

    from .report import _font, ensure_gui
    ensure_gui()
    pdf = QPdfWriter(path)
    pdf.setResolution(150)
    pdf.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(14, 12, 14, 12), QPageLayout.Millimeter))
    pdf.setTitle(title)
    pdf.setCreator("한일 판금 전개")
    doc = QTextDocument()
    doc.setDefaultFont(_font(10))
    for src, png in resources.items():
        img = QImage()
        img.loadFromData(png, "PNG")
        doc.addResource(QTextDocument.ImageResource, QUrl(src), img)
    doc.setHtml(html_text)
    doc.setPageSize(pdf.pageLayout().paintRectPixels(pdf.resolution()).size())
    doc.print_(pdf)


def save_pdf(res: fb.FeaResult, path: str, name: str = ""):
    srcs = {title: f"fea://{i}.png" for i, title in enumerate(res.images)}
    _pdf_from_html(report_html(res, name, srcs), path, {srcs[t]: png for t, png in res.images.items()},
                   f"{res.label} 해석 — {name}")
    return path


def save_docx(res: fb.FeaResult, path: str, name: str = ""):
    """Word 문서 (python-docx). 없으면 ImportError."""
    import io

    from docx import Document
    from docx.shared import Mm

    d = Document()
    d.add_heading(f"{res.label} 해석 보고서 — {name or res.body}", 0)
    d.add_paragraph(f"제작사 : 한일특장(주) · {time.strftime('%Y-%m-%d %H:%M')} · FieldCraft {res.version} · mm · N · MPa")
    word, why = res.verdict()
    p = d.add_paragraph()
    p.add_run(f"판정: {word}").bold = True
    d.add_paragraph(why)
    ins = input_rows(res)
    if ins:
        d.add_heading("입력", 2)
        _docx_table(d, ["항목", "값"], ins)
    d.add_heading("결과", 2)
    _docx_table(d, ["항목", "값", "비고"], result_rows(res))
    if res.images:
        d.add_heading("그림", 2)
        for title, png in res.images.items():
            d.add_paragraph(title)
            d.add_picture(io.BytesIO(png), width=Mm(160))
    if res.warnings:
        d.add_heading("경고", 2)
        for w in res.warnings:
            d.add_paragraph(w, style="List Bullet")
    d.add_heading("어떻게 풀었나", 2)
    d.add_paragraph(_about(res.kind))
    d.add_paragraph("풀이 엔진: FieldCraft (https://github.com/tangency-labs/fieldcraft, MIT/Apache-2.0). 유한요소 어림이며 실제 시험을 대신하지 않는다.")
    d.save(path)
    return path


def _docx_table(d, head, rows):
    t = d.add_table(rows=1, cols=len(head))
    t.style = "Table Grid"
    for i, h in enumerate(head):
        t.rows[0].cells[i].text = str(h)
        for r in t.rows[0].cells[i].paragraphs[0].runs:
            r.bold = True
    for row in rows:
        cells = t.add_row().cells
        for i, c in enumerate(row[:len(head)]):
            cells[i].text = str(c)
    return t


# ---------------------------------------------------------------- 비교

def first_number(text) -> float | None:
    m = _NUM.search(str(text).replace("−", "-"))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def compare_rows(a: fb.FeaResult, b: fb.FeaResult) -> list:
    """[항목, A 값, B 값, 차이 (B − A)]. 같은 항목 이름끼리 맞추고 한쪽에만 있으면 '—'."""
    ra = {r[0]: r[1] for r in result_rows(a)}
    rb = {r[0]: r[1] for r in result_rows(b)}
    order = [k for k in ra] + [k for k in rb if k not in ra]
    out = []
    for k in order:
        va, vb = ra.get(k, "—"), rb.get(k, "—")
        na, nb = first_number(va), first_number(vb)
        if k in ("판정", "재질", "면", "시간"):
            diff = "같음" if va == vb else "다름"
        elif na is not None and nb is not None:
            d = nb - na
            pct = f" ({d / abs(na) * 100:+.1f} %)" if na else ""
            diff = f"{d:+,.4g}{pct}"
        else:
            diff = "—"
        out.append([k, va, vb, diff])
    return out


def compare_html(a: fb.FeaResult, b: fb.FeaResult, name_a: str, name_b: str, images: dict | None = None) -> str:
    h = _header_html(f"해석 비교 — {name_a}  vs  {name_b}", f"A: {a.label} · B: {b.label} · FieldCraft {a.version}")
    wa, ya = a.verdict()
    wb, yb = b.verdict()
    h += _html_table(["", "A: " + name_a, "B: " + name_b],
                     [["해석", a.label, b.label], ["판정", wa, wb], ["까닭", ya, yb],
                      ["재질 · 두께 어림", f"{a.material} · 메시 {a.size:g} mm", f"{b.material} · 메시 {b.size:g} mm"]])
    h += "<h3>항목별 비교</h3>" + _html_table(["항목", "A", "B", "차이 (B − A)"], compare_rows(a, b))
    ia, ib = input_rows(a), input_rows(b)
    if ia or ib:
        da, db = dict(ia), dict(ib)
        keys = list(da) + [k for k in db if k not in da]
        h += "<h3>입력</h3>" + _html_table(["항목", "A", "B"], [[k, da.get(k, "—"), db.get(k, "—")] for k in keys])
    if images:
        h += "<h3>그림 (왼쪽 A · 오른쪽 B)</h3>"
        for title, (sa, sb) in images.items():
            h += (f"<p><b>{_esc(title)}</b></p><table width='100%'><tr>"
                  f"<td width='50%'>{'<img src=%r width=%r/>' % (sa, 330) if sa else '—'}</td>"
                  f"<td width='50%'>{'<img src=%r width=%r/>' % (sb, 330) if sb else '—'}</td></tr></table>")
    h += "<p style='font-size:8.5pt;color:#666'>차이의 % 는 A 기준. 메시 크기 · 요소 차수가 다르면 수치 차이에 메시 영향이 섞인다.</p>"
    return h


def paired_images(a: fb.FeaResult, b: fb.FeaResult) -> dict:
    """같은 이름의 그림을 (A, B) 로 짝짓는다 (한쪽만 있으면 None)."""
    names = list(a.images) + [n for n in b.images if n not in a.images]
    return {n: (a.images.get(n), b.images.get(n)) for n in names}


def save_compare_pdf(a, b, path, name_a="A", name_b="B"):
    pairs = paired_images(a, b)
    res, srcs = {}, {}
    for i, (title, (pa, pb)) in enumerate(pairs.items()):
        sa = sb = None
        if pa:
            sa = f"cmp://a{i}.png"
            res[sa] = pa
        if pb:
            sb = f"cmp://b{i}.png"
            res[sb] = pb
        srcs[title] = (sa, sb)
    _pdf_from_html(compare_html(a, b, name_a, name_b, srcs), path, res, f"해석 비교 — {name_a} vs {name_b}")
    return path


def save_compare_docx(a, b, path, name_a="A", name_b="B"):
    import io

    from docx import Document
    from docx.shared import Mm

    d = Document()
    d.add_heading(f"해석 비교 — {name_a} vs {name_b}", 0)
    d.add_paragraph(f"제작사 : 한일특장(주) · {time.strftime('%Y-%m-%d %H:%M')} · A: {a.label} · B: {b.label}")
    wa, ya = a.verdict()
    wb, yb = b.verdict()
    _docx_table(d, ["", "A: " + name_a, "B: " + name_b], [["해석", a.label, b.label], ["판정", wa, wb], ["까닭", ya, yb]])
    d.add_heading("항목별 비교", 2)
    _docx_table(d, ["항목", "A", "B", "차이 (B − A)"], compare_rows(a, b))
    pairs = paired_images(a, b)
    if pairs:
        d.add_heading("그림 (왼쪽 A · 오른쪽 B)", 2)
        for title, (pa, pb) in pairs.items():
            d.add_paragraph(title)
            t = d.add_table(rows=1, cols=2)
            for cell, png in zip(t.rows[0].cells, (pa, pb)):
                if png:
                    cell.paragraphs[0].add_run().add_picture(io.BytesIO(png), width=Mm(78))
                else:
                    cell.text = "—"
    d.save(path)
    return path


def compare_text(a, b, name_a="A", name_b="B") -> str:
    lines = [f"해석 비교 — A: {name_a} ({a.label}) / B: {name_b} ({b.label})", ""]
    for k, va, vb, diff in compare_rows(a, b):
        lines.append(f"{k}: A {va} | B {vb} | 차이 {diff}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 결과 보관함

def store_dir():
    from .loader import cache_root
    d = os.path.join(os.path.dirname(cache_root()), "fea_results")
    os.makedirs(d, exist_ok=True)
    return d


def to_dict(res: fb.FeaResult, name: str, thickness: float = 0.0) -> dict:
    d = dataclasses.asdict(res)
    d["images"] = {k: base64.b64encode(v).decode("ascii") for k, v in res.images.items()}
    d["movies"] = {k: base64.b64encode(v).decode("ascii") for k, v in res.movies.items()}
    d["_name"], d["_thickness"], d["_saved"] = name, thickness, time.time()
    return d


def from_dict(d: dict) -> tuple:
    """→ (FeaResult, 이름, 두께, 저장 시각)."""
    d = dict(d)
    name, th, saved = d.pop("_name", ""), d.pop("_thickness", 0.0), d.pop("_saved", 0.0)
    d["images"] = {k: base64.b64decode(v) for k, v in d.get("images", {}).items()}
    d["movies"] = {k: base64.b64decode(v) for k, v in d.get("movies", {}).items()}
    d["force"], d["judge"] = tuple(d.get("force", ())), tuple(d.get("judge", ()))
    fields = {f.name for f in dataclasses.fields(fb.FeaResult)}
    res = fb.FeaResult(**{k: v for k, v in d.items() if k in fields})
    return res, name, th, saved


def store_save(res: fb.FeaResult, name: str, thickness: float = 0.0, keep: int = 40) -> str:
    """결과를 보관함에 저장 → 파일 경로. 오래된 것은 keep 개만 남기고 지운다."""
    safe = "".join(c if c.isalnum() else "_" for c in f"{name}_{res.label}").strip("_")[:60]
    path = os.path.join(store_dir(), f"{time.strftime('%Y%m%d_%H%M%S')}_{safe}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(to_dict(res, name, thickness), f, ensure_ascii=False)
    files = sorted(store_list_files())
    for old in files[:-keep]:
        try:
            os.remove(old)
        except OSError:
            pass
    return path


def store_list_files():
    d = store_dir()
    return [os.path.join(d, f) for f in os.listdir(d) if f.endswith(".json")]


def store_entries() -> list:
    """보관함 목록 (새것 먼저): [{path, label, name, kind, saved}] — 그림은 읽지 않고 머리만."""
    out = []
    for p in sorted(store_list_files(), reverse=True):
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            kind = d.get("kind", "static")
            label = fb.ANALYSIS_BY_KEY.get(kind, fb.ANALYSES[0])[1]
            word = tuple(d.get("judge") or ()) or ("",)
            out.append({"path": p, "name": d.get("_name", ""), "kind": kind, "saved": d.get("_saved", 0.0), "material": d.get("material", ""),
                        "thickness": d.get("_thickness", 0.0),
                        "label": f"{time.strftime('%m-%d %H:%M', time.localtime(d.get('_saved', 0)))} · {d.get('_name', '')} · {label} · "
                                 f"{d.get('material', '')} t{d.get('_thickness', 0):g}" + (f" · {word[0]}" if word[0] else "")})
        except (OSError, ValueError):
            continue
    return out


def store_load(path: str):
    with open(path, encoding="utf-8") as f:
        return from_dict(json.load(f))
