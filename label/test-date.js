//  📅 날짜 점검 — 키오스크를 며칠 켜 두어도 라벨 날짜가 오늘로 바뀌는가(2.14.0)
//   cd label && go build -o /tmp/hanil-label . && node test-date.js
//   가짜 포털의 /kiosk/label 은 불러온 순간의 날짜를 라벨에 찍는다(진짜 포털 라벨 화면처럼).
//   브라우저 시계를 다음 날로 넘겨, 쉬고 있을 때·발행 직전에 엔진을 다시 불러오는지 본다.
'use strict';
const { spawn } = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path'), http = require('http');
const { chromium } = require('playwright');
const BIN = process.env.BIN || '/tmp/hanil-label', PP = 3994, GP = 18838, G = 'http://127.0.0.1:' + GP;
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'hlab-date-'));
let pass = 0, fail = 0;
const ok = (c, m) => { if (c) { pass++; console.log('✅', m); } else { fail++; console.log('❌', m); } };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

//  가짜 포털 — 로그인 · 라벨 엔진(/kiosk/label) · 라벨 API 몇 개
const ENGINE = `<!doctype html><meta charset=utf-8><body>
<select id=form><option value=std>기본</option></select><select id=sheet></select><input id=bundleChk type=checkbox><input id=perBox>
<input id=labelDate type=date><div id=msg></div>
<script>
var d=new Date(); document.getElementById('labelDate').value=d.getFullYear()+'-'+('0'+(d.getMonth()+1)).slice(-2)+'-'+('0'+d.getDate()).slice(-2);
window.SHEETS=[{key:'a4-8',label:'A4 8칸'}]; window.CART=[];
window.preview=async function(){ window.__lastHtml='<div class=label>'+document.getElementById('labelDate').value+'</div>'; };
window.printHere=function(){ (window.top.__printed=window.top.__printed||[]).push(window.__lastHtml); };
</script>`;
let broken = false, redir = '';   //  참이면 라벨 화면이 고장(새 주소를 부르다 막히고 preview 가 없음)
const BROKEN = '<!doctype html><meta charset=utf-8><title>라벨</title><body>불러오는 중<script>fetch("/api/new-thing",{method:"POST"});</script>';
const portal = http.createServer((q, s) => {
  const u = new URL(q.url, 'http://x');
  if (u.pathname === '/__ctl') { broken = u.searchParams.get('broken') === '1'; redir = u.searchParams.get('redir') || ''; return s.end('ok'); }
  if (u.pathname === '/kiosk/label' && redir) { s.writeHead(302, { Location: redir }); return s.end(); }
  if (u.pathname === '/kiosk/label' && broken) { s.setHeader('Content-Type', 'text/html; charset=utf-8'); return s.end(BROKEN); }
  if (u.pathname === '/login' && q.method === 'POST') { s.writeHead(302, { Location: '/label', 'Set-Cookie': 'sid=1; Path=/' }); return s.end(); }
  if (u.pathname === '/api/version') return s.end('{"version":"1"}');
  if (u.pathname === '/labels') { s.setHeader('Content-Type', 'text/html; charset=utf-8'); return s.end(ENGINE); }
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
  const ctx = await br.newContext();
  const pg = await ctx.newPage();
  await pg.clock.install({ time: new Date('2026-12-03T09:00:00') });
  await pg.goto(G + '/label');
  await pg.clock.runFor(3000);
  const engDate = () => pg.evaluate(() => document.getElementById('engine').contentWindow.document.getElementById('labelDate').value);
  ok(await engDate() === '2026-12-03', '켤 때 엔진 날짜 = 12/03');
  //  사흘 뒤(쉬고 있음) — 1분마다 보는 감시가 다시 불러온다
  await pg.clock.fastForward(72 * 3600000);
  await pg.clock.runFor(65000);
  for (let i = 0; i < 20 && (await engDate()) !== '2026-12-06'; i++) await pg.clock.runFor(500);
  ok(await engDate() === '2026-12-06', '날짜가 바뀌면 쉬는 동안 엔진을 다시 불러온다 → 12/06 (' + (await engDate()) + ')');
  //  발행 직전 — 감시가 돌기 전에 바로 발행해도 오늘 날짜로
  await pg.clock.fastForward(24 * 3600000);
  const d = await pg.evaluate(async () => { await engFresh(); return document.getElementById('engine').contentWindow.document.getElementById('labelDate').value; });
  ok(d === '2026-12-07', '발행 직전에도 날짜를 확인해 다시 불러온다 → 12/07 (' + d + ')');
  //  ⚠ 날짜가 바뀌어 다시 불러올 때 라벨 화면이 고장 → 멈추지 않고 계속 다시 시도 → 고쳐지면 준비됨
  broken = true;
  await pg.clock.fastForward(24 * 3600000);
  await pg.clock.runFor(65000);
  await pg.clock.runFor(25000);
  const st = await pg.textContent('#eng');
  ok(/기다리는 중 — /.test(st), '준비가 안 되면 까닭을 보인다: ' + st);
  broken = false;
  for (let i = 0; i < 12 && !(await pg.evaluate(() => engReady())); i++) await pg.clock.runFor(5000);
  await pg.clock.runFor(1000);
  ok(await pg.evaluate(() => engReady()) && (await engDate()) === '2026-12-08' && /준비됨/.test(await pg.textContent('#eng')), '고쳐지면 스스로 다시 불러와 준비됨 → 12/08 (' + (await pg.textContent('#eng')) + ')');
  await sleep(300);
  const log = fs.readFileSync(path.join(tmp, 'local', 'HanilLabel', 'hanil-label.log'), 'utf8');
  ok(/관문이 막음: POST \/api\/new-thing/.test(log) && /engine-not-ready/.test(log), '막은 주소와 준비 안 된 까닭이 기록에 남는다');
  //  포털이 라벨 화면을 다른 곳으로 돌려보내면 — 어디로 보냈는지 그대로 보인다
  for (const [to, want] of [['/kiosk/blocked', '이 키오스크를 막음(/kiosk/blocked)'], ['https://work.example.com/kiosk/label', '다른 주소로 보냄: https://work.example.com/kiosk/label']]) {
    await fetch('http://127.0.0.1:' + PP + '/__ctl?redir=' + encodeURIComponent(to));
    await pg.evaluate(() => { engDay = ''; });
    await pg.evaluate(() => engGo()); await sleep(1500);
    await pg.clock.runFor(3000);
    await pg.evaluate(() => { engWatchStart(); });
    await pg.clock.runFor(12000);
    await pg.clock.runFor(1000);
    const t2 = await pg.textContent('#eng');
    ok(t2.includes(want), '포털이 ' + to + ' 로 돌려보내면 화면에 그대로: ' + t2);
  }
  //  ⭐ 포털이 /kiosk/label 을 사무실 라벨 화면 /labels 로 돌려보내면 — 그 화면을 엔진으로 쓴다(2.15.0)
  await fetch('http://127.0.0.1:' + PP + '/__ctl?redir=' + encodeURIComponent('/labels'));
  await pg.evaluate(() => engGo()); await sleep(1500);
  for (let i = 0; i < 20 && !(await pg.evaluate(() => engReady())); i++) await pg.clock.runFor(500);
  await pg.clock.runFor(1000);
  const p3 = await pg.evaluate(() => document.getElementById('engine').contentWindow.location.pathname);
  ok(await pg.evaluate(() => engReady()) && p3 === '/labels' && /준비됨/.test(await pg.textContent('#eng')), '포털이 /labels 로 보내면 그 화면으로 준비됨 (' + p3 + ' · ' + (await pg.textContent('#eng')) + ')');
  const log2 = fs.readFileSync(path.join(tmp, 'local', 'HanilLabel', 'hanil-label.log'), 'utf8');
  ok(/포털이 라벨 화면을 돌려보냄: 302 → \/kiosk\/blocked/.test(log2), '기록에도 돌려보낸 곳이 남는다');
  await br.close(); gw.kill(); portal.close();
  console.log(`\n✅ ${pass} · ❌ ${fail}`);
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
