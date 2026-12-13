/* Patterns: what to work on. A plan first, then progress, danger signals, recurring mistakes, and the detail behind them. */
import { S } from './state.js';
import * as U from './util.js';
import { spark } from './charts.js';
const { $, esc, ICON, CLS, PHASES, cap, pct, xfmt, summary, opp, plyLabel, outcome } = U;

let PW = 25;                       // how many recent games the progress section looks at
export const setWindow = n => { PW = n; };
const sigL = k => (S.SIG && S.SIG.labels[k]) || [k, '', ''];
const LES = () => S.LES || {};
const mb = (x, n) => `${x} ${x === 1 ? 'mistake or blunder' : 'mistakes and blunders'} in ${n} move${n === 1 ? '' : 's'}`;
const SUBS = { castling: 'Castling given up or delayed', development: 'Slow development', king_safety: 'King weakened', pawns: 'Pawn weaknesses', activity: 'Pieces made passive' };
const avg = a => (a.length ? a.reduce((x, y) => x + y, 0) / a.length : null);
const roll = (a, k) => a.map((_, i) => avg(a.slice(Math.max(0, i - k + 1), i + 1)));
const monthName = m => { const [y, mo] = m.split('-').map(Number); return new Date(Date.UTC(y, mo - 1, 1)).toLocaleString('en', { month: 'short', timeZone: 'UTC' }) + (y !== new Date().getUTCFullYear() ? ' ' + y : ''); };

function rowsOf(games) {
  const rows = []; games.forEach((s, k) => (s.mist || []).forEach(r => { if (r[2] === 'mistake' || r[2] === 'blunder') rows.push({ s, k, ply: r[0], san: r[1], cls: r[2], loss: r[3], tag: r[4] || 'other', miss: r[5], ph: r[6], sub: r[9] }); }));
  return rows;
}
const exBtn = (id, ply, text, cls, loss) => `<button type="button" class="ex" data-go="${esc(id)},${ply}"><span>${text}</span><em style="color:${CLS[cls].c}">−${loss.toFixed(0)}</em></button>`;
const practiceCount = f => { const ids = new Set(S.list.map(s => s.id)); return S.IDX.puzzles.filter(p => ids.has(p.g) && (f.startsWith('tag:') ? p.tag === f.slice(4) : ((S.SIG && S.SIG.tags[p.id]) || []).includes(f))).length; };

/* ---------- 1. the plan ---------- */
function priorities(rows, habits) {
  const out = [], sigs = S.SIG && S.SIG.status && S.SIG.status.state && S.SIG.status.state !== 'ok' ? [] : (S.SIG ? Object.entries(S.SIG.signals).filter(([, v]) => v.verdict === 'danger').sort((a, b) => b[1].ratio - a[1].ratio) : []);
  sigs.slice(0, 2).forEach(([k, v]) => { const ex = (v.ex || [])[0], s = ex && summary(ex[0]);
    out.push({ title: sigL(k)[0], stat: `${xfmt(v.ratio)} mistake rate`, why: `You make mistakes ${xfmt(v.ratio)} as often in these situations (${Math.round(v.rate * 100)}% of such moves, against about ${Math.round(v.without * 100)}% expected).`,
      habit: sigL(k)[2], ex: ex && s ? { id: ex[0], ply: ex[1], text: `vs ${esc(opp(s).n)} · ${esc(plyLabel(ex[1], ex[2]))}`, cls: ex[3], loss: ex[4] } : null, focus: practiceCount(k) ? k : null }); });
  habits.forEach(([t, o]) => { if (out.length >= 3) return; const L = LES()[t] || [t, ''], top = o.ex.slice().sort((a, b) => b.loss - a.loss)[0];
    out.push({ title: L[0], stat: `${o.n} mistakes`, why: `${o.n} of your mistakes (${pct(o.n, rows.length)}%) fit this pattern.`, habit: L[1],
      ex: top ? { id: top.s.id, ply: top.ply, text: `vs ${esc(opp(top.s).n)} · ${esc(plyLabel(top.ply, top.san))}`, cls: top.cls, loss: top.loss } : null, focus: practiceCount('tag:' + t) ? 'tag:' + t : null }); });
  return out.slice(0, 3);
}
function planSection(pr) {
  if (!pr.length) return `<section class="card pad plan"><h2>Your improvement plan</h2><p class="none">Not enough mistakes to find a pattern yet. Keep playing and reviewing.</p></section>`;
  const card = (p, i) => `<article class="prio${i === 0 ? ' first' : ''}"><div class="eyebrow">${i === 0 ? 'Your top priority' : 'Priority ' + (i + 1)}</div><h3>${esc(p.title)}</h3><p class="txt">${esc(p.why)}</p>
    <div class="habit"><b>Habit to build</b>${esc(p.habit)}</div>${p.ex ? `<button type="button" class="ex" data-go="${esc(p.ex.id)},${p.ex.ply}"><span>Example · ${p.ex.text}</span><em style="color:${CLS[p.ex.cls].c}">−${p.ex.loss.toFixed(0)}</em></button>` : ''}
    <div class="row">${p.focus ? `<button type="button" class="btn pri" data-practise="${esc(p.focus)}">${ICON.practice}Practise these positions</button>` : ''}</div></article>`;
  return `<section class="plan" aria-label="Your improvement plan"><h2 class="sr">Your improvement plan</h2><div class="prios">${pr.map(card).join('')}</div></section>`;
}

