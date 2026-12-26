//  시험용 가짜 포털 — 로그인(폼) · 결재함 · 문서 인쇄 화면 · 오늘 할 일 · 쪽지함 + 진짜 calendar-route.js
//   PORT=3998 STORE=/tmp/x node fake-portal.js
//   /__test/wait  (POST) — 내 결재 차례 문서를 하나 더 넣는다(알림 시험)
'use strict';
const express = require('express'), session = require('express-session'), path = require('path');
const app = express();
app.use(session({ secret: 'check', resave: false, saveUninitialized: false }));
const USERS = { kim: { username: 'kim', name: '김부장', role: 'admin' }, lee: { username: 'lee', name: '이사원' } };
const today = new Date(), d = (n) => { const t = new Date(today); t.setDate(t.getDate() + n); return t.toISOString().slice(0, 10) + ' 09:30:00'; };
let waiting = [{ id: 101, title: '11월 자재 구매 품의', drafter_name: '박대리', created_at: d(-1), state: 'ing', kind_label: '구매품의' },
  { id: 201, title: '26.11.05 업무일지(관리부/임은혜)', drafter_name: '임은혜', created_at: d(0), state: 'ing' }];
const steps = {
  101: [{ role: '작성', name: '박대리', state: 'ok' }, { role: '결재', name: '김부장', state: '' }],
  201: [{ role: '작성', name: '임은혜', state: 'ok' }, { role: '검토', name: '이부장', state: '' }, { role: '결재', name: '김부장', state: '' }],
};
const myTurn = () => waiting.filter((x) => { const c = (steps[x.id] || []).find((s) => s.role !== '작성' && s.state !== 'ok'); return c && c.name === '김부장'; }).length;
const mine = [{ id: 90, title: '출장 신청 (창원)', drafter_name: '김부장', created_at: d(-3), state: 'ing' }];
const done = [{ id: 80, title: '10월 안전점검 결과', drafter_name: '김부장', created_at: d(-6), state: 'done' }];
let nextId = 102;

