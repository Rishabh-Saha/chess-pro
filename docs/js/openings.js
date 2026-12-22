/* Openings: how you do with White and with Black, and where you leave theory. */
import { S } from './state.js';
import * as U from './util.js';
import { miniBoard } from './charts.js';
import { notebook, fixesOf } from './notebook.js';
const { $, esc, ICON, outcome, opp, accOf, evalText, pct, fmtLine, plyLabel, timeLabel } = U;

let OC = 'white';                 // colour being looked at
let OT = 'overview';              // 'overview' (the tables) or 'notebook' (what your games say)
let OS = { key: 'n', dir: -1 };   // sort order
export const setColour = c => { OC = c; };
export const setOTab = t => { OT = t; };
export const setSort = k => { OS = OS.key === k ? { key: k, dir: -OS.dir } : { key: k, dir: -1 }; };

function group(arr, key) {
  const m = {}; arr.forEach(s => { const k = key(s); if (!k) return; const o = m[k] || (m[k] = { k, n: 0, W: 0, L: 0, D: 0, acc: 0, na: 0, ev: 0, ne: 0, games: [] });
    o.n++; o[outcome(s)]++; const a = s.accuracy && s.accuracy[s.me]; if (a != null) { o.acc += a; o.na++; } if (s.ev10 != null) { o.ev += s.ev10 * (s.me === 'white' ? 1 : -1); o.ne++; } o.games.push(s); });
  return Object.values(m).map(o => Object.assign(o, { score: (o.W + o.D / 2) / o.n, accA: o.na ? o.acc / o.na : null, evA: o.ne ? o.ev / o.ne : null }));
}
const sorted = a => a.slice().sort((x, y) => { const f = o => (OS.key === 'n' ? o.n : OS.key === 'score' ? o.score : OS.key === 'acc' ? (o.accA == null ? -1 : o.accA) : (o.evA == null ? -9999 : o.evA)); return (f(x) - f(y)) * OS.dir || y.n - x.n; });
const wld = o => `<div class="wld" role="img" aria-label="${o.W} wins, ${o.D} draws, ${o.L} losses">${o.W ? `<i style="flex:${o.W};background:var(--win)"></i>` : ''}${o.D ? `<i style="flex:${o.D};background:var(--draw)"></i>` : ''}${o.L ? `<i style="flex:${o.L};background:var(--loss)"></i>` : ''}</div>`;
const gameBtn = s => { const o = opp(s), res = outcome(s), oi = s.opening_info || {};
  return `<button type="button" class="og" data-go="${esc(s.id)},${oi.exit || 0}"><span class="res ${res}">${res}</span><span>vs ${esc(o.n)} <i>${esc(timeLabel(s))}</i></span><b>${accOf(s, s.me)}%</b></button>`; };
const orow = (o, name, sub) => `<li><details class="orow${o.n < 3 ? ' small' : ''}"><summary><span class="on"><b>${name}</b>${sub ? `<small>${sub}</small>` : ''}${o.n < 3 ? '<em class="tag">few games</em>' : ''}</span>
  <span class="c" data-l="Games">${o.n}</span><span class="c" data-l="Score">${pct(o.W + o.D / 2, o.n)}%</span><span class="c bar">${wld(o)}<small>${o.W}-${o.D}-${o.L}</small></span>
  <span class="c" data-l="Accuracy">${o.accA == null ? '–' : o.accA.toFixed(1) + '%'}</span><span class="c" data-l="Move 10">${o.evA == null ? '–' : evalText(Math.round(o.evA))}</span>${ICON.down}</summary>
  <div class="og-list">${o.games.slice(0, 8).map(gameBtn).join('')}${o.games.length > 8 ? `<p class="note">Showing the latest 8 of ${o.n}.</p>` : ''}</div></details></li>`;
const sortHead = () => { const b = (k, l) => `<button type="button" data-osort="${k}" aria-pressed="${OS.key === k}" aria-label="Sort by ${l}">${l}${OS.key === k ? `<i aria-hidden="true">${OS.dir < 0 ? '↓' : '↑'}</i>` : ''}</button>`;
  return `<div class="ohead" role="group" aria-label="Sort openings"><span>Opening</span>${b('n', 'Games')}${b('score', 'Score')}<span>Results</span>${b('acc', 'Accuracy')}${b('ev', 'Move 10')}</div>`; };

