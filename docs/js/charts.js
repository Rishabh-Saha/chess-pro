/* Charts and small graphics: the evaluation timeline, time per move, move-quality bars, sparklines, mini boards. */
import { S } from './state.js';
import { $, esc, wp, CLS, ORDER, isFork, gradeOf, keys, label, opp, fmtClock, sideEval, evalText, accOf, plyLabel } from './util.js';

/* ---------- evaluation timeline ----------
   An interactive timeline of the whole game: click, tap or drag to move through it, hover or touch to see a move,
   markers for your mistakes, blunders, brilliant moves and forks you found (the chips add the rest), a ring on the biggest turning point. */
const TLW = 600, TLH = 140;
export function timeline() {
  const g = S.G, n = g.plies.length; if (!n) { $('tl').innerHTML = ''; return; }
  const vals = [wp(g.start_eval)].concat(g.plies.map(p => wp(p.eval)));
  const x = i => i / n * TLW, y = v => TLH - (v / 100) * TLH;
  const pts = vals.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`);
  const focus = g.verdict && g.verdict.focus;
  const mark = k => {
    const grade = gradeOf(k.p), tp = k.i === focus;
    return `<button type="button" class="tl-dot${tp ? ' tp' : ''}" data-ply="${k.i}" aria-label="${esc(label(k.p, k.i))}, ${esc(isFork(k.p) ? 'fork' : grade.n)}${tp ? ', the turning point' : ''}" style="left:${(k.i / n * 100).toFixed(2)}%;top:${(y(vals[k.i]) / TLH * 100).toFixed(1)}%;--gc:${isFork(k.p) ? CLS.fork.c : CLS[k.p.cls] ? CLS[k.p.cls].c : grade.c}"><i aria-hidden="true">${esc(isFork(k.p) ? CLS.fork.b : CLS[k.p.cls] ? CLS[k.p.cls].b : '')}</i></button>`;
  };
  const marked = g.plies.map((p, i) => ({ p, i: i + 1 })).filter(o => o.p.side === g.me && (S.filt.has(o.p.cls) || (S.filt.has('fork') && isFork(o.p))));
  if (focus && g.plies[focus - 1] && !marked.some(o => o.i === focus)) { marked.push({ p: g.plies[focus - 1], i: focus }); marked.sort((a, b) => a.i - b.i); }   // a best move or your opponent's mistake can be the turning point
  const step = n > 90 ? 20 : n > 40 ? 10 : 5; let t = '';
  for (let m = step; m * 2 <= n; m += step) t += `<span style="left:${(m * 2 / n * 100).toFixed(2)}%">${m}</span>`;
  const hi = Math.max(...vals), lo = Math.min(...vals);
  $('tl').innerHTML = `<div class="tl-wrap" id="tl-wrap" role="slider" tabindex="0" aria-label="Evaluation timeline. Use the left and right arrow keys to move through the game."
      aria-valuemin="0" aria-valuemax="${n}" aria-valuenow="${S.ply}" aria-valuetext="Start">
      <svg viewBox="0 0 ${TLW} ${TLH}" preserveAspectRatio="none" aria-hidden="true">
        <path d="M0,${TLH} L${pts.join(' L')} L${TLW},${TLH} Z" class="tl-area"/>
        <line x1="0" x2="${TLW}" y1="${TLH / 2}" y2="${TLH / 2}" class="tl-mid" vector-effect="non-scaling-stroke"/>
        <path d="M${pts.join(' L')}" class="tl-line" vector-effect="non-scaling-stroke"/>
      </svg>
      <span class="tl-side hi">White better</span><span class="tl-side lo">Black better</span>
      <div class="tl-cur" id="tl-cur"><i></i></div>
      <div class="tl-dots">${marked.map(mark).join('')}</div>
      <div class="tl-tip" id="tl-tip" hidden></div>
    </div>
    <div class="tl-ticks" aria-hidden="true">${t}</div>
    <p class="sr" id="tl-sum">Evaluation graph. White's winning chances ranged from ${Math.round(lo)}% to ${Math.round(hi)}%. ${marked.length} of your moves are marked.</p>`;
  cursor();
}
/* the playing position: line, dot on the curve, label, and screen-reader values */
export function cursor() {
  const g = S.G; if (!g) return; const n = g.plies.length, el = $('tl-cur'); if (!el) return;
  const v = wp(S.ply === 0 ? g.start_eval : g.plies[S.ply - 1].eval);
  el.style.left = (n ? S.ply / n * 100 : 0) + '%'; el.firstElementChild.style.top = (100 - v) + '%';
  const wrap = $('tl-wrap');
  if (wrap) { wrap.setAttribute('aria-valuenow', S.ply); wrap.setAttribute('aria-valuetext', plyText(S.ply)); }
  const pos = $('tl-pos'); if (pos) pos.textContent = `Move ${S.ply} / ${n}`;
}
function plyText(i) {
  const g = S.G; if (i === 0) return 'Start of the game, ' + sideEval(g.start_eval);
  const p = g.plies[i - 1]; return `${label(p, i)}, ${gradeOf(p).n}, ${sideEval(p.eval)}`;
}
export function initTimeline() {
  const host = $('tl'); let drag = false, last = -1, down = null, suppress = false;
  const plyAt = e => { const r = $('tl-wrap').getBoundingClientRect(), n = S.G.plies.length; return Math.max(0, Math.min(n, Math.round((e.clientX - r.left) / r.width * n))); };
  const tip = (e, i) => {
    const t = $('tl-tip'), r = $('tl-wrap').getBoundingClientRect(), g = S.G;
    const p = i > 0 ? g.plies[i - 1] : null, mine = p && p.side === g.me;
    t.innerHTML = p ? `<b>${esc(label(p, i))}</b> <span>${mine ? 'You' : esc(opp(g).n)}</span><br><em style="color:${gradeOf(p).c}">${esc(gradeOf(p).n)}</em> · ${esc(sideEval(p.eval))}` : '<b>Start</b><br>' + esc(sideEval(g.start_eval));
    t.hidden = false; const w = t.offsetWidth; let left = (i / g.plies.length) * r.width - w / 2; left = Math.max(0, Math.min(r.width - w, left)); t.style.left = left + 'px';
  };
  host.addEventListener('pointerdown', e => {
    if (!S.G || e.button > 0 || !e.target.closest('#tl-wrap')) return;
    if (e.target.closest('.tl-dot')) { down = { x: e.clientX, y: e.clientY, id: e.pointerId }; return; }   // a click on a marker jumps to it; a drag that starts on one scrubs
    drag = true; host.setPointerCapture(e.pointerId); const i = plyAt(e); last = i; S.fn.go(i); tip(e, i); e.preventDefault();
  });
  host.addEventListener('pointermove', e => {
    if (!S.G || !$('tl-wrap')) return;
    if (down && !drag && Math.hypot(e.clientX - down.x, e.clientY - down.y) > 6) { drag = true; suppress = true; last = -1; try { host.setPointerCapture(down.id); } catch (_) { /* the pointer is gone */ } }
    const i = plyAt(e);
    if (drag) { if (i !== last) { last = i; S.fn.go(i); } tip(e, i); }
    else if (e.target.closest('#tl-wrap')) tip(e, i);
  });
  const end = () => { drag = false; last = -1; down = null; setTimeout(() => { suppress = false; }, 0); };
  // the click that ends a drag must not also jump to a marker. Markers can overlap, so a click goes to the nearest one, not to whichever is on top.
  host.addEventListener('click', e => {
    if (suppress) { e.stopPropagation(); e.preventDefault(); return; }
    const hit = e.target.closest('.tl-dot'); if (!hit || (!e.clientX && !e.clientY)) return;      // a key press has no pointer position: leave it alone
    let best = hit, bd = Infinity;
    host.querySelectorAll('.tl-dot').forEach(d => { const r = d.getBoundingClientRect(), dist = Math.hypot(e.clientX - (r.x + r.width / 2), e.clientY - (r.y + r.height / 2)); if (dist < bd) { bd = dist; best = d; } });
    if (best !== hit) { e.stopPropagation(); e.preventDefault(); S.fn.go(+best.dataset.ply); }
  }, true);
  host.addEventListener('pointerup', end); host.addEventListener('pointercancel', end);
  host.addEventListener('pointerleave', () => { const t = $('tl-tip'); if (t && !drag) t.hidden = true; });
  host.addEventListener('focusin', e => { if (e.target.id === 'tl-wrap') { const t = $('tl-tip'); if (t) t.hidden = true; } });
}

