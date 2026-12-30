//  ✏️ 원래 글자 고치기 — 페이지 내용(content stream)에서 그 글자를 지우고 새 글자를 써 넣는다
//   · 내용을 낱말(토큰)로 읽고 그래픽 상태(cm·q·Q)와 글자 행렬(BT·Tm·Td·T*·Tf…)을 따라가며
//     글자 그리기(Tj·TJ·'·")가 시작하는 자리를 페이지 좌표로 구한다.
//   · 고칠 네모 안에서 시작하는 글자 그리기는 「글자 없이 같은 폭만큼 옮기기」([-폭] TJ)로 바꾼다
//     → 같은 줄의 뒤 글자들이 제자리에 남는다(폭은 글꼴의 Widths·W 로 계산).
//   ⚠ 폼(XObject) 안의 글자는 건드리지 않는다 — 못 찾으면 흰 상자로 덮는다(부르는 쪽이).
import { PDFName, PDFArray, PDFDict, PDFRef, PDFNumber, PDFRawStream, decodePDFRawStream } from 'pdf-lib';

const N = (s) => PDFName.of(s);
const WS = new Set([0, 9, 10, 12, 13, 32]);
const DELIM = new Set([40, 41, 60, 62, 91, 93, 123, 125, 47, 37]);

//  바이트 → 토큰 [{ k:'num'|'name'|'str'|'hex'|'['|']'|'<<'|'>>'|'op'|'img', v, s, e }]
export function tokenize(b) {
  const out = [];
  let i = 0;
  const n = b.length;
  while (i < n) {
    const c = b[i];
    if (WS.has(c)) { i++; continue; }
    if (c === 37) { while (i < n && b[i] !== 10 && b[i] !== 13) i++; continue; }
    const s = i;
    if (c === 40) {                                        //  ( 글 )
      let depth = 1; i++;
      const bytes = [];
      while (i < n && depth) {
        let ch = b[i];
        if (ch === 92) {
          i++; ch = b[i];
          const map = { 110: 10, 114: 13, 116: 9, 98: 8, 102: 12, 40: 40, 41: 41, 92: 92 };
          if (map[ch] != null) { bytes.push(map[ch]); i++; }
          else if (ch >= 48 && ch <= 55) { let v = 0, k = 0; while (k < 3 && b[i] >= 48 && b[i] <= 55) { v = v * 8 + b[i] - 48; i++; k++; } bytes.push(v & 255); }
          else if (ch === 13 || ch === 10) { i++; if (ch === 13 && b[i] === 10) i++; }
          else { bytes.push(ch); i++; }
          continue;
        }
        if (ch === 40) depth++;
        if (ch === 41 && --depth === 0) { i++; break; }
        bytes.push(ch); i++;
      }
      out.push({ k: 'str', v: bytes, s, e: i });
      continue;
    }
    if (c === 60 && b[i + 1] === 60) { out.push({ k: '<<', s, e: i + 2 }); i += 2; continue; }
    if (c === 62 && b[i + 1] === 62) { out.push({ k: '>>', s, e: i + 2 }); i += 2; continue; }
    if (c === 60) {                                        //  < 16진 >
      i++; let hex = '';
      while (i < n && b[i] !== 62) { if (!WS.has(b[i])) hex += String.fromCharCode(b[i]); i++; }
      i++;
      if (hex.length % 2) hex += '0';
      const bytes = [];
      for (let k = 0; k < hex.length; k += 2) bytes.push(parseInt(hex.slice(k, k + 2), 16));
      out.push({ k: 'str', v: bytes, s, e: i });
      continue;
    }
    if (c === 91 || c === 93) { out.push({ k: c === 91 ? '[' : ']', s, e: i + 1 }); i++; continue; }
    if (c === 47) {
      i++; let v = '';
      while (i < n && !WS.has(b[i]) && !DELIM.has(b[i])) { v += String.fromCharCode(b[i]); i++; }
      out.push({ k: 'name', v, s, e: i });
      continue;
    }
    let w = '';
    while (i < n && !WS.has(b[i]) && !DELIM.has(b[i])) { w += String.fromCharCode(b[i]); i++; }
    if (!w) { i++; continue; }
    if (/^[+-]?(\d+\.?\d*|\.\d+)$/.test(w)) { out.push({ k: 'num', v: parseFloat(w), s, e: i }); continue; }
    if (w === 'BI') {                                      //  인라인 그림 — EI 까지 통째로 건너뜀
      let j = i;
      while (j < n - 2) { if (WS.has(b[j]) && b[j + 1] === 69 && b[j + 2] === 73 && (j + 3 >= n || WS.has(b[j + 3]))) break; j++; }
      out.push({ k: 'img', s, e: j + 3 }); i = j + 3;
      continue;
    }
    out.push({ k: 'op', v: w, s, e: i });
  }
  return out;
}

