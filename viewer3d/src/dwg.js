//  📐 DWG · DXF 읽기 — LibreDWG(WASM) 로 읽어 SVG 로 바꾼다(글자는 브라우저 글꼴로 — 한글도 그대로)
//   ⚠ 엔진이 커서(약 9.5MB) **DWG 를 열 때만** 불러온다. 3D(STEP) 만 보는 사람은 안 받는다.
//   ⚠ DWG 는 AutoCAD 전용 형식이라 아주 새 판·특수 객체는 일부 안 보일 수 있다(그때 알려 준다).
import { LibreDwg, Dwg_File_Type, createModule } from '@mlightcad/libredwg-web';
//  🐞 2026-12-27 사용자 「도면들을 확인을 못 해」 — 점검해 보니 **DXF 는 어느 판이든 한 장도 안 열렸다**
//   (LibreDWG 의 DXF 읽기가 브라우저판에서 늘 null). DWG 는 잘 열린다.
//   ⭐ DXF 는 글자 파일이라 전용 읽개(dxf)로 읽어 SVG 로 바꾼다 — 글자(TEXT · MTEXT · 치수 글자)는 따로 그린다.
import { Helper as DxfHelper } from 'dxf';
import dxfApply from 'dxf/lib/applyTransforms';
import dxfRGB from 'dxf/lib/getRGBForEntity';

let libP = null;
function lib() {
  if (libP) return libP;
  const opt = {};
  if (window.DWG_WASM_B64) {                 //  PC 단독판 — 엔진을 글자로 품고 있다
    const bin = atob(window.DWG_WASM_B64);
    const u8 = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
    opt.wasmBinary = u8;
    window.DWG_WASM_B64 = null;
  } else {
    const base = (window.HANIL_DWG_BASE || '');
    opt.locateFile = (f) => base + f;        //  포털·앱 — 같은 자리의 libredwg-web.wasm
  }
  libP = createModule(opt).then((m) => LibreDwg.createByWasmInstance(m));
  return libP;
}

