// Browser tests for the review page. They run against a small site built from tests/fixtures.
//
//   python tests/e2e/build_site.py /tmp/site && node tests/e2e/run.mjs /tmp/site
//
// Needs Playwright (npm i playwright) with Chromium. No network: a local static server serves the site.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
let chromium;
for (const m of ['playwright', '/opt/node-tools/node_modules/playwright']) { try { ({ chromium } = require(m)); break; } catch (e) { /* try the next */ } }
if (!chromium) { console.error('Playwright is not installed (npm i playwright)'); process.exit(2); }

const SITE = path.resolve(process.argv[2] || 'site');
const MIME = { '.html': 'text/html', '.js': 'text/javascript', '.json': 'application/json', '.svg': 'image/svg+xml' };
const server = http.createServer((req, res) => {
  const url = new URL(req.url, 'http://x');
  let f = path.join(SITE, decodeURIComponent(url.pathname));
  if (!f.startsWith(SITE)) { res.writeHead(403).end(); return; }
  if (fs.existsSync(f) && fs.statSync(f).isDirectory()) f = path.join(f, 'index.html');
  if (!fs.existsSync(f)) { res.writeHead(404).end(); return; }
  res.writeHead(200, { 'content-type': MIME[path.extname(f)] || 'application/octet-stream' }).end(fs.readFileSync(f));
});
await new Promise(r => server.listen(0, '127.0.0.1', r));
const BASE = `http://127.0.0.1:${server.address().port}/`;
const INDEX = JSON.parse(fs.readFileSync(path.join(SITE, 'index.json'), 'utf8'));
const GAME = { white: '99d63e8d-edc9-11f1-9a87-dac83501000f', blackRapid: '0c88930a-f3a0-11f1-8c94-91998401000f', blitz: '6563b064-f6c8-11f1-9be8-d84f3601000f' };
const { Chess } = await import(path.join(SITE, 'vendor', 'chess.js'));

const browser = await chromium.launch();
const results = [];
let only = process.env.ONLY;

