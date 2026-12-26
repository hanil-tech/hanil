//  바탕화면 달력 점검 — 가짜 포털 + 관문(리눅스 빌드) + 화면(Playwright)
//   cd deskcal && go build -o /tmp/hanil-cal . && cd test && npm i && node check.js
'use strict';
const { spawn } = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path');
const { chromium } = require('playwright');
const BIN = process.env.BIN || '/tmp/hanil-cal', PP = 3998, GP = 18851, G = 'http://127.0.0.1:' + GP, P = 'http://127.0.0.1:' + PP;
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'hcal-')), SHOT = process.env.SHOT || tmp;
let pass = 0, fail = 0;
const ok = (c, m) => { if (c) { pass++; console.log('✅', m); } else { fail++; console.log('❌', m); } };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const procs = [];
function run(cmd, args, env) {
  const p = spawn(cmd, args, { env: Object.assign({}, process.env, env), stdio: ['ignore', 'pipe', 'pipe'] });
  p.out = ''; p.stdout.on('data', (b) => { p.out += b; }); p.stderr.on('data', (b) => { p.out += b; });
  procs.push(p); return p;
}
async function waitUp(u) { for (let i = 0; i < 50; i++) { try { await fetch(u); return; } catch (e) { await sleep(150); } } throw new Error('안 뜸 ' + u); }
const ymd = (t) => t.getFullYear() + '-' + String(t.getMonth() + 1).padStart(2, '0') + '-' + String(t.getDate()).padStart(2, '0');

