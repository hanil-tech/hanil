//  📱 앱 메뉴 설정 — 「한일 포털」 안드로이드 앱(v2)에 **무슨 메뉴를 보일지** 관리자가 정하는 조각
//
//   넣는 법: 이 파일을 포털 폴더(server.js 옆)에 두고, server.js 에서 viewer3d-route 줄 옆(모든 라우트 404 보다 앞)에 한 줄:
//       try { require('./appmenu-route')(app, { DB, version: APP_VERSION, logAct }); } catch (e) { console.log('  [앱 메뉴] 안 붙었습니다 — ' + e.message); }
//
//   관리자 화면:  /appmenu        (관리자만 — 전 직원 기본값 · 부서별 · 사람별로 체크)
//   앱이 읽는 곳: GET /api/app/home   → { ok, user:{username,name,role,isAdmin,dept}, menus:[{key,label,icon,group,web,can}], portal }
//   관리자 자료:  GET/POST /api/app/menu-config
//
//   ⭐ 정하는 순서: 사람별로 정했으면 그것 → 아니면 부서별 → 아니면 전 직원 기본값.
//   ⭐ 앱에 보여도 **포털 권한이 없으면 잠금(can:false)** 으로 보인다 — 앱 메뉴는 「보일지」만 정하고,
//      자료를 열 수 있는지는 지금처럼 포털 권한(직원 계정 → 메뉴 권한)이 정한다. 권한을 두 곳에서 따로 주지 않게.
//   ⭐ 생산 관리(생산 실적·생산 현황)는 관리자에게는 늘 보인다. 현장 반장 등은 체크해 준 사람·부서만.
//   ⭐ 판매 관리·구매 관리는 체크와 상관없이 **포털 권한(판매·구매·거래 장부)이 있는 사람에게만** 저절로 보인다.
//   ⚠ 설정은 settings 표의 k='app_menus' 한 줄(JSON)에 둔다 — 새 표를 만들지 않는다.
'use strict';

