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
  NB["notebook.py<br/>repeated opening positions,<br/>lines and learnings"]
  NJ["docs/notebook.json"]

  NF["notify.py"]
  NT["ntfy.sh"]
  PH["Push notification<br/>on your phone"]

  PA["GitHub Pages<br/>index.html, css/, js/,<br/>board.js, chess.js, pieces/"]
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
  GJ --> NB
  NB --> NJ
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
| `notebook.py` | Builds the opening notebook from the stored games and writes `docs/notebook.json`: your record against each opening you play or meet, the positions in your first 12 moves that you reached more than once (with the move you keep choosing, what the engine preferred and what it cost), a few plain sentences per opening, and the costly positions as practice drills. Needs no engine. |
| `ensure_pages.py` | After every refresh, waits for the GitHub Pages deployment of the latest commit and re-runs it if it failed (up to twice). A Pages deployment sometimes fails on GitHub's side, and no later run would retry it, because later runs find nothing new to commit. Needs the workflow's `actions: write` permission; never fails the run. |
| `notify.py` | Compares `index.json` before and after the run and sends one ntfy push per new game: up to three per run, plus one summary message if there are more. It first waits (up to 7 minutes) until the published site lists those games, because GitHub Pages deploys a minute or so after the push, and a tap on an earlier notification would open a site without the game. |
| `build_book.py` | Builds `data/book.json` from the Lichess chess-openings dataset. Run by hand when you want a newer list. |
| `docs/index.html` | The whole interface: four pages, the charts and the practice modes. Plain JavaScript, no build step. The page background is set inline and the Google Fonts stylesheet loads without blocking, so a slow or unreachable font host cannot leave a blank white page. |
| `docs/board.js` | The chess board: piece sets, themes, drag and drop, arrows, sounds, and the promotion picker (queen, knight, rook, bishop). |
| `docs/vendor/chess.js` | [chess.js](https://github.com/jhlywa/chess.js) (BSD-2-Clause), used for legal moves on the practice and retry boards. |
| `.github/workflows/refresh.yml` | The schedule, the quiet hours, and the steps below. |
| `.github/workflows/tests.yml` | The quick checks (Python and browser tests, no Stockfish): on pull requests and on pushes that change code, tests or the page. |
| `tests/` | Unit tests for `review.py`, `coach.py`, `signals.py`, `notebook.py`, `notify.py` and `ensure_pages.py`; `tests/fixtures/` holds three saved reviews they run on; `tests/e2e/` holds the Playwright browser tests. |

## What one refresh run does

```mermaid
flowchart TD
  A["Trigger: every 15 min, or Run workflow"] --> B{"Scheduled run between<br/>2am and 10am New York?"}
  B -->|yes| Z["Skip the run"]
  B -->|no| C["Install Stockfish and packages;<br/>keep a copy of index.json"]
  C --> D["review.py: fetch up to 200 rapid and blitz games.<br/>Reuse saved reviews; run Stockfish on new games,<br/>newest first, and stop starting games after 35 min"]
  D --> E["coach.py annotates every game;<br/>files are rewritten only where content changed"]
  E --> F["signals.py refits the model;<br/>notebook.py rebuilds the opening notebook"]
  F --> G{"Anything changed?"}
  G -->|yes| H["Commit docs/ and push (rebased onto anything<br/>pushed meanwhile); GitHub Pages redeploys"]
  G -->|no| K
  H --> K["ensure_pages.py: waits for the Pages deployment<br/>and re-runs it if it failed"]
  K --> J["notify.py: waits until the site lists the game,<br/>then one push per new game, if any"]

  classDef step fill:#e3f2fd,stroke:#1e88e5,color:#1b1f23
  classDef ask fill:#fff8e1,stroke:#c48d2c,color:#1b1f23
  classDef stop fill:#eceff1,stroke:#607d8b,color:#1b1f23
  class A,C,D,E,F,H,J,K step
  class B,G ask
  class Z stop
```

Measured on four cores locally, a game takes about 45 seconds. A run with a few new games therefore finishes in a few minutes. The first backfill of 200 games needs several runs, because each run stops starting new games after 35 minutes and the next one carries on. Runs are serialised (`concurrency`), so two never overlap.

## The page

Chess Pro is one page with four destinations: **Review**, **Patterns**, **Openings** and **Practice**. On a wide screen they are tabs in a 60px header with the All / Rapid / Blitz switch on the right. On a phone the header shrinks to the name, a time-control menu and settings, and the four destinations move to a bottom bar. The browser's back and forward buttons move between pages, and `?g=<game id>` and `?view=patterns`, `openings` or `practice` open a game or a page (the notifications link to games this way). If a link names a game the site does not have yet, the page says so, shows your latest game and keeps checking `index.json` (the data files are always revalidated, never served from a ten-minute browser cache); it opens the new game as soon as it is published, or offers it if you have moved to another game meanwhile.

- **Review, wide screens:** three columns: recent games (search, result / colour / time-control filters, grouped by day), the board, and the review panel. The board is sized from the window's width and height, so the board and the move buttons fit on screen at 1280 × 720 and up. With less width the games list becomes a drawer.
- **Review, phones:** the board is the first thing on the page, with a one-line result header above it, the clocks beside it, a slim evaluation bar and the move buttons right under it. The key moment, with its explanation, is a card below. The games list is a bottom sheet; choosing a game closes it. Starting a retry or picking a key moment scrolls the board into view, and closing the retry returns you to where you were.
- **Result header:** the result and how it ended, your rating change, opponent, time control and move count. "Game summary" opens the report: a coach summary, both accuracies as bars, your move grades, accuracy by phase, time per move, the opening and the turning point.
- **Coaching panel:** the key moment (for example "8… Nh5 ? Mistake"), the win probability lost, the evaluation before and after, a short note on what happened, "Find a better move", the best move and the engine line (both folded), and Previous / Next. Keys: left and right arrows, Home and End, N and P for key moments, F flips the board.
- **Your opponent's mistakes:** a blunder, mistake or inaccuracy by your opponent is labelled "Your opponent's blunder" (not just "Opponent's move"), with one line on whether your next move took advantage of it. Key moments are only ever your own moves, so when there are none the list says "No blunders or mistakes of yours" (or "No key moments of yours" if you have turned a mistake chip off), and the phone line under the board reads "Your opponent's blunder, not yours".
- **Warnings on good-looking moves:** a move graded Good or Excellent that leaves a rook, bishop, knight or queen to be won gets a "Piece hanging" tag and a note saying which piece, what attacks it and what the capture wins on a simple count. When you were already below about 10% winning chances (or above 90%) the panel adds that grades barely move in positions like that. On phones the line under the board says the same in one short sentence. A castling move shown as the better move comes with a note on why its arrow runs from the king. Grades and accuracy are not changed by any of this.
- **Learn mode:** a switch in the coaching panel. In Learn mode your own mistakes hide the arrow, the better move, the engine line and the explanation until you try the position or press "Show explanation". It is remembered in your browser.
- **Evaluation timeline:** click, tap or drag across the graph to move through the game, or use the arrow keys. Marks show your mistakes, blunders, brilliant moves and forks you found (the chips add the rest), with the turning point ringed; hovering or tapping shows the move and its grade. Markers can overlap, so a click goes to the nearest one.
- **Patterns:** an improvement plan of up to three priorities, each with how much more often you slip in that situation, a habit to build, an example and a "Practise these positions" button; progress over your latest 10, 25, 50 or 100 games; the danger-signal cards; your recurring mistakes; and folded sections for game phases, time use, monthly trends and how the model works.
- **Your danger signals:** a small model trained on your own moves that finds the situations in which *you* make more mistakes than in similar positions, such as right after your opponent's mistake or with a piece already loose. Each comes with how much it raises your mistake chance, a likely range, a habit to build and examples. They are patterns, not proven causes.
- **Openings:** As White and As Black tabs, your most played opening, a sortable table with games, score, a win / draw / loss bar, accuracy and the evaluation at move 10 (rows with fewer than 3 games are dimmed), and the positions where you leave theory, with small board previews.
- **Opening notebook** (Openings, Notebook tab, with a badge that counts your costly repeated positions): what your own games say about the openings you play and meet. At the top, your biggest fixes: positions in your first 12 moves that you reached at least twice, where the move you keep choosing loses an inaccuracy or more on average by the engine's count. Each shows the position, how many games it came up in, what you played each time with its cost and results, and the engine's choice (marked when it is a book move). Below, every opening by colour, sorted so those that need work come first (three or more losses at 40% or less, or a costly position you chose three times), with your record against your score as that colour, how many of the losses were already clearly worse by move 10 and how many were lost later, how often and at what cost you were first to leave known theory, your most frequent opening slip, the variations you met, and your games. "Practise your opening fixes" opens those positions in Practice (Focus: Opening decisions). Positions match however they were reached, so a different move order counts as the same position. Every sentence is a count or an average with the number of games next to it; lines with fewer than 3 games are listed but not judged.
- **Practice:** positions from your own mistakes where one move clearly stood out, with the board first and the side to move stated. Sessions of 5, 10 or 20 positions show progress and end with a summary. Spaced repetition (1, 3, 7, 21, 60 days) puts due positions first, and the focus menu narrows them to your danger signals. A wrong move is shown and then taken back; a right one stays, and after the engine's top move the engine's reply is played. A pawn reaching the last rank asks for queen, rook, bishop or knight, and the answer must match the whole move.
- **Spot the danger** (in Practice): positions from your games just after your opponent moved; click every piece of yours that is loose (undefended and attacked, or attacked by a cheaper piece), or say nothing is.
- **Board:** classic open-licensed piece sets (cburnett and Merida, see `docs/pieces/README.md`), four colour themes, sliding moves, drag and drop or click-click with legal-move dots, check highlight, right-drag arrows and right-click circles, and short synthesised move sounds. The settings button (the gear) opens a dialog with previews for the colour and the pieces, and switches for animations, sounds, coordinates and the recommended-move arrow.
- The All / Rapid / Blitz switch filters every page: the open game stays if it fits, otherwise the newest matching game opens, and if none match the page says so. The danger-signal model is the exception: it always uses all rapid and blitz games, and the page says so.
- **States and accessibility:** skeleton placeholders while the reviews load, and messages with a retry button when a file fails to load or no game matches. Buttons have names, keyboard focus is visible, the timeline is a slider you can drive with the arrow keys, animations stop when your system asks for reduced motion, and the layout holds at 200% zoom.

### Before and after

Screenshots of all four pages on desktop (1440 × 900) and phone (390 × 844) are in [`design/screenshots/before`](design/screenshots/before) and [`design/screenshots/after`](design/screenshots/after).

| | Before | After |
|---|---|---|
| Review, desktop | ![](design/screenshots/before/desktop-review.png) | ![](design/screenshots/after/desktop-review.png) |
| Review, phone | ![](design/screenshots/before/mobile-review.png) | ![](design/screenshots/after/mobile-review.png) |

### Frontend code

There is no build step: the browser loads the files below as they are.

```
docs/
├── index.html        the page shell: header, bottom bar, the four pages, dialogs
├── board.js          the chessboard (classic script; exposes ChessBoard and BoardPrefs)
├── css/
│   ├── tokens.css      colours, spacing, type, radii, motion
│   ├── layout.css      header, navigation, the review grid, board sizing
│   ├── components.css  buttons, cards, timeline, coaching panel, tables, dialogs
│   └── responsive.css  the drawer (under 1100px) and the phone layout (under 820px)
├── js/               native ES modules
│   ├── app.js          start-up, page routing and history, click and key handling
│   ├── state.js        the one shared state object
│   ├── storage.js      localStorage (practice progress, board and display settings)
│   ├── util.js         grades, formatting, chess helpers
│   ├── review.js       result header, coaching panel, Learn mode, moves, report
│   ├── games.js        the games list, search and filters
│   ├── charts.js       evaluation timeline, time chart, accuracy bars, board previews
│   ├── patterns.js     improvement plan, progress, danger signals
│   ├── openings.js     openings table and where you leave theory
│   ├── notebook.js     the opening notebook tab
│   └── practice.js     Find the move, Spot the danger, sessions and spaced repetition
├── vendor/           chess.js (legal moves)
└── pieces/           piece sets
```

Practice progress, board settings and your Learn mode choice live in your browser's localStorage (`chess-review-practice-v1`, `chess-review-spot-v1`, `chess-review-board-v1`, `chess-review-ui-v1`). Nothing is sent anywhere, and they are not shared between devices.

## Data files

| File | Written by | Contents |
|---|---|---|
| `docs/g/<game id>.json` | `review.py`, then `coach.py` | One game, about 28 KB: every move with eval, grade, engine lines, clocks, time spent and notes, plus accuracy, the game verdict and opening info. Loaded when you open the game. |
| `docs/index.json` | `review.py` + `coach.py` | A summary of each game (for the list, patterns and openings pages) and all practice puzzles. Loaded first, about 0.5 MB. |
| `docs/lessons.json` | `review.py` | The habit title and advice for each mistake cause. |
| `docs/signals.json` | `signals.py` | Danger signals with ranges, examples, tagged practice positions, spot-the-danger positions, and the month-by-month history. |
| `docs/notebook.json` | `notebook.py` | One notebook each for all games, rapid and blitz: lines (colour and opening family), repeated positions and practice drills. The same games give the same bytes. |
| `data/book.json` | `build_book.py` | Opening positions and names, used by `coach.py`. Not served by the site. |

## Set up

1. Create a GitHub repository and push this folder to it.
2. Repository Settings, Pages: deploy from branch `main`, folder `/docs`.
3. Repository Settings, Actions, General: workflow permissions "Read and write" (the workflow also asks for `contents: write` and `actions: write` itself; the second lets it re-run a failed Pages deployment).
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
python notebook.py --out docs
python -m http.server -d docs 8000
python -m unittest discover tests
```

Use `--pgn file.pgn` to review a local PGN file instead of fetching from Chess.com. Use `--reannotate` to redo the notes, grades and statistics of every saved review from its saved engine lines, with no network and no engine (this is also what every refresh does for old games). Run the tests with `python -m unittest discover tests`; for the browser tests (67: layout at ten window sizes from 320 × 700 to 1920 × 1080, navigation and history, Learn mode, the games drawer, the timeline, practice sessions, promotion, settings, load failures and accessibility, grades) run `npm i playwright && npx playwright install chromium`, then `python tests/e2e/build_site.py /tmp/site && node tests/e2e/run.mjs /tmp/site` (the tests answer the Google Fonts requests with an empty stylesheet, so no test depends on the network or on a font swapping in mid-test; set `REAL_FONTS=1` to use the real fonts). `build_site.py` only empties a folder that an earlier run of it made (it leaves a marker file), and refuses the project, `docs/`, their parent folders and any folder with other files in it. For a faster first run on a machine with several cores, start one process per core with `--threads 1 --shard K/N` (K = 0 to N-1), then run once more without `--shard` to write `index.json`. If you change grading or explanation logic in `review.py`, bump its `VERSION` so saved games are re-analysed; changes in `coach.py` need no engine time and apply to old games on the next run.

## Saved reviews are protected

- **Imports:** a PGN without a `Link` header gets a stable id made from its players, date, time control, result and moves, so importing it twice gives one file. Games that cannot be reviewed (unreadable, no moves, a custom start position or variant, or the player did not play) are skipped with the reason printed. If nothing usable comes in, nothing is changed and the command exits with an error.
- **Retention:** only an automatic fetch prunes, and only the player's own reviews that fell out of the latest 200. An empty or failed fetch deletes nothing. Games imported from a PGN carry `"source": "import"` and are never pruned. Importing a game that is already saved marks it too, and an automatic refresh that meets an imported game again keeps the mark. Another player's reviews are left alone and not listed.
- **Reuse:** a saved review is reused only if it is the current `VERSION` and was analysed at least as deeply as requested (a higher `--depth` re-analyses). If the player changes, the engine lines are kept and the other side is shown: each such review is annotated again for the new player and saved (verdict, notes, statistics), and the top-three alternatives and the second-best evaluation for the new player's mistakes are computed again on the next engine run. The danger-signal history is dropped when the player changes.

## Notes on the numbers

- Grades use Lichess's cutoffs on win-chance points lost: 5 inaccuracy, 10 mistake, 15 blunder. Accuracy is a port of Lichess's formula (a volatility-weighted mean averaged with a harmonic mean); `tests/test_coach.py` checks it against Lichess's own test cases. Numbers differ from Chess.com's Game Review, which uses its own model.
- "Brilliant" (!!) is my approximation of Chess.com's label, whose exact rule is not published. A move is brilliant when it is the engine's best or within about 2 win-chance points of it, and it leaves a knight, bishop, rook or queen en prise: counting every legal capture and recapture on the square (either side may stop), the opponent wins at least 3 points more than the move itself captured. You must not already have been completely winning before it (win chance 85% or less) and must not be losing after it (45% or more). King moves and castling never count, and neither do opening-book moves. The note says what is hanging and what the engine's best reply is. Opponents' moves are graded the same way. On the 200 stored games it flags 12 moves (5 of yours), and it flags 9…Nd4 against sof2an0, the move Chess.com called brilliant; other Chess.com awards may differ. A brilliant move takes precedence over "great".
- **Forks** are named only when the engine line proves them. The engine's top move (yours or your opponent's) must attack two targets worth winning (the king, or a piece worth 3 or more), the forking piece must not be capturable for free, and the engine line must then capture one of those pieces and stay at least 2 points ahead once the exchanges are over (the line must reach a quiet move, so a capture the line has not settled is not claimed). King moves never count, and neither does a single attacked piece, which is a threat, not a fork. The note says what it hits, shows the line up to the quiet move, names the piece won and says whether the forking piece is lost in return, with the net material gain over that line. Your own forks end with "Nicely spotted". A move graded Good that allows such a fork gets a note too ("h4 allows a fork: Qxg2+ gives check and attacks the rook on h1"); a grade is never changed by a tactic. Forks you found are key moments by default, have a "Forks" chip, a purple marker on the timeline and amber arrows from the forking piece to what it hits. On the 200 stored games the rule finds 22 forks by you and 37 by your opponents; of the 41 fork chances you were given you took 22.
- **Piece hanging** is only claimed for moves graded Good or Excellent. The move must leave a piece worth 3 or more attacked, and counting every legal capture and recapture on its square (either side may stop), the opponent must win at least 3 points, at least 3 more than after the engine's own best move. It is a simple count, so it cannot see deeper tactics, and it does not change the grade.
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

## Opening notebook: how it works

- Data: every move you made in your first 12 moves, except your first move or reply (the Openings overview covers those), keyed by the position before it without the move counters.
- A position becomes a *spot* when you reached it at least twice. It is a **fix** when a move you chose at least twice lost 5 or more win-chance points on average (an inaccuracy or worse) and is not the engine's choice, and a **sound choice** when you chose a move at least three times that loses 2 points or less and the position belongs to that opening (at least half of the visits were in its games). The engine's choice and its book status come from the saved evaluations and `data/book.json`; no engine is run.
- An opening is *needs work* when you lost at least 3 games and scored 40% or less, or chose a fix move at least 3 times; *works for you* with at least 4 games, a score of 65% or more and no fix; *few games* under 3 games; otherwise *fine*.
- The loss split uses the engine's evaluation after move 10 from your side: −1.0 or worse counts as already clearly worse (an opening problem), anything else as lost later.
- Counts are over rapid and blitz games separately and together, so a time-control filter changes the notebook. Small samples are only hints: two games are enough to make a position a spot but not to prove a habit.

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
