"""Your danger signals: a small model of when *you* make mistakes, trained on your own reviewed games.

usage: python signals.py --out docs

Reads docs/index.json and docs/g/<id>.json (written by review.py). For every one of your moves in a
position that was still undecided (evaluation within +/-5), it fits a logistic regression of "this move
was a mistake or blunder" on

  - controls, so hard positions are compared with hard positions: your winning chances before the move,
    the number of legal moves, the phase of the game, being in check, blitz or rapid;
  - signals, the habits and situations reported on the page: time spent, clock left, what your opponent
    just did, loose pieces, the kind of move you chose, your previous move, and your session.

For each signal it reports how much more (or less) likely a mistake was in similar positions, with a
95% range from re-fitting on games drawn at random with replacement. Writes docs/signals.json with the
signals, a month-by-month history (kept across runs, since only the latest games are stored), tags for
the practice positions, and "spot the danger" drills.
"""
import argparse, datetime, json, math, os, sys
from collections import Counter, defaultdict

import chess

try:
    import numpy as np
except ImportError:  # the model is optional: without numpy the page just says so
    np = None

import coach

VERSION = 1
UNDECIDED = 500           # centipawns: only moves where the game was still in play
MIN_N = 60                # moves needed before a signal is judged
MIN_MOVES = 150           # undecided moves needed before the model is fitted at all
MIN_GAMES = 8             # ... from at least this many games (the confidence ranges re-draw whole games)
MIN_EVENTS = 10           # ... with at least this many mistakes and this many good moves
CLEAR = 1.3               # an effect smaller than this is not called a habit
BOOT = 300                # bootstrap re-fits
SESSION_GAP = 30 * 60     # seconds between games that still count as one session

CONTROLS = {
    "c_w1": "winning chances under 30%", "c_w2": "winning chances 30 to 45%", "c_w4": "winning chances 55 to 70%",
    "c_w5": "winning chances over 70%", "c_legal": "number of legal moves", "c_opening": "opening",
    "c_endgame": "endgame", "c_check": "in check", "c_blitz": "blitz",
}
SIGNALS = {  # key: (label, what it means, habit to build)
    "fast": ("Moving in under 3 seconds", "You played the move within 3 seconds.",
             "In positions that are still open, take three seconds for one blunder check: what does my move leave unprotected, and what can they capture or check next?"),
    "long_think": ("Thinking 30 seconds or more", "You spent 30 seconds or more on the move.",
                   "Long thinks often mean the position was hard. If nothing clear appears after 30 seconds, choose the safest move and keep your clock."),
    "low_clock": ("Under 15% of your clock left", "You had less than 15% of your starting time left.",
                  "Spend less time early: aim to have half your clock left at move 20."),
    "opp_captured": ("Right after your opponent captures", "Your opponent's last move was a capture.",
                     "Before recapturing, list every capture and check for both sides. The obvious recapture is not always the best."),
    "threat_new": ("Their last move attacked one of your pieces",
                   "Your opponent's last move left one of your pieces undefended and attacked, or attacked by a cheaper piece.",
                   "Before every move ask: what does their last move attack? Deal with that first, then play your plan."),
    "threat_old": ("A piece of yours was already loose", "One of your pieces was already undefended and attacked, or attacked by a cheaper piece, before their last move.",
                   "Scan your own pieces before each move: is anything undefended or attacked by a cheaper piece?"),
    "queen_move": ("Queen moves", "You moved your queen (compared with knight, bishop, rook and king moves).",
                   "Before moving the queen, check that its new square cannot be attacked with gain of time and that it is not leaving a piece undefended."),
    "pawn_move": ("Pawn moves", "You moved a pawn (compared with knight, bishop, rook and king moves).",
                  "Pawns cannot move back. Before a pawn move, check which squares it stops guarding and whether it loosens your king."),
    "my_capture": ("Making a capture", "Your move was a capture.",
                   "Before capturing, count what you win and what you can lose in the exchange that follows."),
    "my_check": ("Giving check", "Your move gave check.",
                 "Check only with a purpose: see where the king goes and what your opponent can do next."),
    "ahead_material": ("Being 2+ points up in material", "You were at least 2 points of material ahead.",
                       "When ahead, keep everything defended and trade pieces. Do not hunt for more."),
    "after_my_mistake": ("Right after your own mistake", "Your previous move was a mistake or blunder.",
                         "After a mistake, slow down for the next move: the position has changed and so have the dangers."),
    "after_their_mistake": ("Right after your opponent's mistake", "Your opponent's last move was a mistake or blunder.",
                            "When their move looks odd, look for captures, checks and attacks before continuing your plan."),
    "after_loss": ("The game right after a loss", "You started this game within 30 minutes of losing the previous one.",
                   "After a loss, take a short break before the next game."),
    "session_4plus": ("Fourth game or later in a row", "This was at least the fourth game in a row with less than 30 minutes between games.",
                      "Consider stopping after three games in a row, or take a break."),
}
EXCLUSIVE = [("fast", "long_think"), ("threat_new", "threat_old"), ("queen_move", "pawn_move")]


