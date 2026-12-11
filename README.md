# Chess game review

A Chess.com-style Game Review for one player, powered by Stockfish and hosted on GitHub Pages.

- `review.py` fetches the player's latest games from the public Chess.com API, runs Stockfish on every move, grades each move (best, excellent, good, inaccuracy, mistake, blunder), computes accuracy per side, and for suspicious moves re-checks at depth 20 and writes a plain-language reason plus the better line and the line played.
- `docs/index.html` is the review page: board (you are always at the bottom), eval bar and graph, graded move list, better-move arrow, accuracy, key mistakes, game picker. It reads `docs/games.json` and has no build step.
- `.github/workflows/refresh.yml` runs `review.py` on a schedule, commits the updated `docs/games.json`, and GitHub Pages serves `docs/`.

## Set up

1. Create a GitHub repository and push this folder to it.
2. Repository Settings, Pages: deploy from branch `main`, folder `/docs`.
3. Repository Settings, Actions, General: workflow permissions "Read and write".
4. Actions tab, "Refresh game reviews", Run workflow. The first run reuses the reviews already in `docs/games.json` and only analyses new games.

Pages on a private repository needs a paid GitHub plan. On a free plan the repository and the page are public. Chess.com games are public already.

## Change the player or the schedule

- Player: `CHESS_USER` in `.github/workflows/refresh.yml`.
- Schedule: the `cron` line in the same file.
- Number of games kept: `--max-games` in the same file.

## Run it locally

```
pip install -r requirements.txt
# install Stockfish (apt install stockfish, brew install stockfish) or set STOCKFISH=/path/to/stockfish
python review.py --user BongVoyage --max-games 25 --out docs
python -m http.server -d docs 8000
```

Use `--pgn file.pgn` to review a local PGN file instead of fetching from Chess.com.

## Notes on the numbers

- Grades and accuracy use Lichess's win-chance formulas, so they differ from Chess.com's Game Review.
- Games reviewed before the move to GitHub were analysed with Stockfish 11. New games use whichever Stockfish version the runner installs. Evaluations differ slightly between versions.
- Bullet games are skipped.

## Coaching notes (no AI, no cost)

`coach.py` turns the engine lines already stored in `games.json` into plain-language notes. A note is written only when the position proves it: hanging pieces, ignored threats, forks, pins, back-rank mates, missed captures, forks and mates, miscounted exchanges, and thrown-away advantages. Anything else is labelled as a positional slip and falls back to the engine text. It runs on every game on every refresh (no extra engine time), so improving the rules in `coach.py` updates old games too.

The page's "Your patterns" tab groups all mistakes by cause, with one habit to practise for each, and "Find the better move yourself" lets you retry a mistake on the board.

`data/book.json` (opening positions from the Lichess chess-openings dataset, CC0) powers the "Book move" label; rebuild it with `python build_book.py`. A "Miss" is a mistake or blunder made right after your opponent erred while you were clearly better. A mistake that hangs a piece worth 3 or more is upgraded to a blunder (the original grade is kept in `cls0`).