export function openings() {
  const games = S.list.filter(s => s.me === OC), all = S.list, white = OC === 'white';
  const nbFix = S.NB ? fixesOf(OC).length : 0;
  const tabs = `<div class="seg lg" role="tablist" aria-label="Openings view"><button type="button" role="tab" data-otab="overview" aria-selected="${OT === 'overview'}">Overview</button><button type="button" role="tab" data-otab="notebook" aria-selected="${OT === 'notebook'}">Notebook${nbFix ? `<em class="bdg" title="Repeated opening mistakes">${nbFix}</em>` : ''}</button></div>`;
  if (OT === 'notebook') {
    $('openings').innerHTML = `<header class="phead"><h1>Openings</h1><p class="lead">What your own games say about the openings you play and the ones you meet, and the positions where you keep making the same costly move.</p></header>${tabs}
      <div class="seg lg" role="tablist" aria-label="Colour"><button type="button" role="tab" data-ocol="white" aria-selected="${white}">As White</button><button type="button" role="tab" data-ocol="black" aria-selected="${!white}">As Black</button></div>${notebook(OC)}`;
    return;
  }
  const fam = group(games, s => (s.opening_info && s.opening_info.family) || s.opening || 'Unknown');
  const first = white ? group(games, s => s.start && s.start[0] && '1.' + s.start[0]) : group(games, s => s.start && s.start.length > 1 && `1.${s.start[0]} ${s.start[1]}`);
  const top = fam.slice().sort((a, b) => b.n - a.n)[0];
  const exits = all.filter(s => s.opening_info && s.opening_info.exit), mine = exits.filter(s => s.opening_info.by === 'me'), avgExit = exits.length ? (exits.reduce((a, s) => a + s.opening_info.exit, 0) / exits.length / 2).toFixed(1) : '–';
  const devs = {}; games.forEach(s => { const oi = s.opening_info; if (!oi || oi.by !== 'me' || !oi.exit) return; const k = oi.fen + '|' + oi.san; const o = devs[k] || (devs[k] = { oi, n: 0, loss: 0, ex: [] }); o.n++; o.loss += oi.loss || 0; o.ex.push(s); });
  const devList = Object.values(devs).sort((a, b) => (b.loss) - (a.loss) || b.n - a.n).slice(0, 8);
  const dev = o => { const oi = o.oi, s = o.ex[0], avg = o.loss / o.n, costly = avg >= 5, alts = (oi.alts || []).map(a => `<b>${esc(a[0])}</b>${a[0] === oi.best ? ' (the engine’s choice)' : ''}`).join(', ');
    return `<article class="dev${costly ? ' costly' : ''}">${miniBoard(oi.fen, null, OC)}<div class="dev-b"><div class="eyebrow">${costly && o.n > 1 ? 'Recurring and costly' : costly ? 'Costly' : 'Left theory'}</div>
      <p>After <span class="san">${esc(fmtLine(oi.line || [])) || 'the start'}</span> you played <span class="san">${esc(plyLabel(oi.exit, oi.san))}</span>${o.n > 1 ? ` in ${o.n} games` : ''}.</p>
      <p class="note">${esc(oi.name)}. ${alts ? `Book moves here: ${alts}.` : ''} ${oi.best === oi.san ? 'Your move was also the engine’s top choice.' : (oi.best_book ? '' : `The engine preferred ${esc(oi.best)}.`)} ${avg < 2 ? 'By the engine it cost you almost nothing.' : `It cost ${avg.toFixed(1)} win-chance points${o.n > 1 ? ' on average' : ''}.`}</p>
      <button type="button" class="btn sm" data-go="${esc(s.id)},${oi.exit}">Review position</button></div></article>`; };
  $('openings').innerHTML = `<header class="phead"><h1>Openings</h1><p class="lead">From ${all.length} games. On average your games leave opening theory around move ${avgExit}; you were the one to leave it first in ${mine.length} of ${exits.length}. Book moves come from the Lichess openings list, so “theory” means named opening lines, not a full database.</p></header>${tabs}
    <div class="seg lg" role="tablist" aria-label="Colour"><button type="button" role="tab" data-ocol="white" aria-selected="${white}">As White</button><button type="button" role="tab" data-ocol="black" aria-selected="${!white}">As Black</button></div>
    ${top ? `<section class="card pad most"><div class="eyebrow">Most played as ${white ? 'White' : 'Black'}</div><h2>${esc(top.k)}</h2><div class="stats3"><div><b>${top.n}</b><span>Games</span></div><div><b>${pct(top.W + top.D / 2, top.n)}%</b><span>Score</span></div><div><b>${top.accA == null ? '–' : top.accA.toFixed(1) + '%'}</b><span>Accuracy</span></div></div></section>` : `<section class="card pad"><p class="none">No games as ${white ? 'White' : 'Black'} for this time control.</p></section>`}
    ${fam.length ? `<section class="card pad"><h2>Opening performance</h2>${sortHead()}<ul class="olist">${sorted(fam).slice(0, 14).map(o => orow(o, esc(o.k))).join('')}</ul><p class="note">Score counts a draw as half a win. Move 10 is the engine’s evaluation after move 10, from your side (+ is good for you). Tap a row to open its games.</p></section>
    <section class="card pad"><h2>${white ? 'Your first move' : 'Your reply'}</h2>${sortHead()}<ul class="olist">${sorted(first).slice(0, 10).map(o => orow(o, esc(o.k))).join('')}</ul></section>` : ''}
    <section class="card pad"><h2>Where you leave theory</h2>${devList.length ? `<div class="devs">${devList.map(dev).join('')}</div>` : '<p class="none">You stayed in book in every game, or left it only after your opponent did.</p>'}</section>`;
}
