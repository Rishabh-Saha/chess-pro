/* Chess Pro: starts the app, owns navigation (with browser history), the time-control filter, dialogs and keyboard shortcuts. */
import { S } from './state.js';
import { ui } from './storage.js';
import { $, esc, summary, ICON } from './util.js';
import * as R from './review.js';
import { renderGames, openGames, closeGames, initGames } from './games.js';
import { initTimeline } from './charts.js';
import * as P from './practice.js';
import { patterns, setWindow } from './patterns.js';
import { openings, setColour, setSort, setOTab } from './openings.js';

const VIEWS = ['review', 'patterns', 'openings', 'practice'];
const narrow = () => matchMedia('(max-width:1099px)').matches;
Object.assign(S.fn, { go: R.go, selectGame: R.selectGame, closeGames: () => closeGames(true) });

/* ---------- navigation and history ---------- */
function urlFor() {
  const u = new URL(location.href); u.search = '';
  if (S.gid) u.searchParams.set('g', S.gid);
  if (S.view !== 'review') u.searchParams.set('view', S.view);
  return u.pathname + u.search + u.hash;
}
S.fn.syncUrl = () => { const u = urlFor(); if (u !== location.pathname + location.search + location.hash) history.replaceState(null, '', u); };
function renderView(v) {
  if (v === 'patterns') patterns(); else if (v === 'openings') openings(); else if (v === 'practice') P.go();
}
export function setView(v, push = true) {
  if (!VIEWS.includes(v)) v = 'review';
  S.view = v; closeGames(false); closeMenus();
  VIEWS.forEach(k => { const el = $(k); if (el) el.hidden = k !== v; });
  document.querySelectorAll('[data-view]').forEach(b => { if (b.dataset.view === v) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current'); });
  document.body.dataset.view = v;
  if (push) { const u = urlFor(); if (u !== location.pathname + location.search + location.hash) history.pushState(null, '', u); }
  if (S.IDX) renderView(v);
  document.title = { review: 'Game review', patterns: 'Improvement plan', openings: 'Openings', practice: 'Practice' }[v] + ' · Chess Pro';
  window.scrollTo(0, 0);
}
addEventListener('popstate', () => {
  const q = new URLSearchParams(location.search), v = q.get('view') || 'review', g = q.get('g');
  if (S.IDX && g && g !== S.gid && summary(g)) R.selectGame(g);
  setView(v, false);
});

/* ---------- a link to a game the site does not have yet ---------- */
const getJson = u => fetch(u, { cache: 'no-cache' }).then(r => { if (!r.ok) throw new Error(u); return r.json(); });
let waiting = null;
function notice(html) { const n = $('notice'); n.innerHTML = html + '<button type="button" class="btn sm ghost" data-notice="close" aria-label="Dismiss">' + ICON.close + '</button>'; n.hidden = false; }
function stopWaiting() { if (waiting) clearTimeout(waiting.t); waiting = null; $('notice').hidden = true; }
function openPublished(id) { S.list = S.IDX.games.filter(s => S.tcf === 'all' || s.time_class === S.tcf); R.selectGame(id); }
async function checkFor(id) {
  try { const d = await getJson('index.json'); if (d.games.some(s => s.id === id)) { S.IDX = d; return true; } } catch (e) { /* offline: try again */ }
  return false;
}
function waitForGame(id) {
  stopWaiting();
  const shownId = S.gid, w = waiting = { id, n: 0, t: 0 };
  notice('<span><b>This game is not published yet.</b> Showing your latest game; the new one opens as soon as it is ready.</span><button type="button" class="btn sm" data-notice="check">Check now</button>');
  const poll = async () => {
    if (waiting !== w) return;
    if (await checkFor(id)) {
      if (waiting !== w) return;
      if (S.gid === shownId) { stopWaiting(); openPublished(id); }
      else { S.list = S.IDX.games.filter(s => S.tcf === 'all' || s.time_class === S.tcf); renderGames(); notice('<span><b>Your new game is ready.</b></span><button type="button" class="btn sm" data-notice="open">Open it</button>'); }
      return;
    }
    if (waiting !== w) return;
    if (++w.n < 18) w.t = setTimeout(poll, 10000);
    else notice('<span><b>Still not published.</b> Check again in a few minutes.</span><button type="button" class="btn sm" data-notice="check">Check now</button>');
  };
  w.t = setTimeout(poll, 1500);
  w.poll = () => { clearTimeout(w.t); w.n = 0; poll(); };
}

/* ---------- time control ---------- */
function setTc(t) {
  S.tcf = t; S.list = S.IDX.games.filter(s => t === 'all' || s.time_class === t); P.resetPractice();
  document.querySelectorAll('[data-tc]').forEach(b => b.setAttribute('aria-pressed', b.dataset.tc === t));
  $('tcbtn').firstElementChild.textContent = t === 'all' ? 'All' : t[0].toUpperCase() + t.slice(1);
  // keep the open game if it fits the new filter, otherwise open the newest one that does, otherwise show an empty state
  if (!S.list.length) R.showEmpty();
  else if (!S.gid || !S.list.some(s => s.id === S.gid)) R.selectGame(S.list[0].id);
  else renderGames();
  if (S.view !== 'review') renderView(S.view);
}
function closeMenus() { $('tcmenu').classList.remove('open'); $('tcbtn').setAttribute('aria-expanded', 'false'); }

/* ---------- dialogs ---------- */
function bsetFill() {
  const P_ = BoardPrefs.prefs;
  $('bs-theme').innerHTML = Object.entries(BoardPrefs.THEMES).map(([k, t]) => `<button type="button" data-theme="${k}" aria-pressed="${P_.theme === k}"><span class="bs-board" style="--l:${t.l};--d:${t.d}"></span>${t.name}</button>`).join('');
  $('bs-set').innerHTML = Object.entries(BoardPrefs.SETS).map(([k, n]) => `<button type="button" data-set="${k}" aria-pressed="${P_.set === k}"><span class="bs-pcs">${['wN', 'bQ', 'wP'].map(p => `<i style="background-image:url(pieces/${k}/${p}.svg)"></i>`).join('')}</span>${n}</button>`).join('');
  [['bs-anim', 'anim'], ['bs-sound', 'sound'], ['bs-coords', 'coords'], ['bs-arrow', 'arrow']].forEach(([id, k]) => { $(id).checked = P_[k] !== false; });
}
function aboutFill() {
  const d = S.IDX;
  $('about-b').innerHTML = `<dl class="ov"><div><dt>Player</dt><dd>${esc(d.user)}</dd></div><div><dt>Last updated</dt><dd>${esc(d.generated || '–')}</dd></div><div><dt>Waiting for review</dt><dd>${d.pending || 0}</dd></div><div><dt>Engine</dt><dd>${esc(d.engine || 'Stockfish')}</dd></div></dl>
    <p class="note">Rapid and blitz games only. Moves are graded at depth 14 and re-checked at depth 18 with the top three moves when a move looks like a mistake. Grades and accuracy use Lichess's formulas (5 / 10 / 15 win-chance points for inaccuracy / mistake / blunder), so numbers differ from Chess.com's Game Review.</p>`;
}

/* ---------- one click handler for the whole app ---------- */
const SEL = '[data-bset],[data-g],[data-ply],[data-chip],[data-tile],[data-go],a[data-view],button[data-view],[data-tc],[data-tcd],[data-k],[data-mode],[data-tab],[data-report],[data-games-open],[data-notice],[data-gres],[data-gcol],[data-pw],[data-ocol],[data-otab],[data-osort],[data-practise],[data-plen],[data-pmode],[data-retry],[data-info],' +
  '#tcbtn,#games-close,#scrim,#b-start,#b-prev,#b-next,#b-end,#b-flip,#k-try,#k-reveal,#pz-hint,#pz-show,#pz-exit,#pr-next,#pr-hint,#pr-show,#pr-skip,#sp-check,#sp-none,#sp-show,#sp-next,#sp-reset,#ps-review,#ps-again';
document.addEventListener('click', e => {
  if (!S.IDX) return;
  if (!e.target.closest('#tcmenu')) closeMenus();
  const t = e.target.closest(SEL); if (!t) return; const d = t.dataset;
  if (d.bset !== undefined) { bsetFill(); $('bset').showModal(); }
  else if (d.info !== undefined) { aboutFill(); $('about').showModal(); }
  else if (d.view) setView(d.view);
  else if (d.tc || d.tcd) { setTc(d.tc || d.tcd); closeMenus(); }
  else if (t.id === 'tcbtn') { const o = $('tcmenu').classList.toggle('open'); t.setAttribute('aria-expanded', o); }
  else if (d.gamesOpen !== undefined) { if (narrow()) openGames(); }
  else if (t.id === 'games-close' || t.id === 'scrim') closeGames(false);
  else if (d.gres) { S.gf.res = d.gres; renderGames(); }
  else if (d.gcol) { S.gf.col = d.gcol; renderGames(); }
  else if (d.g !== undefined) { R.selectGame(d.g); }
  else if (d.retry) R.selectGame(d.retry);
  else if (d.tile) R.tileJump(d.tile);
  else if (d.chip) R.toggleFilter(d.chip);
  else if (d.k) R.jump(d.k === 'next' ? 1 : -1);
  else if (d.mode) R.setMode(d.mode);
  else if (d.tab) R.setTab(d.tab);
  else if (d.report !== undefined) { R.setTab('report'); const p = $('panel'); if (p && matchMedia('(max-width:820px)').matches) p.scrollIntoView({ behavior: 'smooth', block: 'start' }); }
  else if (d.go) { const i = d.go.lastIndexOf(','); setView('review'); R.selectGame(d.go.slice(0, i), +d.go.slice(i + 1)); }
  else if (d.practise) { P.setPMode('find'); P.setFocus(d.practise); setView('practice'); }
  else if (d.pmode) { P.setPMode(d.pmode); P.go(); }
  else if (d.plen) { P.setLen(+d.plen); P.go(); }
  else if (d.pw) { setWindow(+d.pw); patterns(); }
  else if (d.notice === 'check') { if (waiting) waiting.poll(); }
  else if (d.notice === 'open') { const id = waiting && waiting.id; stopWaiting(); if (id) openPublished(id); }
  else if (d.notice === 'close') stopWaiting();
  else if (d.ocol) { setColour(d.ocol); openings(); }
  else if (d.otab) { setOTab(d.otab); openings(); }
  else if (d.osort) { setSort(d.osort); openings(); }
  else if (t.id === 'k-try') R.startPuzzle();
  else if (t.id === 'k-reveal') R.reveal();
  else if (t.id === 'pz-hint') { S.puz.hint = S.G.plies[S.ply - 1].best_uci.slice(0, 2); R.render(); }
  else if (t.id === 'pz-show') { S.puz.status = 'shown'; S.puz.view = null; S.revealed.add(S.gid + ':' + S.ply); R.render(); }
  else if (t.id === 'pz-exit') R.exitPuzzle();
  else if (t.id === 'pr-next' || t.id === 'sp-next') P.next();
  else if (t.id === 'pr-skip') P.skip();
  else if (t.id === 'pr-hint') P.hint();
  else if (t.id === 'pr-show') P.showAnswer();
  else if (t.id === 'sp-check') P.spotAnswer(P.spotPicked());
  else if (t.id === 'sp-none') P.spotAnswer([]);
  else if (t.id === 'sp-show') P.spotShow();
  else if (t.id === 'sp-reset') P.spotReset();
  else if (t.id === 'ps-review') P.practiceAgain(true);
  else if (t.id === 'ps-again') P.practiceAgain(false);
  else if (t.id === 'b-start') R.go(0); else if (t.id === 'b-prev') R.go(S.ply - 1); else if (t.id === 'b-next') R.go(S.ply + 1); else if (t.id === 'b-end') R.go(1e9);
  else if (t.id === 'b-flip') R.flip();
  else if (d.ply) R.go(+d.ply, { show: true });
});
$('practice').addEventListener('change', e => { if (e.target.id === 'pfocus') { P.setFocus(e.target.value); P.go(); } });
$('bset').addEventListener('click', e => { const b = e.target.closest('[data-theme],[data-set]'); if (!b) return; e.preventDefault(); BoardPrefs.save(b.dataset.theme ? { theme: b.dataset.theme } : { set: b.dataset.set }); bsetFill(); });
[['bs-anim', 'anim'], ['bs-sound', 'sound'], ['bs-coords', 'coords'], ['bs-arrow', 'arrow']].forEach(([id, k]) => $(id).addEventListener('change', e => {
  BoardPrefs.save({ [k]: e.target.checked }); if (k === 'sound' && e.target.checked) BoardPrefs.sound('move'); if (k === 'arrow' && S.G) R.drawBoard({ anim: false, sound: false }); }));
for (const dlg of ['bset', 'about']) $(dlg).addEventListener('click', e => { if (e.target === $(dlg)) $(dlg).close(); });   // a click on the backdrop closes it

/* ---------- keyboard ---------- */
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') { closeGames(false); closeMenus(); }
  const tab = e.target.closest && e.target.closest('[data-tab]');
  if (tab && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) { const ts = [...document.querySelectorAll('[data-tab]')], i = ts.indexOf(tab), n = ts[(i + (e.key === 'ArrowRight' ? 1 : ts.length - 1)) % ts.length]; R.setTab(n.dataset.tab, true); e.preventDefault(); e.stopPropagation(); return; }
  if (!S.G || S.view !== 'review' || /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName) || e.metaKey || e.ctrlKey || e.altKey || (e.target.closest && e.target.closest('dialog'))) return;
  if (e.key === 'ArrowLeft') { R.go(S.ply - 1); e.preventDefault(); } else if (e.key === 'ArrowRight') { R.go(S.ply + 1); e.preventDefault(); }
  else if (e.key === 'Home') { R.go(0); e.preventDefault(); } else if (e.key === 'End') { R.go(1e9); e.preventDefault(); }
  else if (e.key === 'n' || e.key === 'N') R.jump(1); else if (e.key === 'p' || e.key === 'P') R.jump(-1);
  else if (e.key === 'f' || e.key === 'F') R.flip();
});

