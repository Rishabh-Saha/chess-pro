# Handoff notes for Claude Code

Context: Rishabh (Chess.com user BongVoyage) wanted a Game Review that is ready after every game, using Stockfish, with no manual steps. A prototype was built in a Claude chat and published there as a private artifact. This repo is the same project moved to GitHub so it can be hosted and refreshed automatically.

## What exists and works

- `review.py`: tested end to end. It produced the 25 games in `docs/games.json` (406 explained moves) with Stockfish 11.
- `docs/index.html`: tested in a headless viewer. It renders the board, eval bar and graph, graded moves, arrows, and the explanation panel.
- `.github/workflows/refresh.yml`: written but NOT yet run. Treat it as untested.

## Your job

1. `git init`, commit everything, create a GitHub repository (suggest the name `chess-game-review`), and push. Ask Rishabh before choosing public or private: Pages on a private repository needs a paid plan.
2. Enable GitHub Pages from branch `main`, folder `/docs`, and set Actions workflow permissions to "Read and write".
3. Run the "Refresh game reviews" workflow once with workflow_dispatch and watch it. Likely trouble spots:
   - `apt-get install stockfish` installs a newer Stockfish than the 11 used for the existing data. `review.py` should still work. If `engine.configure` or `root_moves` errors on that version, fix it.
   - The commit step needs "Read and write" permissions.
   - Runtime: about 50 seconds per new game locally at depth 14 with deep re-checks. A run with only a few new games should be a few minutes.
4. Open the Pages URL and confirm the first game loads, the board puts the player at the bottom for both colours, and a flagged move shows the explanation panel.
5. Report the live URL and the schedule to Rishabh. The default is hourly. He has not chosen a cadence yet, so ask him whether he wants hourly, every 3 hours or nightly, then edit the `cron` line.

## Design decisions to keep

- The board always shows the player at the bottom. There is deliberately no flip button.
- Explanations are generated only from engine lines (missed mate, mate allowed, material after the exchanges, a piece left to be captured with no recapture, a pawn push instead of developing). If none apply the text says no single tactic stands out. Do not add speculative positional claims.
- Material is counted at the last quiet point of an engine line, never in the middle of an exchange. Keep that.
- `VERSION` in `review.py` controls reuse of saved games. Bump it when grading or explanation logic changes so old entries are recomputed.
- The page cannot call Chess.com directly in the Claude artifact sandbox, which is why analysis runs offline in `review.py`. On GitHub Pages that restriction does not apply, so live fetching in the browser is possible later, but Stockfish would then have to run in the browser. Not needed now.

## Known limits

- Accuracy and grades follow Lichess's formulas, not Chess.com's.
- Only games from the last archives are fetched, newest first, bullet skipped, capped by `--max-games`.
- The page has no fonts bundled. It loads IBM Plex and Bricolage Grotesque from Google Fonts and falls back to system fonts.
