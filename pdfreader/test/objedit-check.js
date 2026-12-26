//  PDF 편집(개체 편집·붙여넣기) 시험 — node test/objedit-check.js <make-obj.py 폴더> <결과 폴더>
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');
const { execFileSync } = require('child_process');
const dir = path.resolve(process.argv[2]);
const out = path.resolve(process.argv[3]);
fs.mkdirSync(out, { recursive: true });
let fails = 0;
const ok = (c, m) => { console.log((c ? '✅ ' : '❌ ') + m); if (!c) fails++; };
const pos = (f) => JSON.parse(execFileSync('node', [path.join(__dirname, 'imgpos.mjs'), f], { stdio: ['ignore', 'pipe', 'ignore'] }).toString());
const py = (code, ...a) => execFileSync('python3', ['-c', code, ...a]).toString().trim();

(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1400, height: 950 } });
  await ctx.grantPermissions(['clipboard-read', 'clipboard-write']);
  const page = await ctx.newPage();
  page.on('pageerror', (e) => { fails++; console.log('   ⚠ ' + e.message); });
  await page.goto('file://' + path.join(__dirname, '..', 'out', 'hanil-pdf-reader.html'));
  const R = (f, a) => page.evaluate(f, a);
  const save = async (name) => {
    const b64 = await R(async () => { const u = await window.__pdfReader.buildPdf(window.__pdfReader.cur); let s = ''; for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000)); return btoa(s); });
    const f = path.join(out, name); fs.writeFileSync(f, Buffer.from(b64, 'base64')); return f;
  };
  const done = () => page.waitForFunction(() => /끝/.test(document.querySelector('#toast').textContent), null, { timeout: 30000 });
  await page.setInputFiles('#fOpen', path.join(dir, '그림2개.pdf'));
  await page.waitForSelector('.pg[data-i="0"] canvas');
  await page.waitForTimeout(300);
  //  PDF 좌표 → 화면
  const scr = async (x, y) => R(([x, y]) => {
    //  그 자리가 화면 가운데 오게 굴린다
    { const d = window.__pdfReader.cur, p = d.pages[0], v = document.querySelector('#viewer'), s0 = p.div.offsetWidth / p.w; v.scrollTop = p.div.offsetTop + (p.h - y) * s0 - v.clientHeight / 2; } const d = window.__pdfReader.cur, p = d.pages[0], r = p.div.getBoundingClientRect(), s = p.div.offsetWidth / p.w; return [r.left + x * s, r.top + (p.h - y) * s]; }, [x, y]);
  await page.click('.rt[data-rt=home]');
  await page.click('#ribbon [data-cmd=oEdit]');
  //  ① 빨간 그림(100,500 150×100)을 눌러 고르기 → 끌어서 옮기기
  let [cx, cy] = await scr(175, 550);
  await page.mouse.move(cx, cy); await page.mouse.down();
  await page.waitForSelector('.oebox');
  ok(true, '개체 편집: 원래 그림을 누르면 고름(파란 상자·모서리)');
  const s = await R(() => { const p = window.__pdfReader.cur.pages[0]; return p.div.offsetWidth / p.w; });
  await page.mouse.move(cx + 60 * s, cy - 40 * s, { steps: 6 }); await page.mouse.up();      //  오른쪽 60pt · 위 40pt
  await done();
  let f = await save('옮김.pdf');
  let P = pos(f);
  ok(Math.abs(P[0][0] - 160) <= 2 && Math.abs(P[0][1] - 540) <= 2 && P[0][2] === 150, '끌어서 옮김 → 저장한 PDF 에서 그림 자리 (100,500) → (' + P[0][0] + ',' + P[0][1] + ')');
  ok(/OBJECT EDIT TEST/.test(py('import sys;from pypdf import PdfReader;print(PdfReader(sys.argv[1]).pages[0].extract_text())', f)), '글자는 그대로 남음');
  //  ② 모서리로 크기 바꾸기(오른쪽 아래를 끌기 — 비율 그대로)
  await page.waitForSelector('.oebox');
  const se = await page.$eval('.oebox .se', (e) => { const r = e.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; });
  await page.mouse.move(se[0], se[1]); await page.mouse.down();
  await page.mouse.move(se[0] + 75 * s, se[1] + 50 * s, { steps: 6 }); await page.mouse.up();
  await done();
  f = await save('크기.pdf'); P = pos(f);
  ok(Math.abs(P[0][2] - 225) <= 3 && Math.abs(P[0][3] - 150) <= 3, '모서리로 크기 바꿈(비율 그대로) 150×100 → ' + P[0][2] + '×' + P[0][3]);
  //  ③ 파란 그림 지우기(Delete)
  [cx, cy] = await scr(410, 340);
  await page.mouse.click(cx, cy);
  await page.waitForTimeout(300);
  await page.keyboard.press('Delete');
  await done();
  f = await save('지움.pdf'); P = pos(f);
  ok(P.length === 1, '고른 그림을 Delete → 페이지에서 지워짐(그림 ' + P.length + '개 남음)');
  //  ④ 되돌리기(Ctrl+Z) → 다시 2개
  await page.keyboard.press('Control+z');
  await page.waitForFunction(() => /되돌렸/.test(document.querySelector('#toast').textContent), null, { timeout: 30000 });
  f = await save('되돌림.pdf'); P = pos(f);
  ok(P.length === 2, 'Ctrl+Z → 지운 그림이 돌아옴(' + P.length + '개)');
  //  ⑤ 그림 복사(Ctrl+C) → 붙여넣기(Ctrl+V) → 새 그림 개체
  [cx, cy] = await scr(410, 340);
  await page.mouse.click(cx, cy);
  await page.waitForTimeout(300);
  await page.keyboard.press('Control+c');
  await page.waitForFunction(() => /복사했/.test(document.querySelector('#toast').textContent));
  [cx, cy] = await scr(300, 700);
  await page.mouse.click(cx, cy, { button: 'right' });
  await page.click('.ctxm button:has-text("여기에 붙여넣기")');
  await page.waitForFunction(() => window.__pdfReader.cur.ed && window.__pdfReader.cur.ed.objs.some((o) => o.t === 'image'), null, { timeout: 10000 });
  ok(true, '복사한 원래 그림을 붙여넣기 → 새 그림으로 들어감');
  //  ⑥ 다른 프로그램에서 복사한 글 → Ctrl+V → 글상자
  await R(() => { const dt = new DataTransfer(); dt.setData('text/plain', 'Pasted from Word 붙여넣기'); document.body.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true })); });
  await page.waitForFunction(() => window.__pdfReader.cur.ed.objs.some((o) => o.t === 'text' && /Pasted from Word/.test(o.text)), null, { timeout: 5000 });
  f = await save('글붙임.pdf');
  const ann = py('import sys;from pypdf import PdfReader;p=PdfReader(sys.argv[1]).pages[0];print([str(a.get_object().get("/Subtype"))+":"+str(a.get_object().get("/Contents")) for a in p.get("/Annots",[])])', f);
  ok(/FreeText:Pasted from Word 붙여넣기/.test(ann), '복사한 글을 Ctrl+V → 글상자(표준 FreeText 주석, 다른 프로그램에서도 보임)');
  //  ⑦ 페이지 빈 곳 오른쪽 단추 → 메뉴 → 여기에 글상자
  await page.click('#ribbon [data-cmd=hand]').catch(() => {});
  [cx, cy] = await scr(100, 150);
  await page.mouse.click(cx, cy, { button: 'right' });
  await page.waitForSelector('.ctxm');
  const items = await page.$$eval('.ctxm button', (bs) => bs.map((x) => x.textContent));
  ok(items.some((t) => /여기에 붙여넣기/.test(t)) && items.some((t) => /여기에 글상자/.test(t)) && items.some((t) => /개체 편집/.test(t)), '빈 곳 오른쪽 단추 메뉴: ' + items.join(' · '));
  await page.click('.ctxm button:has-text("여기에 글상자")');
  await page.waitForSelector('textarea.tedit');
  await page.keyboard.type('right click box');
  await page.mouse.click(5, 300);
  ok(await R(() => window.__pdfReader.cur.ed.objs.some((o) => o.t === 'text' && o.text === 'right click box')), '오른쪽 단추 → 그 자리에 글상자를 만들고 바로 씀');
  await page.screenshot({ path: path.join(out, 'objedit.png') });
  await b.close();
  console.log(fails ? '❌ 실패 ' + fails : '모두 통과');
  process.exit(fails ? 1 : 0);
})();