/* ---------- time per move ---------- */
const nice = v => { const s = [5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240, 300, 600]; return s.find(x => x >= v) || Math.ceil(v / 60) * 60; };
export function timeChart() {
  const g = S.G, has = g.plies.some(p => p.spent != null), box = $('timebox');
  if (!box) return; box.hidden = !has; if (!has) return;
  const W = 560, H = 170, mid = H / 2, pad = 16, nm = Math.ceil(g.plies.length / 2), x0 = 34, slot = (W - x0 - 4) / nm, bw = Math.max(2, Math.min(18, slot * 0.5 - 2));
  const mx = nice(Math.max(5, ...g.plies.map(p => p.spent || 0))), sc = v => Math.max(v > 0 ? 1 : 0, (v / mx) * (mid - pad));
  const bar = (x, h, up, col) => { if (h <= 0) return ''; const r = Math.min(3, h, bw / 2), w = bw;
    return up ? `<path d="M${x},${mid} V${mid - h + r} Q${x},${mid - h} ${x + r},${mid - h} H${x + w - r} Q${x + w},${mid - h} ${x + w},${mid - h + r} V${mid} Z" fill="${col}"/>`
      : `<path d="M${x},${mid} V${mid + h - r} Q${x},${mid + h} ${x + r},${mid + h} H${x + w - r} Q${x + w},${mid + h} ${x + w},${mid + h - r} V${mid} Z" fill="${col}"/>`; };
  let h = `<text x="0" y="${pad + 4}" class="ax">${mx}s</text><text x="0" y="${H - pad + 4}" class="ax">${mx}s</text><line x1="${x0}" x2="${W}" y1="${mid}" y2="${mid}" class="ax-line"/>`, dots = '', hits = '';
  g.plies.forEach((p, i) => {
    const mv = Math.floor(i / 2), up = p.side === g.me, cx = x0 + mv * slot + slot / 2, xx = up ? cx - bw - 1 : cx + 1, hh = sc(p.spent || 0);
    h += bar(xx, hh, up, up ? 'var(--you)' : 'var(--them)');
    if (p.cls === 'mistake' || p.cls === 'blunder') { const yy = up ? mid - hh - 7 : mid + hh + 7; dots += `<circle cx="${xx + bw / 2}" cy="${yy}" r="4.5" fill="${CLS[p.cls].c}" stroke="var(--surface)" stroke-width="2"/>`; }
    hits += `<rect class="tbar" data-ply="${i + 1}" x="${x0 + mv * slot + (up ? 0 : slot / 2)}" y="${up ? 0 : mid}" width="${slot / 2}" height="${mid}" fill="transparent"><title>${esc(label(p, i + 1))}: ${p.spent != null ? Math.round(p.spent) + ' s' : 'no clock data'}</title></rect>`;
  });
  $('tchart').setAttribute('viewBox', `0 0 ${W} ${H}`); $('tchart').innerHTML = h + dots + hits;
  $('tleg').innerHTML = `<span><s style="background:var(--you)"></s>You (above)</span><span><s style="background:var(--them)"></s>${esc(opp(g).n)} (below)</span><span><s style="background:var(--blunder)"></s>Mistake or blunder</span>`;
  let t = '<table class="tbl"><thead><tr><th>Move</th><th>You</th><th>Opponent</th></tr></thead><tbody>';
  for (let m = 0; m < nm; m++) { const a = g.plies[2 * m], b = g.plies[2 * m + 1], mp = [a, b].find(p => p && p.side === g.me), op = [a, b].find(p => p && p.side !== g.me);
    const cell = p => (p ? `${esc(p.san)} · ${p.spent != null ? Math.round(p.spent) + 's' : '–'}` : ''); t += `<tr><td>${m + 1}</td><td>${cell(mp)}</td><td>${cell(op)}</td></tr>`; }
  $('ttable').innerHTML = t + '</tbody></table>';
}

