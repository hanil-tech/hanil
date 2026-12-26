//  📕 한일 PDF 리더 — 화면
//   엔진: pdf.js(Mozilla, Apache-2.0). 파일은 이 PC 밖으로 나가지 않는다(서버 없음).
//   ⭐ 오른쪽 「검색」 칸: 열린 문서·폴더 통째·고른 파일들에서 글자(도면 번호 등)를 찾아 문서별로 늘어놓는다.
import * as pdfjsLib from 'pdfjs-dist/legacy/build/pdf.mjs';
import { pageRaw, prepare, searchRaw, snippet } from './search.js';
import * as EDIT from './edit.js';
import * as OFFICE from './office.js';
import * as SIGN from './sign.js';
import { collectGarbage } from './gc.js';
import * as OE from './objedit.js';
import { PDFDocument, degrees, StandardFonts, rgb as pdfRgb, PDFName, PDFDict, PDFArray, PDFRef, PDFNumber, PDFRawStream, PDFString, PDFHexString } from 'pdf-lib';

const { getDocument, TextLayer, PDFWorker, PDFDateString, AnnotationLayer, AnnotationMode } = pdfjsLib;
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const h = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') e.className = v; else if (k === 'text') e.textContent = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else if (v != null) e.setAttribute(k, v);
  }
  for (const c of kids) if (c != null) e.append(c);
  return e;
};
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const CSS_PX = 96 / 72;
const viewer = $('#viewer');
//  🏭 만든 곳 — 화면·정보 창·저장한 PDF 의 「PDF 변환기」에 들어간다
const MAKER = '한일특장(주)';
//  윈도우 프로그램(hanil-pdf.exe)·크롬 확장 안에서 돌면 그쪽이 넣어 주는 것(저장·열기)
const HOST = window.HANIL_HOST || null;
//  새 판 받는 곳(저장소 release 폴더)
const REL_URL = 'https://github.com/hanil-tech/hanil/raw/claude/magical-pascal-b2ksp0/release/';

// ───────────────────────── 엔진 준비 ─────────────────────────
//  ⚠ 단독 한 장(file://)에서도 돌게 일꾼(worker)·글꼴 표(CMap)·기본 글꼴을 모두 HTML 안에 품는다
const b64 = (s) => { const bin = atob(s); const u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return u; };
class CMapFactory {
  async fetch({ name }) {
    const d = window.PDF_CMAPS && window.PDF_CMAPS[name];
    if (!d) throw new Error('글꼴 표(CMap) 없음: ' + name);
    return { cMapData: b64(d), isCompressed: true };
  }
}
class FontFactory {
  async fetch({ filename }) {
    const d = window.PDF_FONTS && window.PDF_FONTS[filename];
    if (!d) throw new Error('기본 글꼴 없음: ' + filename);
    return b64(d);
  }
}
let pdfWorker = null;
function worker() {
  if (!pdfWorker) {
    //  크롬 확장·포털: 일꾼 파일이 따로 있다 · 단독 한 장: HTML 안에 글로 들어 있다
    const url = window.PDF_WORKER_URL || URL.createObjectURL(new Blob([$('#pdfworker').textContent], { type: 'text/javascript' }));
    //  ⭐ 일꾼 하나를 모든 문서가 함께 쓴다 — 문서를 닫아도 일꾼은 안 죽는다(getDocument 에 worker 를 직접 넘김)
    pdfWorker = new PDFWorker({ port: new Worker(url) });
  }
  return pdfWorker;
}
function loadPdf(bytes, name, { askPw = true } = {}) {
  const task = getDocument({
    data: bytes, worker: worker(), CMapReaderFactory: CMapFactory, StandardFontDataFactory: FontFactory,
    useWorkerFetch: false, enableXfa: false,
    isEvalSupported: !window.HANIL_EXT,            //  ⚠ 크롬 확장은 eval 을 막는다
  });
  task.onPassword = (update, reason) => {
    if (!askPw) { task.__pw = true; task.destroy(); return; }
    ask('암호', '<b>' + esc(name) + '</b><br>' + (reason === 2 ? '<span style="color:#c00">암호가 틀렸습니다.</span> 다시 넣으세요.' : '이 문서는 암호가 걸려 있습니다.'), { input: 'password', ok: '열기' })
      .then((pw) => { if (pw == null) { task.__pw = true; task.destroy(); } else update(pw); });
  };
  return task;
}

// ───────────────────────── 작은 도구 ─────────────────────────
let toastT = 0;
function toast(msg, ms = 2600) {
  const t = $('#toast'); t.textContent = msg; t.style.display = 'block';
  clearTimeout(toastT); toastT = setTimeout(() => (t.style.display = 'none'), ms);
}
//  창 하나 — 단추를 누르면 그 값(입력칸이 있으면 입력한 글)으로 풀린다, 취소는 null
let modalDone = null;
const closeModal = () => modalDone && modalDone('__closed');
//  ⚠ 다른 창이 이 창을 밀어내면 null(= 취소)로 — 「지울까요?」가 저절로 「예」가 되지 않게. 진행 창만 '__closed'(progress:true)
function ask(title, html, { input = null, ok = '확인', cancel = '취소', value = '', extra = null, progress = false } = {}) {
  closeModal();
  return new Promise((res) => {
    const m = $('#modal');
    $('#mTitle').textContent = title;
    $('#mBody').innerHTML = html + (input ? '<input id="mIn" type="' + input + '">' : '');
    const foot = $('#mFoot'); foot.innerHTML = '';
    const done = (v) => { if (modalDone !== done) return; modalDone = null; m.classList.remove('on'); document.removeEventListener('keydown', key, true); res(v === '__closed' ? (progress ? '__closed' : null) : v); };
    modalDone = done;
    const okB = h('button', { text: ok, onclick: () => done(input ? $('#mIn').value : true) });
    foot.append(okB);
    if (extra) foot.append(h('button', { text: extra, onclick: () => done('extra') }));
    if (cancel) foot.append(h('button', { text: cancel, onclick: () => done(null) }));
    const key = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); done(null); }
      if (e.key === 'Enter' && input) { e.preventDefault(); e.stopPropagation(); okB.click(); }
    };
    document.addEventListener('keydown', key, true);
    m.classList.add('on');
    if (input) { const i = $('#mIn'); i.value = value; setTimeout(() => i.focus(), 0); } else okB.focus();
  });
}
const fmtSize = (n) => n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(1) + ' KB' : n < 1073741824 ? (n / 1048576).toFixed(1) + ' MB' : (n / 1073741824).toFixed(2) + ' GB';
const fileKey = (f) => f.name + '|' + f.size + '|' + f.lastModified;
const isPdf = (f) => /\.pdf$/i.test(f.name) || f.type === 'application/pdf';
const collator = new Intl.Collator('ko', { numeric: true, sensitivity: 'base' });

// ───────────────────────── 문서 ─────────────────────────
const docs = [];
let cur = null;
let tool = 'hand';
let twoPage = false;
let nextId = 1;

async function openFiles(list) {
  const files = [...list].filter(isPdf);
  if (!files.length) { if (list.length) toast('PDF 파일이 아닙니다'); return; }
  let last = null;
  for (const f of files) last = (await openFile(f)) || last;
  if (last) activate(last);
}

async function openFile(file, { handle = null, path = null } = {}) {
  const key = path || fileKey(file);
  const have = docs.find((d) => d.key === key);
  if (have) { activate(have); return have; }
  const d = {
    id: nextId++, name: file.name, file, key, pdf: null, n: 0, pages: [], texts: [],
    zoom: 1, fit: 'width', rot: 0, cur: 1, sx: 0, sy: 0, hist: [], fwd: [], find: null, el: null, thumbs: null,
    handle, path, base: null, ed: null, mod: false,
  };
  let task;
  try {
    const bytes = new Uint8Array(await file.arrayBuffer());
    d.base = bytes.slice();                 //  ⚠ pdf.js 가 bytes 를 일꾼에게 넘겨 비운다 — 고쳐 저장할 원본은 따로
    task = loadPdf(bytes, file.name);
    d.pdf = await task.promise;
    EDIT.attachDoc(d);
    watchForms(d);
    //  ✍ 전자 서명이 있으면 바로 검사
    if (bytesHave(d.base, '/ByteRange')) {
      d.signed = true;
      SIGN.verifyPdf(d.base).then((r) => { d.sigs = r; if (cur === d) showProps(); if (r.length) toast(r.every((x) => x.ok) ? '✅ 전자 서명 ' + r.length + '개 — 서명 뒤 바뀌지 않음' : '❌ 전자 서명이 깨졌습니다(서명 뒤에 바뀜)', 5000); }, () => {});
    }
  } catch (e) {
    if (!(task && task.__pw)) ask('열 수 없음', '<b>' + esc(file.name) + '</b><br>' + esc(why(e)), { cancel: null });
    return null;
  }
  d.n = d.pdf.numPages;
  d.el = h('div', { class: 'doc' + (twoPage ? ' two' : '') });
  d.el.style.display = 'none';
  viewer.append(d.el);
  if (SET.zoom === '1') { d.fit = null; d.zoom = 1; } else d.fit = SET.zoom;
  //  페이지 크기 — 첫 페이지 크기로 먼저 깔고, 나머지는 뒤에서 읽어 다르면 고친다(1000쪽 문서도 바로 뜨게)
  await buildPages(d);
  docs.push(d);
  renderTabs();
  addRecent(d);
  return d;
}
async function sizeRest(d) {
  const pdf = d.pdf;
  for (let i = 1; i < d.n; i++) {
    if (!docs.includes(d) || d.pdf !== pdf) return;      //  닫았거나 페이지를 바꿔 다시 열었으면 그만
    let pg;
    try { pg = await pdf.getPage(i + 1); } catch { return; }
    if (d.pdf !== pdf) return;
    const v = pg.getViewport({ scale: 1 });
    const p = d.pages[i];
    if (p.w !== v.width || p.h !== v.height || p.rot0 !== pg.rotate) {
      p.w = v.width; p.h = v.height; p.rot0 = pg.rotate;
      if (d === cur) keepAnchor(() => layoutPage(d, i)); else d.dirty = true;
    }
  }
}
function bytesHave(u8, str) {
  const c0 = str.charCodeAt(0);
  outer: for (let i = u8.indexOf(c0); i >= 0 && i < u8.length - str.length; i = u8.indexOf(c0, i + 1)) {
    for (let k = 1; k < str.length; k++) if (u8[i + k] !== str.charCodeAt(k)) continue outer;
    return true;
  }
  return false;
}
//  양식이 있나 · 값을 바꾸면 「고침」
function watchForms(d) {
  const st = d.pdf.annotationStorage;
  st.onSetModified = () => { d.formDirty = true; d.mod = true; renderTabs(); };
  d.pdf.getFieldObjects().then((fo) => {
    const has = !!fo && Object.keys(fo).length > 0;
    if (has !== !!d.hasForms) { d.hasForms = has; for (const p of d.pages) p.key = null; if (cur === d) schedule(); }
  }, () => {});
}
function why(e) {
  const m = String((e && e.message) || e);
  if (/Invalid PDF|PDF header/i.test(m)) return 'PDF 파일이 아니거나 깨졌습니다.';
  if (/password/i.test(m)) return '암호가 필요합니다.';
  return m;
}

async function closeDoc(d, force = false) {
  if (!d) return;
  if (d.mod && !force) {
    if (cur !== d) activate(d);
    const r = await ask('닫기', '<b>' + esc(d.name) + '</b><br>고친 내용을 저장할까요?', { ok: '저장', extra: '저장 안 함', cancel: '취소' });
    if (r === null || r === '__closed') return;
    if (r === true && !(await saveDoc(false))) return;
  }
  const i = docs.indexOf(d);
  if (i < 0) return;
  docs.splice(i, 1);
  for (const p of d.pages) unrender(p);
  pumpGen++;
  d.el.remove();
  d.pdf.destroy();
  if (cur === d) { cur = null; activate(docs[Math.min(i, docs.length - 1)] || null); }
  renderTabs();
}

function activate(d) {
  if (cur && cur !== d && cur.el) { cur.sx = viewer.scrollLeft; cur.sy = viewer.scrollTop; cur.el.style.display = 'none'; }
  cur = d;
  $('#emptyMsg').style.display = d ? 'none' : '';
  if (!d) renderStart();
  if (d) {
    d.el.style.display = '';
    d.el.classList.toggle('two', twoPage);
    if (d.dirty || !d.laid) { d.laid = true; d.dirty = false; applyZoom(d); }
    viewer.scrollLeft = d.sx; viewer.scrollTop = d.sy;
    viewer.focus({ preventScroll: true });
  }
  renderTabs(); buildThumbs(); buildOutline(); showProps(); updateUi(); schedule();
  if (findOpen()) refreshFindCount();
}

function renderTabs() {
  const bar = $('#doctabs'); bar.innerHTML = '';
  for (const d of docs) {
    const t = h('div', { class: 'dt' + (d === cur ? ' on' : ''), title: d.name },
      h('span', { text: (d.mod ? '● ' : '') + d.name }), h('b', { text: '×', title: '닫기', onclick: (e) => { e.stopPropagation(); closeDoc(d); } }));
    t.addEventListener('mousedown', (e) => { if (e.button === 1) { e.preventDefault(); closeDoc(d); } });
    t.addEventListener('click', () => activate(d));
    bar.append(t);
  }
  whereText();
  const t = cur ? (cur.mod ? '● ' : '') + cur.name + ' — 한일 PDF 리더' : '한일 PDF 리더';
  $('#title').textContent = t;
  document.title = t;
}

// ───────────────────────── 배치 · 확대 ─────────────────────────
const scaleOf = (d) => d.zoom * CSS_PX;
function dims(d, p) {
  const r = (p.rot0 + d.rot) % 180 !== p.rot0 % 180;   //  돌린 만큼 가로세로가 바뀌나
  return r ? [p.h, p.w] : [p.w, p.h];
}
function layoutPage(d, i) {
  const p = d.pages[i];
  const [w, hh] = dims(d, p);
  const s = scaleOf(d);
  p.div.style.width = Math.floor(w * s) + 'px';
  p.div.style.height = Math.floor(hh * s) + 'px';
  p.div.style.setProperty('--scale-factor', s);
}
function fitZoom(d, mode) {
  const cw = viewer.clientWidth - 28, ch = viewer.clientHeight - 22;
  const p = d.pages[d.cur - 1] || d.pages[0];
  const [w, hh] = dims(d, p);
  let maxW = w;
  if (mode === 'width') for (const q of d.pages) maxW = Math.max(maxW, dims(d, q)[0]);
  const cols = twoPage ? 2 : 1;
  const zw = (cw - (cols - 1) * 10) / cols / (maxW * CSS_PX);
  if (mode === 'width') return zw;
  return Math.min(zw, ch / (hh * CSS_PX));
}
function applyZoom(d) {
  if (d.fit) d.zoom = Math.max(0.05, fitZoom(d, d.fit));
  d.zoom = Math.min(10, Math.max(0.05, d.zoom));
  for (let i = 0; i < d.n; i++) layoutPage(d, i);
  updateUi();
}
//  확대·회전 뒤에도 보고 있던 자리가 그대로 있게 — 기준점(화면 가운데 또는 마우스)이 있던 페이지의 같은 비율 자리로
function keepAnchor(fn, clientX = null, clientY = null) {
  const d = cur; if (!d) return fn();
  const vr = viewer.getBoundingClientRect();
  const ax = clientX == null ? vr.width / 2 : clientX - vr.left;
  const ay = clientY == null ? vr.height / 2 : clientY - vr.top;
  const i = pageAt(d, viewer.scrollTop + ay);
  const p = d.pages[i];
  const fy = (viewer.scrollTop + ay - p.div.offsetTop) / p.div.offsetHeight;
  const fx = (viewer.scrollLeft + ax - p.div.offsetLeft) / p.div.offsetWidth;
  fn();
  viewer.scrollTop = p.div.offsetTop + fy * p.div.offsetHeight - ay;
  viewer.scrollLeft = p.div.offsetLeft + fx * p.div.offsetWidth - ax;
  schedule();
}
function setZoom(z, cx, cy) {
  const d = cur; if (!d) return;
  keepAnchor(() => {
    if (z === 'width' || z === 'page') d.fit = z;
    else { d.fit = null; d.zoom = z; }
    applyZoom(d);
  }, cx, cy);
}
const STEPS = [0.1, 0.25, 0.33, 0.5, 0.67, 0.75, 1, 1.25, 1.5, 2, 3, 4, 6, 8];
function zoomStep(dir, cx, cy) {
  if (!cur) return;
  const z = cur.zoom;
  const n = dir > 0 ? STEPS.find((s) => s > z + 0.001) : [...STEPS].reverse().find((s) => s < z - 0.001);
  if (n) setZoom(n, cx, cy);
}
function rotate(by) {
  const d = cur; if (!d) return;
  const pg = d.cur;
  d.rot = (d.rot + by + 360) % 360;
  applyZoom(d);
  for (const p of d.pages) p.div.querySelectorAll('.hl,.lnk,.textLayer').forEach((e) => e.remove());
  buildThumbs();
  goPage(pg, { hist: false });
}

function pageAt(d, y) {
  //  y(스크롤 위치)에 걸친 페이지 — 반으로 갈라 찾는다
  let lo = 0, hi = d.n - 1;
  while (lo < hi) {
    const m = (lo + hi + 1) >> 1;
    if (d.pages[m].div.offsetTop <= y) lo = m; else hi = m - 1;
  }
  return lo;
}

// ───────────────────────── 그리기 ─────────────────────────
let schedT = 0;
function schedule() { if (!schedT) schedT = requestAnimationFrame(() => { schedT = 0; tick(); }); }
let queue = [], pumping = -1, pumpGen = 0;     //  ⚠ 문서를 다시 열면 pumpGen 을 올려, 옛 문서에서 멈춘 그리기를 기다리지 않는다
function tick() {
  OE.check();
  const d = cur; if (!d) return updateUi();
  const top = viewer.scrollTop, bot = top + viewer.clientHeight;
  let a = pageAt(d, top), b = pageAt(d, bot);
  if (twoPage) { a = Math.max(0, a - 1); b = Math.min(d.n - 1, b + 1); }
  //  지금 페이지 = 화면에 가장 많이 보이는 것
  let best = a, bestV = -1;
  for (let i = a; i <= b; i++) {
    const p = d.pages[i].div;
    const v = Math.min(bot, p.offsetTop + p.offsetHeight) - Math.max(top, p.offsetTop);
    if (v > bestV + 1) { bestV = v; best = i; }
  }
  //  찾은 자리로 옮겨 왔으면, 그 자리가 쪽 끝에 있어도 그 쪽을 「지금 쪽」으로(굴리면 풀림)
  if (d.pin && Math.abs(top - d.pin.top) < 2 && d.pin.i >= a && d.pin.i <= b) best = d.pin.i; else d.pin = null;
  if (d.cur !== best + 1) { d.cur = best + 1; markThumb(); }
  updatePageUi();
  const want = [];
  for (let i = a; i <= b; i++) want.push(i);
  if (b + 1 < d.n) want.push(b + 1);
  if (a - 1 >= 0) want.push(a - 1);
  queue = want.filter((i) => d.pages[i].key !== keyOf(d)).map((i) => [d, i]);
  //  멀리 간 페이지는 비운다(메모리)
  for (let i = 0; i < d.n; i++) {
    if (i < a - 6 || i > b + 6) unrender(d.pages[i]);
  }
  pump();
}
const keyOf = (d) => d.zoom.toFixed(4) + '|' + d.rot;
function unrender(p) {
  if (!p.key && !p.canvas) return;
  if (p.task) { try { p.task.cancel(); } catch {} p.task = null; }
  if (p.tl) { try { p.tl.cancel(); } catch {} p.tl = null; }
  p.div.querySelectorAll('canvas,.textLayer,.hl,.lnk,.ov,.tedit').forEach((e) => e.remove());
  p.ov = null;
  p.canvas = null; p.tdivs = null; p.key = null; p.gen = (p.gen || 0) + 1;
  if (!p.div.querySelector('.ldg')) p.div.append(h('div', { class: 'ldg', text: (+p.div.dataset.i + 1) + '' }));
}
async function pump() {
  if (pumping === pumpGen) return;
  const g = pumping = pumpGen;
  try {
    while (queue.length && g === pumpGen) {
      const [d, i] = queue.shift();
      if (d !== cur) continue;
      try { await renderPage(d, i); } catch (e) { if (!/cancel|destroyed/i.test(e && e.name + e.message)) console.warn(e); }
    }
  } finally { if (pumping === g) pumping = -1; }
}
async function renderPage(d, i) {
  const p = d.pages[i];
  const key = keyOf(d);
  if (p.key === key) return;
  const gen = p.gen = (p.gen || 0) + 1;
  const stale = () => keyOf(d) !== key || p.gen !== gen || !docs.includes(d);
  const pg = await d.pdf.getPage(i + 1);
  const vp = pg.getViewport({ scale: scaleOf(d), rotation: (pg.rotate + d.rot) % 360 });
  //  ⚠ 캔버스가 너무 크면 브라우저가 못 그린다 — 1,600만 화소 안으로
  let ratio = window.devicePixelRatio || 1;
  const maxPx = 16e6;
  if (vp.width * vp.height * ratio * ratio > maxPx) ratio = Math.sqrt(maxPx / (vp.width * vp.height));
  const cv = document.createElement('canvas');
  cv.width = Math.floor(vp.width * ratio); cv.height = Math.floor(vp.height * ratio);
  const ctx = cv.getContext('2d', { alpha: false });
  ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, cv.width, cv.height);
  if (p.task) { try { p.task.cancel(); } catch {} }
  //  양식이 있는 문서는 칸을 HTML 로 따로 그린다(채울 수 있게) — 그림에는 칸 모양을 빼고
  const task = pg.render({ canvasContext: ctx, viewport: vp, transform: ratio !== 1 ? [ratio, 0, 0, ratio, 0, 0] : null, annotationMode: d.hasForms ? AnnotationMode.ENABLE_FORMS : AnnotationMode.ENABLE });
  p.task = task;
  await task.promise;
  p.task = null;
  if (stale()) return;
  //  새 그림이 다 그려진 뒤에 바꿔 끼운다(깜빡임 없이)
  p.div.querySelectorAll('canvas,.ldg').forEach((e) => e.remove());
  p.div.prepend(cv);
  p.canvas = cv;
  p.key = key;
  EDIT.drawOverlay(d, i);
  //  글자 층(고르기·찾은 자리 칠하기)
  const { tc } = await getText(d, i);
  if (stale()) return;
  p.div.querySelectorAll('.textLayer').forEach((e) => e.remove());
  if (p.tl) { try { p.tl.cancel(); } catch {} }
  const tdiv = h('div', { class: 'textLayer' });
  p.div.append(tdiv);
  const tl = new TextLayer({ textContentSource: tc, container: tdiv, viewport: vp });
  p.tl = tl;
  await tl.render();
  if (p.tl !== tl || stale()) return;
  p.tdivs = tl.textDivs;
  EDIT.drawOverlay(d, i);
  await drawLinks(d, i, pg, vp);
  if (d.hasForms) await drawForms(d, i, pg, vp);
  paintHits(d, i);
}
//  📋 양식 채우기 — pdf.js 의 양식 칸(입력칸·체크·라디오·목록)을 페이지 위에
const linkStub = { externalLinkEnabled: true, externalLinkTarget: 2, externalLinkRel: 'noopener', pagesCount: 0, page: 1, rotation: 0, isInPresentationMode: false,
  getDestinationHash: () => '#', getAnchorUrl: () => '#', addLinkAttributes: (a, url) => { a.href = url; a.target = '_blank'; a.rel = 'noopener'; }, setHash() {}, executeNamedAction() {}, executeSetOCGState() {}, navigateTo() {}, goToDestination() {}, goToPage() {}, cachePageRef() {} };
async function drawForms(d, i, pg, vp) {
  const p = d.pages[i];
  p.div.querySelectorAll('.annotationLayer').forEach((e) => e.remove());
  let anns;
  try { anns = (await pg.getAnnotations({ intent: 'display' })).filter((a) => a.subtype === 'Widget'); } catch { return; }
  if (!anns.length) return;
  const div = h('div', { class: 'annotationLayer' });
  p.div.append(div);
  const layer = new AnnotationLayer({ div, accessibilityManager: null, annotationCanvasMap: null, annotationEditorUIManager: null, page: pg, viewport: vp.clone({ dontFlip: true }), structTreeLayer: null });
  try {
    await layer.render({ viewport: vp.clone({ dontFlip: true }), div, annotations: anns, page: pg, linkService: linkStub, downloadManager: null, annotationStorage: d.pdf.annotationStorage, imageResourcesPath: '', renderForms: true, enableScripting: false, hasJSActions: false, fieldObjects: null });
  } catch (e) { console.warn('양식 칸', e); div.remove(); }
}

//  📎 문서 안 고리(목차 → 페이지, 웹 주소)
async function drawLinks(d, i, pg, vp) {
  const p = d.pages[i];
  p.div.querySelectorAll('.lnk').forEach((e) => e.remove());
  let anns;
  try { anns = await pg.getAnnotations({ intent: 'display' }); } catch { return; }
  for (const a of anns) {
    if (a.subtype !== 'Link' || !(a.url || a.unsafeUrl || a.dest)) continue;
    if (d.ed && d.ed.managed.has(a.id)) continue;            //  고치려고 가져온 링크는 아래(우리 것)로
    const [x1, y1, x2, y2] = vp.convertToViewportRectangle(a.rect);
    const l = Math.min(x1, x2), t = Math.min(y1, y2);
    const el = h('div', { class: 'lnk', title: a.url || a.unsafeUrl || '이 문서 안으로 이동' });
    Object.assign(el.style, { left: l / vp.width * 100 + '%', top: t / vp.height * 100 + '%', width: Math.abs(x2 - x1) / vp.width * 100 + '%', height: Math.abs(y2 - y1) / vp.height * 100 + '%' });
    el.addEventListener('click', (e) => {
      if (dragMoved) return;
      e.stopPropagation();
      if (a.dest) goDest(d, a.dest);
      else openUrl(a.url || a.unsafeUrl);
    });
    p.div.append(el);
  }
  //  이 리더에서 넣은 링크
  for (const o of (d.ed ? d.ed.objs : []).filter((x) => x.p === i && x.t === 'link')) {
    const el = h('div', { class: 'lnk', title: o.url || (o.page + 1) + '쪽으로' });
    Object.assign(el.style, { left: o.x / p.w * 100 + '%', top: o.y / p.h * 100 + '%', width: o.w / p.w * 100 + '%', height: o.h / p.h * 100 + '%' });
    if (d.rot) continue;
    el.addEventListener('click', (e) => { if (dragMoved) return; e.stopPropagation(); if (o.url) openUrl(o.url); else goPage(o.page + 1); });
    p.div.append(el);
  }
}
function openUrl(u) {
  if (!/^(https?:|mailto:)/i.test(u)) return toast('열지 않는 주소: ' + u);
  ask('바깥 주소 열기', '이 주소를 새 창으로 엽니다.<br><b style="word-break:break-all">' + esc(u) + '</b>', { ok: '열기' })
    .then((ok) => ok && window.open(u, '_blank', 'noopener'));
}
async function goDest(d, dest) {
  try {
    const arr = typeof dest === 'string' ? await d.pdf.getDestination(dest) : dest;
    if (!arr) return;
    const ref = arr[0];
    const idx = typeof ref === 'object' && ref ? await d.pdf.getPageIndex(ref) : (Number.isInteger(ref) ? ref : 0);
    let y = null;
    if (arr[1] && arr[1].name === 'XYZ' && arr[3] != null) {
      const pg = await d.pdf.getPage(idx + 1);
      const vp = pg.getViewport({ scale: scaleOf(d), rotation: (pg.rotate + d.rot) % 360 });
      y = vp.convertToViewportPoint(arr[2] || 0, arr[3])[1];
    }
    goPage(idx + 1, { y });
  } catch (e) { console.warn(e); }
}

// ───────────────────────── 이동 ─────────────────────────
function goPage(n, { hist = true, y = null } = {}) {
  const d = cur; if (!d) return;
  n = Math.max(1, Math.min(d.n, n | 0));
  if (hist) pushHist(d);
  const p = d.pages[n - 1].div;
  viewer.scrollTop = p.offsetTop - 8 + (y ? Math.max(0, y - 10) : 0);
  if (!twoPage) viewer.scrollLeft = Math.max(0, p.offsetLeft - (viewer.clientWidth - p.offsetWidth) / 2);
  d.cur = n;
  schedule();
}
function pushHist(d) {
  const s = { top: viewer.scrollTop, left: viewer.scrollLeft };
  const last = d.hist[d.hist.length - 1];
  if (!last || Math.abs(last.top - s.top) > 40) d.hist.push(s);
  if (d.hist.length > 100) d.hist.shift();
  d.fwd = [];
  updateUi();
}
function histMove(back) {
  const d = cur; if (!d) return;
  const from = back ? d.hist : d.fwd, to = back ? d.fwd : d.hist;
  const s = from.pop(); if (!s) return;
  to.push({ top: viewer.scrollTop, left: viewer.scrollLeft });
  viewer.scrollTop = s.top; viewer.scrollLeft = s.left;
  schedule(); updateUi();
}

// ───────────────────────── 글자(찾기의 바탕) ─────────────────────────
function getText(d, i) {
  return d.texts[i] || (d.texts[i] = d.pdf.getPage(i + 1).then((pg) => pg.getTextContent()).then((tc) => {
    const m = pageRaw(tc.items, true);
    const v = { tc, raw: m.raw, it: m.it, off: m.off };
    d.texts[i].__v = v;                 //  칠하기(paintHits)가 기다리지 않고 바로 쓰게
    return v;
  }, (e) => {
    //  ⚠ 글자를 못 읽는 쪽이 하나 있어도 찾기가 멈추지 않게 — 빈 쪽으로 치고, 다음에 다시 읽어 보게 비워 둔다
    if (!/destroyed/i.test(String(e && e.message))) console.warn('글자 읽기', i + 1, e);
    d.texts[i] = null;
    return { tc: { items: [], styles: {} }, raw: '', it: [], off: [] };
  }));
}

//  찾은 자리 칠하기 — 글자 층의 글자 범위(Range)가 차지하는 네모를 페이지 비율(%)로 그린다(확대해도 맞는다)
function paintHits(d, i) {
  const p = d.pages[i];
  p.div.querySelectorAll('.hl').forEach((e) => e.remove());
  const f = d.find;
  if (!f || !f.pages[i] || !f.pages[i].length || !p.tdivs) return;
  const t = d.texts[i] && d.texts[i].__v;
  if (!t) { getText(d, i).then(() => paintHits(d, i), () => {}); return; }
  const pr = p.div.getBoundingClientRect();
  if (!pr.width) return;
  f.pages[i].forEach((hit, k) => {
    let a = hit.rs, b = hit.re - 1;
    while (a <= b && t.it[a] < 0) a++;
    while (b >= a && t.it[b] < 0) b--;
    if (a > b) return;
    const sa = p.tdivs[t.it[a]], sb = p.tdivs[t.it[b]];
    if (!sa || !sb || !sa.firstChild || !sb.firstChild) return;
    const r = document.createRange();
    try { r.setStart(sa.firstChild, t.off[a]); r.setEnd(sb.firstChild, t.off[b] + 1); } catch { return; }
    const seen = new Set();
    const isCur = f.cur && f.cur.p === i && f.cur.k === k;
    for (const rc of r.getClientRects()) {
      if (rc.width < 0.5 || rc.height < 0.5) continue;
      const id = Math.round(rc.left) + ',' + Math.round(rc.top) + ',' + Math.round(rc.width);
      if (seen.has(id)) continue;
      seen.add(id);
      const e = h('div', { class: 'hl' + (isCur ? ' cur' : ''), 'data-k': k });
      Object.assign(e.style, {
        left: (rc.left - pr.left) / pr.width * 100 + '%', top: (rc.top - pr.top) / pr.height * 100 + '%',
        width: rc.width / pr.width * 100 + '%', height: rc.height / pr.height * 100 + '%',
      });
      p.div.append(e);
    }
  });
  if (f.want && f.want.p === i) { const w = f.want; f.want = null; scrollToHit(d, w.p, w.k); }
}
function scrollToHit(d, i, k) {
  const p = d.pages[i];
  const e = p.div.querySelector('.hl[data-k="' + k + '"]');
  if (!e) return false;
  const vr = viewer.getBoundingClientRect(), er = e.getBoundingClientRect();
  if (er.top < vr.top + 30 || er.bottom > vr.bottom - 30) viewer.scrollTop += er.top - vr.top - vr.height / 3;
  if (er.left < vr.left + 10 || er.right > vr.right - 10) viewer.scrollLeft += er.left - vr.left - vr.width / 2;
  d.pin = { i, top: viewer.scrollTop };
  schedule();
  return true;
}

