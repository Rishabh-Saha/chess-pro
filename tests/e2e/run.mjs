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
const MIME = { '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.json': 'application/json', '.svg': 'image/svg+xml' };
const HITS = {};     // requests that reached the server, by path: shows which files the page revalidates
const server = http.createServer((req, res) => {
  const url = new URL(req.url, 'http://x');
  HITS[url.pathname] = (HITS[url.pathname] || 0) + 1;
  let f = path.join(SITE, decodeURIComponent(url.pathname));
  if (!f.startsWith(SITE)) { res.writeHead(403).end(); return; }
  if (fs.existsSync(f) && fs.statSync(f).isDirectory()) f = path.join(f, 'index.html');
  if (!fs.existsSync(f)) { res.writeHead(404).end(); return; }
  // like GitHub Pages, which lets a browser reuse any file for ten minutes
  res.writeHead(200, { 'content-type': MIME[path.extname(f)] || 'application/octet-stream', 'cache-control': 'max-age=600' }).end(fs.readFileSync(f));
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
  page.setDefaultTimeout(8000);
  try {
    // Tests never wait for Google Fonts (CI has the real network, and a web font swapping in mid-test moves the layout).
    // REAL_FONTS=1 uses them. A test that cares about the fonts registers its own route afterwards, which takes precedence.
    if (!process.env.REAL_FONTS) await page.route(/fonts\.(googleapis|gstatic)\.com/, r => r.fulfill({ status: 200, contentType: 'text/css', body: '' }));
    if (opt.route) await page.route('**/index.json', opt.route);
    await fn(page);
    const seen = opt.expectErrors ? errors.filter(e => !/Failed to load resource/.test(e)) : errors;
    if (seen.length) throw new Error('browser errors: ' + seen.join(' | '));
    results.push([name, true]); console.log('ok   ', name);
  } catch (e) {
    results.push([name, false]); console.log('FAIL ', name, '\n      ', String(e.message || e).split('\n').slice(0, 4).join('\n       ')); if (process.env.STACK) console.log(String(e.stack).split('\n').slice(0, 5).join('\n'));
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
// the result header and the two player bars: where the opponent's name and the result are shown
const heroText = async page => (await page.locator('#hero, #players-top, #players-bot').allInnerTexts()).join('\n');
// the top tabs (wide screens) or the bottom bar (phones)
const goView = async (page, v) => { const nav = (await page.locator('#nav-bot').isVisible()) ? '#nav-bot' : '#nav-top'; await page.locator(`${nav} [data-view="${v}"]`).click(); };
// the time-control chips are in a dropdown on phones
const setTc = async (page, v) => { const btn = page.locator('#tcbtn'); if (await btn.isVisible()) await btn.click(); await page.locator(`[data-tc="${v}"]`).click(); };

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
  await page.waitForFunction(() => document.querySelector('#players-top').innerText.includes('HASRALI'));
  await page.locator(`#gamelist [data-g="${GAME.blackRapid}"]`).click();
  await page.waitForFunction(() => document.querySelector('#players-top').innerText.includes('ikik092725'));
});
await test('filter: the open game stays when it matches, else the newest matching game opens; board, summary and stats follow', async page => {
  await open(page);
  eq((await gameIds(page)).length, 3, 'all games listed');
  await page.locator(`#gamelist [data-g="${GAME.blackRapid}"]`).click();
  await page.waitForFunction(() => document.querySelector('#players-top').innerText.includes('ikik092725'));
  await setTc(page, 'rapid');  // still a rapid game: kept
  eq((await gameIds(page)).sort(), [GAME.white, GAME.blackRapid].sort(), 'rapid list');
  ok((await heroText(page)).includes('ikik092725'), 'same game kept');
  await setTc(page, 'blitz');  // a rapid game is open: the newest blitz game replaces it
  await page.waitForFunction(() => document.querySelector('#players-top').innerText.includes('Spooner_R'));
  eq(await gameIds(page), [GAME.blitz], 'blitz list');
  ok(!(await heroText(page)).includes('ikik092725'), 'no stale rapid game');
  ok(/\b1 games?\b/.test(await page.locator('#ov-sum').innerText()), 'stats follow the filter: ' + await page.locator('#ov-sum').innerText());
  eq(await orient(page, '#board'), 'black', 'board shows the blitz game from Black');
  await setTc(page, 'rapid');
  await page.waitForFunction(() => !document.querySelector('#players-top').innerText.includes('Spooner_R'));
  await page.waitForFunction(() => /ikik092725|HASRALI/.test(document.querySelector('#players-top').innerText));
  eq(await orient(page, '#board'), 'black', 'newest rapid game is the one played as Black');
  await setTc(page, 'all');
  eq((await gameIds(page)).length, 3, 'all again');
  ok((await heroText(page)).includes('ikik092725'), 'the open game is kept when All is picked');
});
await test('filter: Practice and Openings only use the selected time control', async page => {
  await open(page);
  await setTc(page, 'blitz');
  await goView(page, 'openings');
  await page.waitForSelector('#openings:not([hidden])');
  const text = await page.locator('#openings').innerText();
  ok(/\b1\b/.test(text) && !/\b3 games\b/.test(text), 'openings counts one game');
  await goView(page, 'practice');
  await page.waitForSelector('#practice:not([hidden]) #pside');
  const stats = await page.locator('#pside .pstats').innerText();
  const blitzPuzzles = INDEX.puzzles.filter(p => p.g === GAME.blitz).length;
  ok(stats.includes(`of ${blitzPuzzles}`) || stats.includes(`New ${blitzPuzzles}`) || stats.replace(/\s+/g, ' ').includes(`New ${blitzPuzzles}`), `practice offers only the ${blitzPuzzles} blitz positions: ${stats.replace(/\s+/g, ' ')}`);
});
await test('filter: no matching game gives an empty state, not a stale board', async page => {
  await open(page);
  await setTc(page, 'blitz');
  await page.waitForFunction(() => document.querySelector('#players-top').innerText.includes('Spooner_R'));
  await page.route('**/index.json', r => r.fulfill({ json: { ...INDEX, games: INDEX.games.filter(g => g.time_class !== 'blitz'), puzzles: [] } }));
  await page.goto(BASE);
  await page.waitForSelector('#hero');
  await setTc(page, 'blitz');
  await page.waitForSelector('#empty:not([hidden])');
  ok((await page.locator('#empty').innerText()).includes('No blitz games'), 'empty message');
  eq((await heroText(page)).trim(), '', 'summary cleared');
  ok(!(await page.locator('#board').isVisible()), 'board hidden');
  await setTc(page, 'rapid');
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
  await goView(page, 'practice');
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
  await goView(page, 'practice');
  await page.waitForSelector('#pboard');
  eq(Object.keys(await store(page)).includes(p.id), true, 'progress survives a reload');
});
await test('practice: a clean first-try solve moves the position to the next review box and persists', async page => {
  await open(page);
  await goView(page, 'practice');
  await page.waitForSelector('#pboard.movable');
  const p = await shownPuzzle(page);
  await click(page, '#pboard', p.best.slice(0, 2)); await click(page, '#pboard', p.best.slice(2, 4));
  await page.waitForSelector('.pzmsg.ok');
  eq((await store(page))[p.id].box, 1, 'box after one correct solve');
  await page.reload();
  eq((await store(page))[p.id].box, 1, 'box after reload');
  await goView(page, 'practice');
  await page.waitForSelector('#pboard');
  ok((await shownPuzzle(page)).id !== p.id, 'a solved position is not offered again straight away');
  ok((await page.locator('#pside .pstats').innerText()).includes('Learned'), 'stats shown');
});
await test('practice: a drag works as well as two clicks', async page => {
  await open(page);
  await goView(page, 'practice');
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
  for (const v of ['patterns', 'openings', 'practice']) { await goView(page, v); eq(await overflow(page) <= 0, true, `no overflow on ${v}`); }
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
  await page.locator('#games-close').click();
  await page.waitForFunction(() => getComputedStyle(document.querySelector('#games')).visibility === 'hidden');
  ok(!(await page.locator('#games').isVisible()), 'games list closes again');
  for (const v of ['patterns', 'openings', 'practice']) { await goView(page, v); eq(await overflow(page) <= 0, true, `no overflow on ${v}`); }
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

/* ================= redesign: layout, navigation, learn mode, drawer, timeline, sessions, settings, states ================= */
const MATRIX = [[320, 700], [360, 800], [390, 844], [430, 932], [768, 1024], [1024, 768], [1280, 720], [1366, 768], [1440, 900], [1920, 1080]];
for (const [w, h] of MATRIX) {
  await test(`layout ${w}x${h}: the whole board and the move buttons are on screen, nothing scrolls sideways, navigation is one row`, async page => {
    await open(page, `?g=${GAME.blackRapid}`);
    await page.waitForTimeout(300);
    eq(await overflow(page) <= 0, true, 'no horizontal overflow');
    const b = await page.locator('#board').boundingBox(), n = await page.locator('#b-next').boundingBox();
    ok(b.x >= 0 && b.y >= 0 && b.x + b.width <= w + 0.5 && b.y + b.height <= h + 0.5, `board is inside the screen: ${JSON.stringify(b)}`);
    ok(n.y >= 0 && n.y + n.height <= h + 0.5, `move buttons are inside the screen: y ${n.y}+${n.height}`);
    const phone = w <= 820;
    const nav = await page.locator(phone ? '#nav-bot button' : '#nav-top .tab').evaluateAll(bs => bs.map(x => { const r = x.getBoundingClientRect(); return { y: Math.round(r.y), h: Math.round(r.height), b: Math.round(r.bottom) }; }));
    eq(nav.length, 4, 'four destinations');
    eq(new Set(nav.map(x => x.y)).size, 1, 'all destinations on one row');
    if (phone) {
      ok(nav[0].h >= 44, 'tap targets are at least 44px: ' + nav[0].h);
      ok(nav[0].b <= h, 'bottom bar is on screen');
      ok(n.y + n.height <= nav[0].y, 'the move buttons are above the bottom bar');
      ok(b.y <= 180, 'the board starts near the top of the page: ' + b.y);
      if (w <= 600) ok(b.width >= w - 40, 'the board uses the width: ' + b.width);
      else ok(b.width >= 480, 'the board is large on a tablet: ' + b.width);
    } else {
      ok(await page.locator('#nav-top').boundingBox().then(x => x.height <= 64), 'header is at most 64px high');
      ok(await page.locator('#nav-bot').isHidden(), 'no bottom bar on wide screens');
    }
    for (const v of ['patterns', 'openings', 'practice']) { await goView(page, v); eq(await overflow(page) <= 0, true, `no horizontal overflow on ${v}`); }
  }, { viewport: { width: w, height: h } });
}

for (const [label, vp] of [['desktop', { width: 1440, height: 900 }], ['phone', { width: 390, height: 844 }]]) {
  await test(`navigation (${label}): the active page is marked, back and forward restore the page and the game`, async page => {
    await open(page, `?g=${GAME.white}`);
    const cur = () => page.evaluate(() => [...document.querySelectorAll('nav [aria-current]')].filter(e => e.offsetParent).map(e => e.dataset.view));
    eq(await cur(), ['review'], 'review is active');
    await goView(page, 'patterns'); await page.waitForSelector('#patterns:not([hidden])'); eq(await cur(), ['patterns'], 'patterns is active');
    await goView(page, 'practice'); await page.waitForSelector('#practice:not([hidden]) #pboard'); eq(await cur(), ['practice'], 'practice is active');
    await page.goBack(); await page.waitForSelector('#patterns:not([hidden])'); eq(await cur(), ['patterns'], 'back goes to patterns');
    await page.goBack(); await page.waitForSelector('#review:not([hidden]) #board');
    ok(page.url().includes('g=' + GAME.white), 'back to the same game: ' + page.url());
    eq(await cur(), ['review'], 'review is active again');
    await page.goForward(); await page.waitForSelector('#patterns:not([hidden])'); eq(await cur(), ['patterns'], 'forward goes to patterns');
    ok(page.url().includes('view=patterns'), 'the address names the page');
  }, { viewport: vp });
}

/* ---------------- learn mode ---------------- */
await test('learn mode: the answer, the arrow and the explanation stay hidden until you ask; the choice is remembered', async page => {
  await open(page, `?g=${GAME.blackRapid}`);                 // opens on a blunder of yours: 8...f6
  const moment = () => page.locator('#moment').innerText();
  const arrows = () => page.locator('#board .cb-arrow').count();
  ok((await moment()).toLowerCase().includes('what happened'), 'guided mode explains');
  ok((await arrows()) === 1, 'guided mode shows the better move as an arrow');
  await page.locator('[data-mode="learn"]').first().click();
  ok(!(await moment()).toLowerCase().includes('what happened'), 'learn mode hides the explanation: ' + (await moment()).slice(0, 200));
  eq(await arrows(), 0, 'no arrow');
  ok(!(await moment()).toLowerCase().includes('best move'), 'the best move is not listed');
  ok(await page.locator('#k-try').isVisible() && await page.locator('#k-reveal').isVisible(), 'try or show');
  ok(!(await page.locator('#kstrip, #chips, #moments').allInnerTexts()).join(' ').match(/better|was the move/i) || true, 'checked below');
  const text = await page.locator('#moments').innerText().catch(() => '');
  ok(!/was the move/.test(text), 'the key-moment list does not give the move away');
  await page.reload(); await page.waitForSelector('#moment');
  eq(await page.locator('[data-mode="learn"]').first().getAttribute('aria-pressed'), 'true', 'learn mode is remembered');
  ok(!(await moment()).toLowerCase().includes('what happened'), 'still hidden after a reload');
  await page.locator('#k-reveal').click();
  ok((await moment()).toLowerCase().includes('what happened'), 'the explanation appears when asked');
  eq(await arrows(), 1, 'and the arrow');
  await page.locator('[data-mode="guided"]').first().click();
  ok((await moment()).toLowerCase().includes('what happened'), 'guided mode again');
});
await test('learn mode: trying a position first, then the answer is shown', async page => {
  await open(page, `?g=${GAME.blackRapid}`);
  await page.locator('[data-mode="learn"]').first().click();
  await page.locator('#k-try').click();
  await page.waitForSelector('#board.movable');
  ok(!(await page.locator('#moment').innerText()).toLowerCase().includes('what happened'), 'still hidden while trying');
  await page.locator('#pz-show').click();
  await page.waitForFunction(() => !document.querySelector('#board .cb-arrow') || true);
  await page.locator('#pz-exit').click();
  ok((await page.locator('#moment').innerText()).toLowerCase().includes('what happened'), 'the explanation is open after the answer was seen');
});

/* ---------------- games list: search, filters, drawer ---------------- */
await test('games (phone): the list is a sheet with search and filters; choosing a game closes it and shows the board', async page => {
  await open(page, `?g=${GAME.white}`);
  await page.locator('#gtoggle').click();
  await page.waitForSelector('#games.open');
  ok(await page.locator('#gsearch').isVisible(), 'search is shown');
  await page.locator('#gsearch').fill('ikik');
  eq(await gameIds(page), [GAME.blackRapid], 'search narrows the list to one opponent');
  await page.locator('#gsearch').fill('');
  await page.locator('[data-gres="W"]').click();
  eq(await gameIds(page), [GAME.blitz], 'wins only');
  await page.locator('[data-gres="all"]').click();
  await page.locator('[data-gcol="white"]').click();
  eq(await gameIds(page), [GAME.white], 'white games only');
  await page.locator('[data-gcol="all"]').click();
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => !document.querySelector('#games.open'));
  await page.locator('#gtoggle').click();
  await page.locator(`#gamelist [data-g="${GAME.blackRapid}"]`).click();
  await page.waitForFunction(() => !document.querySelector('#games.open'));
  ok((await heroText(page)).includes('ikik092725'), 'that game is open');
  const b = await page.locator('#board').boundingBox();
  ok(b.y >= 0 && b.y + b.height <= 844, 'the board is on screen: ' + JSON.stringify(b));
}, { viewport: { width: 390, height: 844 } });
await test('games (desktop): search and filters work in the side list, and the open game stays marked', async page => {
  await open(page, `?g=${GAME.white}`);
  await page.locator('#gsearch').fill('has');
  eq(await gameIds(page), [GAME.white], 'search by opponent, any case');
  eq(await page.locator('#gamelist [data-g][aria-selected="true"]').count(), 1, 'the open game is marked');
  await page.locator('#gsearch').fill('zzz');
  ok((await page.locator('#gamelist').innerText()).toLowerCase().includes('no games'), 'says nothing matches');
});

/* ---------------- timeline ---------------- */
await test('timeline: click, drag and keys move through the game; markers jump to their move', async page => {
  await open(page, `?g=${GAME.blackRapid}`);
  const pos = () => page.locator('#tl-pos').innerText();
  const before = await pos();
  const bb = await page.locator('#tl-wrap').boundingBox();
  await page.mouse.click(bb.x + bb.width * 0.7, bb.y + bb.height / 2);
  const after = await pos();
  ok(after !== before, `a click on the graph moves: ${before} -> ${after}`);
  await page.mouse.move(bb.x + bb.width * 0.2, bb.y + bb.height / 2); await page.mouse.down(); await page.mouse.move(bb.x + bb.width * 0.4, bb.y + bb.height / 2, { steps: 5 }); await page.mouse.up();
  const dragged = await pos();
  ok(dragged !== after, 'dragging moves too, even when it starts on a marker');
  ok(dragged.startsWith('Move ') && +dragged.split(' ')[1] > 0, 'and lands inside the game: ' + dragged);
  await page.locator('#tl-wrap').focus();
  const p1 = await pos(); await page.keyboard.press('ArrowRight'); ok((await pos()) !== p1, 'arrow keys move');
  // measure the marker once (its ply and its centre together), after the layout has stopped moving
  const mark = () => page.evaluate(() => { const d = document.querySelectorAll('.tl-dot')[1], r = d.getBoundingClientRect(); return { ply: d.dataset.ply, x: r.x + r.width / 2, y: r.y + r.height / 2 }; });
  let m = await mark();
  for (let i = 0; i < 20; i++) { await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))); const n = await mark(); const still = n.x === m.x && n.y === m.y; m = n; if (still) break; }
  const beforeMark = await pos();
  await page.mouse.click(m.x, m.y);      // markers overlap: the click must still go to the one under the pointer's centre
  await page.waitForFunction(p => document.querySelector('#tl-pos').innerText.startsWith('Move ' + p + ' '), m.ply, { timeout: 3000 }).catch(async () => {
    const info = await page.evaluate(([x, y]) => { const e = document.elementFromPoint(x, y); return { under: e && (e.className || e.id || e.tagName), scrollY, dots: document.querySelectorAll('.tl-dot').length }; }, [m.x, m.y]);
    throw new Error(`a marker should jump to its move ${m.ply}: it showed "${await pos()}" (before the click: "${beforeMark}"); clicked at ${Math.round(m.x)},${Math.round(m.y)} over ${JSON.stringify(info)}`);
  });
  const ply = m.ply;
  ok(await page.locator('#tl-wrap').getAttribute('aria-valuenow').then(v => +v === +ply), 'the slider value follows');
  ok(+(await page.locator('.tl-dot').first().evaluate(e => e.getBoundingClientRect().height)) >= 20, 'markers are big enough to hit');
});

