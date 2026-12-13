/* Everything kept in the browser. The practice and board keys are the ones earlier versions used, so saved progress carries over. */
const rd = (k, d) => { try { const v = JSON.parse(localStorage.getItem(k)); return v == null ? d : v; } catch (e) { return d; } };
const wr = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* storage unavailable: ignore */ } };

export const PKEY = 'chess-review-practice-v1';   // spaced-repetition boxes for "find the move"
export const SKEY = 'chess-review-spot-v1';       // results for "spot the danger"
export const UKEY = 'chess-review-ui-v1';         // review mode, session length, ...

export const pstore = () => rd(PKEY, {});
export const psave = st => wr(PKEY, st);
export const sstore = () => rd(SKEY, {});
export const ssave = st => wr(SKEY, st);

const UDEF = { mode: 'guided', plen: 10 };
export const ui = {
  get() { return Object.assign({}, UDEF, rd(UKEY, {})); },
  set(p) { wr(UKEY, Object.assign(ui.get(), p)); },
};