// ───────────────────────── 찾기(이 문서) ─────────────────────────
//  d.find = { terms, o, pages:[페이지마다 찾은 자리들 | 아직 undefined], cur:{p,k}, done, total }
function startFind(d, q, o) {
  const terms = prepare(q, o);
  const sig = JSON.stringify([terms, o]);
  if (d.find && d.find.sig === sig) return d.find;
  const old = d.find;
  d.find = { sig, q, terms, o, pages: new Array(d.n), cur: null, done: false, total: 0, run: Symbol() };
  if (old) for (let i = 0; i < d.n; i++) if (d.pages[i].div.querySelector('.hl')) paintHits(d, i);
  if (!terms.length) { d.find.done = true; return d.find; }
  fillFind(d, d.find);
  return d.find;
}
async function findPage(d, f, i) {
  if (f.pages[i]) return f.pages[i];
  const t = await getText(d, i);
  if (!f.pages[i]) {
    f.pages[i] = searchRaw(t.raw, f.terms, f.o);
    f.total += f.pages[i].length;
    if (f.pages[i].length && d.pages[i].tdivs) paintHits(d, i);
  }
  return f.pages[i];
}
async function fillFind(d, f) {
  //  지금 페이지부터 끝까지, 그다음 처음부터
  const start = d.cur - 1;
  for (let j = 0; j < d.n; j++) {
    if (d.find !== f || !docs.includes(d)) return;
    await findPage(d, f, (start + j) % d.n);
    if (j % 20 === 0) refreshFindCount();
  }
  f.done = true;
  refreshFindCount();
}
async function findMove(dir) {
  const d = cur; if (!d) return;
  const q = $('#findIn').value;
  const f = startFind(d, q, { caseSens: $('#findCase').checked, word: $('#findWord').checked, ignoreSpace: false });
  if (!f.terms.length) return refreshFindCount();
  let p, k;
  if (f.cur) { p = f.cur.p; k = f.cur.k + dir; } else { p = d.cur - 1; k = dir > 0 ? 0 : -1; }
  for (let step = 0; step <= d.n; step++) {
    const hits = await findPage(d, f, p);
    if (k < 0) k = hits.length - 1;
    if (k >= 0 && k < hits.length) { setFindCur(d, f, p, k); return; }
    p = (p + dir + d.n) % d.n;
    k = dir > 0 ? 0 : -1;
  }
  f.cur = null;
  refreshFindCount();
}
function setFindCur(d, f, p, k) {
  const old = f.cur;
  f.cur = { p, k };
  if (old && old.p !== p) paintHits(d, old.p);
  if (d !== cur) return;
  const pv = d.pages[p];
  if (pv.tdivs) { paintHits(d, p); if (!scrollToHit(d, p, k)) { f.want = { p, k }; goPage(p + 1, { hist: false }); } }
  else { f.want = { p, k }; goPage(p + 1, { hist: false }); }
  refreshFindCount();
}
function refreshFindCount() {
  const d = cur, c = $('#findCnt'), inp = $('#findIn');
  const f = d && d.find;
  if (!f || !f.terms.length || f.q !== inp.value) { c.textContent = ''; inp.classList.remove('bad'); return; }
  inp.classList.toggle('bad', f.done && f.total === 0);
  if (!f.cur) { c.textContent = f.done ? (f.total ? f.total + '개' : '없음') : '찾는 중…'; return; }
  if (!f.done) { c.textContent = f.total + '+ 찾는 중'; return; }
  let n = 0;
  for (let i = 0; i < f.cur.p; i++) n += (f.pages[i] || []).length;
  c.textContent = (n + f.cur.k + 1) + ' / ' + f.total;
}
const findOpen = () => $('#findbar').classList.contains('on');
function openFind(text) {
  $('#findbar').classList.add('on');
  const i = $('#findIn');
  if (text != null) i.value = text;
  else { const sel = String(getSelection() || '').trim(); if (sel && sel.length < 80) i.value = sel; }
  i.focus(); i.select();
  refreshFindCount();
}
function closeFind() {
  $('#findbar').classList.remove('on');
  for (const d of docs) if (d.find) { d.find = null; for (let i = 0; i < d.n; i++) d.pages[i].div.querySelectorAll('.hl').forEach((e) => e.remove()); }
  viewer.focus({ preventScroll: true });
}
let findT = 0;
$('#findIn').addEventListener('input', () => {
  clearTimeout(findT);
  findT = setTimeout(() => { if (cur) { cur.find = null; findMove(1); } }, 250);
});
$('#findIn').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') { e.preventDefault(); findMove(e.shiftKey ? -1 : 1); }
  if (e.key === 'Escape') { e.preventDefault(); closeFind(); }
});
$('#findPrev').onclick = () => findMove(-1);
$('#findNext').onclick = () => findMove(1);
$('#findClose').onclick = closeFind;
$('#findCase').onchange = $('#findWord').onchange = () => { if (cur) { cur.find = null; findMove(1); } };
$('#quick').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') { e.preventDefault(); if (!cur) return toast('먼저 문서를 여세요'); openFind($('#quick').value); if (cur) cur.find = null; findMove(1); }
});

// ───────────────────────── 검색(여러 문서·폴더) ─────────────────────────
const S = { running: false, stop: false, groups: [], folder: [], folderName: '', files: [], terms: [], o: null, q: '', sel: null };
const textCache = new Map();          //  파일 → 페이지마다의 글(다시 찾을 때 빠르게)
let cacheChars = 0;
const CACHE_MAX = 120e6;

function sOpts() {
  const adv = $('#smAdv').checked || $('#opts').classList.contains('on');
  return {
    caseSens: adv && $('#oCase').checked, word: adv && $('#oWord').checked,
    ignoreSpace: adv ? $('#oSpace').checked : true, any: adv && $('#oAny').checked,
    sub: adv ? $('#oSub').checked : true, first: adv && $('#oFirst').checked,
  };
}
function whereText() {
  const w = $('#where').value, el = $('#where2');
  if (w === 'folder') el.textContent = S.folder.length || S.folderName ? '📁 ' + S.folderName + ' — PDF ' + S.folder.length + '개' : '';
  else if (w === 'files') el.textContent = S.files.length ? '📄 고른 파일 ' + S.files.length + '개' : '';
  else if (w === 'open') el.textContent = '열린 문서 ' + docs.length + '개';
  else if (w === 'cur') el.textContent = cur ? cur.name : '(열린 문서 없음)';
  else el.textContent = '';
}
$('#where').addEventListener('change', () => {
  const w = $('#where').value;
  if (w === 'folder') $('#fFolder').click();
  if (w === 'files') $('#fFiles').click();
  whereText();
});
$('#where2').addEventListener('click', () => {      //  같은 칸을 다시 고르면 change 가 안 온다 → 글을 눌러 다시 고르기
  const w = $('#where').value;
  if (w === 'folder') $('#fFolder').click();
  if (w === 'files') $('#fFiles').click();
});
$('#fFolder').addEventListener('change', (e) => {
  const all = [...e.target.files];
  e.target.value = '';
  const pdfs = all.filter(isPdf);
  if (!all.length) return;
  S.folderName = (all[0].webkitRelativePath || all[0].name).split('/')[0];
  S.folder = pdfs.sort((a, b) => collator.compare(a.webkitRelativePath || a.name, b.webkitRelativePath || b.name));
  whereText();
  if (!pdfs.length) toast('그 폴더에는 PDF 가 없습니다');
});
$('#fFiles').addEventListener('change', (e) => {
  S.files = [...e.target.files].filter(isPdf); e.target.value = ''; whereText();
});
$('#advLink').onclick = () => { $('#smAdv').checked = true; $('#opts').classList.add('on'); };
$('#smAdv').onchange = () => $('#opts').classList.add('on');
$('#smSimple').onchange = () => $('#opts').classList.remove('on');
$('#sOpt').onclick = () => { const on = $('#opts').classList.toggle('on'); $('#smAdv').checked = on; $('#smSimple').checked = !on; };
$('#sq').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); if (!S.running) runSearch(); } });
$('#sGo').onclick = () => (S.running ? (S.stop = true) : runSearch());
$('#sClear').onclick = () => { S.groups = []; $('#results').innerHTML = ''; setStat(0, '유휴'); $('#prog i').style.width = '0'; $('#sCsv').disabled = $('#sClear').disabled = true; };
$('#sCsv').onclick = saveCsv;

function setStat(files, state) {
  const items = S.groups.reduce((a, g) => a + g.hits.length, 0);
  $('#sstat').textContent = '발견: ' + S.groups.length + ' 문서, ' + items + ' 항목' + (files ? ' (살펴본 문서 ' + files + '개)' : '') + '\n상태: ' + state;
}

async function runSearch() {
  const q = $('#sq').value.trim();
  if (!q) { $('#sq').focus(); return toast('찾을 글자를 넣으세요'); }
  let w = $('#where').value;
  if (!w) { w = cur ? (docs.length > 1 ? 'open' : 'cur') : ''; if (w) $('#where').value = w; whereText(); }
  if (!w) return toast('어디에서 찾을지 고르세요(폴더 선택…)');
  const o = sOpts();
  const terms = prepare(q, o);
  let targets = [];
  if (w === 'cur') { if (cur) targets = [{ doc: cur, name: cur.name, path: cur.name }]; }
  else if (w === 'open') targets = docs.map((d) => ({ doc: d, name: d.name, path: d.name }));
  else {
    let list = w === 'folder' ? S.folder : S.files;
    if (w === 'folder' && !o.sub) list = list.filter((f) => (f.webkitRelativePath || '').split('/').length <= 2);
    targets = list.map((f) => ({ file: f, name: f.name, path: f.webkitRelativePath || f.name }));
  }
  if (!targets.length) return toast(w === 'folder' ? '폴더를 고르세요' : w === 'files' ? '파일을 고르세요' : '열린 문서가 없습니다');

  Object.assign(S, { running: true, stop: false, groups: [], terms, o, q, sel: null });
  $('#results').innerHTML = '';
  $('#sGo').textContent = '중지';
  $('#sCsv').disabled = $('#sClear').disabled = true;
  const bad = [], noText = [];
  const t0 = performance.now();
  let done = 0, lastUi = 0;
  for (const t of targets) {
    if (S.stop) break;
    const now = performance.now();
    if (now - lastUi > 120) { lastUi = now; setStat(done, '검색 중 (' + (done + 1) + '/' + targets.length + ') ' + t.path); $('#prog i').style.width = (done / targets.length * 100) + '%'; }
    try {
      const pages = await pagesOf(t);
      if (pages === null) { bad.push([t, '암호가 걸려 있음']); }
      else {
        if (!pages.some((r) => r.replace(/\s/g, '').length > 0)) noText.push(t);
        const g = { ...t, hits: [] };
        for (let i = 0; i < pages.length; i++) {
          const hs = searchRaw(pages[i], terms, o);
          hs.forEach((x, k) => g.hits.push({ p: i, k, ...snippet(pages[i], x.rs, x.re) }));
          if (o.first && g.hits.length) { g.hits.length = 1; break; }
        }
        if (g.hits.length) { S.groups.push(g); addGroup(g); }
      }
    } catch (e) { bad.push([t, why(e)]); }
    done++;
  }
  const sec = ((performance.now() - t0) / 1000).toFixed(1);
  $('#prog i').style.width = '100%';
  let state = (S.stop ? '중지됨' : '완료') + ' · ' + sec + '초';
  if (noText.length) state += '\n⚠ 글자가 없는(스캔한 그림) PDF ' + noText.length + '개는 찾을 수 없습니다';
  if (bad.length) state += '\n⚠ 열지 못한 PDF ' + bad.length + '개';
  setStat(done, state);
  if (bad.length || noText.length) addProblems(bad, noText);
  if (!S.groups.length) $('#results').prepend(h('div', { class: 'empty', text: '「' + q + '」을(를) 찾지 못했습니다' }));
  S.running = false;
  $('#sGo').textContent = '검색…';
  $('#sCsv').disabled = !S.groups.length;
  $('#sClear').disabled = false;
}

//  한 문서의 페이지마다 글 — 열린 문서는 그 문서에서, 아니면 파일을 잠깐 열어 읽고 닫는다
async function pagesOf(t) {
  if (t.doc && docs.includes(t.doc)) {
    const d = t.doc, out = [];
    for (let i = 0; i < d.n; i++) { if (S.stop) break; out.push((await getText(d, i)).raw); }
    return out;
  }
  const f = t.file, key = fileKey(f);
  const open = docs.find((d) => d.key === key);
  if (open) return pagesOf({ doc: open });
  if (textCache.has(key)) return textCache.get(key);
  const bytes = new Uint8Array(await f.arrayBuffer());
  const task = loadPdf(bytes, f.name, { askPw: false });
  let pdf;
  try { pdf = await task.promise; } catch (e) { if (task.__pw) return null; throw e; }
  const out = [];
  try {
    for (let i = 1; i <= pdf.numPages; i++) {
      if (S.stop) return out;
      const pg = await pdf.getPage(i);
      const tc = await pg.getTextContent();
      out.push(pageRaw(tc.items).raw);
      pg.cleanup();
    }
  } finally { pdf.destroy(); }
  const n = out.reduce((a, s) => a + s.length, 0);
  if (cacheChars + n < CACHE_MAX) { textCache.set(key, out); cacheChars += n; }
  return out;
}

function addGroup(g) {
  const head = h('div', { class: 'rh', title: g.path },
    h('i', { text: '▾' }), h('span', { text: '📄 ' + g.path }), h('em', { text: '(' + g.hits.length + ')' }));
  const box = h('div', { class: 'rd' }, head);
  head.onclick = () => { box.classList.toggle('shut'); head.firstChild.textContent = box.classList.contains('shut') ? '▸' : '▾'; };
  head.ondblclick = () => openHit(g, g.hits[0]);
  for (const x of g.hits) {
    const it = h('div', { class: 'ri', title: (x.pre + x.hit + x.post) });
    it.innerHTML = '<u>' + (x.p + 1) + '쪽</u>' + esc(x.pre) + '<b>' + esc(x.hit) + '</b>' + esc(x.post);
    it.onclick = () => { $$('.ri.on').forEach((e) => e.classList.remove('on')); it.classList.add('on'); openHit(g, x); };
    box.append(it);
  }
  $('#results').append(box);
}
function addProblems(bad, noText) {
  const box = h('div', { class: 'rd shut' });
  const head = h('div', { class: 'rh', style: 'color:#a15c00' }, h('i', { text: '▸' }), h('span', { text: '⚠ 찾지 못하는 문서 (' + (bad.length + noText.length) + ')' }));
  head.onclick = () => { box.classList.toggle('shut'); head.firstChild.textContent = box.classList.contains('shut') ? '▸' : '▾'; };
  box.append(head);
  for (const [t, r] of bad) box.append(h('div', { class: 'ri', text: t.path + ' — ' + r }));
  for (const t of noText) box.append(h('div', { class: 'ri', text: t.path + ' — 글자 없음(스캔 그림)', onclick: () => openTarget(t) }));
  $('#results').append(box);
}
async function openTarget(t) {
  if (t.doc && docs.includes(t.doc)) { activate(t.doc); return t.doc; }
  const f = t.file || (t.doc && t.doc.file);
  if (!f) return null;
  const d = await openFile(f);
  if (d) activate(d);
  return d;
}
//  결과 하나를 누르면: 그 문서를 열고, 같은 조건으로 그 문서 전체를 칠한 뒤, 그 자리(k번째)로 간다
async function openHit(g, x) {
  const d = await openTarget(g);
  if (!d) return;
  d.find = null;
  const f = startFind(d, S.q, { caseSens: S.o.caseSens, word: S.o.word, ignoreSpace: S.o.ignoreSpace, any: S.o.any });
  const hits = await findPage(d, f, x.p);
  if (x.k < hits.length) setFindCur(d, f, x.p, x.k); else goPage(x.p + 1);
}