def sigmoid(z):
    return 1 / (1 + np.exp(-np.clip(z, -30, 30)))


def fit(X, y, lam=1.0, iters=50):
    """Ridge-penalised logistic regression by Newton's method. Column 0 is the intercept (not penalised)."""
    b = np.zeros(X.shape[1])
    P = lam * np.eye(X.shape[1])
    P[0, 0] = 0
    for _ in range(iters):
        p = sigmoid(X @ b)
        H = X.T @ (X * (p * (1 - p))[:, None]) + P
        step = np.linalg.solve(H, X.T @ (y - p) - P @ b)
        b += step
        if np.max(np.abs(step)) < 1e-9:
            break
    return b


def effect(X, b, j):
    """Mistake chance on the moves with feature j, against the same moves with it switched off."""
    R = X[:, j] == 1
    if not R.any():
        return None, None, None
    p1 = sigmoid(X[R] @ b)
    X0 = X[R].copy()
    X0[:, j] = 0
    p0 = sigmoid(X0 @ b)
    return p1.mean() / p0.mean(), p1.mean(), p0


def material(board, color):
    return sum(v * (len(board.pieces(t, color)) - len(board.pieces(t, not color))) for t, v in coach.VAL.items())


def loose(board, color):
    """Squares of `color`'s pieces that are undefended and attacked, or attacked by a cheaper piece."""
    return {sq: r for sq in chess.SQUARES if (r := coach.weak(board, sq, color))}


def tc_base(g):
    try:
        return int((g.get("time_control") or "").split("+")[0])
    except ValueError:
        return None


def parse_time(s):
    try:
        return datetime.datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=datetime.timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def sessions(summaries, games):
    """game id -> (number in the session, previous game in the session lost?)"""
    order = []
    for s in summaries:
        end = parse_time(s.get("date"))
        g = games.get(s["id"])
        if end is None or g is None:
            continue
        length = sum(p.get("spent") or 0 for p in g["plies"])
        order.append((end - length, end, s["id"], coach_result(s)))
    order.sort()
    out, prev_end, k, prev_res = {}, None, 0, None
    for start, end, gid, res in order:
        same = prev_end is not None and start - prev_end <= SESSION_GAP
        k = k + 1 if same else 1
        out[gid] = (k, same and prev_res == "L")
        prev_end, prev_res = end, res
    return out


def coach_result(s):
    if s["result"] == "1/2-1/2":
        return "D"
    return "W" if (s["result"] == "1-0") == (s["me"] == "white") else "L"


