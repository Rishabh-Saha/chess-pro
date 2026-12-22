/* Practice: "find the move" (spaced repetition on your own mistakes) and "spot the danger", played in short sessions. */
import { S } from './state.js';
import { pstore, psave, sstore, ssave, ui } from './storage.js';
import * as U from './util.js';
const { $, esc, ICON, CLS, summary, uciSan, board, pieceIsMine, destsOf, inCheck, tryMove, moveUci } = U;

const DAY = 864e5, BOX = [0, 1, 3, 7, 21, 60];
let PMODE = 'find', PFOCUS = null, PZ = null, SP = null, PB = null, SES = null;
export const pmode = () => PMODE;
export function setPMode(m) { PMODE = m; SES = null; PZ = null; SP = null; }
export function setFocus(f) { PFOCUS = f; SES = null; PZ = null; }
export function resetPractice() { SES = null; PZ = null; SP = null; }
export function setLen(n) { ui.set({ plen: n }); SES = null; PZ = null; SP = null; }

const dangerKeys = () => (S.SIG ? Object.keys(S.SIG.signals).filter(k => S.SIG.signals[k].verdict === 'danger') : []);
const sigL = k => (S.SIG && S.SIG.labels[k]) || [k, '', ''];
const focusOk = (p, f) => {
  if (!f || f === 'all') return true;
  if (f.startsWith('tag:')) return p.tag === f.slice(4);          // a recurring-mistake habit from the Patterns page
  const t = (S.SIG && S.SIG.tags[p.id]) || []; return f === 'signals' ? t.some(k => dangerKeys().includes(k)) : t.includes(f);
};
/* positions from your repeated opening choices (notebook.py), for the chosen time control */
const drillsOf = ids => { const st = S.NB && S.NB.sets && S.NB.sets[S.tcf]; return st ? st.drills.filter(p => ids.has(p.g)) : []; };
export function pqueue() {
  const st = pstore(), now = Date.now(), ids = new Set(S.list.map(s => s.id)), all = S.IDX.puzzles.filter(p => ids.has(p.g)), dr = drillsOf(ids);
  if (PFOCUS === null) PFOCUS = all.filter(p => focusOk(p, 'signals')).length >= 5 ? 'signals' : 'all';
  else if (PFOCUS === 'opening') { if (!dr.length) PFOCUS = 'all'; }
  else if (PFOCUS !== 'all' && !all.some(p => focusOk(p, PFOCUS))) PFOCUS = 'all';   // e.g. a habit that only exists in Rapid, after switching to Blitz
  const ps = PFOCUS === 'opening' ? dr : all.filter(p => focusOk(p, PFOCUS));
  return { st, ps, all, dr, due: ps.filter(p => st[p.id] && st[p.id].due <= now).sort((a, b) => st[a.id].due - st[b.id].due), fresh: ps.filter(p => !st[p.id]) };
}
const hsh = t => { let h = 2166136261; for (const c of t) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); } return h >>> 0; };
function squeue() {
  const st = sstore(), ids = new Set(S.list.map(s => s.id)), ds = (S.SIG ? S.SIG.drills : []).filter(d => ids.has(d.g));
  const fresh = ds.filter(d => !st[d.id]).sort((a, b) => hsh(a.id) - hsh(b.id)), retry = ds.filter(d => st[d.id] && st[d.id].last === 0).sort((a, b) => st[a.id].t - st[b.id].t);
  return { st, ds, fresh, retry };
}
function precord(p, ok) {
  const st = pstore(), o = st[p.id] || { box: 0, n: 0, ok: 0 }; o.n++;
  if (ok) { o.ok++; o.box = Math.min(5, o.box + 1); o.due = Date.now() + BOX[o.box] * DAY; } else { o.box = 0; o.due = Date.now() + 10 * 60 * 1000; }
  st[p.id] = o; psave(st);
}