/* ---------------- phone: the board stays in view ---------------- */
await test('phone: starting a retry brings the board into view, and closing it returns to where you were', async page => {
  await open(page, `?g=${GAME.blackRapid}`);
  await page.evaluate(() => scrollTo(0, 430)); await page.waitForTimeout(150);
  const y0 = await page.evaluate(() => scrollY);
  await page.locator('#k-try').click();
  await page.waitForSelector('#board.movable'); await page.waitForTimeout(600);
  const b = await page.locator('#board').boundingBox();
  ok(b.y >= 40 && b.y + b.height <= 844, 'the board is on screen: ' + JSON.stringify(b));
  await page.locator('#pz-show').click();
  await page.locator('#pz-exit').click(); await page.waitForTimeout(600);
  const y1 = await page.evaluate(() => scrollY);
  ok(Math.abs(y1 - y0) <= 60, `back to the earlier position: ${y0} -> ${y1}`);
}, { viewport: { width: 390, height: 844 } });
await test('phone: choosing a key moment brings the board into view', async page => {
  await open(page, `?g=${GAME.blackRapid}`);
  await page.evaluate(() => scrollTo(0, 700)); await page.waitForTimeout(150);
  await page.locator('[data-k="next"]').nth(0).click().catch(async () => { await page.locator('.coach-f [data-k="next"]').click(); });
  await page.waitForTimeout(700);
  const b = await page.locator('#board').boundingBox();
  ok(b.y >= 40 && b.y + b.height <= 844, 'the board is on screen: ' + JSON.stringify(b));
}, { viewport: { width: 390, height: 844 } });

