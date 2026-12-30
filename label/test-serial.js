//  🔢 고유번호 점검 — 같은 라벨 3장이면 번호가 3개 다 달라야 한다(2.18.1)
//   cd label && go build -o /tmp/hanil-label . && node test-serial.js
//   사용자 「같은 걸 3장 출력하면 같은 번호로 3장 나와」 — 가짜 포털이 같은 번호를 다시 주는 세 가지 경우를 흉내 낸다.
'use strict';
const { spawn } = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path'), http = require('http');
const { chromium } = require('playwright');
const BIN = process.env.BIN || '/tmp/hanil-label', PP = 3999, GP = 18844, G = 'http://127.0.0.1:' + GP;
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'hlab-ser-'));
let pass = 0, fail = 0;
const ok = (c, m) => { if (c) { pass++; console.log('✅', m); } else { fail++; console.log('❌', m); } };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
//  ok: 매번 새 번호 · idem: 같은 몸통이면 앞 번호 · page: 라벨 화면이 처음 받은 번호를 계속 씀(다시 불러오면 새로) · stuck: 늘 같은 번호
let mode = 'ok', seq = 100, lastBody = '', lastSer = '', loads = 0;
const engine = () => `<!doctype html><meta charset=utf-8><body>
<select id=form><option value=std>기본</option></select><select id=sheet></select><input id=bundleChk type=checkbox><input id=perBox><div id=msg></div>
<script>
window.SHEETS=[{key:'lb',label:'라벨'}]; window.CART=[]; var ONCE=null, MODE=${JSON.stringify(mode)};
window.preview=async function(){
  var r=await (await fetch('/api/labels/make',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cart:CART})})).json();
  if(MODE==='page'){ if(!ONCE) ONCE=r.labels; r.labels=ONCE; }
  window.__lastHtml=r.labels.map(function(x){ return '<div class=label><img alt="'+x+'"></div>'; }).join('');
};
window.printHere=function(){ (window.top.__printed=window.top.__printed||[]).push(window.__lastHtml); };
</script>`;
const portal = http.createServer((q, s) => {
  const u = new URL(q.url, 'http://x');
  if (u.pathname === '/login' && q.method === 'POST') { s.writeHead(302, { Location: '/label', 'Set-Cookie': 'sid=1; Path=/' }); return s.end(); }
  if (u.pathname === '/api/version') return s.end('{"version":"1"}');
  if (u.pathname === '/kiosk/label') { loads++; s.setHeader('Content-Type', 'text/html; charset=utf-8'); return s.end(engine()); }
  if (u.pathname === '/api/labels/make' || u.pathname === '/api/labels/make-preview') {
    let b = ''; q.on('data', (c) => b += c); q.on('end', () => {
      const j = JSON.parse(b), row = j.cart[0], real = u.pathname === '/api/labels/make';
      let ser = real ? 'S' + (++seq) : '';
      if (real && mode === 'idem' && b === lastBody) ser = lastSer;
      if (real && mode === 'stuck') ser = 'S777';
      if (real) { lastBody = b; lastSer = ser; }
      s.setHeader('Content-Type', 'application/json');
      s.end(JSON.stringify({ ok: true, labels: ['HANIL|' + row.part_no + '|' + row.qty + '|20261215|L1215|' + ser] }));
    }); return;
  }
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
  pg.on('dialog', (d) => d.accept());
  await pg.goto(G + '/label');
  const ready = async () => { for (let i = 0; i < 60 && !(await pg.evaluate(() => engReady())); i++) await sleep(250); };
  await ready();
  const run = async (m) => {
    mode = m;
    //  모드를 라벨 화면에 알리려 다시 불러온다
    await pg.evaluate(() => { engDay = ''; return engFresh(); }); await ready();
    await pg.evaluate(() => { window.__printed = []; CUR = { part_no: 'AB-100', part_name: '브래킷' }; $('qty').value = '11'; $('cnt').value = '3'; });
    await pg.evaluate(() => issue());
    await sleep(1600);   //  발행 뒤 「처음으로」 가 지나가게
    return pg.evaluate(() => ({ p: (window.__printed || []).map((h) => (h.match(/HANIL\|[^"]*/) || [''])[0].split('|')[5]), toast: document.getElementById('toast').textContent }));
  };
  let r = await run('ok');
  ok(r.p.length === 3 && new Set(r.p).size === 3, '보통 포털: 3장 · 번호 3개 다름 ' + JSON.stringify(r.p));
  r = await run('idem');
  ok(r.p.length === 3 && new Set(r.p).size === 3, '같은 요청에 같은 번호를 주는 포털: 줄마다 다른 표를 달아 3개 다름 ' + JSON.stringify(r.p));
  const l0 = loads;
  r = await run('page');
  ok(r.p.length === 3 && new Set(r.p).size === 3, '라벨 화면이 번호를 붙잡고 있는 포털: 다시 불러와 3개 다름 ' + JSON.stringify(r.p) + ' (다시 불러옴 ' + (loads - l0 - 1) + '번)');
  r = await run('stuck');
  ok(r.p.length === 1 && /S777/.test(r.toast) && /1/.test(r.toast), '늘 같은 번호면 첫 장만 찍고 멈춘다(같은 번호 라벨은 안 찍음): ' + JSON.stringify(r.p) + ' · ' + r.toast);
  await sleep(300);
  const log = fs.readFileSync(path.join(tmp, 'local', 'HanilLabel', 'hanil-label.log'), 'utf8');
  ok(/"dup":\["S777"\]/.test(log), '같은 번호가 나온 것이 기록에 남는다');
  await br.close(); gw.kill(); portal.close();
  console.log(`\n✅ ${pass} · ❌ ${fail}`);
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