function saveCsv() {
  const q = (s) => '"' + String(s).replace(/"/g, '""') + '"';
  const rows = [['문서', '경로', '쪽', '앞 글', '찾은 글자', '뒤 글'].map(q).join(',')];
  for (const g of S.groups) for (const x of g.hits) rows.push([g.name, g.path, x.p + 1, x.pre, x.hit, x.post].map(q).join(','));
  download(new Blob(['﻿' + rows.join('\r\n')], { type: 'text/csv' }), '검색결과_' + S.q.replace(/[\\/:*?"<>|]/g, '_').slice(0, 40) + '.csv');
}
function download(blob, name) {
  const a = h('a', { href: URL.createObjectURL(blob), download: name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}

// ───────────────────────── 왼쪽: 페이지 그림 · 책갈피 ─────────────────────────
let thumbIO = null;
function buildThumbs() {
  const box = $('#thumbs');
  box.innerHTML = '';
  if (thumbIO) thumbIO.disconnect();
  const d = cur;
  if (!d) { box.append(h('div', { class: 'empty', text: '문서가 없습니다' })); return; }
  thumbIO = new IntersectionObserver((ents) => {
    for (const en of ents) if (en.isIntersecting) { thumbIO.unobserve(en.target); drawThumb(d, +en.target.dataset.i, en.target); }
  }, { root: box, rootMargin: '300px' });
  for (let i = 0; i < d.n; i++) {
    const [w, hh] = dims(d, d.pages[i]);
    const bw = 118, bh = Math.round(bw * hh / w);
    const t = h('div', { class: 'th' + (i + 1 === d.cur ? ' on' : ''), 'data-i': i },
      h('div', { class: 'box', style: 'width:' + bw + 'px;height:' + Math.min(bh, 200) + 'px' }), h('div', { text: String(i + 1) }));
    t.onclick = (e) => thumbClick(d, i, e);
    box.append(t);
    thumbIO.observe(t);
  }
  d.thumbRot = d.rot;
}
async function drawThumb(d, i, t) {
  try {
    const pg = await d.pdf.getPage(i + 1);
    const v1 = pg.getViewport({ scale: 1, rotation: (pg.rotate + d.rot) % 360 });
    const s = Math.min(118 / v1.width, 200 / v1.height) * Math.min(2, window.devicePixelRatio || 1);
    const vp = pg.getViewport({ scale: s, rotation: (pg.rotate + d.rot) % 360 });
    const cv = h('canvas', { width: Math.floor(vp.width), height: Math.floor(vp.height) });
    await pg.render({ canvasContext: cv.getContext('2d'), viewport: vp }).promise;
    const box = t.querySelector('.box');
    box.innerHTML = '';
    box.append(cv);
  } catch {}
}
function markThumb() {
  const d = cur; if (!d) return;
  const box = $('#thumbs');
  $$('.th.on', box).forEach((e) => e.classList.remove('on'));
  $$('.th', box).forEach((e) => e.classList.toggle('ps', !!(d.psel && d.psel.has(+e.dataset.i))));
  const t = box.children[d.cur - 1];
  if (t && t.classList) {
    t.classList.add('on');
    if (!$('#left').classList.contains('off') && $('#thumbs').style.display !== 'none') {
      const br = box.getBoundingClientRect(), tr = t.getBoundingClientRect();
      if (tr.top < br.top || tr.bottom > br.bottom) box.scrollTop += tr.top - br.top - br.height / 2 + tr.height / 2;
    }
  }
}
async function buildOutline() {
  const box = $('#outline');
  box.innerHTML = '';
  const d = cur;
  if (!d) { box.append(h('div', { class: 'empty', text: '문서가 없습니다' })); return; }
  const bm = await loadBookmarks(d);
  if (cur !== d) return;
  //  위쪽 단추줄(책갈피 고치기)
  const bar = h('div', { class: 'bmbar' });
  for (const [t, op, tip] of [['＋', 'add', '지금 쪽에 책갈피 추가'], ['✎', 'rename', '이름 바꾸기'], ['🗑', 'del', '지우기'], ['▲', 'up', '위로'], ['▼', 'down', '아래로'], ['→', 'in', '안으로(하위)'], ['←', 'out', '밖으로'], ['⇲', 'here', '지금 쪽으로 다시 걸기']])
    bar.append(h('button', { text: t, title: tip, onclick: () => bmEdit(op) }));
  box.append(bar);
  if (!bm.length) { box.append(h('div', { class: 'empty', text: '책갈피가 없습니다 — ＋ 로 지금 쪽에 답니다' })); return; }
  const add = (items, parent, depth) => {
    for (const it of items) {
      const kids = it.kids && it.kids.length ? h('div', { class: 'olk' + (it.open ? ' open' : '') }) : null;
      const tw = h('i', { text: kids ? (it.open ? '▾' : '▸') : '' });
      const row = h('div', { class: 'ol' + (bmSel === it ? ' sel' : ''), style: 'padding-left:' + (4 + depth * 14) + 'px', title: it.title + (it.page != null ? ' — ' + (it.page + 1) + '쪽' : '') }, tw, document.createTextNode(it.title));
      tw.onclick = (e) => { if (!kids) return; e.stopPropagation(); it.open = !it.open; kids.classList.toggle('open', it.open); tw.textContent = it.open ? '▾' : '▸'; };
      row.onclick = () => { bmSel = it; $$('.ol.sel', box).forEach((x) => x.classList.remove('sel')); row.classList.add('sel'); if (it.page != null) goPage(it.page + 1); else if (it.url) openUrl(it.url); };
      row.ondblclick = () => { bmSel = it; bmEdit('rename'); };
      parent.append(row);
      if (kids) { parent.append(kids); add(it.kids, kids, depth + 1); }
    }
  };
  add(bm, box, 0);
}
$$('.ltabs button').forEach((b) => b.onclick = () => {
  $$('.ltabs button').forEach((x) => x.classList.toggle('on', x === b));
  $('#thumbs').style.display = b.dataset.lt === 'thumbs' ? '' : 'none';
  $('#outline').style.display = b.dataset.lt === 'outline' ? '' : 'none';
  $('#comments').style.display = b.dataset.lt === 'comments' ? '' : 'none';
  if (b.dataset.lt === 'comments') buildComments();
  if (b.dataset.lt === 'thumbs') markThumb();
});

// ───────────────────────── 속성 ─────────────────────────
async function showProps() {
  const box = $('#pProps .pbody');
  const d = cur;
  if (!d) { box.innerHTML = '<div class="empty" style="padding-top:60px">속성 없음</div>'; return; }
  let meta = {};
  try { meta = await d.pdf.getMetadata(); } catch {}
  if (cur !== d) return;
  const info = meta.info || {};
  const date = (s) => { try { const x = PDFDateString.toDateObject(s); return x ? x.toLocaleString('ko-KR') : s || ''; } catch { return s || ''; } };
  const p = d.pages[d.cur - 1];
  const [w, hh] = dims(d, p);
  const mm = (pt) => (pt / 72 * 25.4).toFixed(1);
  const rows = [
    ['#', '파일'], ['이름', d.name], ['크기', fmtSize(d.file.size) + ' (' + d.file.size.toLocaleString() + ' 바이트)'],
    ['쪽 수', d.n + '쪽'], ['이 쪽 크기', mm(w) + ' × ' + mm(hh) + ' mm' + paperName(w, hh)],
    ['#', '문서 정보'], ['제목', info.Title], ['작성자', info.Author], ['주제', info.Subject], ['키워드', info.Keywords],
    ['만든 프로그램', info.Creator], ['PDF 변환기', info.Producer], ['만든 날', date(info.CreationDate)], ['고친 날', date(info.ModDate)],
    ['#', '고급'], ['PDF 판', info.PDFFormatVersion], ['빠른 웹 보기', info.IsLinearized ? '예' : '아니요'],
    ['양식(폼)', info.IsAcroFormPresent ? '있음' : '없음'], ['암호화', info.EncryptFilterName || (info.IsEncrypted ? '예' : '없음')],
    ['전자 서명', !d.sigs || !d.sigs.length ? '없음' : d.sigs.map((r) => (r.ok ? '✅ ' : '❌ ') + (r.cn || '?') + (r.ok ? '' : ' — ' + r.why)).join(' / ')],
  ];
  box.innerHTML = '<table>' + rows.map(([k, v]) => k === '#' ? '<tr class="sec"><td colspan="2">' + esc(v) + '</td></tr>' : '<tr><td>' + esc(k) + '</td><td>' + esc(v == null || v === '' ? '—' : v) + '</td></tr>').join('') + '</table>';
}
function paperName(w, hh) {
  const a = Math.min(w, hh) / 72 * 25.4, b = Math.max(w, hh) / 72 * 25.4;
  const P = [['A0', 841, 1189], ['A1', 594, 841], ['A2', 420, 594], ['A3', 297, 420], ['A4', 210, 297], ['A5', 148, 210], ['B4', 257, 364], ['B5', 182, 257], ['Letter', 215.9, 279.4], ['Legal', 215.9, 355.6]];
  for (const [n, x, y] of P) if (Math.abs(a - x) < 3 && Math.abs(b - y) < 3) return ' (' + n + (w > hh ? ' 가로' : '') + ')';
  return '';
}

// ───────────────────────── 인쇄 · 저장 ─────────────────────────
//  🖨 인쇄 — 쪽 고르기 · 모아찍기(한 장에 2·4·6·9·16쪽) · 용지·방향 · 순서 · 테두리
const PAPERS = { A4: [595.28, 841.89], A3: [841.89, 1190.55], B4: [728.5, 1031.8], Letter: [612, 792] };
const NUP = { 1: [1, 1], 2: [2, 1], 4: [2, 2], 6: [3, 2], 9: [3, 3], 16: [4, 4] };
async function printDoc() {
  const d = cur; if (!d) return;
  const sel = d.psel && d.psel.size > 1 ? targets(d) : null;
  const last = (() => { try { return JSON.parse(localStorage.getItem('hanil-pdf-print') || '{}'); } catch { return {}; } })();
  const opt0 = (v, cur) => (String(v) === String(cur) ? ' selected' : '');
  const html = '<div style="display:flex;gap:18px;flex-wrap:wrap"><div style="min-width:200px"><b>쪽</b>'
    + '<label style="display:block;margin:4px 0"><input type="radio" name="pr" value="all" checked> 모든 쪽 (' + d.n + '쪽)</label>'
    + '<label style="display:block;margin:4px 0"><input type="radio" name="pr" value="cur"> 지금 쪽 (' + d.cur + '쪽)</label>'
    + (sel ? '<label style="display:block;margin:4px 0"><input type="radio" name="pr" value="sel"> 고른 쪽 ' + sel.length + '개</label>' : '')
    + '<label style="display:block;margin:4px 0"><input type="radio" name="pr" value="rng"> 쪽 범위 <input id="prRng" placeholder="예: 1-3, 5" style="width:110px;height:22px"></label>'
    + '<label style="display:block;margin:4px 0"><input type="radio" name="pr" value="odd"> 홀수 쪽만</label><label style="display:block;margin:4px 0"><input type="radio" name="pr" value="even"> 짝수 쪽만</label>'
    + '<label style="display:block;margin:8px 0 0"><input type="checkbox" id="prAnn" checked> 주석(도형·글·스탬프)도 인쇄</label></div>'
    + '<div style="min-width:220px"><b>모아찍기</b>'
    + '<div style="margin:5px 0">한 장에 <select id="prNup">' + [1, 2, 4, 6, 9, 16].map((n) => '<option value="' + n + '"' + opt0(n, last.nup || 1) + '>' + n + '쪽</option>').join('') + '</select></div>'
    + '<div style="margin:5px 0">용지 <select id="prPaper">' + ['A4', 'A3', 'B4', 'Letter', '원래 크기'].map((n) => '<option' + opt0(n, last.paper || 'A4') + '>' + n + '</option>').join('') + '</select>'
    + ' 방향 <select id="prOri">' + [['auto', '자동'], ['p', '세로'], ['l', '가로']].map(([v, t]) => '<option value="' + v + '"' + opt0(v, last.ori || 'auto') + '>' + t + '</option>').join('') + '</select></div>'
    + '<div style="margin:5px 0">순서 <select id="prOrder"><option value="z"' + opt0('z', last.order || 'z') + '>가로 먼저 (1 2 / 3 4)</option><option value="n"' + opt0('n', last.order) + '>세로 먼저 (1 3 / 2 4)</option></select></div>'
    + '<label style="display:block;margin:5px 0"><input type="checkbox" id="prBorder"' + (last.border ? ' checked' : '') + '> 쪽마다 테두리</label>'
    + '<label style="display:block;margin:5px 0"><input type="checkbox" id="prFit"' + (last.fit === false ? '' : ' checked') + '> 용지에 맞춰 줄이기·늘리기</label></div></div>';
  const pend = ask('인쇄', html, { ok: '인쇄…' });
  let opt = null;
  $('#mFoot button').addEventListener('click', () => {
    const r = $('input[name=pr]:checked');
    opt = { r: r && r.value, rng: $('#prRng').value, ann: $('#prAnn').checked, nup: +$('#prNup').value, paper: $('#prPaper').value, ori: $('#prOri').value, order: $('#prOrder').value, border: $('#prBorder').checked, fit: $('#prFit').checked };
  }, { capture: true });
  if (!(await pend) || !opt) return;
  try { localStorage.setItem('hanil-pdf-print', JSON.stringify(opt)); } catch {}
  const all = [...Array(d.n).keys()];
  const pages = opt.r === 'cur' ? [d.cur - 1] : opt.r === 'sel' ? sel : opt.r === 'rng' ? parseRange(opt.rng, d.n) : opt.r === 'odd' ? all.filter((k) => k % 2 === 0) : opt.r === 'even' ? all.filter((k) => k % 2 === 1) : all;
  if (!pages.length) return toast('쪽 범위를 확인하세요');
  if (pages.length > 300 && !(await ask('인쇄', pages.length + '쪽입니다. 모두 준비하는 데 시간이 걸립니다. 계속할까요?', { ok: '계속' }))) return;
  const area = $('#printArea');
  area.innerHTML = '';
  let stop = false;
  ask('인쇄 준비', '<span id="prMsg">페이지 그리는 중…</span>', { ok: '그만', cancel: null, progress: true }).then((v) => { if (v !== '__closed') stop = true; });
  //  쪽 그림(150dpi)
  //  ⚠ 장 수가 많으면 조금 낮춰 메모리를 아낀다(300쪽 이상 → 120dpi)
  const DPI = opt.nup > 4 ? 110 : Math.ceil(pages.length / opt.nup) > 150 ? 120 : 150;
  const renderPg = async (i0) => {
    const i = i0 + 1, pg = await d.pdf.getPage(i);
    const vp = pg.getViewport({ scale: DPI / 72, rotation: (pg.rotate + d.rot) % 360 });
    const cv = h('canvas', { width: Math.floor(vp.width), height: Math.floor(vp.height) });
    const ctx = cv.getContext('2d');
    ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, cv.width, cv.height);
    //  ⚠ 'display' 로 — 고치려고 가져온 주석은 숨기고, 고친 모양은 아래에서 그린다
    await pg.render({ canvasContext: ctx, viewport: vp, annotationMode: AnnotationMode.ENABLE_STORAGE }).promise;
    const sc = DPI / 72, p = d.pages[i - 1], W = p.w, H = p.h;
    const r = { 0: [1, 0, 0, 1, 0, 0], 90: [0, 1, -1, 0, H, 0], 180: [-1, 0, 0, -1, W, H], 270: [0, -1, 1, 0, 0, W] }[d.rot];
    if (opt.ann) EDIT.paintCanvas(ctx, d, i - 1, r.map((v) => v * sc));
    return cv;
  };
  //  용지 크기(pt)와 칸 — 자동 방향: 2·6쪽은 쪽 방향과 반대로(세로 쪽 2개 → 가로 용지에 나란히)
  const first = d.pages[pages[0]], [fw, fh] = dims(d, first);
  const pagePortrait = fh >= fw;
  let [cols, rows] = NUP[opt.nup];
  let paper = opt.paper === '원래 크기' ? [Math.min(fw, fh), Math.max(fw, fh)] : PAPERS[opt.paper];
  let landscape = opt.ori === 'l' || (opt.ori === 'auto' && ((opt.nup === 2 || opt.nup === 6) ? pagePortrait : !pagePortrait));
  if (!landscape) [cols, rows] = [rows, cols];
  const sheet = landscape ? [paper[1], paper[0]] : [paper[0], paper[1]];
  const sheetCss = (opt.paper === '원래 크기' && opt.nup === 1) ? 'auto' : ((opt.paper === '원래 크기' ? Math.round(sheet[0] / 72 * 25.4) + 'mm ' + Math.round(sheet[1] / 72 * 25.4) + 'mm' : opt.paper + (landscape ? ' landscape' : ' portrait')));
  const urls = [];
  const per = opt.nup;
  for (let s0 = 0; s0 < pages.length && !stop; s0 += per) {
    const group = pages.slice(s0, s0 + per);
    let sheetCv;
    if (per === 1 && (opt.paper === '원래 크기' || !opt.fit)) {
      $('#prMsg') && ($('#prMsg').textContent = '페이지 그리는 중… ' + (s0 + 1) + ' / ' + pages.length);
      sheetCv = await renderPg(group[0]);
    } else {
      const SW = Math.round(sheet[0] / 72 * DPI), SH = Math.round(sheet[1] / 72 * DPI);
      sheetCv = h('canvas', { width: SW, height: SH });
      const c = sheetCv.getContext('2d');
      c.fillStyle = '#fff'; c.fillRect(0, 0, SW, SH);
      const M = Math.round(6 / 25.4 * DPI), G = per > 1 ? Math.round(3 / 25.4 * DPI) : 0;      //  여백 6mm · 칸 사이 3mm
      const cw = (SW - 2 * M - (cols - 1) * G) / cols, ch = (SH - 2 * M - (rows - 1) * G) / rows;
      for (let k = 0; k < group.length; k++) {
        if (stop) break;
        $('#prMsg') && ($('#prMsg').textContent = '페이지 그리는 중… ' + (s0 + k + 1) + ' / ' + pages.length + (per > 1 ? ' (한 장에 ' + per + '쪽)' : ''));
        const pc = await renderPg(group[k]);
        const col = opt.order === 'n' ? Math.floor(k / rows) : k % cols, row = opt.order === 'n' ? k % rows : Math.floor(k / cols);
        let sc = Math.min(cw / pc.width, ch / pc.height);
        if (!opt.fit && per === 1) sc = Math.min(1, sc);
        const w = pc.width * sc, hh = pc.height * sc;
        const x = M + col * (cw + G) + (cw - w) / 2, y = M + row * (ch + G) + (ch - hh) / 2;
        c.drawImage(pc, x, y, w, hh);
        if (opt.border) { c.strokeStyle = '#555'; c.lineWidth = Math.max(1, DPI / 150); c.strokeRect(x, y, w, hh); }
      }
    }
    const blob = await new Promise((r) => sheetCv.toBlob(r, 'image/jpeg', 0.92));
    const u = URL.createObjectURL(blob);
    urls.push(u);
    area.append(h('img', { src: u }));
  }
  if (stop) { area.innerHTML = ''; urls.forEach(URL.revokeObjectURL); return; }
  closeModal();
  //  용지 크기·방향을 프린터 창에 알려 준다
  let ps = $('#printPageStyle');
  if (!ps) { ps = h('style', { id: 'printPageStyle' }); document.head.append(ps); }
  //  그림 크기 = 용지 크기에서 조금 뺀 것(반올림으로 넘치면 빈 장이 생김) · 용지를 모르면(원래 크기) 화면 단위로
  const mm = (v) => (v / 72 * 25.4).toFixed(2);
  const imgCss = sheetCss === 'auto' ? '' : '#printArea img{width:' + (mm(sheet[0]) - 0.6).toFixed(2) + 'mm;height:' + (mm(sheet[1]) - 0.6).toFixed(2) + 'mm}';
  ps.textContent = '@media print{@page{size:' + sheetCss + ';margin:0}' + imgCss + '}';
  const mine = $$('img', area);
  await Promise.all(mine.map((im) => im.decode().catch(() => {})));
  window.print();
  //  ⚠ 이번에 만든 그림만 치운다(바로 다시 인쇄하면 새 그림을 지우지 않게)
  setTimeout(() => { mine.forEach((im) => im.remove()); urls.forEach(URL.revokeObjectURL); }, 1000);
}
//  💾 저장 — 고친 것이 있으면 표준 주석을 넣은 PDF 를 새로 만든다
//   윈도우 프로그램: 그 파일에 바로 · 크롬(파일을 「열기」로 연 것): 그 파일에 바로 · 그 밖: 저장할 곳을 묻거나 내려받기
async function saveDoc(asNew = false, transform = null) {
  const d = cur; if (!d) return false;
  if (d.signed && d.mod && !transform && !(await ask('서명된 문서', '이 문서에는 <b>전자 서명</b>이 있습니다. 고친 것을 저장하면 <b>서명이 깨집니다</b>(서명 뒤에 바뀐 것으로 나옴).<br>그래도 저장할까요?', { ok: '저장' }))) return false;
  let bytes;
  try { toast('저장 준비 중…', 60000); bytes = await EDIT.buildPdf(d); if (transform) bytes = await transform(bytes); }
  catch (e) { console.error(e); ask('저장하지 못함', esc(String(e.message || e)), { cancel: null }); return false; }
  const blob = new Blob([bytes], { type: 'application/pdf' });
  let name = d.name;
  try {
    if (HOST && HOST.save) {
      const r = await HOST.save(d, bytes, asNew);
      if (!r) { toast('저장을 그만두었습니다'); return false; }
      if (r.name) name = r.name;
      if (r.path) d.path = r.path;
    } else if (!asNew && d.handle && d.handle.createWritable) {
      if (d.handle.requestPermission && (await d.handle.requestPermission({ mode: 'readwrite' })) !== 'granted') throw new Error('그 파일에 쓸 권한을 받지 못했습니다');
      const w = await d.handle.createWritable(); await w.write(blob); await w.close();
    } else if (window.showSaveFilePicker) {
      const hd = await window.showSaveFilePicker({ suggestedName: d.name, types: [{ description: 'PDF 문서', accept: { 'application/pdf': ['.pdf'] } }] });
      const w = await hd.createWritable(); await w.write(blob); await w.close();
      d.handle = hd; name = hd.name;
    } else download(blob, d.name);
  } catch (e) {
    if (e && e.name === 'AbortError') { toast('저장을 그만두었습니다'); return false; }
    console.error(e);
    ask('저장하지 못함', esc(String(e.message || e)) + '<br><br>대신 내려받기로 저장합니다.', { cancel: null }).then(() => download(blob, d.name));
    return false;
  }
  d.name = name; d.mod = false;
  renderTabs();
  toast('저장했습니다 — ' + name);
  return true;
}

// ───────────────────────── 리본 ─────────────────────────
const I = {
  open: '<path d="M2 6a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v1H7.5a2 2 0 0 0-1.9 1.4L3 18V6z" fill="#e8a21a"/><path d="M5.6 10.4A2 2 0 0 1 7.5 9H22l-3.2 9.4a2 2 0 0 1-1.9 1.6H3z" fill="#f6c444"/>',
  print: '<rect x="6" y="2" width="12" height="7" fill="#fff" stroke="#777"/><rect x="2" y="8" width="20" height="9" rx="2" fill="#7d7d7d"/><rect x="6" y="14" width="12" height="8" fill="#fff" stroke="#777"/>',
  save: '<path d="M4 3h13l4 4v13a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z" fill="#6d5fc7"/><rect x="7" y="3" width="9" height="6" fill="#e7e3fb"/><rect x="6" y="13" width="12" height="8" fill="#fff"/>',
  hand: '<path d="M7 11V5.5a1.5 1.5 0 0 1 3 0V10V4a1.5 1.5 0 0 1 3 0v6V5a1.5 1.5 0 0 1 3 0v6-3a1.5 1.5 0 0 1 3 0v6c0 4.5-3 8-7.5 8-3 0-4.6-1.4-6.3-4L3.4 14a1.5 1.5 0 0 1 2.5-1.6L7 14z" fill="#fde7c4" stroke="#8a5a1c" stroke-width="1.2" stroke-linejoin="round"/>',
  select: '<path d="M8 4h3M9.5 4v16M8 20h3" stroke="#222" stroke-width="1.8" fill="none"/><rect x="12" y="8" width="9" height="8" fill="#9cc3f0"/><path d="M13 11h6M13 13.5h4" stroke="#1b4f8a" stroke-width="1.3"/>',
  actual: '<rect x="4" y="2" width="16" height="20" fill="#fff" stroke="#555"/><text x="12" y="16" font-size="8" text-anchor="middle" font-weight="700" fill="#2b6cb0">1:1</text>',
  width: '<rect x="4" y="2" width="16" height="20" fill="#fff" stroke="#555"/><path d="M2 12h20M5 9l-3 3 3 3M19 9l3 3-3 3" stroke="#2b6cb0" stroke-width="1.8" fill="none"/>',
  page: '<rect x="4" y="2" width="16" height="20" fill="#fff" stroke="#555"/><path d="M7 6h10v12H7z" stroke="#2b6cb0" stroke-width="1.8" fill="none"/>',
  zin: '<circle cx="10" cy="10" r="7" fill="#eaf3ff" stroke="#2b6cb0" stroke-width="2"/><path d="M15 15l6 6" stroke="#555" stroke-width="3"/><path d="M6.5 10h7M10 6.5v7" stroke="#2b6cb0" stroke-width="2"/>',
  zout: '<circle cx="10" cy="10" r="7" fill="#eaf3ff" stroke="#2b6cb0" stroke-width="2"/><path d="M15 15l6 6" stroke="#555" stroke-width="3"/><path d="M6.5 10h7" stroke="#2b6cb0" stroke-width="2"/>',
  rl: '<path d="M8 4a9 9 0 1 1-3 11" fill="none" stroke="#2b6cb0" stroke-width="2.2"/><path d="M3 3v6h6z" fill="#2b6cb0"/>',
  rr: '<path d="M16 4a9 9 0 1 0 3 11" fill="none" stroke="#2b6cb0" stroke-width="2.2"/><path d="M21 3v6h-6z" fill="#2b6cb0"/>',
  first: '<path d="M6 5v14M18 5l-9 7 9 7z" fill="#3b9a3b" stroke="#3b9a3b" stroke-width="2"/>',
  prev: '<path d="M16 5l-9 7 9 7z" fill="#3b9a3b"/>',
  next: '<path d="M8 5l9 7-9 7z" fill="#3b9a3b"/>',
  last: '<path d="M18 5v14M6 5l9 7-9 7z" fill="#3b9a3b" stroke="#3b9a3b" stroke-width="2"/>',
  find: '<rect x="3" y="2" width="14" height="18" fill="#fff" stroke="#666"/><path d="M6 7h8M6 10h8M6 13h5" stroke="#999"/><circle cx="15" cy="15" r="4.5" fill="#fff6c8" stroke="#2b6cb0" stroke-width="2"/><path d="M18 18l4 4" stroke="#555" stroke-width="2.6"/>',
  search: '<path d="M2 6a2 2 0 0 1 2-2h5l2 2h9a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2z" fill="#f6c444"/><circle cx="13" cy="13" r="4.5" fill="#fff" stroke="#2b6cb0" stroke-width="2"/><path d="M16 16l5 5" stroke="#555" stroke-width="2.6"/>',
  left: '<rect x="2" y="3" width="20" height="18" fill="#fff" stroke="#555"/><rect x="2" y="3" width="7" height="18" fill="#9cc3f0" stroke="#555"/>',
  right: '<rect x="2" y="3" width="20" height="18" fill="#fff" stroke="#555"/><rect x="15" y="3" width="7" height="18" fill="#9cc3f0" stroke="#555"/>',
  props: '<rect x="3" y="3" width="18" height="18" fill="#fff" stroke="#555"/><path d="M6 8h4M6 12h4M6 16h4" stroke="#888" stroke-width="1.6"/><path d="M12 8h6M12 12h6M12 16h6" stroke="#2b6cb0" stroke-width="1.6"/>',
  one: '<rect x="7" y="2" width="10" height="9" fill="#fff" stroke="#555"/><rect x="7" y="13" width="10" height="9" fill="#fff" stroke="#555"/>',
  two: '<rect x="2" y="2" width="9" height="9" fill="#fff" stroke="#555"/><rect x="13" y="2" width="9" height="9" fill="#fff" stroke="#555"/><rect x="2" y="13" width="9" height="9" fill="#fff" stroke="#555"/><rect x="13" y="13" width="9" height="9" fill="#fff" stroke="#555"/>',
  full: '<path d="M3 9V3h6M21 9V3h-6M3 15v6h6M21 15v6h-6" fill="none" stroke="#2b6cb0" stroke-width="2.2"/>',
  help: '<circle cx="12" cy="12" r="10" fill="#2b6cb0"/><text x="12" y="17" text-anchor="middle" font-size="14" font-weight="700" fill="#fff">?</text>',
 sel: '<path d="M5 3l13 8-6 1.5 3.5 7-2.5 1.2-3.4-7L5 18z" fill="#fff" stroke="#222" stroke-width="1.4" stroke-linejoin="round"/>',
  tRect: '<rect x="3" y="5" width="18" height="14" fill="none" stroke="#e5262e" stroke-width="2.2"/>',
  tEll: '<ellipse cx="12" cy="12" rx="9.5" ry="7.5" fill="none" stroke="#e5262e" stroke-width="2.2"/>',
  tLine: '<path d="M3 20L21 4" stroke="#e5262e" stroke-width="2.4"/>',
  tArrow: '<path d="M3 20L20 5M12 5h8v8" fill="none" stroke="#e5262e" stroke-width="2.4" stroke-linejoin="round"/>',
  tPen: '<path d="M3 21l1.5-5L16 4.5l3.5 3.5L8 19.5z" fill="#ffd27a" stroke="#555" stroke-width="1.3"/><path d="M14 6.5l3.5 3.5" stroke="#555"/>',
  tHi: '<rect x="2" y="13" width="20" height="7" fill="#ffeb3b"/><path d="M6 3l9 0-2 9H8z" fill="#f5c400" stroke="#8a6d00"/>',
  tText: '<rect x="2" y="3" width="20" height="18" fill="#fff" stroke="#555"/><text x="12" y="17" text-anchor="middle" font-size="13" font-weight="700" fill="#e5262e">T</text>',
  tWhite: '<rect x="3" y="4" width="18" height="16" fill="#fff" stroke="#888" stroke-dasharray="2 2"/><path d="M6 9h12M6 13h8" stroke="#ccc" stroke-width="2"/>',
  tImg: '<rect x="2" y="4" width="20" height="16" rx="1" fill="#eaf3ff" stroke="#2b6cb0"/><circle cx="8" cy="9" r="2" fill="#f6c444"/><path d="M3 19l6-6 4 4 3-3 5 5z" fill="#3b9a3b"/>',
  undo: '<path d="M9 5L4 10l5 5" fill="none" stroke="#2b6cb0" stroke-width="2.2"/><path d="M4 10h10a6 6 0 0 1 0 12h-3" fill="none" stroke="#2b6cb0" stroke-width="2.2"/>',
  redo: '<path d="M15 5l5 5-5 5" fill="none" stroke="#2b6cb0" stroke-width="2.2"/><path d="M20 10H10a6 6 0 0 0 0 12h3" fill="none" stroke="#2b6cb0" stroke-width="2.2"/>',
  del: '<path d="M5 7h14l-1.2 14H6.2z" fill="#f3d2d2" stroke="#b22"/><path d="M3 7h18M9 7V4h6v3" fill="none" stroke="#b22" stroke-width="1.6"/>',
  dup: '<rect x="3" y="3" width="13" height="13" fill="#fff" stroke="#555"/><rect x="8" y="8" width="13" height="13" fill="#eaf3ff" stroke="#2b6cb0"/>',
  saveAs: '<path d="M4 3h13l4 4v13a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z" fill="#6d5fc7"/><rect x="6" y="13" width="12" height="8" fill="#fff"/><path d="M14 4l6 6" stroke="#f6c444" stroke-width="3"/>',
  keys: '<rect x="2" y="6" width="20" height="12" rx="2" fill="#fff" stroke="#555"/><path d="M5 9h2M9 9h2M13 9h2M17 9h2M5 12h2M9 12h2M13 12h2M17 12h2M7 15h10" stroke="#555" stroke-width="1.5"/>',
};
const svg = (n) => '<svg viewBox="0 0 24 24">' + I[n] + '</svg>';
Object.assign(I, {
  poly: '<path d="M4 18L7 5l10 2 3 11z" fill="none" stroke="#e5262e" stroke-width="2" stroke-linejoin="round"/>',
  polyl: '<path d="M3 18l5-9 5 6 5-10 3 4" fill="none" stroke="#e5262e" stroke-width="2" stroke-linejoin="round"/>',
  cloud: '<path d="M7 18a3 3 0 0 1-1-5.8A4 4 0 0 1 13 8a4 4 0 0 1 6 3.5 3 3 0 0 1-1 6.5z" fill="none" stroke="#e5262e" stroke-width="2"/>',
  callout: '<rect x="9" y="3" width="13" height="10" fill="#fff" stroke="#e5262e" stroke-width="1.6"/><path d="M11 13L3 21" stroke="#e5262e" stroke-width="1.8"/><path d="M12 7h7M12 10h5" stroke="#999"/>',
  mdist: '<path d="M3 12h18M3 8v8M21 8v8" stroke="#2b6cb0" stroke-width="1.8"/>',
  mperim: '<path d="M4 18L6 6l12 2 2 10" fill="none" stroke="#2b6cb0" stroke-width="1.8" stroke-dasharray="3 2"/>',
  marea: '<path d="M4 18L6 6l12 2 2 10z" fill="#cfe0f7" stroke="#2b6cb0" stroke-width="1.6"/>',
  scale: '<rect x="2" y="9" width="20" height="7" fill="#fde7c4" stroke="#8a5a1c"/><path d="M5 9v3M8 9v4M11 9v3M14 9v4M17 9v3M20 9v4" stroke="#8a5a1c"/>',
  link: '<path d="M10 14a4 4 0 0 1 0-5.6l3-3a4 4 0 0 1 5.6 5.6l-1.5 1.5M14 10a4 4 0 0 1 0 5.6l-3 3A4 4 0 0 1 5.4 13l1.5-1.5" fill="none" stroke="#1a73e8" stroke-width="2"/>',
  redact: '<rect x="3" y="6" width="18" height="5" fill="#111"/><path d="M3 15h18M3 19h12" stroke="#999" stroke-width="2"/><rect x="2" y="5" width="20" height="7" fill="none" stroke="#e5262e" stroke-width="1.4"/>',
  redfind: '<rect x="2" y="5" width="12" height="5" fill="#111"/><circle cx="16" cy="15" r="4.5" fill="#fff" stroke="#e5262e" stroke-width="2"/><path d="M19 18l3 3" stroke="#555" stroke-width="2.6"/>',
  apply: '<rect x="3" y="4" width="18" height="16" fill="#fff" stroke="#555"/><rect x="6" y="8" width="12" height="4" fill="#111"/><path d="M7 16l3 2 6-6" fill="none" stroke="#3b9a3b" stroke-width="2.2"/>',
  docp: '<path d="M5 2h10l4 4v16H5z" fill="#fff" stroke="#555"/><circle cx="16" cy="16" r="5" fill="#2b6cb0"/><path d="M16 14v5M16 12v.5" stroke="#fff" stroke-width="2"/>',
  list: '<rect x="3" y="3" width="18" height="18" fill="#fffbe6" stroke="#b08900"/><path d="M6 8h12M6 12h12M6 16h8" stroke="#b08900" stroke-width="1.6"/>',
  prevA: '<path d="M3 4h18v12H10l-5 4v-4H3z" fill="#ffd84d" stroke="#8a6d00"/><path d="M14 7l-4 3 4 3" fill="none" stroke="#3b9a3b" stroke-width="2"/>',
  nextA: '<path d="M3 4h18v12H10l-5 4v-4H3z" fill="#ffd84d" stroke="#8a6d00"/><path d="M10 7l4 3-4 3" fill="none" stroke="#3b9a3b" stroke-width="2"/>',
  csv: '<path d="M5 2h10l4 4v16H5z" fill="#e6f4ea" stroke="#1a7f37"/><text x="12" y="17" text-anchor="middle" font-size="6" font-weight="700" fill="#1a7f37">CSV</text>',
  flat: '<rect x="3" y="12" width="18" height="8" fill="#ddd" stroke="#555"/><path d="M7 4h10v6H7z" fill="#ffd84d" stroke="#8a6d00"/><path d="M12 10v3" stroke="#555" stroke-width="2"/>',
  compare: '<path d="M2 3h8v18H2zM14 3h8v18h-8z" fill="#fff" stroke="#555"/><path d="M4 8h4M4 12h4M16 8h4M16 12h4" stroke="#999"/><path d="M4 16h4" stroke="#c8102e" stroke-width="2"/><path d="M16 16h4" stroke="#1a7f37" stroke-width="2"/>',
  bmAdd: '<path d="M6 2h12v20l-6-5-6 5z" fill="#2b6cb0"/><path d="M12 7v6M9 10h6" stroke="#fff" stroke-width="2"/>',
  bmRen: '<path d="M6 2h12v20l-6-5-6 5z" fill="#2b6cb0"/><path d="M9 12l5-5 2 2-5 5H9z" fill="#fff"/>',
  bmDel: '<path d="M6 2h12v20l-6-5-6 5z" fill="#2b6cb0"/><path d="M9 7l6 6M15 7l-6 6" stroke="#fff" stroke-width="2"/>',
  bmAuto: '<path d="M3 2h8v15l-4-3-4 3zM13 2h8v15l-4-3-4 3z" fill="#2b6cb0"/><path d="M5 20h14" stroke="#555" stroke-width="2"/>',
  hf: '<path d="M5 2h14v20H5z" fill="#fff" stroke="#555"/><path d="M7 5h10M7 19h10" stroke="#2b6cb0" stroke-width="2"/><path d="M8 10h8M8 13h8" stroke="#ccc"/>',
  bates: '<path d="M5 2h14v20H5z" fill="#fff" stroke="#555"/><text x="12" y="19" text-anchor="middle" font-size="5" font-weight="700" fill="#c8102e">000123</text>',
  combine: '<path d="M2 3h8v10H2zM14 3h8v10h-8z" fill="#fff" stroke="#555"/><path d="M6 13v3h12v-3M12 16v5" fill="none" stroke="#2b6cb0" stroke-width="2"/>',
  split: '<path d="M7 2h10v10H7z" fill="#fff" stroke="#555"/><path d="M12 12v3M12 15l-6 4M12 15l6 4" fill="none" stroke="#2b6cb0" stroke-width="2"/>',
  tts: '<path d="M3 9h4l5-4v14l-5-4H3z" fill="#2b6cb0"/><path d="M15 8a5 5 0 0 1 0 8M18 5a9 9 0 0 1 0 14" fill="none" stroke="#2b6cb0" stroke-width="1.8"/>',
  opt: '<path d="M5 2h10l4 4v16H5z" fill="#fff" stroke="#555"/><path d="M8 17l3-6 3 3 3-7" fill="none" stroke="#1a7f37" stroke-width="2"/>',
  tedit: '<path d="M3 20h18" stroke="#555" stroke-width="1.5"/><text x="9" y="16" text-anchor="middle" font-size="13" font-weight="700" fill="#222">가</text><path d="M14 17l6-10 2 1.2-6 10-2.5 1z" fill="#f6c444" stroke="#8a5a1c"/>',
  fText: '<rect x="2" y="7" width="20" height="10" fill="#fff" stroke="#555"/><path d="M6 9.5v5M5 9.5h2M5 14.5h2" stroke="#222"/>',
  fCheck: '<rect x="4" y="4" width="16" height="16" rx="2" fill="#fff" stroke="#555"/><path d="M7 12l4 4 6-8" fill="none" stroke="#1a7f37" stroke-width="2.4"/>',
  fRadio: '<circle cx="12" cy="12" r="8" fill="#fff" stroke="#555"/><circle cx="12" cy="12" r="4" fill="#2b6cb0"/>',
  fCombo: '<rect x="2" y="7" width="20" height="10" fill="#fff" stroke="#555"/><rect x="15" y="7" width="7" height="10" fill="#e5e5e5" stroke="#555"/><path d="M16.5 11l2 2 2-2" fill="none" stroke="#222"/>',
  fList: '<rect x="3" y="3" width="18" height="18" fill="#fff" stroke="#555"/><path d="M6 8h12M6 12h12M6 16h12" stroke="#999"/><rect x="5" y="10.5" width="14" height="3" fill="#9dc3f0"/>',
  fBtn: '<rect x="3" y="7" width="18" height="10" rx="3" fill="#e5e5e5" stroke="#555"/><text x="12" y="14.5" text-anchor="middle" font-size="6" fill="#222">OK</text>',
  fSig: '<rect x="2" y="6" width="20" height="12" fill="#fff" stroke="#555"/><path d="M5 15c2-4 3-4 4 0s2 1 3-2 2 0 3 1 2-1 4-1" fill="none" stroke="#2b6cb0" stroke-width="1.4"/>',
  signc: '<path d="M5 2h10l4 4v16H5z" fill="#fff" stroke="#555"/><circle cx="15" cy="15" r="5" fill="#c8102e"/><path d="M13 19l-1 4 3-2 3 2-1-4" fill="#c8102e"/><path d="M8 8h6M8 11h4" stroke="#999"/>',
  signv: '<path d="M5 2h10l4 4v16H5z" fill="#fff" stroke="#555"/><circle cx="15" cy="16" r="5.5" fill="#1a7f37"/><path d="M12.5 16l2 2 3.5-4" fill="none" stroke="#fff" stroke-width="1.8"/>',
  word: '<path d="M7 2h10l4 4v16H7z" fill="#fff" stroke="#2b579a"/><rect x="2" y="7" width="11" height="11" rx="1" fill="#2b579a"/><text x="7.5" y="16" text-anchor="middle" font-size="8" font-weight="700" fill="#fff">W</text>',
  excel: '<path d="M7 2h10l4 4v16H7z" fill="#fff" stroke="#1d6f42"/><rect x="2" y="7" width="11" height="11" rx="1" fill="#1d6f42"/><text x="7.5" y="16" text-anchor="middle" font-size="8" font-weight="700" fill="#fff">X</text>',
  snap: '<rect x="2" y="6" width="20" height="14" rx="2" fill="#6b7d93"/><circle cx="12" cy="13" r="4.2" fill="#dfe8f3" stroke="#fff" stroke-width="1.4"/><rect x="8" y="3.5" width="8" height="3" fill="#6b7d93"/>',
  clip: '<rect x="4" y="4" width="16" height="18" rx="1.5" fill="#d9a35b" stroke="#8a5a1c"/><rect x="7" y="2" width="10" height="5" rx="1" fill="#eee" stroke="#777"/><rect x="7" y="9" width="10" height="10" fill="#fff"/>',
  cut: '<circle cx="7" cy="18" r="3" fill="none" stroke="#555" stroke-width="2"/><circle cx="17" cy="18" r="3" fill="none" stroke="#555" stroke-width="2"/><path d="M9 16L17 3M15 16L7 3" stroke="#555" stroke-width="2"/>',
  copy: '<rect x="3" y="3" width="12" height="14" fill="#fff" stroke="#555"/><rect x="9" y="7" width="12" height="14" fill="#eaf3ff" stroke="#2b6cb0"/>',
  paste: '<rect x="4" y="4" width="14" height="18" rx="1.5" fill="#d9a35b" stroke="#8a5a1c"/><rect x="7" y="2" width="8" height="4" fill="#eee" stroke="#777"/><rect x="10" y="10" width="11" height="12" fill="#fff" stroke="#2b6cb0"/>',
  stampI: '<path d="M9 3h6v6l3 4H6l3-4z" fill="#8b8b8b"/><rect x="3" y="13" width="18" height="4" fill="#6b6b6b"/><rect x="3" y="19" width="18" height="2" fill="#e5262e"/>',
  note: '<path d="M3 3h18v13l-5 5H3z" fill="#ffd84d" stroke="#8a6d00"/><path d="M16 21v-5h5" fill="#f0c020" stroke="#8a6d00"/><path d="M6 8h12M6 11h12M6 14h7" stroke="#8a6d00"/>',
  type: '<rect x="2" y="3" width="20" height="18" fill="#fff" stroke="#777"/><text x="5" y="16" font-size="11" font-weight="700" fill="#222">T</text><path d="M14 6v12" stroke="#222"/>',
  hlT: '<rect x="3" y="12" width="18" height="8" fill="#ffeb3b"/><text x="12" y="18" text-anchor="middle" font-size="13" font-weight="700" fill="#222">T</text>',
  ulT: '<text x="12" y="16" text-anchor="middle" font-size="14" font-weight="700" fill="#222">T</text><path d="M4 20h16" stroke="#1a73e8" stroke-width="2.4"/>',
  soT: '<text x="12" y="18" text-anchor="middle" font-size="14" font-weight="700" fill="#222">T</text><path d="M4 13h16" stroke="#e5262e" stroke-width="2.4"/>',
  eraser: '<path d="M3 16l9-9 7 7-6 6H7z" fill="#f4a3b4" stroke="#a33"/><path d="M12 7l7 7" stroke="#a33"/><path d="M7 20h14" stroke="#555"/>',
  ins: '<path d="M5 2h9l5 5v15H5z" fill="#fff" stroke="#555"/><circle cx="17" cy="17" r="5.5" fill="#3b9a3b"/><path d="M17 14v6M14 17h6" stroke="#fff" stroke-width="2"/>',
  pdel: '<path d="M5 2h9l5 5v15H5z" fill="#fff" stroke="#555"/><circle cx="17" cy="17" r="5.5" fill="#d33"/><path d="M15 15l4 4M19 15l-4 4" stroke="#fff" stroke-width="2"/>',
  ext: '<path d="M3 4h9l3 3v13H3z" fill="#fff" stroke="#555"/><path d="M9 2h9l3 3v13H9z" fill="#eaf3ff" stroke="#2b6cb0"/><path d="M13 13h8M18 10l3 3-3 3" stroke="#2b6cb0" stroke-width="1.8" fill="none"/>',
  crop: '<path d="M6 2v16h16M2 6h16v16" fill="none" stroke="#2b6cb0" stroke-width="2.4"/>',
  pnum: '<path d="M5 2h14v20H5z" fill="#fff" stroke="#555"/><text x="12" y="19" text-anchor="middle" font-size="8" font-weight="700" fill="#2b6cb0">1..N</text>',
  wm: '<path d="M5 2h14v20H5z" fill="#fff" stroke="#555"/><text x="12" y="15" text-anchor="middle" font-size="9" font-weight="700" fill="#e5262e" opacity=".55" transform="rotate(-35 12 12)">A</text>',
  up: '<path d="M12 4l7 8h-4v8H9v-8H5z" fill="#3b9a3b"/>',
  down: '<path d="M12 20l7-8h-4V4H9v8H5z" fill="#3b9a3b"/>',
  blank: '<path d="M5 2h10l4 4v16H5z" fill="#fff" stroke="#555"/><path d="M15 2v4h4" fill="none" stroke="#555"/>',
  objedit: '<rect x="3" y="5" width="13" height="10" fill="#eaf3ff" stroke="#2b6cb0"/><path d="M4 14l4-4 3 3 2-2 3 3" fill="#3b9a3b"/><rect x="1.5" y="3.5" width="3" height="3" fill="#fff" stroke="#c8102e"/><rect x="14.5" y="13.5" width="3" height="3" fill="#fff" stroke="#c8102e"/><path d="M15 17l6 6M21 18v5h-5" stroke="#c8102e" stroke-width="1.8" fill="none"/>',
  img2pdf: '<rect x="2" y="3" width="12" height="10" fill="#eaf3ff" stroke="#2b6cb0"/><path d="M3 12l4-4 3 3 2-2 2 3" fill="#3b9a3b"/><path d="M11 10h9l2 2v10H11z" fill="#fff" stroke="#c8102e"/><text x="16.5" y="19" text-anchor="middle" font-size="5" font-weight="700" fill="#c8102e">PDF</text>',
  expImg: '<path d="M3 2h10l3 3v11H3z" fill="#fff" stroke="#c8102e"/><text x="9" y="11" text-anchor="middle" font-size="5" font-weight="700" fill="#c8102e">PDF</text><rect x="10" y="11" width="12" height="11" fill="#eaf3ff" stroke="#2b6cb0"/><path d="M11 21l4-4 3 3 2-2 2 3" fill="#3b9a3b"/>',
  upd: '<path d="M20 12a8 8 0 1 1-2.3-5.6" fill="none" stroke="#2b6cb0" stroke-width="2.2" stroke-linecap="round"/><path d="M20 3v5h-5" fill="none" stroke="#2b6cb0" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/><path d="M12 8v5l3 2" fill="none" stroke="#3b9a3b" stroke-width="2" stroke-linecap="round"/>',
  gear: '<circle cx="12" cy="12" r="3.5" fill="none" stroke="#555" stroke-width="2"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1" stroke="#555" stroke-width="2.2"/>',
  pundo: '<path d="M5 2h12v20H5z" fill="#fff" stroke="#555"/><path d="M10 9l-3 3 3 3" fill="none" stroke="#2b6cb0" stroke-width="2"/><path d="M7 12h7a3 3 0 0 1 0 6h-2" fill="none" stroke="#2b6cb0" stroke-width="2"/>',
  find2: '<circle cx="10" cy="10" r="6.5" fill="#fff6c8" stroke="#2b6cb0" stroke-width="2"/><path d="M15 15l6 6" stroke="#555" stroke-width="3"/>',
});
//  🎀 리본 — PDF-XChange 와 같은 탭·같은 무리(되는 것만)
//   [모양, 명령, 글, 그림, 도움말, (menu: [[글, 명령], …])]
//   big=큰 단추 · sm=작은 단추(세 개씩 쌓음) · ico=그림만(세 개씩) · menu=▾ 펼침 · 'style'·'zoom'·'nav' = 묶음 칸
const RIB = {
  home: [
    ['도구', [['big', 'hand', '손', 'hand', 'H'], ['big', 'select', '텍스트 선택', 'select', 'V'], ['big', 'tSel', '주석 선택', 'sel', '넣은 도형 고르기·옮기기'],
      ['sm', 'tSnap', '스냅샷', 'snap', '네모를 끌면 그 부분 · 한 번 누르면 보이는 화면 전체를 그림으로 복사'], ['menu', 'mClip', '클립보드', 'clip', '', [['잘라내기 (Ctrl+X)', 'oCut'], ['복사 (Ctrl+C)', 'oCopy'], ['붙여넣기 (Ctrl+V)', 'oPaste']]],
      ['menu', 'mFind', '찾기', 'find2', '', [['이 문서에서 찾기 (Ctrl+F)', 'find'], ['여러 문서·폴더 검색 (Ctrl+Shift+F)', 'searchPane']]]]],
    ['보기', 'zoom'],
    ['개체', [['big', 'tTEdit', '글자 고치기', 'tedit', '원래 글자를 눌러 고치기(저장하면 바뀜)'], ['big', 'oEdit', '개체 편집', 'objedit', 'PDF 안의 그림을 골라 옮기기·크기 바꾸기·지우기·복사'], ['big', 'tImg', '이미지', 'tImg', '파일에서 · Ctrl+V 붙여넣기'], ['big', 'tText', '글상자', 'tText', ''], ['big', 'tSel', '선택', 'sel', '']]],
    ['주석', [['sm', 'tType', '타자기', 'type', '테두리 없는 글'], ['sm', 'mhl', '강조 표시', 'hlT', '글자를 끌어 고르면 노란 칠'], ['sm', 'mul', '밑줄', 'ulT', '글자를 끌어 고르면 밑줄'],
      ['sm', 'tNote', '스티커 메모', 'note', ''], ['sm', 'tArrow', '화살표', 'tArrow', ''], ['sm', 'tRect', '사각형', 'tRect', '']]],
    ['', [['stamp']]],
    ['페이지', [['big', 'pRotR', '페이지 회전', 'rr', '고른 페이지를 오른쪽으로(저장됨)'], ['big', 'pDel', '페이지 삭제', 'pdel', '']]],
  ],
  view: [
    ['도구', [['sm', 'hand', '손', 'hand', ''], ['sm', 'select', '텍스트 선택', 'select', '']]],
    ['이동', 'nav'],
    ['확대/축소', [['big', 'actual', '실제 크기', 'actual', 'Ctrl+1'], ['sm', 'page', '페이지에 맞춤', 'page', 'Ctrl+0'], ['sm', 'width', '너비에 맞춤', 'width', 'Ctrl+2'], ['sm', 'zoomIn', '확대', 'zin', 'Ctrl++'], ['sm', 'zoomOut', '축소', 'zout', 'Ctrl+-']]],
    ['', [['menu', 'mVRot', '보기 회전', 'rr', '화면만 돌림(저장 안 됨)', [['오른쪽으로', 'rotR'], ['왼쪽으로', 'rotL']]]]],
    ['페이지 표시', [['big', 'one', '연속', 'one', ''], ['big', 'two', '두 페이지', 'two', '']]],
    ['창', [['sm', 'leftPane', '탐색 창', 'left', 'F4'], ['sm', 'searchPane', '검색 창', 'search', ''], ['sm', 'propsPane', '속성 창', 'props', ''], ['big', 'full', '전체 화면', 'full', 'F11'], ['big', 'tts', '읽어 주기', 'tts', '지금 쪽부터 소리로 · 다시 누르면 멈춤']]],
  ],
  edit: [
    ['도구', [['sm', 'hand', '손', 'hand', ''], ['sm', 'select', '텍스트 선택', 'select', '']]],
    ['', [['big', 'tSel', '주석 선택', 'sel', '옮기기·크기·지우기']]],
    ['텍스트', [['sm', 'tType', '타자기', 'type', ''], ['sm', 'tText', '텍스트 상자', 'tText', ''], ['sm', 'tCallout', '설명선', 'callout', '고리점을 누르고 글상자 자리로 끌기'], ['sm', 'tTEdit', '글자 고치기', 'tedit', '원래 글자']]],
    ['참고', [['sm', 'tNote', '스티커 메모', 'note', '']]],
    ['텍스트 마크업', [['sm', 'mhl', '강조 표시', 'hlT', '글자를 끌어 고르기'], ['sm', 'mul', '밑줄', 'ulT', ''], ['sm', 'mso', '취소선', 'soT', '']]],
    ['그리기', [['sm', 'tLine', '선', 'tLine', 'Shift: 45°'], ['sm', 'tArrow', '화살표', 'tArrow', ''], ['sm', 'tRect', '사각형', 'tRect', 'Shift: 정사각형'], ['sm', 'tEll', '원', 'tEll', 'Shift: 정원'],
      ['sm', 'tPen', '연필', 'tPen', ''], ['sm', 'tHi', '형광펜', 'tHi', ''], ['sm', 'tWhite', '가리기', 'tWhite', '흰 상자로 덮기'], ['sm', 'tErase', '지우개', 'eraser', '누른 도형 지우기'],
      ['sm', 'tPoly', '다각형', 'poly', '누를 때마다 꼭짓점 · 두 번 누르거나 Enter 로 끝'], ['sm', 'tPolyline', '꺾은선', 'polyl', ''], ['sm', 'tCloud', '구름', 'cloud', '고칠 곳을 구름으로 둘러싸기']]],
    ['측정', [['sm', 'tMDist', '거리', 'mdist', '두 점 사이(mm)'], ['sm', 'tMPerim', '둘레', 'mperim', ''], ['sm', 'tMArea', '면적', 'marea', ''], ['sm', 'mScale', '축척', 'scale', '도면 축척 1:N · 선을 고르고 부르면 실제 길이로 맞춤']]],
    ['링크', [['big', 'tLink', '링크', 'link', '네모를 끌고 웹 주소나 쪽 번호']]],
    ['', [['stamp'], ['symbol'], ['big', 'tImg', '이미지', 'tImg', '']]],
    ['모양', 'style'],
    ['고치기', [['sm', 'undo', '실행 취소', 'undo', 'Ctrl+Z'], ['sm', 'redo', '다시 실행', 'redo', 'Ctrl+Y'], ['sm', 'del', '삭제', 'del', 'Delete'],
      ['sm', 'oRot', '회전', 'rr', 'Ctrl+R (Shift: 왼쪽)'], ['sm', 'oCopy', '복사', 'copy', 'Ctrl+C'], ['sm', 'oCut', '잘라내기', 'cut', 'Ctrl+X'], ['sm', 'oPaste', '붙여넣기', 'paste', 'Ctrl+V'], ['sm', 'dup', '복제', 'dup', 'Ctrl+D']]],
    ['', [['big', 'save', '저장', 'save', 'Ctrl+S']]],
  ],
  org: [
    ['도구', [['sm', 'hand', '손', 'hand', ''], ['sm', 'select', '텍스트 선택', 'select', '']]],
    ['페이지', [['menu', 'mIns', '삽입', 'ins', '', [['파일에서 페이지…', 'pInsFile'], ['빈 페이지', 'pInsBlank'], ['이미지에서…', 'pInsImg']]], ['big', 'pDel', '삭제', 'pdel', 'Delete(페이지 칸에서)'], ['big', 'pExt', '페이지 추출', 'ext', '고른 페이지를 새 PDF 로'],
      ['sm', 'pDup', '페이지 복제', 'dup', ''], ['sm', 'pCopy', '복사', 'copy', '페이지 칸에서 Ctrl+C'], ['sm', 'pCut', '잘라내기', 'cut', '페이지 칸에서 Ctrl+X'], ['sm', 'pPaste', '붙여넣기', 'paste', '고른 페이지 뒤에 · 다른 문서에도'], ['sm', 'pUp', '앞으로', 'up', ''], ['sm', 'pDown', '뒤로', 'down', '']]],
    ['페이지 변환', [['menu', 'mPRot', '회전', 'rr', '', [['오른쪽 90°', 'pRotR'], ['왼쪽 90°', 'pRotL'], ['180°', 'pRot180']]], ['big', 'tCrop', '자르기', 'crop', '남길 부분을 네모로 끌기']]],
    ['페이지 표시', [['big', 'pWm', '워터마크', 'wm', ''], ['big', 'pNum', '페이지 번호', 'pnum', ''], ['big', 'pHF', '머리글·바닥글', 'hf', '날짜·파일 이름·쪽 번호(한글 됨)'], ['big', 'pBates', 'Bates 번호', 'bates', '문서 번호 매기기']]],
    ['', [['big', 'pUndo', '되돌리기', 'pundo', '페이지 바꾼 것 되돌리기']]],
  ],
  form: [
    ['도구', [['sm', 'hand', '손', 'hand', ''], ['sm', 'select', '텍스트 선택', 'select', ''], ['sm', 'tSel', '필드 선택', 'sel', '만든 필드 옮기기·크기·지우기']]],
    ['양식 필드', [['big', 'fText', '텍스트', 'fText', '입력칸'], ['big', 'fCheck', '확인란', 'fCheck', ''], ['big', 'fRadio', '라디오', 'fRadio', '같은 이름끼리 하나만'], ['big', 'fCombo', '드롭다운', 'fCombo', ''],
      ['big', 'fList', '목록', 'fList', ''], ['big', 'fBtn', '단추', 'fBtn', ''], ['big', 'fSig', '서명', 'fSig', '전자 서명 칸']]],
    ['', [['big', 'save', '저장', 'save', '저장하면 필드가 생겨 채울 수 있음']]],
  ],
  prot: [
    ['도구', [['sm', 'hand', '손', 'hand', ''], ['sm', 'select', '텍스트 선택', 'select', '']]],
    ['서명', [['big', 'signDraw', '서명 그리기', 'fSig', '손글씨·도장 사진 → 그림으로 넣기'], ['big', 'signMine', '내 서명', 'fSig', '전에 그린 서명 넣기'], ['big', 'signCert', '인증서로 서명', 'signc', '.pfx·.p12 — PDF 표준 전자 서명'], ['big', 'signVerify', '서명 검사', 'signv', '서명 뒤에 바뀌었나']]],
    ['교정', [['big', 'tRedact', '교정 표시', 'redact', '지울 곳을 네모로'], ['big', 'rdFind', '찾아서 교정', 'redfind', '글자를 찾아 모두 표시'], ['big', 'rdApply', '교정 적용', 'apply', '표시한 곳을 검게 영구 삭제']]],
    ['문서', [['big', 'propsEdit', '문서 속성', 'docp', '제목·작성자·주제·키워드'], ['big', 'flatten', '주석 평탄화', 'flat', '주석을 페이지 내용으로 굳힘']]],
  ],
  review: [
    ['도구', [['sm', 'hand', '손', 'hand', ''], ['sm', 'select', '텍스트 선택', 'select', '']]],
    ['주석', [['big', 'rvList', '주석 목록', 'list', '왼쪽 창에 모든 주석'], ['big', 'rvPrev', '이전', 'prevA', ''], ['big', 'rvNext', '다음', 'nextA', ''], ['big', 'rvCsv', '주석 요약', 'csv', '엑셀(CSV)로'], ['big', 'flatten', '평탄화', 'flat', '']]],
    ['비교', [['big', 'compare', '문서 비교', 'compare', '두 문서의 글자 차이']]],
  ],
  bm: [
    ['도구', [['sm', 'hand', '손', 'hand', ''], ['sm', 'select', '텍스트 선택', 'select', '']]],
    ['만들기', [['big', 'bmAdd', '책갈피 추가', 'bmAdd', '지금 쪽에'], ['big', 'bmChild', '하위 추가', 'bmAdd', '고른 책갈피 아래에'], ['big', 'bmAuto', '페이지마다', 'bmAuto', '쪽마다 하나씩(첫 줄 이름)']]],
    ['고치기', [['sm', 'bmRen', '이름 바꾸기', 'bmRen', ''], ['sm', 'bmDel', '지우기', 'bmDel', ''], ['sm', 'bmHere', '지금 쪽으로', 'next', ''], ['sm', 'bmUp', '위로', 'up', ''], ['sm', 'bmDown', '아래로', 'down', ''], ['sm', 'bmIn', '안으로', 'next', ''], ['sm', 'bmOut', '밖으로', 'prev', '']]],
  ],
  conv: [
    ['도구', [['sm', 'hand', '손', 'hand', ''], ['sm', 'select', '텍스트 선택', 'select', '']]],
    ['만들기', [['big', 'newDoc', '공백', 'blank', '빈 A4 문서'], ['big', 'img2pdf', '이미지에서', 'img2pdf', '사진·그림 파일 → PDF'], ['big', 'combine', '파일 결합', 'combine', '여러 PDF 를 하나로']]],
    ['Office 로', [['big', 'toWord', 'Word 로', 'word', '글자로(고칠 수 있게) · 모양 그대로'], ['big', 'toExcel', 'Excel 로', 'excel', '표를 칸으로']]],
    ['내보내기', [['big', 'expImg', '이미지로 내보내기', 'expImg', 'PNG·JPEG (여러 쪽은 ZIP)'], ['big', 'pExt', '페이지 추출', 'ext', ''], ['big', 'split', '문서 분할', 'split', 'N쪽마다 나눠 ZIP'], ['big', 'saveOpt', '최적화 저장', 'opt', '파일 크기 줄이기']]],
  ],
  help: [
    ['도움말', [['big', 'keys', '단축키', 'keys', ''], ['big', 'about', '정보', 'help', ''], ['big', 'updCheck', '업데이트 확인', 'upd', '새 판이 있으면 받아 깔기'], ['big', 'pvCheck', '미리 보기 점검', 'search', '탐색기 큰 아이콘·미리 보기 창이 안 될 때'], ['big', 'settings', '환경 설정', 'gear', '']]],
  ],
  fmt: [
    ['모양', 'style'],
    ['개체', [['sm', 'oRot', '오른쪽 회전', 'rr', 'Ctrl+R'], ['sm', 'oRotL', '왼쪽 회전', 'rl', 'Ctrl+Shift+R'], ['sm', 'dup', '복제', 'dup', 'Ctrl+D'],
      ['sm', 'oCopy', '복사', 'copy', 'Ctrl+C'], ['sm', 'oCut', '잘라내기', 'cut', 'Ctrl+X'], ['sm', 'oPaste', '붙여넣기', 'paste', 'Ctrl+V'], ['sm', 'del', '삭제', 'del', 'Delete']]],
    ['', [['sm', 'undo', '실행 취소', 'undo', 'Ctrl+Z'], ['sm', 'redo', '다시 실행', 'redo', 'Ctrl+Y']]],
  ],
};
let ribTab = 'home';
//  ▾ 펼침 목록 — ⚠ 리본은 옆으로 넘치면 잘라 내므로(overflow) 목록을 화면 기준 자리(fixed)에 띄운다
function openPop(pop, anchor) {
  $$('.rmenu.on,.sympop.on').forEach((p) => p !== pop && p.classList.remove('on'));
  pop.classList.add('on');
  const r = anchor.getBoundingClientRect();
  pop.style.position = 'fixed';
  pop.style.left = '0px'; pop.style.top = '0px';
  const pr = pop.getBoundingClientRect();
  pop.style.left = Math.max(4, Math.min(r.left, innerWidth - pr.width - 4)) + 'px';
  pop.style.top = Math.min(r.bottom + 2, innerHeight - pr.height - 4) + 'px';
}
function ribButton(kind, cmd, label, icon, tip, menu) {
  const b = h('button', { class: kind === 'menu' ? 'sm' : kind, 'data-cmd': menu ? null : cmd, title: label + (tip ? ' — ' + tip : '') });
  b.innerHTML = svg(icon) + (kind === 'ico' ? '' : '<span>' + esc(label) + (menu ? ' ▾' : '') + '</span>');
  if (!menu) return b;
  const pop = h('div', { class: 'rmenu' });
  for (const [t, c] of menu) pop.append(h('button', { text: t, 'data-cmd': c }));
  b.addEventListener('click', (e) => { e.stopPropagation(); const on = pop.classList.contains('on'); $$('.rmenu.on').forEach((p) => p.classList.remove('on')); if (!on) openPop(pop, b); });
  b.dataset.menu = cmd;
  return h('div', { class: 'mwrap' }, b, pop);
}
function zoomGroup() {
  const sel = h('select', { class: 'zsel', title: '배율' });
  for (const o of $('#zoomSel').options) sel.append(h('option', { value: o.value, text: o.textContent, ...(o.hidden ? { hidden: '' } : {}) }));
  sel.onchange = () => { const v = sel.value; if (v !== 'custom') setZoom(v === 'width' || v === 'page' ? v : +v); viewer.focus({ preventScroll: true }); };
  const row1 = h('div', { class: 'zrow' }, ribButton('ico', 'zoomOut', '축소', 'zout', 'Ctrl+-'), sel, ribButton('ico', 'zoomIn', '확대', 'zin', 'Ctrl++'));
  const row2 = h('div', { class: 'zrow' }, ...[['actual', '실제 크기', 'actual'], ['page', '페이지에 맞춤', 'page'], ['width', '너비에 맞춤', 'width'], ['rotL', '보기 왼쪽 회전', 'rl'], ['rotR', '보기 오른쪽 회전', 'rr']].map(([c, t, i]) => ribButton('ico', c, t, i, '')));
  const row3 = h('div', { class: 'zrow' }, ...[['leftPane', '탐색 창', 'left'], ['searchPane', '검색 창', 'search'], ['propsPane', '속성 창', 'props'], ['one', '연속', 'one'], ['two', '두 페이지', 'two']].map(([c, t, i]) => ribButton('ico', c, t, i, '')));
  return h('div', { class: 'zgrp' }, row1, row2, row3);
}
function navGroup() {
  const inp = h('input', { class: 'npg', type: 'text', title: '페이지 번호 — Enter' });
  inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); goPage(parseInt(inp.value, 10) || 1); viewer.focus({ preventScroll: true }); } });
  const row1 = h('div', { class: 'zrow' }, ribButton('ico', 'first', '첫 페이지', 'first', ''), ribButton('ico', 'prev', '이전 페이지', 'prev', ''), inp, ribButton('ico', 'next', '다음 페이지', 'next', ''), ribButton('ico', 'last', '마지막 페이지', 'last', ''));
  return h('div', { class: 'zgrp' }, row1, ribButton('sm', 'back', '이전 보기', 'prev', 'Alt+←'), ribButton('sm', 'fwd', '다음 보기', 'next', 'Alt+→'));
}
function stampButton() {
  const b = h('button', { class: 'big', 'data-cmd': 'tStamp', title: '스탬프 — 누른 자리에 찍기' });
  b.innerHTML = svg('stampI') + '<span>스탬프 ▾</span>';
  const pop = h('div', { class: 'rmenu stamps' });
  for (const s of EDIT.STAMPS) pop.append(h('button', { class: 'stp', text: s === '날짜' ? '날짜 (' + new Date().toLocaleDateString('ko-KR') + ')' : s, onclick: (e) => { e.stopPropagation(); EDIT.style.stamp = s; pop.classList.remove('on'); setTool('stamp'); } }));
  b.querySelector('span').addEventListener('click', (e) => { e.stopPropagation(); if (pop.classList.contains('on')) pop.classList.remove('on'); else openPop(pop, b); });
  return h('div', { class: 'mwrap' }, b, pop);
}
function renderRibbon() {
  const r = $('#ribbon');
  r.innerHTML = '';
  for (const [cap, items] of RIB[ribTab]) {
    const row = h('div', { class: 'row' });
    const grp = h('div', { class: 'grp' }, row, h('div', { class: 'cap', text: cap }));
    r.append(grp);
    if (items === 'style') { row.append(EDIT.styleGroup(h)); continue; }
    if (items === 'zoom') { row.append(zoomGroup()); continue; }
    if (items === 'nav') { row.append(navGroup()); continue; }
    let stack = null;
    for (const it of items) {
      const [kind] = it;
      if (kind === 'symbol') { stack = null; row.append(symButton()); continue; }
      if (kind === 'stamp') { stack = null; row.append(stampButton()); continue; }
      const b = ribButton(...it);
      if (kind === 'sm' || kind === 'ico' || kind === 'menu') {
        if (!stack || stack.children.length >= 3) { stack = h('div', { class: 'stack' + (kind === 'ico' ? ' icos' : '') }); row.append(stack); }
        stack.append(b);
      } else { stack = null; row.append(b); }
    }
  }
  updateUi();
}
//  기호 단추 — 누르면 그 기호로 찍기, ▾ 로 고르기
function symButton() {
  const b = h('button', { class: 'big symb', 'data-cmd': 'tSym', title: '기호 — 누른 자리에 찍기(끌면 크기)' });
  b.innerHTML = '<b class="symg"></b><span>기호 ▾</span>';
  const pop = h('div', { class: 'sympop' });
  for (const s of EDIT.SYMBOLS) pop.append(h('button', { text: s, onclick: (e) => { e.stopPropagation(); EDIT.style.sym = s; pop.classList.remove('on'); syncSymButton(); setTool('sym'); } }));
  b.querySelector('span').addEventListener('click', (e) => { e.stopPropagation(); if (pop.classList.contains('on')) pop.classList.remove('on'); else openPop(pop, b); });
  const wrap = h('div', { class: 'symwrap' }, b, pop);
  setTimeout(syncSymButton, 0);
  return wrap;
}
function syncSymButton() { const g = $('.symg'); if (g) g.textContent = EDIT.style.sym; }
document.addEventListener('click', (e) => {
  if (!e.target.closest('.symwrap')) $$('.sympop.on').forEach((p) => p.classList.remove('on'));
  if (!e.target.closest('.mwrap') || e.target.closest('.rmenu button')) $$('.rmenu.on').forEach((p) => p.classList.remove('on'));
});
function selectTab(name) {
  ribTab = name;
  $$('#tabs .rt').forEach((x) => x.classList.toggle('on', x.dataset.rt === name));
  $('#ribbon').classList.remove('mini');
  renderRibbon();
}
$$('#tabs .rt').forEach((b) => b.onclick = () => {
  if (b.dataset.rt === 'file') { openBackstage(); return; }
  selectTab(b.dataset.rt);
});
//  「형식」(노란 탭) — 주석 도구를 쓰는 동안만 보인다(PDF-XChange 의 그 탭)
function syncFmtTab() {
  const on = EDIT.EDIT_TOOLS.includes(tool) && !!cur;
  $('#fmtTab').style.display = on ? '' : 'none';
  $('#fmtTool').textContent = TOOL_NAMES[tool] || '도구';
  if (!on && ribTab === 'fmt') selectTab('edit');
}
const TOOL_NAMES = { objedit: '개체 편집', tedit: '글자 고치기', fText: '텍스트 필드', fCheck: '확인란', fRadio: '라디오', fCombo: '드롭다운', fList: '목록', fBtn: '단추', fSig: '서명 필드', polygon: '다각형', polyline: '꺾은선', cloud: '구름', callout: '설명선', mdist: '거리', mperim: '둘레', marea: '면적', link: '링크', redact: '교정 표시', edit: '주석 선택', rect: '사각형', ellipse: '원', line: '선', arrow: '화살표', pen: '연필', hilite: '형광펜', white: '가리기', text: '텍스트 상자', type: '타자기', under: '밑줄', sym: '기호', stamp: '스탬프', note: '스티커 메모', snap: '스냅샷', crop: '자르기', erase: '지우개', mhl: '강조 표시', mul: '밑줄', mso: '취소선' };


async function setTool(t) {
  if (t !== tool) EDIT.finishPoly(false, true);   //  그리던 다각형은 마무리
  if (EDIT.EDIT_TOOLS.includes(t)) {
    if (!cur) { toast('먼저 PDF 를 여세요'); return; }
    if (!(await EDIT.ensureLoaded(cur))) t = 'hand';
  }
  tool = t;
  viewer.classList.toggle('hand', t === 'hand');
  const mark = EDIT.TEXT_TOOLS.has(t);
  if (t === 'tedit') { EDIT.screenFont(); toast('고칠 글자를 누르세요 — 고친 뒤 Enter · 저장하면 원래 글자가 바뀝니다', 4500); }
  if (EDIT.FIELD_TOOLS[t]) toast('필드 자리를 네모로 끄세요(누르기만 하면 알맞은 크기)', 3500);
  viewer.classList.toggle('editing', EDIT.EDIT_TOOLS.includes(t) && !mark);
  viewer.classList.toggle('creating', EDIT.EDIT_TOOLS.includes(t) && !mark && t !== 'edit' && t !== 'erase');
  viewer.classList.toggle('erasing', t === 'erase');
  viewer.classList.toggle('marking', mark);
  viewer.classList.toggle('tediting', t === 'tedit');
  viewer.classList.toggle('objediting', t === 'objedit');
  if (t === 'objedit') toast('🖼 고칠 그림을 누르세요 — 끌어서 옮기기 · 모서리로 크기 · Delete 지우기 · Ctrl+C 복사 · Ctrl+Z 되돌리기', 5000);
  else OE.deselect();
  if (mark) toast('글자를 끌어 고르면 ' + TOOL_NAMES[t] + '이(가) 됩니다');
  if (t === 'snap') toast('📷 네모를 끌면 그 부분 · 한 번 누르면 보이는 화면 전체를 그림으로 복사', 4000);
  if (t === 'crop') toast('남길 부분을 네모로 끄세요');
  if (['polygon', 'polyline', 'cloud', 'mperim', 'marea'].includes(t)) toast('누를 때마다 꼭짓점 · 두 번 누르거나 Enter 로 끝 · Esc 그만', 4000);
  if (t === 'callout') toast('가리킬 곳을 누르고 글상자 자리까지 끄세요', 3500);
  if (t === 'redact') toast('지울 곳을 네모로 끄세요 — 다 표시한 뒤 [교정 적용]', 4000);
  if (t !== 'edit' && !EDIT.EDIT_TOOLS.includes(t)) EDIT.select(null);
  for (const d of docs) EDIT.redrawAll(d);
  syncFmtTab();
  updateUi();
}
function setTwo(on) {
  twoPage = on;
  for (const d of docs) { d.el.classList.toggle('two', on); if (d !== cur) d.dirty = true; }
  if (cur) { const pg = cur.cur; applyZoom(cur); goPage(pg, { hist: false }); }
  updateUi();
}
function togglePane(which) {
  if (which === 'left') { $('#left').classList.toggle('off'); }
  else {
    const p = which === 'search' ? $('#pSearch') : $('#pProps');
    const right = $('#right');
    const showing = !right.classList.contains('off') && !p.classList.contains('off');
    if (showing) p.classList.add('off'); else { p.classList.remove('off'); right.classList.remove('off'); }
    if ($('#pSearch').classList.contains('off') && $('#pProps').classList.contains('off')) right.classList.add('off');
    if (which === 'search' && !p.classList.contains('off')) { const q = $('#sq'); const sel = String(getSelection() || '').trim(); if (sel && sel.length < 80) q.value = sel; setTimeout(() => { q.focus(); q.select(); }, 0); }
  }
  if (cur && cur.fit) setZoom(cur.fit); else schedule();
  updateUi();
}

const CMD = {
  open: openDialog, searchOpen: () => { if ($('#right').classList.contains('off') || $('#pSearch').classList.contains('off')) togglePane('search'); else $('#sq').focus(); }, openPanel: () => openBackstage('open'),
  save: () => saveDoc(false), saveAs: () => saveDoc(true), print: printDoc,
  tSel: () => setTool('edit'), tRect: () => setTool('rect'), tEll: () => setTool('ellipse'), tLine: () => setTool('line'), tArrow: () => setTool('arrow'),
  tPen: () => setTool('pen'), tHi: () => setTool('hilite'), tText: () => setTool('text'), tSym: () => setTool('sym'), tWhite: () => setTool('white'),
  tImg: async () => { if (!cur) return toast('먼저 PDF 를 여세요'); if (await EDIT.ensureLoaded(cur)) $('#fImg').click(); },
  undo: () => EDIT.undo(false), redo: () => EDIT.undo(true), del: () => EDIT.delSel(), dup: () => EDIT.dupSel(),
  tType: () => setTool('type'), tNote: () => setTool('note'), tStamp: () => setTool('stamp'), tSnap: () => setTool('snap'), tCrop: () => setTool('crop'), tErase: () => setTool('erase'),
  mhl: () => setTool('mhl'), mul: () => setTool('mul'), mso: () => setTool('mso'),
  oRot: () => EDIT.rotateSel(1), oRotL: () => EDIT.rotateSel(-1),
  oCopy: () => { if (!EDIT.copySel(false)) { const t = String(getSelection() || ''); if (t) { navigator.clipboard && navigator.clipboard.writeText(t); toast('글자를 복사했습니다'); } else toast('복사할 도형(주석 선택)이나 글자를 먼저 고르세요'); } },
  oCut: () => { if (!EDIT.copySel(true)) toast('잘라낼 도형을 먼저 고르세요(주석 선택)'); },
  oPaste: async () => { if (!cur) return toast('먼저 PDF 를 여세요'); const i = cur.cur - 1, [x, y] = visibleCenter(cur, i); await EDIT.pasteAt(cur, { i, x, y }); },
  pRotR: () => rotPages(90), pRotL: () => rotPages(-90), pRot180: () => rotPages(180), pDel: delPages, pExt: extractPages, pDup: dupPages,
  pCopy: () => copyPages(false), pCut: () => copyPages(true), pPaste: pastePages, pUp: () => movePages(-1), pDown: () => movePages(1),
  pInsFile: insertFromFile, pInsBlank: insertBlank, pInsImg: insertImages, pNum: pageNumbers, pWm: watermark, pUndo: pageUndo,
  newDoc: newBlank, img2pdf, expImg: exportImages, settings: () => settings(),
  oEdit: () => setTool('objedit'), tTEdit: () => setTool('tedit'), fText: () => setTool('fText'), fCheck: () => setTool('fCheck'), fRadio: () => setTool('fRadio'), fCombo: () => setTool('fCombo'), fList: () => setTool('fList'), fBtn: () => setTool('fBtn'), fSig: () => setTool('fSig'),
  tPoly: () => setTool('polygon'), tPolyline: () => setTool('polyline'), tCloud: () => setTool('cloud'), tCallout: () => setTool('callout'),
  tMDist: () => setTool('mdist'), tMPerim: () => setTool('mperim'), tMArea: () => setTool('marea'), mScale: () => cur && EDIT.setScale(cur), tLink: () => setTool('link'),
  tRedact: () => setTool('redact'), rdFind: redactFind, rdApply: redactApply, propsEdit: editProps, flatten: flattenAnnots,
  rvList: async () => { $('#left').classList.remove('off'); $('.ltabs button[data-lt=comments]').click(); }, rvPrev: () => reviewStep(-1), rvNext: () => reviewStep(1), rvCsv: commentsCsv, compare: compareDocs,
  bmAdd: () => bmEdit('add'), bmChild: () => bmEdit('addChild'), bmAuto: () => bmEdit('auto'), bmRen: () => bmEdit('rename'), bmDel: () => bmEdit('del'), bmHere: () => bmEdit('here'),
  bmUp: () => bmEdit('up'), bmDown: () => bmEdit('down'), bmIn: () => bmEdit('in'), bmOut: () => bmEdit('out'),
  signDraw: () => signDraw(false), signMine: () => signDraw(true), signCert, signVerify: () => verifySigs(false),
  toWord: () => exportOffice('word'), toExcel: () => exportOffice('excel'),
  pHF: () => headerFooter(false), pBates: () => headerFooter(true), combine: combineFiles, split: splitDoc, saveOpt: saveOptimized, tts: readAloud,
  exportHtml: () => HOST && HOST.exportHtml && HOST.exportHtml(),
  exit: () => { if (HOST && HOST.exit) HOST.exit(); else window.close(); },
  closeAll: async () => { for (const d of [...docs]) await closeDoc(d); },
  close: () => closeDoc(cur),
  props: () => { $('#pProps').classList.add('off'); togglePane('props'); },
  back: () => histMove(true), fwd: () => histMove(false),
  hand: () => setTool('hand'), select: () => setTool('select'),
  actual: () => setZoom(1), width: () => setZoom('width'), page: () => setZoom('page'),
  zoomIn: () => zoomStep(1), zoomOut: () => zoomStep(-1),
  first: () => goPage(1), prev: () => cur && goPage(cur.cur - (twoPage ? 2 : 1), { hist: false }),
  next: () => cur && goPage(cur.cur + (twoPage ? 2 : 1), { hist: false }), last: () => cur && goPage(cur.n),
  rotL: () => rotate(-90), rotR: () => rotate(90),
  find: () => (findOpen() ? closeFind() : openFind()),
  searchPane: () => togglePane('search'), propsPane: () => togglePane('props'), leftPane: () => togglePane('left'),
  closeSearch: () => togglePane('search'), closeProps: () => togglePane('props'),
  one: () => setTwo(false), two: () => setTwo(true),
  full: () => (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen().catch(() => {})),
  ribbonMini: () => $('#ribbon').classList.toggle('mini'),
  keys: () => about(true), about: () => about(false),
  pvCheck: () => previewCheck(),
  updCheck: () => {
    //  설치 없이 연 브라우저판(html 한 장)은 스스로 바꿀 수 없다 → 새 판 html 이나 설치판을 받는 곳을 알려 준다
    if (!(HOST && HOST.updateCheck)) return ask('업데이트', '지금 창은 <b>설치 없이 연 브라우저판</b>(hanil-pdf-reader.html, ' + esc((document.querySelector('meta[name=hanil-pdf]') || {}).content || '') + ')입니다. 브라우저판은 스스로 새 판을 받지 못합니다.<br><br>'
      + '· 새 브라우저판: <a href="' + REL_URL + 'hanil-pdf-reader.html" target="_blank" rel="noopener">hanil-pdf-reader.html 받기</a> — 받은 파일로 바꿔 여세요<br>'
      + '· 설치판(자동 업데이트·탐색기에서 두 번 눌러 열기·미리 보기): <a href="https://github.com/hanil-tech/hanil/tree/claude/magical-pascal-b2ksp0/release" target="_blank" rel="noopener">받는 곳 열기</a>', { cancel: null });
    toast('새 판을 확인하는 중…', 60000); HOST.updateCheck();
  },
};
document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-cmd]');
  if (!b || b.disabled) return;
  if (b.closest('#backstage')) $('#backstage').classList.remove('on');
  const f = CMD[b.dataset.cmd];
  if (f) f();
});

