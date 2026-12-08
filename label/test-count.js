//  🧮 장수 점검 — 수량 11 · 장수 3 이면 수량 11 라벨 3장(2.16.1)
//   cd label && go build -o /tmp/hanil-label . && node test-count.js
//   가짜 포털 라벨 화면은 진짜처럼 한 줄의 n 을 수량에 곱한다 → 예전 키오스크는 라벨에 33개.
'use strict';
const { spawn } = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path'), http = require('http');
const { chromium } = require('playwright');
const BIN = process.env.BIN || '/tmp/hanil-label', PP = 3995, GP = 18839, G = 'http://127.0.0.1:' + GP;
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'hlab-cnt-'));
let pass = 0, fail = 0;
const ok = (c, m) => { if (c) { pass++; console.log('✅', m); } else { fail++; console.log('❌', m); } };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let mode = 'perbox';   //  perbox: 박스당 수량을 따른다 · always: 무엇을 넣든 수량×장수(키오스크가 막지 못하는 포털)
let makes = 0, dry = 0;
const ENGINE = `<!doctype html><meta charset=utf-8><body>
<select id=form><option value=std>기본</option></select><select id=sheet></select><input id=bundleChk type=checkbox><input id=perBox>
<div id=msg></div>
<script>
window.SHEETS=[{key:'lb',label:'라벨 100x60'}]; window.CART=[];
window.preview=async function(){
  var r=await (await fetch('/api/labels/make',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({cart:CART, perBox:document.getElementById('perBox').value})})).json();
  window.__lastHtml=r.labels.map(function(x){ return '<div class=label data-q="'+x+'"><img alt="'+x+'"></div>'; }).join('');
};
window.printHere=function(){ (window.top.__printed=window.top.__printed||[]).push(window.__lastHtml); };
</script>`;
const portal = http.createServer((q, s) => {
  const u = new URL(q.url, 'http://x');
  if (u.pathname === '/login' && q.method === 'POST') { s.writeHead(302, { Location: '/label', 'Set-Cookie': 'sid=1; Path=/' }); return s.end(); }
  if (u.pathname === '/api/version') return s.end('{"version":"1"}');
  if (u.pathname === '/kiosk/label') { s.setHeader('Content-Type', 'text/html; charset=utf-8'); return s.end(ENGINE); }
  if (u.pathname === '/api/labels/make' || u.pathname === '/api/labels/make-preview') {
    let b = ''; q.on('data', (c) => b += c); q.on('end', () => {
      const j = JSON.parse(b), out = [];
      const real = u.pathname === '/api/labels/make'; if (real) makes++; else dry++;
      for (const row of j.cart) {
        const n = Number(row.n);
        //  진짜 포털처럼: 한 줄의 n 을 수량에 곱해 찍는다(사용자 「수량 11 · 장수 3 → 라벨에 33개」)
        let qty = Number(row.qty) * n;
        if (mode === 'always') qty = Number(row.qty) * 3;   //  키오스크가 막지 못하는 포털
        const per = Number(j.perBox) || qty;
        for (let k = 0; k < n * Math.ceil(qty / Math.max(per, qty)); k++) out.push('HANIL|' + row.part_no + '|' + qty + '|20261208|L1|' + (real ? 'S' + (1000 + out.length) : ''));
      }
      s.setHeader('Content-Type', 'application/json'); s.end(JSON.stringify({ ok: true, labels: out }));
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
  let dlg = null, answer = false;
  pg.on('dialog', async (d) => { dlg = d.message(); answer ? await d.accept() : await d.dismiss(); });
  await pg.goto(G + '/label');
  for (let i = 0; i < 40 && !(await pg.evaluate(() => engReady())); i++) await sleep(250);
  const run = async () => {
    await pg.evaluate(() => { window.__printed = []; CUR = { part_no: 'AB-100', part_name: '브래킷' }; $('qty').value = '11'; $('cnt').value = '3'; });
    await pg.evaluate(() => issue());
    await sleep(300);
    return pg.evaluate(() => (window.__printed || []).map((h) => (h.match(/class=label/g) || []).length + ':' + [...new Set((h.match(/HANIL\|[^"]*/g) || []).map((x) => x.split('|')[2]))].join('/')));
  };
  let p = await run();
  ok(JSON.stringify(p) === '["3:11"]', '수량 11 · 장수 3 → 수량 11 라벨 3장 인쇄 (' + JSON.stringify(p) + ')');
  ok(dlg === null, '맞게 나올 때는 묻지 않는다');
  ok(makes === 1 && dry === 1, '번호를 매기는 make 는 한 번만, 세기는 make-preview 로 (make ' + makes + ' · preview ' + dry + ')');
  mode = 'always'; dlg = null;
  p = await run();
  ok(dlg && dlg.includes('11') && dlg.includes('33'), '라벨에 33개로 찍히려 하면 인쇄 전에 묻는다: ' + JSON.stringify(dlg));
  ok(JSON.stringify(p) === '[]' && makes === 1, '「취소」 하면 인쇄하지 않고 번호도 안 쓴다');
  answer = true; dlg = null;
  p = await run();
  ok(JSON.stringify(p) === '["3:33"]', '「확인」 하면 그대로 인쇄 (' + JSON.stringify(p) + ')');
  await sleep(300);
  const log = fs.readFileSync(path.join(tmp, 'local', 'HanilLabel', 'hanil-label.log'), 'utf8');
  ok(/single/.test(log) && /"qtys":\["33"\]/.test(log), '만든 장수가 기록(hanil-label.log)에 남는다');
  await br.close(); gw.kill(); portal.close();
  console.log(`\n✅ ${pass} · ❌ ${fail}`);
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