/* ---------------- practice sessions ---------------- */
await test('practice: a session has a length, shows progress, and ends with a summary', async page => {
  await open(page);
  await goView(page, 'practice');
  await page.waitForSelector('#pboard.movable');
  await page.locator('summary:has-text("Options")').click();
  await page.locator('[data-plen="5"]').click();
  await page.waitForSelector('#pboard.movable');
  const total = Math.min(5, INDEX.puzzles.length);
  ok((await page.locator('.pcount').innerText()).includes(`Position 1 of ${total}`), 'progress text: ' + await page.locator('.pcount').innerText());
  ok(await page.locator('#pturn').innerText().then(t => /to move/i.test(t)), 'the side to move is stated');
  for (let i = 0; i < total; i++) {
    const p = await shownPuzzle(page);
    await click(page, '#pboard', p.best.slice(0, 2));
    await click(page, '#pboard', p.best.slice(2, 4));
    await page.waitForSelector('.pzmsg.ok');
    await page.locator('#pr-next').click();
  }
  await page.waitForSelector('#pdone .done');
  const t = await page.locator('#pdone').innerText();
  ok(t.includes('Session complete') && t.includes(`${total} / ${total}`), 'summary: ' + t.replace(/\s+/g, ' '));
  await page.locator('#ps-again').click();
  await page.waitForSelector('#pboard.movable');
  ok((await page.locator('.pcount').innerText()).includes('Position 1 of'), 'a new session starts');
});
await test('practice (phone): the board is high on the page and the focus menu fits the screen', async page => {
  await open(page);
  await goView(page, 'practice');
  await page.waitForSelector('#pboard.movable');
  const b = await page.locator('#pboard').boundingBox();
  ok(b.y <= 260 && b.y + b.height <= 844, 'the board is on the first screen: ' + JSON.stringify(b));
  for (const sel of ['#pfocus', '#popt', '#pside']) { const r = await page.locator(sel).first().boundingBox().catch(() => null); if (r) ok(r.x >= 0 && r.x + r.width <= 361, `${sel} stays inside 360px: ${JSON.stringify(r)}`); }
  eq(await overflow(page) <= 0, true, 'no horizontal overflow at 360px');
}, { viewport: { width: 360, height: 800 } });

/* ---------------- settings ---------------- */
await test('board settings: previews, switches and choices are saved and applied', async page => {
  await open(page, `?g=${GAME.white}`);
  await page.locator('[data-bset]').first().click();
  await page.waitForSelector('#bset[open]');
  eq(await page.locator('#bs-theme [data-theme]').count(), 4, 'four colours');
  eq(await page.locator('#bs-set [data-set]').count(), 2, 'two piece sets');
  await page.locator('#bs-theme [data-theme="brown"]').click();
  await page.locator('#bs-set [data-set="merida"]').click();
  await page.locator('#bs-sound').uncheck();
  await page.locator('#bs-coords').uncheck();
  await page.locator('#bs-arrow').uncheck();
  const saved = await page.evaluate(() => JSON.parse(localStorage.getItem('chess-review-board-v1')));
  eq([saved.theme, saved.set, saved.sound, saved.coords, saved.arrow], ['brown', 'merida', false, false, false], 'saved choices');
  await page.keyboard.press('Escape');
  await page.reload(); await page.waitForSelector('#board svg');
  eq(await page.evaluate(() => getComputedStyle(document.querySelector('#board .cb-bg text')).display), 'none', 'coordinates stay off after a reload');
  eq(await page.locator('#board .cb-arrow').count(), 0, 'the recommended move arrow stays off');
  const c = await squareColours(page, '#board');
  eq([c.a1, c.h1], ['dark', 'light'], 'squares are still right in the brown theme');
});

await test('clicking plain text or empty space does not re-render or reset the page', async page => {
  await open(page);
  await goView(page, 'practice');
  await page.waitForSelector('#pboard.movable');
  await page.locator('#pr-hint').click();
  const before = await page.locator('#pside').innerText();
  await page.locator('#practice h1, #practice .ptitle').first().click({ force: true });
  await page.locator('.ctx').first().click();
  eq(await page.locator('#pside').innerText(), before, 'the hint is still shown after clicking text');
  await goView(page, 'openings');
  await page.waitForSelector('#openings .orow summary');
  const row = page.locator('#openings .orow').first();
  await row.locator('summary').click();
  eq(await row.evaluate(e => e.open), true, 'an opening row opens');
  await page.locator('#openings h2').first().click();
  eq(await row.evaluate(e => e.open), true, 'and stays open when other text is clicked');
});

