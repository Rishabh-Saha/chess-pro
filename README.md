# Chess game review

A Lichess / Chess.com-style Game Review for one player's rapid and blitz games, powered by Stockfish and hosted on GitHub Pages. Free: no AI, no paid services, no server of your own.

Live site: <https://rishabh-saha.github.io/chess-pro/>

Every 15 minutes a GitHub Actions job fetches new games from Chess.com, analyses them with Stockfish, explains the mistakes in plain language, looks for the habits behind them, commits the results, and sends a push notification. The site is a static page that reads those files.

## Architecture

```mermaid
flowchart TB
  CC["Chess.com public API<br/>games, clocks, ratings"]
  BK["data/book.json<br/>Lichess opening names"]

  RV["review.py<br/>fetch new games"]
  SF["Stockfish<br/>depth 14, top 2 moves;<br/>re-check at depth 18"]
  CO["coach.py<br/>grades, move notes,<br/>verdict, puzzles"]

  GJ["docs/g/*.json<br/>one review per game"]
  IJ["docs/index.json<br/>docs/lessons.json"]
  SG["signals.py<br/>danger-signal model"]
  SJ["docs/signals.json"]

  NF["notify.py"]
  NT["ntfy.sh"]
  PH["Push notification<br/>on your phone"]

  PA["GitHub Pages<br/>index.html, board.js,<br/>chess.js, pieces/"]
  BR["Your browser<br/>Review, Patterns,<br/>Openings, Practice"]
  LS[("localStorage<br/>practice progress,<br/>board settings")]

  CC -->|"new games"| RV
  RV <-->|"positions, evals, lines"| SF
  RV -->|"raw review"| CO
  BK --> CO
  CO --> GJ
  CO --> IJ
  GJ --> SG
  SG --> SJ
  IJ --> NF
  NF --> NT
  NT --> PH
  GJ --> PA
  IJ --> PA
  SJ --> PA
  PA --> BR
  BR <--> LS

  classDef ext fill:#eceff1,stroke:#607d8b,color:#1b1f23
  classDef job fill:#e3f2fd,stroke:#1e88e5,color:#1b1f23
  classDef data fill:#fff8e1,stroke:#c48d2c,color:#1b1f23
  classDef web fill:#e8f5e9,stroke:#43a047,color:#1b1f23
  class CC,BK,NT,PH ext
  class RV,SF,CO,SG,NF job
  class GJ,IJ,SJ data
  class PA,BR,LS web
```

Blue boxes run inside the GitHub Actions job (`refresh.yml`, every 15 minutes, not from 2am to 10am New York time). Amber boxes are the data files committed to `docs/`. Green boxes are the website. Grey boxes are outside services and inputs. `notify.py` compares `index.json` with the copy saved before the run to find new games.

