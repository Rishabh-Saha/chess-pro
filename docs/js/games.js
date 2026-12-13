/* The recent-games list: grouped by day, searchable, filterable. A fixed sidebar on wide screens, a drawer or bottom sheet otherwise. */
import { S } from './state.js';
import { $, esc, ICON, outcome, opp, accOf, timeLabel, when } from './util.js';

const dayKey = d => d.toLocaleDateString('en-CA');
function dayLabel(d) {
  const t = new Date(), y = new Date(t); y.setDate(t.getDate() - 1);
  if (dayKey(d) === dayKey(t)) return 'Today'; if (dayKey(d) === dayKey(y)) return 'Yesterday';
  return d.toLocaleDateString('en', { weekday: 'short', month: 'short', day: 'numeric', year: d.getFullYear() === t.getFullYear() ? undefined : 'numeric' });
}
const clock = d => d.toLocaleTimeString('en', { hour: '2-digit', minute: '2-digit', hour12: false });
export const visibleGames = () => {
  const f = S.gf, q = f.q.trim().toLowerCase();
  return S.list.filter(s => (f.res === 'all' || outcome(s) === f.res) && (f.col === 'all' || s.me === f.col) && (!q || opp(s).n.toLowerCase().includes(q)));
};
function row(s) {
  const o = opp(s), res = outcome(s), d = when(s.date);
  return `<button type="button" class="g" role="option" aria-selected="${s.id === S.gid}" data-g="${esc(s.id)}">
    <span class="res ${res}" aria-label="${res === 'W' ? 'Win' : res === 'L' ? 'Loss' : 'Draw'}">${res}</span>
    <span class="g-top"><b>${esc(o.n)}</b><i>${esc(o.e || '')}</i><span class="a">${accOf(s, s.me)}%</span></span>
    <span class="g-sub">${esc((s.opening_info && s.opening_info.family) || s.opening || 'Unknown opening')}</span>
    <span class="g-sub">${esc(timeLabel(s))} · ${clock(d)}</span></button>`;
}
export function renderGames() {
  if (!S.IDX) return;
  const vis = visibleGames(); let html = '', last = '';
  vis.forEach(s => { const d = when(s.date), k = dayKey(d); if (k !== last) { last = k; html += `<div class="gday" role="presentation">${esc(dayLabel(d))}</div>`; } html += row(s); });
  $('gamelist').innerHTML = vis.length ? html : `<div class="none">${S.list.length ? 'No games match these filters.' : `No ${S.tcf === 'all' ? '' : S.tcf + ' '}games yet.`}</div>`;
  document.querySelectorAll('[data-gres]').forEach(b => b.setAttribute('aria-pressed', b.dataset.gres === S.gf.res));
  document.querySelectorAll('[data-gcol]').forEach(b => b.setAttribute('aria-pressed', b.dataset.gcol === S.gf.col));
  document.querySelectorAll('[data-tcd]').forEach(b => b.setAttribute('aria-pressed', b.dataset.tcd === S.tcf));
  // keep the open game in view inside the list, without moving the page
  const sel = $('gamelist').querySelector('[aria-selected="true"]'), box = $('gamelist');
  if (sel) { const t = sel.offsetTop - box.offsetTop; if (t < box.scrollTop || t + sel.offsetHeight > box.scrollTop + box.clientHeight) box.scrollTop = Math.max(0, t - 48); }
  overview();
}
function overview() {
  const c = { W: 0, L: 0, D: 0 }; S.list.forEach(s => c[outcome(s)]++);
  const ac = S.list.map(s => s.accuracy && s.accuracy[s.me]).filter(a => a != null), avg = ac.length ? (ac.reduce((a, b) => a + b, 0) / ac.length).toFixed(1) : '–';
  $('ov-sum').textContent = `${S.list.length} game${S.list.length === 1 ? '' : 's'} · ${c.W}W ${c.L}L ${c.D}D`;
  $('ov').innerHTML = `<dl class="ov"><div><dt>Games</dt><dd id="ov-n">${S.list.length}</dd></div><div><dt>Won · lost · drawn</dt><dd>${c.W} · ${c.L} · ${c.D}</dd></div><div><dt>Average accuracy</dt><dd>${avg}%</dd></div></dl>
    ${S.IDX.pending ? `<p class="note">${S.IDX.pending} game${S.IDX.pending > 1 ? 's' : ''} waiting for review.</p>` : ''}${S.IDX.generated ? `<p class="note">Updated ${esc(S.IDX.generated)}</p>` : ''}`;
}
let opener = null;
export function openGames() {
  const el = $('games'); opener = document.activeElement; el.classList.add('open'); $('scrim').hidden = false; document.body.classList.add('nolock');
  document.querySelectorAll('#gtoggle').forEach(b => b.setAttribute('aria-expanded', 'true'));
  const c = $('games-close'); if (c && c.offsetParent) c.focus();
}
export function closeGames(toBoard) {
  const el = $('games'); const was = el.classList.contains('open'); el.classList.remove('open'); $('scrim').hidden = true; document.body.classList.remove('nolock');
  document.querySelectorAll('#gtoggle').forEach(b => b.setAttribute('aria-expanded', 'false'));
  if (was && toBoard && matchMedia('(max-width:1099px)').matches) scrollTo({ top: 0 });
  else if (was && opener && opener.focus && document.contains(opener)) opener.focus();
}
export function initGames() {
  $('gsearch').addEventListener('input', e => { S.gf.q = e.target.value; renderGames(); });
  S.fn.closeGames = () => closeGames(true);
}
export { ICON };