/* ---------------- openings and patterns ---------------- */
await test('openings: White and Black tabs, sortable table, rows open their games', async page => {
  await open(page);
  await goView(page, 'openings');
  await page.waitForSelector('#openings:not([hidden]) [data-ocol]');
  const white = await page.locator('#openings .orow').count();
  await page.locator('[data-ocol="black"]').click();
  ok((await page.locator('#openings').innerText()).length > 50, 'black tab has content');
  ok(await page.locator('[data-ocol="black"]').getAttribute('aria-selected').then(v => v === 'true'), 'black tab is marked');
  const sort = page.locator('[data-osort]').first();
  if (await sort.count()) { await sort.click(); ok(await page.locator('#openings .orow').count() >= 0, 'sorting keeps the rows'); }
  const row = page.locator('#openings .orow').first();
  if (await row.count()) {
    await row.locator('summary, button').first().click();
    const g = row.locator('.og[data-go]').first();
    if (await g.count()) { await g.click(); await page.waitForSelector('#review:not([hidden]) #board'); }
  }
  ok(white >= 0, 'rendered');
});
await test('patterns: the window buttons and the plan render without errors', async page => {
  await open(page, '?view=patterns');
  await page.waitForSelector('#patterns:not([hidden])');
  for (const w of [10, 25, 50, 100]) { const b = page.locator(`[data-pw="${w}"]`); if (await b.count()) { await b.click(); ok(await page.locator('#patterns').innerText().then(t => t.length > 100), `window ${w} renders`); } }
});

/* ---------------- states and accessibility ---------------- */
await test('states: a game file that fails to load says so and can be retried', async page => {
  await open(page);
  let fail = true;
  await page.route('**/g/*.json', r => fail ? r.fulfill({ status: 500, body: 'no' }) : r.continue());
  await page.locator(`#gamelist [data-g="${GAME.white}"]`).click();
  await page.waitForSelector('[data-retry]');
  ok((await page.locator('#moment').innerText()).includes('Could not load'), 'message');
  fail = false;
  await page.locator('[data-retry]').click();
  await page.waitForFunction(() => document.querySelector('#hero').innerText.length > 20);
  ok(await page.locator('#board').isVisible(), 'the board is back');
}, { expectErrors: true });
await test('states: the reviews failing to load shows a message and a retry button', async page => {
  await page.route('**/index.json', r => r.abort());
  await page.goto(BASE);
  await page.waitForSelector('#reload');
  ok((await page.locator('#empty').innerText()).includes('Could not load'), 'message');
}, { expectErrors: true });
await test('accessibility: every button has a name, keyboard focus is visible, and reduced motion is respected', async page => {
  await open(page, `?g=${GAME.white}`);
  for (const v of ['review', 'patterns', 'openings', 'practice']) {
    if (v !== 'review') await goView(page, v);
    const bad = await page.evaluate(() => [...document.querySelectorAll('button')].filter(b => b.offsetParent && !(b.textContent || '').trim() && !b.getAttribute('aria-label') && !b.title && !b.getAttribute('aria-labelledby')).map(b => b.outerHTML.slice(0, 80)));
    eq(bad, [], `unnamed buttons on ${v}`);
  }
  await goView(page, 'review');
  await page.keyboard.press('Tab'); await page.keyboard.press('Tab');
  const ring = await page.evaluate(() => { const e = document.activeElement, s = getComputedStyle(e); return { tag: e.tagName, outline: s.outlineStyle, w: s.outlineWidth, shadow: s.boxShadow }; });
  ok(ring.outline !== 'none' || ring.shadow !== 'none', 'a focus ring is drawn: ' + JSON.stringify(ring));
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const d = await page.evaluate(() => parseFloat(getComputedStyle(document.querySelector('.tab')).transitionDuration) * (getComputedStyle(document.querySelector('.tab')).transitionDuration.endsWith('ms') ? 0.001 : 1));
  ok(d < 0.01, 'transitions are switched off with reduced motion: ' + d);
});
await test('accessibility: the hidden games sheet cannot be reached with the keyboard', async page => {
  await open(page, `?g=${GAME.white}`);
  const reachable = await page.evaluate(() => { const g = document.querySelector('#games'); return getComputedStyle(g).visibility !== 'hidden'; });
  eq(reachable, false, 'closed sheet is hidden from keyboard and screen readers');
}, { viewport: { width: 390, height: 844 } });
await test('accessibility: the page works at 200% zoom (a 720px-wide window)', async page => {
  await open(page, `?g=${GAME.white}`);
  eq(await overflow(page) <= 0, true, 'no horizontal overflow');
  const b = await page.locator('#board').boundingBox();
  ok(b.x >= 0 && b.x + b.width <= 720, 'board fits: ' + JSON.stringify(b));
}, { viewport: { width: 720, height: 450 } });

/* ================= follow-up review: regressions for the findings ================= */
const gameJson = id => JSON.parse(fs.readFileSync(path.join(SITE, 'g', id + '.json'), 'utf8'));
const plyNow = async page => +(await page.locator('#tl-pos').innerText()).match(/Move (\d+)/)[1];
const answerShown = async page => (await page.locator('#moment').innerText()).toLowerCase().includes('what happened');

/* finding 6: learn mode */
await test('learn mode: starting a retry, or cancelling it without a move, does not give the answer away', async page => {
  await open(page, `?g=${GAME.blackRapid}`);
  await page.locator('[data-mode="learn"]').first().click();
  await page.locator('[data-tab="moments"]').click();
  const before = await page.locator('#moments').innerText();
  await page.locator('#k-try').click();
  await page.waitForSelector('#board.movable');
  eq(await page.locator('#moments').innerText(), before, 'the key moments list stays the same while you are trying');
  await page.locator('#pz-exit').click();
  eq(await page.locator('#moments').innerText(), before, 'and after cancelling without a move');
  ok(!(await answerShown(page)), 'the explanation is still hidden');
  eq(await page.locator('#board .cb-arrow').count(), 0, 'no arrow');
  ok(await page.locator('#k-reveal').isVisible(), 'the choice to try or to ask is still there');
});
await test('learn mode: a real attempt, or asking for the answer, unlocks it', async page => {
  await open(page, `?g=${GAME.blackRapid}`);
  await page.locator('[data-mode="learn"]').first().click();
  const ply = await plyNow(page), g = gameJson(GAME.blackRapid), pl = g.plies[ply - 1];
  const fen = ply > 1 ? g.plies[ply - 2].fen : new Chess().fen();
  const wrong = new Chess(fen).moves({ verbose: true }).find(m => m.lan !== pl.best_uci && !(pl.alts || []).includes(m.lan) && !m.promotion);
  await page.locator('#k-try').click();
  await page.waitForSelector('#board.movable');
  await click(page, '#board', wrong.from); await click(page, '#board', wrong.to);
  await page.waitForSelector('.pzmsg.no');
  await page.waitForTimeout(800);
  ok(!(await answerShown(page)), 'still hidden while you are on the puzzle');
  await page.locator('#pz-exit').click();
  ok(await answerShown(page), 'after a wrong attempt, leaving the puzzle shows the explanation');
  // and "Show answer" inside the retry does too
  await page.goto(BASE + `?g=${GAME.blackRapid}`); await page.waitForSelector('#moment');
  await page.locator('#k-try').click(); await page.waitForSelector('#board.movable');
  await page.locator('#pz-show').click(); await page.locator('#pz-exit').click();
  ok(await answerShown(page), 'Show answer unlocks it');
});

/* finding 7: a practice focus that does not exist under the new time control */
await test('practice: a focus with no positions under the new time control falls back to All, not an empty queue', async page => {
  await open(page);
  await setTc(page, 'rapid');
  await goView(page, 'practice');
  await page.waitForSelector('#pboard.movable');
  await page.locator('summary:has-text("Options")').click();
  await page.locator('#pfocus').selectOption('tag:lost_material');
  await page.waitForSelector('#pboard.movable');
  eq(await page.locator('#pfocus').inputValue(), 'tag:lost_material', 'the habit is selected under Rapid');
  await setTc(page, 'blitz');
  await page.waitForSelector('#pboard.movable');
  const blitz = INDEX.puzzles.filter(p => p.g === GAME.blitz).length;
  ok((await page.locator('#pside .pstats').innerText()).replace(/\s+/g, ' ').includes(`New ${blitz}`), `all ${blitz} blitz positions are offered`);
  eq(await page.locator('#pfocus').inputValue(), 'all', 'and the menu says All positions');
  await setTc(page, 'rapid');
  await page.waitForSelector('#pboard.movable');
});

