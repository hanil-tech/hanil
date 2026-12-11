//  ✂ 프린터로 바로 보낼 때 라벨이 잘리지 않는가 · 📐 인쇄 맞춤(2.18.0)
//   cd label && go build -o /tmp/hanil-label . && node test-fit.js
//   라벨을 키오스크 화면 안에 넣어 찍을 때 키오스크 글꼴(17px)·border-box 가 묻지 않는지, @page 크기가 프린터로 가는지 본다.
'use strict';
const { spawn } = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path'), http = require('http');
const { chromium } = require('playwright');
const BIN = process.env.BIN || '/tmp/hanil-label', PP = 3997, GP = 18842, G = 'http://127.0.0.1:' + GP;
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'hlab-fit-'));
let pass = 0, fail = 0;
const ok = (c, m) => { if (c) { pass++; console.log('✅', m); } else { fail++; console.log('❌', m); } };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const ENGINE = `<!doctype html><meta charset=utf-8><body><select id=form><option value=std>기본</option></select><select id=sheet></select>
<script>window.SHEETS=[{key:'lb',label:'라벨'}];window.CART=[];window.preview=async function(){};window.printHere=function(){};</script>`;
//  포털이 그리는 라벨처럼: @page 크기 · body 규칙 · content-box 를 믿는 칸
const LABEL = '<!doctype html><html><head><style>@page{size:100mm 60mm;margin:0} html,body{margin:0;padding:0;font-family:Arial} body{color:#111}'
  + ' .lb{width:96mm;height:56mm;padding:2mm;border:0;overflow:hidden} .t{font-size:12pt}</style></head><body><div class=lb><div class=t id=pn>AB-100</div><div id=plain>수량 11</div></div></body></html>';
const portal = http.createServer((q, s) => {
  const u = new URL(q.url, 'http://x');
  if (u.pathname === '/login' && q.method === 'POST') { s.writeHead(302, { Location: '/label', 'Set-Cookie': 'sid=1; Path=/' }); return s.end(); }
  if (u.pathname === '/api/version') return s.end('{"version":"1"}');
  if (u.pathname === '/kiosk/label') { s.setHeader('Content-Type', 'text/html; charset=utf-8'); return s.end(ENGINE); }
  if (u.pathname.startsWith('/api/labels/')) { s.setHeader('Content-Type', 'application/json'); return s.end('{"ok":true,"rows":[],"langs":[]}'); }
  if (u.pathname === '/') { s.setHeader('Content-Type', 'text/html'); return s.end('<form method="post" action="/login"></form>'); }
  s.statusCode = 404; s.end('{}');
}).listen(PP);
(async () => {
  const gw = spawn(BIN, ['--url=http://127.0.0.1:' + PP, '--port=' + GP, '--browser=/bin/true', '--user=kiosk', '--password=pw', '--autoupdate=0'],
    { env: Object.assign({}, process.env, { LOCALAPPDATA: path.join(tmp, 'local') }) });
  for (let i = 0; i < 40; i++) { try { await fetch(G + '/__label/ping'); break; } catch (e) { await sleep(150); } }
  const br = await chromium.launch();
  const pg = await (await br.newContext()).newPage();
  await pg.goto(G + '/label');
  await sleep(800);
  //  가짜 hanilPrint — 인쇄 순간의 모양을 잰다
  const shot = async () => pg.evaluate(async (html) => {
    let got = null;
    window.hanilPrint = async (p, w, h) => {
      const lb = document.querySelector('#printArea .lb'), pn = document.getElementById('pn'), pl = document.getElementById('plain');
      const r = lb.getBoundingClientRect();
      got = { p, w, h, lbW: r.width, lbH: r.height, box: getComputedStyle(lb).boxSizing, pnFs: getComputedStyle(pn).fontSize,
        plFs: getComputedStyle(pl).fontSize, plLh: getComputedStyle(pl).lineHeight, ff: getComputedStyle(pl).fontFamily,
        kiosk: getComputedStyle(document.body).fontSize, tf: document.getElementById('printArea').style.transform };
      setTimeout(() => window.__hpDone(0, 0), 10);
    };
    await nativePrint(html, 'ZEBRA ZT230');
    return got;
  }, LABEL);
  let g = await shot();
  const mm = 96 / 25.4;
  ok(g.p === 'ZEBRA ZT230', '정한 프린터로 보낸다');
  ok(Math.abs(g.w - 100 / 25.4) < 0.01 && Math.abs(g.h - 60 / 25.4) < 0.01, '라벨 크기 @page 100×60mm 를 프린터 용지로 (' + g.w + '×' + g.h + 'in)');
  ok(g.box === 'content-box' && Math.abs(g.lbW - 100 * mm) < 1.5 && Math.abs(g.lbH - 60 * mm) < 1.5, '라벨 칸이 줄지 않는다(content-box · ' + g.lbW.toFixed(1) + '×' + g.lbH.toFixed(1) + 'px = 100×60mm)');
  ok(g.plFs === '16px' && g.plLh === 'normal', '키오스크 글꼴(17px · 줄간 1.5)이 라벨에 안 묻는다 (' + g.plFs + ' / ' + g.plLh + ')');
  ok(/Arial/.test(g.ff), '라벨의 body 글꼴 규칙이 라벨에 걸린다 (' + g.ff + ')');
  ok(g.pnFs === '16px', '라벨 칸의 글자 크기 12pt 그대로 (' + g.pnFs + ')');
  ok(g.kiosk === '17px', '키오스크 화면 몸통은 그대로 (' + g.kiosk + ')');
  ok(!g.tf, '맞춤이 없으면 그대로');
  //  📐 인쇄 맞춤 — 라벨 프린터 95% · 오른쪽 1.5mm · 아래 -1mm
  await pg.evaluate(() => { KIND = 'label'; store('hl_fit:label', { s: 95, x: 1.5, y: -1 }); });
  g = await shot();
  ok(/translate\(1\.5mm, -1mm\) scale\(0\.95\)/.test(g.tf), '인쇄 맞춤이 걸린다: ' + g.tf);
  await pg.evaluate(() => { KIND = 'a4'; });
  g = await shot();
  ok(!g.tf, 'A4 는 따로(라벨 프린터 맞춤이 안 묻는다)');
  ok(await pg.evaluate(() => JSON.stringify([pageSizeIn('@page{size:A4}'), pageSizeIn('@page { size: A4 landscape; }'), pageSizeIn('@page{margin:0}'), pageSizeIn('@page{size:4in 6in}')]))
    === JSON.stringify([{ w: 8.27, h: 11.69 }, { w: 11.69, h: 8.27 }, null, { w: 4, h: 6 }]), '@page 크기 읽기: A4 · A4 가로 · 없음 · 4×6in');
  await br.close(); gw.kill(); portal.close();
  console.log(`\n✅ ${pass} · ❌ ${fail}`);
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