const CATALOG = [
  { key: 'mail',    label: '메일 확인', icon: '✉️', group: 'main',  perms: ['webmail'], def: 1, note: '내 메일(webmail) 권한' },
  { key: 'appr',    label: '전자결재',  icon: '✅', group: 'main',  perms: [], def: 1, web: '/approval', note: '결재할 문서 보기·승인 — 새 문서가 오면 폰 알림' },
  { key: 'stock',   label: '자재관리',  icon: '📦', group: 'main',  perms: ['matstock', 'stockmove', 'po'], def: 1, note: '자재 재고현황·수불·발주 중 하나' },
  { key: 'in',      label: '입고 관리', icon: '📥', group: 'main',  perms: ['po'], def: 1, note: '발주·입고 권한' },
  { key: 'out',     label: '출고 관리', icon: '🚚', group: 'main',  perms: ['ship', 'driver', 'scanout'], def: 1, note: '출하·재고 또는 기사용 출고' },
  { key: 'items',   label: '품번 검색', icon: '🔎', group: 'sub',   perms: [], def: 1, note: '로그인만 하면' },
  { key: 'drawing', label: '도면 확인', icon: '📐', group: 'sub',   perms: ['drawings'], def: 1, note: '도면관리 권한' },
  //  📇 명함 등록 — 찍으면 포털 명함첩(/namecard)에 바로. 명함첩 권한이 있으면 저절로 보인다.
  { key: 'namecard', label: '명함 등록', icon: '📇', group: 'sub', perms: ['namecard'], auto: 1, def: 0, web: '/namecard', note: '명함첩 권한이 있으면 저절로 — 찍으면 포털 명함첩에 등록' },
  //  🏢 거래처 조회(2026-12-27) — 포털 거래처 권한(거래처 관리 · 청구/거래)이 있으면 저절로 보인다. 앱은 보기만(고치기는 포털).
  { key: 'vendor', label: '거래처 조회', icon: '🏢', group: 'sub', perms: ['customers2', 'billing'], auto: 1, def: 0, web: '/customers', note: '거래처 권한이 있으면 저절로 — 담당자 전화 · 세금계산서 거래 · 품목 단가' },
  //  🏭 생산 관리 — 관리자는 늘 보이고, 현장 반장 등은 여기서 체크해 준 사람·부서만
  { key: 'prodwork', label: '생산 실적', icon: '✍️', group: 'prod', perms: [], def: 0, web: '/prodwork', note: '현장에서 실적 넣기 — 로그인만 하면(포털 /prodwork 와 같음)' },
  { key: 'prod',    label: '생산 현황', icon: '🏭', group: 'prod', perms: ['prodnow', 'prodplan', 'production', 'prodwork', 'hourly', 'proddiary'], def: 0, note: '계획 대비 실적·작업지시·현장' },
  //  💹 판매 · 구매 — **포털 권한이 있으면 저절로 보인다**(체크 안 해도). 권한이 없으면 아예 안 보인다(잠금 칸도 없이).
  //   ⚠ 판매·구매는 권한 열쇠가 따로다 — 판매만 보는 영업 직원에게 구매 단가가 보이면 안 된다.
  //     ledger(거래 장부 전체)는 둘 다 볼 수 있는 열쇠라 양쪽에 넣는다.
  { key: 'sales',    label: '판매 관리', icon: '📗', group: 'biz', perms: ['salesview', 'salesstat', 'salesnew', 'ledger'], auto: 1, def: 0, web: '/hub/sales', note: '판매(매출) 권한이 있으면 저절로 — 체크 안 해도 됩니다' },
  { key: 'purchase', label: '구매 관리', icon: '📕', group: 'biz', perms: ['purview', 'purstat', 'purnew', 'ledger'], auto: 1, def: 0, web: '/hub/pur', note: '구매(매입) 권한이 있으면 저절로 — 체크 안 해도 됩니다' },

  { key: 'chat',    label: '메신저',    icon: '💬', group: 'etc',   perms: [], def: 0, web: '/chat', note: '포털 화면' },
  { key: 'portal',  label: '포털 전체', icon: '🌐', group: 'etc',   perms: [], def: 0, web: '/m', note: '폰용 포털 첫 화면' },
];
const KEYS = CATALOG.map((m) => m.key);
const SETTING = 'app_menus';

