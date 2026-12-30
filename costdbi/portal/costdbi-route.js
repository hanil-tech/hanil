//  💰 원가계산서(DBI) — 포털에 넣는 조각 (costdbi-route.js)
//
//   윈도우 「원가계산서」 프로그램이 포털의 품목 자료를 불러와 원가계산서를 쓰고, 그 결과·공유 원가자료를
//   포털에 올려 포털에서 보게 한다. 포털은 **다시 계산하지 않고** 받은 것을 저장·표시만 한다.
//
//   넣는 법: 이 파일을 포털 폴더(server.js 옆)에 두고, 세션(express-session)이 붙은 뒤 한 줄:
//       require('./costdbi-route')(app, {
//         db: faxDb,                               // async (sql, params[]) => rows  (fax 와 같은 실행기)
//         searchItems: (q, f) => [...],            // 품목 마스터 검색 (아래 ctx 설명)
//         itemImage:   (id) => ({buffer, contentType}) | path | null,
//       });
//   그리고 costdbi-schema.sql 을 DB 에 한 번 적용. 자세한 건 설치안내.txt.
//
//   ⚠ 보안: 프로그램은 사람 로그인(2FA·문지기·IP잠금)을 흉내 내지 않는다 — **연결 키(Bearer)**로만.
//      /api/costdbi/* 는 CSRF·페이지권한 미들웨어가 Bearer 요청을 막지 않도록(설치안내).
'use strict';

const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const zlib = require('zlib');

const VERSION = 'costdbi-portal 1.9';
const MB = 1024 * 1024;