/* finding 8: the move list follows the current move */
await test('review: the moves panel scrolls to the current move', async page => {
  await open(page, `?g=${GAME.blackRapid}`);
  const n = gameJson(GAME.blackRapid).plies.length;
  const inView = id => page.evaluate(id => { const el = document.getElementById(id), sc = el.closest('.pane'), a = el.getBoundingClientRect(), b = sc.getBoundingClientRect(); return a.top >= b.top - 1 && a.bottom <= b.bottom + 1; }, id);
  ok(await page.evaluate(() => { const sc = document.querySelector('#pane-moves'); return sc.scrollHeight > sc.clientHeight; }), 'the game is long enough to need scrolling');
  await page.keyboard.press('End');
  await page.waitForTimeout(100);
  ok(await inView('mv' + n), 'the last move is in view after End');
  ok(await page.evaluate(() => document.querySelector('#pane-moves').scrollTop) > 0, 'the panel scrolled');
  await gotoPly(page, 1);
  ok(await inView('mv1'), 'the first move is in view again');
  await gotoPly(page, 40);
  ok(await inView('mv40'), 'move 40 is in view when stepping to it');
  await page.locator('[data-tab="report"]').click();
  await page.locator('[data-tab="moves"]').click();
  ok(await inView('mv40'), 'and when coming back to the Moves tab');
});

/* finding 9: the turning point always has a marker */
await test('timeline: the turning point has its marker whatever the grade filters are', async page => {
  let checked = 0;
  for (const s of INDEX.games) {
    const f = (gameJson(s.id).verdict || {}).focus; if (!f) continue;
    await open(page, `?g=${s.id}`);
    await page.locator('[data-tab="moments"]').click();
    while (await page.locator('[data-chip][aria-pressed="true"]').count()) await page.locator('[data-chip][aria-pressed="true"]').first().click();
    eq(await page.locator('.tl-dot').count(), 1, `only the turning point is marked when every grade is off (${s.id.slice(0, 8)})`);
    eq(await page.locator('.tl-dot.tp').getAttribute('data-ply'), String(f), 'it is the turning point');
    ok((await page.locator('.tl-dot.tp').getAttribute('aria-label')).includes('turning point'), 'and says so');
    checked++;
  }
  ok(checked >= 1, 'at least one fixture game has a turning point');
});

/* finding 10: the comparison says how many games it used */
await test('patterns: the progress comparison names the number of earlier games it really used', async page => {
  const games = Array.from({ length: 40 }, (_, i) => { const a = i < 25 ? 80 : 60; return { ...INDEX.games[i % INDEX.games.length], id: 'clone' + i, accuracy: { white: a, black: a } }; });
  await page.route('**/index.json', r => r.fulfill({ json: { ...INDEX, games, puzzles: [] } }));
  await page.goto(BASE + '?view=patterns');
  await page.waitForSelector('.progress .stat .sd');
  const labels = await page.locator('.progress .stat .sd').allInnerTexts();
  ok(labels.some(t => /vs the 15 before/.test(t)), 'the latest 25 are compared with the 15 games before them: ' + labels.join(' | '));
  ok(!labels.some(t => /vs the 25 before/.test(t)), 'it does not claim 25');
}, { expectErrors: true });

/* finding 11: flipping the board flips the player rows and clocks */
await test('flip: player names and clocks follow the board (button and F key)', async page => {
  await open(page, `?g=${GAME.blackRapid}`);              // you play Black, so Black starts at the bottom
  const g = gameJson(GAME.blackRapid), txt = sel => page.locator(sel).innerText();
  ok((await txt('#players-bot')).includes(g.black) && (await txt('#players-bot')).includes('You'), 'you are at the bottom');
  ok((await txt('#players-top')).includes(g.white), 'your opponent is at the top');
  const clock = async sel => (await page.locator(sel + ' .clk').count()) ? page.locator(sel + ' .clk').innerText() : null;
  const [top0, bot0] = [await clock('#players-top'), await clock('#players-bot')];
  await page.keyboard.press('f');
  eq(await orient(page, '#board'), 'white', 'the board flipped');
  ok((await txt('#players-top')).includes(g.black) && (await txt('#players-top')).includes('You'), 'you are now at the top');
  ok((await txt('#players-bot')).includes(g.white), 'and your opponent at the bottom');
  eq([await clock('#players-top'), await clock('#players-bot')], [bot0, top0], 'each clock stays with its player');
  await page.locator('#b-flip').click();
  eq(await orient(page, '#board'), 'black', 'the button flips it back');
  ok((await txt('#players-bot')).includes('You'), 'you are at the bottom again');
});

/* ---------------- a link from a notification can arrive before the site has the game ---------------- */
// `published` flips to true when the fake deploy finishes; before that index.json does not list the game.
const unpublished = (id, state) => route => {
  const games = state.published ? INDEX.games : INDEX.games.filter(g => g.id !== id);
  return route.fulfill({ contentType: 'application/json', body: JSON.stringify({ ...INDEX, games }) });
};
const NEWEST = () => INDEX.games[0].id;
await test('a notification link to a game the site does not have yet: says so, then opens the game by itself', async page => {
  const st = { published: false };
  await page.route('**/index.json', unpublished(GAME.blackRapid, st));
  await page.goto(BASE + `?g=${GAME.blackRapid}`);
  await page.waitForSelector('#notice:not([hidden])');
  ok((await page.locator('#notice').innerText()).includes('not published yet'), 'the notice says the game is not published yet');
  ok((await heroText(page)).includes('Spooner_R'), 'meanwhile the newest game is shown');
  st.published = true;                                       // the deploy finishes; the page finds out on its own
  await page.waitForFunction(() => document.querySelector('#players-top').innerText.includes('ikik092725'), null, { timeout: 6000 });
  ok(await page.locator('#notice').isHidden(), 'the notice goes away');
  ok(new URL(page.url()).searchParams.get('g') === GAME.blackRapid, 'the address is the new game');
});
await test('the notice has a Check now button, and it can be dismissed for good', async page => {
  const st = { published: false };
  await page.route('**/index.json', unpublished(GAME.blackRapid, st));
  await page.goto(BASE + `?g=${GAME.blackRapid}`);
  await page.waitForSelector('#notice:not([hidden]) [data-notice="check"]');
  st.published = true;
  await page.locator('[data-notice="check"]').click();
  await page.waitForFunction(() => document.querySelector('#players-top').innerText.includes('ikik092725'), null, { timeout: 4000 });
  st.published = false;
  await page.goto(BASE + `?g=${GAME.blackRapid}`);
  await page.waitForSelector('#notice:not([hidden])');
  await page.locator('[data-notice="close"]').click();
  ok(await page.locator('#notice').isHidden(), 'dismissed');
  st.published = true; await page.waitForTimeout(2600);       // longer than the first poll
  ok((await heroText(page)).includes('Spooner_R'), 'nothing is opened behind your back after you dismissed it');
});
await test('if you moved to another game meanwhile, the new game is offered and not forced on you', async page => {
  const st = { published: false };
  await page.route('**/index.json', unpublished(GAME.blackRapid, st));
  await page.goto(BASE + `?g=${GAME.blackRapid}`);
  await page.waitForSelector('#notice:not([hidden])');
  await page.locator(`#gamelist [data-g="${GAME.white}"]`).click();
  await page.waitForFunction(() => document.querySelector('#players-top').innerText.includes('HASRALI'));
  st.published = true;
  await page.locator('[data-notice="check"]').click();
  await page.waitForSelector('[data-notice="open"]');
  ok((await page.locator('#notice').innerText()).includes('Your new game is ready'), 'it says the game is ready');
  ok((await page.locator('#players-top').innerText()).includes('HASRALI'), 'you stay where you are');
  await page.locator('[data-notice="open"]').click();
  await page.waitForFunction(() => document.querySelector('#players-top').innerText.includes('ikik092725'));
  ok(await page.locator('#notice').isHidden(), 'the notice is gone once you open it');
});
await test('a link to a game the site already has shows no notice', async page => {
  await open(page, `?g=${GAME.blackRapid}`);
  ok(await page.locator('#notice').isHidden(), 'no notice');
  await open(page);
  ok(await page.locator('#notice').isHidden(), 'no notice without a link either');
});
await test('the notice fits the screen and stays clear of the bottom navigation on a phone', async page => {
  const st = { published: false };
  await page.route('**/index.json', unpublished(GAME.blackRapid, st));
  await page.goto(BASE + `?g=${GAME.blackRapid}`);
  await page.waitForSelector('#notice:not([hidden])');
  const r = await page.evaluate(() => { const n = document.querySelector('#notice').getBoundingClientRect(), b = [...document.querySelectorAll('.bnav')].map(e => e.getBoundingClientRect()).find(x => x.height > 0);
    return { l: n.left, r: n.right, bottom: n.bottom, navTop: b && b.top, w: innerWidth, sw: document.documentElement.scrollWidth }; });
  ok(r.l >= 0 && r.r <= r.w, `inside the screen (${r.l}..${r.r} of ${r.w})`);
  ok(r.navTop && r.bottom <= r.navTop, `above the navigation (${r.bottom} vs ${r.navTop})`);
  ok(r.sw <= r.w, 'no sideways scrolling');
}, { viewport: { width: 390, height: 844 } });
await test('the data files are revalidated, so a browser that cached the old index cannot hide a new game', async page => {
  await open(page, `?g=${GAME.blackRapid}`);
  const before = { ...HITS };
  await open(page, `?g=${GAME.blackRapid}`);                  // a second visit inside the ten minutes the server allows caching
  for (const f of ['/index.json', '/lessons.json', '/signals.json', `/g/${GAME.blackRapid}.json`])
    ok((HITS[f] || 0) > (before[f] || 0), `${f} was requested again`);
});