/* ---------- page shell ---------- */
function focusOpts(q) {
  if (PMODE !== 'find') return '';
  const n = f => (f === 'opening' ? q.dr.length : q.all.filter(p => focusOk(p, f)).length), sg = S.SIG ? S.SIG.signals : {};
  const tags = [...new Set(q.all.map(p => p.tag).filter(t => t && S.LES[t]))].map(t => ['tag:' + t, S.LES[t][0]]);
  const opts = [['all', 'All positions'], ['signals', 'Your danger signals'], ['opening', 'Opening decisions']].concat(Object.keys(sg).filter(k => ['danger', 'maybe'].includes(sg[k].verdict)).map(k => [k, sigL(k)[0]]), tags).filter(([f]) => f === 'all' || n(f) > 0);
  return `<label class="fld">Focus<select id="pfocus">${opts.map(([f, l]) => `<option value="${f}" ${f === PFOCUS ? 'selected' : ''}>${esc(l)} (${n(f)})</option>`).join('')}</select></label>`;
}
function shell() {
  const el = $('practice'); if ($('pboard') && el.dataset.mode === PMODE) return;
  el.innerHTML = `<div class="ph"><h1>Practice</h1>
    <div class="seg" role="group" aria-label="Practice mode"><button type="button" data-pmode="find" aria-pressed="${PMODE === 'find'}">Find the move</button><button type="button" data-pmode="spot" aria-pressed="${PMODE === 'spot'}">Spot the danger</button></div>
    <details class="popt"><summary class="btn sm">Options${ICON.down}</summary><div class="popt-b" id="popt"></div></details></div>
    <div class="prac" id="pwrap"><div class="pboardcol"><div class="pturn" id="pturn"></div><div id="pboard" role="img" aria-label="Practice board"></div></div><div class="pside" id="pside" aria-live="polite"></div></div>
    <div id="pdone"></div>`;
  el.dataset.mode = PMODE;
  PB = new ChessBoard($('pboard'), PMODE === 'spot' ? { onSquare: spotSquare } : { onMove: practiceMove });
}
function options(q) {
  const len = ui.get().plen;
  $('popt').innerHTML = `${focusOpts(q)}<div class="fld"><span>Session length</span><div class="seg sm" role="group" aria-label="Session length">${[5, 10, 20].map(n => `<button type="button" data-plen="${n}" aria-pressed="${len === n}">${n}</button>`).join('')}</div></div>
    <details class="disc"><summary>How practice works${ICON.down}</summary><p class="txt dim">${PMODE === 'find'
      ? 'These are positions from your own games where you went wrong and one move clearly stood out. Solve one correctly on the first try and it comes back after 1, 3, 7, 21 and 60 days; miss it and it comes back in 10 minutes. Positions that are due come first. Progress is saved in this browser.'
      : 'These are positions just after your opponent moved. Find every piece of yours that is loose: undefended and attacked, or attacked by a cheaper piece. Missing this was one of the habits the danger-signal model flags. Sometimes nothing is loose.'}</p></details>`;
}
function sessionDone(html) { $('pwrap').hidden = true; $('pdone').innerHTML = html; }
const progress = () => `<div class="prog" role="progressbar" aria-valuemin="0" aria-valuemax="${SES.items.length}" aria-valuenow="${SES.i}" aria-label="Session progress"><i style="width:${SES.i / SES.items.length * 100}%"></i></div>`;
const head = (title) => `<div class="pcount"><b>Position ${Math.min(SES.i + 1, SES.items.length)} of ${SES.items.length}</b><span>${SES.results.filter(r => r === true).length} correct</span></div>${progress()}<h2 class="ptitle">${title}</h2>`;

/* ---------- sessions ---------- */
function startSession(items) {
  SES = { mode: PMODE, items, i: 0, results: [] };
  if (PMODE === 'find') PZ = items[0] ? { p: items[0], status: null, tries: 0, hint: null, view: null } : null;
  else SP = items[0] ? { d: items[0], sel: [], status: null, tries: 0 } : null;
}
function summaryCard() {
  const n = SES.items.length, ok = SES.results.filter(r => r === true).length, redo = SES.items.filter((_, i) => SES.results[i] !== true);
  sessionDone(`<div class="card pad done"><h2>Session complete</h2><p class="big"><b>${ok} / ${n}</b> correct</p><p class="txt dim">${redo.length ? `${redo.length} position${redo.length > 1 ? 's' : ''} to revisit.` : 'You solved every position on the first try.'}</p>
    <div class="row">${redo.length ? '<button type="button" class="btn pri" id="ps-review">Review mistakes</button>' : ''}<button type="button" class="btn${redo.length ? '' : ' pri'}" id="ps-again">Practise again</button></div></div>`);
}
export function practiceAgain(redoOnly) {
  const items = redoOnly ? SES.items.filter((_, i) => SES.results[i] !== true) : null;
  if (redoOnly && items.length) { startSession(items); } else { SES = null; PZ = null; SP = null; }
  go();
}
function advance() {
  SES.i++; if (SES.i >= SES.items.length) { SES.finished = true; PZ = null; SP = null; return; }
  if (PMODE === 'find') PZ = { p: SES.items[SES.i], status: null, tries: 0, hint: null, view: null };
  else SP = { d: SES.items[SES.i], sel: [], status: null, tries: 0 };
}
export function next() { advance(); go(); }
export function go() { if (PMODE === 'spot') spot(); else practice(); }