const mul = (a, b) => [a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3], a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5]];

//  글꼴 정보 — 코드 크기(1·2 바이트)와 폭(1000 단위)
function fontInfo(doc, res, name, cache) {
  if (cache.has(name)) return cache.get(name);
  const ctx = doc.context;
  const lk = (v) => (v instanceof PDFRef ? ctx.lookup(v) : v);
  const num = (v, d) => { v = lk(v); return v instanceof PDFNumber ? v.asNumber() : d; };
  let info = { two: false, w: () => 500 };
  try {
    const fonts = lk(res && res.get(N('Font')));
    const f = fonts instanceof PDFDict ? lk(fonts.get(N(name))) : null;
    if (f instanceof PDFDict) {
      const sub = String(f.get(N('Subtype')) || '');
      if (sub === '/Type0') {
        const desc = lk(f.get(N('DescendantFonts'))), df = desc instanceof PDFArray ? lk(desc.get(0)) : null;
        const dw = df ? num(df.get(N('DW')), 1000) : 1000, map = new Map();
        const W = df ? lk(df.get(N('W'))) : null;
        if (W instanceof PDFArray) {
          const a = W.asArray().map(lk);
          for (let k = 0; k < a.length;) {
            const c0 = num(a[k], 0);
            if (a[k + 1] instanceof PDFArray) { a[k + 1].asArray().forEach((x, j) => map.set(c0 + j, num(x, dw))); k += 2; }
            else { const c1 = num(a[k + 1], c0), w = num(a[k + 2], dw); for (let c = c0; c <= c1; c++) map.set(c, w); k += 3; }
          }
        }
        info = { two: true, w: (code) => (map.has(code) ? map.get(code) : dw) };
      } else {
        const fc = num(f.get(N('FirstChar')), 0), Wd = lk(f.get(N('Widths')));
        const arr = Wd instanceof PDFArray ? Wd.asArray().map((x) => num(x, 0)) : null;
        const desc = lk(f.get(N('FontDescriptor')));
        const miss = desc instanceof PDFDict ? num(desc.get(N('MissingWidth')), 500) : 500;
        info = { two: false, w: (code) => (arr && code - fc >= 0 && code - fc < arr.length ? arr[code - fc] : miss) };
      }
    }
  } catch {}
  cache.set(name, info);
  return info;
}

