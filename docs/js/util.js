/* Small helpers shared by every page: formatting, grades, icons, and position helpers. */
import { S } from './state.js';

export const $ = id => document.getElementById(id);
export const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
export const cap = s => s[0].toUpperCase() + s.slice(1);
export const pct = (a, b) => (b ? Math.round(a / b * 100) : 0);
export const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
export const PHASES = ['opening', 'middlegame', 'endgame'];
export const wp = cp => { cp = Math.max(-1000, Math.min(1000, cp)); return 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * cp)) - 1); };

/* ---------- icons (one consistent stroke set) ---------- */
const ic = d => `<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
export const ICON = {
  logo: '<svg viewBox="0 0 45 45" aria-hidden="true"><rect width="45" height="45" rx="11" fill="#E8B04B"/><path d="M12.5 39C12.5 33.5 15.5 31 18.5 27.5C16.5 27.5 14.2 28.7 11.8 27.6C9.3 26.4 8.6 24 10.2 22C12.3 19.4 14.2 17.4 15 14.5L16 7.2L20 10.2C27 8.5 34 14.5 34.8 24C35.4 30 33.5 34.5 33.5 39Z" fill="#17120A" transform="translate(1.5 0)"/></svg>',
  review: ic('<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M3 12h18M12 3v18"/>'),
  patterns: ic('<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>'),
  openings: ic('<path d="M3 5.5C5.5 4.5 9 4.5 12 6.5c3-2 6.5-2 9-1V19c-2.5-1-6-1-9 1-3-2-6.5-2-9-1z"/><path d="M12 6.5V20"/>'),
  practice: ic('<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4.5"/><circle cx="12" cy="12" r=".6" fill="currentColor"/>'),
  gear: ic('<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>'),
  info: ic('<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>'),
  search: ic('<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>'),
  close: ic('<path d="M6 6l12 12M18 6L6 18"/>'),
  list: ic('<path d="M8 6h13M8 12h13M8 18h13M3.5 6h.01M3.5 12h.01M3.5 18h.01"/>'),
  down: ic('<path d="M6 9l6 6 6-6"/>'),
  left: ic('<path d="M15 5l-7 7 7 7"/>'),
  right: ic('<path d="M9 5l7 7-7 7"/>'),
  first: ic('<path d="M6 5v14M18 5l-8 7 8 7z" />'),
  last: ic('<path d="M18 5v14M6 5l8 7-8 7z"/>'),
  prev: ic('<path d="M16 5l-9 7 9 7z"/>'),
  next: ic('<path d="M8 5l9 7-9 7z"/>'),
  flip: ic('<path d="M7 4v14M3 14l4 4 4-4M17 20V6M13 10l4-4 4 4"/>'),
  bulb: ic('<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2V16h5v-.1c0-.8.4-1.5 1-2A6 6 0 0 0 12 3z"/>'),
  check: ic('<path d="M5 12.5l4.5 4.5L19 7.5"/>'),
  eye: ic('<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>'),
  retry: ic('<path d="M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5"/>'),
  book: ic('<path d="M3 5.5C5.5 4.5 9 4.5 12 6.5c3-2 6.5-2 9-1V19c-2.5-1-6-1-9 1-3-2-6.5-2-9-1z"/><path d="M12 6.5V20"/>'),
  star: ic('<path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z"/>'),
};

/* ---------- move grades ---------- */
export const CLS = {
  brilliant: { c: 'var(--brilliant)', b: '!!', n: 'Brilliant' }, great: { c: 'var(--great)', b: '!', n: 'Great move' }, best: { c: 'var(--best)', b: '★', n: 'Best move' },
  excellent: { c: 'var(--excellent)', b: '✓', n: 'Excellent' }, good: { c: 'var(--good)', b: '·', n: 'Good' },
  inaccuracy: { c: 'var(--inacc)', b: '?!', n: 'Inaccuracy' }, mistake: { c: 'var(--mistake)', b: '?', n: 'Mistake' }, blunder: { c: 'var(--blunder)', b: '??', n: 'Blunder' },
  fork: { c: 'var(--fork)', b: 'Y', n: 'Fork' },   // a tactic found, not a grade: it never appears as a move's class
};
export const ORDER = ['brilliant', 'great', 'best', 'excellent', 'good', 'inaccuracy', 'mistake', 'blunder'];
export const BAD = ['inaccuracy', 'mistake', 'blunder'];
export const TOP = ['brilliant', 'great', 'best'];      // moves that need no "better move" shown next to them
/* the grade as shown for one move: opening-book moves and "Miss" are variants of the plain classes */
export function gradeOf(p) {
  if (p.book && ['great', 'best', 'excellent', 'good'].includes(p.cls) && !p.miss) return { c: 'var(--book)', b: '', n: 'Book move', book: true };
  if (p.miss) return { c: 'var(--mistake)', b: '×', n: 'Miss' };
  return CLS[p.cls] || CLS.good;
}
export const BOOKSVG = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#17120a" stroke-width="2" stroke-linejoin="round" aria-hidden="true"><path d="M3 5.5C5.5 4.5 9 4.5 12 6.5c3-2 6.5-2 9-1V19c-2.5-1-6-1-9 1-3-2-6.5-2-9-1z"/><path d="M12 6.5V20"/></svg>';
/* a coloured pill that always carries the symbol and the name */
/* a piece the move leaves to be won, and how decided the game already was: two things the grade alone does not show */
export const warnOf = p => (p.coach && p.coach.warn) || null;
export const warnPill = p => (warnOf(p) ? `<span class="wpill" title="On a simple count the opponent can win a piece after this move"><b aria-hidden="true">!</b>Piece hanging</span>` : '');
/* how decided the game was before this move, from the mover's side: 'lost' at 10% winning chances or less, 'won' at 90% or more */
export function decidedOf(g, i) {
  if (i < 1 || !g.plies[i - 1]) return null;
  const p = g.plies[i - 1], w = wp(i === 1 ? g.start_eval : g.plies[i - 2].eval), mine = p.side === 'white' ? w : 100 - w;
  return mine <= 10 ? { kind: 'lost', pct: Math.round(mine) } : mine >= 90 ? { kind: 'won', pct: Math.round(mine) } : null;
}
export function decidedText(d, mine) {
  const who = mine ? 'You were' : 'Your opponent was', what = d.kind === 'lost' ? 'losing' : 'winning';
  return `${who} already ${what} here (about ${d.pct}% winning chances). Grades barely move in positions like this, so a move that gives up material can still look fine. Check the evaluation instead.`;
}
export const gradePill = p => { const c = gradeOf(p); return `<span class="gpill" style="--gc:${c.c}"><b aria-hidden="true">${c.book ? '' : esc(c.b)}</b>${esc(c.n)}</span>`; };

/* ---------- evaluation text ---------- */
export function sideEval(e) { if (Math.abs(e) < 15) return 'Equal'; const s = e > 0 ? 'White' : 'Black'; if (Math.abs(e) >= 1000) return s + ' winning'; return s + ' +' + (Math.abs(e) / 100).toFixed(1); }
export function evalText(e) { if (Math.abs(e) >= 1000) return e > 0 ? '+10+' : '−10+'; return (e > 0 ? '+' : e < 0 ? '−' : '') + Math.abs(e / 100).toFixed(1); }
export const EVW = e => (e >= 150 ? 'clearly better' : e >= 50 ? 'slightly better' : e > -50 ? 'equal' : e > -150 ? 'slightly worse' : 'clearly worse');

/* ---------- games ---------- */
export const summary = id => S.IDX.games.find(s => s.id === id);
export function outcome(g) { if (g.result === '1/2-1/2') return 'D'; const w = g.result === '1-0'; return (w === (g.me === 'white')) ? 'W' : 'L'; }
export const opp = g => (g.me === 'white' ? { n: g.black, e: g.black_elo } : { n: g.white, e: g.white_elo });
export const accOf = (s, side) => { const a = s.accuracy && s.accuracy[side]; return a == null ? '–' : (a.toFixed ? a.toFixed(1) : a); };
export const fenAt = (g, p) => (p === 0 ? START : g.plies[p - 1].fen);
export const plyLabel = (i, san) => Math.ceil(i / 2) + (i % 2 === 1 ? '.' : '…') + ' ' + san;
export const label = (p, i) => plyLabel(i, p.san);
export const fmtLine = (sans, from) => { from = from || 1; return sans.map((s, k) => { const i = from + k; return (i % 2 === 1 ? Math.ceil(i / 2) + '.' : (k === 0 ? Math.ceil(i / 2) + '…' : '')) + s; }).join(' '); };
export const evBefore = (g, i) => (i === 1 ? g.start_eval : g.plies[i - 2].eval);
/* a fork you found: your top move attacks two pieces and the engine line then wins one (a tactic, not a grade) */
export const isFork = p => !!(p.coach && p.coach.tactic === 'fork');
export function keys() { return !S.G ? [] : S.G.plies.map((p, i) => ({ p, i: i + 1 })).filter(o => o.p.side === S.G.me && (S.filt.has(o.p.cls) || (S.filt.has('fork') && isFork(o.p)))); }
export function fmtClock(s) { if (s == null) return ''; s = Math.max(0, s); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = Math.floor(s % 60); return (h ? h + ':' + String(m).padStart(2, '0') : m) + ':' + String(x).padStart(2, '0') + (s < 20 ? '.' + Math.floor(s * 10 % 10) : ''); }
export function base(g) { const b = parseInt((g.time_control || '').split('+')[0]); return isNaN(b) ? null : b; }
export function clockAt(g, side, p) { for (let i = p - 1; i >= 0; i--) { const q = g.plies[i]; if (q.side === side && q.clk != null) return q.clk; } return base(g); }
export function timeLabel(g) { const tc = g.time_control ? g.time_control.replace('+', ' + ').replace(/^(\d+)/, m => (m % 60 ? m + 's' : m / 60 + ' min')) : ''; return cap(g.time_class || 'game') + (tc ? ' · ' + tc : ''); }
/* dates in the data are UTC; show them in the viewer's own time */
export const when = s => new Date(String(s).replace(' ', 'T') + 'Z');

/* ---------- positions ---------- */
export function board(fen) { const at = {}; fen.split(' ')[0].split('/').forEach((row, ri) => { let f = 0; for (const ch of row) { if (/\d/.test(ch)) { f += +ch; continue; } at[String.fromCharCode(97 + f) + (8 - ri)] = ch; f++; } }); return at; }
export function uciSan(fen, uci) { // short SAN-like text for a UCI move (no check marks)
  const at = board(fen), f = uci.slice(0, 2), t = uci.slice(2, 4), pc = at[f]; if (!pc) return uci;
  const k = pc.toLowerCase();
  if (k === 'k' && Math.abs(f.charCodeAt(0) - t.charCodeAt(0)) === 2) return t[0] === 'g' ? 'O-O' : 'O-O-O';
  const capt = !!at[t] || (k === 'p' && f[0] !== t[0]);
  if (k === 'p') return (capt ? f[0] + 'x' : '') + t + (uci[4] ? '=' + uci[4].toUpperCase() : '');
  return k.toUpperCase() + (capt ? 'x' : '') + t;
}
export function destsOf(fen) { if (!S.ChessJS) return null; const m = new Map(); try { new S.ChessJS(fen).moves({ verbose: true }).forEach(x => { if (!m.has(x.from)) m.set(x.from, []); m.get(x.from).push(x.to); }); } catch (e) { return null; } return m; }
export function inCheck(fen) { if (!S.ChessJS) return false; try { return new S.ChessJS(fen).inCheck(); } catch (e) { return false; } }
export const pieceIsMine = (at, sq, white) => at[sq] && ((at[sq] === at[sq].toUpperCase()) === white);
/* a move is accepted only if every character matches, so a promotion piece has to be right too */
export const accepted = p => (p.alts && p.alts.length ? p.alts : [p.best_uci]);
export const moveUci = (f, t, promo) => f + t + (promo || '');
export const tryMove = (c, f, t, promo) => { const m = { from: f, to: t }; if (promo) m.promotion = promo; return c.move(m); };

/* ---------- little builders ---------- */
export const xfmt = r => r.toFixed(r < 10 ? 1 : 0) + '×';
export const rowCls = o => (o === 'W' ? 'W' : o === 'L' ? 'L' : 'D');
export const sgn = n => (n > 0 ? '+' : n < 0 ? '−' : '±') + Math.abs(n);