/* ---------- find the move ---------- */
export function practice() {
  shell(); const q = pqueue(); options(q);
  if (!SES || SES.mode !== 'find') { const n = ui.get().plen, items = q.due.concat(q.fresh).slice(0, n); if (items.length) startSession(items); else SES = { mode: 'find', items: [], i: 0, results: [] }; }
  if (!SES.items.length) { sessionDone(`<div class="card pad done"><h2>${q.ps.length ? 'All done for now' : 'No practice positions yet'}</h2><p class="txt dim">${q.ps.length ? `The next position is due ${nextDue(q)}.` : 'Positions appear here when a game has a mistake where one move clearly stood out.'}</p></div>`); $('pturn').innerHTML = ''; return; }
  if (SES.finished) { summaryCard(); $('pturn').innerHTML = ''; return; }
  $('pwrap').hidden = false; $('pdone').innerHTML = ''; card(q); draw({ anim: false, sound: false });
}
const nextDue = q => { const t = q.ps.map(p => q.st[p.id] && q.st[p.id].due).filter(Boolean).sort((a, b) => a - b)[0]; return t ? new Date(t).toLocaleString() : 'later'; };
function card(q) {
  q = q || pqueue(); const p = PZ.p, white = p.fen.split(' ')[1] === 'w', s = summary(p.g), done = PZ.status === 'ok' || PZ.status === 'shown', learned = q.ps.filter(x => q.st[x.id] && q.st[x.id].box >= 3).length; let msg = '';
  if (PZ.status === 'ok') { const top = PZ.uci === p.best; msg = `<div class="pzmsg ok" role="status"><b>${ICON.check}${top ? `Correct: ${esc(p.san)} is the strongest move.` : `Good: ${esc(uciSan(p.fen, PZ.uci))} is close to the best move, ${esc(p.san)}.`}</b><p class="txt">In the game you played ${esc(p.played)}. ${esc(p.note)}</p>
    <details class="disc"><summary>Show continuation${ICON.down}</summary><p class="txt dim">${esc(p.line.join(' '))}</p></details></div>`; }
  else if (PZ.status === 'no') msg = `<div class="pzmsg no" role="status"><b>Try again</b><p class="txt">Look for a stronger continuation${PZ.tries >= 2 ? ', or use the hint' : ''}.</p></div>`;
  else if (PZ.status === 'shown') msg = `<div class="pzmsg" role="status"><b>The best move was ${esc(p.san)}</b><p class="txt">${esc(p.line.join(' '))}<br>In the game you played ${esc(p.played)}. ${esc(p.note)} This position comes back in 10 minutes.</p></div>`;
  $('pturn').innerHTML = `<span class="dot ${white ? 'w' : 'b'}"></span><b>${white ? 'White' : 'Black'} to move</b>`;
  $('pside').innerHTML = `${head(`Find the best move for ${white ? 'White' : 'Black'}`)}<div class="ctx">From your game against ${esc(p.opp)} · move ${Math.ceil(p.ply / 2)} · ${esc((p.date || '').slice(0, 10))}${s ? ` · ${esc(s.time_class)}` : ''}</div>
    ${done || PZ.status === 'no' ? '' : `<p class="txt">Drag a piece, or click it and then a highlighted square.${p.last ? ' Their last move is highlighted.' : ''}</p>`}${msg}
    <div class="row">${done ? `<button type="button" class="btn pri" id="pr-next">${SES.i + 1 >= SES.items.length ? 'Finish session' : 'Next position'}${ICON.right}</button><button type="button" class="btn" data-go="${esc(p.g)},${p.ply}">Open in game review</button>`
      : `<button type="button" class="btn" id="pr-hint">Hint</button><button type="button" class="btn" id="pr-show">Show answer</button><button type="button" class="btn ghost" id="pr-skip">Skip</button>`}</div>
    <div class="pstats"><span>Due now <b>${q.due.length}</b></span><span>New <b>${q.fresh.length}</b></span><span>Learned <b>${learned}</b> of ${q.ps.length}</span></div>`;
}
function draw(opt) {
  if (!PZ || !PB) return; const p = PZ.p, white = p.fen.split(' ')[1] === 'w', v = PZ.view, done = PZ.status === 'ok' || PZ.status === 'shown';
  PB.set({ fen: v ? v.fen : p.fen, orient: white ? 'white' : 'black', last: v ? v.last : (p.last ? [p.last.slice(0, 2), p.last.slice(2, 4)] : null), check: v ? v.check : inCheck(p.fen),
    dests: !done && !v ? destsOf(p.fen) : null, color: white ? 'w' : 'b', arrows: PZ.status === 'shown' ? [{ from: p.best.slice(0, 2), to: p.best.slice(2, 4) }] : [], hint: PZ.hint, marks: [], badge: null }, opt);
}
export function redraw() { if (PMODE === 'find') draw({ anim: false, sound: false }); }
function finish(correct) { if (SES && SES.results[SES.i] == null) SES.results[SES.i] = correct; }
function practiceMove(f, t, drag, promo) {
  if (!PZ || !S.ChessJS || PZ.busy || PZ.status === 'ok' || PZ.status === 'shown') return;
  const p = PZ.p, c = new S.ChessJS(p.fen); try { tryMove(c, f, t, promo); } catch (e) { return; }
  const uci = moveUci(f, t, promo); PZ.view = { fen: c.fen(), last: [f, t], check: c.inCheck() }; PZ.hint = null;
  if (p.alts.includes(uci)) {
    const first = PZ.tries === 0 && !PZ.hinted; PZ.status = 'ok'; PZ.uci = uci; precord(p, first); finish(first); card(); draw();
    if (uci === p.best && p.line[1]) setTimeout(() => { if (!PZ || PZ.p !== p || !PZ.view) return; const c2 = new S.ChessJS(PZ.view.fen);
      try { const m = c2.move(p.line[1]); PZ.view = { fen: c2.fen(), last: [m.from, m.to], check: c2.inCheck() }; draw(); } catch (e) { /* ignore */ } }, 600);
  } else { PZ.status = 'no'; PZ.tries++; PZ.busy = true; card(); draw(); setTimeout(() => { if (PZ && PZ.p === p) { PZ.view = null; PZ.busy = false; draw(); } }, 650); }
}
export function hint() { PZ.hint = PZ.p.best.slice(0, 2); PZ.hinted = true; draw(); }
export function showAnswer() { PZ.status = 'shown'; PZ.view = null; precord(PZ.p, false); finish(false); card(); draw(); }
export function skip() { advance(); go(); }   // a skipped position counts as one to revisit