module.exports = function mountAppMenu(app, ctx) {
  ctx = ctx || {};
  const DB = ctx.DB;
  if (!DB) throw new Error('DB 가 없습니다 — require(\'./appmenu-route\')(app, { DB }) 로 넣어 주세요');

  const userRow = (u) => { try { return DB.get('SELECT * FROM users WHERE username=?', [u]) || null; } catch (e) { return null; } };
  const isAdminReq = (req) => {
    const s = req.session && req.session.user;
    if (!s) return false;
    const r = userRow(s.username);
    return String((r && r.role) || s.role || '') === 'admin';
  };
  const needLogin = (req, res, next) => ((req.session && req.session.user) ? next()
    : res.status(401).json({ ok: false, error: '로그인이 필요합니다.' }));
  const needAdmin = (req, res, next) => {
    if (isAdminReq(req)) return next();
    if (String(req.path || '').indexOf('/api/') === 0) {
      return res.status(req.session && req.session.user ? 403 : 401).json({ ok: false, error: req.session && req.session.user ? '관리자만 할 수 있습니다.' : '로그인이 필요합니다.' });
    }
    return res.redirect('/?next=' + encodeURIComponent(req.originalUrl || '/appmenu'));
  };

  //  부서 — 직원 계정에는 부서 칸이 없어서 인사(pay_employees)에서 찾는다: 사번 → 없으면 이름
  let empCache = { at: 0, byNo: {}, byName: {} };
  function emps() {
    if (Date.now() - empCache.at < 60000) return empCache;
    const byNo = {}; const byName = {};
    try {
      (DB.all("SELECT empno, name, name_ko, dept, IFNULL(resign_date,'') rd FROM pay_employees") || []).forEach((e) => {
        const d = String(e.dept || '').trim();
        if (!d) return;
        if (e.empno) byNo[String(e.empno)] = d;
        if (!e.rd) { if (e.name) byName[String(e.name).trim()] = d; if (e.name_ko) byName[String(e.name_ko).trim()] = d; }
      });
    } catch (e) { /* 인사 표가 없으면 부서 없이 */ }
    empCache = { at: Date.now(), byNo, byName };
    return empCache;
  }
  function deptOf(row) {
    if (!row) return '';
    const E = emps();
    if (row.empno && E.byNo[String(row.empno)]) return E.byNo[String(row.empno)];
    const nm = String(row.name || '').trim();
    return (nm && E.byName[nm]) || '';
  }

  function loadCfg() {
    let c = null;
    try { const r = DB.get('SELECT v FROM settings WHERE k=?', [SETTING]); c = r && r.v ? JSON.parse(r.v) : null; } catch (e) { c = null; }
    c = c && typeof c === 'object' ? c : {};
    const clean = (a) => (Array.isArray(a) ? a.filter((k) => KEYS.indexOf(k) >= 0) : null);
    const out = { def: clean(c.def) || CATALOG.filter((m) => m.def).map((m) => m.key), depts: {}, users: {}, at: c.at || '', by: c.by || '' };
    Object.keys(c.depts || {}).forEach((d) => { const a = clean(c.depts[d]); if (a) out.depts[d] = a; });
    Object.keys(c.users || {}).forEach((u) => { const a = clean(c.users[u]); if (a) out.users[u] = a; });
    return out;
  }
  function saveCfg(c, by) {
    const v = JSON.stringify({ def: c.def, depts: c.depts, users: c.users, at: new Date().toISOString(), by });
    try { DB.run('INSERT INTO settings(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v', [SETTING, v]); }
    catch (e) {
      try { DB.run('DELETE FROM settings WHERE k=?', [SETTING]); } catch (e2) { /* */ }
      DB.run('INSERT INTO settings(k, v) VALUES(?, ?)', [SETTING, v]);
    }
  }

  //  그 사람이 앱에서 볼 메뉴 — 어디서 정했는지(src)도 함께
  function pickFor(row, cfg) {
    const u = row.username;
    if (cfg.users[u]) return { keys: cfg.users[u], src: 'user' };
    const d = deptOf(row);
    if (d && cfg.depts[d]) return { keys: cfg.depts[d], src: 'dept' };
    return { keys: cfg.def, src: 'def' };
  }
  function permsOf(row) {
    try { if (typeof global.__loadPerms === 'function') return global.__loadPerms({ username: row.username, role: row.role }) || {}; } catch (e) { /* */ }
    try { return row.perms ? JSON.parse(row.perms) : {}; } catch (e) { return {}; }
  }
  function menusFor(row, cfg) {
    const admin = String(row.role || '') === 'admin';
    const pick = pickFor(row, cfg);
    const P = admin ? null : permsOf(row);
    const out = [];
    CATALOG.forEach((m) => {
      const can = admin || !m.perms.length || m.perms.some((k) => !!(P && P[k]));
      //  auto 메뉴(판매·구매)는 권한이 곧 「보일지」다 — 있으면 보이고, 없으면 아예 안 보인다
      const on = m.auto ? can : (pick.keys.indexOf(m.key) >= 0 || (admin && m.group === 'prod'));
      if (!on) return;
      out.push({ key: m.key, label: m.label, icon: m.icon, group: m.group, web: m.web || '', can });
    });
    return { menus: out, src: pick.src };
  }

  //  ── 앱이 켤 때 부르는 곳 ─────────────────────────────
  app.get('/api/app/home', needLogin, (req, res) => {
    const s = req.session.user;
    const row = userRow(s.username) || { username: s.username, name: s.name, role: s.role };
    if (String(row.kind || '') === 'partner') return res.status(403).json({ ok: false, error: '협력사 계정은 앱을 쓸 수 없습니다.' });
    const cfg = loadCfg();
    const r = menusFor(row, cfg);
    res.json({
      ok: true,
      user: { username: row.username, name: row.name || s.name || row.username, role: row.role || '', isAdmin: String(row.role || '') === 'admin', dept: deptOf(row), kind: row.kind || 'staff' },
      menus: r.menus, src: r.src, portal: ctx.version || '', at: cfg.at,
    });
  });

  //  ── 관리자: 설정 읽기·저장 ─────────────────────────────
  app.get('/api/app/menu-config', needAdmin, (req, res) => {
    const cfg = loadCfg();
    let users = [];
    try {
      users = (DB.all("SELECT * FROM users WHERE IFNULL(active,1)<>0 ORDER BY name") || [])
        .filter((u) => ['partner', 'kiosk', 'label'].indexOf(String(u.kind || '')) < 0)
        .map((u) => ({ username: u.username, name: u.name || u.username, role: u.role || '', dept: deptOf(u), eff: menusFor(u, cfg) }));
    } catch (e) { users = []; }
    const depts = Array.from(new Set(users.map((u) => u.dept).filter(Boolean).concat(Object.keys(cfg.depts)))).sort();
    res.json({ ok: true, catalog: CATALOG.filter((m) => !m.auto).map(({ key, label, icon, group, note, web }) => ({ key, label, icon, group, note, web: web || '' })), cfg, users, depts });
  });
  app.post('/api/app/menu-config', needAdmin, (req, res) => {
    const b = req.body || {};
    const clean = (a) => (Array.isArray(a) ? Array.from(new Set(a.map(String).filter((k) => KEYS.indexOf(k) >= 0))) : null);
    const def = clean(b.def);
    if (!def) return res.status(400).json({ ok: false, error: '전 직원 기본값이 없습니다.' });
    const depts = {}; const users = {};
    Object.keys(b.depts || {}).forEach((d) => { const a = clean(b.depts[d]); if (a && String(d).trim()) depts[String(d).trim()] = a; });
    Object.keys(b.users || {}).forEach((u) => { const a = clean(b.users[u]); if (a && userRow(u)) users[u] = a; });
    const by = (req.session.user && (req.session.user.name || req.session.user.username)) || '';
    saveCfg({ def, depts, users }, by);
    try { if (typeof ctx.logAct === 'function') ctx.logAct(req, '앱 메뉴 설정', '기본 ' + def.length + '개 · 부서 ' + Object.keys(depts).length + ' · 사람 ' + Object.keys(users).length); } catch (e) { /* */ }
    res.json({ ok: true });
  });

  //  ── 관리자 화면 ─────────────────────────────
  app.get('/appmenu', needAdmin, (req, res) => {
    res.set('Content-Type', 'text/html; charset=utf-8').set('Cache-Control', 'no-store').send(PAGE);
  });
};