/* ---------- 2. progress ---------- */
function progress() {
  const games = S.list, ws = [10, 25, 50, 100].filter(n => games.length >= n); if (!ws.length) return `<section class="card pad"><h2>Your progress</h2><p class="none">Progress appears after 10 reviewed games.</p></section>`;
  if (!ws.includes(PW)) PW = ws[ws.length - 1] >= 25 ? 25 : ws[0];
  const cur = games.slice(0, PW), prev = games.slice(PW, PW * 2), has = prev.length >= Math.min(PW, 10) && games.length >= PW + Math.min(PW, 10);
  const acc = g => g.accuracy && g.accuracy[g.me], bl = g => (g.counts && g.counts[g.me] ? g.counts[g.me].blunder : null), mi = g => (g.counts && g.counts[g.me] ? g.counts[g.me].mistake : null);
  const vals = (a, f) => a.map(f).filter(x => x != null);
  const tile = (label, f, fmt, better) => { const c = avg(vals(cur, f)), p = has ? avg(vals(prev, f)) : null; const d = c != null && p != null ? c - p : null;
    const good = d == null ? null : (better === 'up' ? d > 0 : d < 0), flat = d != null && Math.abs(d) < (better === 'up' ? 0.5 : 0.05);
    const series = roll(cur.slice().reverse().map(f), Math.max(3, Math.round(PW / 8)));
    return `<div class="stat"><span class="sl">${label}</span><b>${c == null ? '–' : fmt(c)}</b><span class="sd ${flat || d == null ? '' : good ? 'good' : 'bad'}">${d == null ? `Latest ${PW} games` : flat ? 'No real change' : `${good ? '▲' : '▼'} ${fmt(Math.abs(d))} vs the ${prev.length} before`}</span>${spark(series, better === 'up' ? {} : { min: 0 })}</div>`; };
  const ph = k => avg(cur.map(g => g.acc_phase && g.acc_phase[k] && g.acc_phase[k][g.me]).filter(x => x != null));
  const byTc = ['rapid', 'blitz'].map(tc => { const gs = S.IDX.games.filter(s => s.time_class === tc), a = avg(vals(gs, acc)); const w = gs.filter(s => outcome(s) === 'W').length, d = gs.filter(s => outcome(s) === 'D').length;
    return gs.length ? `<tr><td>${cap(tc)}</td><td>${gs.length}</td><td>${pct(w + d / 2, gs.length)}%</td><td>${a == null ? '–' : a.toFixed(1) + '%'}</td></tr>` : ''; }).join('');
  return `<section class="card pad progress"><div class="sech"><h2>Your progress</h2><div class="seg sm" role="group" aria-label="Number of recent games">${[10, 25, 50, 100].map(n => `<button type="button" data-pw="${n}" aria-pressed="${PW === n}" ${games.length >= n ? '' : 'disabled'}>${n}</button>`).join('')}</div></div>
    <div class="stats">${tile('Accuracy', acc, v => v.toFixed(1) + '%', 'up')}${tile('Blunders per game', bl, v => v.toFixed(1), 'down')}${tile('Mistakes per game', mi, v => v.toFixed(1), 'down')}</div>
    <div class="tw"><div><h3>Accuracy by phase</h3><table class="tbl"><tbody>${PHASES.map(k => `<tr><td>${cap(k)}</td><td>${ph(k) == null ? '–' : ph(k).toFixed(1) + '%'}</td></tr>`).join('')}</tbody></table></div>
    <div><h3>By time control <span class="tag">all time controls</span></h3><table class="tbl"><thead><tr><th></th><th>Games</th><th>Score</th><th>Accuracy</th></tr></thead><tbody>${byTc}</tbody></table></div></div>
    <p class="note">Sparklines show a rolling average over your latest ${PW} games, oldest on the left. ${has ? '' : `Comparisons with the games before appear once you have ${PW + Math.min(PW, 10)} reviewed games.`}</p></section>`;
}

