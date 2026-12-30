//  🖼 개체 편집 — PDF 안에 원래 들어 있는 그림을 골라 옮기기·크기 바꾸기·지우기·복사·잘라내기
//   (아크로뱃 「PDF 편집」·PDF-XChange 「개체 편집」처럼 — 주석이 아니라 페이지 내용 자체가 바뀐다)
//   · 고르기: 페이지 내용의 그림 그리기(Do·인라인 그림)와 그 자리(행렬)를 읽는다(content.js listImages)
//   · 바꾸기: 페이지 작업(pageOp)으로 — 고친 PDF 를 만들고 다시 열어 화면이 곧 결과다. 되돌리기는 Ctrl+Z(페이지 되돌리기)
//   ⚠ 폼(XObject) 안에 든 그림은 고를 수 없다 · 글자 내용은 「글자 고치기」로
import { PDFDocument } from 'pdf-lib';
import { listImages, editImages } from './content.js';

let A = null;
let sel = null;                     //  { d, i, k, rect:[x,y,w,h](% 아님, 화면 px), vpw, vph, rot }
let box = null, bar = null, hover = null;
const cache = new WeakMap();        //  d → { base, doc: Promise<PDFDocument>, lists: Map(i → [...]) }

const mul = (a, b) => [a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3], a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5]];
const inv = (m) => { const q = m[0] * m[3] - m[1] * m[2]; return [m[3] / q, -m[1] / q, -m[2] / q, m[0] / q, (m[2] * m[5] - m[3] * m[4]) / q, (m[1] * m[4] - m[0] * m[5]) / q]; };

export function initObjEdit(api) {
  A = api;
  const v = A.viewer;
  v.addEventListener('mousedown', onDown, true);
  v.addEventListener('mousemove', onHover);
}
const on = () => A.tool() === 'objedit' && A.cur();

async function imagesOf(d, i) {
  let c = cache.get(d);
  if (!c || c.base !== d.base) {
    c = { base: d.base, doc: PDFDocument.load(d.base.slice(0), { updateMetadata: false }), lists: new Map() };
    cache.set(d, c);
  }
  if (!c.lists.has(i)) {
    let doc;
    try { doc = await c.doc; } catch { c.lists.set(i, []); A.toast('이 PDF 는 그림을 고칠 수 없습니다(암호·깨진 파일)'); return []; }
    c.lists.set(i, listImages(doc, doc.getPage(i)));
  }
  return c.lists.get(i);
}
const cachedImages = (d, i) => { const c = cache.get(d); return c && c.base === d.base ? c.lists.get(i) : null; };

async function vpOf(d, i) {
  const pg = await d.pdf.getPage(i + 1);
  return pg.getViewport({ scale: A.scaleOf(d), rotation: (pg.rotate + d.rot) % 360 });
}
function rectOf(m, vp) {
  const xs = [], ys = [];
  for (const [u, w] of [[0, 0], [1, 0], [0, 1], [1, 1]]) {
    const [x, y] = vp.convertToViewportPoint(u * m[0] + w * m[2] + m[4], u * m[1] + w * m[3] + m[5]);
    xs.push(x); ys.push(y);
  }
  const x0 = Math.min(...xs), y0 = Math.min(...ys);
  return [x0, y0, Math.max(...xs) - x0, Math.max(...ys) - y0];
}
//  화면 좌표 → 그 페이지 안 px · 페이지 번호
function pageHit(e) {
  const pgEl = e.target.closest && e.target.closest('.pg');
  if (!pgEl) return null;
  const r = pgEl.getBoundingClientRect();
  return { i: +pgEl.dataset.i, x: e.clientX - r.left, y: e.clientY - r.top, el: pgEl };
}
function pick(list, rects, x, y) {
  for (let k = list.length - 1; k >= 0; k--) {           //  나중에 그린 것(위)부터
    const [rx, ry, rw, rh] = rects[k];
    if (x >= rx && x <= rx + rw && y >= ry && y <= ry + rh) return k;
  }
  return -1;
}

async function onHover(e) {
  if (!on() || drag) return;
  const d = A.cur(), h = pageHit(e);
  if (!h) { showHover(null); return; }
  const list = cachedImages(d, h.i);
  if (!list) { imagesOf(d, h.i); return; }
  const vp = await vpOf(d, h.i);
  const rects = list.map((im) => rectOf(im.m, vp));
  const k = pick(list, rects, h.x, h.y);
  showHover(k >= 0 && !(sel && sel.i === h.i && sel.k === k) ? { el: h.el, r: rects[k] } : null);
}
function showHover(hv) {
  if (!hv) { if (hover) { hover.remove(); hover = null; } return; }
  if (!hover) { hover = document.createElement('div'); hover.className = 'oehover'; }
  if (hover.parentNode !== hv.el) hv.el.append(hover);
  Object.assign(hover.style, { left: hv.r[0] + 'px', top: hv.r[1] + 'px', width: hv.r[2] + 'px', height: hv.r[3] + 'px' });
}