function about(keysOnly) {
  const keys = '<table style="border-collapse:collapse;font-size:12px">' + [
    ['Ctrl+O', '열기'], ['Ctrl+S', '저장'], ['Ctrl+P', '인쇄'], ['Ctrl+W', '문서 닫기'], ['Ctrl+Tab', '다음 문서'],
    ['Ctrl+F', '이 문서에서 찾기 (Enter 다음 · Shift+Enter 이전)'], ['Ctrl+Shift+F', '여러 문서·폴더에서 검색'],
    ['Ctrl + 바퀴 · Ctrl++ / Ctrl+-', '확대 / 축소'], ['Ctrl+0 · 1 · 2', '페이지 맞춤 · 실제 크기 · 너비 맞춤'],
    ['← → · PageUp/Down · Home/End', '페이지 넘기기'], ['Alt+← / Alt+→', '이전 보기 / 다음 보기'],
    ['H · V', '손 도구 · 텍스트 선택'], ['F4', '탐색 창'], ['Ctrl+Shift++ / -', '오른쪽·왼쪽으로 돌리기'],
    ['Ctrl+Shift+S', '다른 이름으로 저장'], ['Ctrl+Z · Ctrl+Y', '고친 것 되돌리기 · 다시'], ['Delete · Ctrl+D', '고른 도형 지우기 · 복제'],
    ['Ctrl+C · Ctrl+V', '도형 복사·붙여 넣기 · 캡처한 그림 붙여 넣기'], ['← ↑ → ↓ (Shift)', '고른 도형 1pt(10pt)씩 옮기기'], ['Enter · 두 번 누르기', '글상자 글 고치기'],
  ].map(([k, v]) => '<tr><td style="padding:2px 12px 2px 0;white-space:nowrap"><kbd>' + k.split(' · ').join('</kbd> · <kbd>') + '</kbd></td><td>' + v + '</td></tr>').join('') + '</table>';
  const ver = (document.querySelector('meta[name=hanil-pdf]') || {}).content || '';
  const head = keysOnly ? '' : '<div style="display:flex;gap:12px;align-items:center"><div class="logo" style="width:42px;height:42px;font-size:14px;border-radius:6px">PDF</div><div><b style="font-size:16px">한일 PDF 리더</b> ' + esc(ver) + '<br>제작사: <b>' + MAKER + '</b></div></div>'
    + '<p style="margin:10px 0 4px">PDF 보기 · 여러 문서·폴더에서 찾기 · 도형·글·기호·이미지 넣어 고치기(표준 주석이라 Acrobat·PDF-XChange 에서도 보이고 고쳐짐).<br>파일은 이 PC 밖으로 나가지 않습니다.</p>'
    + '<small style="color:#888">© ' + MAKER + ' · 엔진: pdf.js (Mozilla, Apache-2.0) · pdf-lib (MIT)</small><hr style="border:0;border-top:1px solid #ddd">';
  ask(keysOnly ? '단축키' : '정보', head + keys, { cancel: null });
}