//  page: pdf-lib PDFPage · rects: [[x0,y0,x1,y1]] (페이지 좌표) → { n: 바꾼 그리기 수, hit: 네모마다 지운 글자가 있었나 }
export function eraseTextIn(doc, page, rects) {
  const ctx = doc.context;
  const lk = (v) => (v instanceof PDFRef ? ctx.lookup(v) : v);
  page.node.normalize();
  const contents = page.node.Contents();
  if (!contents) return { n: 0, hit: rects.map(() => false) };
  const parts = [];
  for (const r of contents.asArray()) {
    const st = lk(r);
    if (!(st instanceof PDFRawStream)) continue;
    let bytes;
    try { bytes = st.dict.get(N('Filter')) ? decodePDFRawStream(st).decode() : st.getContents(); } catch { return { n: 0, hit: rects.map(() => false) }; }
    parts.push(bytes);
  }
  const len = parts.reduce((a, p) => a + p.length + 1, 0);
  const src = new Uint8Array(len);
  let o = 0;
  for (const p of parts) { src.set(p, o); o += p.length; src[o++] = 10; }
  const toks = tokenize(src);
  const res = page.node.Resources();
  const cache = new Map();
  let ctm = [1, 0, 0, 1, 0, 0];
  const stack = [];
  let Tm = [1, 0, 0, 1, 0, 0], Tlm = [1, 0, 0, 1, 0, 0];
  let font = null, fs = 1, Tc = 0, Tw = 0, Th = 1, TL = 0, Ts = 0;
  const repl = [];                                         //  [s, e, 바꿀 글]
  let args = [], argStart = -1;
  const hit = rects.map(() => false);
  const inRect = (x, y) => { let any = false; rects.forEach(([x0, y0, x1, y1], j) => { if (x >= x0 && x <= x1 && y >= y0 && y <= y1) { hit[j] = true; any = true; } }); return any; };
  const hex = (b) => '<' + b.map((v) => (v < 16 ? '0' : '') + v.toString(16)).join('') + '>';
  const show = (arr, opS, opE, prefix) => {
    //  arr: [바이트[] | 숫자] — 글자 하나씩 가운데 자리를 보고, 네모 안 글자만 빈칸(같은 폭)으로 바꾼다
    //   ⚠ 한 TJ 에 여러 칸(표의 칸·양쪽 맞춤)이 들어 있으므로 통째로 지우면 옆 글자까지 사라진다
    const fi = font ? fontInfo(doc, res, font, cache) : { two: false, w: () => 500 };
    const step = fi.two ? 2 : 1;
    const base = mul([1, 0, 0, 1, 0, Ts], mul(Tm, ctm));
    const at = (tx) => [tx * base[0] + base[4], tx * base[1] + base[5]];
    const out = [];                                         //  [바이트[] | 숫자(1/1000 글자 공간)]
    let tx = 0, gone = 0, keep = null, cut = false;
    const flushGone = () => { if (gone) { out.push(-gone / (fs * Th || 1) * 1000); gone = 0; } };
    for (const a of arr) {
      if (!Array.isArray(a)) { const d = (-a / 1000) * fs * Th; tx += d; flushGone(); keep = null; out.push(a); continue; }
      for (let k = 0; k < a.length; k += step) {
        const code = fi.two ? (a[k] << 8) | (a[k + 1] || 0) : a[k];
        const w = ((fi.w(code) / 1000) * fs + Tc + (!fi.two && code === 32 ? Tw : 0)) * Th;
        const [cx, cy] = at(tx + w / 2);
        if (inRect(cx, cy)) { keep = null; gone += w; cut = true; }
        else { flushGone(); if (!keep) { keep = []; out.push(keep); } keep.push(...a.slice(k, k + step)); }
        tx += w;
      }
      keep = null;
    }
    flushGone();
    if (cut) {
      const body = out.map((x) => (typeof x === 'number' ? String(Math.round(x * 1000) / 1000) : hex(x))).join(' ');
      repl.push([opS, opE, prefix + '[' + body + '] TJ']);
    }
    Tm = mul([1, 0, 0, 1, tx, 0], Tm);
  };
  for (let k = 0; k < toks.length; k++) {
    const t = toks[k];
    if (t.k !== 'op') {
      if (argStart < 0) argStart = t.s;
      if (t.k === '[') {                                   //  배열은 통째로 하나의 값
        const arr = [];
        k++;
        while (k < toks.length && toks[k].k !== ']') { const u = toks[k]; if (u.k === 'num') arr.push(u.v); else if (u.k === 'str') arr.push(u.v); k++; }
        args.push(arr);
      } else if (t.k === '<<') {
        let depth = 1; k++;
        while (k < toks.length && depth) { if (toks[k].k === '<<') depth++; else if (toks[k].k === '>>') depth--; k++; }
        k--; args.push(null);
      } else args.push(t.k === 'num' || t.k === 'str' || t.k === 'name' ? t.v : null);
      continue;
    }
    const op = t.v, A = args, opS = argStart < 0 ? t.s : argStart, opE = t.e;
    args = []; argStart = -1;
    switch (op) {
      //  q/Q 는 좌표(ctm)와 글자 상태(글꼴·간격…)를 함께 저장·복원
      case 'q': stack.push([ctm, font, fs, Tc, Tw, Th, TL, Ts]); break;
      case 'Q': { const g = stack.pop(); if (g) [ctm, font, fs, Tc, Tw, Th, TL, Ts] = g; else ctm = [1, 0, 0, 1, 0, 0]; break; }
      case 'cm': if (A.length >= 6) ctm = mul(A.slice(-6), ctm); break;
      case 'BT': Tm = [1, 0, 0, 1, 0, 0]; Tlm = Tm; break;
      case 'Tf': font = A[0]; fs = A[1] || 1; break;
      case 'Tc': Tc = A[0] || 0; break;
      case 'Tw': Tw = A[0] || 0; break;
      case 'Tz': Th = (A[0] || 100) / 100; break;
      case 'TL': TL = A[0] || 0; break;
      case 'Ts': Ts = A[0] || 0; break;
      case 'Td': Tlm = mul([1, 0, 0, 1, A[0] || 0, A[1] || 0], Tlm); Tm = Tlm; break;
      case 'TD': TL = -(A[1] || 0); Tlm = mul([1, 0, 0, 1, A[0] || 0, A[1] || 0], Tlm); Tm = Tlm; break;
      case 'Tm': if (A.length >= 6) { Tlm = A.slice(-6); Tm = Tlm; } break;
      case 'T*': Tlm = mul([1, 0, 0, 1, 0, -TL], Tlm); Tm = Tlm; break;
      case 'Tj': if (Array.isArray(A[0])) show([A[0]], opS, opE, ''); break;
      case 'TJ': if (Array.isArray(A[0])) show(A[0], opS, opE, ''); break;
      case "'": Tlm = mul([1, 0, 0, 1, 0, -TL], Tlm); Tm = Tlm; if (Array.isArray(A[0])) show([A[0]], opS, opE, 'T* '); break;
      case '"': Tw = A[0] || 0; Tc = A[1] || 0; Tlm = mul([1, 0, 0, 1, 0, -TL], Tlm); Tm = Tlm; if (Array.isArray(A[2])) show([A[2]], opS, opE, A[0] + ' Tw ' + A[1] + ' Tc T* '); break;
      default: break;
    }
  }
  if (!repl.length) return { n: 0, hit };
  //  바꾼 내용으로 새 내용 하나(압축)
  const pieces = [];
  let last = 0;
  const lat = (a, b) => { let s = ''; for (let k = a; k < b; k += 0x8000) s += String.fromCharCode.apply(null, src.subarray(k, Math.min(b, k + 0x8000))); return s; };
  for (const [s, e, r] of repl) { pieces.push(lat(last, s), ' ' + r + ' '); last = e; }
  pieces.push(lat(last, src.length));
  const text = pieces.join('');
  const bytes = new Uint8Array(text.length);
  for (let k = 0; k < text.length; k++) bytes[k] = text.charCodeAt(k) & 255;
  const ref = ctx.register(ctx.flateStream(bytes));
  page.node.set(N('Contents'), ctx.obj([ref]));
  return { n: repl.length, hit };
}