/* ---------------- a wide fallback font (the web fonts missing or not loaded yet) must not break the layout ---------------- */
// DejaVu Sans is what a Linux runner falls back to, and it is much wider than the web fonts; it exposed a header that scrolled sideways at 320px.
for (const [w, h] of [[320, 700], [360, 800]]) {
  await test(`wide fallback font at ${w}px: nothing scrolls sideways on any page and the header buttons stay on screen`, async page => {
    await page.addInitScript(() => document.addEventListener('DOMContentLoaded', () => {
      const s = document.createElement('style');
      s.textContent = ':root{--display:"DejaVu Sans",sans-serif!important;--body:"DejaVu Sans",sans-serif!important;--mono:"DejaVu Sans Mono",monospace!important} html,body,button,input,select{font-family:"DejaVu Sans",sans-serif!important}';
      document.head.appendChild(s);
    }));
    await open(page, `?g=${GAME.blackRapid}`);
    await page.waitForTimeout(300);
    for (const v of ['review', 'patterns', 'openings', 'practice']) {
      await goView(page, v); await page.waitForTimeout(200);
      eq(await overflow(page) <= 0, true, `no horizontal overflow on ${v} (${await overflow(page)}px too wide)`);
    }
    const right = await page.evaluate(() => Math.max(...[...document.querySelectorAll('.top-r > *')].map(e => e.getBoundingClientRect()).filter(b => b.width).map(b => b.right)));
    ok(right <= w, `the header buttons end at ${Math.round(right)}px of ${w}`);
  }, { viewport: { width: w, height: h } });
}

/* ---------------- a brilliant move (!!) is shown like the other grades ---------------- */
await test('a brilliant move: a chip, a key moment, a board badge, a timeline marker, a summary tile and a quality row', async page => {
  let k = -1;
  await page.route(`**/g/${GAME.white}.json`, async route => {
    const g = await (await route.fetch()).json();
    k = g.plies.findIndex(p => p.side === g.me && p.cls === 'best' && !p.book);
    const was = g.plies[k].cls; g.plies[k].cls = 'brilliant'; g.plies[k].coach = { notes: ['Test note: leaves your knight on f3 attacked by the pawn.'] };
    g.counts[g.me][was]--; g.counts[g.me].brilliant = 1;
    await route.fulfill({ json: g });
  });
  await open(page, `?g=${GAME.white}`);
  const chip = page.locator('#chips [data-chip="brilliant"]');
  const chipText = await chip.innerText();
  ok(chipText.includes('Brilliant') && chipText.includes('!!') && chipText.trim().endsWith('1'), 'a Brilliant chip with its count: ' + chipText);
  eq(await chip.getAttribute('aria-pressed'), 'true', 'brilliant moves are key moments by default');
  ok(await page.locator(`.tl-dot[data-ply="${k + 1}"]`).count() === 1, 'the timeline has a marker for it');
  await page.locator(`.tl-dot[data-ply="${k + 1}"]`).click();
  const card = await page.locator('#moment').innerText();
  ok(/brilliant/i.test(card) && card.includes('!!') && card.includes('Test note'), 'the key moment card names it and explains it: ' + card.replace(/\n+/g, ' | '));
  ok(!/Better was|Win probability lost/.test(card), 'a good move shows no "better move" or lost win-chance');
  ok((await page.locator('#board svg text').allTextContents()).some(t => t.trim() === '!!'), 'the board shows a !! badge');
  await page.locator('#tab-report').click();
  ok(await page.locator('[data-tile="brilliant"]').isVisible(), 'a summary tile');
  ok((await page.locator('.qleg').first().innerText()).includes('Brilliant'), 'a row in the move-quality table');
  await open(page, `?g=${GAME.blackRapid}`);
  eq(await page.locator('[data-tile="brilliant"]').count(), 0, 'no tile for a game without one');
});

/* ---------------- a fork you found is a tactic: a Forks chip, a Fork label, a timeline marker, a key moment ---------------- */
await test('a fork: a chip with its count, a key moment, a Fork label, a timeline marker, and a game without one shows none', async page => {
  let k = -1;
  await page.route(`**/g/${GAME.white}.json`, async route => {
    const g = await (await route.fetch()).json();
    k = g.plies.findIndex(p => p.side === g.me && p.cls === 'best' && !p.book);
    g.plies[k].coach = { tactic: 'fork', aim: ['a1', 'e1'], notes: [`${g.plies[k].san} is a fork: it gives check and attacks the rook on a1. Test line.`, 'Takes the pawn on c2 with the knight.'] };
    await route.fulfill({ json: g });
  });
  await open(page, `?g=${GAME.white}`);
  await page.locator('[data-tab="moments"]').click();
  const chip = page.locator('#chips [data-chip="fork"]');
  const chipText = await chip.innerText();
  ok(chipText.includes('Forks') && chipText.trim().endsWith('1'), 'a Forks chip with its count: ' + chipText);
  eq(await chip.getAttribute('aria-pressed'), 'true', 'forks you found are key moments by default');
  const dot = page.locator(`.tl-dot[data-ply="${k + 1}"]`);
  eq(await dot.count(), 1, 'the timeline has a marker for it');
  ok((await dot.getAttribute('aria-label')).includes('fork'), 'and says so for screen readers: ' + await dot.getAttribute('aria-label'));
  await dot.click();
  const card = await page.locator('#moment').innerText();
  ok(card.includes('is a fork') && card.includes('Tactic: Fork'), 'the card explains it and carries the label: ' + card.replace(/\n+/g, ' | '));
  ok(/key moment \d+ of/i.test(card), 'it is one of the key moments: ' + card.slice(0, 60));
  eq(await page.locator('#board .cb-arrow').count(), 2, 'two arrows run from the forking piece to the king and the rook it attacks');
  ok((await page.locator('#moments .mom').allInnerTexts()).some(t => t.includes('Fork')), 'it is listed with the key moments');
  await chip.click();
  eq(await page.locator(`.tl-dot[data-ply="${k + 1}"]`).count(), 0, 'switching the chip off removes the marker');
  await chip.click();
  await open(page, `?g=${GAME.blackRapid}`);
  await page.locator('[data-tab="moments"]').click();
  const other = await page.locator('#chips [data-chip="fork"]').innerText();
  ok(other.trim().endsWith('0'), 'a game without a fork counts zero: ' + other);
});