const TOOL_OF = { tSel: 'edit', tRect: 'rect', tEll: 'ellipse', tLine: 'line', tArrow: 'arrow', tPen: 'pen', tHi: 'hilite', tText: 'text', tSym: 'sym', tWhite: 'white',
  tType: 'type', tNote: 'note', tStamp: 'stamp', tSnap: 'snap', tCrop: 'crop', tErase: 'erase', mhl: 'mhl', mul: 'mul', mso: 'mso',
  oEdit: 'objedit', tTEdit: 'tedit', fText: 'fText', fCheck: 'fCheck', fRadio: 'fRadio', fCombo: 'fCombo', fList: 'fList', fBtn: 'fBtn', fSig: 'fSig',
  tPoly: 'polygon', tPolyline: 'polyline', tCloud: 'cloud', tCallout: 'callout', tMDist: 'mdist', tMPerim: 'mperim', tMArea: 'marea', tLink: 'link', tRedact: 'redact' };
const NEED_DOC = ['save', 'saveAs', 'print', 'close', 'closeAll', 'props', 'actual', 'width', 'page', 'zoomIn', 'zoomOut', 'first', 'prev', 'next', 'last', 'rotL', 'rotR',
  'undo', 'redo', 'del', 'dup', 'oRot', 'oRotL', 'oCopy', 'oCut', 'oPaste', 'tImg', 'pRotR', 'pRotL', 'pRot180', 'pDel', 'pExt', 'pDup', 'pCopy', 'pCut', 'pPaste', 'pUp', 'pDown',
  'pInsFile', 'pInsBlank', 'pInsImg', 'pNum', 'pWm', 'pUndo', 'expImg', 'mScale', 'rdFind', 'rdApply', 'propsEdit', 'flatten', 'rvList', 'rvPrev', 'rvNext', 'rvCsv', 'compare',
  'bmAdd', 'bmChild', 'bmAuto', 'bmRen', 'bmDel', 'bmHere', 'bmUp', 'bmDown', 'bmIn', 'bmOut', 'pHF', 'pBates', 'split', 'saveOpt', 'tts', 'toWord', 'toExcel', 'signDraw', 'signMine', 'signCert', 'signVerify'];
function updateUi() {
  const has = !!cur;
  $$('[data-cmd]').forEach((b) => {
    const c = b.dataset.cmd;

    if (c === 'back') b.disabled = !has || !cur.hist.length;
    if (c === 'fwd') b.disabled = !has || !cur.fwd.length;
    if (c === 'hand' || c === 'select') b.classList.toggle('on', tool === c);
    if (TOOL_OF[c]) b.classList.toggle('on', tool === TOOL_OF[c]);
    if (c === 'tts') b.classList.toggle('on', ttsOn);
    if (NEED_DOC.includes(c) || TOOL_OF[c]) b.disabled = !has;
    if (c === 'one' || c === 'two') b.classList.toggle('on', twoPage === (c === 'two'));
    if (c === 'width' || c === 'page') b.classList.toggle('on', has && cur.fit === c);
    if (c === 'leftPane') b.classList.toggle('on', !$('#left').classList.contains('off'));
    if (c === 'searchPane') b.classList.toggle('on', !$('#right').classList.contains('off') && !$('#pSearch').classList.contains('off'));
    if (c === 'propsPane') b.classList.toggle('on', !$('#right').classList.contains('off') && !$('#pProps').classList.contains('off'));
  });
  $('#pgIn').disabled = !has;
  $$('.zsel').forEach((zs) => { zs.disabled = !has; if (has) { zs.value = $('#zoomSel').value; const c = zs.querySelector('[value=custom]'); if (c) c.textContent = Math.round(cur.zoom * 100) + '%'; } });
  $$('.mwrap > button').forEach((b) => { if (['mClip', 'mVRot', 'mIns', 'mPRot'].includes(b.dataset.menu)) b.disabled = !has; });
  const zs = $('#zoomSel');
  zs.disabled = !has;
  if (has) {
    const z = cur.fit || String(+cur.zoom.toFixed(2));
    const opt = [...zs.options].find((o) => o.value === z);
    if (opt) zs.value = z;
    else { const c = zs.querySelector('[value=custom]'); c.textContent = Math.round(cur.zoom * 100) + '%'; zs.value = 'custom'; }
  }
  updatePageUi();
}
function updatePageUi() {
  const d = cur;
  if (document.activeElement !== $('#pgIn')) $('#pgIn').value = d ? d.cur : '';
  $$('.npg').forEach((x) => { if (document.activeElement !== x) x.value = d ? d.cur + ' / ' + d.n : ''; x.disabled = !d; });
  $('#pgCnt').textContent = '/ ' + (d ? d.n : 0);
  if (d) {
    const [w, hh] = dims(d, d.pages[d.cur - 1]);
    $('#dims').textContent = (w / 72 * 25.4).toFixed(0) + ' × ' + (hh / 72 * 25.4).toFixed(0) + ' mm · ' + Math.round(d.zoom * 100) + '%';
  } else $('#dims').textContent = '';
}
$('#pgIn').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') { e.preventDefault(); goPage(parseInt($('#pgIn').value, 10) || 1); viewer.focus({ preventScroll: true }); }
  if (e.key === 'Escape') { $('#pgIn').blur(); updatePageUi(); }
});
$('#pgIn').addEventListener('blur', updatePageUi);
$('#zoomSel').addEventListener('change', () => {
  const v = $('#zoomSel').value;
  if (v !== 'custom') setZoom(v === 'width' || v === 'page' ? v : +v);
  viewer.focus({ preventScroll: true });
});

// ───────────────────────── 마우스 · 키보드 ─────────────────────────
viewer.addEventListener('scroll', schedule, { passive: true });
viewer.addEventListener('wheel', (e) => {
  if (!e.ctrlKey || !cur) return;
  e.preventDefault();
  const z = cur.zoom * Math.pow(1.0018, -e.deltaY);
  setZoom(Math.min(10, Math.max(0.05, z)), e.clientX, e.clientY);
}, { passive: false });
$('#emptyMsg').addEventListener('dblclick', (e) => { if (!cur && !e.target.closest('button,.rf')) openDialog(); });
//  🏠 시작 화면 — 큰 단추 그림 · 최근 파일
$$('#emptyMsg [data-ic]').forEach((e) => { e.innerHTML = svg(e.dataset.ic); });
async function renderStart() {
  const box = $('#stRecent'); if (!box) return;
  const recent = ((await idb.get('recent')) || []).slice(0, 6);
  if (cur) return;
  box.innerHTML = '';
  if (!recent.length) { box.append(h('div', { class: 'stnone', text: '아직 연 파일이 없습니다 — 「PDF 열기」를 누르세요' })); return; }
  for (const r of recent) {
    const row = h('div', { class: 'rf', title: r.path || r.name }, h('b', { text: '📄' }), h('span', { text: r.name }), h('small', { text: new Date(r.t).toLocaleDateString('ko-KR') }));
    row.onclick = () => openRecent(r);
    box.append(row);
  }
}
let drag = null, dragMoved = false;
viewer.addEventListener('mousedown', (e) => {
  if (tool !== 'hand' || e.button !== 0 || !cur) return;
  if (e.target.closest && e.target.closest('.annotationLayer section, .tedit-in')) return;   //  양식 칸은 손 도구로도 채운다
  const r = viewer.getBoundingClientRect();
  if (e.clientX - r.left >= viewer.clientWidth || e.clientY - r.top >= viewer.clientHeight) return;   //  스크롤 막대는 그대로
  drag = { x: e.clientX, y: e.clientY, l: viewer.scrollLeft, t: viewer.scrollTop };
  dragMoved = false;
  viewer.classList.add('grabbing');
  e.preventDefault();
  viewer.focus({ preventScroll: true });
});
window.addEventListener('mousemove', (e) => {
  if (!drag) return;
  const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
  if (Math.abs(dx) + Math.abs(dy) > 4) dragMoved = true;
  viewer.scrollLeft = drag.l - dx; viewer.scrollTop = drag.t - dy;
});
window.addEventListener('mouseup', () => { if (drag) { drag = null; viewer.classList.remove('grabbing'); setTimeout(() => (dragMoved = false), 0); } });

document.addEventListener('keydown', (e) => {
  if ($('#modal').classList.contains('on')) return;
  if (OE.onKey(e)) return;
  if (!/^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement.tagName) && EDIT.onKey(e)) return;
  if ((e.ctrlKey || e.metaKey) && e.shiftKey && (e.key === 's' || e.key === 'S')) { e.preventDefault(); return CMD.saveAs(); }
  const k = e.key, c = e.ctrlKey || e.metaKey;
  const inInput = /^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement.tagName);
  const run = (f) => { e.preventDefault(); CMD[f](); };
  if (c && !e.shiftKey && (k === 'o' || k === 'O')) return run('open');
  if (c && (k === 's' || k === 'S')) return run('save');
  if (c && (k === 'p' || k === 'P')) return run('print');
  if (c && (k === 'w' || k === 'W')) return run('close');
  if (c && e.shiftKey && (k === 'f' || k === 'F')) { e.preventDefault(); if ($('#right').classList.contains('off') || $('#pSearch').classList.contains('off')) togglePane('search'); else $('#sq').focus(); return; }
  if (c && (k === 'f' || k === 'F')) { e.preventDefault(); return openFind(); }
  if (c && k === 'Tab' && docs.length > 1) { e.preventDefault(); const i = docs.indexOf(cur); activate(docs[(i + (e.shiftKey ? -1 : 1) + docs.length) % docs.length]); return; }
  if (c && e.shiftKey && (k === '+' || k === '=')) return run('rotR');
  if (c && e.shiftKey && (k === '-' || k === '_')) return run('rotL');
  if (c && (k === '+' || k === '=')) return run('zoomIn');
  if (c && k === '-') return run('zoomOut');
  if (c && k === '0') return run('page');
  if (c && k === '1') return run('actual');
  if (c && k === '2') return run('width');
  if (k === 'F4') return run('leftPane');
  if (k === 'F1' && c) return run('ribbonMini');
  if (e.altKey && k === 'ArrowLeft') return run('back');
  if (e.altKey && k === 'ArrowRight') return run('fwd');
  if (k === 'Escape' && EDIT.EDIT_TOOLS.includes(tool) && !inInput) { e.preventDefault(); return setTool(tool === 'edit' ? 'hand' : 'edit'); }
  if (k === 'Escape') { if ($('#backstage').classList.contains('on')) $('#backstage').classList.remove('on'); else if (findOpen() || docs.some((d) => d.find)) closeFind(); return; }
  if (k === 'F3') { e.preventDefault(); if (!findOpen()) openFind(); else findMove(e.shiftKey ? -1 : 1); return; }
  if (inInput || c || e.altKey || !cur) return;
  if (k === 'ArrowRight') return run('next');
  if (k === 'ArrowLeft') return run('prev');
  if (k === 'Home') return run('first');
  if (k === 'End') return run('last');
  if (k === 'h' || k === 'H') return run('hand');
  if (k === 'v' || k === 'V') return run('select');
});

//  끌어다 놓기
let dragDepth = 0;
const isFileDrag = (e) => [...(e.dataTransfer && e.dataTransfer.types || [])].includes('Files');
window.addEventListener('dragenter', (e) => { if (!isFileDrag(e)) return; e.preventDefault(); dragDepth++; $('#emptyMsg').classList.add('drag'); $('#emptyMsg').style.display = ''; });
window.addEventListener('dragover', (e) => { if (isFileDrag(e)) e.preventDefault(); });
window.addEventListener('dragleave', () => { if (--dragDepth <= 0) { dragDepth = 0; $('#emptyMsg').classList.remove('drag'); if (cur) $('#emptyMsg').style.display = 'none'; } });
window.addEventListener('drop', async (e) => {
  if (!isFileDrag(e)) return;
  e.preventDefault(); dragDepth = 0;
  $('#emptyMsg').classList.remove('drag'); if (cur) $('#emptyMsg').style.display = 'none';
  const files = [...e.dataTransfer.files];
  //  크롬: 끌어다 놓은 파일도 「그 파일에 바로 저장」할 수 있게 손잡이(handle)를 받아 둔다
  const hs = [...e.dataTransfer.items].filter((it) => it.kind === 'file').map((it) => (it.getAsFileSystemHandle ? it.getAsFileSystemHandle().catch(() => null) : null));
  const handles = await Promise.all(hs);
  const imgs = files.filter((f) => f.type.startsWith('image/'));
  if (imgs.length && cur) {
    //  그림을 페이지 위에 놓으면 그 자리에 넣기
    const pg = e.target.closest && e.target.closest('.pg');
    let at = null;
    if (pg) { const i = +pg.dataset.i, p = cur.pages[i], r = pg.getBoundingClientRect(), s = scaleOf(cur); at = { i, x: (e.clientX - r.left) / s, y: (e.clientY - r.top) / s }; if (cur.rot) at = null; }
    for (const f of imgs) await EDIT.addImage(cur, f, at);
  }
  let last = null;
  for (let k = 0; k < files.length; k++) if (isPdf(files[k])) last = (await openFile(files[k], { handle: handles[k] && handles[k].kind === 'file' ? handles[k] : null })) || last;
  if (last) activate(last);
  else if (!imgs.length && files.length) toast('PDF 파일이 아닙니다');
});
$('#fOpen').addEventListener('change', (e) => { const f = [...e.target.files]; e.target.value = ''; openFiles(f); });
$('#fImg').addEventListener('change', async (e) => { const f = [...e.target.files]; e.target.value = ''; for (const x of f) if (cur) await EDIT.addImage(cur, x); });
document.addEventListener('paste', (e) => EDIT.onPaste(e));
//  ⚠ 고치고 저장 안 한 채 창을 닫으려 하면 묻는다
window.addEventListener('beforeunload', (e) => { if (docs.some((d) => d.mod)) { e.preventDefault(); e.returnValue = ''; } });

//  열기 — 크롬(https·file·확장)은 파일 손잡이를 받아 「저장」이 그 파일에 바로 쓴다
async function openDialog() {
  if (HOST && HOST.open) return HOST.open();
  if (window.showOpenFilePicker) {
    let hs;
    try { hs = await window.showOpenFilePicker({ multiple: true, types: [{ description: 'PDF 문서', accept: { 'application/pdf': ['.pdf'] } }] }); }
    catch (e) { if (e && e.name === 'AbortError') return; $('#fOpen').click(); return; }
    let last = null;
    for (const hd of hs) last = (await openFile(await hd.getFile(), { handle: hd })) || last;
    if (last) activate(last);
    return;
  }
  $('#fOpen').click();
}
//  주소로 열기 — ?src=<주소>&name=<이름> (크롬 확장이 PDF 주소를 넘김 · 윈도우 프로그램이 파일을 넘김)
async function openUrl0(src, name, path = null) {
  try {
    const r = await fetch(src, { credentials: 'include' });
    if (!r.ok) throw new Error('받지 못함 (' + r.status + ')');
    const b = await r.blob();
    name = name || decodeURIComponent((new URL(src, location.href).pathname.split('/').pop() || 'document.pdf'));
    if (!/\.pdf$/i.test(name)) name += '.pdf';
    const d = await openFile(new File([b], name, { type: 'application/pdf' }), { path: path || src });
    if (d) activate(d);
    return d;
  } catch (e) { ask('열 수 없음', esc(src) + '<br>' + esc(e.message || e), { cancel: null }); }
}
function visibleCenter(d, i) {
  const p = d.pages[i], vr = viewer.getBoundingClientRect(), r = p.div.getBoundingClientRect(), s = scaleOf(d);
  const cx = (Math.max(r.left, vr.left) + Math.min(r.right, vr.right)) / 2 - r.left;
  const cy = (Math.max(r.top, vr.top) + Math.min(r.bottom, vr.bottom)) / 2 - r.top;
  if (d.rot) return [p.w / 2, p.h / 2];
  return [Math.max(0, Math.min(p.w, cx / s)), Math.max(0, Math.min(p.h, cy / s))];
}

// ───────────────────────── 구성: 페이지 바꾸기(저장됨) ─────────────────────────
//  고친 도형까지 넣은 PDF 를 만들어 → pdf-lib 로 페이지를 바꾸고 → 그것을 새 원본으로 다시 연다.
//  되돌리기는 바꾸기 전 바이트를 10번까지 기억한다.
let pageClip = null;                  //  { bytes, idx:[…], name }
const targets = (d) => (d.psel && d.psel.size ? [...d.psel].sort((a, b) => a - b) : [d.cur - 1]);
async function pageOp(d, label, fn) {
  if (!d) return toast('먼저 PDF 를 여세요');
  const info = await d.pdf.getMetadata().then((m) => m.info || {}, () => ({}));
  if (info.EncryptFilterName) return ask('바꿀 수 없음', '암호(보안)가 걸린 PDF 는 페이지를 바꿀 수 없습니다.', { cancel: null });
  //  ⚠ 한 번에 하나씩 — 두 번 눌러 둘이 같은 원본에서 시작하면 하나가 사라진다
  if (d.busy) return toast('앞의 작업이 끝나면 다시 눌러 주세요');
  d.busy = true;
  toast(label + ' 중…', 60000);
  let before, doc, r;
  try {
    before = await EDIT.buildPdf(d);
    doc = await PDFDocument.load(before.slice(0), { updateMetadata: false });
    r = await fn(doc);
    if (r === false) { toast('그만두었습니다'); return; }
    doc.setProducer('한일 PDF 리더 · ' + MAKER);
    collectGarbage(doc);                                       //  지운 페이지가 파일에 남지 않게
    const out = await doc.save({ useObjectStreams: false });
    (d.pundo || (d.pundo = [])).push(before);
    if (d.pundo.length > 10) d.pundo.shift();
    await reloadDoc(d, out, r && r.page);
    toast(label + ' — 끝 (저장해야 파일에 남습니다)');
  } catch (e) { console.error(e); ask(label, '하지 못했습니다.<br><small>' + esc(String(e.message || e)) + '</small>', { cancel: null }); }
  finally { d.busy = false; }
}
async function buildPages(d) {
  const p1 = await d.pdf.getPage(1);
  const v1 = p1.getViewport({ scale: 1 });
  d.pages = [];
  d.el.textContent = '';
  for (let i = 0; i < d.n; i++) {
    const div = h('div', { class: 'pg', 'data-i': i });
    div.append(h('div', { class: 'ldg', text: (i + 1) + '' }));
    d.el.append(div);
    d.pages.push({ w: v1.width, h: v1.height, rot0: p1.rotate, div, key: null });
  }
  sizeRest(d);
}
async function reloadDoc(d, bytes, page = null) {
  const wasEd = d.ed && d.ed.loaded;
  const keep = page || d.cur;
  for (const p of d.pages) unrender(p);
  pumpGen++; queue = [];
  try { d.pdf.destroy(); } catch {}
  d.base = bytes.slice();
  d.ed = null; d.texts = []; d.find = null; d.psel = new Set();
  //  책갈피는 새 문서에서 다시 읽는다(고친 책갈피는 buildPdf 가 이미 넣었다 — 페이지를 지우거나 옮겨도 맞게 따라감)
  d.bm = null; d.bmDirty = false; bmSel = null;
  const task = loadPdf(bytes, d.name);
  d.pdf = await task.promise;
  EDIT.attachDoc(d);
  d.formDirty = false;
  watchForms(d);
  d.n = d.pdf.numPages;
  await buildPages(d);
  d.laid = false; d.mod = true;
  if (wasEd) await EDIT.ensureLoaded(d);
  if (cur === d) { cur = null; activate(d); } else renderTabs();
  goPage(Math.min(d.n, keep), { hist: false });
}
const pdfPage = (doc, i) => doc.getPage(i);
const rotPages = (by) => pageOp(cur, '페이지 회전', (doc) => { for (const i of targets(cur)) { const p = pdfPage(doc, i); p.setRotation(degrees(((p.getRotation().angle + by) % 360 + 360) % 360)); } });
async function delPages() {
  const d = cur; if (!d) return;
  const idx = targets(d);
  if (idx.length >= d.n) return ask('페이지 삭제', '모든 페이지를 지울 수는 없습니다.', { cancel: null });
  if (!(await ask('페이지 삭제', idx.length + '쪽(' + idx.map((i) => i + 1).join(', ') + ')을 지울까요?', { ok: '삭제' }))) return;
  return pageOp(d, '페이지 삭제', (doc) => { for (const i of [...idx].reverse()) doc.removePage(i); return { page: idx[0] + 1 }; });
}
async function copyPages(cut) {
  const d = cur; if (!d) return;
  const idx = targets(d);
  pageClip = { bytes: await EDIT.buildPdf(d), idx, name: d.name };
  if (cut) {
    if (idx.length >= d.n) return toast('모든 페이지를 잘라낼 수는 없습니다 — 복사했습니다');
    await pageOp(d, '페이지 잘라내기', (doc) => { for (const i of [...idx].reverse()) doc.removePage(i); return { page: idx[0] + 1 }; });
  } else toast(idx.length + '쪽 복사 — 붙여 넣을 페이지를 고르고 Ctrl+V (다른 문서에도 됨)');
}
function pastePages() {
  const d = cur; if (!d) return;
  if (!pageClip) return toast('복사한 페이지가 없습니다');
  const at = targets(d).slice(-1)[0] + 1;
  return pageOp(d, '페이지 붙여넣기', async (doc) => {
    const src = await PDFDocument.load(pageClip.bytes.slice(0), { updateMetadata: false });
    const cp = await doc.copyPages(src, pageClip.idx);
    cp.forEach((p, k) => doc.insertPage(at + k, p));
    return { page: at + 1 };
  });
}
function dupPages() {
  const d = cur; if (!d) return;
  const idx = targets(d), at = idx[idx.length - 1] + 1;
  return pageOp(d, '페이지 복제', async (doc) => { const cp = await doc.copyPages(doc, idx); cp.forEach((p, k) => doc.insertPage(at + k, p)); return { page: at + 1 }; });
}
function movePages(dir) {
  const d = cur; if (!d) return;
  const idx = targets(d);
  if ((dir < 0 && idx[0] === 0) || (dir > 0 && idx[idx.length - 1] === d.n - 1)) return toast('더 옮길 수 없습니다');
  return pageOp(d, '페이지 옮기기', (doc) => {
    const pages = idx.map((i) => doc.getPage(i));
    for (const i of [...idx].reverse()) doc.removePage(i);
    const at = idx[0] + dir;
    pages.forEach((p, k) => doc.insertPage(at + k, p));
    d.psel = new Set(idx.map((i) => i + dir));
    return { page: at + 1 };
  }).then(() => { d.psel = new Set(idx.map((i) => i + dir)); markThumb(); });
}
function insertBlank() {
  const d = cur; if (!d) return;
  const at = targets(d).slice(-1)[0] + 1, p = d.pages[at - 1];
  return pageOp(d, '빈 페이지 넣기', (doc) => { doc.insertPage(at, [p.rot0 % 180 ? p.h : p.w, p.rot0 % 180 ? p.w : p.h]); return { page: at + 1 }; });
}
async function pickFiles(accept, multiple = true) {
  return new Promise((res) => {
    const i = h('input', { type: 'file', accept, ...(multiple ? { multiple: '' } : {}) });
    i.style.display = 'none';
    i.onchange = () => { res([...i.files]); i.remove(); };
    document.body.append(i);
    i.click();
  });
}
async function insertFromFile() {
  const d = cur; if (!d) return;
  const fs = (await pickFiles('.pdf,application/pdf')).filter(isPdf);
  if (!fs.length) return;
  const at = targets(d).slice(-1)[0] + 1;
  return pageOp(d, '파일에서 페이지 넣기', async (doc) => {
    let k = 0;
    for (const f of fs) {
      const src = await PDFDocument.load(new Uint8Array(await f.arrayBuffer()), { updateMetadata: false });
      const cp = await doc.copyPages(src, src.getPageIndices());
      for (const p of cp) doc.insertPage(at + k++, p);
    }
    return { page: at + 1 };
  });
}
//  그림 파일 → PDF 페이지(그림 크기대로, 96dpi) — JPEG·PNG 는 그대로, 나머지는 PNG 로
async function embedImageFile(doc, f) {
  let bytes = new Uint8Array(await f.arrayBuffer()), type = f.type;
  if (type !== 'image/jpeg' && type !== 'image/png') {
    const bmp = await createImageBitmap(f);
    const cv = h('canvas', { width: bmp.width, height: bmp.height }); cv.getContext('2d').drawImage(bmp, 0, 0);
    bytes = new Uint8Array(await (await new Promise((r) => cv.toBlob(r, 'image/png'))).arrayBuffer()); type = 'image/png';
  }
  return type === 'image/jpeg' ? doc.embedJpg(bytes) : doc.embedPng(bytes);
}
async function imagesToPages(doc, files, at) {
  let k = 0;
  for (const f of files) {
    const im = await embedImageFile(doc, f);
    let w = im.width * 0.75, hh = im.height * 0.75;
    const sc = Math.min(1, 1190 / Math.max(w, hh));
    w *= sc; hh *= sc;
    const p = at == null ? doc.addPage([w, hh]) : doc.insertPage(at + k++, [w, hh]);
    p.drawImage(im, { x: 0, y: 0, width: w, height: hh });
  }
}
async function insertImages() {
  const d = cur; if (!d) return;
  const fs = (await pickFiles('image/*')).filter((f) => f.type.startsWith('image/'));
  if (!fs.length) return;
  const at = targets(d).slice(-1)[0] + 1;
  return pageOp(d, '이미지 페이지 넣기', async (doc) => { await imagesToPages(doc, fs, at); return { page: at + 1 }; });
}
async function extractPages() {
  const d = cur; if (!d) return;
  const idx = targets(d);
  const src = await PDFDocument.load((await EDIT.buildPdf(d)).slice(0), { updateMetadata: false });
  const out = await PDFDocument.create();
  for (const p of await out.copyPages(src, idx)) out.addPage(p);
  out.setProducer('한일 PDF 리더 · ' + MAKER);
  const name = d.name.replace(/\.pdf$/i, '') + ' (' + (idx.length === 1 ? idx[0] + 1 + '쪽' : idx[0] + 1 + '-' + (idx[idx.length - 1] + 1) + '쪽') + ').pdf';
  await openNew(await out.save(), name);
}
async function openNew(bytes, name) {
  const f = new File([bytes], name, { type: 'application/pdf' });
  const d = await openFile(f, { path: 'new:' + Date.now() + ':' + name });
  if (d) { d.mod = true; d.isNew = true; activate(d); }
  return d;
}
async function newBlank() {
  const doc = await PDFDocument.create();
  doc.addPage([595.28, 841.89]);
  doc.setProducer('한일 PDF 리더 · ' + MAKER);
  await openNew(await doc.save(), '새 문서.pdf');
}
async function img2pdf() {
  const fs = (await pickFiles('image/*')).filter((f) => f.type.startsWith('image/'));
  if (!fs.length) return;
  toast('PDF 만드는 중…', 60000);
  const doc = await PDFDocument.create();
  doc.setProducer('한일 PDF 리더 · ' + MAKER);
  await imagesToPages(doc, fs.sort((a, b) => collator.compare(a.name, b.name)), null);
  await openNew(await doc.save(), (fs.length === 1 ? fs[0].name.replace(/\.[^.]+$/, '') : '이미지 ' + fs.length + '장') + '.pdf');
}
//  자르기(크롭) — 끈 네모만 남긴다(CropBox). 다른 프로그램에서도 잘린 대로 보인다.
async function cropBox(d, i, [x, y, w, hh]) {
  const r = await ask('자르기', '고른 네모만 남기고 바깥을 잘라냅니다.', { ok: '이 페이지만', extra: '모든 페이지', cancel: '취소' });
  if (r === null || r === '__closed') return;
  const vp = (await d.pdf.getPage(i + 1)).getViewport({ scale: 1 });
  const a = vp.convertToPdfPoint(x, y), b = vp.convertToPdfPoint(x + w, y + hh);
  const box = [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.abs(b[0] - a[0]), Math.abs(b[1] - a[1])];
  setTool('hand');
  await pageOp(d, '자르기', (doc) => { for (const k of r === 'extra' ? doc.getPageIndices() : [i]) doc.getPage(k).setCropBox(...box); return { page: i + 1 }; });
}
//  페이지 번호 「n / N」 — 보이는 아래 가운데(돌아간 페이지도 바로 서게)
async function pageNumbers() {
  const d = cur; if (!d) return;
  const fmt = await ask('페이지 번호', '형식을 고르세요. <b>{n}</b> = 쪽, <b>{N}</b> = 모든 쪽', { input: 'text', value: '{n} / {N}', ok: '넣기' });
  if (!fmt) return;
  return pageOp(d, '페이지 번호', async (doc) => {
    const font = await doc.embedFont(StandardFonts.Helvetica);
    const n = doc.getPageCount();
    for (let i = 0; i < n; i++) {
      const p = doc.getPage(i), vp = (await d.pdf.getPage(i + 1)).getViewport({ scale: 1 });
      const t = fmt.replace(/\{n\}/g, i + 1).replace(/\{N\}/g, n).replace(/[^\x20-\x7e]/g, '');
      const size = 10, tw = font.widthOfTextAtSize(t, size);
      const [cx, cy] = vp.convertToPdfPoint(vp.width / 2, vp.height - 22);
      const rot = p.getRotation().angle * Math.PI / 180;
      p.drawText(t, { x: cx - Math.cos(rot) * tw / 2, y: cy - Math.sin(rot) * tw / 2, size, font, color: pdfRgb(0.2, 0.2, 0.2), rotate: degrees(p.getRotation().angle) });
    }
  });
}
//  워터마크 — 글(한글 됨)을 그림으로 만들어 페이지 가운데에 비스듬히, 옅게
async function watermark() {
  const d = cur; if (!d) return;
  const txt = await ask('워터마크', '넣을 글(예: 대외비, 한일특장(주))', { input: 'text', value: '대외비', ok: '넣기' });
  if (!txt) return;
  const cv = h('canvas'); const c = cv.getContext('2d');
  c.font = '700 120px "Malgun Gothic","맑은 고딕",sans-serif';
  const tw = Math.ceil(c.measureText(txt).width) + 20;
  cv.width = tw; cv.height = 160;
  c.font = '700 120px "Malgun Gothic","맑은 고딕",sans-serif'; c.fillStyle = '#c8102e'; c.textBaseline = 'middle';
  c.fillText(txt, 10, 82);
  const png = new Uint8Array(await (await new Promise((r) => cv.toBlob(r, 'image/png'))).arrayBuffer());
  return pageOp(d, '워터마크', async (doc) => {
    const im = await doc.embedPng(png);
    for (let i = 0; i < doc.getPageCount(); i++) {
      const p = doc.getPage(i), vp = (await d.pdf.getPage(i + 1)).getViewport({ scale: 1 });
      const W = Math.min(vp.width, vp.height) * 0.8, H = W * im.height / im.width;
      const [cx, cy] = vp.convertToPdfPoint(vp.width / 2, vp.height / 2);
      const a = (p.getRotation().angle + 35) * Math.PI / 180;
      p.drawImage(im, { x: cx - (Math.cos(a) * W - Math.sin(a) * H) / 2, y: cy - (Math.sin(a) * W + Math.cos(a) * H) / 2, width: W, height: H, rotate: degrees(p.getRotation().angle + 35), opacity: 0.16 });
    }
  });
}
async function pageUndo() {
  const d = cur; if (!d || !d.pundo || !d.pundo.length) return toast('되돌릴 페이지 작업이 없습니다');
  if (d.busy) return toast('앞의 작업이 끝나면 다시 눌러 주세요');
  d.busy = true;
  toast('되돌리는 중…', 60000);
  try { await reloadDoc(d, d.pundo.pop()); } finally { d.busy = false; }
  toast('되돌렸습니다');
}