let drag = null;
async function onDown(e) {
  if (!on() || e.button !== 0) return;
  if (e.target.closest && e.target.closest('.oebar')) return;
  const d = A.cur(), h = pageHit(e);
  //  고른 상자·모서리를 잡았으면 옮기기/크기
  const hd = e.target.closest && e.target.closest('.oebox');
  if (hd && sel) { e.preventDefault(); e.stopPropagation(); startDrag(e, e.target.dataset.h || 'move'); return; }
  if (!h) return;
  e.preventDefault(); e.stopPropagation();
  const list = await imagesOf(d, h.i);
  const vp = await vpOf(d, h.i);
  const rects = list.map((im) => rectOf(im.m, vp));
  const k = pick(list, rects, h.x, h.y);
  if (k < 0) { deselect(); A.toast('이 자리에는 고칠 수 있는 그림이 없습니다 — 글자는 「글자 고치기」로', 2500); return; }
  select(d, h.i, k, rects[k], h.el);
  startDrag(e, 'move');
}

function select(d, i, k, r, pgEl) {
  deselect();
  showHover(null);
  sel = { d, i, k, rect: r.slice(), rot: d.rot, zoom: d.zoom };
  box = document.createElement('div');
  box.className = 'oebox';
  for (const c of ['nw', 'ne', 'sw', 'se']) { const hh = document.createElement('i'); hh.dataset.h = c; hh.className = 'oeh ' + c; box.append(hh); }
  bar = document.createElement('div');
  bar.className = 'oebar';
  for (const [t, f, tip] of [['복사', copy, 'Ctrl+C'], ['잘라내기', cut, 'Ctrl+X'], ['삭제', del, 'Delete']]) {
    const b = document.createElement('button'); b.textContent = t; b.title = tip; b.onclick = (ev) => { ev.stopPropagation(); f(); }; bar.append(b);
  }
  pgEl.append(box, bar);
  place();
}
function place() {
  if (!sel || !box) return;
  const [x, y, w, hh] = sel.rect;
  Object.assign(box.style, { left: x + 'px', top: y + 'px', width: w + 'px', height: hh + 'px' });
  Object.assign(bar.style, { left: x + 'px', top: Math.max(0, y - 30) + 'px' });
}
export function deselect() {
  if (box) box.remove();
  if (bar) bar.remove();
  box = bar = null; sel = null;
}

function startDrag(e, mode) {
  const r0 = sel.rect.slice(), sx = e.clientX, sy = e.clientY;
  drag = { mode, moved: false };
  const move = (ev) => {
    let dx = ev.clientX - sx, dy = ev.clientY - sy;
    if (Math.abs(dx) + Math.abs(dy) > 2) drag.moved = true;
    if (!drag.moved) return;
    let [x, y, w, hh] = r0;
    if (mode === 'move') { x += dx; y += dy; }
    else {
      //  모서리: 기본은 가로세로 비율 그대로(Shift 를 누르면 마음대로)
      const L = mode.includes('w'), T = mode.includes('n');
      let nw = Math.max(8, w + (L ? -dx : dx)), nh = Math.max(8, hh + (T ? -dy : dy));
      if (!ev.shiftKey) { const f = Math.max(nw / w, nh / hh); nw = w * f; nh = hh * f; }
      if (L) x = r0[0] + r0[2] - nw;
      if (T) y = r0[1] + r0[3] - nh;
      w = nw; hh = nh;
    }
    sel.rect = [x, y, w, hh];
    place();
  };
  const up = () => {
    document.removeEventListener('mousemove', move, true);
    document.removeEventListener('mouseup', up, true);
    const moved = drag.moved;
    drag = null;
    if (moved) apply(r0, sel.rect);
  };
  document.addEventListener('mousemove', move, true);
  document.addEventListener('mouseup', up, true);
}