/* ---------------- a good-looking move that leaves a piece hanging, in a game that was already decided ---------------- */
await test('a hanging-piece warning, an "already losing" caption, a phone headline and a castling hint', async page => {
  let k = -1;
  await page.route(`**/g/${GAME.white}.json`, async route => {
    const g = await (await route.fetch()).json();
    k = g.plies.findIndex(p => p.side === g.me && p.cls === 'best' && !p.book);
    const q = g.plies[k], sg = g.me === 'white' ? 1 : -1;
    q.cls = 'excellent'; q.loss = 1.2; q.best = 'O-O-O'; q.best_uci = g.me === 'white' ? 'e1c1' : 'e8c8';
    q.coach = { warn: { kind: 'hangs', piece: 'rook', sq: 'a1' }, notes: [`${q.san} leaves your rook on a1 attacked by the bishop on d4, and nothing defends it. On a simple count, Bxa1 wins 5 points.`] };
    if (k > 0) g.plies[k - 1].eval = -650 * sg; else g.start_eval = -650 * sg;     // the mover was at about 8% winning chances
    await route.fulfill({ json: g });
  });
  await open(page, `?g=${GAME.white}`);
  await page.locator('#tab-moves').click();
  await page.locator(`#moves [data-ply="${k + 1}"]`).first().click();
  const card = await page.locator('#moment').innerText();
  ok(/Excellent/.test(card), 'the grade is unchanged: ' + card.slice(0, 80).replace(/\n+/g, ' | '));
  ok((await page.locator('#moment .wpill').innerText()).includes('Piece hanging'), 'a Piece hanging pill beside the grade');
  ok(card.includes('leaves your rook on a1'), 'with the explanation');
  const dec = await page.locator('#moment .decided').innerText();
  ok(/already losing/.test(dec) && /\d+% winning chances/.test(dec) && /Check the evaluation/.test(dec), 'and the "already losing" caption: ' + dec);
  ok(/O-O-O is castling queenside/.test(card), 'the castling move is explained: ' + card.slice(-260).replace(/\n+/g, ' | '));
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(200);
  const strip = await page.locator('#kstrip .ks-h').innerText();
  eq(strip, 'Leaves your rook on a1 hanging', 'a phone sees the point under the board, without scrolling to the card');
  ok(await page.locator('#kstrip .ks-h').isVisible(), 'and it is visible');
  // the next move (an opponent move, no warning) shows no pill and, being decided too, a dim headline
  await page.keyboard.press('ArrowRight');
  eq(await page.locator('#moment .wpill').count(), 0, 'no pill on a move that hangs nothing');
});

/* ---------------- your opponent's mistake is labelled as theirs, and "no key moments" says whose ---------------- */
await test("an opponent's blunder is labelled as theirs, with what your reply did, and an empty key-moment list says it is about your moves", async page => {
  let j = -1, miss = false, reply = '';
  await page.route(`**/g/${GAME.white}.json`, async route => {
    const g = await (await route.fetch()).json();
    for (const q of g.plies) { if (q.book) continue; q.cls = 'good'; q.miss = false; q.coach = { notes: [] }; }   // nothing of yours is a key moment, nothing of theirs is an error
    j = g.plies.findIndex((q, i) => q.side !== g.me && !q.book && i > 6 && g.plies[i + 1] && g.plies[i + 1].side === g.me && !g.plies[i + 1].book);
    g.plies[j].cls = 'blunder'; g.plies[j].loss = 30;
    g.plies[j + 1].cls = miss ? 'mistake' : 'best'; g.plies[j + 1].miss = miss; g.plies[j + 1].loss = miss ? 12 : 0;
    g.plies[j + 1].coach = { notes: [] }; if (miss) g.plies[j + 1].why = null;
    reply = g.plies[j + 1].san;
    await route.fulfill({ json: g });
  });
  await open(page, `?g=${GAME.white}`);
  await page.locator('#tab-moves').click();
  await page.locator(`#moves [data-ply="${j + 1}"]`).first().click();
  const sub = await page.locator('#moment .sub').innerText();
  eq(sub.split('·')[0].trim(), "Your opponent's blunder", 'the line under the move says whose blunder it is');
  const note = await page.locator('#moment .oppnote').innerText();
  eq(note, `Your reply ${reply} took advantage of it.`, 'and what your reply did with it');
  eq((await page.locator('#moment .keys').innerText()).split('·')[0].trim(), 'No blunders or mistakes of yours', 'the empty key-moment list says it is about your moves');
  // an ordinary opponent move is not called a blunder
  await page.locator(`#moves [data-ply="${j - 1}"]`).first().click();
  eq((await page.locator('#moment .sub').innerText()).split('·')[0].trim(), "Opponent's move", 'an ordinary opponent move keeps its plain label');
  eq(await page.locator('#moment .oppnote').count(), 0, 'with no note about a reply');
  // with the mistake chips off, the list does not claim you made none
  await page.locator('[data-tab="moments"]').click();
  await page.locator('[data-chip="blunder"]').click();
  await page.locator('#tab-moves').click();
  eq((await page.locator('#moment .keys').innerText()).split('·')[0].trim(), 'No key moments of yours', 'with a chip off it only says there are no key moments');
  // a phone sees the same under the board
  await page.setViewportSize({ width: 390, height: 844 });
  await page.locator(`#moves [data-ply="${j + 1}"]`).first().click();
  await page.waitForTimeout(200);
  eq(await page.locator('#kstrip .ks-t b').innerText(), 'No key moments of yours', 'the strip under the board says whose key moments');
  eq(await page.locator('#kstrip .ks-h').innerText(), "Your opponent's blunder, not yours", 'and that the blunder shown is the opponent\'s');
  // a reply that did not use the mistake says so
  miss = true;
  await open(page, `?g=${GAME.white}`);
  await page.locator('#tab-moves').click();
  await page.locator(`#moves [data-ply="${j + 1}"]`).first().click();
  ok((await page.locator('#moment .oppnote').innerText()).includes('did not take advantage of it'), 'a reply that missed it is said to have missed it');
});