def move_rows(g, sess):
    """One dict per non-book move of yours: features, outcome, and what the page needs to show it."""
    me = g["me"]
    color = chess.WHITE if me == "white" else chess.BLACK
    sg = 1 if me == "white" else -1
    plies, base = g["plies"], tc_base(g)
    k, after_loss = sess.get(g["id"], (1, False))
    out = []
    for i, p in enumerate(plies):
        if p["side"] != me or p.get("book"):
            continue
        fen = plies[i - 1]["fen"] if i else coach.START
        board = chess.Board(fen)
        try:
            mv = chess.Move.from_uci(p["uci"]) if p.get("uci") else board.parse_san(p["san"])
        except ValueError:
            continue
        ev = (plies[i - 1]["eval"] if i else g.get("start_eval", 15)) * sg
        w = coach.win_pct(ev)
        prev, mine_prev = (plies[i - 1] if i else None), (plies[i - 2] if i >= 2 else None)
        now = loose(board, color)
        then = loose(chess.Board(plies[i - 2]["fen"] if i >= 2 else coach.START), color) if i >= 1 else {}
        new = {sq for sq in now if sq not in then}
        spent, clk = p.get("spent"), p.get("clk")
        left = clk + spent if clk is not None and spent is not None else None
        piece = board.piece_type_at(mv.from_square)
        f = {
            "c_w1": w < 30, "c_w2": 30 <= w < 45, "c_w4": 55 < w <= 70, "c_w5": w > 70,
            "c_legal": math.log(max(1, board.legal_moves.count())) - math.log(30),
            "c_opening": p.get("ph") == "opening", "c_endgame": p.get("ph") == "endgame",
            "c_check": board.is_check(), "c_blitz": g.get("time_class") == "blitz",
            "fast": spent is not None and spent < 3, "long_think": spent is not None and spent >= 30,
            "low_clock": bool(base and left is not None and left < 0.15 * base),
            "opp_captured": bool(prev and "x" in prev["san"]),
            "threat_new": bool(new), "threat_old": bool(now) and not new,
            "queen_move": piece == chess.QUEEN, "pawn_move": piece == chess.PAWN,
            "my_capture": board.is_capture(mv), "my_check": board.gives_check(mv),
            "ahead_material": material(board, color) >= 2,
            "after_my_mistake": bool(mine_prev and mine_prev["cls"] in ("mistake", "blunder")),
            "after_their_mistake": bool(prev and prev["cls"] in ("mistake", "blunder")),
            "after_loss": after_loss, "session_4plus": k >= 4,
        }
        out.append(dict(f={a: float(v) for a, v in f.items()}, bad=p["cls"] in ("mistake", "blunder"),
                        undecided=abs(ev) < UNDECIDED, g=g["id"], ply=i + 1, san=p["san"], cls=p["cls"],
                        loss=p["loss"], month=(g.get("date") or "")[:7], fen=fen, now=now, new=new,
                        last=plies[i - 1]["uci"] if i and plies[i - 1].get("uci") else None,
                        check=board.is_check(), opp=g["black"] if me == "white" else g["white"], date=g.get("date"),
                        tag=(p.get("coach") or {}).get("tag")))
    return out


def judge(r, lo, hi, n):
    if n < MIN_N:
        return "too_few"
    if r >= CLEAR and lo > 1:
        return "danger"
    if r <= 1 / CLEAR and hi < 1:
        return "steady"
    if r >= CLEAR or lo > 1:
        return "maybe"
    return "none"


def model(rows):
    keys = list(CONTROLS) + list(SIGNALS)
    data = [r for r in rows if r["undecided"]]
    X = np.array([[1.0] + [r["f"][k] for k in keys] for r in data])
    y = np.array([1.0 if r["bad"] else 0.0 for r in data])
    gids = np.array([r["g"] for r in data])
    b = fit(X, y)
    uniq = sorted(set(gids))
    by_game = {g: np.where(gids == g)[0] for g in uniq}
    rng = np.random.default_rng(0)
    boots = {k: [] for k in SIGNALS}
    for _ in range(BOOT):
        idx = np.concatenate([by_game[uniq[i]] for i in rng.integers(0, len(uniq), len(uniq))])
        bb = fit(X[idx], y[idx])
        for k in SIGNALS:
            j = 1 + keys.index(k)
            r, _, _ = effect(X[idx], bb, j)
            if r is not None:
                boots[k].append(r)
    out, p0s = {}, {}
    for k in SIGNALS:
        j = 1 + keys.index(k)
        R = X[:, j] == 1
        n = int(R.sum())
        r, p1, p0 = effect(X, b, j)
        if r is None:
            out[k] = dict(n=0, verdict="too_few")
            continue
        lo, hi = (np.percentile(boots[k], [2.5, 97.5]) if len(boots[k]) > 20 else (0.0, 99.0))
        out[k] = dict(ratio=round(float(r), 2), lo=round(float(lo), 2), hi=round(float(hi), 2), n=n,
                      mistakes=int(y[R].sum()), rate=round(float(y[R].mean()), 3), without=round(float(p0.mean()), 3),
                      verdict=judge(r, lo, hi, n))
        p0s[k] = (np.where(R)[0], p0)
    return data, y, out, p0s, dict(moves=len(data), mistakes=int(y.sum()), rate=round(float(y.mean()), 3),
                                   games=len(uniq))


