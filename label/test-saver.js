//  🌙 화면보호기 점검(2.17.0 · 로고가 떠다님 2.17.1)
//   cd label && go build -o /tmp/hanil-label . && node test-saver.js
'use strict';
const { spawn } = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path'), http = require('http');
const { chromium } = require('playwright');
const BIN = process.env.BIN || '/tmp/hanil-label', PP = 3996, GP = 18840, G = 'http://127.0.0.1:' + GP;
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'hlab-ss-'));
let pass = 0, fail = 0;
const ok = (c, m) => { if (c) { pass++; console.log('✅', m); } else { fail++; console.log('❌', m); } };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const ENGINE = `<!doctype html><meta charset=utf-8><body><select id=form><option value=std>기본</option></select><select id=sheet></select>
<script>window.SHEETS=[{key:'lb',label:'라벨'}];window.CART=[];window.preview=async function(){};window.printHere=function(){};</script>`;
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
  const pg = await (await br.newContext({ viewport: { width: 1280, height: 800 } })).newPage();
  await pg.clock.install({ time: new Date('2026-12-08T14:05:00') });
  await pg.goto(G + '/label');
  await pg.clock.runFor(2000);
  const on = () => pg.evaluate(() => document.getElementById('saver').className === 'on');
  ok(await pg.evaluate(() => SAVER_MIN) === 5, '기본 5분');
  await pg.clock.runFor(4 * 60000);
  ok(!(await on()), '4분에는 아직 안 뜬다');
  await pg.clock.runFor(61000);
  ok(await on(), '5분 동안 안 쓰면 화면보호기가 뜬다');
  ok(/^\d\d:\d\d/.test(await pg.textContent('#ssTime')) && (await pg.textContent('#ssHint')).length > 3, '시계·안내 글: ' + (await pg.textContent('#ssTime')) + ' · ' + (await pg.textContent('#ssHint')));
  ok((await pg.textContent('#ssLogo')).includes('한일특장'), '회사 로고(한일특장(주))가 나온다');
  const pos = () => pg.evaluate(() => document.getElementById('ssBox').style.transform);
  await pg.clock.runFor(1000); const p1 = await pos();
  await pg.clock.runFor(3000); const p2 = await pos();
  ok(p1 && p2 && p1 !== p2, '로고가 계속 움직인다: ' + p1 + ' → ' + p2);
  //  오래 두어도 화면 밖으로 안 나간다(벽에 튕김)
  await pg.clock.runFor(60000);
  const inside = await pg.evaluate(() => { const r = document.getElementById('ssBox').getBoundingClientRect(); return r.left >= -1 && r.top >= -1 && r.right <= innerWidth + 1 && r.bottom <= innerHeight + 1; });
  ok(inside, '1분 뒤에도 화면 안에 있다(벽에서 튕김)');
  await sleep(900);
  await pg.screenshot({ path: path.join(process.env.SHOT || tmp, 'saver.png') });
  //  누르면 닫히기만 — 뒤의 것이 눌리지 않는다
  await pg.evaluate(() => { window.__clicked = 0; document.addEventListener('click', () => window.__clicked++); });
  await pg.mouse.click(640, 400);
  ok(!(await on()) && (await pg.evaluate(() => __clicked)) === 0, '누르면 닫히고 뒤의 화면은 눌리지 않는다');
  await pg.clock.runFor(1000);
  await pg.mouse.click(640, 400);
  ok((await pg.evaluate(() => __clicked)) === 1, '닫힌 뒤 누르기는 평소대로');
  //  리더기로 찍으면 닫히고 글자는 찾기 칸으로
  await pg.evaluate(() => { home(); $('q').blur(); });
  await pg.clock.runFor(5 * 60000 + 1000);
  ok(await on(), '다시 5분 → 다시 뜬다');
  await pg.keyboard.type('AB-100');
  ok(!(await on()) && (await pg.inputValue('#q')) === 'AB-100', '찍은 글자는 잃지 않고 찾기 칸으로: ' + (await pg.inputValue('#q')));
  //  라벨을 뽑는 중에는 안 뜬다
  await pg.evaluate(() => { busy = true; });
  await pg.clock.runFor(6 * 60000);
  ok(!(await on()), '뽑는 중에는 안 뜬다');
  await br.close(); gw.kill(); portal.close();
  console.log(`\n✅ ${pass} · ❌ ${fail}`);
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