/* ---------- bars ---------- */
export function qualityBars(g) {
  const you = g.me, other = you === 'white' ? 'black' : 'white', ct = g.counts;
  const bar = s => `<div class="qbar" role="img" aria-label="${ORDER.map(k => CLS[k].n + ' ' + (ct[s][k] || 0)).join(', ')}">${ORDER.filter(k => ct[s][k] > 0).map(k => `<i style="flex:${ct[s][k]} 1 0;background:${CLS[k].c}"></i>`).join('')}</div>`;
  return `<div class="qgrid"><span>You</span>${bar(you)}<span class="dim">${esc(opp(g).n)}</span>${bar(other)}</div>
  <div class="qleg">${ORDER.map(k => `<div><s style="background:${CLS[k].c}"></s><span>${CLS[k].b ? `<b aria-hidden="true">${esc(CLS[k].b)}</b> ` : ''}${CLS[k].n}</span><strong>${ct[you][k] || 0}</strong><em>${ct[other][k] || 0}</em></div>`).join('')}</div>
  <p class="note">The first number is yours, the second is your opponent's.</p>`;
}
export function accBars(g) {
  const me = g.me, ot = me === 'white' ? 'black' : 'white', a = s => accOf(g, s), w = s => (a(s) === '–' ? 0 : a(s));
  return `<div class="accbars"><div><span>You</span><div class="track"><i style="width:${w(me)}%"></i></div><b>${a(me)}%</b></div>
    <div><span class="dim">Opponent</span><div class="track"><i class="o" style="width:${w(ot)}%"></i></div><b class="dim">${a(ot)}%</b></div></div>`;
}