def months(data, y, p0s, old):
    """Per month and signal: [moves with it, mistakes, expected mistakes without it]."""
    cur = defaultdict(lambda: {"n": 0, "k": 0, "sig": {}})
    for r, bad in zip(data, y):
        m = cur[r["month"]]
        m["n"] += 1
        m["k"] += int(bad)
    for k, (idx, p0) in p0s.items():
        acc = defaultdict(lambda: [0, 0, 0.0])
        for i, e in zip(idx, p0):
            a = acc[data[i]["month"]]
            a[0] += 1; a[1] += int(y[i]); a[2] += float(e)
        for mo, a in acc.items():
            cur[mo]["sig"][k] = [a[0], a[1], round(a[2], 1)]
    merged = dict(old or {})
    for mo, v in cur.items():
        if not mo:
            continue
        if mo not in merged or v["n"] >= merged[mo].get("n", 0):  # a month partly pruned keeps its fuller snapshot
            merged[mo] = {"n": v["n"], "k": v["k"], "sig": v["sig"]}
    return dict(sorted(merged.items())[-24:])


def history_for(old, user):
    """Monthly history carried over from the last signals.json. It belongs to one player: another player's numbers
    must never carry over. (A file from before the player was recorded is taken to be the current player's.)"""
    if old.get("user") and old["user"].lower() != (user or "").lower():
        return None
    return old.get("months")