module.exports = function mountCostdbi(app, ctx) {
  ctx = ctx || {};
  const DIALECT = ctx.dialect || 'mysql';
  const rawDb = ctx.db;
  if (typeof rawDb !== 'function') console.warn('[costdbi] ⚠ ctx.db 가 없습니다 — 포털 DB 실행기를 넘겨 주세요.');
  const all = async (sql, p) => (typeof rawDb === 'function' ? (await rawDb(sql, p || [])) || [] : []);
  const one = async (sql, p) => (await all(sql, p))[0] || null;
  const run = async (sql, p) => { await all(sql, p); };
  const nowFn = () => (DIALECT === 'mssql' ? 'SYSDATETIME()' : 'CURRENT_TIMESTAMP');

  const STORE = ctx.dir || process.env.COSTDBI_DIR || path.join(__dirname, 'costdbi-store');
  fs.mkdirSync(STORE, { recursive: true });

  // ── 로그인한 사람 (fax·bigfile 과 같은 잣대) ──────────────────
  const userOf = ctx.user || ((req) => {
    const u = (req.session && (req.session.user || req.session.member)) || null;
    if (!u) return null;
    return { id: u.id != null ? u.id : (u.uid != null ? u.uid : u.userId), name: u.name || u.nick || u.username || '', admin: !!(u.admin || u.is_admin), username: u.username || u.loginid || '' };
  });
  const hasQuote = ctx.hasQuote || (() => true);   // 견적·원가 권한 — 포털이 알려 주면 그걸, 없으면 통과
  const isAdmin = ctx.isAdmin || ((u) => !!(u && u.admin));
  const logAct = (actor, detail) => { if (typeof ctx.log === 'function') { try { ctx.log(actor, detail); } catch (e) {} } };

  function clientIp(req) {
    let ip = (req.headers['x-forwarded-for'] || '').split(',')[0].trim() || (req.socket && req.socket.remoteAddress) || '';
    if (ip.startsWith('::ffff:')) ip = ip.slice(7);
    return ip;
  }
  const sha256 = (s) => crypto.createHash('sha256').update(s).digest('hex');

  // ── 들어온 사람 가리기: 세션 OR 연결 키(Bearer) ──────────────
  async function resolveAuth(req) {
    const bearer = (req.headers.authorization || '').replace(/^Bearer\s+/i, '').trim();
    if (bearer) {
      const k = await one('SELECT * FROM costdbi_key WHERE key_hash = ? AND revoked = 0', [sha256(bearer)]);
      if (!k) return null;
      const u = { id: k.user_id, name: k.user_name || '', username: k.user_name || '', admin: false, _key: k };
      if (!hasQuote(u)) return null;
      run('UPDATE costdbi_key SET last_used_at = ' + nowFn() + ', last_ip = ? WHERE id = ?', [clientIp(req), k.id]).catch(() => {});
      return { user: u, via: 'key', keyName: k.name };
    }
    const su = userOf(req);
    if (su && hasQuote(su)) return { user: su, via: 'session' };
    return null;
  }
  //  API 문지기 — 실패는 401 JSON (세션·2FA·문지기 안 탐)
  function needAuth(handler) {
    return async (req, res) => {
      let a; try { a = await resolveAuth(req); } catch (e) { return res.status(500).json({ ok: false, error: '서버 오류: ' + e.message }); }
      if (!a) return res.status(401).json({ ok: false, error: '로그인 또는 연결 키가 필요합니다(견적·원가 권한).' });
      req.auth = a;
      try { await handler(req, res); } catch (e) { console.error('[costdbi]', e); if (!res.headersSent) res.status(500).json({ ok: false, error: '서버 오류: ' + e.message }); }
    };
  }
  //  화면은 세션 로그인만
  function needLogin(req, res, next) {
    const u = userOf(req);
    if (u) { req.me = u; return next(); }
    res.redirect('/?next=' + encodeURIComponent(req.originalUrl || '/costdbi'));
  }

  //  본문 읽개(JSON) — 전역 express.json 이 있으면 그걸, 없으면 우리 것. 큰 본문 허용.
  function body(limitMB) {
    const LIM = (limitMB || 20) * MB;
    return (req, res, next) => {
      if (req.body && typeof req.body === 'object') return next();
      let size = 0; const chunks = []; let over = false;
      req.on('data', (c) => { size += c.length; if (size > LIM) { over = true; req.destroy(); } else chunks.push(c); });
      req.on('end', () => { if (over) return res.status(413).json({ ok: false, error: '본문이 너무 큽니다.' }); try { req.body = chunks.length ? JSON.parse(Buffer.concat(chunks)) : {}; } catch (e) { req.body = {}; } next(); });
      req.on('error', () => { if (!res.headersSent) res.status(400).json({ ok: false, error: '본문 오류' }); });
    };
  }
  const jsonGz = (req, res, obj) => {
    const s = JSON.stringify(obj);
    if (/gzip/.test(req.headers['accept-encoding'] || '') && s.length > 4096) {
      res.setHeader('Content-Type', 'application/json; charset=utf-8');
      res.setHeader('Content-Encoding', 'gzip');
      return res.end(zlib.gzipSync(s));
    }
    res.setHeader('Content-Type', 'application/json; charset=utf-8');
    res.end(s);
  };

  // ════════════════════════════════════════════════════════════
  //  연결 키 — 로그인한 사람이 자기 키를 만든다(만들 때 한 번만 보여 줌)
  // ════════════════════════════════════════════════════════════
  app.get('/api/costdbi/keys', needLogin, async (req, res) => {
    const rows = await all('SELECT id, name, created_at, last_used_at, last_ip, revoked FROM costdbi_key WHERE user_id = ? ORDER BY id DESC', [req.me.id]);
    res.json({ ok: true, keys: rows });
  });
  app.post('/api/costdbi/keys', needLogin, body(1), async (req, res) => {
    if (!hasQuote(req.me)) return res.status(403).json({ ok: false, error: '견적·원가 권한이 필요합니다.' });
    const name = ((req.body && req.body.name) || '원가계산서 프로그램').toString().slice(0, 80);
    const secret = 'hk_' + crypto.randomBytes(32).toString('base64url');
    await run('INSERT INTO costdbi_key (user_id, user_name, name, key_hash) VALUES (?,?,?,?)', [req.me.id, req.me.name || req.me.username || '', name, sha256(secret)]);
    logAct('원가계산서 프로그램', '연결 키 발급: ' + name);
    res.json({ ok: true, key: secret, name, note: '이 키는 지금 한 번만 보입니다. 프로그램 설정에 넣어 두세요.' });
  });
  app.post('/api/costdbi/keys/:id/revoke', needLogin, async (req, res) => {
    await run('UPDATE costdbi_key SET revoked = 1 WHERE id = ? AND user_id = ?', [+req.params.id, req.me.id]);
    res.json({ ok: true });
  });

  // ════════════════════════════════════════════════════════════
  //  v1 — ping · 품목 · 사진 · 원가계산서(sheets)
  // ════════════════════════════════════════════════════════════
  app.get('/api/costdbi/ping', needAuth(async (req, res) => {
    res.json({ ok: true, user: { username: req.auth.user.username || '', name: req.auth.user.name || '' }, version: VERSION });
  }));

  app.get('/api/costdbi/items', needAuth(async (req, res) => {
    if (typeof ctx.searchItems !== 'function') return res.status(501).json({ ok: false, error: 'searchItems 를 연결해 주세요(설치안내).' });
    const q = (req.query.q || '').toString().slice(0, 100);
    const limit = Math.min(1000, Math.max(1, +req.query.limit || 1000));
    const offset = Math.max(0, +req.query.offset || 0);
    //  opts 로 넘김: 포털 searchItems 가 offset·정렬(id 오름차순)·total 을 지원하면 끝까지 받는다.
    //  kind=__none__ : 구분이 비었거나 null 인 품목. updated_since : 그 뒤 바뀐 것만.
    const opts = { q, customer: req.query.customer, kind: req.query.kind, limit, offset };
    if (req.query.updated_since) opts.updated_since = String(req.query.updated_since).slice(0, 25);
    const result = await ctx.searchItems(q, opts);
    let items, total;
    if (result && Array.isArray(result.items)) { items = result.items; total = (typeof result.total === 'number') ? result.total : null; }
    else { items = result || []; total = (items.length < limit) ? (offset + items.length) : null; } // 배열만 주는 옛 searchItems: 마지막 쪽이면 total 정확, 아니면 null(= 모름)
    //  최신 원가계산서를 한 번에 읽어 붙인다 (품목 1,000개여도 질의는 한 번)
    const sheets = await all('SELECT id, part_no, item_id, price, rev, updated_at, program_part_no FROM costdbi_sheet WHERE is_latest = 1', []).catch(() => []);
    const byItem = {}, byPart = {};
    for (const s of sheets) { if (s.item_id != null && byItem[String(s.item_id)] == null) byItem[String(s.item_id)] = s; if (s.part_no && byPart[String(s.part_no)] == null) byPart[String(s.part_no)] = s; }
    const out = (items || []).map((it) => {
      const s = (it.id != null && byItem[String(it.id)]) || (it.part_no && byPart[String(it.part_no)]) || null;
      return Object.assign(shapeItem(it), { sheet: s ? { id: s.id, price: s.price, rev: s.rev, updated_at: s.updated_at, program_part_no: s.program_part_no || null } : null });
    });
    jsonGz(req, res, { ok: true, total, offset, limit, items: out });
  }));

  app.get('/api/costdbi/items/:id/img', needAuth(async (req, res) => {
    if (typeof ctx.itemImage !== 'function') return res.status(404).end();
    try {
      const im = await ctx.itemImage(req.params.id);
      if (!im) return res.status(404).end();
      if (typeof im === 'string') { if (!fs.existsSync(im)) return res.status(404).end(); return fs.createReadStream(im).pipe(res); }
      if (im.contentType) res.setHeader('Content-Type', im.contentType);
      res.end(im.buffer);
    } catch (e) { res.status(404).end(); }
  }));

  //  모델·고객사 고르개 채우기 — 화면엔 canon(보이는 글), 포털엔 v(그대로 보낼 값).
  //    포털이 ctx.itemOpts() 를 주면 그대로 돌려주고(권장), 없으면 품목 1,000건 표본에서 distinct 를 뽑아 대비한다(partial:true).
  app.get('/api/costdbi/item-opts', needAuth(async (req, res) => {
    if (typeof ctx.itemOpts === 'function') {
      try { const o = await ctx.itemOpts(); return jsonGz(req, res, Object.assign({ ok: true }, o || {})); }
      catch (e) { return res.status(500).json({ ok: false, error: 'item-opts 실패: ' + e.message }); }
    }
    if (typeof ctx.searchItems !== 'function') return res.status(501).json({ ok: false, error: 'searchItems 또는 itemOpts 를 연결해 주세요(설치안내).' });
    const r = await ctx.searchItems('', { limit: 1000 }).catch(() => []);
    const rows = Array.isArray(r) ? r : (r && r.items) || [];
    const uniq = (key) => { const m = new Map(); for (const it of rows) { const v = it[key]; if (v == null || v === '') continue; const canon = String(v).trim(); if (!m.has(canon)) m.set(canon, { canon, v: canon }); } return [...m.values()].sort((a, b) => a.canon < b.canon ? -1 : 1); };
    jsonGz(req, res, { ok: true, models: uniq('model'), customers: uniq('customer'), partial: true }); // partial: 1,000건 표본에서만 뽑음 — 끝까지 채우려면 포털이 ctx.itemOpts 를 붙여 주세요
  }));

  //  품번 단건 조회 — 프로그램이 자동 등록 전에 확인한다.
  //    part_no 없이 부르면 400 (창구가 살아 있는지 확인용) · 정확히 1건 200 · 여러 건 409 many · 없음 404
  //    404 는 off 로 갈린다: off:true = 꺼진(사라진) 품목이니 새로 만들지 말 것 · off:false = 처음 보는 품번이니 POST /items 로 만들어도 됨.
  app.get('/api/costdbi/item-one', needAuth(async (req, res) => {
    const partNo = (req.query.part_no == null ? '' : String(req.query.part_no)).trim();
    if (!partNo) return res.status(400).json({ ok: false, error: 'part_no 가 필요합니다.' });
    if (typeof ctx.searchItems !== 'function' && typeof ctx.findItem !== 'function') return res.status(501).json({ ok: false, error: 'searchItems 또는 findItem 를 연결해 주세요(설치안내).' });
    const pn = normPart(partNo);
    let cands = [];
    try {
      if (typeof ctx.searchItems === 'function') { const r = await ctx.searchItems(partNo, { limit: 50, include_inactive: true }); cands = Array.isArray(r) ? r : (r && r.items) || []; }
      else { const one = await ctx.findItem(partNo, pn); if (one) cands = [one]; }
    } catch (e) { return res.status(500).json({ ok: false, error: '조회 실패: ' + e.message }); }
    const match = (cands || []).filter((it) => normPart(it.part_no) === pn);
    const live = match.filter((it) => !isOff(it));
    if (live.length === 1) return jsonGz(req, res, { ok: true, item: shapeItem(live[0]) });
    if (live.length > 1) return res.status(409).json({ ok: false, many: live.map(shapeItem) });
    const off = match.filter(isOff);
    if (off.length) return res.status(404).json({ ok: false, off: true, items: off.map(shapeItem) });
    return res.status(404).json({ ok: false, off: false });
  }));

  //  프로그램에서 품목 등록 — 포털에 없는 부품을 만든다.
  //  ⚠ 실제 생성은 포털 품목 마스터(이 저장소 밖)에 쓰는 일이라, 포털팀이 ctx.createItem 을 넣어야 동작한다.
  //     이 창구는 검증·중복검사만 하고 생성은 ctx.createItem 에 맡긴다(혼자서는 품목을 만들지 않는다).
  app.post('/api/costdbi/items', body(16), needAuth(async (req, res) => {
    if (typeof ctx.canCreateItem === 'function' && !ctx.canCreateItem(req.auth.user)) return res.status(403).json({ ok: false, error: '품목을 등록할 권한이 없습니다.' });
    const b = req.body || {};
    const partNo = (b.part_no == null ? '' : String(b.part_no)).trim();
    if (!partNo) return res.status(400).json({ ok: false, error: '품번이 없습니다.' });
    //  이미 있으면 새로 만들지 않고 돌려준다(정규화 품번 비교).
    const pn = normPart(partNo);
    try {
      let existing = null;
      if (typeof ctx.findItem === 'function') existing = await ctx.findItem(partNo, pn);
      else if (typeof ctx.searchItems === 'function') { const cand = await ctx.searchItems(partNo, { limit: 50 }); existing = (cand || []).find((it) => normPart(it.part_no) === pn) || null; }
      if (existing) return res.json({ ok: true, item: existing, existed: true });
    } catch (e) { /* 검색 실패는 생성 시도로 넘어간다 */ }
    if (typeof ctx.createItem !== 'function') return res.status(501).json({ ok: false, error: '포털에 품목 등록 연결(ctx.createItem)이 아직 없습니다. 포털 관리자에게 알려 주세요.' });
    const who = req.auth.user;
    const draft = {
      part_no: partNo,
      part_name: (b.part_name || '').toString().slice(0, 200),
      model: (b.model || '').toString().slice(0, 80),
      customer: (b.customer || '').toString().slice(0, 120),
      kind: (b.kind || '').toString().slice(0, 12),          // 단품 / 용접품 — 포털이 [부재료]/[제품] 등으로 매핑
      spec: (b.spec || '').toString().slice(0, 200),
      process: (b.process || '').toString().slice(0, 200),
      vendor: (b.vendor || '').toString().slice(0, 120),
      photo: (b.photo && /^data:.*;base64,/.test(b.photo)) ? b.photo : null,
      note: (b.note || '원가계산서 프로그램에서 등록').toString().slice(0, 300),
      source: '원가계산서 프로그램',
      created_by: who.id, created_by_name: who.name || '',
    };
    let item;
    try { item = await ctx.createItem(draft, who); }
    catch (e) {
      //  유일키 충돌 등 — 다시 찾아 돌려준다(동시 등록 방지)
      if (typeof ctx.findItem === 'function') { try { const again = await ctx.findItem(partNo, pn); if (again) return res.json({ ok: true, item: again, existed: true }); } catch (e2) {} }
      return res.status(500).json({ ok: false, error: '품목 등록 실패: ' + e.message });
    }
    if (!item || item.id == null) return res.status(500).json({ ok: false, error: '품목 등록은 됐으나 포털이 id 를 돌려주지 않았습니다(ctx.createItem 확인).' });
    logAct('품목 등록 (원가계산서 프로그램)', partNo + ' ' + (draft.part_name || ''));
    res.json({ ok: true, item, existed: false });
  }));

  //  원가계산서 올리기 — (part_no, kind) 열쇠, 다시 오면 새 리비전
  app.post('/api/costdbi/sheets', body(16), needAuth(async (req, res) => {
    const b = req.body || {};
    if (!b.part_no || !b.kind) return res.status(400).json({ ok: false, error: 'part_no, kind 가 필요합니다.' });
    const dir = path.join(STORE, 'sheet'); fs.mkdirSync(dir, { recursive: true });
    const base = (b.part_no + '_' + b.kind).replace(/[^\w.-]/g, '_') + '_' + Date.now();
    let photoFile = null, xlsxFile = null;
    try {
      if (b.photo && /^data:.*;base64,/.test(b.photo)) { const d = Buffer.from(b.photo.split(',')[1], 'base64'); photoFile = base + '.png'; fs.writeFileSync(path.join(dir, photoFile), d); }
      if (b.xlsx) { const d = Buffer.from(b.xlsx, 'base64'); xlsxFile = base + '.xlsx'; fs.writeFileSync(path.join(dir, xlsxFile), d); }
    } catch (e) { return res.status(400).json({ ok: false, error: '첨부 저장 실패: ' + e.message }); }
    //  이전 최신 → rev+1, 이전 것 is_latest=0 (보존)
    const prev = await one('SELECT rev FROM costdbi_sheet WHERE part_no = ? AND kind = ? AND is_latest = 1', [b.part_no, b.kind]);
    const rev = prev ? (prev.rev + 1) : 1;
    await run('UPDATE costdbi_sheet SET is_latest = 0 WHERE part_no = ? AND kind = ?', [b.part_no, b.kind]);
    await run('INSERT INTO costdbi_sheet (part_no, kind, part_name, model, customer, price, rev, summary_json, errors_json, doc_json, photo_file, xlsx_file, client, calc_at, created_by, item_id, program_part_no, is_latest) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)',
      [b.part_no, String(b.kind).slice(0, 12), b.part_name || null, b.model || null, b.customer || null, b.price != null ? +b.price : null, rev,
       JSON.stringify(b.summary || null), JSON.stringify(b.errors || null), JSON.stringify(b.doc || null), photoFile, xlsxFile, (b.client || '').slice(0, 40), (b.calc_at || '').slice(0, 20), req.auth.user.id,
       b.item_id != null ? String(b.item_id).slice(0, 80) : null, b.program_part_no ? String(b.program_part_no).slice(0, 80) : null]);
    const row = await one('SELECT id FROM costdbi_sheet WHERE part_no = ? AND kind = ? AND is_latest = 1', [b.part_no, b.kind]);
    logAct('원가계산서 프로그램', '원가계산서 올림: ' + b.part_no + ' / ' + b.kind + ' rev' + rev);
    res.json({ ok: true, id: row ? row.id : null, rev, url: '/costdbi/' + (row ? row.id : '') });
  }));

  app.get('/api/costdbi/sheets', needAuth(async (req, res) => {
    const w = ['is_latest = 1'], p = [];
    if (req.query.part_no) { w.push('part_no = ?'); p.push(req.query.part_no); }
    if (req.query.q) { w.push('(part_no LIKE ? OR part_name LIKE ? OR model LIKE ? OR customer LIKE ?)'); const s = '%' + String(req.query.q).slice(0, 60) + '%'; p.push(s, s, s, s); }
    const rows = await all('SELECT id, part_no, kind, part_name, model, customer, price, rev, created_by, created_at FROM costdbi_sheet WHERE ' + w.join(' AND ') + ' ORDER BY created_at DESC', p);
    res.json({ ok: true, sheets: rows.map((r) => Object.assign({}, r, { url: '/costdbi/' + r.id })) });
  }));

  //  상세(화면용) — doc 포함
  app.get('/api/costdbi/sheets/:id/full', needLogin, async (req, res) => {
    const r = await one('SELECT * FROM costdbi_sheet WHERE id = ?', [+req.params.id]);
    if (!r) return res.status(404).json({ ok: false, error: '없는 원가계산서' });
    const revs = await all('SELECT id, rev, price, created_at FROM costdbi_sheet WHERE part_no = ? AND kind = ? ORDER BY rev DESC', [r.part_no, r.kind]);
    res.json({ ok: true, sheet: { id: r.id, part_no: r.part_no, kind: r.kind, part_name: r.part_name, model: r.model, customer: r.customer, price: r.price, rev: r.rev, client: r.client, calc_at: r.calc_at, created_at: r.created_at, item_id: r.item_id || null, program_part_no: r.program_part_no || null, has_photo: !!r.photo_file, has_xlsx: !!r.xlsx_file, doc: parse(r.doc_json), summary: parse(r.summary_json), errors: parse(r.errors_json) }, revisions: revs.map((x) => Object.assign({}, x, { url: '/costdbi/' + x.id })) });
  });
  app.get('/api/costdbi/sheets/:id/xlsx', fileServe('xlsx_file', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', '.xlsx'));
  app.get('/api/costdbi/sheets/:id/photo', fileServe('photo_file', 'image/png', '.png'));
  function fileServe(col, ctype, ext) {
    return async (req, res) => {
      let a = userOf(req); if (!a) { try { a = (await resolveAuth(req)) && (await resolveAuth(req)).user; } catch (e) {} }
      if (!a) return res.status(401).send('로그인이 필요합니다.');
      const r = await one('SELECT ' + col + ' AS f FROM costdbi_sheet WHERE id = ?', [+req.params.id]);
      if (!r || !r.f) return res.status(404).end();
      const fp = path.join(STORE, 'sheet', r.f);
      if (!fp.startsWith(STORE) || !fs.existsSync(fp)) return res.status(404).end();
      res.setHeader('Content-Type', ctype);
      res.setHeader('Content-Disposition', 'inline; filename="costdbi-' + req.params.id + ext + '"');
      fs.createReadStream(fp).pipe(res);
    };
  }

  // ════════════════════════════════════════════════════════════
  //  v2 — 공유 원가 자료 store (set/single/weld/assy), rev·seq·충돌(409)
  // ════════════════════════════════════════════════════════════
  const KIND_OK = { set: 1, single: 1, weld: 1, assy: 1 }; // assy=조립품 (by-item·link·화면이 이미 다룸 — 저장도 받도록)
  const idOk = (s) => /^[A-Za-z0-9_-]{1,40}$/.test(s || '');
  async function bumpSeq() {
    //  전체 변경 순번 +1 (한 줄짜리 표). 엄밀히는 트랜잭션 권장 — ctx.tx 를 주면 그 안에서 부른다.
    await run('UPDATE costdbi_seq SET value = value + 1 WHERE one = 1');
    const r = await one('SELECT value FROM costdbi_seq WHERE one = 1');
    return r ? r.value : 0;
  }

  app.get('/api/costdbi/store', needAuth(async (req, res) => {
    const since = Math.max(0, +req.query.since || 0);
    const rows = await all('SELECT kind, id, rev, seq, deleted, data_json, updated_by_name, updated_at FROM costdbi_record WHERE seq > ? ORDER BY seq', [since]);
    const cur = await one('SELECT value FROM costdbi_seq WHERE one = 1');
    const records = rows.map((r) => ({ kind: r.kind, id: r.id, rev: r.rev, seq: r.seq, deleted: r.deleted ? 1 : 0, updated_by_name: r.updated_by_name, updated_at: fmtDt(r.updated_at), data: r.deleted ? null : parse(r.data_json) }));
    jsonGz(req, res, { ok: true, seq: cur ? cur.value : 0, records });
  }));

  app.put('/api/costdbi/store/:kind/:id', body(20), needAuth(async (req, res) => {
    const kind = req.params.kind, id = req.params.id;
    if (!KIND_OK[kind] || !idOk(id)) return res.status(404).json({ ok: false, error: '잘못된 kind/id 입니다.' });
    const b = req.body || {};
    const baseRev = +b.base_rev || 0;
    const ex = await one('SELECT rev, deleted FROM costdbi_record WHERE kind = ? AND id = ?', [kind, id]);
    const who = req.auth.user;
    const writeFn = async () => {
      if (!ex && baseRev === 0) {
        const seq = await bumpSeq();
        await run('INSERT INTO costdbi_record (kind, id, rev, seq, deleted, data_json, updated_by, updated_by_name, updated_at) VALUES (?,?,?,?,0,?,?,?,' + nowFn() + ')', [kind, id, 1, seq, jstr(b.data), who.id, who.name || '']);
        await hist(kind, id, 1, 0, b.data, who);
        return { rev: 1, seq };
      }
      if (ex && baseRev === ex.rev) {
        const seq = await bumpSeq(); const rev = ex.rev + 1;
        await run('UPDATE costdbi_record SET rev = ?, seq = ?, deleted = 0, data_json = ?, updated_by = ?, updated_by_name = ?, updated_at = ' + nowFn() + ' WHERE kind = ? AND id = ?', [rev, seq, jstr(b.data), who.id, who.name || '', kind, id]);
        await hist(kind, id, rev, 0, b.data, who);
        return { rev, seq };
      }
      return null; // 충돌
    };
    const r = ctx.tx ? await ctx.tx(writeFn) : await writeFn();
    if (!r) return conflict(res, kind, id);
    logAct('원가계산서 프로그램', '공유자료 저장: ' + kind + '/' + id + ' rev' + r.rev);
    const row = await one('SELECT updated_at FROM costdbi_record WHERE kind = ? AND id = ?', [kind, id]);
    res.json({ ok: true, rev: r.rev, seq: r.seq, updated_at: fmtDt(row && row.updated_at) });
  }));

  app.delete('/api/costdbi/store/:kind/:id', needAuth(async (req, res) => {
    const kind = req.params.kind, id = req.params.id;
    if (!KIND_OK[kind] || !idOk(id)) return res.status(404).json({ ok: false, error: '잘못된 kind/id 입니다.' });
    const baseRev = +req.query.base_rev || 0;
    const ex = await one('SELECT rev, deleted FROM costdbi_record WHERE kind = ? AND id = ?', [kind, id]);
    if (!ex || baseRev !== ex.rev) return conflict(res, kind, id);
    const who = req.auth.user;
    const writeFn = async () => {
      const seq = await bumpSeq(); const rev = ex.rev + 1;
      await run('UPDATE costdbi_record SET rev = ?, seq = ?, deleted = 1, updated_by = ?, updated_by_name = ?, updated_at = ' + nowFn() + ' WHERE kind = ? AND id = ?', [rev, seq, who.id, who.name || '', kind, id]);
      await hist(kind, id, rev, 1, null, who);
      return { rev, seq };
    };
    const r = ctx.tx ? await ctx.tx(writeFn) : await writeFn();
    logAct('원가계산서 프로그램', '공유자료 삭제: ' + kind + '/' + id + ' rev' + r.rev);
    const row = await one('SELECT updated_at FROM costdbi_record WHERE kind = ? AND id = ?', [kind, id]);
    res.json({ ok: true, rev: r.rev, seq: r.seq, updated_at: fmtDt(row && row.updated_at) });
  }));

  async function conflict(res, kind, id) {
    const c = await one('SELECT rev, deleted, updated_by_name, updated_at, data_json FROM costdbi_record WHERE kind = ? AND id = ?', [kind, id]);
    res.status(409).json({ ok: false, error: (c && c.updated_by_name ? c.updated_by_name + '님이' : '다른 사람이') + ' 먼저 고쳤습니다.', current: c ? { rev: c.rev, deleted: c.deleted ? 1 : 0, updated_by_name: c.updated_by_name, updated_at: fmtDt(c.updated_at), data: c.deleted ? null : parse(c.data_json) } : null });
  }
  async function hist(kind, id, rev, deleted, data, who) {
    await run('INSERT INTO costdbi_record_hist (kind, id, rev, deleted, data_json, updated_by, updated_by_name, updated_at) VALUES (?,?,?,?,?,?,?,' + nowFn() + ')', [kind, id, rev, deleted, deleted ? null : jstr(data), who.id, who.name || '']);
  }

  //  관리자용 — 공유 원가자료 현황 + 리비전 + 되살리기
  app.get('/api/costdbi/store/admin', needLogin, async (req, res) => {
    if (!isAdmin(req.me)) return res.status(403).json({ ok: false, error: '관리자만' });
    const counts = await all('SELECT kind, COUNT(*) AS n, SUM(deleted) AS del FROM costdbi_record GROUP BY kind', []);
    const last = await one('SELECT updated_by_name, updated_at FROM costdbi_record ORDER BY seq DESC', []);
    res.json({ ok: true, counts, last: last ? { updated_by_name: last.updated_by_name, updated_at: fmtDt(last.updated_at) } : null });
  });
  app.get('/api/costdbi/store/:kind/:id/hist', needLogin, async (req, res) => {
    if (!isAdmin(req.me)) return res.status(403).json({ ok: false, error: '관리자만' });
    const rows = await all('SELECT rev, deleted, updated_by_name, updated_at FROM costdbi_record_hist WHERE kind = ? AND id = ? ORDER BY rev DESC', [req.params.kind, req.params.id]);
    res.json({ ok: true, revisions: rows.map((r) => ({ rev: r.rev, deleted: r.deleted ? 1 : 0, updated_by_name: r.updated_by_name, updated_at: fmtDt(r.updated_at) })) });
  });
  app.post('/api/costdbi/store/:kind/:id/restore/:rev', needLogin, async (req, res) => {
    if (!isAdmin(req.me)) return res.status(403).json({ ok: false, error: '관리자만' });
    const { kind, id } = req.params;
    const h = await one('SELECT data_json, deleted FROM costdbi_record_hist WHERE kind = ? AND id = ? AND rev = ?', [kind, id, +req.params.rev]);
    if (!h) return res.status(404).json({ ok: false, error: '없는 리비전' });
    const ex = await one('SELECT rev FROM costdbi_record WHERE kind = ? AND id = ?', [kind, id]);
    const seq = await bumpSeq(); const rev = (ex ? ex.rev : 0) + 1;
    if (ex) await run('UPDATE costdbi_record SET rev = ?, seq = ?, deleted = ?, data_json = ?, updated_by = ?, updated_by_name = ?, updated_at = ' + nowFn() + ' WHERE kind = ? AND id = ?', [rev, seq, h.deleted ? 1 : 0, h.data_json, req.me.id, req.me.name || '', kind, id]);
    else await run('INSERT INTO costdbi_record (kind, id, rev, seq, deleted, data_json, updated_by, updated_by_name, updated_at) VALUES (?,?,?,?,?,?,?,?,' + nowFn() + ')', [kind, id, rev, seq, h.deleted ? 1 : 0, h.data_json, req.me.id, req.me.name || '']);
    await run('INSERT INTO costdbi_record_hist (kind, id, rev, deleted, data_json, updated_by, updated_by_name, updated_at) VALUES (?,?,?,?,?,?,?,' + nowFn() + ')', [kind, id, rev, h.deleted ? 1 : 0, h.data_json, req.me.id, req.me.name || '']);
    logAct('원가계산서(되살리기)', kind + '/' + id + ' → rev' + req.params.rev + ' 로');
    res.json({ ok: true, rev, seq });
  });

  // ════════════════════════════════════════════════════════════
  //  작성 화면용 — 레코드 하나 읽기 / 종류별 목록 / 품목별 현황
  //  (포털은 입력·저장만 한다. 계산은 윈도우 프로그램이 한다.)
  // ════════════════════════════════════════════════════════════
  //  레코드 하나 (작성 화면이 연다). 없으면 record:null (새로 만들 수 있게)
  app.get('/api/costdbi/store/:kind/:id', needAuth(async (req, res) => {
    const kind = req.params.kind, id = req.params.id;
    if (!KIND_OK[kind] || !idOk(id)) return res.status(404).json({ ok: false, error: '잘못된 kind/id 입니다.' });
    const r = await one('SELECT kind, id, rev, deleted, data_json, updated_by_name, updated_at FROM costdbi_record WHERE kind = ? AND id = ?', [kind, id]);
    if (!r || r.deleted) return res.json({ ok: true, record: null });
    res.json({ ok: true, record: { kind: r.kind, id: r.id, rev: r.rev, updated_by_name: r.updated_by_name, updated_at: fmtDt(r.updated_at), data: parse(r.data_json) } });
  }));

  //  종류별 목록 (기준정보 판 고르기·공유자료 보기). 가벼운 요약만.
  app.get('/api/costdbi/list/:kind', needAuth(async (req, res) => {
    const kind = req.params.kind;
    if (!KIND_OK[kind]) return res.status(404).json({ ok: false, error: '잘못된 kind 입니다.' });
    const rows = await all('SELECT id, rev, data_json, updated_by_name, updated_at FROM costdbi_record WHERE kind = ? AND deleted = 0 ORDER BY updated_at DESC', [kind]);
    const out = rows.map((r) => { const d = parse(r.data_json) || {}; return { id: r.id, rev: r.rev, updated_by_name: r.updated_by_name, updated_at: fmtDt(r.updated_at), 품번: d['품번'] || null, 품명: d['품명'] || null, 모델: d['모델'] || null, 고객사: d['고객사'] || null, 업체: d['업체'] || null, 적용일: d['적용일'] || null, 메모: d['메모'] || null }; });
    jsonGz(req, res, { ok: true, kind, records: out });
  }));

  //  품목별 현황 — 품목 마스터 + (그 품목의)레코드 + 확정본(sheet) → 상태
  //    상태: 없음 / 작성중(레코드가 확정본보다 새로움) / 확정(확정본이 최신)
  app.get('/api/costdbi/status', needAuth(async (req, res) => {
    if (typeof ctx.searchItems !== 'function') return res.status(501).json({ ok: false, error: 'searchItems 를 연결해 주세요(설치안내).' });
    const q = (req.query.q || '').toString().slice(0, 100);
    const limit = Math.min(500, +req.query.limit || 500);
    const items = await ctx.searchItems(q, { customer: req.query.customer, kind: req.query.kind, limit });
    //  단품·용접품 레코드를 한 번에 읽어 품목에 맞춘다 (포털ID 우선, 없으면 품번)
    const recs = await all("SELECT kind, id, rev, data_json, updated_by_name, updated_at FROM costdbi_record WHERE kind IN ('single','weld') AND deleted = 0", []);
    const byPortal = {}, byPart = {};
    for (const r of recs) { const d = parse(r.data_json) || {}; const info = { kind: r.kind, id: r.id, rev: r.rev, updated_by_name: r.updated_by_name, updated_at: r.updated_at, 품번: d['품번'] || null }; if (d['포털ID'] != null) byPortal[String(d['포털ID'])] = info; if (d['품번']) byPart[String(d['품번']).trim().toUpperCase()] = info; }
    const out = [];
    for (const it of (items || [])) {
      const rec = (it.id != null && byPortal[String(it.id)]) || (it.part_no && byPart[String(it.part_no).trim().toUpperCase()]) || null;
      let sheet = null, sheetRaw = null, s = null;
      if (it.id != null) s = await one('SELECT id, price, rev, kind, created_at FROM costdbi_sheet WHERE item_id = ? AND is_latest = 1 ORDER BY id DESC', [String(it.id)]).catch(() => null);
      if (!s && it.part_no) s = await one('SELECT id, price, rev, kind, created_at FROM costdbi_sheet WHERE part_no = ? AND is_latest = 1 ORDER BY id DESC', [it.part_no]).catch(() => null);
      if (s) { sheetRaw = s.created_at; sheet = { id: s.id, price: s.price, rev: s.rev, kind: s.kind, created_at: fmtDt(s.created_at) }; }
      let status = '없음';
      if (rec && sheetRaw) status = (new Date(rec.updated_at).getTime() > new Date(sheetRaw).getTime()) ? '작성중' : '확정';
      else if (rec) status = '작성중';
      else if (sheet) status = '확정';
      out.push({ item: { id: it.id, part_no: it.part_no, part_name: it.part_name || it.name || '', model: it.model || '', customer: it.customer || '', kind: it.kind || '', spec: it.spec || '', has_img: !!(it.has_img || it.image || it.photo) },
        record: rec ? { kind: rec.kind, id: rec.id, rev: rec.rev, updated_by_name: rec.updated_by_name, updated_at: fmtDt(rec.updated_at) } : null,
        sheet, status });
    }
    jsonGz(req, res, { ok: true, items: out });
  }));

  // ════════════════════════════════════════════════════════════
  //  품목 → 원가 보기 연결  (품목 창의 [원가 보기]·「원가」 칸이 이 한 경로를 부른다)
  //    올라온 원가계산서(costdbi_sheet)를 먼저, 공유자료(costdbi_record)를 그다음, 수동 연결(costdbi_link)을 맨 위.
  // ════════════════════════════════════════════════════════════
  function normPart(s) { if (!s) return ''; let t = String(s).trim().toUpperCase(); t = t.replace(/^\([^)]*\)/, ''); return t.replace(/[\s._-]/g, ''); }

  //  품목이 꺼진(비활성·삭제) 것인가 — item-one 의 「사라진 품목」 판단용. 포털이 active/deleted 를 줘야 정확하다.
  function isOff(it) { if (!it) return false; const a = it.active; if (a === false || a === 0 || a === 'NO' || a === 'N' || a === 'off' || a === '사용안함') return true; return it.deleted === 1 || it.deleted === true; }
  //  품목 응답 다듬기 — 값 없는 가격·부가 칸은 0 이 아니라 null 로(화면에 「-」). 실제 숫자(0 포함)·그 밖의 키는 그대로 둔다(프로그램이 다음 판에서 칸을 더해도 안 버린다).
  function shapeItem(it) {
    const o = Object.assign({}, it || {});
    for (const k of ['sale_price', 'buy_price', 'agreed', 'customer_prices', 'vendor', 'outsource', 'keywords', 'label', 'active']) { if (o[k] === undefined || o[k] === '') o[k] = null; }
    return o;
  }

  app.get('/api/costdbi/by-item/:itemId', needAuth(async (req, res) => {
    const itemId = String(req.params.itemId);
    let item = null;
    if (typeof ctx.itemById === 'function') { try { item = await ctx.itemById(itemId); } catch (e) {} }
    const partNorm = item && item.part_no ? normPart(item.part_no) : null;
    const matches = [];
    const seen = {};
    const pushSheet = (s, how) => { const key = 'sheet:' + s.id; if (seen[key]) return; seen[key] = 1;
      matches.push({ source: 'sheet', kind: s.kind, id: s.id, rec_id: String(s.id), 품번: s.part_no, 품명: s.part_name || '', program_part_no: s.program_part_no || null, price: s.price, rev: s.rev, updated_by_name: s.created_by_name || null, updated_at: fmtDt(s.created_at), how, stale: false, url: '/costdbi/' + s.id }); };
    const pushRec = (r, how) => { const key = 'store:' + r.kind + ':' + r.id; if (seen[key]) return; seen[key] = 1; const d = parse(r.data_json) || {};
      matches.push({ source: 'store', kind: r.kind, id: r.id, rec_id: r.id, 품번: d['품번'] || null, 품명: d['품명'] || '', price: null, rev: r.rev, updated_by_name: r.updated_by_name || null, updated_at: fmtDt(r.updated_at), how, stale: false, url: '/costdbi/edit/' + r.kind + '/' + r.id });
    };

    //  1) 수동 연결 먼저
    const links = await all('SELECT target, kind, rec_id FROM costdbi_link WHERE item_id = ?', [itemId]).catch(() => []);
    for (const lk of links) {
      if (lk.target === 'sheet') { const s = await one('SELECT id, part_no, kind, part_name, price, rev, created_at, program_part_no FROM costdbi_sheet WHERE id = ?', [+lk.rec_id]); if (s) pushSheet(s, 'manual'); }
      else { const r = await one('SELECT kind, id, rev, data_json, updated_by_name, updated_at FROM costdbi_record WHERE kind = ? AND id = ? AND deleted = 0', [lk.kind, lk.rec_id]); if (r) pushRec(r, 'manual'); }
    }
    //  2) 올라온 원가계산서 — item_id 먼저, 그다음 정규화 품번(최신본만)
    {
      const sheets = await all('SELECT id, part_no, kind, part_name, price, rev, created_at, item_id, program_part_no FROM costdbi_sheet WHERE is_latest = 1', []);
      for (const s of sheets) {
        if (s.item_id != null && String(s.item_id) === itemId) pushSheet(s, 'id');
        else if (partNorm && normPart(s.part_no) === partNorm) pushSheet(s, 'partno');
      }
    }
    //  3) 공유자료 — 포털ID 먼저, 그다음 정규화 품번
    const recs = await all("SELECT kind, id, rev, data_json, updated_by_name, updated_at FROM costdbi_record WHERE kind IN ('single','weld','assy') AND deleted = 0", []);
    for (const r of recs) { const d = parse(r.data_json) || {}; if (d['포털ID'] != null && String(d['포털ID']) === itemId) pushRec(r, 'id'); }
    if (partNorm) for (const r of recs) { const d = parse(r.data_json) || {}; if (d['품번'] && normPart(d['품번']) === partNorm) pushRec(r, 'partno'); }

    //  최종 수정 늦은 것(=더 최근)이 위로. 연결방식 우선(manual>id>partno)은 같은 시각일 때만.
    const rank = { manual: 0, id: 1, partno: 2 };
    matches.sort((a, b) => { const ta = a.updated_at || '', tb = b.updated_at || ''; if (ta !== tb) return tb < ta ? -1 : 1; return (rank[a.how] || 9) - (rank[b.how] || 9); });
    jsonGz(req, res, { ok: true, item: item ? { id: item.id, part_no: item.part_no, part_name: item.part_name || item.name || '', customer: item.customer || '' } : { id: itemId }, matches });
  }));

  app.post('/api/costdbi/link', body(1), needAuth(async (req, res) => {
    if (typeof ctx.canEditItem === 'function' && !ctx.canEditItem(req.auth.user)) return res.status(403).json({ ok: false, error: '품목 수정 권한이 필요합니다.' });
    const b = req.body || {};
    const item_id = String(b.item_id || '').slice(0, 80), rec_id = String(b.rec_id || '').slice(0, 80);
    if (!item_id || !rec_id) return res.status(400).json({ ok: false, error: 'item_id, rec_id 가 필요합니다.' });
    const target = /^\d+$/.test(rec_id) ? 'sheet' : 'store';
    const kind = target === 'store' ? String(b.kind || '').slice(0, 12) : null;
    if (target === 'store' && !KIND_OK[kind] && kind !== 'assy') return res.status(400).json({ ok: false, error: 'store 연결은 kind(single/weld/assy)가 필요합니다.' });
    const who = req.auth.user;
    try {
      const ins = DIALECT === 'mssql'
        ? 'IF NOT EXISTS (SELECT 1 FROM costdbi_link WHERE item_id=? AND target=? AND rec_id=?) INSERT INTO costdbi_link (item_id, target, kind, rec_id, linked_by, linked_by_name) VALUES (?,?,?,?,?,?)'
        : 'INSERT INTO costdbi_link (item_id, target, kind, rec_id, linked_by, linked_by_name) VALUES (?,?,?,?,?,?) ON DUPLICATE KEY UPDATE kind = VALUES(kind), linked_by = VALUES(linked_by), linked_by_name = VALUES(linked_by_name)';
      const p = DIALECT === 'mssql' ? [item_id, target, rec_id, item_id, target, kind, rec_id, who.id, who.name || ''] : [item_id, target, kind, rec_id, who.id, who.name || ''];
      await run(ins, p);
    } catch (e) { return res.status(500).json({ ok: false, error: '연결 저장 실패: ' + e.message }); }
    logAct('원가계산서(품목 연결)', item_id + ' → ' + target + '/' + (kind ? kind + '/' : '') + rec_id);
    res.json({ ok: true });
  }));

  app.delete('/api/costdbi/link', needAuth(async (req, res) => {
    if (typeof ctx.canEditItem === 'function' && !ctx.canEditItem(req.auth.user)) return res.status(403).json({ ok: false, error: '품목 수정 권한이 필요합니다.' });
    const item_id = String(req.query.item_id || ''), rec_id = String(req.query.rec_id || '');
    if (!item_id || !rec_id) return res.status(400).json({ ok: false, error: 'item_id, rec_id 가 필요합니다.' });
    const target = /^\d+$/.test(rec_id) ? 'sheet' : 'store';
    await run('DELETE FROM costdbi_link WHERE item_id = ? AND target = ? AND rec_id = ?', [item_id, target, rec_id]);
    res.json({ ok: true });
  }));

  //  화면  (std·edit 를 :id 보다 먼저 — express 는 먼저 걸린 게 이김)
  const PAGE = ctx.page || path.join(__dirname, 'costdbi-page.html');
  const sendPage = (req, res) => { if (fs.existsSync(PAGE)) res.sendFile(PAGE); else res.status(404).send('원가계산서 화면(costdbi-page.html)이 없습니다.'); };
  app.get('/costdbi', needLogin, sendPage);
  app.get('/costdbi/std', needLogin, sendPage);
  app.get('/costdbi/program', needLogin, sendPage);
  app.get('/costdbi/edit/:kind/:id', needLogin, sendPage);
  app.get('/costdbi/:id', needLogin, sendPage);

  // ── 공통 ──────────────────────────────────────────────────────
  function parse(s) { if (s == null) return null; if (typeof s === 'object') return s; try { return JSON.parse(s); } catch (e) { return null; } }
  function jstr(o) { try { return JSON.stringify(o == null ? null : o); } catch (e) { return 'null'; } }
  function fmtDt(d) { if (!d) return null; try { const t = new Date(d); if (isNaN(t)) return String(d); const z = (n) => String(n).padStart(2, '0'); return t.getFullYear() + '-' + z(t.getMonth() + 1) + '-' + z(t.getDate()) + ' ' + z(t.getHours()) + ':' + z(t.getMinutes()) + ':' + z(t.getSeconds()); } catch (e) { return String(d); } }

  console.log('[costdbi] 💰 원가계산서 라우트 올림 · 저장소=' + STORE);
};
