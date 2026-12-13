# Chess game review

A Lichess / Chess.com-style Game Review for one player's rapid and blitz games, powered by Stockfish and hosted on GitHub Pages. Free: no AI, no paid services.

- `review.py` fetches the player's latest rapid and blitz games (up to 200) from the public Chess.com API and runs Stockfish on every move: depth 14 with the top two moves, and a re-check at depth 18 with the top three moves whenever a move looks like a mistake. It stores evals, 14-move engine lines, clock times and time spent per move, and writes one file per game.
- `coach.py` grades and explains the moves without the engine (see below) and builds the summaries for the patterns, openings and practice pages.
- `signals.py` fits the danger-signal model on the stored games (numpy, a few seconds, no engine) and writes `docs/signals.json`, including the spot-the-danger positions and a month-by-month history that is kept as old games roll out.
- `docs/index.html` is the page. It reads `docs/index.json`, then `docs/g/<game id>.json` for the game you open. No build step.
- `.github/workflows/refresh.yml` runs `review.py` every 15 minutes (not from 2am to 10am US Eastern), commits `docs/`, and sends a push notification through ntfy.sh for each new game. GitHub Pages serves `docs/`.

## The page

- **Summary at the top of each game:** the result and how it ended, both players with rating, your rating change and accuracy, a short comment on how the game went, and counts of your best, excellent, mistake, blunder and miss moves. Click a count to step through those moves, or "Show the turning point" to jump to the move that decided the game.
- **Game review:** board with eval bar and graph, the better move as an arrow, clocks, a grade for every move (great, best, excellent, good, inaccuracy, mistake, blunder, plus book and miss), a note on every move, the time spent on each move, where the game left opening theory, and "Find the better move yourself".
- **Your danger signals** (top of the patterns page): a small model trained on your own moves that finds the situations in which *you* make more mistakes than in similar positions, such as right after your opponent's mistake or with a piece already loose. Each comes with how much it raises your mistake chance, a likely range, a habit to build, examples and a month-by-month trend.
- **Your patterns:** your mistakes grouped by cause, each with a habit to build and examples; mistakes and accuracy by game phase; what differed in mistakes with no tactic; mistake rate by time spent and by clock left.
- **Openings:** your first moves as White and replies as Black with results, results by opening, and the positions where you leave theory, with the book moves you could have played.
- **Practice:** positions from your own mistakes where one move clearly stood out. Spaced repetition (1, 3, 7, 21, 60 days), saved in the browser. A focus menu narrows them to positions where your danger signals were present.
- **Spot the danger** (in Practice): positions from your games just after your opponent moved; click every piece of yours that is loose (undefended and attacked, or attacked by a cheaper piece), or say nothing is.
- The All / Rapid / Blitz switch filters every page.
- **Board:** classic open-licensed piece sets (cburnett and Merida, see `docs/pieces/README.md`), four colour themes, sliding moves, drag and drop or click-click with legal-move dots (legal moves from the bundled chess.js), check highlight, right-drag arrows and right-click circles, and short synthesised move sounds. The Board button opens the settings, saved in the browser.

## Set up

1. Create a GitHub repository and push this folder to it.
2. Repository Settings, Pages: deploy from branch `main`, folder `/docs`.
3. Repository Settings, Actions, General: workflow permissions "Read and write".
4. Actions tab, "Refresh game reviews", Run workflow.

Pages on a private repository needs a paid GitHub plan. On a free plan the repository and the page are public. Chess.com games are public already.

## Change the player or the schedule

- Player: `CHESS_USER` in `.github/workflows/refresh.yml`.
- Schedule and quiet hours: the `cron` line and the "Quiet hours" step in the same file.
- Number of games kept: `--max-games` in the same file. `--time-budget` stops a run from starting new games after that many minutes; the rest wait for the next run.

## Run it locally

```
pip install -r requirements.txt
# install Stockfish (apt install stockfish, brew install stockfish) or set STOCKFISH=/path/to/stockfish
python review.py --user BongVoyage --max-games 200 --out docs
python -m http.server -d docs 8000
python -m unittest discover tests
```

Use `--pgn file.pgn` to review a local PGN file instead of fetching from Chess.com. For a faster first run on a machine with several cores, start one process per core with `--threads 1 --shard K/N` (K = 0 to N-1), then run once more without `--shard` to write `index.json`.

## Notes on the numbers

- Grades use Lichess's cutoffs on win-chance points lost: 5 inaccuracy, 10 mistake, 15 blunder. Accuracy is a port of Lichess's formula (a volatility-weighted mean averaged with a harmonic mean); `tests/test_coach.py` checks it against Lichess's own test cases. Numbers differ from Chess.com's Game Review, which uses its own model.
- "Great" means the only good move: the second-best move loses at least 15 win-chance points (checked at depth 18). Captures, check evasions and moving an attacked piece away don't count.
- A "Miss" is a mistake or blunder made right after your opponent erred while you were clearly better.
- Bullet and daily games are skipped. Clock data comes from Chess.com's PGN `[%clk]` tags.

## Coaching notes (no AI, no cost)

`coach.py` reads the engine lines already stored in each game file. It runs on every game on every refresh (no engine time), so improving its rules updates old games too.

- Mistakes get a note only when the position proves it: hanging pieces, ignored threats, pieces left undefended, forks, pins, back-rank and other mates, missed captures, forks, wins and mates, miscounted exchanges, and thrown-away advantages.
- Mistakes with no tactic get a comparison of the played line and the better line: castling, development, king safety, pawn structure, piece activity. These are differences, not proven causes, and the page says so.
- The summary comment is built from the win-chance curve: the move that swung the game most (theirs if you won, yours if you lost), named with the note for that move, plus a comeback, a clean game, a finish by checkmate or a lost-on-time-while-ahead when those happened.
- Your rating change is this game's Chess.com rating minus the one after your previous game in the same time control (Chess.com reports ratings after the game).
- Every other move gets short facts: develops, castles, captures, recaptures, attacks, defends, blocks, passed-pawn pushes, rooks on open files.

`data/book.json` (opening positions from the Lichess chess-openings dataset, CC0) powers the "Book move" label and the Openings page; rebuild it with `python build_book.py`.

## Danger signals: how the model works

- Data: every one of your non-book moves in a position that was still undecided (evaluation within ±5). Outcome: was the move a mistake or blunder.
- Model: a logistic regression with a small ridge penalty. Controls, so hard positions are compared with hard positions: your winning chances before the move (in bands), the number of legal moves, opening or endgame, being in check, blitz or rapid. Signals: time spent (under 3 s, 30 s or more), clock under 15%, your opponent just captured, a piece of yours newly or already loose, queen or pawn move, capture, check, 2+ points ahead, right after your own or your opponent's mistake, the game after a loss within 30 minutes, fourth game or later in a row.
- Effect: your mistake chance on the moves with a signal, divided by the model's estimate for the same moves without it. Likely range: the middle 95% of 300 re-fits on games drawn at random with replacement. Clear at 1.3× or more with the whole range above 1.0×.
- These are patterns, not proven causes. With about 200 games, effects under about 1.3× are not reliable.