app.get('/', (req, res) => {
  if (req.session.user) return res.send('<!doctype html><meta charset=utf-8><body><h1>포털 첫 화면</h1><nav><a href="/chat">메신저</a> <a href="/tools/sms"><span>📱</span> 문자 보내기</a> <a href="/approval">결재</a></nav></body>');
  res.send(`<!doctype html><meta charset=utf-8><body><h1>한일 포털 로그인</h1>${req.query.err ? '<p id=err>' + req.query.err + '</p>' : ''}
<form method="post" action="/login">${req.query.next ? '<input type=hidden name=next value="' + req.query.next + '">' : ''}<input name=username id=u><input name=password id=p type=password><button id=go>로그인</button></form></body>`);
});
app.post('/login', express.urlencoded({ extended: false }), (req, res) => {
  const u = USERS[req.body.username];
  if (!u || req.body.password !== '1234') return res.redirect('/?err=' + encodeURIComponent('아이디 또는 비밀번호가 틀립니다'));
  req.session.user = u; logins++;
  res.redirect(req.body.next || '/');
});
app.get('/logout', (req, res) => { req.session.destroy(() => res.redirect('/')); });
app.get('/api/version', (req, res) => res.json({ version: '15.80.0' }));
const need = (req, res, next) => (req.session.user ? next() : res.status(401).json({ ok: false, error: 'login' }));
//  ⚠ 진짜 포털처럼 — 내 차례 문서는 waiting 이 아닌 다른 칸(todo)에, waiting 에는 앞사람 차례 문서
const isMine = (x) => { const c = (steps[x.id] || []).find((s) => s.role !== '작성' && s.state !== 'ok'); return c && c.name === '김부장'; };
app.get('/api/apprdoc/list', need, (req, res) => res.json({ todo: waiting.filter(isMine), waiting: waiting.filter((x) => !isMine(x)), mine, done }));
let extraN = 0;   //  포털이 센 수만 더 크게(달력이 문서를 다 못 찾는 경우 시험)
app.post('/__test/extra', (req, res) => { extraN = Number(req.query.n) || 0; res.json({ ok: true }); });
//  끊김 시험 — 777: 3초 늦게 답함(화면이 그만두기) · 778: 연결을 끊어 버림(포털은 살아 있음)
app.get('/api/appr/777/print', (req, res) => setTimeout(() => res.send('늦은 종이'), 3000));
app.get('/api/appr/778/print', (req, res) => req.socket.destroy());
app.get('/api/appr/:id/print', (req, res) => {
  if (!req.session.user) return res.redirect('/');
  res.set('X-Frame-Options', 'DENY').send(`<!doctype html><meta charset=utf-8><body style="font-family:sans-serif;padding:30px"><h2>결재 문서 #${req.params.id}</h2><table border=1 cellpadding=8><tr><td>기안</td><td>검토</td><td>승인</td></tr><tr><td>박대리</td><td>✓</td><td></td></tr></table><p>종이 화면입니다.</p></body>`);
});
app.post('/api/appr/:id/act', need, (req, res) => res.json({ ok: true }));
//  ⚠ 진짜 포털처럼 이름 없이 열쇠만 준다
//  ⚠ 진짜 포털처럼 결재 수(appr)는 없다 — 결재 차례는 문서의 my_turn 으로만 안다
app.get('/api/my-today', need, (req, res) => res.json({ items: [{ key: 'appr', label: '결재할 문서', n: myTurn() + extraN }, { key: 'po_overdue', n: 5 }, { key: 'mailbox', n: 269 }, { key: 'recon', n: 575 }] }));
app.get('/api/appr/:id(\\d+)', need, (req, res) => {
  const x = waiting.concat(mine, done).find((y) => y.id === +req.params.id);
  if (!x) return res.status(404).json({ ok: false });
  const c = (steps[x.id] || []).find((s) => s.role !== '작성' && s.state !== 'ok');
  res.json({ ok: true, doc: x, steps: steps[x.id] || [], body: '', my_turn: !!(c && c.name === req.session.user.name) });
});
//  🗓 포털에 원래 있는 달력 — 화면(/schedule)이 /api/schedule/list 를 부른다
app.get('/schedule', need, (req, res) => res.send('<html><body><div id=cal></div><script>fetch("/api/schedule/list?ym=" + ym).then(r=>r.json()); fetch("/api/schedule/company?ym=" + ym); fetch("/api/schedule/all")</script></body></html>'));
app.get('/m', need, (req, res) => res.send('<html><body><a href="/schedule">일정</a><a href="/approval">결재</a></body></html>'));
//  🔑 세션을 모두 끝낸다(포털 세션이 만료된 것처럼) · 몇 번 로그인했나
let logins = 0;
app.post('/__test/expire', (req, res) => req.sessionStore.clear(() => res.json({ ok: true })));
app.get('/__test/logins', (req, res) => res.json({ logins }));
//  📅 실제 포털에 있을 법한 모양 — 개인·공통 목록이 한 응답에 따로 · 다른 날짜 칸 이름 · 기본 1개만(개수를 크게 달라 해야 다)
const ymd8 = (n) => d(n).slice(0, 10).replace(/-/g, '');
app.get('/api/schedule/all', need, (req, res) => {
  const common = [{ idx: 1, subject: '전사 안전교육', start_dt: d(8).slice(0, 10) + ' 00:00:00', end_dt: d(9).slice(0, 10) + ' 00:00:00', gubun: 'COMPANY' },
    { idx: 2, subject: '연말 대청소', start_dt: d(9).slice(0, 10) + ' 00:00:00', gubun: 'COMPANY' }];
  const all = req.query.limit === '1000';
  res.json({ total: 3, data: { mine: [{ sch_id: 9, sch_title: '김부장 거래처 미팅', bgn_de: ymd8(7), end_de: ymd8(7), begin_time: '10:30' }], common: all ? common : common.slice(0, 1) } });
});
//  📅 공용 일정 — 화면(/schedule)이 부르는 두 번째 주소 · 같은 주소에 all=1 을 붙이면 공용까지
app.get('/api/schedule/company', need, (req, res) => res.json({ ok: true, rows: [{ seq: 31, subject: '공장 정기 설비 휴무', sdate: d(4).slice(0, 10), writer_name: '관리부' }] }));
app.get('/api/schedule/list', need, (req, res) => res.json({ ok: true, rows: [
  ...(req.query.all === '1' ? [{ seq: 30, subject: '전사 송년회', sdate: d(6).slice(0, 10), stime: '18:00', writer_name: '총무팀' }] : []),
  { seq: 7, subject: '협력사 방문 (대한정밀)', sdate: d(2).slice(0, 10), edate: d(2).slice(0, 10), stime: '15:00', writer_name: '총무팀' },
  { seq: 8, subject: '정기 설비 점검', sdate: d(3).slice(0, 10) + ' 00:00:00', edate: d(5).slice(0, 10) + ' 00:00:00', writer_name: '생산팀' }] }));
