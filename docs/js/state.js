/* One shared, mutable state object. Every module reads and writes it, so the pages stay in step. */
export const S = {
  IDX: null, LES: {}, SIG: null, NB: null,   // index.json, lessons.json, signals.json, notebook.json
  list: [], tcf: 'all',                // games for the chosen time control
  gid: null, G: null, ply: 0, flip: false,
  puz: null,                           // "find the better move" exercise on the review board
  view: 'review',
  filt: new Set(['blunder', 'mistake', 'brilliant', 'fork']),
  cache: new Map(),                    // loaded game files
  ChessJS: null, MB: null,
  mode: 'guided',                      // 'guided' shows the answer, 'learn' hides it until you try
  revealed: new Set(),                 // moments already unlocked in learn mode ("gameId:ply")
  tab: 'moves',                        // right-hand panel tab
  gf: { q: '', res: 'all', col: 'all' }, // games list filters
  fn: {},                              // functions other modules register (avoids import cycles)
};