/* ---------- sparkline (an inline SVG; the numbers are always printed next to it) ---------- */
export function spark(vals, opt) {
  opt = opt || {}; const W = opt.w || 160, H = opt.h || 40, v = vals.filter(x => x != null);
  if (v.length < 3) return '';
  const lo = opt.min != null ? opt.min : Math.min(...v), hi = opt.max != null ? opt.max : Math.max(...v), sp = hi - lo || 1;
  const pts = vals.map((x, i) => (x == null ? null : [i / (vals.length - 1) * W, H - 4 - ((x - lo) / sp) * (H - 8)])).filter(Boolean);
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true"><path d="M${pts.map(p => p[0].toFixed(1) + ',' + p[1].toFixed(1)).join(' L')}" vector-effect="non-scaling-stroke"/><circle cx="${pts[pts.length - 1][0]}" cy="${pts[pts.length - 1][1]}" r="3"/></svg>`;
}

/* ---------- mini board (a position preview; uses the same piece set and colours as the main board) ---------- */
export function miniBoard(fen, last, orient) {
  const rows = fen.split(' ')[0].split('/'), white = orient !== 'black'; let pcs = '';
  rows.forEach((row, ri) => { let f = 0; for (const ch of row) { if (/\d/.test(ch)) { f += +ch; continue; }
    const c = white ? f : 7 - f, r = white ? ri : 7 - ri;
    pcs += `<b class="cb-p ${ch === ch.toUpperCase() ? 'w' : 'b'}${ch.toUpperCase()}" style="transform:translate(${c * 100}%,${r * 100}%)"></b>`; f++; } });
  const hl = (last || []).filter(Boolean).map(sq => { const f = sq.charCodeAt(0) - 97, r = +sq[1] - 1; const c = white ? f : 7 - f, rr = white ? 7 - r : r;
    return `<i class="mb-h" style="transform:translate(${c * 100}%,${rr * 100}%)"></i>`; }).join('');
  return `<div class="mini" role="img" aria-label="Chess position">${hl}${pcs}</div>`;
}