/* ---------- spot the danger ---------- */
export function spot() {
  shell(); const q = squeue(); options(q);
  if (!SES || SES.mode !== 'spot') { const n = ui.get().plen, items = q.fresh.concat(q.retry).slice(0, n); if (items.length) startSession(items); else SES = { mode: 'spot', items: [], i: 0, results: [] }; }
  if (!SES.items.length) { sessionDone(`<div class="card pad done"><h2>${q.ds.length ? 'You have done all of these' : 'No positions yet'}</h2><p class="txt dim">${q.ds.length ? '' : 'Positions appear here once your games have moments just after your opponent moved.'}</p>${q.ds.length ? '<div class="row"><button type="button" class="btn pri" id="sp-reset">Start again</button></div>' : ''}</div>`); $('pturn').innerHTML = ''; return; }
  if (SES.finished) { summaryCard(); $('pturn').innerHTML = ''; return; }
  $('pwrap').hidden = false; $('pdone').innerHTML = ''; spotCard(q); drawSpot({ anim: false, sound: false });
}
function spotCard(q) {
  q = q || squeue(); const d = SP.d, s = summary(d.g), white = d.fen.split(' ')[1] === 'w', done = SP.status === 'ok' || SP.status === 'shown';
  const whyTxt = d.ans.length ? `Loose: ${d.why.join('; ')}.` : 'Nothing was loose.';
  const game = `In the game you played ${esc(d.played)}${['mistake', 'blunder', 'inaccuracy'].includes(d.cls) ? `, ${d.cls === 'inaccuracy' ? 'an' : 'a'} ${CLS[d.cls].n.toLowerCase()}` : ''}.`; let msg = '';
  if (SP.status === 'ok') msg = `<div class="pzmsg ok" role="status"><b>${ICON.check}Right.</b><p class="txt">${esc(whyTxt)} ${game}</p></div>`;
  else if (SP.status === 'shown') msg = `<div class="pzmsg" role="status"><p class="txt">${esc(whyTxt)} ${game}</p></div>`;
  else if (SP.status === 'no') { const miss = d.ans.filter(x => !SP.sel.includes(x)).length, extra = SP.sel.filter(x => !d.ans.includes(x));
    msg = `<div class="pzmsg no" role="status"><b>Not quite</b><p class="txt">${miss ? `${miss} loose ${miss === 1 ? 'piece is' : 'pieces are'} still to find. ` : ''}${extra.length ? `${extra.join(', ')} ${extra.length === 1 ? 'is' : 'are'} not loose. ` : ''}Try again${SP.tries >= 2 ? ', or show the answer' : ''}.</p></div>`; }
  $('pturn').innerHTML = `<span class="dot ${white ? 'w' : 'b'}"></span><b>You are ${white ? 'White' : 'Black'}</b>`;
  $('pside').innerHTML = `${head('Spot the danger')}<div class="ctx">From your game against ${esc(d.opp)} · before your move ${Math.ceil(d.ply / 2)} · ${esc((d.date || '').slice(0, 10))}${s ? ` · ${esc(s.time_class)}` : ''}</div>
    ${done ? '' : '<p class="txt">Their last move is highlighted. Click each loose piece of yours (click again to unselect), then Check.</p>'}${msg}
    <div class="row">${done ? `<button type="button" class="btn pri" id="sp-next">${SES.i + 1 >= SES.items.length ? 'Finish session' : 'Next position'}${ICON.right}</button><button type="button" class="btn" data-go="${esc(d.g)},${d.ply - 1}">Open in game review</button>`
      : `<button type="button" class="btn pri" id="sp-check">Check (${SP.sel.length} picked)</button><button type="button" class="btn" id="sp-none">Nothing is loose</button><button type="button" class="btn ghost" id="sp-show">Show answer</button>`}</div>
    <div class="pstats"><span>New <b>${q.fresh.length}</b></span><span>To retry <b>${q.retry.length}</b></span><span>Positions <b>${q.ds.length}</b></span></div>`;
}
function drawSpot(opt) {
  if (!SP || !PB) return; const d = SP.d, white = d.fen.split(' ')[1] === 'w', done = SP.status === 'ok' || SP.status === 'shown';
  const marks = done ? d.ans.map(sq => ({ sq, ring: '#2f9e44' })).concat(SP.sel.filter(x => !d.ans.includes(x)).map(sq => ({ sq, ring: '#e03131' }))) : SP.sel.map(sq => ({ sq, fill: 'rgba(40,120,255,.75)' }));
  PB.set({ fen: d.fen, orient: white ? 'white' : 'black', last: d.last ? [d.last.slice(0, 2), d.last.slice(2, 4)] : null, check: false, dests: null, arrows: [], hint: null, badge: null, marks }, opt);
}
function spotSquare(sq) {
  if (!SP || SP.status === 'ok' || SP.status === 'shown') return;
  const d = SP.d, white = d.fen.split(' ')[1] === 'w', at = board(d.fen); if (!pieceIsMine(at, sq, white) || at[sq].toLowerCase() === 'k') return;
  SP.sel = SP.sel.includes(sq) ? SP.sel.filter(x => x !== sq) : SP.sel.concat(sq); if (SP.status === 'no') SP.status = null; spotCard(); drawSpot();
}
export function spotAnswer(sel) {
  const d = SP.d, ok = sel.length === d.ans.length && sel.every(x => d.ans.includes(x));
  if (SP.tries === 0 && !SP.recorded) { const st = sstore(), o = st[d.id] || { n: 0, ok: 0 }; o.n++; o.ok += ok ? 1 : 0; o.last = ok ? 1 : 0; o.t = Date.now(); st[d.id] = o; ssave(st); SP.recorded = true; finish(ok); }
  SP.sel = sel; if (ok) SP.status = 'ok'; else { SP.status = 'no'; SP.tries++; } spotCard(); drawSpot();
}
export function spotShow() {
  if (!SP.recorded) { const st = sstore(); st[SP.d.id] = { n: ((st[SP.d.id] || {}).n || 0) + 1, ok: (st[SP.d.id] || {}).ok || 0, last: 0, t: Date.now() }; ssave(st); SP.recorded = true; finish(false); }
  SP.status = 'shown'; spotCard(); drawSpot();
}
export function spotPicked() { return SP ? SP.sel : []; }
export function spotReset() { ssave({}); SES = null; SP = null; spot(); }
