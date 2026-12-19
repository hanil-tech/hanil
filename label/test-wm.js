//  🚫 포털 인쇄 워터마크가 라벨에 안 붙는가(2.18.2)
//   cd label && go build -o /tmp/hanil-label . && node test-wm.js
//   사용자 「갑자기 라벨프로그램 인쇄가 이렇게」 — 라벨 위에 「한일특장(주) · 관리자 날짜」 무늬가 깔림(포털 /wm.js)
'use strict';
const { spawn } = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path'), http = require('http');
const { chromium } = require('playwright');
const BIN = process.env.BIN || '/tmp/hanil-label', PP = 4001, GP = 18845, G = 'http://127.0.0.1:' + GP;
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'hlab-wm-'));
let pass = 0, fail = 0;
const ok = (c, m) => { if (c) { pass++; console.log('✅', m); } else { fail++; console.log('❌', m); } };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
//  포털의 워터마크: 화면에 무늬 칸을 깔고, 라벨 HTML 안에도 무늬 칸·스크립트를 넣는다
const WM = `(function(){var d=document.createElement('div');d.className='wm-layer';d.textContent='한일특장 관리자';document.body&&document.body.appendChild(d);window.__wmRan=(window.__wmRan||0)+1;})();`;
const ENGINE = `<!doctype html><html><head><meta charset=utf-8><script src="/wm.js?v=13"></script></head><body>
<select id=form><option value=std>기본</option></select><select id=sheet></select><input id=bundleChk type=checkbox><input id=perBox><div id=msg></div>
<script>
window.SHEETS=[{key:'lb',label:'라벨'}]; window.CART=[];
window.preview=async function(){ var r=await (await fetch('/api/labels/make',{method:'POST',body:JSON.stringify({cart:CART})})).json();
  window.__lastHtml='<!doctype html><html><head><style>.lb{width:100mm}</style></head><body><div class=lb id=lb><b>AB-100</b> 수량 11<img alt="'+r.q+'"></div>'
   +'<div class="watermark" id=wmx>한일특장(주) 관리자 2026-12-15</div><scr'+'ipt src="/js/watermark.js"></scr'+'ipt></body></html>'; };
window.printHere=function(){ (window.top.__printed=window.top.__printed||[]).push(window.__lastHtml); };
</script>`;
let n = 0;
const portal = http.createServer((q, s) => {
  const u = new URL(q.url, 'http://x');
  if (u.pathname === '/login' && q.method === 'POST') { s.writeHead(302, { Location: '/label', 'Set-Cookie': 'sid=1; Path=/' }); return s.end(); }
  if (u.pathname === '/api/version') return s.end('{"version":"1"}');
  if (u.pathname === '/wm.js' || u.pathname === '/js/watermark.js') { s.setHeader('Content-Type', 'application/javascript'); s.setHeader('Cache-Control', 'max-age=86400'); return s.end(WM); }
  if (u.pathname === '/kiosk/label') { s.setHeader('Content-Type', 'text/html; charset=utf-8'); return s.end(ENGINE); }
  if (u.pathname === '/api/labels/make' || u.pathname === '/api/labels/make-preview') {
    q.resume(); q.on('end', () => { s.setHeader('Content-Type', 'application/json'); s.end(JSON.stringify({ q: 'HANIL|AB-100|11|20261215|L1|' + (u.pathname.endsWith('make') ? 'S' + (++n) : '') })); }); return;
  }
  if (u.pathname.startsWith('/api/labels/')) { s.setHeader('Content-Type', 'application/json'); return s.end('{"ok":true,"rows":[],"langs":[]}'); }
  if (u.pathname === '/') { s.setHeader('Content-Type', 'text/html'); return s.end('<form method="post" action="/login"></form>'); }
  s.statusCode = 404; s.end('{}');
}).listen(PP);
(async () => {
  const gw = spawn(BIN, ['--url=http://127.0.0.1:' + PP, '--port=' + GP, '--browser=/bin/true', '--user=kiosk', '--password=pw', '--autoupdate=0'],
    { env: Object.assign({}, process.env, { LOCALAPPDATA: path.join(tmp, 'local') }) });
  for (let i = 0; i < 40; i++) { try { await fetch(G + '/__label/ping'); break; } catch (e) { await sleep(150); } }
  const js = await (await fetch(G + '/wm.js')).text();
  ok(!/wm-layer/.test(js) && /워터마크/.test(js), '키오스크 안의 /wm.js 는 빈 조각: ' + js.trim());
  ok(!/watermark-layer|wm-layer/.test(await (await fetch(G + '/js/watermark.js')).text()), '/js/watermark.js 도 빈 조각');
  const br = await chromium.launch();
  const pg = await (await br.newContext()).newPage();
  await pg.goto(G + '/label');
  for (let i = 0; i < 60 && !(await pg.evaluate(() => engReady())); i++) await sleep(250);
  const eng = await pg.evaluate(() => { const w = document.getElementById('engine').contentWindow; return { ran: w.__wmRan || 0, layer: !!w.document.querySelector('.wm-layer'), src: /wm\.js/.test(w.document.documentElement.outerHTML) }; });
  ok(!eng.ran && !eng.layer && !eng.src, '라벨 화면에서 워터마크 스크립트 줄이 빠지고 무늬가 안 깔린다 ' + JSON.stringify(eng));
  await pg.evaluate(() => { window.__printed = []; CUR = { part_no: 'AB-100', part_name: '브래킷' }; $('qty').value = '11'; $('cnt').value = '1'; });
  await pg.evaluate(() => issue());
  await sleep(500);
  const p = await pg.evaluate(() => window.__printed);
  ok(p.length === 1 && /AB-100/.test(p[0]) && /id="?lb/.test(p[0]), '라벨은 그대로 인쇄된다');
  ok(p.length === 1 && !/watermark|wmx/.test(p[0]), '라벨 HTML 안의 워터마크 칸·스크립트도 걷어낸다');
  await br.close(); gw.kill(); portal.close();
  console.log(`\n✅ ${pass} · ❌ ${fail}`);
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