// ───────────── 🖼 원래 그림 편집(옮기기·크기·지우기) — 아크로뱃 「PDF 편집」처럼 ─────────────
//   페이지 내용의 맨 위 단계에서 그리는 그림(이미지 XObject 의 Do · 인라인 그림 BI…EI)을 찾는다.
//   ⚠ 폼(XObject) 안에 든 그림은 건드리지 않는다(목록에 안 나옴).
function pageSource(doc, page) {
  const ctx = doc.context;
  const lk = (v) => (v instanceof PDFRef ? ctx.lookup(v) : v);
  page.node.normalize();
  const contents = page.node.Contents();
  if (!contents) return null;
  const parts = [];
  for (const r of contents.asArray()) {
    const st = lk(r);
    if (!(st instanceof PDFRawStream)) continue;
    parts.push(st.dict.get(N('Filter')) ? decodePDFRawStream(st).decode() : st.getContents());
  }
  const len = parts.reduce((a, p) => a + p.length + 1, 0);
  const src = new Uint8Array(len);
  let o = 0;
  for (const p of parts) { src.set(p, o); o += p.length; src[o++] = 10; }
  return { src, toks: tokenize(src), lk };
}

//  → [{ k: 번호, name, m: 그림 한 칸(0..1)을 페이지 좌표로 옮기는 행렬, s, e: 바꿀 바이트 자리 }]
export function listImages(doc, page) {
  const ps = pageSource(doc, page);
  if (!ps) return [];
  const { toks, lk } = ps;
  const res = page.node.Resources();
  const xo = res && lk(res.get(N('XObject')));
  const isImage = (name) => {
    const st = xo instanceof PDFDict ? lk(xo.get(N(name))) : null;
    return !!(st && st.dict && String(st.dict.get(N('Subtype'))) === '/Image');
  };
  const out = [];
  let ctm = [1, 0, 0, 1, 0, 0];
  const stack = [];
  let args = [], argStart = -1;
  for (let k = 0; k < toks.length; k++) {
    const t = toks[k];
    if (t.k === 'img') { out.push({ k: out.length, name: null, m: ctm.slice(), s: t.s, e: t.e }); args = []; argStart = -1; continue; }
    if (t.k !== 'op') {
      if (argStart < 0) argStart = t.s;
      if (t.k === '[') { let d = 1; while (++k < toks.length && d) { if (toks[k].k === '[') d++; else if (toks[k].k === ']') d--; } k--; args.push(null); }
      else if (t.k === '<<') { let d = 1; while (++k < toks.length && d) { if (toks[k].k === '<<') d++; else if (toks[k].k === '>>') d--; } k--; args.push(null); }
      else args.push(t.k === 'num' || t.k === 'name' ? t.v : null);
      continue;
    }
    const A = args, s = argStart < 0 ? t.s : argStart;
    args = []; argStart = -1;
    if (t.v === 'q') stack.push(ctm);
    else if (t.v === 'Q') ctm = stack.pop() || [1, 0, 0, 1, 0, 0];
    else if (t.v === 'cm' && A.length >= 6 && A.slice(-6).every((x) => typeof x === 'number')) ctm = mul(A.slice(-6), ctm);
    else if (t.v === 'Do' && typeof A[0] === 'string' && isImage(A[0])) out.push({ k: out.length, name: A[0], m: ctm.slice(), s, e: t.e });
  }
  return out;
}