def drills(rows, limit=120):
    """'Spot the danger': positions before your move. Most have a loose piece of yours just after their move;
    some have none, so 'nothing' is sometimes the right answer."""
    def desc(board, sq, why):
        what = f"{coach.pname(board.piece_at(sq))} on {chess.square_name(sq)}"
        return what + (" (undefended and attacked)" if why[0] == "undefended" else f" (attacked by a {coach.NAME[why[1]]})")
    threat = [r for r in rows if r["new"] and not r["check"] and r["last"]]
    calm = [r for r in rows if not r["now"] and not r["check"] and r["last"] and r["ply"] > 12 and not r["f"]["opp_captured"]]
    threat.sort(key=lambda r: (not r["bad"], -(parse_time(r["date"]) or 0), r["ply"]))
    calm.sort(key=lambda r: (-(parse_time(r["date"]) or 0), r["ply"]))
    n_calm = min(len(calm), limit // 4)
    pick = threat[:limit - n_calm] + calm[::max(1, len(calm) // max(1, n_calm))][:n_calm]
    out = []
    for r in pick:
        board = chess.Board(r["fen"])
        ans = sorted(r["now"])
        out.append(dict(id=f"{r['g']}-{r['ply']}", g=r["g"], ply=r["ply"], fen=r["fen"], last=r["last"],
                        ans=[chess.square_name(s) for s in ans], why=[desc(board, s, r["now"][s]) for s in ans],
                        played=r["san"], cls=r["cls"], opp=r["opp"], date=r["date"]))
    out.sort(key=lambda d: d["id"])
    return out


def shortfall(data):
    """None if there is enough data to fit the model, otherwise a dict saying what is missing."""
    moves, games = len(data), len({r["g"] for r in data})
    bad = sum(1 for r in data if r["bad"])
    st = dict(state="insufficient", moves=moves, games=games, mistakes=bad, need_moves=MIN_MOVES, need_games=MIN_GAMES, need_events=MIN_EVENTS)
    if not moves:
        st["message"] = ("No moves yet in positions that were still undecided. Opening-book moves and positions that were already "
                         f"won or lost are not used. Review at least {MIN_GAMES} games and this section will fill in.")
    elif moves < MIN_MOVES or games < MIN_GAMES or min(bad, moves - bad) < MIN_EVENTS:
        st["message"] = (f"Not enough games yet: {games} game{'s' if games != 1 else ''} and {moves} move{'s' if moves != 1 else ''} in undecided positions "
                         f"({bad} mistake{'s' if bad != 1 else ''}). The model needs at least {MIN_GAMES} games and {MIN_MOVES} moves, with at least "
                         f"{MIN_EVENTS} mistakes and {MIN_EVENTS} good moves, before it can say anything reliable.")
    else:
        return None
    return st


def empty_result(rows, data, status, history):
    """A valid signals.json with no signals: what the page shows when the model cannot be trusted or cannot run."""
    bad = [1 if r["bad"] else 0 for r in data]
    totals = dict(moves=len(data), mistakes=sum(bad), rate=round(sum(bad) / len(data), 3) if data else 0.0,
                  games=len({r["g"] for r in data}))
    return dict(v=VERSION, status=status, totals=totals, labels={k: list(v) for k, v in SIGNALS.items()}, controls=list(CONTROLS.values()),
                signals={k: dict(n=0, verdict="too_few") for k in SIGNALS}, months=months(data, bad, {}, history), tags={},
                drills=drills(rows) if rows else [], clear=CLEAR, undecided=UNDECIDED)


def write_if_changed(path, out):
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    if not os.path.exists(path) or open(path, encoding="utf-8").read() != text:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        with open(os.path.join(a.out, "index.json"), encoding="utf-8") as fh:
            idx = json.load(fh)
    except (OSError, ValueError) as e:
        print(f"signals: no usable index.json ({e}); nothing to do")
        return 0
    games = {}
    for s in idx.get("games", []):
        try:
            with open(os.path.join(a.out, "g", s["id"] + ".json"), encoding="utf-8") as fh:
                games[s["id"]] = json.load(fh)
        except (OSError, ValueError):
            pass
    path = os.path.join(a.out, "signals.json")
    try:
        with open(path, encoding="utf-8") as fh:
            old = json.load(fh)
    except (OSError, ValueError):
        old = {}
    user = idx.get("user") or ""
    history = history_for(old, user)
    sess = sessions(idx.get("games", []), games)
    rows = [r for g in games.values() for r in move_rows(g, sess)]
    data = [r for r in rows if r["undecided"]]
    status = shortfall(data)
    if status is None and np is None:
        status = dict(state="unavailable", message="The danger-signal model needs numpy, which is not installed here. It will run once it is.")
    if status is None:
        try:
            data, y, sig, p0s, totals = model(rows)
        except Exception as e:  # never fail the refresh because the statistics could not be fitted
            status = dict(state="unavailable", message=f"The danger-signal model could not be fitted this time ({type(e).__name__}). "
                          "It will try again on the next refresh.")
            print(f"signals: model failed: {type(e).__name__}: {e}", file=sys.stderr)
    if status is not None:
        keep_old = status["state"] == "unavailable" and old.get("signals") and old.get("status", {}).get("state", "ok") == "ok" \
            and (not old.get("user") or old["user"].lower() == user.lower())
        if keep_old:  # the last good results are better than an apology
            print(f"signals: {status['message']} Keeping the previous results.")
            return 0
        out = empty_result(rows, data, status, history)
        out["user"] = user
        write_if_changed(path, out)
        print(f"signals: {status['state']}: {status['message']}")
        return 0
    active = {k for k, v in sig.items() if v["verdict"] in ("danger", "maybe")}
    for k, v in sig.items():
        ex = sorted((r for r in data if r["f"][k] and r["bad"]), key=lambda r: -r["loss"])[:3]
        v["ex"] = [[r["g"], r["ply"], r["san"], r["cls"], r["loss"]] for r in ex]
    by_ply = {f"{r['g']}-{r['ply']}": r for r in rows}
    tags = {}
    for pz in idx.get("puzzles", []):
        r = by_ply.get(pz["id"])
        if r:
            t = [k for k in SIGNALS if r["f"][k] and k in active]
            if t:
                tags[pz["id"]] = t
    out = dict(v=VERSION, user=user, status=dict(state="ok"), totals=totals, labels={k: list(v) for k, v in SIGNALS.items()},
               controls=list(CONTROLS.values()), signals=sig, months=months(data, y, p0s, history), tags=tags, drills=drills(rows),
               clear=CLEAR, undecided=UNDECIDED)
    write_if_changed(path, out)
    found = sorted((v["ratio"], k) for k, v in sig.items() if v["verdict"] == "danger")
    print(f"signals: {totals['moves']} moves, {totals['mistakes']} mistakes; clear: {', '.join(k for _, k in reversed(found)) or 'none'}; "
          f"{len(out['drills'])} drills, {len(tags)} tagged practice positions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
