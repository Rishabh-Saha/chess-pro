/* The Review page: result header, board, coaching panel (guided or learn mode), key moments, moves, report. */
import { S } from './state.js';
import { ui } from './storage.js';
import * as U from './util.js';
import { timeline, cursor, timeChart, qualityBars, accBars } from './charts.js';
import { renderGames } from './games.js';
const { $, esc, ICON, CLS, BAD, TOP, isFork, warnOf, warnPill, decidedOf, decidedText, gradeOf, gradePill, sideEval, evalText, label, keys, fenAt, opp, accOf, fmtClock, clockAt, base, timeLabel, when, cap, pct, EVW, PHASES } = U;

const mobile = () => matchMedia('(max-width:820px)').matches;
const reduced = () => matchMedia('(prefers-reduced-motion:reduce)').matches;
const lockKey = (i = S.ply) => S.gid + ':' + i;
/* in learn mode a mistake of yours stays hidden-answer until you try it, or ask */
export function locked(i = S.ply) {
  if (S.mode !== 'learn' || !S.G || i < 1) return false; const p = S.G.plies[i - 1];
  return !!p && p.side === S.G.me && BAD.includes(p.cls) && !S.revealed.has(lockKey(i));
}
const stripAnswer = t => String(t || '').replace(/\s*\([^()]*was the move\)/g, '');