//  DXF 글자 — UTF-8 이 아니면 옛 한글(CP949)
function dxfText(u8) {
  try { return new TextDecoder('utf-8', { fatal: true }).decode(u8); } catch (e) { /* */ }
  try { return new TextDecoder('euc-kr').decode(u8); } catch (e) { return new TextDecoder('utf-8').decode(u8); }
}
const escX = (t) => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
//  MTEXT 서식 글자(\P 줄바꿈 · {\fArial;…} · \H · %%c 등)를 걷어 낸다
function mtextPlain(t) {
  return String(t || '')
    .replace(/\\P/gi, '\n').replace(/\\[A-Za-z][^;\\{}]*;/g, '').replace(/\\[~]/g, ' ')
    .replace(/[{}]/g, '').replace(/%%[cC]/g, 'Ø').replace(/%%[dD]/g, '°').replace(/%%[pP]/g, '±').replace(/%%%/g, '%');
}
function dxfToSvg(u8) {
  const h = new DxfHelper(dxfText(u8));
  //  치수(DIMENSION)는 그림이 블록(*D…)에 들어 있다 — 읽개가 건너뛰므로 블록 넣기(INSERT)로 바꿔 함께 그린다
  try {
    const P = h.parsed;
    P.entities = (P.entities || []).map((e) => (e.type === 'DIMENSION' && e.block)
      ? { type: 'INSERT', block: e.block, layer: e.layer, colorNumber: e.colorNumber, x: 0, y: 0, z: 0 } : e);
  } catch (e) { /* */ }
  let svg = h.toSVG();
  //  색 7(흰/검정)은 어두운 바탕에서 흰색으로 — 흰 바탕으로 바꾸면 화면이 검정으로 바꿔 준다(WHITE_CSS)
  svg = svg.replace(/rgb\((\d+),\s*(\d+),\s*(\d+)\)/g, (m, r, g, b) => ((r === '0' && g === '0' && b === '0') ? 'rgb(255,255,255)' : 'rgb(' + r + ',' + g + ',' + b + ')'));
  const ents = h.denormalised || [];
  const layers = (h.parsed && h.parsed.tables && h.parsed.tables.layers) || {};
  const texts = [];
  ents.forEach((e) => {
    if (e.type !== 'TEXT' && e.type !== 'MTEXT') return;
    const str = e.type === 'MTEXT' ? mtextPlain(e.string) : mtextPlain(e.string || e.text || '');
    if (!str.trim()) return;
    const hgt = Number(e.textHeight || e.nominalTextHeight || e.height || 2.5) || 2.5;
    let rot = Number(e.rotation || 0) || 0;
    if (e.type === 'MTEXT' && e.xAxisX != null && e.xAxisY != null) rot = Math.atan2(e.xAxisY, e.xAxisX) * 180 / Math.PI;
    const tr = e.transforms || [];
    const p = dxfApply([[Number(e.x) || 0, Number(e.y) || 0]], tr)[0];
    tr.forEach((t) => { rot += Number(t.rotation || 0); });
    const sc = tr.reduce((a, t) => a * Math.abs(Number(t.scaleY || 1) || 1), 1);
    let col = [255, 255, 255];
    try { col = dxfRGB(layers, e); } catch (x) { /* */ }
    const c = (col[0] === 0 && col[1] === 0 && col[2] === 0) ? 'rgb(255,255,255)' : 'rgb(' + col.join(',') + ')';
    const lines = str.split('\n');
    //  화면 뿌리 묶음이 위아래 뒤집혀 있어(matrix 1,0,0,-1) 글자는 다시 뒤집어 세운다
    const top = e.type === 'MTEXT';
    texts.push('<g fill="' + c + '" stroke="none"><text transform="translate(' + p[0] + ',' + p[1] + ') rotate(' + rot + ') scale(1,-1)"'
      + ' font-size="' + (hgt * sc) + '" font-family="sans-serif"' + (top ? ' dominant-baseline="hanging"' : '') + '>'
      + lines.map((l, i) => '<tspan x="0" dy="' + (i === 0 ? 0 : hgt * sc * 1.35) + '">' + escX(l) + '</tspan>').join('') + '</text></g>');
  });
  //  화면(render2d)은 「뿌리 g > 모형 g > 요소들」 꼴을 기대한다 — 요소들을 한 겹 더 싼다
  svg = svg.replace(/(<g [^>]*transform="matrix\(1,0,0,-1,0,0\)"[^>]*>)([\s\S]*)(<\/g>\s*<\/svg>\s*)$/, (m, open, body, close) => open + '<g>' + body + texts.join('\n') + '</g>' + close);
  const lay = Object.keys(layers);
  return { svg, ents: ents.length, layers: lay };
}

window.HanilDwg = {
  async toSvg(u8, kind) {
    if (kind === 'dxf') {
      try { return dxfToSvg(u8); } catch (e) { console.warn('[DXF] 전용 읽개 실패 — LibreDWG 로 다시', e); }
    }
    const L = await lib();
    const buf = u8.buffer.slice(u8.byteOffset, u8.byteOffset + u8.byteLength);
    const dwg = L.dwg_read_data(buf, kind === 'dxf' ? Dwg_File_Type.DXF : Dwg_File_Type.DWG);
    if (!dwg) throw new Error('도면을 읽지 못했습니다(판이 너무 새것이거나 깨진 파일)');
    let db;
    try { db = L.convert(dwg); } finally { try { L.dwg_free(dwg); } catch (e) { /* */ } }
    const svg = L.dwg_to_svg(db);
    const ents = (db && db.entities && db.entities.length) || 0;
    const layers = (db && db.tables && db.tables.LAYER && db.tables.LAYER.entries) ? db.tables.LAYER.entries.map((l) => l.name) : [];
    return { svg, ents, layers };
  },
};