const inv = (m) => { const d = m[0] * m[3] - m[1] * m[2]; return [m[3] / d, -m[1] / d, -m[2] / d, m[0] / d, (m[2] * m[5] - m[3] * m[4]) / d, (m[1] * m[4] - m[0] * m[5]) / d]; };
const fmt = (m) => m.map((v) => Math.round(v * 1e5) / 1e5).join(' ');

//  edits: Map(번호 → { del: true } | { x: 페이지 좌표에서 더 옮길 행렬 }) → 바꾼 그림 수
//   그림을 그리던 행렬이 M 일 때 M·X 로 그리려면 그 앞에 「q (M·X·M⁻¹) cm … Q」
export function editImages(doc, page, edits) {
  const ps = pageSource(doc, page);
  if (!ps) return 0;
  const imgs = listImages(doc, page);
  const repl = [];
  for (const im of imgs) {
    const ed = edits.get(im.k);
    if (!ed) continue;
    if (ed.del) { repl.push([im.s, im.e, '']); continue; }
    const y = mul(mul(im.m, ed.x), inv(im.m));
    let orig = '';
    for (let j = im.s; j < im.e; j++) orig += String.fromCharCode(ps.src[j]);
    repl.push([im.s, im.e, 'q ' + fmt(y) + ' cm ' + orig + ' Q']);
  }
  if (!repl.length) return 0;
  repl.sort((a, b) => a[0] - b[0]);
  const { src } = ps;
  const lat = (a, b) => { let s = ''; for (let k = a; k < b; k += 0x8000) s += String.fromCharCode.apply(null, src.subarray(k, Math.min(b, k + 0x8000))); return s; };
  const pieces = [];
  let last = 0;
  for (const [s, e, r] of repl) { pieces.push(lat(last, s), ' ' + r + ' '); last = e; }
  pieces.push(lat(last, src.length));
  const text = pieces.join('');
  const bytes = new Uint8Array(text.length);
  for (let k = 0; k < text.length; k++) bytes[k] = text.charCodeAt(k) & 255;
  const ctx = doc.context;
  page.node.set(N('Contents'), ctx.obj([ctx.register(ctx.flateStream(bytes))]));
  return repl.length;
}
