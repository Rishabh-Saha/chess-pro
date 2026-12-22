/* The opening notebook: what your own games say about the openings you play and meet (data from notebook.py). */
import { S } from './state.js';
import * as U from './util.js';
import { miniBoard } from './charts.js';
const { esc, ICON, pct, fmtLine, timeLabel, outcome, opp, accOf } = U;

const STATUS = { work: ['Needs work', 'work'], ok: ['Fine', 'ok'], strong: ['Works for you', 'strong'], few: ['Few games', 'few'] };
const mv = (ply, san) => `${Math.ceil(ply / 2)}${ply % 2 ? '.' : '…'}${san}`;
const plural = (n, w, many) => `${n} ${n === 1 ? w : (many || w + 's')}`;
const wld = o => `<div class="wld" role="img" aria-label="${o.W} wins, ${o.D} draws, ${o.L} losses">${o.W ? `<i style="flex:${o.W};background:var(--win)"></i>` : ''}${o.D ? `<i style="flex:${o.D};background:var(--draw)"></i>` : ''}${o.L ? `<i style="flex:${o.L};background:var(--loss)"></i>` : ''}</div>`;

/* the notebook for the chosen time control, or null */
export const current = () => (S.NB && S.NB.sets && S.NB.sets[S.tcf]) || null;
export const fixesOf = colour => { const st = current(); return st ? st.spots.filter(s => s.kind === 'fix' && s.colour === colour) : []; };
export const drillCount = () => { const st = current(); return st ? st.drills.filter(d => U.summary(d.g)).length : 0; };

const tried = s => {
  const rows = s.moves.slice(0, 4), best = s.best;
  if (best && best.uci && !rows.some(m => m.uci === best.uci)) rows.push({ san: best.san, uci: best.uci, n: 0, best: true });
  return `<table class="nbt"><thead><tr><th scope="col">Move</th><th scope="col">Games</th><th scope="col">Pts lost</th><th scope="col" title="Won–drawn–lost">W–D–L</th></tr></thead><tbody>${rows.map(m => `
    <tr class="${m.best ? 'best' : ''}${m.uci === s.main && s.kind === 'fix' ? ' main' : ''}"><th scope="row"><span class="san">${esc(mv(s.ply, m.san))}</span>${m.best ? '<em>engine’s choice</em>' : ''}</th>
      <td>${m.n || '–'}</td><td>${m.n ? m.avg_loss.toFixed(1) : '–'}</td><td>${m.n ? `${m.W}–${m.D}–${m.L}` : 'not played'}</td></tr>`).join('')}</tbody></table>`;
};

function spotCard(s, colour, opt) {
  const m = s.moves.find(x => x.uci === s.main), fix = s.kind === 'fix', ex = s.ex;
  const where = s.line.length ? `After <span class="san">${esc(fmtLine(s.line))}</span>` : 'From the start';
  const head = fix ? `${where} you played <span class="san">${esc(mv(s.ply, m.san))}</span> in ${m.n} of your ${s.n} games.` : `${where} you play <span class="san">${esc(mv(s.ply, m.san))}</span> (${m.n} of ${s.n} games).`;
  const note = fix
    ? `By the engine it cost about ${m.avg_loss.toFixed(1)} win-chance points each time${s.best.san ? `; its choice is <b>${esc(mv(s.ply, s.best.san))}</b>${s.best.book ? ' (a book move)' : ''}` : ''}.`
    : 'By the engine this move is as good as its choice.';
  return `<article class="dev nbspot${fix ? ' costly' : ' kept'}">${miniBoard(s.fen, null, colour)}<div class="dev-b">
    <div class="eyebrow">${fix ? (opt && opt.rank ? `Fix ${opt.rank}` : 'Recurring and costly') : 'A sound choice'}</div>
    <p>${head}</p><p class="note">${note}</p>${tried(s)}
    <div class="row"><button type="button" class="btn sm" data-go="${esc(ex.id)},${ex.ply}">Review position</button>${fix ? '<button type="button" class="btn sm pri" data-practise="opening">Practise</button>' : ''}</div></div></article>`;
}

function gameBtn(id) {
  const s = U.summary(id); if (!s) return '';
  const o = opp(s), res = outcome(s), oi = s.opening_info || {};
  return `<button type="button" class="og" data-go="${esc(s.id)},${oi.exit || 0}"><span class="res ${res}">${res}</span><span>vs ${esc(o.n)} <i>${esc(timeLabel(s))}</i></span><b>${accOf(s, s.me)}%</b></button>`;
}