// ───────────────────────── 스냅샷 · 이미지로 내보내기 ─────────────────────────
async function renderWithEdits(d, i, k) {
  const pg = await d.pdf.getPage(i + 1);
  const vp = pg.getViewport({ scale: k });
  const cv = h('canvas', { width: Math.floor(vp.width), height: Math.floor(vp.height) });
  const ctx = cv.getContext('2d');
  ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, cv.width, cv.height);
  await pg.render({ canvasContext: ctx, viewport: vp, annotationMode: AnnotationMode.ENABLE_STORAGE }).promise;
  EDIT.paintCanvas(ctx, d, i, [k, 0, 0, k, 0, 0]);
  return cv;
}
async function snapshot(d, i, [x, y, w, hh]) {
  const k = (SET.snapDpi || 200) / 72;
  const full = await renderWithEdits(d, i, k);
  const cv = h('canvas', { width: Math.round(w * k), height: Math.round(hh * k) });
  cv.getContext('2d').drawImage(full, -x * k, -y * k);
  const blob = await new Promise((r) => cv.toBlob(r, 'image/png'));
  EDIT.setClipImage(blob);
  try {
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
    toast('📷 클립보드에 복사했습니다 — 한글·엑셀·메신저에 Ctrl+V');
  } catch {
    toast('📷 이 창 안에서는 Ctrl+V 로 붙여 넣을 수 있습니다(클립보드 허용이 안 돼 파일로도 받습니다)');
    download(blob, d.name.replace(/\.pdf$/i, '') + ' 스냅샷.png');
  }
}
//  📷 보이는 화면 전체 — 화면에 보이는 페이지들을 그 모양 그대로(넣은 주석까지) 또렷하게 다시 그려 한 장으로
async function snapshotView(d) {
  if (!d) return;
  const vr = viewer.getBoundingClientRect(), W = viewer.clientWidth, H = viewer.clientHeight;
  const s = scaleOf(d);
  let f = Math.max(1, (SET.snapDpi || 200) / 72 / s);             //  화면보다 또렷하게(설정 해상도)
  const cv = h('canvas', { width: Math.round(W * f), height: Math.round(H * f) });
  const c = cv.getContext('2d');
  c.fillStyle = '#d4d4d4'; c.fillRect(0, 0, cv.width, cv.height);
  toast('📷 화면을 그리는 중…', 30000);
  for (let i = 0; i < d.n; i++) {
    const r = d.pages[i].div.getBoundingClientRect();
    if (r.bottom < vr.top || r.top > vr.top + H || r.right < vr.left || r.left > vr.left + W) continue;
    let k = s * f;
    const p = d.pages[i];
    if (p.w * p.h * k * k > 60e6) k = Math.sqrt(60e6 / (p.w * p.h));   //  아주 크게 확대했을 때 메모리 막기
    let img;
    if (d.rot) img = p.canvas;                                  //  보기 회전 중이면 화면 그림 그대로
    else img = await renderWithEdits(d, i, k);
    if (img) c.drawImage(img, (r.left - vr.left) * f, (r.top - vr.top) * f, r.width * f, r.height * f);
  }
  const blob = await new Promise((res) => cv.toBlob(res, 'image/png'));
  EDIT.setClipImage(blob);
  try {
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
    toast('📷 보이는 화면 전체를 클립보드에 복사했습니다 — 한글·엑셀·메신저에 Ctrl+V');
  } catch {
    toast('📷 클립보드 허용이 안 돼 파일로 받습니다');
    download(blob, d.name.replace(/\.pdf$/i, '') + ' 화면.png');
  }
}
//  ZIP(압축 없이 묶기) — 이미지 여러 장을 한 번에 받게
const CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
const crc32 = (u) => { let c = 0xffffffff; for (let i = 0; i < u.length; i++) c = CRC[(c ^ u[i]) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
function zip(files) {
  const enc = new TextEncoder(), parts = [], cen = [];
  let off = 0;
  for (const { name, data } of files) {
    const nb = enc.encode(name), crc = crc32(data);
    const lh = new DataView(new ArrayBuffer(30));
    lh.setUint32(0, 0x04034b50, true); lh.setUint16(4, 20, true); lh.setUint16(6, 0x0800, true); lh.setUint32(14, crc, true);
    lh.setUint32(18, data.length, true); lh.setUint32(22, data.length, true); lh.setUint16(26, nb.length, true);
    parts.push(new Uint8Array(lh.buffer), nb, data);
    const ch = new DataView(new ArrayBuffer(46));
    ch.setUint32(0, 0x02014b50, true); ch.setUint16(4, 20, true); ch.setUint16(6, 20, true); ch.setUint16(8, 0x0800, true); ch.setUint32(16, crc, true);
    ch.setUint32(20, data.length, true); ch.setUint32(24, data.length, true); ch.setUint16(28, nb.length, true); ch.setUint32(42, off, true);
    cen.push(new Uint8Array(ch.buffer), nb);
    off += 30 + nb.length + data.length;
  }
  const cl = cen.reduce((a, b) => a + b.length, 0);
  const e = new DataView(new ArrayBuffer(22));
  e.setUint32(0, 0x06054b50, true); e.setUint16(8, files.length, true); e.setUint16(10, files.length, true); e.setUint32(12, cl, true); e.setUint32(16, off, true);
  return new Blob([...parts, ...cen, new Uint8Array(e.buffer)], { type: 'application/zip' });
}
async function exportImages() {
  const d = cur; if (!d) return toast('먼저 PDF 를 여세요');
  const sel = d.psel && d.psel.size ? targets(d) : null;
  const html = '<label style="display:block;margin:4px 0"><input type="radio" name="xr" value="cur" checked> 지금 페이지 (' + d.cur + '쪽)</label>'
    + (sel ? '<label style="display:block;margin:4px 0"><input type="radio" name="xr" value="sel"> 고른 페이지 ' + sel.length + '쪽</label>' : '')
    + '<label style="display:block;margin:4px 0"><input type="radio" name="xr" value="all"> 모든 페이지 (' + d.n + '쪽 · ZIP)</label>'
    + '<div style="margin-top:8px">형식 <select id="xf"><option value="png">PNG</option><option value="jpeg">JPEG</option></select> &nbsp; 해상도 <select id="xd"><option>96</option><option selected>150</option><option>200</option><option>300</option></select> dpi</div>';
  const pend = ask('이미지로 내보내기', html, { ok: '내보내기' });
  let opt = null;
  const grab = () => { const r = $('input[name=xr]:checked'); opt = { range: r && r.value, fmt: $('#xf').value, dpi: +$('#xd').value }; };
  $('#mFoot button').addEventListener('click', grab, { capture: true });
  if (!(await pend) || !opt) return;
  const idx = opt.range === 'all' ? [...Array(d.n).keys()] : opt.range === 'sel' ? sel : [d.cur - 1];
  const base = d.name.replace(/\.pdf$/i, ''), ext = opt.fmt === 'png' ? 'png' : 'jpg', out = [];
  for (const i of idx) {
    toast('그리는 중… ' + (out.length + 1) + ' / ' + idx.length, 60000);
    const cv = await renderWithEdits(d, i, opt.dpi / 72);
    const b = await new Promise((r) => cv.toBlob(r, 'image/' + opt.fmt, 0.92));
    out.push({ name: base + '-' + String(i + 1).padStart(String(d.n).length, '0') + '.' + ext, data: new Uint8Array(await b.arrayBuffer()), blob: b });
  }
  if (out.length === 1) download(out[0].blob, out[0].name); else download(zip(out), base + ' 이미지.zip');
  toast('내보냈습니다 — ' + out.length + '장');
}

// ───────────────────────── 페이지 그림 칸: 여러 장 고르기 ─────────────────────────
function thumbClick(d, i, e) {
  d.psel = d.psel || new Set();
  if (e.shiftKey && d.panchor != null) { d.psel = new Set(); const [a, b] = [Math.min(d.panchor, i), Math.max(d.panchor, i)]; for (let k = a; k <= b; k++) d.psel.add(k); }
  else if (e.ctrlKey || e.metaKey) { d.psel.has(i) ? d.psel.delete(i) : d.psel.add(i); d.panchor = i; }
  else { d.psel = new Set([i]); d.panchor = i; goPage(i + 1); }
  $('#thumbs').focus({ preventScroll: true });
  markThumb();
}
//  페이지 칸에 초점이 있으면 Ctrl+C·X·V·Delete 는 페이지에
$('#thumbs').tabIndex = 0;
$('#thumbs').addEventListener('keydown', (e) => {
  const c = e.ctrlKey || e.metaKey;
  if (!cur) return;
  if (c && (e.key === 'c' || e.key === 'C')) { e.preventDefault(); e.stopPropagation(); copyPages(false); }
  else if (c && (e.key === 'x' || e.key === 'X')) { e.preventDefault(); e.stopPropagation(); copyPages(true); }
  else if (c && (e.key === 'a' || e.key === 'A')) { e.preventDefault(); e.stopPropagation(); cur.psel = new Set([...Array(cur.n).keys()]); markThumb(); }
  else if (e.key === 'Delete') { e.preventDefault(); e.stopPropagation(); delPages(); }
});
const pagePaste = (e) => { if (document.activeElement === $('#thumbs') && pageClip) { e.preventDefault(); pastePages(); return true; } return false; };
//  오른쪽 단추 메뉴(페이지 칸)
$('#thumbs').addEventListener('contextmenu', (e) => {
  const t = e.target.closest('.th'); if (!t || !cur) return;
  e.preventDefault();
  const i = +t.dataset.i;
  if (!cur.psel || !cur.psel.has(i)) { cur.psel = new Set([i]); cur.panchor = i; markThumb(); }
  ctxMenu(e.clientX, e.clientY, [['오른쪽으로 회전', 'pRotR'], ['왼쪽으로 회전', 'pRotL'], null, ['복사', 'pCopy'], ['잘라내기', 'pCut'], ['붙여넣기(뒤에)', 'pPaste'], ['복제', 'pDup'], null,
    ['앞으로', 'pUp'], ['뒤로', 'pDown'], ['빈 페이지 넣기', 'pInsBlank'], ['파일에서 넣기…', 'pInsFile'], null, ['페이지 추출', 'pExt'], ['이미지로 내보내기…', 'expImg'], ['삭제', 'pDel']]);
});
function ctxMenu(x, y, items) {
  $$('.ctxm').forEach((m) => m.remove());
  const m = h('div', { class: 'ctxm' });
  for (const it of items) m.append(!it ? h('hr') : typeof it[1] === 'function' ? h('button', { text: it[0], onclick: it[1] }) : h('button', { text: it[0], 'data-cmd': it[1] }));
  document.body.append(m);
  const r = m.getBoundingClientRect();
  m.style.left = Math.min(x, innerWidth - r.width - 4) + 'px';
  m.style.top = Math.min(y, innerHeight - r.height - 4) + 'px';
  setTimeout(() => document.addEventListener('click', () => m.remove(), { once: true }), 0);
}
//  도형 위 오른쪽 단추
viewer.addEventListener('contextmenu', (e) => {
  if (!cur) return;
  const g = EDIT.EDIT_TOOLS.includes(tool) && e.target.closest && e.target.closest('[data-id]');
  if (!g) return pageMenu(e);
  e.preventDefault();
  const o = cur.ed.objs.find((x) => x.id === g.dataset.id);
  if (o) EDIT.select(cur, o);
  ctxMenu(e.clientX, e.clientY, [['오른쪽으로 회전', 'oRot'], ['왼쪽으로 회전', 'oRotL'], null, ['복사', 'oCopy'], ['잘라내기', 'oCut'], ['붙여넣기', 'oPaste'], ['복제', 'dup'], null, ['삭제', 'del']]);
});
//  📋 페이지 빈 곳 오른쪽 단추 — 그 자리에 붙여넣기·글상자·메모 · 고른 글자 복사 · 개체 편집
function pageMenu(e) {
  const pgEl = e.target.closest && e.target.closest('.pg');
  if (!pgEl) return;
  e.preventDefault();
  const d = cur, i = +pgEl.dataset.i, r = pgEl.getBoundingClientRect(), s = scaleOf(d);
  const at = d.rot ? (() => { const [x, y] = visibleCenter(d, i); return { i, x, y }; })() : { i, x: (e.clientX - r.left) / s, y: (e.clientY - r.top) / s };
  const txt = String(getSelection() || '').trim();
  const items = [['여기에 붙여넣기 (Ctrl+V)', () => EDIT.pasteAt(d, at)]];
  if (txt) items.push(['고른 글자 복사 (Ctrl+C)', () => { navigator.clipboard && navigator.clipboard.writeText(txt); toast('글자를 복사했습니다'); }], ['고른 글자 강조 표시', () => EDIT.markFromSelection(d, 'mhl')]);
  items.push(null, ['여기에 글상자', () => EDIT.createAt(d, 'text', at)], ['여기에 스티커 메모', () => EDIT.createAt(d, 'note', at)], ['그림 넣기…', 'tImg'],
    null, ['개체 편집 — 원래 그림 옮기기·지우기', 'oEdit'], ['글자 고치기', 'tTEdit']);
  ctxMenu(e.clientX, e.clientY, items);
}
//  스냅샷 도구로 페이지 밖(회색 바탕)을 눌러도 → 보이는 화면 전체
viewer.addEventListener('click', (e) => { if (cur && tool === 'snap' && !e.target.closest('.ov')) snapshotView(cur); });
//  ✏️ 글자 고치기: 글자 층의 글자를 누르면 그 자리에 고칠 칸
viewer.addEventListener('click', async (e) => {
  if (!cur || tool !== 'tedit') return;
  const span = e.target.closest && e.target.closest('.textLayer span');
  if (!span || span.classList.contains('markedContent')) return;
  const pg = span.closest('.pg'), i = +pg.dataset.i, p = cur.pages[i];
  const k = p.tdivs ? p.tdivs.indexOf(span) : -1;
  if (k < 0) return;
  getSelection().removeAllRanges();
  const t = await getText(cur, i);
  const vp = (await cur.pdf.getPage(i + 1)).getViewport({ scale: 1 });
  const item = t.tc.items.filter((x) => x.str !== undefined)[k];
  if (item && item.str.trim()) EDIT.startTextEdit(cur, i, span, k, item, vp);
});
//  글자 표시 도구: 글자를 끌어 고르고 손을 떼면 그 줄에 칠한다
viewer.addEventListener('mouseup', () => {
  if (cur && EDIT.MARK_TOOLS[tool]) setTimeout(() => EDIT.markFromSelection(cur, tool), 0);
});

// ───────────────────────── 파일 메뉴(뒤 화면) · 최근 파일 · 위치 ─────────────────────────
//  최근 파일·위치는 이 PC 의 이 브라우저(또는 윈도우 프로그램)에만 남는다.
const idb = (() => {
  let dbp = null;
  const open = () => dbp || (dbp = new Promise((res, rej) => { const r = indexedDB.open('hanil-pdf', 1); r.onupgradeneeded = () => { r.result.createObjectStore('kv'); }; r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); }));
  const tx = async (mode, fn) => { const db = await open(); return new Promise((res, rej) => { const t = db.transaction('kv', mode); const st = t.objectStore('kv'); const r = fn(st); t.oncomplete = () => res(r && r.result); t.onerror = () => rej(t.error); }); };
  return { get: (k) => tx('readonly', (s) => s.get(k)).catch(() => null), set: (k, v) => tx('readwrite', (s) => s.put(v, k)).catch(() => null) };
})();
async function addRecent(d) {
  if (!d || d.isNew || String(d.path || '').startsWith('new:')) return;
  const list = (await idb.get('recent')) || [];
  const key = d.path && !String(d.path).startsWith('new:') ? d.path : d.name;
  const rest = list.filter((r) => r.key !== key);
  rest.unshift({ key, name: d.name, path: HOST ? d.path : null, handle: d.handle || null, t: Date.now() });
  await idb.set('recent', rest.slice(0, 20));
}
async function openRecent(r) {
  try {
    if (HOST && r.path && HOST.openPath) return HOST.openPath(r.path);
    if (r.handle) {
      if (r.handle.requestPermission && (await r.handle.requestPermission({ mode: 'read' })) !== 'granted') return;
      const d = await openFile(await r.handle.getFile(), { handle: r.handle });
      if (d) activate(d);
      return;
    }
    toast('이 파일은 다시 골라야 합니다(브라우저가 자리를 기억하지 못함)');
    openDialog();
  } catch (e) { ask('열 수 없음', esc(r.name) + '<br>' + esc(e.message || e) + '<br>파일이 옮겨졌거나 지워졌을 수 있습니다.', { cancel: null }); }
}
async function openBackstage(panel = 'open') {
  $('#backstage').classList.add('on');
  $$('#backstage .menu [data-bs]').forEach((b) => b.classList.toggle('on', b.dataset.bs === panel));
  const P = $('#bsPanel');
  P.innerHTML = '';
  if (panel === 'open') {
    P.append(h('h1', { text: '열기' }));
    const col = h('div', { class: 'bscol' }), list = h('div', { class: 'bslist' });
    const item = (icon, title, sub, onclick, extra) => {
      const b = h('div', { class: 'bsitem', title: sub || title }, h('span', { class: 'bsi', text: icon }), h('div', {}, h('b', { text: title }), sub ? h('small', { text: sub }) : null));
      b.onclick = onclick;
      if (extra) b.append(extra);
      return b;
    };
    const recent = (await idb.get('recent')) || [];
    const places = (await idb.get('places')) || [];
    const sec = (t) => h('div', { class: 'bssec', text: t });
    col.append(sec('최근 파일'));
    if (!recent.length) col.append(h('div', { class: 'bsnone', text: '아직 연 파일이 없습니다' }));
    for (const r of recent.slice(0, 12)) col.append(item('📄', r.name, (r.path || '') + ' · ' + new Date(r.t).toLocaleString('ko-KR'), () => { closeBackstage(); openRecent(r); }));
    //  💻 내 PC — 바탕 화면·문서·다운로드·C:·D:·USB·네트워크(윈도우 프로그램) · 브라우저는 폴더 고르기
    col.append(sec('내 PC'));
    if (HOST && HOST.drives) {
      for (const dv of (await HOST.drives()) || []) col.append(item(dv.icon || '💽', dv.name, dv.path, () => showPlace({ name: dv.name, path: dv.path }, list)));
    } else if (window.showDirectoryPicker) {
      col.append(item('📂', '폴더 열기…', '폴더를 골라 그 안의 PDF 를 봅니다', async () => {
        try { const dh = await window.showDirectoryPicker(); showPlace({ name: dh.name, handle: dh }, list); } catch {}
      }));
    }
    col.append(sec('위치'));
    for (const pl of places) {
      const x = h('button', { class: 'bsx', text: '✕', title: '목록에서 빼기', onclick: async (e) => { e.stopPropagation(); await idb.set('places', places.filter((q) => q !== pl)); openBackstage('open'); } });
      col.append(item('📁', pl.name, pl.path || '', () => showPlace(pl, list), x));
    }
    col.append(item('➕', '위치 추가', '자주 여는 폴더를 고릅니다', addPlace));
    col.append(item('📂', '찾아보기', 'Ctrl+O', () => { closeBackstage(); openDialog(); }));
    list.append(h('div', { class: 'bsnone', text: '← 왼쪽에서 드라이브나 폴더를 고르면 여기에 폴더와 PDF 가 나옵니다' }));
    P.append(h('div', { class: 'bsgrid' }, col, list));
    //  처음에는 마지막에 보던 폴더를(없으면 바탕 화면)
    const last = await idb.get('lastDir');
    if (HOST && HOST.listDir && last) showPlace(last, list);
  } else if (panel === 'export') {
    P.append(h('h1', { text: '내보내기' }));
    const col = h('div', { class: 'bscol' });
    const items = [['🖼', '이미지로 내보내기', 'PNG·JPEG · 여러 쪽은 ZIP', 'expImg'], ['📑', '페이지 추출', '고른 페이지를 새 PDF 로', 'pExt'], ['🗂', '검색 결과 목록', '검색 창의 [목록 저장(엑셀)]', 'searchPane']];
    if (HOST && HOST.exportHtml) items.push(['🌐', '브라우저용 파일', '설치가 안 되는 PC 에서 쓸 한 장(html)', 'exportHtml']);
    for (const [i, t, s, c] of items) {
      const b = h('div', { class: 'bsitem' }, h('span', { class: 'bsi', text: i }), h('div', {}, h('b', { text: t }), h('small', { text: s })));
      b.onclick = () => { closeBackstage(); CMD[c](); };
      col.append(b);
    }
    P.append(col);
  }
}
function closeBackstage() { $('#backstage').classList.remove('on'); }
async function addPlace() {
  try {
    let pl;
    if (HOST && HOST.pickFolder) { const p = await HOST.pickFolder(); if (!p) return; pl = { name: p.split(/[\\/]/).filter(Boolean).pop(), path: p }; }
    else if (window.showDirectoryPicker) { const dh = await window.showDirectoryPicker(); pl = { name: dh.name, handle: dh }; }
    else return ask('위치 추가', '이 브라우저는 폴더를 기억할 수 없습니다(크롬·엣지에서 됩니다).', { cancel: null });
    const places = (await idb.get('places')) || [];
    places.push(pl);
    await idb.set('places', places);
    openBackstage('open');
  } catch (e) { if (e && e.name !== 'AbortError') toast(String(e.message || e)); }
}
async function showPlace(pl, box, parent = null) {
  box.innerHTML = '';
  const head = h('div', { class: 'bssec bshead' }, h('span', { text: '📁 ' + (pl.path || pl.name) }));
  if (pl.path && HOST) head.append(h('button', { class: 'bsadd', text: '★ 위치에 추가', title: '자주 여는 폴더로', onclick: async () => {
    const places = (await idb.get('places')) || [];
    if (!places.some((q) => q.path === pl.path)) { places.push({ name: pl.path.split(/[\\/]/).filter(Boolean).pop() || pl.path, path: pl.path }); await idb.set('places', places); }
    openBackstage('open');
  } }));
  box.append(head);
  //  위 폴더(드라이브 맨 위가 아니면)
  let up = null;
  if (pl.path) { const t = pl.path.replace(/[\\/]+$/, ''); const k = Math.max(t.lastIndexOf('\\'), t.lastIndexOf('/')); if (k > 0) up = { name: '..', path: t.slice(0, k) + (k <= 2 ? '\\' : '') }; }
  else if (parent) up = parent;
  if (up) { const b = h('div', { class: 'bsitem small' }, h('span', { class: 'bsi', text: '⬆' }), h('div', {}, h('b', { text: '위 폴더' }))); b.onclick = () => showPlace(up, box, parent && parent.parent); box.append(b); }
  try {
    let files = [];
    if (pl.path && HOST && HOST.listDir) {
      files = ((await HOST.listDir(pl.path)) || []).map((f) => ({ name: f.name, dir: f.dir, path: f.path, open: () => HOST.openPath(f.path) }));
      idb.set('lastDir', { name: pl.name, path: pl.path });
    } else if (pl.handle) {
      if ((await pl.handle.requestPermission({ mode: 'read' })) !== 'granted') return;
      for await (const [name, hd] of pl.handle.entries()) {
        if (hd.kind === 'directory') files.push({ name, dir: true, handle: hd });
        else if (/\.pdf$/i.test(name)) files.push({ name, open: async () => { const d = await openFile(await hd.getFile(), { handle: hd }); if (d) activate(d); } });
      }
    }
    files.sort((a, b) => (b.dir ? 1 : 0) - (a.dir ? 1 : 0) || collator.compare(a.name, b.name));
    if (!files.length) box.append(h('div', { class: 'bsnone', text: '이 폴더에는 PDF 가 없습니다' }));
    for (const f of files) {
      const b = h('div', { class: 'bsitem small', title: f.path || f.name }, h('span', { class: 'bsi', text: f.dir ? '📁' : '📄' }), h('div', {}, h('b', { text: f.name })));
      b.onclick = () => (f.dir ? showPlace({ name: f.name, handle: f.handle, path: f.path }, box, { ...pl, parent }) : (closeBackstage(), f.open()));
      box.append(b);
    }
  } catch (e) { box.append(h('div', { class: 'bsnone', text: '열 수 없습니다: ' + (e.message || e) })); }
}
$('#backstage').addEventListener('click', (e) => {
  if (e.target.id === 'backstage') return closeBackstage();
  const b = e.target.closest('[data-bs]');
  if (b) openBackstage(b.dataset.bs);
});

// ───────────────────────── 환경 설정 ─────────────────────────
const SET = Object.assign({ splash: true, zoom: 'width', layout: 'one', bg: 'gray', author: MAKER, sc: '#e5262e', lw: 2, fs: 14, ignoreSpace: true, snapDpi: 200, askClose: true }, (() => { try { return JSON.parse(localStorage.getItem('hanil-pdf-set') || '{}'); } catch { return {}; } })());
function applySettings() {
  EDIT.style.sc = SET.sc; EDIT.style.lw = +SET.lw; EDIT.style.fs = +SET.fs; EDIT.style.author = SET.author || MAKER;
  $('#oSpace').checked = !!SET.ignoreSpace;
  document.body.classList.toggle('darkbg', SET.bg === 'dark');
  EDIT.syncControls();
}
function settings() {
  const cats = [
    ['일반', '⚙', () => [row('켤 때 시작 화면(한일특장(주))', chk('splash')), row('닫을 때 저장 확인', chk('askClose')), note('탭으로 여러 문서를 엽니다. 창을 닫을 때 저장 안 한 문서가 있으면 묻습니다.')]],
    ['페이지 표시', '📄', () => [row('처음 확대', sel('zoom', [['width', '너비에 맞춤'], ['page', '페이지에 맞춤'], ['1', '실제 크기(100%)']])), row('페이지 보기', sel('layout', [['one', '연속'], ['two', '두 페이지']])), row('바탕', sel('bg', [['gray', '회색'], ['dark', '어두운 색']]))]],
    ['주석 달기', '📝', () => [row('작성자 이름', txt('author')), row('기본 선 색', col('sc')), row('기본 굵기', sel('lw', [[1, '1 pt'], [2, '2 pt'], [3, '3 pt'], [5, '5 pt']])), row('기본 글자 크기', sel('fs', [[10, '10'], [12, '12'], [14, '14'], [18, '18'], [24, '24']])), note('작성자 이름은 저장한 주석에 들어가 Acrobat·PDF-XChange 의 주석 목록에 보입니다.')]],
    ['검색', '🔎', () => [row('띄어쓰기·줄바꿈 무시(기본)', chk('ignoreSpace')), note('표 안에서 번호가 끊겨 있어도 찾습니다.')]],
    ['스냅샷 도구', '📷', () => [row('해상도', sel('snapDpi', [[96, '96 dpi'], [150, '150 dpi'], [200, '200 dpi'], [300, '300 dpi']]))]],
    ['파일 연결', '🔗', () => (HOST && HOST.associate
      ? [note('<b>① 탐색기에서 PDF 를 두 번 누르면</b> 이 프로그램으로 — 윈도우 설정이 열리면 .pdf 의 앱을 「한일 PDF 리더」로 고르세요.'), h('button', { class: 'setbtn', text: '기본 PDF 프로그램으로', onclick: () => HOST.associate() }),
        note('<b>② 크롬·엣지에서 연 PDF</b>(포털 첨부 등)도 이 프로그램으로 — 브라우저 설정에서 「PDF 다운로드」를 한 번 켜면, 내려받은 PDF 가 이 프로그램으로 열립니다.'), browserRow(),
        note('<b>③ 탐색기 미리 보기</b>(미리 보기 창 Alt+P · 큰 아이콘) — 설치할 때 함께 켜집니다.'), h('button', { class: 'setbtn', text: '탐색기 미리 보기 다시 켜기', onclick: () => HOST.preview && HOST.preview() }), h('button', { class: 'setbtn', text: '미리 보기 점검', onclick: previewCheck }),
        note('설치가 안 되는 PC 에서 쓰려면 브라우저용 파일 한 장을 만들어 가져가세요.'), h('button', { class: 'setbtn', text: '브라우저용 파일 만들기…', onclick: () => HOST.exportHtml() })]
      : [note('지금은 브라우저에서 열려 있습니다. PDF 를 두 번 눌러 열기 · 크롬·엣지의 PDF 를 이 리더로 · 탐색기 미리 보기는 <b>윈도우 프로그램 hanil-pdf.exe</b> 하나를 설치하면 모두 됩니다.')])],
    ['정보·업데이트', 'ℹ', () => [note('<b>한일 PDF 리더</b> ' + esc((document.querySelector('meta[name=hanil-pdf]') || {}).content || '') + '<br>제작사: <b>' + MAKER + '</b><br>엔진: pdf.js (Apache-2.0) · pdf-lib (MIT)'),
      ...(HOST && HOST.updateCheck ? [updateRow(), note('켜 두면 새 판이 나왔을 때 뒤에서 받아 깔아 두고 「다시 시작」을 묻습니다(켤 때와 6시간마다 확인).'),
        h('button', { class: 'setbtn', text: '지금 업데이트 확인', onclick: () => { $('#updMsg').textContent = '확인하는 중… (새 판이 있으면 받는 데 1~2분)'; HOST.updateCheck(); } }), h('div', { id: 'updMsg', class: 'setnote' })] : [])]],
  ];
  const draft = { ...SET };
  function browserRow() {
    //  ⚠ 프로그램이 브라우저 설정(정책)을 바꾸면 백신이 「브라우저 변조」로 본다 → 방법만 안내, 예전 판이 켠 정책은 끄기만
    const row = h('div', {}, h('button', { class: 'setbtn', text: '크롬·엣지 설정 방법 보기', onclick: () => HOST.browserPdf(true) }));
    HOST.browserPdfState().then((on) => { if (on) row.append(h('button', { class: 'setbtn', text: '예전 판이 켠 브라우저 정책 끄기', onclick: () => HOST.browserPdf(false) })); });
    return row;
  }
  function updateRow() {
    const i = h('input', { type: 'checkbox' });
    HOST.updateState().then((st) => { i.checked = !!(st && st.auto); });
    i.onchange = () => HOST.setAutoUpdate(i.checked);
    return h('label', { class: 'setrow' }, h('span', { text: '자동 업데이트' }), i);
  }
  function row(label, el) { return h('label', { class: 'setrow' }, h('span', { text: label }), el); }
  function note(t) { const n = h('div', { class: 'setnote' }); n.innerHTML = t; return n; }
  function chk(k) { const i = h('input', { type: 'checkbox' }); i.checked = !!draft[k]; i.onchange = () => (draft[k] = i.checked); return i; }
  function txt(k) { const i = h('input', { type: 'text', value: draft[k] || '' }); i.oninput = () => (draft[k] = i.value); return i; }
  function col(k) { const i = h('input', { type: 'color', value: draft[k] }); i.oninput = () => (draft[k] = i.value); return i; }
  function sel(k, opts) { const s = h('select'); for (const [v, t] of opts) s.append(h('option', { value: v, text: t })); s.value = String(draft[k]); s.onchange = () => (draft[k] = s.value); return s; }
  const left = h('div', { class: 'setcats' }), right = h('div', { class: 'setbody' });
  const show = (k) => { $$('.setcats button', left).forEach((b, j) => b.classList.toggle('on', j === k)); right.innerHTML = ''; right.append(h('div', { class: 'sethd', text: cats[k][1] + ' ' + cats[k][0] + ' 설정' }), ...cats[k][2]()); };
  cats.forEach(([n, i], k) => left.append(h('button', { text: i + '  ' + n, onclick: () => show(k) })));
  const m = h('div', { class: 'setwin' }, h('div', { class: 'setttl' }, h('span', { text: '환경 설정' }), h('button', { text: '×', onclick: () => m.parentNode.remove() })),
    h('div', { class: 'setmain' }, h('div', { class: 'setleft' }, h('div', { class: 'setcap', text: '범주' }), left), right),
    h('div', { class: 'setfoot' },
      h('button', { text: '확인(O)', onclick: () => { save(); m.parentNode.remove(); } }),
      h('button', { text: '적용(P)', onclick: save }),
      h('button', { text: '취소(C)', onclick: () => m.parentNode.remove() })));
  function save() {
    Object.assign(SET, draft);
    try { localStorage.setItem('hanil-pdf-set', JSON.stringify(SET)); } catch {}
    applySettings();
    toast('설정을 저장했습니다');
  }
  document.body.append(h('div', { class: 'setback' }, m));
  show(0);
}


// ═════════════════════════ 상용 편집기 기능(리뷰·책갈피·보호·머리글/바닥글·결합·분할·비교·읽어 주기…) ═════════════════════════
const NN = (s) => PDFName.of(s);
const TYPE_NAMES = { rect: '사각형', ellipse: '원', line: '선', arrow: '화살표', pen: '연필', hilite: '형광펜', white: '가리기', text: '글상자', sym: '기호', stamp: '스탬프', note: '스티커 메모', image: '이미지',
  callout: '설명선', link: '링크', redact: '교정 표시', tedit: '글자 고침', field: '양식 필드' };
function objName(o) {
  if (o.t === 'mark') return { hl: '강조 표시', ul: '밑줄', so: '취소선' }[o.kind];
  if (o.t === 'poly') return o.meas === 'area' ? '면적' : o.meas === 'perim' ? '둘레' : { polygon: '다각형', polyline: '꺾은선', cloud: '구름' }[o.kind];
  if (o.meas === 'dist') return '거리';
  return TYPE_NAMES[o.t] || o.t;
}
function objText(o) {
  if (o.meas) return EDIT.measLabel(o);
  if (o.t === 'link') return o.url || (o.page != null ? (o.page + 1) + '쪽으로' : '');
  return o.text || o.sym || '';
}
const objsSorted = (d) => [...((d.ed && d.ed.objs) || [])].sort((a, b) => a.p - b.p || EDIT.bbox(a)[1] - EDIT.bbox(b)[1] || EDIT.bbox(a)[0] - EDIT.bbox(b)[0]);
function gotoObj(d, o) {
  const p = d.pages[o.p];
  goPage(o.p + 1, { y: EDIT.bbox(o)[1] * scaleOf(d) });
  setTool('edit').then(() => { EDIT.select(d, o); });
  void p;
}

// ── 주석 목록(왼쪽 창 「주석」) · 이전/다음 · 요약(엑셀) ──
async function buildComments() {
  const box = $('#comments');
  if (!box || box.style.display === 'none') return;
  box.innerHTML = '';
  const d = cur;
  if (!d) { box.append(h('div', { class: 'empty', text: '문서가 없습니다' })); return; }
  if (!(await EDIT.ensureLoaded(d))) return;
  const list = objsSorted(d);
  if (!list.length) { box.append(h('div', { class: 'empty', text: '주석이 없습니다' })); return; }
  let pg = -1;
  for (const o of list) {
    if (o.p !== pg) { pg = o.p; box.append(h('div', { class: 'cmh', text: (pg + 1) + '쪽' })); }
    const row = h('div', { class: 'cmr', title: objText(o) }, h('i', { style: 'background:' + (o.sc || o.fc || '#999') }), h('b', { text: objName(o) }), h('span', { text: objText(o) }));
    row.onclick = () => gotoObj(d, o);
    box.append(row);
  }
}
function reviewStep(dir) {
  const d = cur; if (!d || !d.ed) return toast('주석이 없습니다');
  const list = objsSorted(d);
  if (!list.length) return toast('주석이 없습니다');
  const s = EDIT.selected();
  let k = s ? list.indexOf(s) + dir : (dir > 0 ? 0 : list.length - 1);
  k = (k + list.length) % list.length;
  gotoObj(d, list[k]);
}
async function commentsCsv() {
  const d = cur; if (!d || !(await EDIT.ensureLoaded(d))) return;
  const q = (s) => '"' + String(s == null ? '' : s).replace(/"/g, '""') + '"';
  const rows = [['쪽', '종류', '내용', '색', '작성자'].map(q).join(',')];
  for (const o of objsSorted(d)) rows.push([o.p + 1, objName(o), objText(o), o.sc || o.fc || '', EDIT.style.author || MAKER].map(q).join(','));
  download(new Blob(['﻿' + rows.join('\r\n')], { type: 'text/csv' }), d.name.replace(/\.pdf$/i, '') + ' 주석 요약.csv');
}

// ── 주석 평탄화 — 주석 모양(AP)을 페이지 내용으로 굳힌다(다른 사람이 못 옮기고 못 지움) ──
function flattenDoc(doc) {
  const ctx = doc.context;
  let n = 0;
  const num = (v, def) => { v = v instanceof PDFRef ? ctx.lookup(v) : v; return v instanceof PDFNumber ? v.asNumber() : def; };
  const arr = (v) => { v = v instanceof PDFRef ? ctx.lookup(v) : v; return v instanceof PDFArray ? v.asArray().map((x) => num(x, 0)) : null; };
  for (const page of doc.getPages()) {
    const annots = page.node.Annots();
    if (!annots) continue;
    let wrapped = false;
    for (let k = annots.size() - 1; k >= 0; k--) {
      const ref = annots.get(k);
      const a = ref instanceof PDFRef ? ctx.lookup(ref) : ref;
      if (!(a instanceof PDFDict)) continue;
      const sub = String(a.get(NN('Subtype')) || '').slice(1);
      if (sub === 'Popup') { annots.remove(k); continue; }
      if (['Link', 'Widget', 'Redact'].includes(sub)) continue;
      if (num(a.get(NN('F')), 0) & 2) { annots.remove(k); continue; }
      const ap = a.get(NN('AP')) instanceof PDFRef ? ctx.lookup(a.get(NN('AP'))) : a.get(NN('AP'));
      if (!(ap instanceof PDFDict)) continue;
      let nref = ap.get(NN('N'));
      let st = nref instanceof PDFRef ? ctx.lookup(nref) : nref;
      if (st instanceof PDFDict && !(st instanceof PDFRawStream)) { const as = a.get(NN('AS')); nref = as ? st.get(as) : null; st = nref instanceof PDFRef ? ctx.lookup(nref) : nref; }
      if (!(st instanceof PDFRawStream)) continue;
      if (!(nref instanceof PDFRef)) nref = ctx.register(st);
      const bb = arr(st.dict.get(NN('BBox'))), m = arr(st.dict.get(NN('Matrix'))) || [1, 0, 0, 1, 0, 0], r = arr(a.get(NN('Rect')));
      if (!bb || !r) continue;
      const pts = [[bb[0], bb[1]], [bb[2], bb[1]], [bb[0], bb[3]], [bb[2], bb[3]]].map(([x, y]) => [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]]);
      const tx0 = Math.min(...pts.map((p) => p[0])), ty0 = Math.min(...pts.map((p) => p[1])), tx1 = Math.max(...pts.map((p) => p[0])), ty1 = Math.max(...pts.map((p) => p[1]));
      const rx0 = Math.min(r[0], r[2]), ry0 = Math.min(r[1], r[3]), rx1 = Math.max(r[0], r[2]), ry1 = Math.max(r[1], r[3]);
      const sx = (rx1 - rx0) / Math.max(1e-6, tx1 - tx0), sy = (ry1 - ry0) / Math.max(1e-6, ty1 - ty0);
      page.node.normalize();
      const name = page.node.newXObject('Fl', nref);
      let gs = '';
      const ca = num(a.get(NN('CA')), 1);
      if (ca < 1) gs = page.node.newExtGState('GFl', ctx.register(ctx.obj({ Type: 'ExtGState', CA: ca, ca }))).toString() + ' gs ';
      if (!wrapped) { page.node.Contents().insert(0, ctx.register(ctx.stream('q\n'))); page.node.addContentStream(ctx.register(ctx.stream('\nQ\n'))); wrapped = true; }
      const f = (v) => (Math.round(v * 10000) / 10000).toString();
      page.node.addContentStream(ctx.register(ctx.stream('q ' + gs + [sx, 0, 0, sy, rx0 - tx0 * sx, ry0 - ty0 * sy].map(f).join(' ') + ' cm ' + name.toString() + ' Do Q\n')));
      annots.remove(k);
      n++;
    }
  }
  return n;
}
async function flattenAnnots() {
  const d = cur; if (!d) return;
  if (!(await ask('주석 평탄화', '모든 주석(도형·글·스탬프·이미지·강조…)을 <b>페이지 내용으로 굳힙니다</b>.<br>보이는 모양은 그대로이고, 다른 사람이 옮기거나 지울 수 없게 됩니다.<br><small>링크·양식·교정 표시는 그대로 둡니다. [되돌리기]로 되돌릴 수 있습니다.</small>', { ok: '평탄화' }))) return;
  let n = 0;
  await pageOp(d, '주석 평탄화', (doc) => { n = flattenDoc(doc); });
  toast('주석 ' + n + '개를 페이지에 굳혔습니다 (저장해야 파일에 남습니다)');
}

// ── 교정(영구 삭제) — 표시한 네모 안을 검게 지우고, 그 쪽은 그림으로 바꿔 글자까지 없앤다 ──
async function textRects(d, i, rs, re) {
  const t = await getText(d, i);
  const vp = (await d.pdf.getPage(i + 1)).getViewport({ scale: 1 });
  const byItem = new Map();
  for (let k = rs; k < re; k++) { const it = t.it[k]; if (it < 0) continue; const r = byItem.get(it) || [Infinity, -Infinity]; r[0] = Math.min(r[0], t.off[k]); r[1] = Math.max(r[1], t.off[k] + 1); byItem.set(it, r); }
  const out = [];
  for (const [it, [a, b]] of byItem) {
    const item = t.tc.items[it], len = Math.max(1, item.str.length), [, , , , e, f] = item.transform;
    const hgt = item.height || Math.hypot(item.transform[2], item.transform[3]) || 10;
    const x0 = e + item.width * a / len, x1 = e + item.width * b / len, y0 = f - hgt * 0.22, y1 = f + hgt * 0.95;
    const pts = [[x0, y0], [x1, y1]].map(([x, y]) => vp.convertToViewportPoint(x, y));
    out.push({ x: Math.min(pts[0][0], pts[1][0]) - 0.5, y: Math.min(pts[0][1], pts[1][1]) - 0.5, w: Math.abs(pts[1][0] - pts[0][0]) + 1, h: Math.abs(pts[1][1] - pts[0][1]) + 1 });
  }
  return out;
}
async function redactFind() {
  const d = cur; if (!d || !(await EDIT.ensureLoaded(d))) return;
  const q = await ask('찾아서 교정', '지울 글자를 넣으세요(예: 주민등록번호 앞자리, 전화번호, 이름).<br><small>찾은 곳마다 교정 표시(빨간 네모)를 넣습니다 — 확인 뒤 [교정 적용].</small>', { input: 'text', ok: '찾기' });
  if (!q) return;
  const terms = prepare(q, { ignoreSpace: true });
  let n = 0;
  const before = JSON.stringify(d.ed.objs);
  for (let i = 0; i < d.n; i++) {
    const t = await getText(d, i);
    for (const hit of searchRaw(t.raw, terms, { ignoreSpace: true })) {
      for (const r of await textRects(d, i, hit.rs, hit.re)) { d.ed.objs.push({ id: 'o' + (d.ed.seq++), p: i, t: 'redact', ...r, sc: '#e5262e', fc: '', lw: 1.5, op: 1, fs: 14 }); n++; }
    }
  }
  if (!n) return toast('「' + q + '」을(를) 찾지 못했습니다');
  d.ed.undo.push(before); d.mod = true; renderTabs(); EDIT.redrawAll(d);
  toast('교정 표시 ' + n + '곳 — 확인하고 [교정 적용]을 누르세요', 5000);
}
async function redactApply() {
  const d = cur; if (!d || !(await EDIT.ensureLoaded(d))) return;
  const marks = d.ed.objs.filter((o) => o.t === 'redact');
  if (!marks.length) return toast('교정 표시가 없습니다 — [교정 표시]로 지울 곳을 네모로 고르세요');
  const pages = [...new Set(marks.map((o) => o.p))].sort((a, b) => a - b);
  if (!(await ask('교정 적용', '교정 표시 <b>' + marks.length + '곳</b>(' + pages.map((p) => p + 1).join(', ') + '쪽)을 <b>검게 영구 삭제</b>합니다.<br><br>⚠ 그 쪽은 <b>그림으로 바뀌어</b> 글자 고르기·찾기가 안 되고, 그 쪽의 주석도 그림에 굳습니다.<br>⚠ 저장한 뒤에는 되살릴 수 없습니다(저장 전 [되돌리기]는 됨).', { ok: '영구 삭제' }))) return;
  const k = 200 / 72, imgs = {};
  for (const i of pages) {
    const pg = await d.pdf.getPage(i + 1);
    const vp = pg.getViewport({ scale: k });
    const cv = h('canvas', { width: Math.floor(vp.width), height: Math.floor(vp.height) });
    const c = cv.getContext('2d');
    c.fillStyle = '#fff'; c.fillRect(0, 0, cv.width, cv.height);
    await pg.render({ canvasContext: c, viewport: vp }).promise;
    EDIT.paintCanvas(c, { ed: { ...d.ed, objs: d.ed.objs.filter((o) => o.p === i && o.t !== 'redact') } }, i, [k, 0, 0, k, 0, 0]);
    c.fillStyle = '#000';
    for (const o of marks.filter((m) => m.p === i)) c.fillRect(o.x * k, o.y * k, o.w * k, o.h * k);
    imgs[i] = { bytes: new Uint8Array(await (await new Promise((r) => cv.toBlob(r, 'image/jpeg', 0.92))).arrayBuffer()), w: d.pages[i].w, h: d.pages[i].h };
  }
  d.ed.objs = d.ed.objs.filter((o) => !pages.includes(o.p));
  await pageOp(d, '교정 적용', async (doc) => {
    for (const i of pages) {
      const im = await doc.embedJpg(imgs[i].bytes);
      const np = doc.insertPage(i, [imgs[i].w, imgs[i].h]);
      np.drawImage(im, { x: 0, y: 0, width: imgs[i].w, height: imgs[i].h });
      doc.removePage(i + 1);
    }
    return { page: pages[0] + 1 };
  });
}

// ── 책갈피 고치기 ──
async function loadBookmarks(d) {
  if (d.bm) return d.bm;
  let ol = null;
  try { ol = await d.pdf.getOutline(); } catch {}
  const conv = async (items) => {
    const out = [];
    for (const it of items || []) {
      let page = null;
      try {
        const dest = typeof it.dest === 'string' ? await d.pdf.getDestination(it.dest) : it.dest;
        if (dest && dest[0] != null) page = typeof dest[0] === 'object' ? await d.pdf.getPageIndex(dest[0]) : dest[0];
      } catch {}
      out.push({ title: it.title, page, url: it.url || null, kids: await conv(it.items), open: true });
    }
    return out;
  };
  d.bm = await conv(ol);
  return d.bm;
}
let bmSel = null;               //  { list, k }
function bmFind(list, target, parent = null) {
  for (let k = 0; k < list.length; k++) {
    if (list[k] === target) return { list, k, parent };
    const r = bmFind(list[k].kids, target, list[k]);
    if (r) return r;
  }
  return null;
}
async function bmEdit(op) {
  const d = cur; if (!d) return toast('먼저 PDF 를 여세요');
  const bm = await loadBookmarks(d);
  const at = bmSel && bmFind(bm, bmSel);
  const changed = () => { d.bmDirty = true; d.mod = true; renderTabs(); showOutlinePane(); buildOutline(); };
  if (op === 'add' || op === 'addChild') {
    const title = await ask('책갈피 추가', '지금 페이지(' + d.cur + '쪽)에 책갈피를 답니다. 이름:', { input: 'text', value: firstLine(d) || (d.cur + '쪽'), ok: '추가' });
    if (!title) return;
    const it = { title, page: d.cur - 1, kids: [], open: true };
    if (op === 'addChild' && at) at.list[at.k].kids.push(it);
    else if (at) at.list.splice(at.k + 1, 0, it); else bm.push(it);
    bmSel = it; return changed();
  }
  if (op === 'auto') {
    if (bm.length && !(await ask('페이지마다 책갈피', '있던 책갈피를 지우고 쪽마다 하나씩 만듭니다(이름 = 그 쪽의 첫 줄).', { ok: '만들기' }))) return;
    bm.length = 0;
    for (let i = 0; i < d.n; i++) { const t = await getText(d, i); bm.push({ title: (t.raw.split('\n').map((x) => x.trim()).find(Boolean) || (i + 1) + '쪽').slice(0, 60), page: i, kids: [], open: true }); }
    return changed();
  }
  if (!at) return toast('책갈피 칸에서 책갈피를 먼저 고르세요');
  const it = at.list[at.k];
  if (op === 'rename') { const t = await ask('이름 바꾸기', '새 이름:', { input: 'text', value: it.title, ok: '바꾸기' }); if (!t) return; it.title = t; }
  else if (op === 'del') { at.list.splice(at.k, 1); bmSel = null; }
  else if (op === 'up' && at.k > 0) at.list.splice(at.k - 1, 0, at.list.splice(at.k, 1)[0]);
  else if (op === 'down' && at.k < at.list.length - 1) at.list.splice(at.k + 1, 0, at.list.splice(at.k, 1)[0]);
  else if (op === 'in' && at.k > 0) { at.list.splice(at.k, 1); at.list[at.k - 1].kids.push(it); }
  else if (op === 'out' && at.parent) { const pp = bmFind(bm, at.parent); at.list.splice(at.k, 1); pp.list.splice(pp.k + 1, 0, it); }
  else if (op === 'here') it.page = d.cur - 1;
  else return;
  changed();
}
function firstLine(d) { const t = d.texts[d.cur - 1] && d.texts[d.cur - 1].__v; return t ? (t.raw.split('\n').map((x) => x.trim()).find(Boolean) || '').slice(0, 60) : ''; }
function showOutlinePane() { $('#left').classList.remove('off'); $$('.ltabs button').forEach((x) => x.classList.toggle('on', x.dataset.lt === 'outline')); for (const id of ['thumbs', 'outline', 'comments']) $('#' + id).style.display = id === 'outline' ? '' : 'none'; }
function writeOutline(doc, d) {
  const ctx = doc.context, pages = doc.getPages();
  doc.catalog.delete(NN('Outlines'));
  if (!d.bm || !d.bm.length) return;
  const rootRef = ctx.nextRef();
  const build = (items, parentRef) => {
    const refs = items.map(() => ctx.nextRef());
    let count = 0;
    items.forEach((it, k) => {
      const dict = ctx.obj({ Title: PDFHexString.fromText(it.title || ''), Parent: parentRef });
      if (k > 0) dict.set(NN('Prev'), refs[k - 1]);
      if (k < items.length - 1) dict.set(NN('Next'), refs[k + 1]);
      if (it.url) dict.set(NN('A'), ctx.obj({ S: 'URI', URI: PDFString.of(it.url) }));
      else if (it.page != null && pages[it.page]) dict.set(NN('Dest'), ctx.obj([pages[it.page].ref, 'Fit']));
      if (it.kids && it.kids.length) { const kr = build(it.kids, refs[k]); dict.set(NN('First'), kr[0]); dict.set(NN('Last'), kr[kr.length - 1]); dict.set(NN('Count'), ctx.obj(it.kids.length)); }
      ctx.assign(refs[k], dict);
      count++;
    });
    return refs;
  };
  const top = build(d.bm, rootRef);
  ctx.assign(rootRef, ctx.obj({ Type: 'Outlines', First: top[0], Last: top[top.length - 1], Count: d.bm.length }));
  doc.catalog.set(NN('Outlines'), rootRef);
  doc.catalog.set(NN('PageMode'), NN('UseOutlines'));
}

// ── 문서 속성 고치기 ──
async function editProps() {
  const d = cur; if (!d) return;
  let info = {};
  try { info = (await d.pdf.getMetadata()).info || {}; } catch {}
  const m = d.metaEdit || { title: info.Title || '', author: info.Author || '', subject: info.Subject || '', keywords: info.Keywords || '' };
  const f = (id, label, v) => '<label style="display:flex;gap:8px;align-items:center;margin:6px 0"><span style="width:60px">' + label + '</span><input id="' + id + '" style="flex:1;height:26px;border:1px solid #999;padding:0 6px" value="' + esc(v) + '"></label>';
  const pend = ask('문서 속성', f('mpT', '제목', m.title) + f('mpA', '작성자', m.author) + f('mpS', '주제', m.subject) + f('mpK', '키워드', m.keywords), { ok: '바꾸기' });
  let v = null;
  $('#mFoot button').addEventListener('click', () => { v = { title: $('#mpT').value, author: $('#mpA').value, subject: $('#mpS').value, keywords: $('#mpK').value }; }, { capture: true });
  if (!(await pend) || !v) return;
  d.metaEdit = v; d.mod = true; renderTabs(); showProps();
  toast('문서 속성을 바꿨습니다 — 저장하면 파일에 남습니다');
}

// ── 머리글·바닥글 · Bates 번호 ──
async function headerFooter(bates = false) {
  const d = cur; if (!d) return;
  const last = (() => { try { return JSON.parse(localStorage.getItem('hanil-pdf-hf') || 'null'); } catch { return null; } })() || {};
  const v0 = bates ? { tl: '', tc: '', tr: '', bl: '', bc: '', br: '{bates}', size: 9, margin: 20, color: '#000000', prefix: last.prefix || 'HANIL-', start: 1, digits: 6 }
    : { tl: '', tc: '', tr: '{날짜}', bl: '{파일}', bc: '{n} / {N}', br: '', size: 9, margin: 20, color: '#333333', prefix: last.prefix || 'HANIL-', start: 1, digits: 6, ...(last.hf || {}) };
  const inp = (id, v, w = '100%') => '<input id="hf' + id + '" value="' + esc(v) + '" style="width:' + w + ';height:24px;border:1px solid #999;padding:0 4px">';
  const html = '<div style="font-size:12px;color:#555;margin-bottom:6px">글자 안에 넣을 수 있는 것: <b>{n}</b> 쪽 · <b>{N}</b> 모든 쪽 · <b>{날짜}</b> · <b>{파일}</b> 이름 · <b>{bates}</b> Bates 번호 — 한글 됨</div>'
    + '<table style="width:100%;border-collapse:collapse;font-size:12px"><tr><td></td><td>왼쪽</td><td>가운데</td><td>오른쪽</td></tr>'
    + '<tr><td>머리글</td><td>' + inp('tl', v0.tl) + '</td><td>' + inp('tc', v0.tc) + '</td><td>' + inp('tr', v0.tr) + '</td></tr>'
    + '<tr><td>바닥글</td><td>' + inp('bl', v0.bl) + '</td><td>' + inp('bc', v0.bc) + '</td><td>' + inp('br', v0.br) + '</td></tr></table>'
    + '<div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:8px;font-size:12px;align-items:center">글자 크기 ' + inp('size', v0.size, '44px') + ' pt · 여백 ' + inp('margin', v0.margin, '44px') + ' pt · 색 <input id="hfcolor" type="color" value="' + v0.color + '"></div>'
    + '<div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:6px;font-size:12px;align-items:center">Bates: 앞글자 ' + inp('prefix', v0.prefix, '90px') + ' 시작 ' + inp('start', v0.start, '60px') + ' 자릿수 ' + inp('digits', v0.digits, '40px') + '</div>';
  const pend = ask(bates ? 'Bates 번호' : '머리글·바닥글', html, { ok: '넣기' });
  let v = null;
  $('#mFoot button').addEventListener('click', () => { v = {}; for (const k of ['tl', 'tc', 'tr', 'bl', 'bc', 'br', 'size', 'margin', 'color', 'prefix', 'start', 'digits']) v[k] = $('#hf' + k).value; }, { capture: true });
  if (!(await pend) || !v) return;
  try { localStorage.setItem('hanil-pdf-hf', JSON.stringify({ prefix: v.prefix, hf: bates ? (last.hf || {}) : v })); } catch {}
  const size = +v.size || 9, margin = +v.margin || 20, start = parseInt(v.start, 10) || 1, digits = parseInt(v.digits, 10) || 6;
  const today = new Date().toLocaleDateString('ko-KR');
  await pageOp(d, bates ? 'Bates 번호' : '머리글·바닥글', async (doc) => {
    const cache = new Map(), n = doc.getPageCount();
    const rasterText = async (txt) => {
      if (cache.has(txt)) return cache.get(txt);
      const K = 4, cv = h('canvas'), c = cv.getContext('2d'), font = size * K + 'px "Malgun Gothic","맑은 고딕",sans-serif';
      c.font = font; const w = Math.ceil(c.measureText(txt).width) + 4; cv.width = w; cv.height = Math.ceil(size * K * 1.35);
      c.font = font; c.fillStyle = v.color; c.textBaseline = 'middle'; c.fillText(txt, 2, cv.height / 2);
      const im = await doc.embedPng(new Uint8Array(await (await new Promise((r) => cv.toBlob(r, 'image/png'))).arrayBuffer()));
      const r = { im, w: w / K, h: cv.height / K };
      cache.set(txt, r); return r;
    };
    for (let i = 0; i < n; i++) {
      const p = doc.getPage(i), vp = (await d.pdf.getPage(i + 1)).getViewport({ scale: 1 });
      const rot = p.getRotation().angle;
      for (const pos of ['tl', 'tc', 'tr', 'bl', 'bc', 'br']) {
        const tpl = v[pos]; if (!tpl.trim()) continue;
        const txt = tpl.replace(/\{n\}/g, i + 1).replace(/\{N\}/g, n).replace(/\{날짜\}|\{date\}/g, today).replace(/\{파일\}|\{file\}/g, d.name.replace(/\.pdf$/i, ''))
          .replace(/\{bates\}/g, v.prefix + String(start + i).padStart(digits, '0'));
        const r = await rasterText(txt);
        const vx = pos[1] === 'l' ? margin : pos[1] === 'c' ? (vp.width - r.w) / 2 : vp.width - margin - r.w;
        const vy = pos[0] === 't' ? margin : vp.height - margin - r.h;
        const [x, y] = vp.convertToPdfPoint(vx, vy + r.h);           //  그림의 (보이는) 왼쪽 아래
        p.drawImage(r.im, { x, y, width: r.w, height: r.h, rotate: degrees(rot) });
      }
    }
  });
}

// ── 파일 결합 · 문서 분할 · 최적화 저장 ──
async function combineFiles() {
  const items = docs.map((d) => ({ name: d.name, d, on: true }));
  const draw = () => {
    const box = $('#cbList'); if (!box) return;
    box.innerHTML = '';
    items.forEach((it, k) => {
      const ck = h('input', { type: 'checkbox' }); ck.checked = it.on; ck.onchange = () => (it.on = ck.checked);
      box.append(h('div', { class: 'cbrow' }, ck, h('span', { text: (k + 1) + '. ' + it.name }),
        h('button', { text: '▲', onclick: () => { if (k) { items.splice(k - 1, 0, items.splice(k, 1)[0]); draw(); } } }),
        h('button', { text: '▼', onclick: () => { if (k < items.length - 1) { items.splice(k + 1, 0, items.splice(k, 1)[0]); draw(); } } })));
    });
  };
  const pend = ask('파일 결합', '여러 PDF 를 차례대로 하나로 합칩니다.<div id="cbList" style="margin:8px 0;max-height:300px;overflow:auto;border:1px solid #ddd;padding:4px"></div><button id="cbAdd" class="setbtn">＋ 파일 더하기…</button>', { ok: '합치기' });
  draw();
  $('#cbAdd').onclick = async () => { for (const f of (await pickFiles('.pdf,application/pdf')).filter(isPdf)) items.push({ name: f.name, f, on: true }); draw(); };
  if (!(await pend)) return;
  const use = items.filter((x) => x.on);
  if (use.length < 1) return;
  toast('합치는 중…', 60000);
  const out = await PDFDocument.create();
  for (const it of use) {
    const bytes = it.d ? await EDIT.buildPdf(it.d) : new Uint8Array(await it.f.arrayBuffer());
    const src = await PDFDocument.load(bytes.slice(0), { updateMetadata: false, ignoreEncryption: false });
    for (const p of await out.copyPages(src, src.getPageIndices())) out.addPage(p);
  }
  out.setProducer('한일 PDF 리더 · ' + MAKER);
  await openNew(await out.save(), '결합 ' + use.length + '개.pdf');
}
async function splitDoc() {
  const d = cur; if (!d) return;
  const v = await ask('문서 분할', '몇 쪽마다 나눌까요? (1 = 한 쪽씩)<br><small>나눈 파일들은 ZIP 하나로 받습니다.</small>', { input: 'text', value: '1', ok: '나누기' });
  const n = parseInt(v, 10); if (!(n > 0)) return;
  toast('나누는 중…', 60000);
  const src = await PDFDocument.load((await EDIT.buildPdf(d)).slice(0), { updateMetadata: false });
  const base = d.name.replace(/\.pdf$/i, ''), files = [], total = src.getPageCount();
  for (let a = 0; a < total; a += n) {
    const out = await PDFDocument.create();
    const idx = []; for (let k = a; k < Math.min(total, a + n); k++) idx.push(k);
    for (const p of await out.copyPages(src, idx)) out.addPage(p);
    const w = String(total).length;
    files.push({ name: base + ' ' + String(a + 1).padStart(w, '0') + (n > 1 ? '-' + String(idx[idx.length - 1] + 1).padStart(w, '0') : '') + '.pdf', data: await out.save() });
  }
  download(zip(files), base + ' 분할 ' + files.length + '개.zip');
  toast('나눴습니다 — ' + files.length + '개 (ZIP)');
}
async function saveOptimized() {
  const d = cur; if (!d) return;
  const before = (await EDIT.buildPdf(d)).length;
  await saveDoc(true, async (bytes) => {
    const doc = await PDFDocument.load(bytes.slice(0), { updateMetadata: false });
    const out = await doc.save({ useObjectStreams: true });
    toast('최적화: ' + fmtSize(before) + ' → ' + fmtSize(out.length), 5000);
    return out.length < bytes.length ? out : bytes;
  });
}

// ── 인쇄할 쪽 고르기 ──
function parseRange(s, n) {
  const out = new Set();
  for (const part of String(s).split(/[,\s]+/)) {
    const m = /^(\d+)(?:-(\d+))?$/.exec(part.trim()); if (!m) continue;
    const a = +m[1], b = m[2] ? +m[2] : a;
    for (let k = Math.max(1, Math.min(a, b)); k <= Math.min(n, Math.max(a, b)); k++) out.add(k - 1);
  }
  return [...out].sort((a, b) => a - b);
}

// ── 문서 비교 — 두 문서의 글자를 쪽마다 맞춰 보고 다른 곳을 칠한다 ──
function wordsOf(raw) { const out = []; const re = /\S+/g; let m; while ((m = re.exec(raw))) out.push({ w: m[0], s: m.index, e: m.index + m[0].length }); return out; }
function diffWords(A, B) {
  const n = A.length, m = B.length;
  if (n * m > 6e6) return null;
  const L = new Uint32Array((n + 1) * (m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i * (m + 1) + j] = A[i].w === B[j].w ? L[(i + 1) * (m + 1) + j + 1] + 1 : Math.max(L[(i + 1) * (m + 1) + j], L[i * (m + 1) + j + 1]);
  const del = [], add = [];
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (A[i].w === B[j].w) { i++; j++; } else if (L[(i + 1) * (m + 1) + j] >= L[i * (m + 1) + j + 1]) del.push(i++); else add.push(j++);
  }
  while (i < n) del.push(i++);
  while (j < m) add.push(j++);
  return { del, add };
}
const groupRuns = (idx, words) => { const out = []; for (const k of idx) { const l = out[out.length - 1]; if (l && l.k1 === k - 1) { l.k1 = k; l.re = words[k].e; } else out.push({ k0: k, k1: k, rs: words[k].s, re: words[k].e }); } return out; };
async function compareDocs() {
  const A = cur; if (!A) return toast('먼저 PDF 를 여세요');
  const others = docs.filter((d) => d !== A);
  let B = null;
  if (others.length) {
    const html = '<b>' + esc(A.name) + '</b> 와(과) 비교할 문서:<br><select id="cmpSel" style="width:100%;height:26px;margin-top:6px">' + others.map((d, k) => '<option value="' + k + '">' + esc(d.name) + '</option>').join('') + '<option value="file">다른 파일 고르기…</option></select>';
    const pend = ask('문서 비교', html, { ok: '비교' });
    let pick = null;
    $('#mFoot button').addEventListener('click', () => { pick = $('#cmpSel').value; }, { capture: true });
    if (!(await pend)) return;
    if (pick !== 'file') B = others[+pick];
  }
  if (!B) { const f = (await pickFiles('.pdf,application/pdf', false)).filter(isPdf)[0]; if (!f) return; B = await openFile(f); if (!B) return; }
  activate(A);
  toast('비교하는 중…', 60000);
  const n = Math.max(A.n, B.n), res = [];
  const fa = { sig: 'compare', q: '', terms: ['·'], o: {}, pages: new Array(A.n), cur: null, done: true, total: 0 };
  const fb = { sig: 'compare', q: '', terms: ['·'], o: {}, pages: new Array(B.n), cur: null, done: true, total: 0 };
  for (let i = 0; i < n; i++) {
    const ta = i < A.n ? (await getText(A, i)).raw : null, tb = i < B.n ? (await getText(B, i)).raw : null;
    if (ta == null) { res.push({ p: i, kind: 'B만', text: (i + 1) + '쪽이 「' + B.name + '」에만 있습니다' }); continue; }
    if (tb == null) { res.push({ p: i, kind: 'A만', text: (i + 1) + '쪽이 「' + A.name + '」에만 있습니다' }); continue; }
    const wa = wordsOf(ta), wb = wordsOf(tb), df = diffWords(wa, wb);
    if (!df) { if (ta !== tb) res.push({ p: i, kind: '다름', text: '글이 너무 많아 쪽 전체만 비교 — 다름' }); continue; }
    const ra = groupRuns(df.del, wa), rb = groupRuns(df.add, wb);
    fa.pages[i] = ra.map((r) => ({ rs: r.rs, re: r.re })); fb.pages[i] = rb.map((r) => ({ rs: r.rs, re: r.re }));
    fa.total += ra.length; fb.total += rb.length;
    for (const r of ra) res.push({ p: i, kind: '빠짐', text: ta.slice(r.rs, r.re).replace(/\s+/g, ' ') });
    for (const r of rb) res.push({ p: i, kind: '추가', text: tb.slice(r.rs, r.re).replace(/\s+/g, ' ') });
  }
  A.find = fa; B.find = fb;
  for (const d of [A, B]) for (let i = 0; i < d.n; i++) if (d.pages[i].tdivs) paintHits(d, i);
  //  결과는 검색 창에
  if ($('#right').classList.contains('off') || $('#pSearch').classList.contains('off')) togglePane('search');
  const box = $('#results'); box.innerHTML = '';
  setStat(0, '문서 비교 — 다른 곳 ' + res.length + '개');
  $('#sstat').textContent = '비교: ' + A.name + ' ↔ ' + B.name + '\n다른 곳 ' + res.length + '개 (빠짐 = 왼쪽 문서에만, 추가 = 오른쪽 문서에만)';
  if (!res.length) box.append(h('div', { class: 'empty', text: '두 문서의 글자가 같습니다' }));
  let pg = -1, grp = null;
  for (const r of res) {
    if (r.p !== pg) { pg = r.p; grp = h('div', { class: 'rd' }, h('div', { class: 'rh' }, h('span', { text: (pg + 1) + '쪽' }))); box.append(grp); }
    const it = h('div', { class: 'ri', title: r.text });
    it.innerHTML = '<u style="color:' + (r.kind === '추가' ? '#1a7f37' : '#c8102e') + '">' + r.kind + '</u>' + esc(r.text);
    it.onclick = () => { const d = r.kind === '추가' || r.kind === 'B만' ? B : A; activate(d); goPage(r.p + 1); };
    grp.append(it);
  }
  toast('비교 끝 — 다른 곳 ' + res.length + '개', 4000);
}

// ── Word·Excel 로 내보내기 ──
async function exportOffice(kind) {
  const d = cur; if (!d) return toast('먼저 PDF 를 여세요');
  const sel = d.psel && d.psel.size > 1 ? targets(d) : null;
  const modeRow = kind === 'word' ? '<div style="margin:6px 0 10px"><label style="display:block;margin:3px 0"><input type="radio" name="wm" value="text" checked> <b>글자로</b> — Word 에서 고칠 수 있게(줄·글자 크기를 비슷하게)</label><label style="display:block;margin:3px 0"><input type="radio" name="wm" value="image"> <b>모양 그대로</b> — 쪽마다 그림(보기는 같고 고치지는 못함)</label></div>'
    : '<div style="margin:6px 0 10px;color:#555;font-size:12px">쪽마다 시트 하나 — 글자 조각을 줄·칸으로 맞춰 표로 옮깁니다(숫자는 숫자 칸).</div>';
  const html = modeRow + '<label style="display:block;margin:3px 0"><input type="radio" name="wr" value="all" checked> 모든 쪽 (' + d.n + '쪽)</label><label style="display:block;margin:3px 0"><input type="radio" name="wr" value="cur"> 지금 쪽</label>'
    + (sel ? '<label style="display:block;margin:3px 0"><input type="radio" name="wr" value="sel"> 고른 쪽 ' + sel.length + '개</label>' : '');
  const pend = ask(kind === 'word' ? 'Word 로 내보내기' : 'Excel 로 내보내기', html, { ok: '내보내기' });
  let opt = null;
  $('#mFoot button').addEventListener('click', () => { const m = $('input[name=wm]:checked'), r = $('input[name=wr]:checked'); opt = { mode: m ? m.value : 'text', range: r.value }; }, { capture: true });
  if (!(await pend) || !opt) return;
  const idx = opt.range === 'cur' ? [d.cur - 1] : opt.range === 'sel' ? sel : [...Array(d.n).keys()];
  const base = d.name.replace(/\.pdf$/i, ''), meta = { title: base, maker: MAKER };
  const pages = [];
  for (const i of idx) {
    toast('옮기는 중… ' + (pages.length + 1) + ' / ' + idx.length, 60000);
    const pg = await d.pdf.getPage(i + 1), vp = pg.getViewport({ scale: 1 });
    if (kind === 'word' && opt.mode === 'image') {
      const cv = await renderWithEdits(d, i, 150 / 72);
      pages.push({ w: vp.width, h: vp.height, jpeg: new Uint8Array(await (await new Promise((r) => cv.toBlob(r, 'image/jpeg', 0.9))).arrayBuffer()) });
    } else pages.push({ w: vp.width, h: vp.height, lines: OFFICE.lines((await getText(d, i)).tc, vp), no: i + 1 });
  }
  if (kind === 'word') {
    const empty = opt.mode === 'text' && pages.every((p) => !p.lines.length);
    if (empty && !(await ask('Word 로 내보내기', '이 PDF 에는 글자가 없습니다(스캔한 그림). 「모양 그대로」로 내보낼까요?', { ok: '모양 그대로' }))) return;
    if (empty) return exportOfficeImage(d, idx, base, meta);
    const z = zip(OFFICE.docx(pages, meta));
    download(new Blob([z], { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' }), base + '.docx');
  } else {
    const sheets = pages.map((p) => ({ name: p.no + '쪽', rows: OFFICE.table(p.lines) }));
    const z = zip(OFFICE.xlsx(sheets, meta));
    download(new Blob([z], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }), base + '.xlsx');
  }
  toast(kind === 'word' ? 'Word 파일을 만들었습니다' : 'Excel 파일을 만들었습니다', 4000);
}
async function exportOfficeImage(d, idx, base, meta) {
  const pages = [];
  for (const i of idx) { const vp = (await d.pdf.getPage(i + 1)).getViewport({ scale: 1 }); const cv = await renderWithEdits(d, i, 150 / 72); pages.push({ w: vp.width, h: vp.height, jpeg: new Uint8Array(await (await new Promise((r) => cv.toBlob(r, 'image/jpeg', 0.9))).arrayBuffer()) }); }
  download(new Blob([zip(OFFICE.docx(pages, meta))]), base + '.docx');
}


// ── ✍ 서명: 그리기·내 서명(이미지) · 인증서 서명 · 서명 검사 ──
async function signDraw(useSaved = false) {
  const d = cur; if (!d) return toast('먼저 PDF 를 여세요');
  if (useSaved) { const b = await idb.get('mySign'); if (b) return EDIT.addImage(d, b); toast('저장된 서명이 없습니다 — 먼저 그리세요'); }
  const pend = ask('서명 그리기', '<div style="font-size:12px;color:#555;margin-bottom:6px">마우스(펜)로 서명하세요. 도장은 [사진에서]로 — 흰 바탕은 투명하게 됩니다.</div><canvas id="sgPad" width="520" height="190" style="border:1px solid #999;background:#fff;touch-action:none;cursor:crosshair;max-width:100%"></canvas>'
    + '<div style="display:flex;gap:6px;margin-top:6px"><button id="sgClr" class="setbtn">지우기</button><button id="sgImg" class="setbtn">사진에서…</button><label style="margin-left:auto;font-size:12px">색 <input type="color" id="sgCol" value="#1a2fa0"></label></div>', { ok: '넣기' });
  const cv = $('#sgPad'), c = cv.getContext('2d');
  let drawing = false, any = false, last = null;
  const pos = (e) => { const r = cv.getBoundingClientRect(); return [(e.clientX - r.left) * cv.width / r.width, (e.clientY - r.top) * cv.height / r.height]; };
  cv.onpointerdown = (e) => { drawing = true; last = pos(e); cv.setPointerCapture(e.pointerId); };
  cv.onpointermove = (e) => { if (!drawing) return; const p = pos(e); c.strokeStyle = $('#sgCol').value; c.lineWidth = 3.2; c.lineCap = 'round'; c.beginPath(); c.moveTo(...last); c.lineTo(...p); c.stroke(); last = p; any = true; };
  cv.onpointerup = () => (drawing = false);
  $('#sgClr').onclick = () => { c.clearRect(0, 0, cv.width, cv.height); any = false; };
  $('#sgImg').onclick = async () => {
    const f = (await pickFiles('image/*', false))[0]; if (!f) return;
    const bmp = await createImageBitmap(f), sc = Math.min(cv.width / bmp.width, cv.height / bmp.height);
    c.clearRect(0, 0, cv.width, cv.height);
    c.drawImage(bmp, (cv.width - bmp.width * sc) / 2, (cv.height - bmp.height * sc) / 2, bmp.width * sc, bmp.height * sc);
    //  흰 바탕 → 투명
    const id = c.getImageData(0, 0, cv.width, cv.height);
    for (let k = 0; k < id.data.length; k += 4) { const m = Math.min(id.data[k], id.data[k + 1], id.data[k + 2]); if (m > 225) id.data[k + 3] = 0; else if (m > 180) id.data[k + 3] = Math.round((225 - m) / 45 * 255); }
    c.putImageData(id, 0, 0); any = true;
  };
  if (!(await pend) || !any) return;
  //  서명이 있는 부분만 잘라 낸다
  const id = c.getImageData(0, 0, cv.width, cv.height);
  let x0 = cv.width, y0 = cv.height, x1 = 0, y1 = 0;
  for (let y = 0; y < cv.height; y++) for (let x = 0; x < cv.width; x++) if (id.data[(y * cv.width + x) * 4 + 3] > 20) { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
  if (x1 <= x0) return;
  const out = h('canvas', { width: x1 - x0 + 8, height: y1 - y0 + 8 });
  out.getContext('2d').drawImage(cv, x0 - 4, y0 - 4, out.width, out.height, 0, 0, out.width, out.height);
  const blob = await new Promise((r) => out.toBlob(r, 'image/png'));
  await idb.set('mySign', blob);
  await EDIT.addImage(d, blob);
  toast('서명을 넣었습니다 — 끌어서 자리·크기를 맞추세요 (「내 서명」으로 다시 씀)', 4000);
}
async function signCert() {
  const d = cur; if (!d) return toast('먼저 PDF 를 여세요');
  const last = (() => { try { return JSON.parse(localStorage.getItem('hanil-pdf-sign') || '{}'); } catch { return {}; } })();
  const html = '<div style="font-size:12px;color:#555;margin-bottom:6px">인증서 파일(<b>.pfx · .p12</b>)로 PDF 표준 전자 서명을 합니다. 서명한 뒤 문서가 바뀌면 서명이 깨진 것으로 나옵니다.<br><small>윈도우 인증서는 「인증서 관리 → 내보내기(개인 키 포함, .pfx)」로 파일을 만드세요. 공동인증서(NPKI)는 아직 안 됩니다.</small></div>'
    + '<div style="display:flex;gap:6px;align-items:center;margin:6px 0"><button id="scPick" class="setbtn">인증서 파일…</button><span id="scName" style="font-size:12px;color:#555">고르지 않음</span></div>'
    + '<label style="display:flex;gap:8px;align-items:center;margin:6px 0"><span style="width:70px">암호</span><input id="scPw" type="password" style="flex:1;height:26px;border:1px solid #999;padding:0 6px"></label>'
    + '<label style="display:flex;gap:8px;align-items:center;margin:6px 0"><span style="width:70px">사유</span><input id="scReason" value="' + esc(last.reason || '승인') + '" style="flex:1;height:26px;border:1px solid #999;padding:0 6px"></label>'
    + '<label style="display:flex;gap:8px;align-items:center;margin:6px 0"><span style="width:70px">장소</span><input id="scLoc" value="' + esc(last.loc || MAKER) + '" style="flex:1;height:26px;border:1px solid #999;padding:0 6px"></label>'
    + '<label style="display:block;margin:6px 0"><input type="checkbox" id="scVis" checked> 서명 표시(지금 쪽 오른쪽 아래 · 서명 칸이 있으면 그 칸)</label>';
  const pend = ask('인증서로 서명', html, { ok: '서명하고 저장…' });
  let pfx = null, v = null;
  $('#scPick').onclick = async () => { const f = (await pickFiles('.pfx,.p12,application/x-pkcs12', false))[0]; if (f) { pfx = new Uint8Array(await f.arrayBuffer()); $('#scName').textContent = f.name; $('#scPw').focus(); } };
  $('#mFoot button').addEventListener('click', () => { v = { pw: $('#scPw').value, reason: $('#scReason').value, loc: $('#scLoc').value, vis: $('#scVis').checked }; }, { capture: true });
  if (!(await pend) || !v) return;
  if (!pfx) return toast('인증서 파일을 고르세요');
  let id;
  try { id = SIGN.readPfx(pfx, v.pw); } catch (e) { return ask('인증서', '인증서를 열지 못했습니다(암호가 틀렸거나 지원하지 않는 형식).<br><small>' + esc(e.message || e) + '</small>', { cancel: null }); }
  try { localStorage.setItem('hanil-pdf-sign', JSON.stringify({ reason: v.reason, loc: v.loc })); } catch {}
  toast('서명하는 중…', 60000);
  let rect = null, image = null;
  const pi = d.cur - 1, vp = (await d.pdf.getPage(pi + 1)).getViewport({ scale: 1 });
  if (v.vis) {
    const W = 190, H = 58;
    const a = vp.convertToPdfPoint(vp.width - W - 24, vp.height - H - 24), b = vp.convertToPdfPoint(vp.width - 24, vp.height - 24);
    rect = [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
    //  서명 모양: (내 서명 그림) + 이름·날짜
    const K = 4, cv = h('canvas', { width: W * K, height: H * K }), c = cv.getContext('2d');
    c.scale(K, K);
    c.fillStyle = 'rgba(255,255,255,0.85)'; c.fillRect(0, 0, W, H);
    c.strokeStyle = '#1a2fa0'; c.lineWidth = 1; c.strokeRect(0.5, 0.5, W - 1, H - 1);
    const my = await idb.get('mySign');
    let tx = 6;
    if (my) { const bm = await createImageBitmap(my); const sc = Math.min((W * 0.42) / bm.width, (H - 8) / bm.height); c.drawImage(bm, 4, (H - bm.height * sc) / 2, bm.width * sc, bm.height * sc); tx = W * 0.45; }
    c.fillStyle = '#1a2fa0'; c.font = '700 9px "Malgun Gothic",sans-serif'; c.fillText('전자 서명', tx, 14);
    c.font = '8px "Malgun Gothic",sans-serif'; c.fillStyle = '#222';
    c.fillText(id.cn.slice(0, 24), tx, 27); c.fillText(new Date().toLocaleString('ko-KR'), tx, 39); if (v.reason) c.fillText('사유: ' + v.reason.slice(0, 18), tx, 51);
    image = new Uint8Array(await (await new Promise((r) => cv.toBlob(r, 'image/png'))).arrayBuffer());
  }
  let signed;
  try { signed = await SIGN.signPdf(await EDIT.buildPdf(d), id, { page: pi, rect, image, reason: v.reason, location: v.loc }); }
  catch (e) { console.error(e); return ask('서명하지 못함', esc(e.message || e), { cancel: null }); }
  const okSave = await saveDoc(true, async () => signed);
  if (!okSave) return;
  //  ⚠ 서명한 바이트를 그대로 다시 연다(다시 쓰면 서명이 깨지므로)
  await reloadDoc(d, signed);
  d.mod = false; d.signed = true; d.pundo = [];
  renderTabs();
  const r = await SIGN.verifyPdf(signed);
  toast(r.length && r[r.length - 1].ok ? '✅ 서명했습니다 — ' + id.cn : '서명은 넣었지만 검사에 실패했습니다', 5000);
}
async function verifySigs(quiet = false) {
  const d = cur; if (!d) return;
  const res = await SIGN.verifyPdf(d.base);
  d.sigs = res;
  showProps();
  if (quiet) return res;
  if (!res.length) return ask('서명 검사', '이 문서에는 전자 서명이 없습니다.', { cancel: null });
  ask('서명 검사', res.map((r, k) => (r.ok ? '✅' : '❌') + ' <b>서명 ' + (k + 1) + '</b> — ' + esc(r.cn || '?') + (r.time ? ' · ' + r.time.toLocaleString('ko-KR') : '') + '<br><small>' + (r.ok ? '서명한 뒤 문서가 바뀌지 않았습니다' + (r.covers ? '' : ' (서명 뒤에 덧붙인 내용이 있음)') : esc(r.why)) + '</small>').join('<br><br>')
    + '<br><br><small style="color:#888">인증서를 믿을 수 있는지(발급 기관·폐지 여부)는 검사하지 않습니다 — 필요하면 Acrobat 에서 확인하세요.</small>', { cancel: null });
}

// ── 읽어 주기(말하기) ──
let ttsOn = false;
async function readAloud() {
  const d = cur; if (!d) return;
  if (!('speechSynthesis' in window)) return toast('이 PC 는 읽어 주기를 지원하지 않습니다');
  if (ttsOn) { speechSynthesis.cancel(); ttsOn = false; toast('읽기를 멈췄습니다'); updateUi(); return; }
  ttsOn = true; updateUi();
  const voice = speechSynthesis.getVoices().find((v) => /ko/i.test(v.lang));
  for (let i = d.cur - 1; i < d.n && ttsOn; i++) {
    goPage(i + 1, { hist: false });
    const text = (await getText(d, i)).raw.replace(/\s+/g, ' ').trim();
    for (const part of text.match(/[^.!?。]{1,180}[.!?。]?/g) || []) {
      if (!ttsOn) break;
      await new Promise((res) => { const u = new SpeechSynthesisUtterance(part); u.lang = 'ko-KR'; if (voice) u.voice = voice; u.onend = u.onerror = res; speechSynthesis.speak(u); });
    }
  }
  ttsOn = false; updateUi();
}

OE.initObjEdit({ viewer, tool: () => tool, cur: () => cur, scaleOf, pageOp, pageUndo, toast, renderWithEdits, setClipImage: (b) => EDIT.setClipImage(b) });
EDIT.initEdit({
  cur: () => cur, tool: () => tool, setTool, scaleOf, toast, ask, focus: () => viewer.focus({ preventScroll: true }),
  vp1: async (d, i) => (await d.pdf.getPage(i + 1)).getViewport({ scale: 1 }),
  rerender: (d) => { for (const p of d.pages) p.key = null; schedule(); },
  docHook: async (doc, d) => {
    if (d.metaEdit) { const m = d.metaEdit; doc.setTitle(m.title || ''); doc.setAuthor(m.author || ''); doc.setSubject(m.subject || ''); doc.setKeywords((m.keywords || '').split(/[,;]\s*/).filter(Boolean)); }
    if (d.bmDirty) writeOutline(doc, d);
  },
  onModified: () => { renderTabs(); if ($('#comments') && $('#comments').style.display !== 'none') buildComments(); }, visibleCenter, syncSymButton, snapshot, snapshotView, cropBox, pagePaste,
  docOf: (o) => (cur && cur.ed && cur.ed.objs.includes(o) ? cur : docs.find((d) => d.ed && d.ed.objs.includes(o))),
});

let resizeT = 0;
window.addEventListener('resize', () => {
  clearTimeout(resizeT);
  resizeT = setTimeout(() => { if (cur && cur.fit) setZoom(cur.fit); else schedule(); for (const d of docs) if (d !== cur && d.fit) d.dirty = true; }, 120);
});
applySettings();
if (SET.layout === 'two') twoPage = true;
//  🏭 시작 화면 — 켤 때 잠깐 회사 이름(환경 설정 → 일반에서 끌 수 있음)
{
  const sp = $('#splash');
  const ver = (document.querySelector('meta[name=hanil-pdf]') || {}).content || '';
  $('#splashVer').textContent = ver;
  $('#stMaker').textContent = 'ⓒ ' + MAKER + ' · 한일 PDF 리더 ' + ver + (HOST ? '' : ' (브라우저판)');
  $('#splashIcon').src = window.HANIL_ICON || '';
  if (!window.HANIL_ICON) $('#splashIcon').remove();
  if (SET.splash === false) sp.remove();
  else {
    //  ⚠ 페이지를 읽는 동안 이미 보이고 있으므로 다 뜬 뒤에는 짧게만(0.6초) · 누르거나 키를 치면 바로
    let done = false;
    const close = () => { if (done) return; done = true; sp.classList.add('off'); setTimeout(() => sp.remove(), 250); };
    setTimeout(close, 600);
    for (const ev of ['mousedown', 'keydown', 'dragenter']) document.addEventListener(ev, close, { once: true, capture: true });
  }
}
renderRibbon();
updateUi();
{
  //  ?src=<주소> — 크롬 확장의 규칙은 주소를 인코딩하지 않고 그대로 붙인다(그 주소 안의 & 까지) → ?src= 뒤를 통째로
  const m = /[?&]src=(.*)$/.exec(location.search);
  if (m) {
    let src = m[1], name = null;
    const nm = /&name=([^&]*)$/.exec(src);
    if (nm && /^https?%3A|^file%3A|^%2F/i.test(src)) { name = decodeURIComponent(nm[1]); src = src.slice(0, nm.index); }
    if (/^(https?|file)%3A|^%2F/i.test(src)) src = decodeURIComponent(src);
    openUrl0(src, name);
  }
  if (HOST && HOST.ready) HOST.ready({ openUrl: openUrl0, openFiles, docs, ask, welcome, updated: updateReady, updateMsg: (m) => { $('#updMsg') ? ($('#updMsg').textContent = m) : toast(m, 5000); } });
}
//  처음 설치한 뒤 한 번 — 기본 PDF 프로그램으로 지정할지
function welcome() {
  ask('한일 PDF 리더를 설치했습니다', '이 프로그램 하나가 세 가지를 합니다:<br>① PDF 보기·찾기·고치기 창 (바탕 화면·시작 메뉴 아이콘)<br>② 크롬·엣지에서 연 PDF 도 이 프로그램으로 (환경 설정 → 파일 연결의 안내대로 브라우저에서 한 번 켜면)<br>③ 탐색기 미리 보기 (미리 보기 창 Alt+P · 큰 아이콘)<br><br>'
    + 'PDF 를 <b>두 번 누르면 이 프로그램으로</b> 열리게 할까요?<br><small style="color:#777">윈도우 설정 화면이 열리면 .pdf 의 앱을 「한일 PDF 리더」로 고르세요.</small><br><br><small>제작: ' + MAKER + '</small>',
    { ok: '기본 프로그램으로', cancel: '나중에' }).then((r) => { if (r === true && HOST.associate) HOST.associate(); });
}
//  🔍 탐색기 미리 보기 점검 — 지금 연 PDF(없으면 최근 파일)로 그림을 실제로 만들어 본다
async function previewCheck() {
  if (!(HOST && HOST.previewCheck)) return ask('미리 보기 점검', '윈도우 프로그램(설치판)에서만 됩니다.', { cancel: null });
  const local = (p) => /^[A-Za-z]:[\\/]|^\\\\/.test(p || '');
  let pdf = cur && local(cur.path) ? cur.path : '';
  if (!pdf) pdf = (((await idb.get('recent')) || []).find((r) => local(r.path)) || {}).path || '';
  toast('점검하는 중…', 30000);
  HOST.previewCheck(pdf);
}
//  🔄 새 판을 받아 깔았다(윈도우 프로그램이 알려 줌) — 아래 띠에 「다시 시작」
function updateReady(info) {
  if (!info || !info.version || $('#updBar')) return;
  const go = async () => { if (await window.__hanilCanClose()) HOST.restart(); };
  const bar = h('div', { id: 'updBar' },
    h('span', { text: '🔄 새 판 v' + info.version + ' 을 받아 두었습니다.' + (info.notes ? ' ' + info.notes : '') + ' 다시 시작하면 새 판으로 뜹니다(그냥 두어도 다음에 켤 때 새 판).' }),
    h('button', { text: '지금 다시 시작', onclick: go }), h('button', { class: 'x', text: '나중에', onclick: () => bar.remove() }));
  document.body.append(bar);
}
//  윈도우 프로그램이 창을 닫기 전에 묻는다 — 저장 안 한 문서가 있으면
window.__hanilCanClose = async () => {
  const m = docs.filter((d) => d.mod);
  if (!m.length) return true;
  const r = await ask('끝내기', '저장하지 않은 문서가 있습니다:<br><b>' + m.map((d) => esc(d.name)).join('<br>') + '</b><br><br>저장하지 않고 끝낼까요?', { ok: '저장 안 하고 끝내기', cancel: '취소' });
  return r === true;
};
{
}
renderStart();
window.__pdfReader = { SIGN, docs, openFiles, openUrl: openUrl0, get cur() { return cur; }, get tool() { return tool; }, runSearch, S, EDIT, saveDoc, buildPdf: (d) => EDIT.buildPdf(d) };