(async () => {
  run('node', [path.join(__dirname, 'fake-portal.js')], { PORT: PP, STORE: path.join(tmp, 'store') });
  await waitUp(P + '/api/version');
  const gw = run(BIN, ['--url=' + P, '--port=' + GP], { LOCALAPPDATA: path.join(tmp, 'local') });
  await waitUp(G + '/__cal/ping');
  ok((await (await fetch(G + '/__cal/ping')).text()).startsWith('hanil-cal'), '관문 ping');

  //  관문이 막는 길
  let r = await fetch(G + '/api/appr/101/act', { method: 'POST' });
  ok(r.status === 403, '결재 승인(쓰기)은 관문이 막는다 → ' + r.status);
  r = await fetch(G + '/admin/secret', { redirect: 'manual' });
  ok(r.status === 302 && r.headers.get('location') === '/cal', '다른 포털 화면은 달력으로 돌린다');
  r = await fetch(G + '/api/apprdoc/list');
  ok(r.status === 401 && (await r.json()).login === true, '로그인 전 API → 401 login');
  r = await fetch(G + '/__cal/data', { method: 'PUT', headers: { Origin: 'http://evil.example' }, body: '{}' });
  ok(r.status === 403, '다른 사이트에서 메모를 덮어쓰지 못한다');

  const br = await chromium.launch();
  const pg = await br.newPage({ viewport: { width: 1400, height: 860 } });
  pg.on('dialog', (d) => d.accept());
  const errs = []; pg.on('pageerror', (e) => errs.push(e.message));
  await pg.goto(G + '/cal');
  await pg.waitForSelector('#banner.on.login', { timeout: 5000 });
  ok(true, '로그인 안내 띠가 보인다');
  await pg.screenshot({ path: path.join(SHOT, '0-login-needed.png') });

  //  로그인 — 포털 로그인 화면이 관문을 거쳐 나온다(next=/cal 심김)
  await pg.click('#bLogin');
  await pg.waitForSelector('#u');
  ok(await pg.$('input[name=next][value="/cal"]') !== null, '로그인 화면에 next=/cal 이 심겼다');
  await pg.fill('#u', 'kim'); await pg.fill('#p', 'wrong'); await pg.click('#go');
  await pg.waitForSelector('#err');
  ok(true, '틀린 비밀번호 → 포털의 오류가 그대로 보인다');
  await pg.fill('#u', 'kim'); await pg.fill('#p', '1234'); await pg.click('#go');
  await pg.waitForURL(G + '/cal');
  ok(true, '로그인하면 달력으로 돌아온다');

  //  🔔 결재 차례 알림(오늘 처음 켰고 남은 문서가 있다)
  await pg.waitForSelector('#alertDlg.on', { timeout: 8000 });
  ok((await pg.textContent('#aBig')).includes('1건'), '결재 차례 알림이 화면 가운데 뜬다: ' + (await pg.textContent('#aBig')));
  await pg.screenshot({ path: path.join(SHOT, '2-alert.png') });
  await pg.click('#aLater');
  await sleep(300);
  ok(/알림: 📄 결재할 문서가 1건/.test(gw.out), '윈도 알림(풍선)도 보냈다');

  ok(await pg.$('.chip.wait[data-doc="101"]') !== null, '결재할 문서가 기안일 칸에 보인다');
  ok(await pg.$('.chip.wait[data-doc="201"]') === null && await pg.$('[data-doc="201"]') !== null, '내 차례가 아닌 문서(앞사람 차례)는 「결재할 문서」 가 아니다');
  ok((await pg.textContent('#nWait')) === '1', '결재할 문서 = 문서의 my_turn 이 참인 것만(1건) — waiting 이 아닌 칸에 와도 찾는다');
  //  포털이 센 수가 더 크면(문서를 다 못 찾아도) 숫자는 포털과 같게 + 결재함으로
  await fetch(P + '/__test/extra?n=2', { method: 'POST' });
  await pg.click('#refBtn');
  await pg.waitForFunction(() => document.querySelector('#nWait').textContent === '3', null, { timeout: 8000 });
  ok((await pg.textContent('#lWait')).includes('포털 결재함에 2건 더'), '🔄 새로고침 · 포털이 센 결재 수(3)를 따른다 — 못 찾은 2건은 결재함으로');
  if (await pg.$('#alertDlg.on')) await pg.click('#aLater');
  await fetch(P + '/__test/extra?n=0', { method: 'POST' });
  await pg.click('#refBtn');
  await pg.waitForFunction(() => document.querySelector('#nWait').textContent === '1', null, { timeout: 8000 });
  if (await pg.$('#alertDlg.on')) await pg.click('#aLater');
  ok((await pg.textContent('#lTodo')).includes('납기 지난 발주') && !(await pg.textContent('#lTodo')).includes('po_overdue'), '포털 할 일 이름을 우리말로');
  await pg.hover('#lTodo [data-hidetodo="recon"]'.replace('"recon"', '"recon"'));
  await pg.click('#lTodo [data-hidetodo="recon"]');
  ok(!(await pg.textContent('#lTodo')).includes('대사'), '포털 할 일 항목 숨기기');
  //  📅 포털에 원래 있는 달력 — 스스로 찾아서 보인다
  await pg.waitForSelector('.chip.pc', { timeout: 10000 }).catch(() => {});
  const disc = await (await fetch(G + '/__cal/discover')).json();
  ok((disc.apis || []).some((a) => a.path === '/api/schedule/list') && disc.page === '/schedule', '포털 달력 API 를 스스로 찾았다: ' + (disc.apis || []).map((a) => a.path).join(', '));
  const t2 = new Date(); t2.setDate(t2.getDate() + 2);
  if (t2.getMonth() !== new Date().getMonth()) await pg.click('#next');
  await pg.waitForSelector(`.cell[data-d="${ymd(t2)}"] .chip.pc`, { timeout: 5000 });
  ok((await pg.textContent(`.cell[data-d="${ymd(t2)}"]`)).includes('15:00 📅 협력사 방문'), '포털 달력 일정이 달력에 나온다');
  if (t2.getMonth() !== new Date().getMonth()) await pg.click('#prev');
  r = await fetch(G + '/api/schedule/list');
  ok(r.status === 200, '찾은 포털 달력 주소는 관문이 통과시킨다');
  //  같은 일정이 포털 일정(🏢)과 포털 달력(📅)으로 겹쳐 오면 하나만
  const dupN = await pg.evaluate((d) => {
    const S = window.__cal.S, pc = S.pcEvents.find((e) => e.start === d);
    S.events = S.events.concat([{ id: 'dup1', title: pc.time + ' ' + pc.title, start: pc.start, end: pc.end, kind: 'company', editable: false }]);
    window.__cal.draw();
    return document.querySelectorAll('.cell[data-d="' + d + '"] .chip.pc').length;
  }, ymd(t2));
  ok(dupN === 0, '포털 일정과 포털 달력에 같은 일정이 있으면 한 번만 보인다');
  await pg.evaluate(() => { const S = window.__cal.S; S.events = S.events.filter((e) => e.id !== 'dup1'); window.__cal.draw(); });
  r = await fetch(G + '/api/cal/events/12345', { method: 'PUT', body: '{}' });
  ok(r.status !== 403, '일정 번호가 숫자여도 고치기·지우기를 관문이 막지 않는다 (' + r.status + ')');
  ok(await pg.$('.chip.ing[data-doc="90"]') !== null, '내가 올린 문서도 보인다');
  ok((await pg.textContent('#lMsg')).includes('견적서'), '쪽지가 옆 칸에 보인다');
  ok((await pg.textContent('#lTodo')).includes('안 읽은 메일 269'), '오늘 할 일이 옆 칸에 보인다');

  //  문서 보기 — 포털 인쇄 화면이 틀에 뜬다(X-Frame-Options 를 뗐다)
  await pg.click('.chip.wait[data-doc="101"]');
  const fr = await (await pg.waitForSelector('#dFrame')).contentFrame();
  await fr.waitForSelector('h2', { timeout: 5000 });
  ok((await fr.textContent('h2')).includes('#101'), '결재 문서 종이가 달력 안에 열린다');
  //  🌫 결재 문서를 보는 동안은 투명도 100%(바탕화면 모드인 척)
  await pg.click('#docDlg .x');
  await pg.evaluate(() => { window.__cal.S.desktop = true; });
  await pg.click('.chip.wait[data-doc="101"]');
  await sleep(300);
  ok(/창 명령: talpha 100/.test(gw.out), '결재 문서를 열면 투명도를 잠시 100%');
  await pg.click('#docDlg .x');
  await sleep(300);
  ok(/창 명령: talpha \n/.test(gw.out), '문서를 닫으면 투명도를 되돌린다');
  await pg.evaluate(() => { window.__cal.S.desktop = false; });
  await pg.click('.chip.wait[data-doc="101"]');
  await pg.click('#dOpen');
  await sleep(200);
  ok(/열기: http:\/\/127\.0\.0\.1:3998\/approval\?doc=101/.test(gw.out), '「포털에서 결재하기」 → 평소 브라우저로 결재 화면');

  //  🔌 화면이 요청을 그만둬도(문서 창 닫기) · 요청 하나가 실패해도 「포털 끊김」 이 되지 않는다
  const ac = new AbortController();
  fetch(G + '/api/appr/777/print', { signal: ac.signal }).catch(() => {});
  await sleep(300); ac.abort(); await sleep(500);
  ok(!!(await (await fetch(G + '/__cal/state')).json()).portal, '요청을 중간에 그만둬도 포털이 끊긴 것으로 치지 않는다');
  const r778 = await fetch(G + '/api/appr/778/print');
  const t778 = await r778.text();
  ok(r778.status === 502 && t778.includes('다시 시도') && !!(await (await fetch(G + '/__cal/state')).json()).portal, '문서 하나가 실패해도 끊김이 아니고, 종이 대신 「다시 시도」 안내');
  ok(!(await pg.$('#banner.off')), '달력에 「연결되지 않았습니다」 가 뜨지 않는다');

  //  📅 회사 일정 등록
  const t = new Date(), td = ymd(t);
  await pg.click('#addBtn');
  await pg.fill('#fTitle', '월간 안전 회의');
  await pg.fill('#fTime', '14:00');
  await pg.fill('#fPlace', '2층 회의실');
  await pg.click('#fColors span[data-c="#d93025"]');
  await pg.click('#evSave');
  await pg.waitForSelector('#evDlg', { state: 'hidden' });
  await pg.waitForSelector(`.cell[data-d="${td}"] .chip.co`);
  ok(true, '회사 일정을 올리면 오늘 칸에 나온다');
  //  내 일정(여러 날)
  await pg.click(`.cell[data-d="${td}"] .add`);
  await pg.fill('#fTitle', '연차');
  await pg.click('label:has(input[name=kind][value=private])');
  const end = new Date(t); end.setDate(end.getDate() + 2);
  await pg.fill('#fEnd', ymd(end));
  await pg.click('#evSave');
  await pg.waitForSelector('#evDlg', { state: 'hidden' });
  await pg.waitForSelector('.chip.pv', { state: 'attached', timeout: 5000 }).catch(() => {});
  ok((await pg.$$('.chip.pv')).length >= 1, '내 일정(여러 날)도 나온다');
  //  잘못된 값
  await pg.click('#addBtn'); await pg.click('#evSave');
  ok((await pg.textContent('#evErr')).includes('제목'), '제목 없이 저장하면 막는다');
  await pg.click('#evDlg [data-close]');

  //  다른 직원(이사원)에게는 회사 일정만 보인다 — 포털에 바로 묻는다
  const lg = await fetch(P + '/login', { method: 'POST', redirect: 'manual', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: 'username=lee&password=1234' });
  const ck = lg.headers.get('set-cookie').split(';')[0];
  const ev = await (await fetch(P + '/api/cal/events?from=2000-01-01&to=2100-01-01', { headers: { Cookie: ck } })).json();
  ok(ev.events.length === 1 && ev.events[0].title === '월간 안전 회의' && ev.events[0].ownerName === '김부장' && !ev.events[0].editable, '이사원: 회사 일정만 보이고 고칠 수 없다 ' + JSON.stringify(ev.events.map((e) => [e.title, e.kind, e.ownerName, e.editable])));
  const del = await fetch(P + '/api/cal/events/' + ev.events[0].id, { method: 'DELETE', headers: { Cookie: ck } });
  ok(del.status === 403, '남의 회사 일정은 못 지운다');

  //  일정 고치기
  await pg.click(`.cell[data-d="${td}"] .chip.co`);
  await pg.fill('#fTitle', '월간 안전 회의 (변경)');
  await pg.click('#evSave');
  await pg.waitForSelector('#evDlg', { state: 'hidden' });
  ok((await pg.textContent(`.cell[data-d="${td}"]`)).includes('(변경)'), '일정을 고친다');

  //  메모(이 PC)
  const box = await (await pg.$(`.cell[data-d="${td}"]`)).boundingBox();
  await pg.mouse.dblclick(box.x + box.width - 8, box.y + box.height - 8);
  await pg.waitForSelector('textarea[data-memo]');
  await pg.keyboard.type('거래처 전화하기');
  await pg.click('#ym');
  await sleep(800);
  const data = await (await fetch(G + '/__cal/data')).json();
  ok(data.notes && data.notes[td] && data.notes[td].t === '거래처 전화하기', '날짜 메모가 이 PC 에 저장된다');

  //  새 결재 차례 → 다시 알림
  await fetch(P + '/__test/wait', { method: 'POST' });
  await pg.evaluate(() => window.__cal.poll());
  await pg.waitForSelector('#alertDlg.on', { timeout: 5000 });
  ok((await pg.textContent('#aBig')).includes('2건') && !(await pg.textContent('#aList')).includes('업무일지'), '새 결재 문서가 오면 다시 크게 뜬다(내 차례 아닌 것은 빼고)');
  await pg.screenshot({ path: path.join(SHOT, '3-new-wait.png') });
  await pg.click('#aLater');

  //  🔴 휴일 자동 — 포털이 공공데이터포털에서 받아 온 것
  const ph = await pg.evaluate(() => window.__cal.holidays(2026));
  ok(ph['2026-11-06'] === '임시공휴일', '포털에서 받아 온 휴일(임시공휴일)을 쓴다 ' + JSON.stringify(ph).slice(0, 120));
  const ph27 = await pg.evaluate(() => window.__cal.holidays(2027));
  ok(ph27['2027-02-07'] === '설날', '포털에 그해 휴일이 없으면 스스로 계산한 것을 쓴다');

  //  🔴 회사 휴무일 — 「휴일로 표시」한 회사 일정은 빨간 날
  const hd = new Date(t); hd.setDate(hd.getDate() + 5);
  await pg.click('#addBtn');
  await pg.fill('#fTitle', '창립기념일');
  await pg.fill('#fStart', ymd(hd)); await pg.fill('#fEnd', ymd(hd));
  await pg.check('#fHol');
  await pg.click('#evSave');
  await pg.waitForSelector('#evDlg', { state: 'hidden' });
  if (hd.getMonth() !== t.getMonth()) await pg.click('#next');
  await pg.waitForSelector(`.cell.hol[data-d="${ymd(hd)}"] .hn`);
  ok((await pg.textContent(`.cell[data-d="${ymd(hd)}"] .hn`)).includes('창립기념일'), '회사 휴무일이 빨간 날로 표시된다');
  if (hd.getMonth() !== t.getMonth()) await pg.click('#prev');

  //  공휴일
  const hol = await pg.evaluate(() => { var c = window.__cal; c.PH[2026] = null; return c.holidays(2026); });
  ok(hol['2026-02-17'] === '설날' && hol['2026-03-02'] === '대체공휴일' && hol['2026-05-25'] === '대체공휴일' && !hol['2026-09-28'] && hol['2026-10-05'] === '대체공휴일' && hol['2026-08-17'] === '대체공휴일', '2026 공휴일·대체공휴일 ' + JSON.stringify(hol));
  const h25 = await pg.evaluate(() => window.__cal.holidays(2025));
  ok(h25['2025-05-06'] === '대체공휴일' && h25['2025-10-08'] === '대체공휴일' && h25['2025-03-03'] === '대체공휴일' && !h25['2025-05-07'], '2025 대체공휴일 ' + JSON.stringify(h25));

  await pg.screenshot({ path: path.join(SHOT, '1-calendar.png') });
  await pg.click('#setBtn'); await pg.selectOption('#sTheme', 'dark'); await pg.click('#sSave');
  await pg.screenshot({ path: path.join(SHOT, '4-dark.png') });

  //  ════ DesktopCal 기능 ════
  await pg.evaluate(() => { window.print = () => { window.__printed = (window.__printed || 0) + 1; }; });
  //  만년 음력 · 24절기
  const lu = await pg.evaluate(() => window.__cal.lunarOf('2026-02-17'));
  ok(lu && lu.m === 1 && lu.d === 1, '만년 음력: 2026-02-17 = 음력 1.1');
  ok(await pg.evaluate(() => window.__cal.termsOf(2026)['2026-02-04'] === '입춘' && window.__cal.termsOf(2026)['2026-12-22'] === '동지'), '24절기(입춘·동지)');
  ok(await pg.evaluate(() => window.__cal.solarOfLunar(2040, 1, 1)) === '2040-02-12', '표가 없는 해(2040)도 설날을 음력으로 계산');
  await pg.click('#setBtn'); await pg.click('#setTabs [data-tab=cal]'); await pg.check('#sTerms'); await pg.check('#sObs'); await pg.click('#sSave');
  //  이번 달의 절기 하나(오늘 날짜 기준 — 날짜를 박아 두면 달이 바뀌면 깨진다)
  const tm0 = await pg.evaluate(() => { const t = new Date(), y = t.getFullYear(), m = ('0' + (t.getMonth() + 1)).slice(-2), T = window.__cal.termsOf(y); const k = Object.keys(T).find((d) => d.slice(0, 7) === y + '-' + m); return [k, T[k]]; });
  ok((await pg.textContent('.cell[data-d="' + tm0[0] + '"] .tm')) === tm0[1], '달력 칸에 절기(' + tm0[1] + ')가 보인다');
  ok(/^\d+\.\d+$/.test((await pg.textContent('.cell[data-d="' + ymd(new Date()) + '"] .lu')) || ''), '달력 칸에 음력이 보인다');

  //  메모 칸 배경색(중요한 날)
  await pg.dblclick(`.cell[data-d="${td}"] .dn`);
  await pg.waitForSelector('textarea[data-memo]');
  await pg.click('[data-mbg="#ffe3e3"]');
  await pg.click('#ym'); await sleep(500);
  ok(((await (await fetch(G + '/__cal/data')).json()).notes[td] || {}).bg === '#ffe3e3', '중요한 날 칸 배경색');

  //  할 일
  await pg.fill('#todoIn', '견적서 보내기 11/20'); await pg.press('#todoIn', 'Enter');
  ok((await pg.textContent('#lTd')).includes('견적서 보내기') && (await pg.textContent('#lTd')).includes('11/20'), '할 일 목록(날짜 붙이기)');
  await pg.click('#lTd input[type=checkbox]');
  ok(await pg.$('#lTd .todo.done') !== null, '할 일 끝내기');

  //  음력 기념일 — 오늘의 음력 날짜로 넣으면 오늘 칸에 나온다
  const tl = await pg.evaluate((d) => window.__cal.lunarOf(d), td);
  await pg.click('#setBtn'); await pg.click('#setTabs [data-tab=anv]');
  await pg.fill('#aTitle', '어머니 생신');
  await pg.selectOption('#aM', String(tl.m).padStart(2, '0')); await pg.selectOption('#aD', String(tl.d).padStart(2, '0'));
  await pg.check('#aLunar'); await pg.click('#aAdd');
  ok((await pg.textContent('#anvList')).includes('어머니 생신'), '기념일 넣기');
  await pg.click('#setDlg .x');
  ok((await pg.textContent(`.cell[data-d="${td}"]`)).includes('어머니 생신'), '음력 기념일이 그날 칸에 나온다');

  //  반복 일정(매주) · 미리 알림(하루 전 — 23:59 일정이면 지금이 알림 범위 안)
  await pg.click(`.cell[data-d="${td}"] .add`);
  await pg.fill('#fTitle', '주간 생산 회의'); await pg.fill('#fTime', '23:59');
  await pg.selectOption('#fRepeat', 'weekly'); await pg.selectOption('#fRemind', '1440');
  await pg.click('#evSave'); await pg.waitForSelector('#evDlg', { state: 'hidden' });
  const nw = new Date(t); nw.setDate(nw.getDate() + 7);
  if (nw.getMonth() !== t.getMonth()) await pg.click('#next');
  ok((await pg.textContent(`.cell[data-d="${ymd(nw)}"]`)).includes('주간 생산 회의'), '매주 반복 일정이 다음 주에도 나온다');
  if (nw.getMonth() !== t.getMonth()) await pg.click('#prev');
  await pg.evaluate(() => { window.__cal.poll(); });
  await pg.waitForSelector('#alertDlg.on', { timeout: 30000 });
  ok((await pg.textContent('#aBig')).includes('곧 일정'), '⏰ 일정 미리 알림이 화면에 뜬다');
  await pg.click('#aLater');

  //  구글 → 달력 / 달력 → 구글(구독 주소)
  await pg.click('#setBtn'); await pg.click('#setTabs [data-tab=google]');
  await pg.fill('#gUrl', P + '/__google.ics'); await pg.click('#gSave');
  await pg.waitForFunction(() => /연결됨/.test(document.querySelector('#gState').textContent), null, { timeout: 8000 });
  const tm1 = new Date(t); tm1.setDate(tm1.getDate() + 1);
  await pg.click('#fMake');
  await pg.waitForFunction(() => document.querySelector('#fUrl').value.length > 10);
  const feed = await pg.inputValue('#fUrl');
  ok(feed.startsWith('https://work.example.com/api/cal/feed/'), '구글로 보낼 구독 주소를 만든다');
  const ics = await (await fetch(P + feed.replace('https://work.example.com', ''))).text();
  ok(ics.includes('BEGIN:VCALENDAR') && ics.includes('월간 안전 회의') && ics.includes('RRULE:FREQ=WEEKLY'), '구독 주소(.ics)에 회사 일정·반복이 들어 있다');
  await pg.click('#setDlg .x');
  if (tm1.getMonth() !== t.getMonth()) await pg.click('#next');
  ok((await pg.textContent(`.cell[data-d="${ymd(tm1)}"]`)).includes('10:00 G 치과 예약'), '구글 일정(시각 한국 시간)이 달력에 나온다');
  if (tm1.getMonth() !== t.getMonth()) await pg.click('#prev');

  //  🌫 투명도
  await pg.click('#setBtn');
  await pg.$eval('#sAlpha', (el) => { el.value = '70'; el.dispatchEvent(new Event('input')); });
  await sleep(300);
  ok(/창 명령: alpha 70/.test(gw.out), '투명도 70% → 창에 바로');
  await pg.click('#setDlg .x');

  //  ↔ 크기 고르기 · 끌기(바탕화면 모드인 척)
  await pg.evaluate(() => { const S = window.__cal.S; S.desktop = true; S.pinned = true; window.__cal.draw(); });
  ok(await pg.isVisible('#rz .se') && await pg.isVisible('#alphaBox'), '크기 손잡이·머리줄 투명도 막대가 보인다');
  await pg.dispatchEvent('#rz .se', 'mousedown', { button: 0 });
  await pg.click('#setBtn'); await pg.selectOption('#sPos', 'left'); await pg.click('[data-size="80"]');
  await sleep(300);
  ok(/창 명령: drag 17/.test(gw.out) && /창 명령: size 80,left/.test(gw.out), '가장자리 끌기·크기 고르기 → 창에 바로');
  await pg.click('#setDlg .x');
  await pg.$eval('#alphaTop', (el) => { el.value = '60'; el.dispatchEvent(new Event('input')); });
  await sleep(300);
  ok(/창 명령: alpha 60/.test(gw.out), '머리줄 투명도 막대 → 창에 바로');
  await pg.evaluate(() => { const S = window.__cal.S; S.desktop = false; S.pinned = false; window.__cal.draw(); });

  //  🎨 색 바꾸기 · 🚀 시작프로그램
  await pg.evaluate(() => { window.__cal.S.desktop = true; });
  await pg.click('#setBtn');
  await pg.click('[data-preset="바다"]');
  ok((await pg.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--head').trim())) === '#0b4f7c', '색 묶음(바다) → 머리줄 색이 바뀐다');
  await pg.$eval('[data-ck="bg"]', (el) => { el.value = '#ffeecc'; el.dispatchEvent(new Event('input', { bubbles: true })); });
  ok((await pg.evaluate(() => getComputedStyle(document.body).backgroundColor)) === 'rgb(255, 238, 204)', '배경색을 직접 고른다');
  await sleep(500);
  ok(((await (await fetch(G + '/__cal/data')).json()).prefs.colors || {}).bg === '#ffeecc', '고른 색이 저장된다(동기화 대상)');
  await pg.click('#sColorReset');
  ok((await pg.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--head').trim())) === '#1b2a4a', '색 원래대로');
  await pg.uncheck('#sAuto'); await sleep(400);
  const ini = require('fs').readFileSync(BIN + '.ini', 'utf8');
  ok(/AUTOSTART=0/.test(ini), '시작프로그램 끄기 → 설정 파일에 AUTOSTART=0');
  await pg.check('#sAuto'); await sleep(400);
  ok(/AUTOSTART=1/.test(require('fs').readFileSync(BIN + '.ini', 'utf8')), '시작프로그램 켜기 → AUTOSTART=1');
  ok(await pg.isVisible('#sQuit'), '설정 창에 「달력 끄기」');
  await pg.click('#setDlg .x');
  ok(await pg.isVisible('#quitBtn'), '머리줄에 ⏻ 끄기 단추');
  await pg.evaluate(() => { window.__cal.S.desktop = false; window.__cal.draw(); });
  ok(!(await pg.isVisible('#quitBtn')), '포털 화면(폰)에는 끄기 단추가 없다');

  //  📝 메모장
  await pg.click('#padNew');
  await pg.waitForSelector('#padDlg.on');
  await pg.keyboard.type('거래처 연락처\n대한정밀 김과장 010-1234-5678');
  await pg.click('#padColors [data-padc="#fff3bf"]');
  await pg.check('#padPin');
  await pg.click('#padDlg .df [data-close]');
  ok((await pg.textContent('#lPad')).includes('📌 거래처 연락처') && (await pg.textContent('#lPad')).includes('대한정밀'), '메모장: 새 메모가 옆 칸에(첫 줄이 이름) ' + (await pg.textContent('#lPad')));
  await pg.click('#padNew'); await pg.click('#padDlg .x');
  ok((await pg.textContent('#nPad')) === '1', '메모장: 아무것도 안 적고 닫으면 버린다');
  await pg.click('#lPad [data-pad]');
  await pg.press('#padText', 'End'); await pg.keyboard.type(' (내선 21)');
  await pg.click('#padDlg .x'); await sleep(500);
  const md0 = (await (await fetch(G + '/__cal/data')).json()).memos || [];
  ok(md0.length === 1 && md0[0].t.endsWith('(내선 21)') && md0[0].c === '#fff3bf' && md0[0].pin === true, '메모장: 고친 것·색·고정이 저장된다');

  //  📌 날짜를 고르고 「＋ 일정」 → 그 날짜로 · 시작일을 바꾸면 끝나는 날도 따라간다
  await pg.click('#next');
  const nx = await pg.evaluate(() => { const c = document.querySelectorAll('.cell:not(.other)'); return c[14].getAttribute('data-d'); });
  await pg.click('.cell[data-d="' + nx + '"]', { position: { x: 20, y: 60 } });
  await pg.click('#addBtn');
  ok((await pg.inputValue('#fStart')) === nx && (await pg.inputValue('#fEnd')) === nx, '다른 달 날짜를 고르고 ＋ 일정 → 그 날짜로 열린다 (' + nx + ')');
  await pg.fill('#fEnd', ymd(new Date(new Date(nx + 'T00:00:00').getTime() + 2 * 86400000)));
  await pg.dispatchEvent('#fEnd', 'change');
  const nx2 = ymd(new Date(new Date(nx + 'T00:00:00').getTime() - 3 * 86400000));
  await pg.fill('#fStart', nx2); await pg.dispatchEvent('#fStart', 'change');
  ok((await pg.inputValue('#fEnd')) === ymd(new Date(new Date(nx2 + 'T00:00:00').getTime() + 2 * 86400000)), '시작일을 옮기면 끝나는 날도 같은 만큼(3일 일정 그대로)');
  await pg.click('#evDlg [data-close]');
  await pg.click('#prev');

  //  🔍 찾기
  await pg.fill('#q', '안전'); await pg.press('#q', 'Enter');
  await pg.waitForSelector('#viewDlg.on');
  ok(/🔍.*[1-9]/.test(await pg.textContent('#vTitle')), '찾기: ' + (await pg.textContent('#vTitle')));
  await pg.click('#viewDlg .x'); await pg.press('#q', 'Escape');

  //  🖨 인쇄
  await pg.click('#printBtn'); await pg.click('#pGo');
  await pg.waitForFunction(() => window.__printed >= 1, null, { timeout: 5000 });
  ok((await pg.$eval('#printArea', (e) => e.textContent)).includes('월간 안전 회의'), '인쇄(달력 모양)');

  //  📆 이번 주부터 4주 보기
  await pg.click('#setBtn'); await pg.selectOption('#sView', 'weeks'); await pg.selectOption('#sWeeks', '4'); await pg.click('#sSave');
  ok((await pg.$$('.cell')).length === 28, '이번 주부터 4주 보기');
  await pg.click('#setBtn'); await pg.selectOption('#sView', 'month'); await pg.click('#sSave');

  //  ☁ 클라우드 동기화 — PC 에서 적은 것이 포털에 올라가고, 폰(포털 /deskcal)에서 고친 것이 PC 로
  await sleep(1800);
  await pg.evaluate(() => window.__cal.syncNow());
  const lgk = await fetch(P + '/login', { method: 'POST', redirect: 'manual', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: 'username=kim&password=1234' });
  const ckk = lgk.headers.get('set-cookie').split(';')[0];
  const md = await (await fetch(P + '/api/cal/mydata', { headers: { Cookie: ckk } })).json();
  ok(md.rev > 0 && md.data.notes[td] && md.data.notes[td].t === '거래처 전화하기' && md.data.todos.length === 1 && md.data.annivs.length === 1 && (md.data.memos || []).length === 1, '☁ 메모·할 일·기념일·메모장이 포털에 올라갔다 (판 ' + md.rev + ')');
  const ph2 = await br.newPage({ viewport: { width: 390, height: 844 } });
  ph2.on('pageerror', (e) => errs.push('폰: ' + e.message));
  await ph2.goto(P + '/deskcal');
  await ph2.fill('#u', 'kim'); await ph2.fill('#p', '1234'); await ph2.click('#go');
  await ph2.waitForURL(P + '/deskcal');
  await ph2.waitForSelector(`.cell[data-d="${td}"] .memo`, { state: "attached" });
  ok((await ph2.textContent(`.cell[data-d="${td}"] .memo`)) === '거래처 전화하기', '📱 폰(포털 /deskcal)에서 PC 메모가 보인다');
  await ph2.screenshot({ path: path.join(SHOT, '5-phone.png') });
  const d2 = ymd(new Date(t.getFullYear(), t.getMonth(), t.getDate() === 1 ? 2 : 1));
  await sleep(1500); for (let i = 0; i < 3 && await ph2.$('#alertDlg.on'); i++) { await ph2.click('#aLater'); await sleep(300); }
  await ph2.dblclick(`.cell[data-d="${d2}"] .dn`);
  await ph2.keyboard.type('폰에서 적음');
  await ph2.click('#ym');
  await sleep(2500);
  await pg.evaluate(() => window.__cal.syncNow());
  await pg.waitForSelector(`.cell[data-d="${d2}"] .memo`, { timeout: 5000 });
  ok((await pg.textContent(`.cell[data-d="${d2}"] .memo`)) === '폰에서 적음', '☁ 폰에서 적은 메모가 PC 달력에 들어온다');
  //  🕘 되돌리기
  await pg.click('#setBtn'); await pg.click('#setTabs [data-tab=sync]'); await pg.click('#histBtn');
  await pg.waitForSelector('[data-rb]');
  const revBefore = await pg.evaluate(() => window.__cal.DATA().rev);
  await pg.click('[data-rb]');
  await pg.waitForFunction((r) => window.__cal.DATA().rev > r, revBefore, { timeout: 5000 });
  ok(await pg.$(`.cell[data-d="${d2}"] .memo`) === null, '🕘 지난 판으로 되돌리면 폰 메모 전 상태로');
  await pg.click('#setDlg .x').catch(() => {});
  await pg.screenshot({ path: path.join(SHOT, '6-full.png') });

  //  🔑 30일 자동 로그인 — 포털 세션이 끝나도 저장해 둔 로그인으로 조용히 다시 들어간다
  let st = await (await fetch(G + '/__cal/state')).json();
  ok(st.autoLoginUser === 'kim' && st.autoLoginDays === 30, '한 번 로그인하면 30일 자동 로그인이 켜진다 (' + st.autoLoginUser + ' · ' + st.autoLoginDays + '일)');
  await fetch(P + '/__test/expire', { method: 'POST' });
  const n0 = (await (await fetch(P + '/__test/logins')).json()).logins;
  r = await fetch(G + '/api/apprdoc/list');
  const n1 = (await (await fetch(P + '/__test/logins')).json()).logins;
  ok(r.status === 200 && n1 === n0 + 1, '포털 세션이 끝나도 저절로 다시 로그인해 받는다 (' + r.status + ' · 로그인 ' + (n1 - n0) + '번)');
  await pg.evaluate(() => window.__cal.poll()); await sleep(1500);
  ok(!(await pg.$('#banner.login')), '로그인 안내가 뜨지 않는다');
  //  30일이 지나면 지운다 → 다시 로그인해야
  const alf = path.join(tmp, 'local', 'HanilCal', 'autologin.dat');
  const al = JSON.parse(fs.readFileSync(alf, 'utf8')); al.at = new Date(Date.now() - 31 * 86400000).toISOString(); fs.writeFileSync(alf, JSON.stringify(al));
  await fetch(P + '/__test/expire', { method: 'POST' });
  r = await fetch(G + '/api/apprdoc/list');
  st = await (await fetch(G + '/__cal/state')).json();
  ok(r.status === 401 && !st.autoLoginUser && !fs.existsSync(alf), '30일이 지나면 자동 로그인을 지우고 다시 로그인하게 한다');
  //  다시 손으로 로그인 → 또 30일
  await pg.goto(G + '/'); await pg.fill('#u', 'kim'); await pg.fill('#p', '1234'); await pg.click('#go'); await pg.waitForURL(G + '/cal');
  st = await (await fetch(G + '/__cal/state')).json();
  ok(st.autoLoginUser === 'kim' && st.autoLoginDays === 30, '다시 로그인하면 또 30일');
  if (await pg.$('#alertDlg.on')) await pg.click('#aLater');

  //  📅 공용 일정 — 포털 달력 주소를 모두(+전체 보기) 읽어 합친다
  const dc = await (await fetch(G + '/__cal/discover?run=1')).json();
  ok((dc.apis || []).some((a) => a.path === '/api/schedule/company') && (dc.apis || []).some((a) => a.path === '/api/schedule/list' && a.extra), '포털 달력 주소를 모두 찾는다: ' + (dc.apis || []).map((a) => a.path + (a.extra ? '(+전체)' : '')).join(', '));
  await pg.reload(); await sleep(2500);
  if (await pg.$('#alertDlg.on')) await pg.click('#aLater');
  const pcs = await pg.evaluate(() => window.__cal.S.pcEvents.map((e) => e.title));
  ok(pcs.includes('전사 송년회') && pcs.includes('공장 정기 설비 휴무') && pcs.includes('협력사 방문 (대한정밀)'), '공용 일정까지 달력에 나온다: ' + pcs.join(' · '));

  //  📅 개인·공통 목록이 한 응답에 따로 · 다른 날짜 칸 이름 · 기본 개수 제한 — 모두 읽는다
  const pc2 = await pg.evaluate(() => window.__cal.S.pcEvents.map((e) => e.title + (e.common ? '[공통]' : '')));
  ok(pc2.includes('김부장 거래처 미팅') && pc2.includes('전사 안전교육[공통]') && pc2.includes('연말 대청소[공통]'), '개인 일정 + 회사 공통 일정(목록 둘 · 칸 이름 달라도 · 개수 제한 넘어) 모두: ' + pc2.join(' · '));
  await pg.click('#setBtn'); await pg.click('#setTabs [data-tab=cal]');
  const pcLogTxt = await pg.textContent('#pcLog');
  ok(/\[common\]: 받은 2 · 올림 2/.test(pcLogTxt) && /\[mine\]: 받은 1 · 올림 1/.test(pcLogTxt), '설정에 「받은 · 올림」 진단이 보인다');
  await pg.click('#setDlg .x');

  //  ════ 🗓 주간·하루·목록 보기 · 🏷 분류 · 📝 노션식 페이지 · ☑ 할 일 표 ════
  if (await pg.$('#alertDlg.on')) await pg.click('#aLater');
  await pg.click('[data-vw="week"]');
  await pg.waitForSelector('#tview .tvc');
  ok((await pg.$$('#tview .tvc')).length === 7 && !(await pg.isVisible('#grid')), '주간 보기: 7일 시간표');
  const tev = await pg.$eval(`.tvc[data-d="${td}"]`, (c) => { const b = [...c.querySelectorAll('.tev')].find((x) => /월간 안전 회의/.test(x.textContent)); return b ? b.style.top : ''; });
  ok(tev === (14 * 40) + 'px', '시각이 있는 일정은 그 시간 칸에(14:00 → ' + tev + ')');
  await pg.click(`[data-slot="${td}|9"]`);
  await pg.waitForSelector('#evDlg.on');
  ok((await pg.inputValue('#fTime')) === '09:00' && (await pg.inputValue('#fEndTime')) === '10:00' && (await pg.inputValue('#fStart')) === td, '빈 시간 칸을 누르면 그 날·그 시각으로 일정 등록');
  await pg.click('#evDlg [data-close]');
  await pg.click('[data-vw="day"]');
  ok((await pg.$$('#tview .tvc')).length === 1 && /일 \(/.test(await pg.textContent('#ym')), '하루 보기: ' + (await pg.textContent('#ym')));
  await pg.click('[data-vw="list"]');
  await pg.waitForSelector('#tview .lv');
  const lv = await pg.textContent('#tview .lv');
  ok(lv.includes('월간 안전 회의') && lv.includes('오늘'), '일정 목록 보기(오늘부터 날짜별)');
  //  🏷 분류 — 회사 일정 숨기기
  await pg.click('#catBtn');
  await pg.click('#fbar [data-cat="co"]');
  ok(!(await pg.textContent('#tview .lv')).includes('월간 안전 회의') && /1 숨김/.test(await pg.textContent('#catBtn')), '분류에서 회사 일정을 끄면 안 보인다');
  await pg.click('#fbar [data-cat="*"]');
  ok((await pg.textContent('#tview .lv')).includes('월간 안전 회의'), '「모두 보기」 로 되돌림');
  await pg.click('#catBtn');
  await pg.click('[data-vw="month"]');
  ok(await pg.isVisible('#grid'), '월 보기로 돌아온다');

  //  📝 노션식 페이지 — 단축 입력 · / 메뉴 · 체크리스트
  await pg.click('#padNew');
  await pg.waitForSelector('#padDlg.on');
  await pg.keyboard.type('# 회의 정리');
  await pg.keyboard.press('Enter');
  await pg.keyboard.press('Enter');
  await pg.keyboard.type('[] 자료 준비');
  await pg.keyboard.press('Enter');
  await pg.keyboard.type('견적 확인');
  await pg.keyboard.press('Enter');
  await pg.keyboard.press('Enter');
  await pg.keyboard.type('/');
  ok(await pg.isVisible('#slash'), '「/」 를 치면 블록 메뉴');
  await pg.keyboard.type('중간');
  await pg.keyboard.press('Enter');
  await pg.keyboard.type('다음 할 일');
  await pg.click('.ped .ck input');
  await sleep(400);
  const pgm = await pg.evaluate(() => { const D = window.__cal.DATA(); return D.memos.find((m) => /회의 정리/.test(m.t)); });
  ok(pgm && /<h1>회의 정리<\/h1>/.test(pgm.h) && (pgm.h.match(/class="ck/g) || []).length === 2 && /<h2>다음 할 일<\/h2>/.test(pgm.h), '「# 」→제목 · 「[] 」→체크(Enter 로 다음 줄) · /중간 → 중간 제목');
  ok(/checked/.test(pgm.h) && pgm.t.split('\n')[0] === '회의 정리', '체크를 누르면 저장 · 첫 줄이 이름');
  //  목록을 끝낸 다음 줄의 「[] 」 도 체크로(크롬이 목록을 한 겹 더 감싸는 경우)
  await pg.click('#padText h2'); await pg.keyboard.press('End'); await pg.keyboard.press('Enter');
  await pg.keyboard.type('- 첫째'); await pg.keyboard.press('Enter'); await pg.keyboard.press('Enter');
  await pg.keyboard.type('[] 목록 다음 체크');
  await sleep(300);
  const pgh2 = await pg.evaluate(() => window.__cal.DATA().memos.find((m) => /회의 정리/.test(m.t)).h);
  ok(/<li>첫째<\/li>/.test(pgh2) && /class="ck"><input type="checkbox"><span>[^<]*목록 다음 체크/.test(pgh2), '목록 다음 줄의 「[] 」 도 체크로');
  await pg.fill('#padDate', td); await pg.dispatchEvent('#padDate', 'change');
  await pg.click('#padDlg .x');
  ok(await pg.$(`.cell[data-d="${td}"] .chip.pg`) !== null || (await pg.$$eval(`.cell[data-d="${td}"] .chip.pg`, (a) => a.length)) > 0, '날짜에 연결한 페이지가 달력 칸에 📝 로');
  //  일정 → 회의록 페이지
  const noAlert = async () => { await sleep(200); if (await pg.$('#alertDlg.on')) await pg.click('#aLater'); };
  await noAlert();
  await pg.click('[data-vw="list"]');
  await pg.click('.lv .chip[data-ev]:has-text("월간 안전 회의")');
  await pg.waitForSelector('#evDlg.on');
  await pg.click('#evPages [data-newpage]');
  await pg.waitForSelector('#padDlg.on');
  const mt = await pg.textContent('#padText h1');
  const evm = await pg.evaluate(() => window.__cal.DATA().memos.find((m) => m.ev));
  ok(/회의록 — 월간 안전 회의/.test(mt) && evm && evm.date === td, '일정에서 「회의록 페이지」 → 일정·날짜에 붙은 페이지'.replace('window_td()', ''));
  await pg.click('#padDlg .x');
  await noAlert();
  await pg.click('.lv .chip[data-ev]:has-text("월간 안전 회의")');
  await pg.waitForSelector('#evDlg.on');
  ok((await pg.textContent('#evPages')).includes('회의록 — 월간 안전 회의'), '다시 열면 그 일정의 페이지가 보인다');
  await pg.click('#evDlg [data-close]');
  ok((await pg.textContent('#tview .lv')).includes('회의록 — 월간 안전 회의'), '목록 보기에도 그 날의 페이지가 📝 로');
  await pg.click('[data-vw="month"]');

  //  ☑ 할 일 표
  await noAlert();
  await pg.click('#tdTable');
  await pg.waitForSelector('#tdDlg.on');
  await pg.click('#tdAdd');
  await pg.keyboard.type('견적 검토');
  const tid = await pg.$eval('#tdTbl [data-tid]', (r) => r.getAttribute('data-tid'));
  await pg.selectOption(`#tdTbl [data-tid="${tid}"] [data-f="status"]`, '하는 중');
  await pg.fill(`#tdTbl [data-tid="${tid}"] [data-f="tags"]`, 'A사, 견적'); await pg.dispatchEvent(`#tdTbl [data-tid="${tid}"] [data-f="tags"]`, 'change');
  await pg.fill(`#tdTbl [data-tid="${tid}"] [data-f="due"]`, td); await pg.dispatchEvent(`#tdTbl [data-tid="${tid}"] [data-f="due"]`, 'change');
  const tdx = await pg.evaluate((id) => window.__cal.DATA().todos.find((x) => x.id === id), tid);
  ok(tdx && tdx.t === '견적 검토' && tdx.status === '하는 중' && tdx.tags.join('|') === 'A사|견적' && tdx.due === td, '할 일 표: 이름·상태·태그·마감일을 칸에서 바로');
  await sleep(100);
  await pg.selectOption('#tdFt', 'A사');
  await sleep(100);
  ok((await pg.$$('#tdTbl [data-tid]')).length === 1, '태그로 거르기');
  await pg.selectOption('#tdFt', '');
  await sleep(100);
  await pg.click('#tdTbl [data-sort="t"]');
  ok(/할 일 ▲/.test(await pg.textContent('#tdTbl tr')), '머리글을 눌러 정렬');
  await pg.click(`#tdTbl [data-tid="${tid}"] [data-f="done"]`);
  await sleep(100);
  ok((await pg.evaluate((id) => window.__cal.DATA().todos.find((x) => x.id === id).status, tid)) === '끝', '체크하면 상태가 「끝」');
  for (const n of ['금형 수리 요청', '연말 재고 조사']) { await pg.click('#tdAdd'); await pg.keyboard.type(n); }
  await sleep(200);
  const tnames = await pg.evaluate(() => window.__cal.DATA().todos.map((x) => x.t));
  ok(tnames.includes('금형 수리 요청') && tnames.includes('연말 재고 조사'), '「＋ 새 할 일」 을 연달아 눌러도 적던 글자가 잘리지 않는다: ' + tnames.join(', '));
  await pg.click('#tdAdd');
  await pg.click('#tdDlg .x');
  ok(!(await pg.evaluate(() => window.__cal.DATA().todos.some((x) => !String(x.t || '').trim()))), '이름 없이 남은 줄은 닫을 때 버린다');

  //  ════ 💬 직원 메시지 · 📱 문자 — 포털 화면을 달력 안 틀에 ════
  await noAlert();
  const mp = await (await fetch(G + '/__cal/msgpages?run=1')).json();
  ok(mp.chat === '/chat' && mp.sms === '/tools/sms', '메신저·문자 화면을 스스로 찾음: ' + mp.chat + ' · ' + mp.sms);
  ok(mp.writes.includes('/api/chat/') && mp.writes.includes('/api/sms/') && !mp.writes.some((w) => /users|admin|appr/.test(w)), '쓰기는 메시지·문자 API 만 연다: ' + mp.writes.join(' '));
  await pg.evaluate(() => window.__cal.poll()); await sleep(1500); await noAlert();
  ok((await pg.textContent('#lChat')).includes('박대리') && (await pg.textContent('#nChat')) === '2', '옆 칸 💬 메시지: 방 목록 · 안 읽은 수');
  await pg.click('#lChat [data-chan="7"]');
  await pg.waitForSelector('#msgDlg.on');
  const mf = () => pg.frame({ url: /\/chat$/ });
  for (let i = 0; i < 40 && !(mf() && (await mf().textContent('#cur').catch(() => '')) === '방 7'); i++) await sleep(150);
  ok(mf() && (await mf().textContent('#cur')) === '방 7', '방을 누르면 달력 안 메신저가 그 방으로(X-Frame-Options 떼고)');
  ok((await mf().textContent('#me')) === '김부장', '메신저 화면이 부르는 읽기(/api/me)는 통과');
  await mf().fill('#msg', '달력에서 보낸 메시지'); await mf().click('#send'); await sleep(500);
  let sent = await (await fetch(P + '/__test/sent')).json();
  ok(sent.chat.some((m) => m.text === '달력에서 보낸 메시지' && String(m.cid) === '7' && m.from === '김부장'), '메신저로 보내기(포털 세션으로)');
  const danger = await mf().evaluate(() => fetch('/api/admin/danger', { method: 'POST' }).then((r) => r.status));
  ok(danger === 403, '메신저 화면이라도 메시지·문자 밖 쓰기는 막는다(' + danger + ')');
  await mf().click('#adm');
  await sleep(600);
  ok(/달력 안에서 열 수 없습니다/.test(await pg.frameLocator('#mFrame').locator('body').textContent()), '틀 안에서 다른 포털 화면으로 가면 「포털에서 열기」 안내');
  await pg.click('#msgDlg .x');
  //  일정 → 📱 문자로 알리기 — 글이 문자 화면 입력칸에 들어간다
  await pg.click('[data-vw="list"]');
  await pg.click('.lv .chip[data-ev]:has-text("월간 안전 회의")');
  await pg.waitForSelector('#evDlg.on');
  await pg.click('#evPages [data-share="sms"]');
  await pg.waitForSelector('#msgDlg.on');
  const sf = () => pg.frame({ url: /\/tools\/sms$/ });
  for (let i = 0; i < 40 && !(sf() && /월간 안전 회의/.test(await sf().inputValue('#smsText').catch(() => ''))); i++) await sleep(150);
  const smsTxt = sf() ? await sf().inputValue('#smsText') : '';
  ok(/^\[일정\] 월간 안전 회의/.test(smsTxt) && smsTxt.includes('14:00'), '일정 「📱 문자로」 → 문자 화면에 글이 들어감: ' + smsTxt.split('\n').join(' / '));
  for (let i = 0; i < 20 && !(await sf().inputValue('#to')); i++) await sleep(100);
  await sf().click('#smsSend'); await sleep(500);
  sent = await (await fetch(P + '/__test/sent')).json();
  ok(sent.sms.some((m) => m.to === '010-1111-2222' && /월간 안전 회의/.test(m.text)) && (await sf().textContent('#res')) === '보냄', '문자 보내기(포털 문자 API · 사람 목록 읽기도)');
  await pg.click('#msgDlg .x');
  await pg.click('[data-vw="month"]');
  //  ⚠ 다른 웹사이트가 몰래 보내는 쓰기 · 다른 이름으로 부르기는 막는다
  const http = require('http');
  const raw = (opt, body) => new Promise((r) => { const q = http.request(Object.assign({ host: '127.0.0.1', port: GP }, opt), (s2) => { s2.resume(); r(s2.statusCode); }); q.on('error', () => r(0)); q.end(body || ''); });
  ok(await raw({ method: 'POST', path: '/api/sms/send', headers: { Origin: 'http://evil.example', 'Content-Type': 'application/json' } }, '{"to":"1","text":"x"}') === 403, '다른 사이트(Origin)에서 온 쓰기는 403');
  ok(await raw({ method: 'POST', path: '/api/cal/events', headers: { 'Sec-Fetch-Site': 'cross-site', 'Content-Type': 'application/json' } }, '{}') === 403, '다른 사이트(Sec-Fetch-Site)에서 온 일정 쓰기도 403');
  ok(await raw({ method: 'GET', path: '/api/chat/channels', headers: { Host: 'evil.example:' + GP } }) === 403, '다른 이름(Host)으로 부르면 403');
  sent = await (await fetch(P + '/__test/sent')).json();
  ok(!sent.sms.some((m) => m.to === '1'), '막힌 문자는 포털에 가지 않았다');
  const badAddr = await (await fetch(G + '/__cal/msgpages', { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: 'sms=/api/admin/danger' })).status;
  ok(badAddr === 400, '문자 화면 주소로 API 를 넣으면 거절');

  //  🌫 투명할 때 날짜·글자는 진하게
  await pg.evaluate(() => { window.__cal.S.desktop = true; window.__cal.draw(); });
  await pg.$eval('#alphaTop', (el) => { el.value = '60'; el.dispatchEvent(new Event('input')); });
  const fw = await pg.evaluate(() => getComputedStyle(document.querySelector('.cell .dn')).fontWeight);
  ok(await pg.evaluate(() => document.body.classList.contains('glass')) && fw === '900', '투명도를 낮추면 날짜를 따로 진하게 (굵기 ' + fw + ')');
  await pg.$eval('#alphaTop', (el) => { el.value = '100'; el.dispatchEvent(new Event('input')); });
  ok(!(await pg.evaluate(() => document.body.classList.contains('glass'))), '투명도 100% 면 원래대로');
  await pg.evaluate(() => { window.__cal.S.desktop = false; window.__cal.draw(); });

  //  ⏻ 끄기 단추 → 프로그램이 끝난다
  await pg.evaluate(() => { window.__cal.S.desktop = true; window.__cal.draw(); });
  await pg.click('#quitBtn');
  await sleep(800);
  ok(gw.exitCode !== null || gw.signalCode !== null, '⏻ 끄기를 누르면 프로그램이 끝난다');
  //  껐다 켜도 로그인이 이어진다(세션을 보관)
  gw.kill(); await sleep(400);
  run(BIN, ['--url=' + P, '--port=' + GP], { LOCALAPPDATA: path.join(tmp, 'local') });
  await waitUp(G + '/__cal/ping');
  r = await fetch(G + '/api/apprdoc/list');
  ok(r.status === 200, '다시 켜도 로그인이 남아 있다');
  await fetch(G + '/__cal/logout', { method: 'POST' });
  r = await fetch(G + '/api/apprdoc/list');
  ok(r.status === 401, '로그아웃하면 다시 로그인해야 한다');
  ok(errs.length === 0, '화면 스크립트 오류 없음 ' + errs.join(' | '));
  await br.close();
  console.log(`\n✅ ${pass} · ❌ ${fail}   (화면: ${SHOT})`);
  procs.forEach((p) => p.kill());
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); procs.forEach((p) => { console.error(p.out.slice(-2000)); p.kill(); }); process.exit(1); });