function lineRow(l, spotsById, colour) {
  const [label, cls] = STATUS[l.status], sc = l.score == null ? '–' : Math.round(l.score * 100) + '%', ids = l.games.filter(id => U.summary(id));
  const learn = l.learn.filter(x => x.k !== 'fix' && x.k !== 'keep').map(x => `<li class="k-${x.k}">${esc(x.t)}</li>`).join('');   // the positions themselves are shown as cards below
  const sp = l.spots.map(id => spotsById[id]).filter(Boolean);
  return `<li><details class="nbrow s-${cls}${l.n < 3 ? ' small' : ''}"><summary>
      <span class="on"><b>${esc(l.family)}</b><small>${l.typical.length ? esc(fmtLine(l.typical)) : ''}</small></span>
      <span class="nbtag t-${cls}">${label}</span><span class="c bar" data-l="Results">${wld(l)}<small>${l.W}–${l.D}–${l.L}</small></span><span class="c" data-l="Score">${sc}</span>${ICON.down}</summary>
    <div class="nb-b">
      ${learn ? `<ul class="nb-learn">${learn}</ul>` : '<p class="note">Too few games to say anything about this line yet.</p>'}
      ${l.var.length > 1 ? `<details class="disc inl"><summary class="btn sm">Variations you met (${l.var.length})${ICON.down}</summary><ul class="nb-var">${l.var.map(([n, g, w, d, lo]) => `<li><span>${esc(n)}</span><b>${w}–${d}–${lo}</b><small>${plural(g, 'game')}</small></li>`).join('')}</ul></details>` : ''}
      ${sp.length ? `<div class="devs">${sp.map(s => spotCard(s, colour)).join('')}</div>` : ''}
      <div class="og-list">${ids.slice(0, 8).map(gameBtn).join('')}${ids.length > 8 ? `<p class="note">Showing the latest 8 of ${ids.length}.</p>` : ''}</div>
    </div></details></li>`;
}

export function notebook(colour) {
  const white = colour === 'white', cn = white ? 'White' : 'Black';
  if (!S.NB) return `<section class="card pad"><h2>Opening notebook</h2><p class="none">The notebook is built after each refresh from your saved reviews. It is not available yet.</p></section>`;
  const st = current();
  if (!st) return `<section class="card pad"><h2>Opening notebook</h2><p class="none">There are no games for this time control.</p></section>`;
  const spotsById = Object.fromEntries(st.spots.map(s => [s.id, s]));
  const lines = st.lines.filter(l => l.colour === colour), fixes = fixesOf(colour).sort((a, b) => b.cost - a.cost), games = lines.reduce((a, l) => a + l.n, 0), dc = drillCount();
  const work = lines.filter(l => l.status === 'work').length;
  const top = fixes.slice(0, 3);
  return `<section class="card pad nb-top"><div class="eyebrow">As ${cn}</div><h2>Your biggest opening fixes</h2>
    <p class="lead">Positions in your first 12 moves that you reached more than once, where the move you keep choosing loses about an inaccuracy or more by the engine's count. Fixing these is worth more than learning new theory.</p>
    ${top.length ? `<div class="devs">${top.map((s, i) => spotCard(s, colour, { rank: i + 1 })).join('')}</div>` : '<p class="none">No opening position has repeated often enough with a costly move to show here. That is good news, or a sign that the games vary too much.</p>'}
    ${dc ? `<div class="row"><button type="button" class="btn pri" data-practise="opening">${ICON.practice}Practise your opening fixes (${dc})</button></div>` : ''}</section>
    <section class="card pad"><h2>Openings you meet as ${cn}</h2>
    <p class="lead">${plural(games, 'game')}, ${plural(lines.length, 'opening')}${work ? `, ${work} to work on` : ''}. Open one for what your games say about it. Every number is a count over your own games, so lines with few games are only a hint.</p>
    ${lines.length ? `<ul class="olist nblist">${lines.map(l => lineRow(l, spotsById, colour)).join('')}</ul>` : '<p class="none">No games as ' + cn + ' for this time control.</p>'}
    <p class="note">“Points lost” are win-chance points by the engine, with a draw counted as half a win in the score. Positions are matched however they were reached, so a different move order counts as the same position. These are patterns in a small sample, not proven causes.</p></section>`;
}