| Part | What it does |
|---|---|
| `review.py` | Fetches up to 200 rapid and blitz games (Chess.com API, newest first) and runs Stockfish on every move: depth 14 with the top two moves, then a depth-18 re-check with the top three whenever a move looks like a mistake. Stores evals, 14-move engine lines, clocks and time per move, one file per game. Reuses a saved review only if it is the current `VERSION` and was analysed at least as deeply as requested; it checks every game before writing anything and never deletes reviews it did not replace (see "Saved reviews are protected" below). |
| `coach.py` | Works only from the stored engine lines, so it needs no engine and re-runs on every game every refresh. Grades moves with Lichess's formulas, writes a note for every move, finds the tactic behind each mistake, builds the game summary and comment, and creates the practice puzzles. |
| `signals.py` | Fits the "danger signals" model on the stored games and writes `docs/signals.json`, including the spot-the-danger positions. Keeps a month-by-month history as old games roll out of the latest 200. With too little data, or if fitting fails, it writes a valid file that says so instead of crashing. |
| `notify.py` | Compares `index.json` before and after the run and sends one ntfy push per new game: up to three per run, plus one summary message if there are more. |
| `build_book.py` | Builds `data/book.json` from the Lichess chess-openings dataset. Run by hand when you want a newer list. |
| `docs/index.html` | The whole interface: four pages, the charts and the practice modes. Plain JavaScript, no build step. |
| `docs/board.js` | The chess board: piece sets, themes, drag and drop, arrows, sounds, and the promotion picker (queen, knight, rook, bishop). |
| `docs/vendor/chess.js` | [chess.js](https://github.com/jhlywa/chess.js) (BSD-2-Clause), used for legal moves on the practice and retry boards. |
| `.github/workflows/refresh.yml` | The schedule, the quiet hours, and the steps below. |
| `.github/workflows/tests.yml` | The quick checks (Python and browser tests, no Stockfish): on pull requests and on pushes that change code, tests or the page. |
| `tests/` | Unit tests for `review.py`, `coach.py` and `signals.py`; `tests/fixtures/` holds three saved reviews they run on; `tests/e2e/` holds the Playwright browser tests. |

## What one refresh run does

```mermaid
flowchart TD
  A["Trigger: every 15 min, or Run workflow"] --> B{"Scheduled run between<br/>2am and 10am New York?"}
  B -->|yes| Z["Skip the run"]
  B -->|no| C["Install Stockfish and packages;<br/>keep a copy of index.json"]
  C --> D["review.py: fetch up to 200 rapid and blitz games.<br/>Reuse saved reviews; run Stockfish on new games,<br/>newest first, and stop starting games after 35 min"]
  D --> E["coach.py annotates every game;<br/>files are rewritten only where content changed"]
  E --> F["signals.py refits the model"]
  F --> G{"Anything changed?"}
  G -->|yes| H["Commit docs/ and push;<br/>GitHub Pages redeploys"]
  G -->|no| J
  H --> J["notify.py: one push per new game, if any"]

  classDef step fill:#e3f2fd,stroke:#1e88e5,color:#1b1f23
  classDef ask fill:#fff8e1,stroke:#c48d2c,color:#1b1f23
  classDef stop fill:#eceff1,stroke:#607d8b,color:#1b1f23
  class A,C,D,E,F,H,J step
  class B,G ask
  class Z stop
```

Measured on four cores locally, a game takes about 45 seconds. A run with a few new games therefore finishes in a few minutes. The first backfill of 200 games needs several runs, because each run stops starting new games after 35 minutes and the next one carries on. Runs are serialised (`concurrency`), so two never overlap.

## The page

- **Summary at the top of each game:** the result and how it ended, both players with rating, your rating change and accuracy, a short comment on how the game went, and counts of your best, excellent, mistake, blunder and miss moves. Click a count to step through those moves, or "Show the turning point" to jump to the move that decided the game.
- **Game review:** board with eval bar and graph, the better move as an arrow, clocks, a grade for every move (great, best, excellent, good, inaccuracy, mistake, blunder, plus book and miss), a note on every move, the time spent on each move, where the game left opening theory, and "Find the better move yourself". Keys: left and right arrows, Home and End, N and P for the next and previous key moment.
- **Your danger signals** (top of the patterns page): a small model trained on your own moves that finds the situations in which *you* make more mistakes than in similar positions, such as right after your opponent's mistake or with a piece already loose. Each comes with how much it raises your mistake chance, a likely range, a habit to build, examples and a month-by-month trend.
- **Your patterns:** your mistakes grouped by cause, each with a habit to build and examples; mistakes and accuracy by game phase; what differed in mistakes with no tactic; mistake rate by time spent and by clock left.
- **Openings:** your first moves as White and replies as Black with results, results by opening, and the positions where you leave theory, with the book moves you could have played.
- **Practice:** positions from your own mistakes where one move clearly stood out. Spaced repetition (1, 3, 7, 21, 60 days). A focus menu narrows them to positions where your danger signals were present. A wrong move is shown and then taken back; a right one stays, and after the engine's top move the engine's reply is played. When a pawn reaches the last rank a picker asks for queen, knight, rook or bishop, and the answer must match the whole move: a queen does not count as a knight promotion.
- **Spot the danger** (in Practice): positions from your games just after your opponent moved; click every piece of yours that is loose (undefended and attacked, or attacked by a cheaper piece), or say nothing is.
- **Board:** classic open-licensed piece sets (cburnett and Merida, see `docs/pieces/README.md`), four colour themes, sliding moves, drag and drop or click-click with legal-move dots, check highlight, right-drag arrows and right-click circles, and short synthesised move sounds. The Board button opens the settings.
- The All / Rapid / Blitz switch filters every page: the open game stays if it fits, otherwise the newest matching game opens, and if none match the page says so. The danger-signal model is the exception: it always uses all rapid and blitz games, and the page says so. `?g=<game id>` opens a game and `?view=patterns`, `openings` or `practice` opens a page; the notifications link to games this way.

Practice progress and board settings live in your browser's localStorage (`chess-review-practice-v1`, `chess-review-spot-v1`, `chess-review-board-v1`). Nothing is sent anywhere, and they are not shared between devices.

## Data files

| File | Written by | Contents |
|---|---|---|
| `docs/g/<game id>.json` | `review.py`, then `coach.py` | One game, about 28 KB: every move with eval, grade, engine lines, clocks, time spent and notes, plus accuracy, the game verdict and opening info. Loaded when you open the game. |
| `docs/index.json` | `review.py` + `coach.py` | A summary of each game (for the list, patterns and openings pages) and all practice puzzles. Loaded first, about 0.5 MB. |
| `docs/lessons.json` | `review.py` | The habit title and advice for each mistake cause. |
| `docs/signals.json` | `signals.py` | Danger signals with ranges, examples, tagged practice positions, spot-the-danger positions, and the month-by-month history. |
| `data/book.json` | `build_book.py` | Opening positions and names, used by `coach.py`. Not served by the site. |

## Set up

1. Create a GitHub repository and push this folder to it.
2. Repository Settings, Pages: deploy from branch `main`, folder `/docs`.
3. Repository Settings, Actions, General: workflow permissions "Read and write" (the workflow also asks for `contents: write` itself).
4. Actions tab, "Refresh game reviews", Run workflow.
5. For push notifications, install the ntfy app and subscribe to the topic named in `refresh.yml`. To make it private, add a repository secret `NTFY_TOPIC` with a topic of your choosing; the workflow uses it instead and you subscribe to that.

Pages on a private repository needs a paid GitHub plan. On a free plan the repository and the page are public. Chess.com games are public already.

GitHub pauses scheduled workflows after 60 days without repository activity. The bot's own commits count, so it keeps running while you play; after a long break, re-enable it from the Actions tab.

## Change the player or the schedule

- Player: `CHESS_USER` in `.github/workflows/refresh.yml`.
- Schedule and quiet hours: the `cron` line and the "Quiet hours" step in the same file. The quiet-hours step uses New York time, so it follows daylight saving; manual runs ignore it.
- Number of games kept: `--max-games` in the same file. `--time-budget` stops a run from starting new games after that many minutes; the rest wait for the next run.
- Engine: the runner installs Stockfish from the Ubuntu package. The engine name is stored with each game and shown in the page footer. To use another build, set `STOCKFISH` in the workflow.

## Run it locally

```
pip install -r requirements.txt
# install Stockfish (apt install stockfish, brew install stockfish) or set STOCKFISH=/path/to/stockfish
python review.py --user BongVoyage --max-games 200 --out docs
python signals.py --out docs
python -m http.server -d docs 8000
python -m unittest discover tests
```

Use `--pgn file.pgn` to review a local PGN file instead of fetching from Chess.com. Use `--reannotate` to redo the notes, grades and statistics of every saved review from its saved engine lines, with no network and no engine (this is also what every refresh does for old games). Run the tests with `python -m unittest discover tests`; for the browser tests run `npm i playwright && npx playwright install chromium`, then `python tests/e2e/build_site.py /tmp/site && node tests/e2e/run.mjs /tmp/site`. For a faster first run on a machine with several cores, start one process per core with `--threads 1 --shard K/N` (K = 0 to N-1), then run once more without `--shard` to write `index.json`. If you change grading or explanation logic in `review.py`, bump its `VERSION` so saved games are re-analysed; changes in `coach.py` need no engine time and apply to old games on the next run.

## Saved reviews are protected

- **Imports:** a PGN without a `Link` header gets a stable id made from its players, date, time control, result and moves, so importing it twice gives one file. Games that cannot be reviewed (unreadable, no moves, a custom start position or variant, or the player did not play) are skipped with the reason printed. If nothing usable comes in, nothing is changed and the command exits with an error.
- **Retention:** only an automatic fetch prunes, and only the player's own reviews that fell out of the latest 200. An empty or failed fetch deletes nothing. Games imported from a PGN carry `"source": "import"` and are never pruned. Another player's reviews are left alone and not listed.
- **Reuse:** a saved review is reused only if it is the current `VERSION` and was analysed at least as deeply as requested (a higher `--depth` re-analyses). If the player changes, the engine lines are kept and the other side is shown; only the top-three alternatives for the new player's mistakes are computed again. The danger-signal history is dropped when the player changes.

## Notes on the numbers

- Grades use Lichess's cutoffs on win-chance points lost: 5 inaccuracy, 10 mistake, 15 blunder. Accuracy is a port of Lichess's formula (a volatility-weighted mean averaged with a harmonic mean); `tests/test_coach.py` checks it against Lichess's own test cases. Numbers differ from Chess.com's Game Review, which uses its own model.
- "Great" means the only good move: the second-best move loses at least 15 win-chance points (checked at depth 18). Captures, check evasions and moving an attacked piece away don't count.
- A "Miss" is a mistake or blunder made right after your opponent erred while you were clearly better.
- Bullet and daily games are skipped. Clock data comes from Chess.com's PGN `[%clk]` tags.
- **Engine lines are not always "the best".** A spot check of 40 positions from these games at depth 28: the stored answer to every practice puzzle (20 of 20) matched, and in random positions the stored top move matched in 16 of 20, the other four being within about 1 win-chance point. The line after the first two or three moves often differs from a deeper search, so read it as one plausible continuation. Several moves are often about equally good, which is why "Find the better move" accepts any move within 5 win-chance points of the best. This was a one-off check, not something the pipeline runs.

## Coaching notes (no AI, no cost)

`coach.py` reads the engine lines already stored in each game file.

- Mistakes get a note only when the position proves it: hanging pieces, ignored threats, pieces left undefended, forks, pins, back-rank and other mates, missed captures, forks, wins and mates, miscounted exchanges, and thrown-away advantages.
- Material claims are counted to the last quiet move of the engine line, captures and recaptures included. A note says "wins" only when the line ends ahead, describes an even trade as a trade, says a piece "cannot move" only when it has no legal move, and names a square for a target only when the piece stands there at that point.
- Mistakes with no tactic get a comparison of the played line and the better line: castling, development, king safety, pawn structure, piece activity. These are differences, not proven causes, and the page says so.
- The summary comment is built from the win-chance curve: the move that swung the game most (theirs if you won, yours if you lost), named with the note for that move or, when no tactic was found, how the evaluation moved and what the engine line wins afterwards, plus a comeback, a clean game, a finish by checkmate or a lost-on-time-while-ahead when those happened.
- Your rating change is this game's Chess.com rating minus the one after your previous game in the same time control (Chess.com reports ratings after the game).
- Every other move gets short facts: develops, castles, captures, recaptures, attacks, defends, blocks, passed-pawn pushes, rooks on open files.

`data/book.json` (opening positions from the Lichess chess-openings dataset, CC0) powers the "Book move" label and the Openings page; rebuild it with `python build_book.py`.

## Danger signals: how the model works

- Data: every one of your non-book moves in a position that was still undecided (evaluation within ±5). Outcome: was the move a mistake or blunder.
- Model: a logistic regression with a small ridge penalty. Controls, so hard positions are compared with hard positions: your winning chances before the move (in bands), the number of legal moves, opening or endgame, being in check, blitz or rapid. Signals: time spent (under 3 s, 30 s or more), clock under 15%, your opponent just captured, a piece of yours newly or already loose, queen or pawn move, capture, check, 2+ points ahead, right after your own or your opponent's mistake, the game after a loss within 30 minutes, fourth game or later in a row.
- Effect: your mistake chance on the moves with a signal, divided by the model's estimate for the same moves without it. Likely range: the middle 95% of 300 re-fits on games drawn at random with replacement. Clear at 1.3× or more with the whole range above 1.0×.
- These are patterns, not proven causes. With about 200 games, effects under about 1.3× are not reliable.
- The model is only fitted with at least 8 games, 150 undecided moves, and 10 mistakes and 10 good moves. Below that, or if fitting fails, `signals.json` has `status.state` of `insufficient` or `unavailable` with a message, the page shows it, and a failed fit keeps the last good results.

## Credits and licences

- Piece sets `cburnett` (Colin M.L. Burnett) and `merida` (Armando Hernandez Marroquin): GPLv2+, as distributed with [Lichess](https://github.com/lichess-org/lila). See `docs/pieces/README.md`.
- [chess.js](https://github.com/jhlywa/chess.js) 1.4.0 by Jeff Hlywa: BSD-2-Clause, `docs/vendor/chess.js.LICENSE`.
- Opening names: [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings), CC0.
- Fonts (IBM Plex, Bricolage Grotesque) are loaded from Google Fonts by the page and fall back to system fonts.
- Games and ratings come from Chess.com's public API.
