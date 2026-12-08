//  🧮 장수 점검 — 수량 11 · 장수 3 이면 수량 11 라벨 3장(2.17.2: 한 장씩 따로 만들어 인쇄)
//   cd label && go build -o /tmp/hanil-label . && node test-count.js
//   가짜 포털 라벨 화면은 진짜 /labels 처럼 같은 품번 줄을 한 장으로 합쳐 수량을 더한다.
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
      //  진짜 /labels 화면처럼: 같은 품번 줄을 한 장으로 합치고 수량은 (수량 × n) 을 더한다
      //   (사용자 「수량 11 · 장수 3 → 33개」 · 「수량 11 · 2장 → 22개 1장」)
      const by = {};
      for (const row of j.cart) { const k = row.part_no; by[k] = (by[k] || 0) + Number(row.qty) * Number(row.n); }
      for (const k of Object.keys(by)) {
        const qty = mode === 'always' ? by[k] * 3 : by[k];
        out.push('HANIL|' + k + '|' + qty + '|20261208|L1|' + (real ? 'S' + (1000 + makes) : ''));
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
  const run = async (c) => {
    await pg.evaluate(() => { window.__printed = []; CUR = { part_no: 'AB-100', part_name: '브래킷' }; $('qty').value = '11'; $('cnt').value = '3'; });
    if (c) await pg.evaluate((c) => { $('cnt').value = String(c); }, c);
    await pg.evaluate(() => issue());
    await sleep(300);
    return pg.evaluate(() => (window.__printed || []).map((h) => (h.match(/class=label/g) || []).length + ':' + [...new Set((h.match(/HANIL\|[^"]*/g) || []).map((x) => x.split('|')[2]))].join('/')));
  };
  let p = await run();
  ok(JSON.stringify(p) === '["1:11","1:11","1:11"]', '수량 11 · 장수 3 → 수량 11 라벨 3장 인쇄 (' + JSON.stringify(p) + ')');
  ok(dlg === null, '맞게 나올 때는 묻지 않는다');
  ok(makes === 3 && dry === 1, '라벨마다 make 한 번(고유번호 따로) · 미리 확인은 make-preview 한 번 (make ' + makes + ' · preview ' + dry + ')');
  p = await run(2);
  ok(JSON.stringify(p) === '["1:11","1:11"]', '수량 11 · 장수 2 → 수량 11 라벨 2장 (예전: 22개 1장) (' + JSON.stringify(p) + ')');
  makes = 3; dry = 1;
  mode = 'always'; dlg = null;
  p = await run();
  ok(dlg && dlg.includes('11') && dlg.includes('33'), '라벨에 33개로 찍히려 하면 인쇄 전에 묻는다: ' + JSON.stringify(dlg));
  ok(JSON.stringify(p) === '[]' && makes === 3, '「취소」 하면 인쇄하지 않고 번호도 안 쓴다');
  answer = true; dlg = null;
  p = await run();
  ok(JSON.stringify(p) === '["1:33","1:33","1:33"]', '「확인」 하면 그대로 인쇄 (' + JSON.stringify(p) + ')');
  await sleep(300);
  const log = fs.readFileSync(path.join(tmp, 'local', 'HanilLabel', 'hanil-label.log'), 'utf8');
  ok(/single/.test(log) && /"qtys":\["33"\]/.test(log), '만든 장수가 기록(hanil-label.log)에 남는다');
  ok(/single-real/.test(log) && /"req":".*AB-100/.test(log), '포털에 보낸 것·받은 것도 기록에 남는다');
  await br.close(); gw.kill(); portal.close();
  console.log(`\n✅ ${pass} · ❌ ${fail}`);
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