/* ---------- board ---------- */
export function drawBoard(opt) {
  const g = S.G, puz = S.puz, sp = puz ? S.ply - 1 : S.ply, last = sp > 0 ? g.plies[sp - 1] : null;
  const v = puz && puz.view, done = puz && (puz.status === 'ok' || puz.status === 'shown');
  const wantArrow = BoardPrefs.prefs.arrow !== false;
  const arrow = puz ? (puz.status === 'shown' ? g.plies[S.ply - 1].best_uci : null)
    : (wantArrow && last && !TOP.includes(last.cls) && !locked(sp) ? last.best_uci : null);
  const gl = last && gradeOf(last);
  const fork = (!puz && wantArrow && last && U.isFork(last) && last.coach.aim) ? last.coach.aim.map(to => ({ from: last.uci.slice(2, 4), to, color: '#F0A020' })) : [];   // the forking piece to what it hits
  const badge = (!puz && last && !['good', 'excellent'].includes(last.cls) && !(last.book && !last.miss)) ? { sq: last.uci.slice(2, 4), c: gl.c, b: gl.b } : null;
  const fen = v ? v.fen : fenAt(g, sp);
  S.MB.set({ fen, orient: S.flip ? 'black' : 'white', last: v ? v.last : (last ? [last.uci.slice(0, 2), last.uci.slice(2, 4)] : null),
    check: v ? v.check : !!(last && /[+#]/.test(last.san)), dests: puz && !done && !v ? U.destsOf(fen) : null, color: g.me === 'white' ? 'w' : 'b',
    arrows: (arrow ? [{ from: arrow.slice(0, 2), to: arrow.slice(2, 4) }] : []).concat(fork), hint: puz && puz.hint, badge }, opt);
  const e = sp === 0 ? g.start_eval : g.plies[sp - 1].eval, pc = U.wp(e), whiteBig = pc >= 50;
  const fill = $('evalfill'), txt = $('evaltxt');
  fill.style.height = pc + '%'; fill.style.top = S.flip ? '0' : 'auto'; fill.style.bottom = S.flip ? 'auto' : '0';
  txt.textContent = evalText(e).replace('+', '').replace('−', '-'); txt.classList.toggle('on-light', whiteBig);
  const near = (whiteBig === !S.flip); txt.style[near ? 'bottom' : 'top'] = '0'; txt.style[near ? 'top' : 'bottom'] = 'auto';
  $('evalbar').setAttribute('aria-label', 'Evaluation: ' + sideEval(e));
  $('evalhfill').style.width = pc + '%'; const ht = $('evalhtxt'); ht.textContent = sideEval(e);
  ht.classList.toggle('on-light', whiteBig); ht.style.left = whiteBig ? '8px' : 'auto'; ht.style.right = whiteBig ? 'auto' : '8px';
}
export function players() {
  const g = S.G, you = g.me, bottom = S.flip ? 'black' : 'white', top = bottom === 'white' ? 'black' : 'white', b = base(g), sp = S.puz ? S.ply - 1 : S.ply;
  const mk = s => { const nm = s === 'white' ? g.white : g.black, el = s === 'white' ? g.white_elo : g.black_elo, me = s === you, c = clockAt(g, s, sp);
    return `<div class="who"><span class="dot ${s === 'white' ? 'w' : 'b'}" aria-hidden="true"></span><b>${esc(nm)}</b>${me ? '<span class="you">You</span>' : ''}<span class="elo">${esc(el || '')}</span><span class="acc${me ? ' me' : ''}" title="Accuracy">${accOf(g, s)}%</span></div>
    ${c != null ? `<span class="clk${b && c < b * 0.1 ? ' low' : ''}" title="Clock">${fmtClock(c)}</span>` : ''}`; };
  $('players-top').innerHTML = mk(top); $('players-bot').innerHTML = mk(bottom);   // whoever is at the bottom of the board, with their clock
}
export function flip() { S.flip = !S.flip; players(); drawBoard({ anim: false, sound: false }); }

/* ---------- result header ---------- */
export function hero() {
  const g = S.G, me = g.me, v = g.verdict || {}, res = v.res || U.outcome(g), rd = g.rating_diff, o = opp(g);
  const head = (v.head || (res === 'W' ? 'You won' : res === 'L' ? 'You lost' : 'Draw')).replace(/^You\s+/i, ''), title = cap(head) + (v.how ? ' ' + v.how : '');
  const meta = [timeLabel(g), `${Math.ceil(g.plies.length / 2)} moves`, when(g.date).toLocaleDateString('en', { month: 'short', day: 'numeric' })].join(' · ');
  const f = v.focus, fp = f && g.plies[f - 1];
  $('hero').innerHTML = `<div class="rh-main" data-games-open><span class="res ${res}" aria-label="${res === 'W' ? 'Win' : res === 'L' ? 'Loss' : 'Draw'}">${res}</span>
    <div class="rh-t"><div class="rh-title">${esc(title)}${rd == null ? '' : `<span class="rd ${rd > 0 ? 'up' : rd < 0 ? 'dn' : 'eq'}" title="Rating change from this game">${U.sgn(rd)}</span>`}</div>
    <div class="rh-meta"><span class="vs">vs ${esc(o.n)} · </span>${esc(meta)}</div></div>
    <button type="button" class="gbtn" id="gtoggle" data-games-open aria-haspopup="dialog" aria-expanded="false" aria-controls="games">${ICON.list}<span>Games</span></button></div>
    <div class="rh-act"><button type="button" class="btn sm" data-report>${ICON.review}Game summary</button>${fp ? `<button type="button" class="btn sm" data-ply="${f}">${ICON.star}Turning point</button>` : ''}</div>`;
}

/* ---------- coaching panel ---------- */
/* a mistake made by your opponent is not one of yours: say so, and say whether your reply made use of it */
const theirError = p => (p.side !== S.G.me && BAD.includes(p.cls) ? p.cls : null);
function replyNote(p) {
  const nx = S.G.plies[S.ply];
  if (!theirError(p) || !nx || nx.side !== S.G.me) return '';
  if (nx.miss) return `Your reply ${nx.san} did not take advantage of it.`;
  return ['brilliant', 'great', 'best', 'excellent'].includes(nx.cls) ? `Your reply ${nx.san} took advantage of it.` : '';
}
/* what to say when none of your moves is a key moment: only claim "no mistakes" if the mistake chips are on */
const noKeys = () => (S.filt.has('blunder') && S.filt.has('mistake') ? 'No blunders or mistakes of yours' : 'No key moments of yours');
const stat = (l, v, c) => `<div class="kv"><span>${l}</span><b${c ? ` style="color:${c}"` : ''}>${v}</b></div>`;
export function coach() {
  const g = S.G, box = $('moment'), ks = keys(), n = g.plies.length;
  if (S.puz) { puzzleCard(box); return; }
  const idx = ks.findIndex(k => k.i === S.ply), prev = [...ks].reverse().find(k => k.i < S.ply), next = ks.find(k => k.i > S.ply), oi = g.opening_info || {};
  let eyebrow, body = '', color = 'var(--border)';
  if (S.ply === 0) {
    eyebrow = 'Start position';
    body = `<div class="mv-row"><span class="mv-san sm">${esc(oi.name || g.opening || 'Game start')}</span></div>${g.termination ? `<small class="sub">${esc(g.termination)}</small>` : ''}
      <p class="txt">Step through the game with the arrows, or jump straight to your key moments.</p>`;
  } else {
    const p = g.plies[S.ply - 1], c = gradeOf(p), mine = p.side === g.me, co = p.coach || {}, notes = co.notes && co.notes.length ? co.notes : null, lk = locked();
    color = c.c; eyebrow = idx >= 0 ? `Key moment <b>${idx + 1} of ${ks.length}</b>` : `Move <b>${S.ply} of ${n}</b>`;
    body = `<div class="mv-row"><span class="mv-san">${esc(label(p, S.ply))}</span>${gradePill(p)}${warnPill(p)}</div><small class="sub">${mine ? 'Your move' : theirError(p) ? `Your opponent's ${theirError(p)}` : "Opponent's move"}${p.spent != null ? ` · ${Math.round(p.spent)}s` : ''}</small>`;
    if (replyNote(p)) body += `<p class="txt oppnote">${esc(replyNote(p))}</p>`;
    if (c.book) body += `<p class="txt">Part of opening theory: <b>${esc(p.book_name || oi.name || 'the opening')}</b>.</p>`;
    else if (p.loss >= 0.1) body += `<div class="kvs">${stat('Win probability lost', `−${p.loss.toFixed(1)} points`, c.c)}${stat('Evaluation', `${sideEval(U.evBefore(g, S.ply))} → ${sideEval(p.eval)}`)}</div>`;
    if (lk) {
      body += `<div class="learn"><b>Learn mode.</b> What would you play here? The answer, the engine line and the explanation stay hidden until you try.<div class="row">
        <button type="button" class="btn pri" id="k-try">${ICON.bulb}Find a better move</button><button type="button" class="btn" id="k-reveal">${ICON.eye}Show explanation</button></div></div>`;
    } else {
      let why = '';
      if (p.miss) why += `<p class="txt"><b>Miss:</b> your opponent's last move was a mistake, and this move did not take advantage of it.</p>`;
      if (co.kind === 'diff') why += `<p class="txt dim">No tactic found. What differs between the two engine lines (this may not be the whole reason):</p>`;
      if (notes) why += notes.map(t => `<p class="txt">${esc(t)}</p>`).join('');
      else if (p.why) why += `<p class="txt">${esc(p.why.text)}</p>`;
      if (!c.book && !notes && !p.why) { if (p.cls === 'best') why += `<p class="txt">The engine's top choice.</p>`; else if (p.cls === 'great') why += `<p class="txt">The only good move here.</p>`; else if (p.cls === 'brilliant') why += `<p class="txt">A good move that gives up material.</p>`; }
      if (oi.exit === S.ply) why += `<div class="theory"><b>${mine ? 'You left' : 'Your opponent left'} opening theory here.</b> ${oi.alts && oi.alts.length ? `Book moves in this position: ${oi.alts.map(a => `<b>${esc(a[0])}</b>${a[0] === oi.best ? " (also the engine's choice)" : ''}${a[1] ? ' · ' + esc(a[1]) : ''}`).join('; ')}.` : ''}</div>`;
      if (why) body += `<h4 class="h4">What happened</h4>${why}`;
      const dc = !c.book && decidedOf(g, S.ply); if (dc) body += `<p class="txt dim decided">${esc(decidedText(dc, mine))}</p>`;
      if (mine && co.tag && co.tag !== 'other' && S.LES[co.tag]) body += `<span class="tagchip">Pattern: ${esc(S.LES[co.tag][0])}</span>`;
      if (co.tactic) body += `<span class="tagchip tactic">Tactic: ${co.tactic === 'fork' ? 'Fork' : mine ? 'Allows a fork' : 'Fork chance for you'}</span>`;
      if (mine && BAD.includes(p.cls) && p.why) body += `<button type="button" class="btn pri wide" id="k-try">${ICON.bulb}Find a better move</button>`;
      if (p.why) {
        const ln = (tag, col, arr, e) => `<b style="color:${col}">${tag}</b><div class="mv-line">${arr.map(m => `<span>${esc(m)}</span>`).join('')}</div><em>${sideEval(e)}</em>`;
        if (!TOP.includes(p.cls) && !c.book) body += `<details class="disc"><summary>Best move<em>${esc(p.best)}</em>${ICON.down}</summary><p class="txt dim">The engine's top move here was <b>${esc(p.best)}</b>${p.pv && p.pv.length > 1 ? ` (${esc(p.pv.join(' '))})` : ''}. It is drawn on the board as a green arrow.${castling(p.best)}</p></details>`;
        body += `<details class="disc"><summary>Engine continuation${ICON.down}</summary><div class="lines">${ln('Better', 'var(--best)', p.why.bl, p.why.be)}${ln('Played', c.c, p.why.pl, p.why.pe)}</div>${notes ? `<p class="txt dim">${esc(p.why.text)}</p>` : ''}<p class="note">Checked at depth ${p.why.depth}. These are the engine's expected moves, not the only good ones.</p></details>`;
      } else if (!TOP.includes(p.cls) && !c.book) body += `<p class="txt">Better was <b>${esc(p.best)}</b>${p.pv && p.pv.length > 1 ? ` (${esc(p.pv.join(' '))})` : ''}.${castling(p.best)}</p>`;
    }
  }
  const modes = `<div class="modesw" role="group" aria-label="Review mode"><button type="button" data-mode="guided" aria-pressed="${S.mode === 'guided'}" title="Show the explanation and the better move straight away">Guided</button><button type="button" data-mode="learn" aria-pressed="${S.mode === 'learn'}" title="Hide the answer until you have tried the position">Learn</button></div>`;
  box.style.setProperty('--gc', color);
  box.innerHTML = `<div class="coach-h"><span class="eyebrow">${eyebrow}</span>${modes}</div><div class="coach-body">${body}</div>
    <div class="coach-f"><button type="button" class="btn" data-k="prev" ${prev ? '' : 'disabled'}>${ICON.left}Previous</button><button type="button" class="btn pri" data-k="next" ${next ? '' : 'disabled'}>Next key moment${ICON.right}</button></div>
    <div class="keys">${ks.length ? `${ks.length} key moment${ks.length > 1 ? 's' : ''} of yours in this game` : noKeys()} · <kbd>N</kbd> next · <kbd>P</kbd> previous</div>`;
  strip(prev, next, idx, ks.length);
}
/* one short line under the move on a phone, where the explanation card is below the fold: what matters most about this move */
function headline(p) {
  const w = warnOf(p), mine = p.side === S.G.me, d = decidedOf(S.G, S.ply);
  const t = w ? [`Leaves ${mine ? 'your' : 'their'} ${w.piece} on ${w.sq} hanging`, 'warn'] : isFork(p) ? ['A fork: it wins material', 'fork']
    : theirError(p) ? [`Your opponent's ${theirError(p)}, not yours`, 'opp']
    : d && !(p.book) ? [mine ? (d.kind === 'lost' ? 'Already losing here' : 'Already winning here') : (d.kind === 'lost' ? 'They were already losing' : 'They were already winning'), 'dim'] : null;
  return t ? `<small class="ks-h ${t[1]}">${esc(t[0])}</small>` : '';
}
/* O-O and O-O-O are drawn as the king moving two squares */
const castling = san => (/^O-O/.test(san) ? ` ${san === 'O-O' ? 'O-O is castling kingside' : 'O-O-O is castling queenside'}: the king moves two squares and the rook jumps over it, so the arrow runs from the king.` : '');
/* a small previous / next strip under the board, so on a phone you never scroll to move between key moments */
function strip(prev, next, idx, total) {
  const g = S.G, p = S.ply > 0 ? g.plies[S.ply - 1] : null;
  $('kstrip').innerHTML = `<button type="button" class="btn icon" data-k="prev" aria-label="Previous key moment" ${prev ? '' : 'disabled'}>${ICON.left}</button>
    <div class="ks-t">${idx >= 0 ? `<b>Key moment ${idx + 1} of ${total}</b>` : `<b>${total ? total + ' key moment' + (total > 1 ? 's' : '') + ' of yours' : noKeys()}</b>`}<span>${p ? esc(label(p, S.ply)) + ' ' + esc(gradeOf(p).b || '') : 'Start'}</span>${p ? headline(p) : ''}</div>
    <button type="button" class="btn icon" data-k="next" aria-label="Next key moment" ${next ? '' : 'disabled'}>${ICON.right}</button>`;
}

/* ---------- find the better move ---------- */
function puzzleCard(box) {
  const g = S.G, p = g.plies[S.ply - 1], fen = fenAt(g, S.ply - 1), puz = S.puz, done = puz.status === 'ok' || puz.status === 'shown'; let msg = '';
  if (puz.status === 'ok') { const top = puz.uci === p.best_uci;
    msg = `<div class="pzmsg ok" role="status"><b>${top ? `${ICON.check}That's the engine's top move: ${esc(p.best)}.` : `${ICON.check}Good: ${esc(U.uciSan(fen, puz.uci))} is within 5 win-chance points of the engine's top move, ${esc(p.best)}.`}</b> ${p.coach && p.coach.notes && p.coach.notes[0] ? 'About the move you played: ' + esc(stripAnswer(p.coach.notes[0])) : ''}</div>`; }
  else if (puz.status === 'no') msg = `<div class="pzmsg no" role="status">Not one of the good moves${puz.tries >= 2 ? '. Stuck? Try the hint.' : '. Try another move.'} Only the engine's top three moves were checked.</div>`;
  else if (puz.status === 'shown') msg = `<div class="pzmsg" role="status">The engine's top move was <b>${esc(p.best)}</b> (${esc(p.pv.join(' '))}).${U.accepted(p).length > 1 ? ` Also fine: ${U.accepted(p).filter(u => u !== p.best_uci).map(u => esc(U.uciSan(fen, u))).join(', ')}.` : ''}</div>`;
  box.style.setProperty('--gc', 'var(--accent)');
  box.innerHTML = `<div class="coach-h"><span class="eyebrow">Find the better move</span></div><div class="coach-body">
    <div class="mv-row"><span class="mv-san">${Math.ceil(S.ply / 2)}${p.side === 'white' ? '.' : '…'} ?</span></div><small class="sub">${p.side === 'white' ? 'White' : 'Black'} to move</small>
    <p class="txt">The board is set to the position before your move. Drag a piece, or click it and then a highlighted square. Any move within 5 win-chance points of the best counts.</p>${msg}
    <div class="row">${done ? `<button type="button" class="btn pri" id="pz-exit">See what you played</button>` : `<button type="button" class="btn" id="pz-hint">Hint</button><button type="button" class="btn" id="pz-show">Show answer</button><button type="button" class="btn ghost" id="pz-exit">Cancel</button>`}</div></div>`;
  $('kstrip').innerHTML = `<div class="ks-t"><b>Your turn</b><span>Find a better move for ${p.side === 'white' ? 'White' : 'Black'}</span></div>`;
}
export function startPuzzle() { S.prevY = scrollY; S.puz = { status: null, tries: 0, hint: null, view: null }; render(); showBoard(); }   // starting is not trying: the answer stays hidden
export function exitPuzzle() {
  const z = S.puz;   // a real attempt (any move, or the answer asked for) unlocks the explanation; cancelling without a move does not
  if (z && (z.tries > 0 || z.status === 'ok' || z.status === 'shown')) S.revealed.add(lockKey());
  S.puz = null; render(); if (mobile() && S.prevY != null) scrollTo({ top: S.prevY, behavior: reduced() ? 'auto' : 'smooth' }); S.prevY = null; }
export function reviewMove(f, t, drag, promo) {
  const puz = S.puz; if (!puz || !S.ChessJS || puz.busy) return; const p = S.G.plies[S.ply - 1], c = new S.ChessJS(fenAt(S.G, S.ply - 1));
  try { U.tryMove(c, f, t, promo); } catch (e) { return; }
  const uci = U.moveUci(f, t, promo); puz.view = { fen: c.fen(), last: [f, t], check: c.inCheck() }; puz.hint = null;
  if (U.accepted(p).includes(uci)) { puz.status = 'ok'; puz.uci = uci; S.revealed.add(lockKey()); render(); }
  else { puz.status = 'no'; puz.tries++; puz.busy = true; render(); setTimeout(() => { if (S.puz && S.puz.busy) { S.puz.view = null; S.puz.busy = false; drawBoard(); } }, 650); }
}

/* ---------- right-hand panel: moves, key moments, report ---------- */
export function setTab(t, focus) {
  S.tab = t;
  document.querySelectorAll('[data-tab]').forEach(b => { const on = b.dataset.tab === t; b.setAttribute('aria-selected', on); b.tabIndex = on ? 0 : -1; if (on && focus) b.focus(); });
  document.querySelectorAll('.pane').forEach(p => (p.hidden = p.id !== 'pane-' + t));
  if (t === 'report') timeChart();
  if (t === 'moves') markCurrent();       // it may have changed while the tab was hidden
}
function chips() {
  const cnt = k => S.G.plies.filter(p => p.side === S.G.me && (k === 'fork' ? isFork(p) : p.cls === k)).length;
  $('chips').innerHTML = [['blunder', 'Blunders'], ['mistake', 'Mistakes'], ['inaccuracy', 'Could be better'], ['brilliant', 'Brilliant'], ['great', 'Great'], ['fork', 'Forks']].map(([k, l]) =>
    `<button type="button" class="chip" data-chip="${k}" aria-pressed="${S.filt.has(k)}"><s style="background:${CLS[k].c}"></s><b aria-hidden="true">${esc(CLS[k].b)}</b>${l}<em>${cnt(k)}</em></button>`).join('');
}
function keyList() {
  const L = keys().sort((a, b) => b.p.loss - a.p.loss).slice(0, 12), hide = o => locked(o.i) || (S.mode === 'learn' && o.p.side === S.G.me && BAD.includes(o.p.cls) && !S.revealed.has(lockKey(o.i)));
  $('moments').innerHTML = L.length ? L.map(o => { const gr = gradeOf(o.p);
    return `<button type="button" class="mom" data-ply="${o.i}" ${o.i === S.ply ? 'aria-current="true"' : ''}><span class="mn">${esc(label(o.p, o.i))}</span><span class="why"><b style="color:${isFork(o.p) ? CLS.fork.c : gr.c}">${esc(isFork(o.p) ? 'Fork' : gr.n)}</b>${o.p.cls === 'great' || isFork(o.p) || hide(o) ? '' : ' · better ' + esc(o.p.best)}</span><span class="ls" style="color:${isFork(o.p) ? CLS.fork.c : CLS[o.p.cls].c}">${o.p.cls === 'great' || isFork(o.p) ? '!' : '−' + o.p.loss.toFixed(0)}</span></button>`; }).join('')
    : '<div class="none">No moves of these grades. Pick other grades above.</div>';
}
function moveList() {
  const g = S.G; let h = '';
  for (let i = 0; i < g.plies.length; i += 2) {
    h += `<span class="nn">${i / 2 + 1}.</span>`;
    for (let k = i; k < i + 2; k++) { const p = g.plies[k]; h += p ? `<button type="button" class="mv" data-ply="${k + 1}" id="mv${k + 1}"><s style="background:${gradeOf(p).c}"></s>${esc(p.san)}${p.cls && BAD.includes(p.cls) ? `<small aria-hidden="true">${esc(CLS[p.cls].b)}</small>` : ''}</button>` : '<span></span>'; }
  }
  $('moves').innerHTML = h;
}
function markCurrent() {
  document.querySelectorAll('.mv.cur').forEach(e => e.classList.remove('cur'));
  const el = document.getElementById('mv' + S.ply); if (!el) return; el.classList.add('cur');
  const sc = el.closest('.pane');      // the panel scrolls on wide screens; on phones the page does, and the list is not moved
  if (!sc || sc.scrollHeight <= sc.clientHeight) return;
  const er = el.getBoundingClientRect(), sr = sc.getBoundingClientRect();
  if (er.top < sr.top + 4 || er.bottom > sr.bottom - 4) sc.scrollTop += (er.top - sr.top) - (sc.clientHeight - er.height) / 2;
}
function story() {
  const g = S.G, me = g.me, sg = me === 'white' ? 1 : -1, res = U.outcome(g), li = [], ap = g.acc_phase || {}, phs = PHASES.filter(k => ap[k]);
  if (g.plies.length >= 20) { const e = g.plies[19].eval * sg; li.push(`<li><b>Out of the opening</b> (after move 10) you were ${EVW(e)} (${evalText(e)}).</li>`); }
  let peak = null; g.plies.forEach((p, i) => { const e = p.eval * sg; if (!peak || e > peak.e) peak = { e, i: i + 1 }; });
  if (peak && peak.e >= 200) li.push(`<li><b>Your best moment</b> was move ${Math.ceil(peak.i / 2)} (${evalText(peak.e)})${res === 'L' ? ', but the game was still lost' : ''}.</li>`);
  const mine = g.plies.map((p, i) => ({ p, i: i + 1 })).filter(o => o.p.side === me && o.p.loss >= 10).sort((a, b) => b.p.loss - a.p.loss)[0];
  if (mine) { const note = mine.p.coach && mine.p.coach.notes && mine.p.coach.notes[0];
    li.push(`<li><b>Biggest turning point:</b> <button type="button" class="lnk" data-ply="${mine.i}">${esc(label(mine.p, mine.i))}</button>, a ${gradeOf(mine.p).n.toLowerCase()} (−${mine.p.loss.toFixed(0)}).${note && S.mode !== 'learn' ? ' ' + esc(note) : ''}</li>`); }
  const ms = g.plies.filter(p => p.side === me && (p.cls === 'mistake' || p.cls === 'blunder'));
  if (ms.length >= 2) { const c = {}; ms.forEach(p => { c[p.ph || 'middlegame'] = (c[p.ph || 'middlegame'] || 0) + 1; }); const [ph, n] = Object.entries(c).sort((a, b) => b[1] - a[1])[0]; li.push(`<li>${n} of your ${ms.length} mistakes and blunders came in the <b>${ph}</b>.</li>`); }
  const b = base(g);
  if (b && g.plies.length >= 40 && g.plies[39].clk != null) { const mi = me === 'white' ? 38 : 39, ti = me === 'white' ? 39 : 38;
    li.push(`<li><b>Clock after move 20:</b> you had ${pct(g.plies[mi].clk, b)}% of your time left, your opponent ${pct(g.plies[ti].clk, b)}%.</li>`); }
  const quick = g.plies.filter(p => p.side === me && (p.cls === 'mistake' || p.cls === 'blunder') && p.spent != null && p.spent < 5).length;
  if (quick && ms.length) li.push(`<li>${quick} of your ${ms.length} mistakes and blunders were played in under 5 seconds.</li>`);
  return li.length ? `<ul class="story">${li.join('')}</ul>` : '';
}
export function report() {
  const g = S.G, me = g.me, v = g.verdict || {}, ct = (g.counts || {})[me] || {}, mine = g.plies.filter(p => p.side === me), ot = me === 'white' ? 'black' : 'white', oi = g.opening_info || {};
  const tiles = [['brilliant', ct.brilliant], ['great', ct.great], ['mistake', ct.mistake], ['blunder', ct.blunder], ['miss', mine.filter(p => p.miss).length]].filter(t => !['brilliant', 'great'].includes(t[0]) || t[1]);
  const tile = ([k, n]) => { const c = k === 'miss' ? { c: 'var(--mistake)', b: '×', n: 'Misses' } : CLS[k]; const nm = k === 'miss' ? 'Misses' : k === 'great' ? 'Great moves' : k === 'brilliant' ? 'Brilliant moves' : cap(k) + 's';
    return `<${n ? 'button type="button" data-tile="' + k + '"' : 'div'} class="tile" style="--gc:${c.c}" title="${k === 'miss' ? 'Mistakes or blunders right after your opponent slipped' : 'Click to step through them'}"><i aria-hidden="true">${esc(c.b)}</i><b>${n || 0}</b><span>${nm}</span></${n ? 'button' : 'div'}>`; };
  const ap = g.acc_phase || {}, phs = PHASES.filter(k => ap[k]);
  const sec = (h, b, cls) => (b ? `<section class="rsec ${cls || ''}"><h3>${h}</h3>${b}</section>` : '');
  const comment = S.mode === 'learn' ? stripAnswer(v.comment) : v.comment;
  $('pane-report').innerHTML =
    sec('Coach summary', comment ? `<p class="txt">${esc(comment)}</p>${v.focus ? `<button type="button" class="btn sm" data-ply="${v.focus}">${ICON.star}Show the turning point · ${esc(label(g.plies[v.focus - 1], v.focus))}</button>` : ''}` : '') +
    sec('Accuracy', accBars(g)) +
    sec('Move quality', `<div class="tiles">${tiles.map(tile).join('')}</div>${qualityBars(g)}`) +
    sec('Accuracy by phase', phs.length ? `<table class="tbl"><thead><tr><th></th><th>You</th><th>Opponent</th></tr></thead><tbody>${phs.map(k => `<tr><td>${cap(k)}</td><td>${ap[k][me]}%</td><td>${ap[k][ot]}%</td></tr>`).join('')}</tbody></table>` : '') +
    sec('Opening', `<p class="txt"><b>${esc(oi.name || g.opening || 'Unknown opening')}</b>${oi.exit ? `<br>${oi.by === 'me' ? 'You' : 'Your opponent'} left theory on move ${Math.ceil(oi.exit / 2)}.` : ''}</p>`) +
    sec('How this game went', story()) +
    `<section class="rsec" id="timebox"><h3>Time per move</h3><svg id="tchart" viewBox="0 0 560 170" role="img" aria-label="Seconds spent on each move"></svg><div class="tleg" id="tleg"></div><details class="disc"><summary>Show as a table${ICON.down}</summary><div id="ttable" class="scroll"></div></details></section>`;
  if (S.tab === 'report') timeChart();
}

/* ---------- navigation ---------- */
export function render() { drawBoard(); players(); coach(); markCurrent(); cursor(); keyList(); }
export function go(p, opt) { if (!S.G) return; S.puz = null; S.ply = Math.max(0, Math.min(S.G.plies.length, p)); render(); if (opt && opt.show) showBoard(); S.fn.syncUrl && S.fn.syncUrl(); }
export function jump(dir) { const ks = keys(), t = dir > 0 ? ks.find(k => k.i > S.ply) : [...ks].reverse().find(k => k.i < S.ply); if (t) go(t.i, { show: true }); }
/* on a phone the page scrolls: bring the board back into view after an action elsewhere */
export function showBoard() {
  if (!mobile()) return; const b = $('board').getBoundingClientRect(), top = 56, bot = innerHeight - 70;
  if (b.top < top || b.bottom > bot) scrollTo({ top: Math.max(0, scrollY + b.top - top - 40), behavior: reduced() ? 'auto' : 'smooth' });
}
export function tileJump(k) {
  S.filt.clear(); if (k === 'miss') { S.filt.add('mistake'); S.filt.add('blunder'); } else S.filt.add(k);
  chips(); timeline(); const t = S.G.plies.map((p, i) => ({ p, i: i + 1 })).find(o => o.p.side === S.G.me && (k === 'miss' ? o.p.miss : k === 'fork' ? isFork(o.p) : o.p.cls === k));
  if (t) go(t.i, { show: true }); else render();
}
export function toggleFilter(k) { S.filt.has(k) ? S.filt.delete(k) : S.filt.add(k); chips(); timeline(); render(); }
export function setMode(m) { S.mode = m; ui.set({ mode: m }); if (S.G) { S.puz = null; render(); drawBoard({ anim: false, sound: false }); report(); } document.querySelectorAll('[data-mode]').forEach(b => b.setAttribute('aria-pressed', b.dataset.mode === m)); }
export function reveal() { S.revealed.add(lockKey()); render(); }

/* ---------- loading a game ---------- */
const appEl = () => $('review');
export function showEmpty() {
  S.gid = null; S.G = null; S.puz = null; S.ply = 0; const app = appEl(); app.classList.remove('loading', 'failed'); app.classList.add('empty'); renderGames();
  ['hero', 'players-top', 'players-bot', 'kstrip', 'moment', 'moves', 'chips', 'moments', 'pane-report'].forEach(id => { const e = $(id); if (e) e.innerHTML = ''; });   // nothing from the last game stays in the page
  $('empty').hidden = false; $('empty').innerHTML = `<div class="state"><h2>${S.IDX.games.length ? 'No games for this filter' : 'No games reviewed yet'}</h2><p>${S.IDX.games.length ? `No ${esc(S.tcf)} games are reviewed yet. Pick another time control.` : S.IDX.pending ? `${S.IDX.pending} game${S.IDX.pending > 1 ? 's are' : ' is'} waiting for analysis. They appear here after the next refresh.` : 'New games are reviewed automatically every few minutes.'}</p>${S.IDX.games.length ? '<button type="button" class="btn pri" data-tc="all">Show all games</button>' : ''}</div>`;
}
export async function selectGame(id, at) {
  S.gid = id; const app = appEl(); app.classList.add('loading'); app.classList.remove('empty', 'failed'); $('empty').hidden = true; renderGames();
  let g = S.cache.get(id);
  if (!g) { try { g = await fetch('g/' + encodeURIComponent(id) + '.json', { cache: 'no-cache' }).then(r => { if (!r.ok) throw 0; return r.json(); }); S.cache.set(id, g); }
    catch (e) { app.classList.remove('loading'); app.classList.add('failed'); $('moment').innerHTML = `<div class="coach-body"><div class="state"><h2>Could not load this game</h2><p>The review file did not load. Check your connection and try again.</p><button type="button" class="btn pri" data-retry="${esc(id)}">${ICON.retry}Try again</button></div></div>`; return; } }
  if (S.gid !== id) return;
  S.G = g; S.puz = null; S.flip = g.me === 'black'; const ks = keys(); S.ply = at != null ? at : (ks.length ? ks[0].i : 0);
  hero(); chips(); timeline(); moveList(); report(); render();
  app.classList.remove('loading'); S.fn.closeGames && S.fn.closeGames(); S.fn.syncUrl && S.fn.syncUrl();
}