/* ---------- 3. danger signals ---------- */
function sigCard(k, v) {
  const L = sigL(k), ex = (v.ex || []).map(([g, ply, san, cls, loss]) => { const s = summary(g); return s ? exBtn(g, ply, `vs ${esc(opp(s).n)} · ${esc(plyLabel(ply, san))}`, cls, loss) : ''; }).join(''), f = practiceCount(k) ? k : null;
  const w = Math.round(v.rate * 100), e = Math.round(v.without * 100), mx = Math.max(w, e, 1);
  return `<article class="card pad sig"><div class="sig-h"><h3>${esc(L[0])}</h3><span class="x" aria-label="${xfmt(v.ratio)} mistake rate">${xfmt(v.ratio)}</span></div>
    <div class="cmp"><span>With this signal</span><div class="track"><i style="width:${w / mx * 100}%"></i></div><b>${w}%</b><span>Expected rate</span><div class="track"><i class="o" style="width:${e / mx * 100}%"></i></div><b>${e}%</b></div>
    <p class="note">Based on ${v.n} moves. Likely ${xfmt(v.lo)} to ${xfmt(v.hi)}.</p><div class="habit"><b>Habit to build</b>${esc(L[2])}</div>
    <div class="row">${f ? `<button type="button" class="btn pri sm" data-practise="${esc(f)}">Practise</button>` : ''}${ex ? `<details class="disc inl"><summary class="btn sm">View examples${ICON.down}</summary><div class="exs">${ex}</div></details>` : ''}</div></article>`;
}
const monthCells = k => Object.entries(S.SIG.months).map(([m, v]) => { const a = v.sig && v.sig[k]; return { m, t: a && a[0] >= 30 && a[2] > 0 ? xfmt(a[1] / a[2]) : '–', n: a ? a[0] : 0 }; });
function signals() {
  const note = `<p class="note allnote" id="allnote">These figures always use all of your reviewed rapid and blitz games, whichever time control is selected above.</p>`;
  if (!S.SIG) return '';
  const st = S.SIG.status;
  if (st && st.state && st.state !== 'ok') {
    const prog = st.state === 'insufficient' ? `<p class="note" id="sigprog">Games: ${st.games} of ${st.need_games} needed · Moves in undecided positions: ${st.moves} of ${st.need_moves} needed</p>` : '';
    return `<section class="card pad" aria-label="Your danger signals"><h2>Your danger signals</h2>${note}<p class="txt" id="sigmsg">${esc(st.message || 'Not available yet.')}</p>${prog}</section>`;
  }
  const all = Object.entries(S.SIG.signals), by = v => all.filter(([, x]) => x.verdict === v).sort((a, b) => Math.abs(Math.log(b[1].ratio)) - Math.abs(Math.log(a[1].ratio)));
  const danger = by('danger'), maybe = by('maybe'), steady = by('steady'), none = all.filter(([, x]) => x.verdict === 'none' || x.verdict === 'too_few');
  const row = ([k, v]) => `<tr><td>${esc(sigL(k)[0])}</td><td>${v.ratio != null ? xfmt(v.ratio) : '–'}</td><td>${v.lo != null && v.verdict !== 'too_few' ? xfmt(v.lo) + ' to ' + xfmt(v.hi) : '–'}</td><td>${v.n}</td></tr>`;
  const head = '<thead><tr><th></th><th>Effect</th><th>Likely range</th><th>Moves</th></tr></thead>';
  return `<section aria-label="Your danger signals"><div class="sech"><h2>Top danger signals</h2><span class="tag">all time controls</span></div>${note}
    ${danger.length ? `<div class="sgrid">${danger.slice(0, 3).map(([k, v]) => sigCard(k, v)).join('')}</div>` : `<p class="none">No clear signal yet: nothing raised your mistake chance by ${xfmt(S.SIG.clear)} or more with enough certainty.</p>`}
    ${danger.length > 3 ? `<details class="sec"><summary>${danger.length - 3} more danger signal${danger.length > 4 ? 's' : ''}${ICON.down}</summary><div class="sgrid">${danger.slice(3).map(([k, v]) => sigCard(k, v)).join('')}</div></details>` : ''}
    <details class="sec"><summary>Possible signals and where you are steadier${ICON.down}</summary><div class="tw"><div><h3>Possible, not certain yet</h3>${maybe.length ? `<div class="scroll"><table class="tbl">${head}<tbody>${maybe.map(row).join('')}</tbody></table></div>` : '<p class="none">None.</p>'}<p class="note">Either the effect is under ${xfmt(S.SIG.clear)}, or the likely range still includes 1.0× (no effect).</p></div>
    <div><h3>Where you are steadier</h3>${steady.length ? `<div class="scroll"><table class="tbl">${head}<tbody>${steady.map(row).join('')}</tbody></table></div>` : '<p class="none">None.</p>'}<p class="note">Situations where you made fewer mistakes than in similar positions without them.</p></div></div></details></section>`;
}
function monthly() {
  if (!S.SIG || (S.SIG.status && S.SIG.status.state && S.SIG.status.state !== 'ok')) return '';
  const months = Object.keys(S.SIG.months); if (!months.length) return '';
  const track = Object.entries(S.SIG.signals).filter(([, v]) => v.verdict === 'danger' || v.verdict === 'maybe');
  return `<details class="sec"><summary>Monthly trends <span class="tag">all time controls</span>${ICON.down}</summary><div class="scroll"><table class="tbl"><thead><tr><th></th>${months.map(m => `<th>${monthName(m)}</th>`).join('')}</tr></thead><tbody>
    <tr><td>Mistake rate, all undecided positions</td>${months.map(m => { const v = S.SIG.months[m]; return `<td>${v.n ? Math.round(v.k / v.n * 100) + '%' : '–'}</td>`; }).join('')}</tr>
    ${track.map(([k]) => `<tr><td>${esc(sigL(k)[0])}</td>${monthCells(k).map(c => `<td title="${c.n} moves">${c.t}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
    <p class="note">Each signal cell is the mistakes made with it that month against the number expected without it (1.0× means no extra risk). Shown from 30 moves. Months stay here after their games roll out of the latest 200.</p></details>`;
}
function model() {
  if (!S.SIG || (S.SIG.status && S.SIG.status.state && S.SIG.status.state !== 'ok')) return '';
  const none = Object.entries(S.SIG.signals).filter(([, x]) => x.verdict === 'none' || x.verdict === 'too_few');
  return `<details class="sec"><summary>How the model works${ICON.down}</summary><p class="txt">A model trained on your ${S.SIG.totals.moves.toLocaleString()} moves in positions that were still undecided (within ±${S.SIG.undecided / 100}) predicts when you make mistakes. It compares each move with similar positions: the same winning chances, number of legal moves, phase, check and time control. So these are situations that made <i>you</i> more error-prone, not just hard positions.</p>
    <p class="txt dim">A logistic regression of "this move was a mistake or blunder" on ${Object.keys(S.SIG.labels).length} situations, controlling for ${esc(S.SIG.controls.join(', '))}. The effect is your mistake chance on the moves with the situation, divided by the model's estimate for the same moves without it. The likely range is the middle 95% of 300 re-fits on games drawn at random. A signal is called clear at ${xfmt(S.SIG.clear)} or more with the whole range above 1.0×. This finds patterns, not proven causes: for example, long thinks often mean the position was hard in ways the controls do not capture.</p>
    <p class="txt dim">No clear effect: ${none.map(([k, v]) => esc(sigL(k)[0]) + (v.ratio != null ? ` (${xfmt(v.ratio)})` : '')).join(', ') || 'none'}.</p></details>`;
}

/* ---------- 4. recurring mistakes ---------- */
function habitRows(habits, rows, games) {
  const half = games.length / 2, nh = Math.max(1, Math.floor(games.length / 2)), no = Math.max(1, games.length - nh);
  if (!habits.length) return '<p class="none">Not enough mistakes to find a pattern yet.</p>';
  return `<ol class="rank">${habits.map(([t, o], i) => { const L = LES()[t] || [t, ''], top = o.ex.slice().sort((a, b) => b.loss - a.loss).slice(0, 3);
    const a = o.newer / nh, b = o.older / no, trend = games.length >= 10 ? (a < b * 0.75 ? 'Improving: less often lately.' : a > b * 1.25 ? 'Getting more frequent lately.' : 'About the same lately.') : '';
    return `<li><details class="hrow"><summary><span class="n">${i + 1}</span><span class="t"><b>${esc(L[0])}</b><small>${pct(o.n, rows.length)}% of your mistakes${trend ? ' · ' + trend : ''}</small></span><span class="c">${o.n}</span>${ICON.down}</summary>
      <div class="hb"><div class="habit"><b>Habit to build</b>${esc(L[1])}</div><div class="exs">${top.map(r => exBtn(r.s.id, r.ply, `vs ${esc(opp(r.s).n)} · ${esc(plyLabel(r.ply, r.san))}`, r.cls, r.loss)).join('')}</div></div></details></li>`; }).join('')}</ol>`;
}

/* ---------- 5. phases and time ---------- */
function phases(games, rows, by) {
  const ph = {}; PHASES.forEach(k => { ph[k] = { m: 0, x: 0, acc: 0, na: 0 }; });
  games.forEach(s => PHASES.forEach(k => { const v = s.ph && s.ph[k]; if (v) { ph[k].m += v[0]; ph[k].x += v[1]; } const a = s.acc_phase && s.acc_phase[k]; if (a && a[s.me] != null) { ph[k].acc += a[s.me]; ph[k].na++; } }));
  const other = rows.filter(r => r.tag === 'other'), bad = by.bad_position ? by.bad_position.n : 0, subs = {}; other.forEach(r => { if (r.sub) subs[r.sub] = (subs[r.sub] || 0) + 1; });
  const subRows = Object.entries(subs).sort((a, b) => b[1] - a[1]).map(([k, n]) => `<tr><td>${esc(SUBS[k] || k)}</td><td>${n}</td></tr>`).join('');
  return `<details class="sec"><summary>Game phase analysis${ICON.down}</summary><div class="tw"><div><h3>By phase of the game</h3><table class="tbl"><thead><tr><th></th><th>Moves</th><th>Mistakes</th><th>Rate</th><th>Accuracy</th></tr></thead><tbody>${PHASES.map(k => { const o = ph[k]; return `<tr><td>${cap(k)}</td><td>${o.m}</td><td>${o.x}</td><td>${o.m ? (o.x / o.m * 100).toFixed(1) : '0.0'}%</td><td>${o.na ? (o.acc / o.na).toFixed(1) + '%' : '–'}</td></tr>`; }).join('')}</tbody></table>
    <p class="note">Mistakes means mistakes and blunders. Accuracy is the average of each game's phase accuracy (Lichess's formula).</p></div>
    <div><h3>Positional slips: what differed</h3>${subRows ? `<table class="tbl"><tbody>${subRows}</tbody></table>` : '<p class="none">None found.</p>'}<p class="note">${other.length} mistakes had no tactic behind them. For ${Object.values(subs).reduce((a, b) => a + b, 0)} of them the engine lines differ in one of these ways. That is a difference, not a proven cause.${bad ? ` ${bad} more came when you were already clearly worse.` : ''}</p></div></div></details>`;
}
function timeMgmt(games) {
  const sp = [[0, 0], [0, 0], [0, 0], [0, 0]], ck = [[0, 0], [0, 0], [0, 0], [0, 0]], c20 = [];
  games.forEach(s => { if (!s.tm) return; s.tm.spent.forEach((v, i) => { sp[i][0] += v[0]; sp[i][1] += v[1]; }); s.tm.clock.forEach((v, i) => { ck[i][0] += v[0]; ck[i][1] += v[1]; }); if (s.tm.clk20) c20.push(s.tm.clk20); });
  const spL = ['Under 5 s', '5 to 15 s', '15 to 45 s', '45 s or more'], ckL = ['Under 10% left', '10 to 20% left', '20 to 50% left', 'Over 50% left'];
  const brows = rows => `<div class="brows">${rows.map(r => `<span class="lab">${esc(r.l)}</span><span class="track" title="${esc(r.t)}"><i style="width:${(r.v / Math.max(1, ...rows.map(x => x.v)) * 100).toFixed(1)}%"></i></span><span class="val">${r.v}%</span>`).join('')}</div>`;
  const spR = sp.map((v, i) => ({ l: spL[i], v: pct(v[1], v[0]), t: mb(v[1], v[0]) })).filter((r, i) => sp[i][0] > 0), ckR = [3, 2, 1, 0].map(i => ({ l: ckL[i], v: pct(ck[i][1], ck[i][0]), t: mb(ck[i][1], ck[i][0]) })).filter((r, j) => ck[[3, 2, 1, 0][j]][0] > 0);
  const allM = sp.reduce((a, v) => a + v[0], 0), fast = sp[0][0], fastRate = pct(sp[0][1], sp[0][0]), slowRate = pct(sp[1][1] + sp[2][1] + sp[3][1], allM - fast); let tl = '';
  if (allM >= 60 && fast >= 20) tl = `You play ${pct(fast, allM)}% of your moves in under 5 seconds. ${fastRate > slowRate + 3 ? `Those moves go wrong more often: ${fastRate}% are mistakes or blunders, against ${slowRate}% when you take longer.` : fastRate < slowRate - 3 ? `They go wrong less often (${fastRate}%) than moves you think longer about (${slowRate}%), partly because quick moves include book moves and obvious recaptures.` : `Their mistake rate (${fastRate}%) is about the same as for slower moves (${slowRate}%).`}`;
  if (c20.length >= 5) tl += ` After move 20 you have on average ${Math.round(avg(c20.map(v => v[0])) * 100)}% of your clock left, your opponents ${Math.round(avg(c20.map(v => v[1])) * 100)}%.`;
  return `<details class="sec"><summary>Time management${ICON.down}</summary>${allM ? `<p class="txt">${esc(tl)}</p><div class="tw"><div><h3>Mistake rate by time spent on the move</h3>${brows(spR)}</div><div><h3>Mistake rate by clock left before the move</h3>${brows(ckR)}</div></div><p class="note">Share of your moves in each group that were mistakes or blunders. Clock left is a share of the starting time.</p>` : '<p class="none">No clock data in these games.</p>'}</details>`;
}

export function patterns() {
  const games = S.list, rows = rowsOf(games), by = {};
  rows.forEach(r => { const o = by[r.tag] || (by[r.tag] = { n: 0, loss: 0, ex: [], newer: 0, older: 0 }); o.n++; o.loss += r.loss; o.ex.push(r); r.k < games.length / 2 ? o.newer++ : o.older++; });
  const habits = Object.entries(by).filter(([t]) => t !== 'other' && t !== 'bad_position').sort((a, b) => b[1].loss - a[1].loss).slice(0, 6), misses = rows.filter(r => r.miss).length;
  $('patterns').innerHTML = `<header class="phead"><h1>Your improvement plan</h1><p class="lead">From ${games.length} ${S.tcf === 'all' ? 'rapid and blitz' : S.tcf} games: ${rows.length} mistakes and blunders${misses ? `, ${misses} of them chances to punish an opponent's mistake that you did not take` : ''}. What to work on, in order.</p></header>
    ${planSection(priorities(rows, habits))}${progress()}${signals()}
    <section class="card pad"><h2>Recurring mistakes</h2>${habitRows(habits, rows, games)}</section>
    <div class="secs">${phases(games, rows, by)}${timeMgmt(games)}${monthly()}${model()}</div>`;
}