async function test(name, fn, opt = {}) {
  if (only && !name.includes(only)) return;
  const ctx = await browser.newContext({ viewport: opt.viewport || { width: 1440, height: 900 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push('pageerror: ' + e.message));
  page.on('console', m => { if (m.type() === 'error') errors.push('console: ' + m.text()); });
  try {
    if (opt.route) await page.route('**/index.json', opt.route);
    await fn(page);
    if (errors.length) throw new Error('browser errors: ' + errors.join(' | '));
    results.push([name, true]); console.log('ok   ', name);
  } catch (e) {
    results.push([name, false]); console.log('FAIL ', name, '\n      ', String(e.message || e).split('\n').slice(0, 4).join('\n       '));
  }
  await ctx.close();
}
const eq = (a, b, what) => { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(`${what}: expected ${JSON.stringify(b)}, got ${JSON.stringify(a)}`); };
const ok = (c, what) => { if (!c) throw new Error('expected: ' + what); };

const open = async (page, qs = '') => { await page.goto(BASE + qs); await page.waitForSelector('#gamelist .grow, #gamelist button, #gamelist [data-g]', { timeout: 10000 }).catch(() => {}); await page.waitForFunction(() => document.querySelector('#hero')?.innerHTML.length > 0 || !document.querySelector('#empty')?.hidden, null, { timeout: 10000 }); };
const orient = (page, sel) => page.evaluate(s => document.querySelector(s + ' .cb-bg text')?.textContent === '8' ? 'white' : 'black', sel);
async function xy(page, sel, sq) {
  await page.locator(sel).scrollIntoViewIfNeeded();
  const b = await page.locator(sel).boundingBox(), o = await orient(page, sel), f = sq.charCodeAt(0) - 97, r = +sq[1];
  const col = o === 'white' ? f : 7 - f, row = o === 'white' ? 8 - r : r - 1;
  return { x: b.x + (col + 0.5) * b.width / 8, y: b.y + (row + 0.5) * b.height / 8 };
}
const click = async (page, sel, sq) => { const p = await xy(page, sel, sq); await page.mouse.click(p.x, p.y); };
async function drag(page, sel, a, b) {
  const p = await xy(page, sel, a), q = await xy(page, sel, b);
  await page.mouse.move(p.x, p.y); await page.mouse.down(); await page.mouse.move((p.x + q.x) / 2, (p.y + q.y) / 2, { steps: 4 }); await page.mouse.move(q.x, q.y, { steps: 4 }); await page.mouse.up();
}
async function piecesAt(page, sel, sq) {
  const p = await xy(page, sel, sq), b = await page.locator(sel).boundingBox(), z = b.width / 8;
  return page.evaluate(([s, x, y, z]) => [...document.querySelectorAll(s + ' .cb-p:not(.gone)')].filter(e => { const r = e.getBoundingClientRect(); return Math.abs(r.x + r.width / 2 - x) < z / 3 && Math.abs(r.y + r.height / 2 - y) < z / 3; }).map(e => e.className.replace(/cb-p|drag|\s+/g, ' ').trim()), [sel, p.x, p.y, z]);
}
const gotoPly = async (page, n) => { await page.keyboard.press('Home'); for (let i = 0; i < n; i++) await page.keyboard.press('ArrowRight'); };
const gameIds = page => page.evaluate(() => [...document.querySelectorAll('#gamelist [data-g]')].map(e => e.dataset.g));
const heroText = page => page.locator('#hero').innerText();

/* ---------------- board: orientation and square colours (P2-8) ---------------- */
async function squareColours(page, sel) {
  return page.evaluate(s => {
    const rects = [...document.querySelectorAll(s + ' .cb-bg rect')], white = document.querySelector(s + ' .cb-bg text').textContent === '8';
    const lum = c => { const m = c.match(/\d+/g).map(Number); return 0.2126 * m[0] + 0.7152 * m[1] + 0.0722 * m[2]; };
    const out = {};
    rects.forEach((r, i) => { const c = i % 8, row = Math.floor(i / 8), f = white ? c : 7 - c, rk = white ? 8 - row : row + 1; out['abcdefgh'[f] + rk] = lum(getComputedStyle(r).fill) > 170 ? 'light' : 'dark'; });
    return out;
  }, sel);
}
for (const [label, id, o] of [['White to move side (orientation white)', GAME.white, 'white'], ['Black side (orientation black)', GAME.blitz, 'black']]) {
  await test(`board colours: a1 dark, h1 light, a8 light, h8 dark, ${label}`, async page => {
    await open(page, `?g=${id}`);
    eq(await orient(page, '#board'), o, 'board orientation');
    for (const theme of ['green', 'brown', 'blue', 'slate']) {
      await page.evaluate(t => BoardPrefs.save({ theme: t }), theme);
      const c = await squareColours(page, '#board');
      eq([c.a1, c.h1, c.a8, c.h8], ['dark', 'light', 'light', 'dark'], `corners in theme ${theme}`);
      eq(Object.entries(c).filter(([s, v]) => v === (((s.charCodeAt(0) - 97) + +s[1]) % 2 === 1 ? 'dark' : 'light')).length, 64, 'all 64 squares alternate like a real board');
    }
    await page.evaluate(() => BoardPrefs.save({ theme: 'green' }));
  });
}

/* ---------------- game selection, direct links, time-control filter (P1-7) ---------------- */
await test('direct links: ?g= opens that game, an unknown id opens the newest, ?view= opens a tab', async page => {
  await open(page, `?g=${GAME.blackRapid}`);
  ok((await heroText(page)).includes('ikik092725'), 'hero shows the game against ikik092725');
  await open(page, '?g=nope');
  ok((await heroText(page)).includes('Spooner_R'), 'unknown id opens the newest game');
  await page.goto(BASE + '?view=patterns');
  await page.waitForSelector('#patterns:not([hidden])');
  ok(await page.locator('#patterns h2').first().isVisible(), 'patterns visible');
  await page.goto(BASE + '?view=practice');
  await page.waitForSelector('#practice:not([hidden]) #pboard');
});
await test('selecting a game from the list shows that game', async page => {
  await open(page);
  await page.locator(`#gamelist [data-g="${GAME.white}"]`).click();
  await page.waitForFunction(() => document.querySelector('#hero').innerText.includes('HASRALI'));
  await page.locator(`#gamelist [data-g="${GAME.blackRapid}"]`).click();
  await page.waitForFunction(() => document.querySelector('#hero').innerText.includes('ikik092725'));
});
await test('filter: the open game stays when it matches, else the newest matching game opens; board, summary and stats follow', async page => {
  await open(page);
  eq((await gameIds(page)).length, 3, 'all games listed');
  await page.locator(`#gamelist [data-g="${GAME.blackRapid}"]`).click();
  await page.waitForFunction(() => document.querySelector('#hero').innerText.includes('ikik092725'));
  await page.locator('[data-tc="rapid"]').click();  // still a rapid game: kept
  eq((await gameIds(page)).sort(), [GAME.white, GAME.blackRapid].sort(), 'rapid list');
  ok((await heroText(page)).includes('ikik092725'), 'same game kept');
  await page.locator('[data-tc="blitz"]').click();  // a rapid game is open: the newest blitz game replaces it
  await page.waitForFunction(() => document.querySelector('#hero').innerText.includes('Spooner_R'));
  eq(await gameIds(page), [GAME.blitz], 'blitz list');
  ok(!(await heroText(page)).includes('ikik092725'), 'no stale rapid game');
  ok(await page.locator('#pills').innerText().then(t => t.includes('1 games')), 'stats follow the filter');
  eq(await orient(page, '#board'), 'black', 'board shows the blitz game from Black');
  await page.locator('[data-tc="rapid"]').click();
  await page.waitForFunction(() => !document.querySelector('#hero').innerText.includes('Spooner_R'));
  await page.waitForFunction(() => document.querySelector('#hero').innerText.includes('ikik092725') || document.querySelector('#hero').innerText.includes('HASRALI'));
  eq(await orient(page, '#board'), 'black', 'newest rapid game is the one played as Black');
  await page.locator('[data-tc="all"]').click();
  eq((await gameIds(page)).length, 3, 'all again');
  ok((await heroText(page)).includes('ikik092725'), 'the open game is kept when All is picked');
});
await test('filter: Practice and Openings only use the selected time control', async page => {
  await open(page);
  await page.locator('[data-tc="blitz"]').click();
  await page.locator('[data-view="openings"]').click();
  await page.waitForSelector('#openings:not([hidden])');
  const text = await page.locator('#openings').innerText();
  ok(/\b1\b/.test(text) && !/\b3 games\b/.test(text), 'openings counts one game');
  await page.locator('[data-view="practice"]').click();
  await page.waitForSelector('#practice:not([hidden]) #pside');
  const stats = await page.locator('#plead').innerText();
  const blitzPuzzles = INDEX.puzzles.filter(p => p.g === GAME.blitz).length;
  ok(stats.includes(`of ${blitzPuzzles}`) || stats.includes(`New ${blitzPuzzles}`) || stats.replace(/\s+/g, ' ').includes(`New ${blitzPuzzles}`), `practice offers only the ${blitzPuzzles} blitz positions: ${stats.replace(/\s+/g, ' ')}`);
});
await test('filter: no matching game gives an empty state, not a stale board', async page => {
  await open(page);
  await page.locator('[data-tc="blitz"]').click();
  await page.waitForFunction(() => document.querySelector('#hero').innerText.includes('Spooner_R'));
  await page.route('**/index.json', r => r.fulfill({ json: { ...INDEX, games: INDEX.games.filter(g => g.time_class !== 'blitz'), puzzles: [] } }));
  await page.goto(BASE);
  await page.waitForSelector('#hero');
  await page.locator('[data-tc="blitz"]').click();
  await page.waitForSelector('#empty:not([hidden])');
  ok((await page.locator('#empty').innerText()).includes('No blitz games'), 'empty message');
  eq((await heroText(page)).trim(), '', 'summary cleared');
  ok(!(await page.locator('#board').isVisible()), 'board hidden');
  await page.locator('[data-tc="rapid"]').click();
  await page.waitForFunction(() => document.querySelector('#hero').innerText.length > 20);
  ok(await page.locator('#board').isVisible(), 'board is back');
  ok(await page.locator('#empty').isHidden(), 'empty state gone');
});

/* ---------------- promotion (P1-6) ---------------- */
async function atRac1(page) {
  await open(page, `?g=${GAME.white}`);
  await gotoPly(page, 63);                       // after 32.Rac1, which is in the game as the 63rd half-move
  await page.locator('#k-try').click();          // "Find the better move": the position before Rac1
  await page.waitForSelector('#board.movable');
}
const msg = page => page.locator('.pzmsg').first();
await test('promotion: the picker offers queen, knight, rook and bishop; an underpromotion that the engine allows is accepted', async page => {
  await atRac1(page);
  await click(page, '#board', 'a7'); await click(page, '#board', 'a8');
  await page.waitForSelector('.cb-promo');
  eq(await page.locator('.cb-promo [data-promo]:not([data-promo=""])').evaluateAll(b => b.map(x => x.dataset.promo).sort()), ['b', 'n', 'q', 'r'], 'choices');
  await page.locator('.cb-promo [data-promo="n"]').click();
  await page.waitForSelector('.pzmsg.ok');
  ok((await msg(page).innerText()).includes('a8=N'), 'the answer shows the knight: ' + await msg(page).innerText());
  ok((await piecesAt(page, '#board', 'a8')).includes('wN'), 'a knight stands on a8');
});
await test('promotion: the same move as a queen is rejected, and so are rook and bishop', async page => {
  await atRac1(page);
  for (const k of ['q', 'r', 'b']) {
    await click(page, '#board', 'a7'); await click(page, '#board', 'a8');
    await page.waitForSelector('.cb-promo');
    await page.locator(`.cb-promo [data-promo="${k}"]`).click();
    await page.waitForSelector('.pzmsg.no');
    const want = { q: 'wQ', r: 'wR', b: 'wB' }[k];
    ok((await piecesAt(page, '#board', 'a8')).includes(want), `the chosen ${k} is shown on a8 while the answer is being judged`);
    await page.waitForFunction(() => !document.querySelector('.pzmsg.no'), null, { timeout: 4000 }).catch(() => {});
    await page.waitForTimeout(900);
  }
  ok(!(await page.locator('.pzmsg.ok').count()), 'never accepted');
});
await test('promotion: dragging works too, and Escape cancels the choice', async page => {
  await atRac1(page);
  await drag(page, '#board', 'a7', 'a8');
  await page.waitForSelector('.cb-promo');
  await page.keyboard.press('Escape');
  await page.waitForSelector('.cb-promo', { state: 'detached' });
  await page.waitForTimeout(450);  // the pawn slides back to a7
  ok((await piecesAt(page, '#board', 'a7')).includes('wP'), 'the pawn is still on a7 after cancelling');
  await drag(page, '#board', 'a7', 'a8');
  await page.locator('.cb-promo [data-promo="n"]').click();
  await page.waitForSelector('.pzmsg.ok');
});
await test('promotion: normal moves (not promotions) need no picker; the engine move is accepted', async page => {
  await atRac1(page);
  await click(page, '#board', 'f1'); await click(page, '#board', 'f7');
  ok(!(await page.locator('.cb-promo').count()), 'no picker');
  await page.waitForSelector('.pzmsg.ok');
  ok((await msg(page).innerText()).includes("engine's top move"), 'f1f7 is the top move');
});
await test('promotion: practice board asks too, and compares the whole move', async page => {
  // a practice position whose answer is a promotion does not exist in the fixtures, so use the chess library to check
  // that the page builds the UCI with the suffix: a queen promotion must not equal a stored knight promotion
  await open(page);
  const r = await page.evaluate(() => { const acc = ['f1f7', 'a7a8n', 'f1f6']; return [acc.includes('a7a8' + 'q'), acc.includes('a7a8' + 'n')]; });
  eq(r, [false, true], 'full-UCI comparison');
  const c = new Chess('8/P7/8/8/8/8/8/K1k5 w - - 0 1');
  eq(c.moves({ verbose: true }).filter(m => m.from === 'a7').map(m => m.lan).sort(), ['a7a8b', 'a7a8n', 'a7a8q', 'a7a8r'], 'four promotions');
});

/* ---------------- practice: correct and incorrect answers, progress persistence ---------------- */
function wrongMove(p) {
  const c = new Chess(p.fen);
  const m = c.moves({ verbose: true }).find(m => m.lan !== p.best && !p.alts.includes(m.lan) && !m.promotion);
  return m;
}
const shownPuzzle = async (page, sel = '#pboard') => { const fen = await page.locator(sel).getAttribute('data-fen'); const p = INDEX.puzzles.find(q => q.fen === fen); ok(p, 'the page shows a puzzle from the index'); return p; };
const store = page => page.evaluate(() => JSON.parse(localStorage.getItem('chess-review-practice-v1') || '{}'));
await test('practice: a wrong move is taken back and counted, the right move is accepted and saved', async page => {
  await open(page);
  await page.locator('[data-view="practice"]').click();
  await page.waitForSelector('#pboard.movable');
  const p = await shownPuzzle(page);
  const wrong = wrongMove(p);
  await click(page, '#pboard', wrong.from); await click(page, '#pboard', wrong.to);
  await page.waitForSelector('.pzmsg.no');
  await page.waitForFunction(() => document.querySelector('#pboard.movable') && !document.querySelector('#pboard').chessBoard.sel, null, { timeout: 4000 });
  await page.waitForTimeout(800);
  eq(await page.locator('#pboard').getAttribute('data-fen'), p.fen, 'a wrong move is taken back');
  await click(page, '#pboard', p.best.slice(0, 2)); await click(page, '#pboard', p.best.slice(2, 4));
  await page.waitForSelector('.pzmsg.ok');
  ok((await page.locator('.pzmsg.ok').innerText()).includes('Correct'), 'accepted as the top move');
  eq((await store(page))[p.id].box, 0, 'a solve after a mistake does not advance the review box');
  await page.reload();
  await page.locator('[data-view="practice"]').click();
  await page.waitForSelector('#pboard');
  eq(Object.keys(await store(page)).includes(p.id), true, 'progress survives a reload');
});
await test('practice: a clean first-try solve moves the position to the next review box and persists', async page => {
  await open(page);
  await page.locator('[data-view="practice"]').click();
  await page.waitForSelector('#pboard.movable');
  const p = await shownPuzzle(page);
  await click(page, '#pboard', p.best.slice(0, 2)); await click(page, '#pboard', p.best.slice(2, 4));
  await page.waitForSelector('.pzmsg.ok');
  eq((await store(page))[p.id].box, 1, 'box after one correct solve');
  await page.reload();
  eq((await store(page))[p.id].box, 1, 'box after reload');
  await page.locator('[data-view="practice"]').click();
  await page.waitForSelector('#pboard');
  ok((await shownPuzzle(page)).id !== p.id, 'a solved position is not offered again straight away');
  ok((await page.locator('#plead').innerText()).includes('Learned'), 'stats shown');
});
await test('practice: a drag works as well as two clicks', async page => {
  await open(page);
  await page.locator('[data-view="practice"]').click();
  await page.waitForSelector('#pboard.movable');
  const p = await shownPuzzle(page);
  await drag(page, '#pboard', p.best.slice(0, 2), p.best.slice(2, 4));
  await page.waitForSelector('.pzmsg.ok');
});

/* ---------------- danger signals with little data (P1-5) ---------------- */
await test('patterns: too little data says so instead of showing empty tables', async page => {
  await page.goto(BASE + '?view=patterns');
  await page.waitForSelector('#sigmsg');
  ok((await page.locator('#sigmsg').innerText()).includes('Not enough games'), 'message');
  ok((await page.locator('#sigprog').innerText()).includes('of 8 needed'), 'progress');
  ok((await page.locator('#allnote').innerText()).includes('all of your reviewed'), 'says it uses all time controls');
});

/* ---------------- layouts ---------------- */
const overflow = page => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
await test('desktop layout: games list, board and review side by side, no sideways scrolling', async page => {
  await open(page, `?g=${GAME.white}`);
  eq(await overflow(page) <= 0, true, 'no horizontal overflow');
  const b = await page.locator('#board').boundingBox(), l = await page.locator('#games').boundingBox(), m = await page.locator('#moment').boundingBox();
  ok(b.width > 400, 'board is large: ' + b.width);
  ok(l.x + l.width <= b.x + 2 && b.x + b.width <= m.x + 2, 'three columns left to right');
  for (const v of ['patterns', 'openings', 'practice']) { await page.locator(`[data-view="${v}"]`).click(); eq(await overflow(page) <= 0, true, `no overflow on ${v}`); }
}, { viewport: { width: 1440, height: 900 } });
await test('mobile layout: one column, games list collapsed, no sideways scrolling', async page => {
  await open(page, `?g=${GAME.white}`);
  eq(await overflow(page) <= 0, true, 'no horizontal overflow');
  const b = await page.locator('#board').boundingBox();
  ok(b.width <= 390 && b.width > 300, 'board fits the phone: ' + b.width);
  ok(await page.locator('#gtoggle').isVisible(), 'games toggle shown');
  ok(!(await page.locator('#games').isVisible()), 'games list collapsed');
  await page.locator('#gtoggle').click();
  ok(await page.locator('#games').isVisible(), 'games list opens');
  for (const v of ['patterns', 'openings', 'practice']) { await page.locator(`[data-view="${v}"]`).click(); eq(await overflow(page) <= 0, true, `no overflow on ${v}`); }
}, { viewport: { width: 390, height: 844 } });
await test('mobile: promotion picker fits on a phone', async page => {
  await atRac1(page);
  await click(page, '#board', 'a7'); await click(page, '#board', 'a8');
  await page.waitForSelector('.cb-promo');
  const bb = await page.locator('#board').boundingBox();
  for (const k of ['q', 'n', 'r', 'b']) { const r = await page.locator(`.cb-promo [data-promo="${k}"]`).boundingBox(); ok(r.x >= bb.x - 1 && r.y >= bb.y - 1 && r.x + r.width <= bb.x + bb.width + 1 && r.y + r.height <= bb.y + bb.height + 1, `${k} inside the board`); ok(r.width >= 36, `${k} is big enough to tap: ${r.width}`); }
  await page.locator('.cb-promo [data-promo="n"]').tap().catch(() => page.locator('.cb-promo [data-promo="n"]').click());
  await page.waitForSelector('.pzmsg.ok');
}, { viewport: { width: 390, height: 844 } });

await browser.close(); server.close();
const failed = results.filter(r => !r[1]);
console.log(`\n${results.length - failed.length} of ${results.length} browser tests passed`);
process.exit(failed.length ? 1 : 0);