/* ---------- start ---------- */
const skeleton = '<div class="coach-body"><div class="skel" style="width:40%;height:14px"></div><div class="skel" style="width:70%;height:30px;margin-top:14px"></div><div class="skel" style="width:100%;height:60px;margin-top:16px"></div><div class="skel" style="width:90%;height:14px;margin-top:16px"></div></div>';
function fail() {
  $('review').classList.remove('loading'); $('review').classList.add('empty'); $('empty').hidden = false;
  $('empty').innerHTML = `<div class="state"><h2>Could not load the reviews</h2><p>The review data did not load. Check your connection and try again.</p><button type="button" class="btn pri" id="reload">${ICON.retry}Try again</button></div>`;
  $('reload').onclick = () => location.reload();
}
function boot() {
  S.mode = ui.get().mode; document.querySelectorAll('[data-mode]').forEach(b => b.setAttribute('aria-pressed', b.dataset.mode === S.mode));
  S.MB = new ChessBoard($('board'), { onMove: R.reviewMove });
  initTimeline(); initGames();
  $('moment').innerHTML = skeleton; $('review').classList.add('loading');
  import('../vendor/chess.js').then(m => { S.ChessJS = m.Chess; if (S.G && S.puz) R.drawBoard({ anim: false }); if (S.view === 'practice') P.redraw(); }).catch(() => {});
  const tl = $('tlcard'), mq = matchMedia('(max-width:820px)'); const fold = () => { tl.open = !mq.matches; }; fold(); mq.addEventListener('change', fold);
  Promise.all([getJson('index.json'), getJson('lessons.json').catch(() => ({})), getJson('signals.json').catch(() => null), getJson('notebook.json').catch(() => null)]).then(([d, les, sig, nb]) => {
    S.IDX = d; S.LES = les; S.SIG = sig; S.NB = nb; S.list = d.games; $('user').textContent = d.user; $('user').href = 'https://www.chess.com/member/' + encodeURIComponent(d.user);
    const q = new URLSearchParams(location.search), want = q.get('g'), v = q.get('view'), known = !!(want && summary(want)), first = known ? want : (S.list[0] && S.list[0].id);
    document.querySelectorAll('[data-tc]').forEach(b => b.setAttribute('aria-pressed', b.dataset.tc === 'all'));
    if (first) R.selectGame(first); else R.showEmpty();
    setView(VIEWS.includes(v) ? v : 'review', false);
    if (want && !known) waitForGame(want);     // a link from a notification can arrive before the site has the game
  }).catch(fail);
}
boot();