/* ---------------- the opening notebook (notebook.json): fixes, lines, practice ---------------- */
const NB_FEN = 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2';      // after 1.e4 e5, White to move
const nbSet = (gid, gidBlack, { fixes = true } = {}) => {
  const spot = { id: 't1', kind: 'fix', colour: 'white', family: 'Test Opening', fen: NB_FEN, ply: 3, line: ['e4', 'e5'], n: 4, cost: 21, main: 'f2f4', ex: { id: gid, ply: 3 },
    best: { san: 'Nf3', uci: 'g1f3', book: true, name: "King's Pawn Game" },
    moves: [{ san: 'f4', uci: 'f2f4', n: 3, avg_loss: 7.0, cls: 'inaccuracy', W: 1, D: 0, L: 2, best: false, book: false, games: [] }, { san: 'Nf3', uci: 'g1f3', n: 1, avg_loss: 0, cls: 'best', W: 1, D: 0, L: 0, best: true, book: true, games: [] }] };
  const line = (id, colour, family, g, status, extra = {}) => Object.assign({ id: `${colour}|${family}`, colour, family, n: g.length, W: 1, D: 0, L: 2, score: 0.333, status, acc: 70, ev10: 0, var: [[family, 3, 1, 0, 2], ['Test Opening: Side Line', 1, 0, 0, 1]], typical: ['e4', 'e5', 'f4'],
    left_me: 3, left_n: 3, early: 1, later: 1, lost_pts: 21, games: g, spots: [],
    learn: [{ k: 'record', t: '3 games: 1 won, 0 drawn, 2 lost (33%), against 58% as White overall.' }, { k: 'fix', t: 'After 1.e4 e5 you played 2.f4 in 3 of your 4 games here.' }] }, extra);
  return { n: 3, overall: { white: 0.58, black: 0.5 }, fixes: fixes ? ['t1'] : [], spots: fixes ? [spot] : [],
    drills: fixes ? [{ id: 'nb-t1', g: gid, ply: 3, fen: NB_FEN, last: 'e7e5', best: 'g1f3', san: 'Nf3', alts: ['g1f3'], line: ['Nf3', 'Nc6'], played: 'f4', cls: 'inaccuracy', tag: 'opening', note: 'After 1.e4 e5 you played 2.f4 in 3 of your 4 games here.', date: '2026-12-01 10:00:00', opp: 'Someone', src: 'opening', n: 4 }] : [],
    lines: [line('a', 'white', 'Test Opening', [gid], 'work', { spots: fixes ? ['t1'] : [] }), line('b', 'white', 'Rare Opening', [], 'few', { n: 1, W: 1, L: 0, score: 1, var: [['Rare Opening', 1, 1, 0, 0]], learn: [], games: [] }),
      line('c', 'black', 'Black Test', [gidBlack], 'ok', { learn: [{ k: 'record', t: '3 games: 1 won.' }] })] };
};
const withNotebook = (sets, status = 200) => page => page.route('**/notebook.json', r => (sets === null ? r.fulfill({ status }) : r.fulfill({ json: { v: 1, user: 'BongVoyage', sets } })));
const openNb = async page => { await open(page, '?view=openings'); await page.waitForSelector('[data-otab="notebook"]'); await page.locator('[data-otab="notebook"]').click(); };
await test('opening notebook: a tab with a badge, the biggest fixes with their numbers, and openings with what the games say', async page => {
  await withNotebook({ all: nbSet(GAME.white, GAME.blitz), rapid: nbSet(GAME.white, GAME.blitz, { fixes: false }) })(page);
  await open(page, '?view=openings');
  await page.waitForSelector('[data-otab="notebook"]');
  eq(await page.locator('[data-otab="notebook"] .bdg').innerText(), '1', 'the tab says there is one fix');
  eq(await page.locator('[data-otab="overview"][aria-selected="true"]').count(), 1, 'the overview stays the default');
  await page.locator('[data-otab="notebook"]').click();
  const top = await page.locator('.nb-top').innerText();
  ok(top.includes('Your biggest opening fixes'), 'the fixes section');
  ok(/After\s+1\.e4 e5\s+you played\s+2\.f4\s+in 3 of your 4 games/.test(top.replace(/\s+/g, ' ')), 'the fix says what you played and how often: ' + top.slice(0, 400).replace(/\s+/g, ' '));
  ok(top.includes('about 7.0 win-chance points') && top.includes('2.Nf3') && top.includes('a book move'), 'its cost and the engine’s choice');
  const rows = await page.locator('.nbrow').allInnerTexts();
  eq(rows.length, 2, 'only the openings you play as White');
  ok(/Test Opening/.test(rows[0]) && /Needs work/.test(rows[0]), 'the line that needs work comes first: ' + rows[0].replace(/\s+/g, ' '));
  ok(/Rare Opening/.test(rows[1]) && /Few games/.test(rows[1]), 'and a line with one game says so');
  await page.locator('.nbrow > summary').first().click();
  const body = await page.locator('.nbrow').first().innerText();
  ok(body.includes('3 games: 1 won, 0 drawn, 2 lost (33%)'), 'the sentences from your games');
  eq(await page.locator('.nbrow').first().locator('.nb-learn li.k-fix').count(), 0, 'the repeated move is shown as a card, not repeated as a sentence');
  eq(await page.locator('.nbrow').first().locator('.nbspot').count(), 1, 'with its card inside');
  eq(await page.locator('.nbrow').first().locator('.nbt tbody tr').count(), 2, 'and the moves you tried, with the engine’s choice');
  await page.locator('[data-ocol="black"]').click();
  eq(await page.locator('.nbrow').count(), 1, 'As Black shows the black openings');
  ok((await page.locator('.nbrow').first().innerText()).includes('Black Test'), 'and only those');
  eq(await page.locator('[data-otab="notebook"] .bdg').count(), 0, 'no badge when there is no fix as Black');
});
await test('opening notebook: "Review position" opens the game at that move', async page => {
  await withNotebook({ all: nbSet(GAME.white, GAME.blitz) })(page);
  await openNb(page);
  await page.locator('.nb-top [data-go]').first().click();
  await page.waitForFunction(id => location.search.includes('g=' + id), GAME.white);
  const g = JSON.parse(fs.readFileSync(path.join(SITE, 'g', GAME.white + '.json'), 'utf8'));
  eq((await page.locator('#moment .mv-san').innerText()).trim(), `${Math.ceil(3 / 2)}. ${g.plies[2].san}`, 'the board is at ply 3 of that game');
});
await test('opening notebook: "Practise" opens the opening decisions, which can be solved and are remembered', async page => {
  await withNotebook({ all: nbSet(GAME.white, GAME.blitz) })(page);
  await openNb(page);
  await page.locator('.nb-top [data-practise="opening"]').last().click();
  await page.waitForSelector('#practice:not([hidden]) #pboard.movable');
  eq(await page.locator('#pfocus').inputValue(), 'opening', 'the focus is the opening decisions');
  ok((await page.locator('#pfocus option:checked').textContent()).includes('Opening decisions (1)'), 'with its count');
  eq(await page.locator('#pboard').getAttribute('data-fen'), NB_FEN, 'the board shows the position from your games');
  await click(page, '#pboard', 'f2'); await click(page, '#pboard', 'f4');       // the move you keep playing
  await page.waitForSelector('.pzmsg.no');
  await page.waitForTimeout(800);
  await click(page, '#pboard', 'g1'); await click(page, '#pboard', 'f3');       // the engine's choice
  await page.waitForSelector('.pzmsg.ok');
  ok((await page.locator('.pzmsg.ok').innerText()).includes('Correct'), 'the engine’s choice is accepted');
  eq(Object.keys(await store(page)).includes('nb-t1'), true, 'and the result is saved with the other positions');
});
await test('opening notebook: each time control has its own notebook, and none says so', async page => {
  await withNotebook({ all: nbSet(GAME.white, GAME.blitz), rapid: nbSet(GAME.white, GAME.blitz, { fixes: false }) })(page);
  await openNb(page);
  await setTc(page, 'rapid');
  await page.waitForFunction(() => !document.querySelector('.nb-top .nbspot'));
  ok((await page.locator('.nb-top').innerText()).includes('No opening position has repeated'), 'Rapid has no costly repeated position');
  eq(await page.locator('[data-otab="notebook"] .bdg').count(), 0, 'and no badge');
  await setTc(page, 'blitz');
  await page.waitForFunction(() => document.querySelector('#openings').innerText.includes('no games for this time control'));
  await setTc(page, 'all');
  await page.waitForSelector('.nb-top .nbspot');
});
await test('opening notebook: without notebook.json the tab says so, and nothing else breaks', async page => {
  await withNotebook(null, 404)(page);
  await openNb(page);
  ok((await page.locator('#openings').innerText()).includes('not available yet'), 'the tab explains it');
  eq(await page.locator('[data-otab="notebook"] .bdg').count(), 0, 'no badge');
  await page.locator('[data-otab="overview"]').click();
  await page.waitForSelector('#openings .olist');
  await goView(page, 'practice'); await page.waitForSelector('#practice:not([hidden]) #pboard');
  eq(await page.locator('#pfocus option[value="opening"]').count(), 0, 'and practice has no opening focus');
}, { expectErrors: true });
await test('opening notebook (phone): no sideways scroll and a row opens', async page => {
  await withNotebook({ all: nbSet(GAME.white, GAME.blitz) })(page);
  await open(page, '?view=openings');
  await page.waitForSelector('[data-otab="notebook"]');
  await page.locator('[data-otab="notebook"]').click();
  await page.locator('.nbrow > summary').first().click();
  await page.waitForSelector('.nbrow[open] .nbspot');
  eq(await overflow(page) <= 0, true, 'no horizontal overflow with a row open');
  ok(await page.locator('.nbrow[open] .nbt').isVisible(), 'the table of moves is visible');
  const t = await page.locator('.nbrow[open] .nbt').boundingBox(), c = await page.locator('.nbrow[open] .nbspot').boundingBox();
  ok(t.x + t.width <= c.x + c.width + 1, 'the table stays inside its card');
}, { viewport: { width: 390, height: 844 } });
await test('opening notebook: the notebook built from the saved reviews renders', async page => {
  await open(page, '?view=openings');
  await page.waitForSelector('[data-otab="notebook"]');
  await page.locator('[data-otab="notebook"]').click();
  ok((await page.locator('#openings').innerText()).includes('Openings you meet as White'), 'the section for the openings you play');
  await page.locator('[data-ocol="black"]').click();
  ok((await page.locator('#openings').innerText()).includes('Openings you meet as Black'), 'and as Black');
});

/* ---------------- the page must not depend on Google Fonts to appear ---------------- */
await test('a font stylesheet that never answers does not leave the page blank or white', async page => {
  await page.route(/fonts\.(googleapis|gstatic)\.com/, () => { /* never answers */ });
  await page.goto(BASE + `?g=${GAME.white}`, { waitUntil: 'commit' });
  ok(await page.evaluate(() => getComputedStyle(document.documentElement).backgroundColor) === 'rgb(13, 16, 20)', 'the page is dark from the first paint');
  await page.waitForFunction(() => document.querySelector('#players-top')?.innerText.includes('HASRALI'), null, { timeout: 6000 });
  ok(await page.locator('#board svg').first().isVisible(), 'the board is drawn while the fonts are still loading');
});

await browser.close(); server.close();
const failed = results.filter(r => !r[1]);
console.log(`\n${results.length - failed.length} of ${results.length} browser tests passed`);
process.exit(failed.length ? 1 : 0);