const PAGE = `<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>앱 메뉴 설정</title>
<style>
:root{--b:#2954A5;--line:#e3e8f0;--mute:#6b7280;--bg:#f5f7fb}
*{box-sizing:border-box}body{margin:0;font-family:-apple-system,'Malgun Gothic',sans-serif;background:var(--bg);color:#111827}
header{background:var(--b);color:#fff;padding:14px 16px;position:sticky;top:0;z-index:5;display:flex;align-items:center;gap:10px}
header h1{font-size:17px;margin:0;flex:1}header a{color:#fff;text-decoration:none;font-size:14px;opacity:.9}
main{max-width:1100px;margin:0 auto;padding:14px}
.card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:14px;margin-bottom:12px}
.card h2{font-size:15px;margin:0 0 4px}.sub{color:var(--mute);font-size:13px;margin:0 0 10px;line-height:1.5}
.grid{display:flex;flex-wrap:wrap;gap:8px}
.chk{display:flex;align-items:center;gap:6px;border:1px solid var(--line);border-radius:999px;padding:7px 12px;font-size:14px;cursor:pointer;user-select:none;background:#fff}
.chk input{width:17px;height:17px;margin:0}.chk.on{border-color:var(--b);background:#eef3fd}
.chk.dis{opacity:.5;cursor:default}
.row{border-top:1px solid var(--line);padding:10px 0}.row:first-of-type{border-top:0}
.rh{display:flex;align-items:center;gap:8px;margin-bottom:8px;flex-wrap:wrap}
.rh b{font-size:14.5px}.tag{font-size:12px;color:var(--mute)}
.own{margin-left:auto;font-size:13px;display:flex;align-items:center;gap:5px;cursor:pointer}
.bar{position:sticky;bottom:0;background:#fff;border-top:1px solid var(--line);padding:10px 14px;display:flex;gap:10px;align-items:center;justify-content:flex-end}
button{background:var(--b);color:#fff;border:0;border-radius:10px;padding:11px 20px;font-size:15px;font-weight:700;cursor:pointer}
button.ghost{background:#fff;color:var(--b);border:1px solid var(--b)}
input.find{width:100%;padding:10px 12px;border:1px solid var(--line);border-radius:10px;font-size:15px;margin-bottom:6px}
#msg{flex:1;font-size:13.5px;color:var(--mute)}
.legend{font-size:12.5px;color:var(--mute);margin-top:6px;line-height:1.6}
</style></head><body>
<header><h1>📱 앱 메뉴 설정</h1><a href="/">포털로 ›</a></header>
<main>
 <div class="card"><h2>어떻게 정해지나</h2>
  <p class="sub">한일 포털 안드로이드 앱 첫 화면에 보일 메뉴를 고릅니다. <b>사람별로 정했으면 그것</b>, 아니면 <b>부서별</b>, 아니면 <b>전 직원 기본값</b>을 따릅니다.<br>
  앱에 보이더라도 그 메뉴의 <b>포털 권한</b>(직원 계정 → 메뉴 권한)이 없으면 잠금으로 보입니다. 생산 관리는 관리자에게는 늘 보입니다.<br>
  📗 <b>판매 관리</b> · 📕 <b>구매 관리</b>는 여기서 고르지 않습니다 — 포털에서 <b>판매·구매(또는 거래 장부) 권한</b>을 준 사람에게만 저절로 보입니다.</p>
  <div id="legend" class="legend"></div></div>
 <div class="card"><h2>전 직원 기본값</h2><p class="sub">따로 정하지 않은 모든 직원</p><div class="grid" id="def"></div></div>
 <div class="card"><h2>부서별</h2><p class="sub">「따로 정함」을 켠 부서만 기본값 대신 이 체크를 따릅니다.</p><div id="depts"></div></div>
 <div class="card"><h2>사람별</h2><p class="sub">「따로 정함」을 켠 사람은 부서·기본값과 상관없이 이 체크를 따릅니다.</p>
  <input class="find" id="q" placeholder="이름·아이디·부서로 찾기"><div id="users"></div></div>
</main>
<div class="bar"><span id="msg"></span><button class="ghost" onclick="load()">되돌리기</button><button onclick="save()">저장</button></div>
<script>
let D=null, S=null;
const $=(id)=>document.getElementById(id);
const esc=(s)=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function chips(list, on, dis, path){
  return D.catalog.map(m=>{const c=on.indexOf(m.key)>=0;return '<label class="chk'+(c?' on':'')+(dis?' dis':'')+'" title="'+esc(m.note)+'"><input type="checkbox" data-p="'+esc(path)+'" data-k="'+m.key+'"'+(c?' checked':'')+(dis?' disabled':'')+'>'+m.icon+' '+esc(m.label)+'</label>';}).join('');
}
function inherit(u){ if(u.dept && S.depts[u.dept]) return S.depts[u.dept]; return S.def; }
function render(){
  $('legend').innerHTML=D.catalog.map(m=>m.icon+' <b>'+esc(m.label)+'</b> — '+esc(m.note)).join('<br>');
  $('def').innerHTML=chips(D.catalog,S.def,false,'def');
  $('depts').innerHTML=D.depts.length?D.depts.map(d=>{const own=!!S.depts[d];return '<div class="row"><div class="rh"><b>'+esc(d)+'</b><label class="own"><input type="checkbox" data-own="dept" data-n="'+esc(d)+'"'+(own?' checked':'')+'>따로 정함</label></div><div class="grid">'+chips(D.catalog,own?S.depts[d]:S.def,!own,'dept:'+d)+'</div></div>';}).join(''):'<p class="sub">인사(직원 명부)에 부서가 적힌 직원이 없습니다.</p>';
  renderUsers();
}
function renderUsers(){
  const q=$('q').value.trim().toLowerCase();
  $('users').innerHTML=D.users.filter(u=>!q||(u.name+' '+u.username+' '+u.dept).toLowerCase().indexOf(q)>=0).map(u=>{const own=!!S.users[u.username];
   return '<div class="row"><div class="rh"><b>'+esc(u.name)+'</b><span class="tag">'+esc(u.username)+(u.dept?' · '+esc(u.dept):'')+(u.role==='admin'?' · 관리자':'')+'</span><label class="own"><input type="checkbox" data-own="user" data-n="'+esc(u.username)+'"'+(own?' checked':'')+'>따로 정함</label></div><div class="grid">'+chips(D.catalog,own?S.users[u.username]:inherit(u),!own,'user:'+u.username)+'</div></div>';}).join('')||'<p class="sub">없습니다.</p>';
}
document.addEventListener('change',e=>{
  const t=e.target; if(!S) return;
  if(t.dataset.own){const n=t.dataset.n, box=t.dataset.own==='dept'?S.depts:S.users;
    if(t.checked){ box[n]=(t.dataset.own==='dept'?S.def:inherit(D.users.find(u=>u.username===n)||{})).slice(); } else delete box[n];
    render(); dirty(); return; }
  if(t.dataset.k){const p=t.dataset.p; let arr;
    if(p==='def') arr=S.def; else if(p.indexOf('dept:')===0) arr=S.depts[p.slice(5)]; else arr=S.users[p.slice(5)];
    if(!arr) return; const i=arr.indexOf(t.dataset.k); if(t.checked&&i<0) arr.push(t.dataset.k); if(!t.checked&&i>=0) arr.splice(i,1);
    t.parentNode.classList.toggle('on',t.checked); if(p==='def'||p.indexOf('dept:')===0) render(); dirty(); }
});
$('q').addEventListener('input',renderUsers);
function dirty(){ $('msg').textContent='바뀐 것이 있습니다 — 저장을 눌러 주세요'; }
async function load(){
  $('msg').textContent='불러오는 중…';
  const r=await fetch('/api/app/menu-config',{credentials:'same-origin'}); const j=await r.json();
  if(!j.ok){ $('msg').textContent=j.error||'못 불러왔습니다'; return; }
  D=j; S={def:j.cfg.def.slice(),depts:JSON.parse(JSON.stringify(j.cfg.depts)),users:JSON.parse(JSON.stringify(j.cfg.users))};
  render(); $('msg').textContent=j.cfg.at?('마지막 저장: '+j.cfg.at.slice(0,16).replace('T',' ')+(j.cfg.by?' · '+j.cfg.by:'')):'아직 저장한 적 없음(기본값 사용 중)';
}
async function save(){
  $('msg').textContent='저장하는 중…';
  const r=await fetch('/api/app/menu-config',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(S)});
  const j=await r.json().catch(()=>({ok:false,error:'응답을 못 읽었습니다'}));
  if(!j.ok){ $('msg').textContent='저장 못 함: '+(j.error||r.status); return; }
  await load(); $('msg').textContent='저장했습니다 — 앱은 다음에 첫 화면을 열 때 바로 바뀝니다';
}
load();
</script></body></html>`;

module.exports.CATALOG = CATALOG;