//  화면에서 r0 → r1 로 바꾼 것을 PDF 좌표의 행렬로 바꿔 페이지 내용에 넣는다
async function apply(r0, r1) {
  const { d, i, k } = sel;
  const vp = await vpOf(d, i);
  const sx = r1[2] / r0[2], sy = r1[3] / r0[3];
  const T = [sx, 0, 0, sy, r1[0] - r0[0] * sx, r1[1] - r0[1] * sy];
  const V = vp.transform;
  const X = mul(mul(V, T), inv(V));
  await run(d, i, k, { x: X }, '그림 옮기기', true);
}
async function run(d, i, k, ed, label, keep) {
  await A.pageOp(d, label, (doc) => {
    const n = editImages(doc, doc.getPage(i), new Map([[k, ed]]));
    if (!n) throw new Error('그 그림을 찾지 못했습니다');
    return { page: i + 1 };
  });
  deselect();
  if (!keep || A.cur() !== d) return;
  //  다시 연 문서에서 같은 그림을 다시 고른다(이어서 옮기기)
  setTimeout(async () => {
    const list = await imagesOf(d, i);
    const pgEl = d.pages[i] && d.pages[i].div;
    if (!list[k] || !pgEl) return;
    select(d, i, k, rectOf(list[k].m, await vpOf(d, i)), pgEl);
  }, 50);
}
async function del() {
  if (!sel) return;
  const { d, i, k } = sel;
  await run(d, i, k, { del: true }, '그림 지우기', false);
}
//  그림으로 복사 — 그 자리를 2배로 그려 잘라 낸다(이 리더에서 Ctrl+V · 다른 프로그램에도 붙음)
async function copy() {
  if (!sel) return false;
  const { d, i, k } = sel;
  const list = await imagesOf(d, i);
  const pg = await d.pdf.getPage(i + 1);
  const K = 2, vp = pg.getViewport({ scale: K });
  const [x, y, w, hh] = rectOf(list[k].m, vp).map((v) => Math.round(v));
  const cv = await A.renderWithEdits(d, i, K);
  const out = document.createElement('canvas');
  out.width = Math.max(1, Math.min(w, cv.width - x)); out.height = Math.max(1, Math.min(hh, cv.height - y));
  out.getContext('2d').drawImage(cv, -x, -y);
  const blob = await new Promise((r) => out.toBlob(r, 'image/png'));
  A.setClipImage(blob);
  A.toast('그림을 복사했습니다 — Ctrl+V 로 붙여 넣기(다른 프로그램에도)');
  //  ⚠ 클립보드 쓰기는 창이 앞에 없으면 끝나지 않을 수 있다 → 기다리지 않는다
  try { navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]).catch(() => {}); } catch { /* 권한이 없으면 이 리더 안에서만 */ }
  return true;
}
async function cut() { if (await copy()) await del(); }

//  키보드 — 고른 그림이 있을 때만
export function onKey(e) {
  if (!on()) return false;
  if (/^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement.tagName)) return false;
  const c = e.ctrlKey || e.metaKey, k = e.key;
  if (c && (k === 'z' || k === 'Z')) { e.preventDefault(); A.pageUndo(); deselect(); return true; }
  if (!sel) return false;
  if (k === 'Escape') { e.preventDefault(); deselect(); return true; }
  if (k === 'Delete' || k === 'Backspace') { e.preventDefault(); del(); return true; }
  if (c && (k === 'c' || k === 'C')) { e.preventDefault(); copy(); return true; }
  if (c && (k === 'x' || k === 'X')) { e.preventDefault(); cut(); return true; }
  if (k.startsWith('Arrow')) {
    e.preventDefault();
    const s = e.shiftKey ? 10 : 1, r0 = sel.rect.slice();
    const dx = k === 'ArrowLeft' ? -s : k === 'ArrowRight' ? s : 0, dy = k === 'ArrowUp' ? -s : k === 'ArrowDown' ? s : 0;
    //  여러 번 눌러도 한 번에(0.5초 쉬면) 넣는다
    if (!sel.nudge) sel.nudge = { r0 };
    sel.rect = [sel.rect[0] + dx, sel.rect[1] + dy, sel.rect[2], sel.rect[3]];
    place();
    clearTimeout(sel.nudgeT);
    sel.nudgeT = setTimeout(() => { if (sel && sel.nudge) { const a = sel.nudge.r0; sel.nudge = null; apply(a, sel.rect); } }, 500);
    void r0;
    return true;
  }
  return false;
}
//  확대·회전·문서가 바뀌면 고른 것을 놓는다(자리가 달라짐)
export function check() { if (sel && (A.cur() !== sel.d || sel.d.rot !== sel.rot || sel.d.zoom !== sel.zoom)) deselect(); }