app.get('/api/deskmsg', need, (req, res) => res.json({ ok: true, n: 1, items: [
  { kind: 'dm', key: 'dm:7:55', title: '박대리', text: '견적서 보내드렸습니다', cid: 7 },
  { kind: 'notice', key: 'n:3', title: '공지', text: '11/14 소방 훈련', url: '/notice/3' }] }));
//  💬 메신저 · 📱 문자 — 진짜 포털처럼 화면이 스스로 API 를 부른다(틀에 못 넣게 X-Frame-Options 도)
const SENT = { chat: [], sms: [] };
const CH = [{ id: 7, name: '박대리', unread: 2, last_text: '견적서 보내드렸습니다' }, { id: 9, name: '생산팀', unread: 0, last_text: '내일 작업 순서' }];
app.get('/api/chat/channels', need, (req, res) => res.json({ channels: CH }));
app.get('/api/chat/msgs', need, (req, res) => res.json({ items: SENT.chat.filter((m) => String(m.cid) === String(req.query.cid)) }));
app.post('/api/chat/send', need, express.json(), (req, res) => { SENT.chat.push({ cid: req.body.cid, text: req.body.text, from: req.session.user.name }); res.json({ ok: true }); });
app.get('/api/me', need, (req, res) => res.json({ name: req.session.user.name }));
app.get('/api/users/list', need, (req, res) => res.json({ users: [{ name: '박대리', phone: '010-1111-2222' }, { name: '이과장', phone: '010-3333-4444' }] }));
app.post('/api/sms/send', need, express.json(), (req, res) => { SENT.sms.push({ to: req.body.to, text: req.body.text }); res.json({ ok: true, cost: 1 }); });
app.post('/api/admin/danger', need, (req, res) => res.json({ ok: true, danger: true }));
app.get('/__test/sent', (req, res) => res.json(SENT));
app.get('/js/chat.js', (req, res) => res.type('js').send(`var CHANS = [], CUR = null;
function selChan(id) { CUR = id; document.getElementById('cur').textContent = '방 ' + id; loadMsgs(); }
function loadMsgs() { if (CUR == null) return; return fetch('/api/chat/msgs?cid=' + CUR).then(function (r) { return r.json(); }).then(function (d) { document.getElementById('log').innerHTML = d.items.map(function (m) { return '<p>' + m.text + '</p>'; }).join(''); }); }
fetch('/api/chat/channels').then(function (r) { return r.json(); }).then(function (d) { CHANS = d.channels; document.getElementById('rooms').textContent = CHANS.map(function (c) { return c.name; }).join(','); });
fetch('/api/me').then(function (r) { return r.json(); }).then(function (d) { document.getElementById('me').textContent = d.name || ('X ' + JSON.stringify(d)); });
document.getElementById('send').onclick = function () { fetch('/api/chat/send', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ cid: CUR, text: document.getElementById('msg').value }) }).then(loadMsgs); };`));
app.get('/chat', (req, res) => {
  if (!req.session.user) return res.redirect('/');
  res.set('X-Frame-Options', 'DENY').send('<!doctype html><meta charset=utf-8><body><h2>메신저 <span id=me></span></h2><div id=rooms></div><div id=cur>방 없음</div><div id=log></div><textarea id=msg></textarea><button id=send>보내기</button> <a href="/admin/secret" id=adm>관리</a><script src="/js/chat.js"></script></body>');
});
app.get('/tools/sms', (req, res) => {
  if (!req.session.user) return res.redirect('/');
  res.set('X-Frame-Options', 'SAMEORIGIN').send(`<!doctype html><meta charset=utf-8><body><h2>문자 보내기</h2><select id=to></select><textarea id=smsText style="width:400px;height:120px"></textarea><button id=smsSend>보내기</button><div id=res></div>
<script>fetch('/api/users/list').then(r=>r.json()).then(d=>{document.getElementById('to').innerHTML=d.users.map(u=>'<option>'+u.phone+'</option>').join('')});
document.getElementById('smsSend').onclick=()=>fetch('/api/sms/send',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({to:document.getElementById('to').value,text:document.getElementById('smsText').value})}).then(r=>r.json()).then(d=>{document.getElementById('res').textContent=d.ok?'보냄':'실패'});</script></body>`);
});
app.get('/admin/secret', need, (req, res) => res.send('관리자 화면'));
app.post('/__test/wait', (req, res) => {
  waiting = waiting.concat([{ id: nextId, title: '긴급 외주 가공 품의 #' + nextId, drafter_name: '최과장', created_at: d(0), state: 'ing' }]);
  steps[nextId] = [{ role: '작성', name: '최과장', state: 'ok' }, { role: '결재', name: '김부장', state: '' }];
  nextId++;
  res.json({ ok: true, n: waiting.length });
});
//  가짜 구글 캘린더 비공개 주소(.ics)
app.get('/__google.ics', (req, res) => {
  const t = new Date(), ds = (n) => { const x = new Date(t); x.setDate(x.getDate() + n); return x.toISOString().slice(0, 10).replace(/-/g, ''); };
  res.type('text/calendar').send(['BEGIN:VCALENDAR', 'BEGIN:VEVENT', 'UID:g1', 'SUMMARY:치과 예약', 'DTSTART:' + ds(1) + 'T010000Z', 'DTEND:' + ds(1) + 'T020000Z', 'END:VEVENT',
    'BEGIN:VEVENT', 'UID:g2', 'SUMMARY:헬스장', 'DTSTART;VALUE=DATE:' + ds(0), 'DTEND;VALUE=DATE:' + ds(1), 'RRULE:FREQ=WEEKLY;COUNT=4', 'END:VEVENT', 'END:VCALENDAR'].join('\r\n'));
});
//  가짜 공공데이터포털(특일 정보) — 2026 에 「임시공휴일」 하나를 더 넣어 둔다(포털에서 받아 온 것인지 보려고)
app.get('/__datago', (req, res) => {
  if (req.query.serviceKey !== 'TESTKEY') return res.json({ response: { header: { resultCode: '30', resultMsg: 'SERVICE KEY IS NOT REGISTERED' } } });
  const y = req.query.solYear;
  const item = y === '2026' ? [{ dateName: '1월1일', isHoliday: 'Y', locdate: 20260101 }, { dateName: '임시공휴일', isHoliday: 'Y', locdate: 20261106 }, { dateName: '설날', isHoliday: 'Y', locdate: 20260217 }] : [];
  res.json({ response: { header: { resultCode: '00' }, body: { items: item.length ? { item } : '', totalCount: item.length } } });
});
require(path.join(__dirname, '..', 'portal', 'calendar-route.js'))(app, { dir: process.env.STORE, holidayKey: 'TESTKEY', holidayURL: 'http://127.0.0.1:' + (+process.env.PORT || 3998) + '/__datago',
  page: path.join(__dirname, '..', 'page.html'), icsAny: true, publicURL: 'https://work.example.com' });
app.listen(+process.env.PORT || 3998, () => console.log('fake portal ready'));
