/* A chess board for the review page: open-licensed piece sets, sliding moves, drag and drop or
   click-click with legal-move dots, last-move and check highlights, arrows (right-drag to draw your
   own, right-click a square for a circle), and short move sounds. No dependencies.

   const b = new ChessBoard(el, {onMove(from, to), onSquare(sq)});
   b.set({fen, orient:'white'|'black', last:[from,to], check:bool, dests:Map(from->[to]) | null,
          color:'w'|'b', arrows:[{from,to,color}], marks:[{sq,fill|ring}], hint:sq, badge:{sq,c,b}}, {anim, sound});
*/
(function () {
  const FILES = 'abcdefgh';
  const PIECES = ['wK', 'wQ', 'wR', 'wB', 'wN', 'wP', 'bK', 'bQ', 'bR', 'bB', 'bN', 'bP'];
  const SETS = { cburnett: 'Classic', merida: 'Merida' };
  const THEMES = {
    green: { name: 'Green', l: '#ebecd0', d: '#739552' },
    brown: { name: 'Brown', l: '#f0d9b5', d: '#b58863' },
    blue: { name: 'Blue', l: '#dee3e6', d: '#8ca2ad' },
    slate: { name: 'Slate', l: '#e8e2cf', d: '#6c8576' },
  };
  const KEY = 'chess-review-board-v1';
  const prefs = Object.assign({ theme: 'green', set: 'cburnett', sound: true, coords: true, anim: true, arrow: true },
    (() => { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { return {}; } })());
  if (!THEMES[prefs.theme]) prefs.theme = 'green';
  if (!SETS[prefs.set]) prefs.set = 'cburnett';

  const reduced = () => !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  const css = document.createElement('style');
  css.textContent = `
.cb{position:relative;aspect-ratio:1/1;user-select:none;-webkit-user-select:none;-webkit-touch-callout:none;touch-action:manipulation;border-radius:6px;overflow:hidden;
  box-shadow:0 0 0 1px rgba(255,255,255,.09),0 0 0 4px rgba(0,0,0,.28),0 14px 36px rgba(0,0,0,.35);cursor:default}
.cb>*{position:absolute;inset:0;width:100%;height:100%}
.cb-bg .l{fill:var(--cb-l)}.cb-bg .d{fill:var(--cb-d)}
.cb-bg text{font:600 22px "IBM Plex Sans",system-ui,sans-serif}
.cb-bg .tl{fill:var(--cb-d)}.cb-bg .td{fill:var(--cb-l)}
.cb.nocoords .cb-bg text{display:none}
.cb-hl,.cb-pc{pointer-events:none}
.cb-h,.cb-p{position:absolute;left:0;top:0;width:12.5%;height:12.5%}
.cb-h.last{background:rgba(232,176,75,.42)}
.cb-h.sel{background:rgba(20,85,30,.5)}
.cb-h.hover{box-shadow:inset 0 0 0 4px rgba(255,255,255,.65)}
.cb-h.dest{background:radial-gradient(rgba(20,32,20,.38) 0 17%,transparent 18%)}
.cb-h.dest.cap{background:radial-gradient(transparent 0 64%,rgba(20,32,20,.42) 65%)}
.cb-h.check{background:radial-gradient(ellipse at center,rgba(255,0,0,1) 0%,rgba(231,0,0,1) 25%,rgba(169,0,0,0) 89%,rgba(158,0,0,0) 100%)}
.cb-p{background-size:cover;background-repeat:no-repeat;will-change:transform;transition:transform .2s cubic-bezier(.25,.6,.3,1),opacity .15s}
.cb-p.gone{opacity:0}
.cb-p.drag{transition:none;z-index:5;transform-origin:center;filter:drop-shadow(0 6px 8px rgba(0,0,0,.35))}
.cb-p.nomove{transition:none}
.cb.movable .cb-pc{cursor:pointer}
.cb-ov{pointer-events:none}
.cb-promo{z-index:20;background:rgba(0,0,0,.5)}
.cb-promo button{position:absolute;width:12.5%;height:12.5%;padding:0;border:0;border-radius:50%;cursor:pointer;
  background:#f4f1e6 center/86% no-repeat;box-shadow:0 2px 8px rgba(0,0,0,.45)}
.cb-promo button:hover,.cb-promo button:focus-visible{background-color:#fff;outline:3px solid #f2b233}
.cb-promo .x{position:absolute;inset:0;width:100%;height:100%;border-radius:0;background:none;box-shadow:none;opacity:0;z-index:-1}
${Object.keys(SETS).map(s => PIECES.map(p => `[data-pieces="${s}"] .cb-p.${p}{background-image:url(pieces/${s}/${p}.svg)}`).join('\n')).join('\n')}
`;
  document.head.appendChild(css);

  function applyPrefs() {
    const t = THEMES[prefs.theme], r = document.documentElement.style;
    r.setProperty('--cb-l', t.l); r.setProperty('--cb-d', t.d);
    document.documentElement.dataset.pieces = prefs.set;
    document.querySelectorAll('.cb').forEach(el => el.classList.toggle('nocoords', !prefs.coords));
  }
  applyPrefs();

  /* sounds: synthesised, so no audio files are needed */
  let ac = null;
  function sound(kind) {
    if (!prefs.sound) return;
    try {
      ac = ac || new (window.AudioContext || window.webkitAudioContext)();
      if (ac.state === 'suspended') ac.resume();
      const t = ac.currentTime, cap = kind === 'capture', len = cap ? 0.09 : 0.06;
      const buf = ac.createBuffer(1, Math.floor(ac.sampleRate * len), ac.sampleRate), d = buf.getChannelData(0);
      for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * Math.exp(-i / (ac.sampleRate * (cap ? 0.012 : 0.008)));
      const src = ac.createBufferSource(); src.buffer = buf;
      const bp = ac.createBiquadFilter(); bp.type = 'bandpass'; bp.frequency.value = cap ? 1500 : 1100; bp.Q.value = 1.4;
      const g = ac.createGain(); g.gain.value = cap ? 0.9 : 0.6;
      src.connect(bp).connect(g).connect(ac.destination); src.start(t);
      const o = ac.createOscillator(), og = ac.createGain();
      o.type = 'sine'; o.frequency.setValueAtTime(cap ? 210 : 170, t); o.frequency.exponentialRampToValueAtTime(90, t + 0.08);
      og.gain.setValueAtTime(cap ? 0.35 : 0.25, t); og.gain.exponentialRampToValueAtTime(0.001, t + 0.09);
      o.connect(og).connect(ac.destination); o.start(t); o.stop(t + 0.1);
    } catch (e) { /* no audio: ignore */ }
  }

  function parseFen(fen) {
    const m = new Map();
    fen.split(' ')[0].split('/').forEach((row, ri) => {
      let f = 0;
      for (const ch of row) {
        if (/\d/.test(ch)) { f += +ch; continue; }
        m.set(FILES[f] + (8 - ri), (ch === ch.toUpperCase() ? 'w' : 'b') + ch.toUpperCase());
        f++;
      }
    });
    return m;
  }
  const dist = (a, b) => Math.max(Math.abs(a.charCodeAt(0) - b.charCodeAt(0)), Math.abs(+a[1] - +b[1]));

  class ChessBoard {
    constructor(el, opts) {
      this.el = el; this.o = opts || {};
      this.s = { fen: '8/8/8/8/8/8/8/8 w - - 0 1', orient: 'white', last: null, check: false, dests: null, color: null, arrows: [], marks: [], hint: null, badge: null };
      this.cur = new Map(); this.els = new Map(); this.sel = null; this.user = []; this.drag = null; this.hover = null;
      el.chessBoard = this;  // lets the browser tests look inside
      el.classList.add('cb'); el.classList.toggle('nocoords', !prefs.coords);
      el.innerHTML = '<svg class="cb-bg" viewBox="0 0 800 800" aria-hidden="true"></svg><div class="cb-hl"></div><div class="cb-pc"></div><svg class="cb-ov" viewBox="0 0 800 800" aria-hidden="true"></svg>';
      [this.bg, this.hl, this.pc, this.ov] = el.children;
      el.addEventListener('pointerdown', e => this.down(e));
      el.addEventListener('pointermove', e => this.moveP(e));
      el.addEventListener('pointerup', e => this.up(e));
      el.addEventListener('pointercancel', () => this.cancel());
      el.addEventListener('contextmenu', e => e.preventDefault());
      this.drawBg();
    }
    cr(sq) { const f = sq.charCodeAt(0) - 97, r = +sq[1] - 1; return this.s.orient === 'white' ? [f, 7 - r] : [7 - f, r]; }
    tr(sq) { const [c, r] = this.cr(sq); return `translate(${c * 100}%,${r * 100}%)`; }
    sqAt(e) {
      const b = this.el.getBoundingClientRect(), c = Math.floor((e.clientX - b.left) / b.width * 8), r = Math.floor((e.clientY - b.top) / b.height * 8);
      if (c < 0 || c > 7 || r < 0 || r > 7) return null;
      return this.s.orient === 'white' ? FILES[c] + (8 - r) : FILES[7 - c] + (r + 1);
    }
    drawBg() {
      let h = '';
      for (let r = 0; r < 8; r++) for (let c = 0; c < 8; c++) {
        const sq = this.s.orient === 'white' ? FILES[c] + (8 - r) : FILES[7 - c] + (r + 1);
        const light = (sq.charCodeAt(0) - 97 + +sq[1]) % 2 === 0;  // a1 (0 + 1) is dark, h1 (7 + 1) is light
        h += `<rect class="${light ? 'l' : 'd'}" x="${c * 100}" y="${r * 100}" width="100" height="100"/>`;
        if (c === 0) h += `<text class="${light ? 'tl' : 'td'}" x="6" y="${r * 100 + 24}">${sq[1]}</text>`;
        if (r === 7) h += `<text class="${light ? 'tl' : 'td'}" x="${c * 100 + 94}" y="793" text-anchor="end">${sq[0]}</text>`;
      }
      this.bg.innerHTML = h;
    }
    set(s, opt) {
      opt = opt || {};
      const fenCh = s.fen && s.fen !== this.s.fen, orCh = s.orient && s.orient !== this.s.orient;
      Object.assign(this.s, s);
      this.el.dataset.fen = this.s.fen;
      if (fenCh || orCh) { this.sel = null; this.user = []; this.closePicker(); }
      if (orCh) { this.drawBg(); this.pc.innerHTML = ''; this.els = new Map(); this.cur = new Map(); }
      if (fenCh || orCh) this.drawPieces(opt.anim !== false && prefs.anim && !reduced() && !orCh, opt.sound !== false);
      this.el.classList.toggle('movable', !!this.s.dests);
      this.el.style.touchAction = this.s.dests || this.o.onSquare ? 'none' : 'manipulation';
      this.drawHl(); this.drawOv();
    }
    drawPieces(anim, snd) {
      const next = parseFen(this.s.fen), cur = this.cur, els = this.els, out = new Map(), used = new Set();
      const changed = new Set([...cur.keys(), ...next.keys()].filter(sq => cur.get(sq) !== next.get(sq)));
      anim = anim && cur.size > 0 && changed.size <= 4;
      for (const [sq, p] of next) if (cur.get(sq) === p && els.has(sq)) { out.set(sq, els.get(sq)); used.add(sq); }
      for (const [sq, p] of next) {
        if (out.has(sq)) continue;
        let from = null;
        if (anim) {
          let best = 99;
          for (const [o, q] of cur) if (q === p && !used.has(o) && next.get(o) !== q && dist(o, sq) < best) { best = dist(o, sq); from = o; }
        }
        let el;
        if (from) { el = els.get(from); used.add(from); }
        else { el = document.createElement('div'); el.style.transition = 'none'; this.pc.appendChild(el); }
        el.className = 'cb-p ' + p;
        el.style.transform = this.tr(sq);
        if (!from) { void el.offsetWidth; el.style.transition = ''; }
        out.set(sq, el);
      }
      for (const [o, el] of els) if (!used.has(o)) {
        if (anim) { el.classList.add('gone'); setTimeout(() => el.remove(), 160); } else el.remove();
      }
      if (anim && snd && changed.size) sound(next.size < cur.size ? 'capture' : 'move');
      this.cur = next; this.els = out;
    }
    king() { const c = this.s.fen.split(' ')[1]; for (const [sq, p] of this.cur) if (p === c + 'K') return sq; return null; }
    drawHl() {
      const s = this.s, sq = [];
      const add = (q, cls, style) => sq.push(`<div class="cb-h ${cls}" style="transform:${this.tr(q)}${style ? ';' + style : ''}"></div>`);
      if (s.last) s.last.forEach(q => q && add(q, 'last'));
      if (s.check) { const k = this.king(); if (k) add(k, 'check'); }
      if (this.sel) {
        add(this.sel, 'sel');
        ((s.dests && s.dests.get(this.sel)) || []).forEach(q => add(q, 'dest' + (this.cur.has(q) ? ' cap' : '')));
      }
      (s.marks || []).forEach(m => add(m.sq, '', m.fill ? `background:${m.fill};opacity:.55` : `box-shadow:inset 0 0 0 5px ${m.ring}`));
      if (s.hint) add(s.hint, '', 'box-shadow:inset 0 0 0 5px #15781b;background:rgba(21,120,27,.25)');
      if (this.hover && this.drag) add(this.hover, 'hover');
      this.hl.innerHTML = sq.join('');
    }
    xy(sq) { const [c, r] = this.cr(sq); return [c * 100 + 50, r * 100 + 50]; }
    arrow(from, to, color, w) {
      const [x1, y1] = this.xy(from), [x2, y2] = this.xy(to);
      const L = Math.hypot(x2 - x1, y2 - y1) || 1, ux = (x2 - x1) / L, uy = (y2 - y1) / L, hw = w * 1.7, hl = w * 2.2;
      const sx = x1 + ux * 18, sy = y1 + uy * 18, ex = x2 - ux * (hl + 6), ey = y2 - uy * (hl + 6), tx = x2 - ux * 6, ty = y2 - uy * 6;
      return `<g class="cb-arrow" opacity=".82"><line x1="${sx}" y1="${sy}" x2="${ex}" y2="${ey}" stroke="${color}" stroke-width="${w}" stroke-linecap="butt"/>` +
        `<polygon points="${tx},${ty} ${ex - uy * hw},${ey + ux * hw} ${ex + uy * hw},${ey - ux * hw}" fill="${color}"/></g>`;
    }
    drawOv() {
      let h = '';
      (this.s.arrows || []).forEach(a => { if (a.from !== a.to) h += this.arrow(a.from, a.to, a.color || '#15781b', 16); });
      this.user.forEach(u => {
        if (u.from === u.to) { const [x, y] = this.xy(u.from); h += `<circle cx="${x}" cy="${y}" r="44" fill="none" stroke="#15781b" stroke-width="7" opacity=".8"/>`; }
        else h += this.arrow(u.from, u.to, '#15781b', 14);
      });
      const b = this.s.badge;
      if (b && b.sq) {
        const [cx, cy] = this.xy(b.sq), x = cx + 30, y = cy - 30;
        h += `<circle cx="${x}" cy="${y}" r="19" fill="${b.c}" stroke="rgba(0,0,0,.4)" stroke-width="2"/>` +
          `<text x="${x}" y="${y + 7}" text-anchor="middle" font-size="${b.b.length > 1 ? 18 : 21}" font-weight="700" font-family="IBM Plex Mono,monospace" fill="#17120a">${b.b}</text>`;
      }
      this.ov.innerHTML = h;
    }
    isPromotion(f, t) {
      const p = this.cur.get(f);
      return !!p && p[1] === 'P' && t[1] === (p[0] === 'w' ? '8' : '1');
    }
    /* A move: onMove(from, to, dragged, promotion). A pawn reaching the last rank first asks which piece it becomes. */
    attempt(f, t, dragged) {
      if (this.isPromotion(f, t)) this.choosePromotion(f, t, dragged);
      else this.o.onMove && this.o.onMove(f, t, dragged);
    }
    closePicker() { if (this.picker) { this.picker.remove(); this.picker = null; } }
    choosePromotion(f, t, dragged) {
      this.closePicker();
      const color = this.cur.get(f)[0], [c, r] = this.cr(t), dir = r === 0 ? 1 : -1;
      const wrap = document.createElement('div');
      wrap.className = 'cb-promo'; wrap.setAttribute('role', 'dialog'); wrap.setAttribute('aria-label', 'Promote the pawn to');
      const names = { q: 'queen', r: 'rook', b: 'bishop', n: 'knight' };
      let h = '<button type="button" class="x" tabindex="-1" aria-label="Cancel" data-promo=""></button>';
      ['q', 'n', 'r', 'b'].forEach((k, i) => {
        h += `<button type="button" data-promo="${k}" aria-label="${names[k]}" style="left:${c * 12.5}%;top:${(r + dir * i) * 12.5}%;` +
          `background-image:url(pieces/${prefs.set}/${color}${k.toUpperCase()}.svg)"></button>`;
      });
      wrap.innerHTML = h;
      const done = k => { this.closePicker(); if (k) this.o.onMove && this.o.onMove(f, t, dragged, k); };
      wrap.addEventListener('pointerdown', e => e.stopPropagation());
      wrap.addEventListener('pointerup', e => e.stopPropagation());
      wrap.addEventListener('click', e => { const b = e.target.closest('button'); if (b) done(b.dataset.promo); });
      wrap.addEventListener('keydown', e => { if (e.key === 'Escape') done(''); });
      this.el.appendChild(wrap); this.picker = wrap;
      const first = wrap.querySelector('[data-promo="q"]'); if (first) first.focus();
    }
    canMove(f, t) { return !!(this.s.dests && (this.s.dests.get(f) || []).includes(t)); }
    down(e) {
      const sq = this.sqAt(e);
      if (e.button === 2) { this.rs = sq; return; }
      if (e.button !== 0 || !sq) return;
      if (this.user.length) { this.user = []; this.drawOv(); }
      if (this.o.onSquare && !this.s.dests) { this.o.onSquare(sq); return; }
      if (!this.s.dests) return;
      if (this.sel && this.sel !== sq && this.canMove(this.sel, sq)) { const f = this.sel; this.sel = null; this.drawHl(); this.attempt(f, sq, false); return; }
      const p = this.cur.get(sq);
      if (p && p[0] === this.s.color && this.s.dests.has(sq)) {
        const again = this.sel === sq;
        this.sel = sq; this.drawHl();
        this.drag = { sq, el: this.els.get(sq), x: e.clientX, y: e.clientY, moved: false, again };
        try { this.el.setPointerCapture(e.pointerId); } catch (x) { /* ignore */ }
        e.preventDefault();
      } else if (this.sel) { this.sel = null; this.drawHl(); }
    }
    moveP(e) {
      const d = this.drag;
      if (!d || !d.el) return;
      if (!d.moved && Math.hypot(e.clientX - d.x, e.clientY - d.y) < 5) return;
      d.moved = true;
      const b = this.el.getBoundingClientRect(), z = b.width / 8;
      d.el.classList.add('drag');
      const touch = e.pointerType === 'touch', lift = touch ? z * 0.9 : 0;   // a finger would hide the piece
      d.el.style.transform = `translate(${e.clientX - b.left - z / 2}px,${e.clientY - b.top - z / 2 - lift}px) scale(${touch ? 1.3 : 1.08})`;
      const h = this.sqAt({ clientX: e.clientX, clientY: e.clientY - lift });
      if (h !== this.hover) { this.hover = h; this.drawHl(); }
    }
    up(e) {
      if (e.button === 2) {
        const t = this.sqAt(e);
        if (this.rs && t) {
          const i = this.user.findIndex(u => u.from === this.rs && u.to === t);
          if (i >= 0) this.user.splice(i, 1); else this.user.push({ from: this.rs, to: t });
          this.drawOv();
        }
        this.rs = null; return;
      }
      const d = this.drag; this.drag = null; this.hover = null;
      if (!d) return;
      if (d.moved) {
        d.el.classList.remove('drag');
        const t = this.sqAt({ clientX: e.clientX, clientY: e.clientY - (e.pointerType === 'touch' ? this.el.getBoundingClientRect().width / 8 * 0.9 : 0) });
        if (t && t !== d.sq && this.canMove(d.sq, t)) {
          if (this.isPromotion(d.sq, t)) { d.el.style.transform = this.tr(d.sq); this.sel = null; this.drawHl(); this.attempt(d.sq, t, true); return; }
          d.el.style.transition = 'none'; d.el.style.transform = this.tr(t); void d.el.offsetWidth; d.el.style.transition = '';
          this.sel = null; this.drawHl(); this.attempt(d.sq, t, true); return;
        }
        d.el.style.transform = this.tr(d.sq);
        this.drawHl();
      } else if (d.again) { this.sel = null; this.drawHl(); }
    }
    cancel() { const d = this.drag; this.drag = null; this.hover = null; if (d && d.el) { d.el.classList.remove('drag'); d.el.style.transform = this.tr(d.sq); } this.drawHl(); }
  }

  window.ChessBoard = ChessBoard;
  window.BoardPrefs = {
    prefs, THEMES, SETS,
    save(p) { Object.assign(prefs, p); try { localStorage.setItem(KEY, JSON.stringify(prefs)); } catch (e) { /* ignore */ } applyPrefs(); },
    sound,
  };
})();
