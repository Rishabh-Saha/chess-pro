#!/usr/bin/env python3
"""Per-game review (Chess.com / Lichess Game Review style) using Stockfish.

  review.py --user BongVoyage --max-games 200 --out docs              # rapid and blitz games from the Chess.com API
  review.py --user BongVoyage --pgn games.pgn --out docs              # or a local PGN
Writes DIR/g/<game id>.json (one file per game), DIR/index.json (summaries for the lists, patterns, openings and
practice pages) and DIR/lessons.json. Games already reviewed with the current VERSION are reused (incremental).
"""
import argparse, glob, hashlib, io, json, math, os, re, shutil, sys, time, urllib.request
import chess, chess.engine, chess.pgn
import coach

SF = os.environ.get("STOCKFISH") or shutil.which("stockfish") or "/usr/games/stockfish"
CAP = 1000
DEEP = 18
VERSION = 4
CLASSES = ("rapid", "blitz")
VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
NAME = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook", chess.QUEEN: "queen"}
win_pct, classify = coach.win_pct, coach.classify


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "chess-review/1.0"})
    return json.load(urllib.request.urlopen(req, timeout=30))


def fetch_games(user, max_games):
    """Newest first: (pgn, time_class, rating change) for standard rapid and blitz games.

    Chess.com reports each player's rating after the game, so the change is this game's rating
    minus the rating after your previous game in the same time class. Older archives are read
    only as far as needed to find that previous game for the oldest kept games (at most 2 more)."""
    rows, extra = [], 0
    for url in reversed(get_json(f"https://api.chess.com/pub/player/{user.lower()}/games/archives")["archives"]):
        for g in reversed(get_json(url)["games"]):
            if g.get("rules") != "chess" or not g.get("pgn") or g.get("time_class") not in CLASSES:
                continue
            side = next((c for c in ("white", "black") if (g.get(c) or {}).get("username", "").lower() == user.lower()), None)
            rows.append((g["pgn"], g["time_class"], (g.get(side) or {}).get("rating") if side else None, g.get("rated", True)))
        if len(rows) > max_games:
            if {r[1] for r in rows[:max_games]} <= {r[1] for r in rows[max_games:]}:
                break
            extra += 1
            if extra > 2:
                break
    out = []
    for i, (pgn, tcl, rating, rated) in enumerate(rows[:max_games]):
        prev = next((r[2] for r in rows[i + 1:] if r[1] == tcl), None)
        out.append((pgn, tcl, rating - prev if rated and rating is not None and prev is not None else None))
    return out


def time_control(tc):
    """'600+5' -> (600, 5); None if not a clock game."""
    try:
        base, _, inc = (tc or "").partition("+")
        return int(base), int(inc or 0)
    except ValueError:
        return None


def guess_class(tc):
    t = time_control(tc)
    if not t:
        return "daily"
    est = t[0] + 40 * t[1]
    return "bullet" if est < 180 else "blitz" if est < 600 else "rapid"


def sc(score, pov):
    return max(-CAP, min(CAP, score.pov(pov).score(mate_score=CAP)))


def material(board, color):
    return sum(v * (len(board.pieces(t, color)) - len(board.pieces(t, not color))) for t, v in VAL.items())


def line_san(board, pv, n=14):
    b, out = board.copy(), []
    for m in pv[:n]:
        out.append(b.san(m)); b.push(m)
    return out


def quiet_board(board, pv, n=8):
    """Position at the last quiet point (a non-capture) of the line, so material is not counted mid-exchange."""
    b, last = board.copy(), None
    for m in pv[:n]:
        cap = b.is_capture(m)
        b.push(m)
        if not cap:
            last = b.copy()
    return last or b


def recaptured(board, pv, idx):
    """True if pv[idx] is a capture that pv[idx+1] immediately recaptures on the same square."""
    b = board.copy()
    for m in pv[:idx]:
        b.push(m)
    if idx + 1 >= len(pv) or not b.is_capture(pv[idx]):
        return False
    sq = pv[idx].to_square
    b.push(pv[idx])
    return pv[idx + 1].to_square == sq and b.is_capture(pv[idx + 1])


def captured_piece(b, m):
    if b.is_en_passant(m):
        return chess.Piece(chess.PAWN, not b.turn)
    return b.piece_at(m.to_square)


def explain(board, mover, played, best, best_info, played_info):
    """Plain-language reasons, only from facts the engine lines show (shown as 'Engine detail')."""
    bs, ps = best_info["score"].pov(mover), played_info["score"].pov(mover)
    base = material(board, mover)
    gain_best = material(quiet_board(board, best_info["pv"]), mover) - base
    gain_played = material(quiet_board(board, played_info["pv"]), mover) - base
    diff = gain_best - gain_played
    out = []
    if bs.is_mate() and bs.mate() > 0 and not (ps.is_mate() and ps.mate() > 0):
        out.append(f"Misses a forced mate in {bs.mate()}.")
    elif ps.is_mate() and ps.mate() < 0:
        out.append(f"Allows a forced mate in {-ps.mate()}.")
    if diff >= 2:
        out.append(f"After the exchanges in the engine's lines, this ends up about {diff} points of material behind the better move (pawn 1, knight or bishop 3, rook 5, queen 9).")
        if board.is_capture(best) and not board.is_capture(played) and not recaptured(board, best_info["pv"], 0):
            cap = captured_piece(board, best)
            out.append(f"The better move {board.san(best)} wins a {NAME[cap.piece_type]}.")
        pl = played_info["pv"]
        if len(pl) > 1 and not recaptured(board, pl, 1):
            b2 = board.copy(); b2.push(played)
            if b2.is_capture(pl[1]):
                cap = captured_piece(b2, pl[1])
                if cap is not None and cap.color == mover and VAL.get(cap.piece_type, 0) >= 3:
                    out.append(f"It leaves a {NAME[cap.piece_type]} to be captured ({b2.san(pl[1])}) with no recapture.")
    piece = board.piece_at(played.from_square)
    if not out and piece and piece.piece_type == chess.PAWN and board.fullmove_number <= 10:
        bp = board.piece_at(best.from_square)
        home = chess.BB_RANK_1 if mover == chess.WHITE else chess.BB_RANK_8
        if bp and bp.piece_type in (chess.KNIGHT, chess.BISHOP) and chess.BB_SQUARES[best.from_square] & home:
            out.append(f"Pushes a pawn instead of developing a piece; {board.san(best)} develops.")
    if not out:
        out.append("No single tactic stands out: the engine just rates the position after this move lower. Compare the two lines below.")
    return " ".join(out)


def as_list(info):
    return info if isinstance(info, list) else [info]


def find(infos, move):
    return next((i for i in infos if i.get("pv") and i["pv"][0] == move), None)


def review(engine, game, user, depth, time_class=None):
    h = game.headers
    me = "white" if h.get("White", "").lower() == user.lower() else "black"
    lim, deep = chess.engine.Limit(depth=depth), chess.engine.Limit(depth=DEEP)
    tc = time_control(h.get("TimeControl"))
    board = game.board()
    top = as_list(engine.analyse(board, lim, multipv=2))
    ev0 = sc(top[0]["score"], chess.WHITE)
    plies = []
    clock = {chess.WHITE: tc[0] if tc else None, chess.BLACK: tc[0] if tc else None}
    for node in game.mainline():
        mover = board.turn
        if board.is_game_over():
            break
        played = node.move
        infos = top
        best, best_cp = infos[0]["pv"][0], sc(infos[0]["score"], mover)
        e2 = sc(infos[1]["score"], mover) if len(infos) > 1 and infos[1].get("pv") else None
        is_best = played == best
        pinfo = find(infos, played) or engine.analyse(board, lim, root_moves=[played])
        played_cp = sc(pinfo["score"], mover)
        wp_loss = round(max(0.0, win_pct(best_cp) - win_pct(played_cp)), 1)
        why = alts = None
        if not is_best and wp_loss >= 2:  # suspicious: re-check deeper, with the top three moves, before grading
            mine = (mover == chess.WHITE) == (me == "white")  # top three moves only for your moves (retry and practice)
            infos = as_list(engine.analyse(board, deep, multipv=3 if mine else 1))
            best, best_cp = infos[0]["pv"][0], sc(infos[0]["score"], mover)
            e2 = sc(infos[1]["score"], mover) if len(infos) > 1 and infos[1].get("pv") else None
            is_best = played == best
            pinfo = find(infos, played) or engine.analyse(board, deep, root_moves=[played])
            played_cp = sc(pinfo["score"], mover)
            wp_loss = round(max(0.0, win_pct(best_cp) - win_pct(played_cp)), 1)
            alts = [i["pv"][0].uci() for i in infos if i.get("pv") and win_pct(best_cp) - win_pct(sc(i["score"], mover)) < 5]
            if not is_best and wp_loss >= 5:
                sgn = 1 if mover == chess.WHITE else -1
                why = dict(be=best_cp * sgn, pe=played_cp * sgn, bl=line_san(board, infos[0]["pv"]),
                           pl=line_san(board, pinfo["pv"]), text=explain(board, mover, played, best, infos[0], pinfo), depth=DEEP)
        elif is_best and e2 is not None and win_pct(best_cp) - win_pct(e2) >= 10 and board.legal_moves.count() >= 3:
            # maybe the only good move: confirm the gap to the second-best move at the deeper depth
            infos = as_list(engine.analyse(board, deep, multipv=2))
            if infos[0]["pv"][0] == played and len(infos) > 1 and infos[1].get("pv"):
                best_cp = played_cp = sc(infos[0]["score"], mover)
                e2 = sc(infos[1]["score"], mover)
            else:
                e2 = None
                infos = top
        sgn = 1 if mover == chess.WHITE else -1
        best_san, pv_san = board.san(best), line_san(board, infos[0]["pv"], 6)
        san, uci = board.san(played), played.uci()
        board.push(played)
        top = as_list(engine.analyse(board, lim, multipv=2)) if not board.is_game_over() else None
        if board.is_checkmate():
            after_white = CAP * sgn
        else:
            after_white = played_cp * sgn
        side = "white" if mover == chess.WHITE else "black"
        ply = dict(san=san, uci=uci, fen=board.fen(), side=side, eval=after_white, cls=classify(wp_loss, is_best),
                   loss=wp_loss, best=best_san, best_uci=best.uci(), pv=pv_san)
        if e2 is not None:
            ply["e2"] = e2 * sgn  # second-best move's eval (White's view)
        if alts:
            ply["alts"] = alts
        if why:
            ply["why"] = why
        clk = node.clock()
        if clk is not None and tc:
            prev = clock[mover]
            ply["clk"] = round(clk, 1)
            if prev is not None:
                ply["spent"] = round(max(0.0, prev - clk + tc[1]), 1)
            clock[mover] = clk
        plies.append(ply)
    return dict(
        v=VERSION, id=h.get("Link", "").rsplit("/", 1)[-1], url=h.get("Link", ""), white=h.get("White"), black=h.get("Black"),
        white_elo=h.get("WhiteElo"), black_elo=h.get("BlackElo"), result=h.get("Result", "*"), me=me,
        date=h.get("Date", "").replace(".", "-") + " " + h.get("EndTime", h.get("StartTime", "")),
        time_control=h.get("TimeControl"), time_class=time_class or guess_class(h.get("TimeControl")),
        opening=h.get("ECOUrl", "").rsplit("/", 1)[-1].replace("-", " ")[:60],
        termination=h.get("Termination", ""), start_eval=ev0,
        plies=plies, depth=depth, user=user, alts_for=me)


def dump(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


def write_if_changed(path, text):
    try:
        if open(path, encoding="utf-8").read() == text:
            return False
    except FileNotFoundError:
        pass
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return True


SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def game_id(g):
    """Chess.com games are named by the last part of their Link header. A game without a usable Link gets a
    stable id made from its players, date, time control, result and moves, so importing it twice gives one file."""
    link = g.headers.get("Link", "").rstrip("/").rsplit("/", 1)[-1]
    if SAFE_ID.match(link):
        return link
    h = g.headers
    key = [h.get(k, "") for k in ("White", "Black", "Date", "UTCDate", "StartTime", "UTCTime", "EndTime", "TimeControl", "Result")]
    key.append(" ".join(m.uci() for m in g.mainline_moves()))
    return "local-" + hashlib.sha1("|".join(key).lower().encode("utf-8")).hexdigest()[:16]


def check_game(g, user):
    """None if this game can be reviewed for the user, otherwise the reason it is skipped."""
    if g is None:
        return "not a readable PGN game"
    h = g.headers
    if h.get("Variant", "Standard").lower() not in ("standard", "chess"):
        return f"variant {h.get('Variant')} is not standard chess"
    if "FEN" in h or h.get("SetUp") == "1":
        return "starts from a custom position"
    if g.errors:
        return f"PGN errors ({g.errors[0]})"[:100]
    if not any(True for _ in g.mainline_moves()):
        return "no moves"
    names = (h.get("White", "").lower(), h.get("Black", "").lower())
    if user.lower() not in names:
        return f"{user} did not play it ({h.get('White', '?')} vs {h.get('Black', '?')})"
    return None


def side_in(white, black, user):
    """'white' or 'black' for the user, or None if they did not play the game."""
    u = user.lower()
    if (white or "").lower() == u:
        return "white"
    if (black or "").lower() == u:
        return "black"
    return None


def reusable(old, depth):
    """A saved review can be reused if it is the current format and was analysed at least as deeply as requested.
    Who it is for does not matter here: the engine lines are the same for both players (see upgrade_alts)."""
    return bool(old) and old.get("v") == VERSION and (old.get("depth") or 0) >= depth


def upgrade_alts(engine, game):
    """The reviewed player changed, so the top-three 'good enough' moves (retry and practice) are missing for the
    other side's mistakes. Compute them for the new player's inaccuracies and worse; grades and lines are kept."""
    deep = chess.engine.Limit(depth=DEEP)
    plies, n = game["plies"], 0
    for k, p in enumerate(plies):
        if p["side"] != game["me"] or p["loss"] < 2:
            continue
        board = chess.Board(chess.STARTING_FEN if k == 0 else plies[k - 1]["fen"])
        infos = as_list(engine.analyse(board, deep, multipv=3))
        best_cp = sc(infos[0]["score"], board.turn)
        p["alts"] = [i["pv"][0].uci() for i in infos if i.get("pv") and win_pct(best_cp) - win_pct(sc(i["score"], board.turn)) < 5]
        shown = p.get("best_uci")  # the move the page names as best must be an accepted answer
        if shown and shown not in p["alts"]:
            p["alts"].insert(0, shown)
        # the best alternative to that move, for "only move" and puzzle selection (coach.puzzles needs it); White's view
        others = [i for i in infos if i.get("pv") and i["pv"][0].uci() != (shown or infos[0]["pv"][0].uci())]
        if others:
            p["e2"] = sc(others[0]["score"], board.turn) * (1 if board.turn == chess.WHITE else -1)
        else:
            p.pop("e2", None)
        n += 1
    game["alts_for"] = game["me"]
    return n


def prune(gdir, keep, user):
    """Automatic retention: delete the user's reviews that dropped out of the latest games. Imported games are never
    pruned, and neither are reviews of games the user did not play (another player's, left by an earlier setup)."""
    removed = []
    for f in sorted(glob.glob(os.path.join(gdir, "*.json"))):
        gid = os.path.basename(f)[:-5]
        if gid in keep:
            continue
        try:
            with open(f, encoding="utf-8") as fh:
                old = json.load(fh)
            if old.get("source") == "import" or not side_in(old.get("white"), old.get("black"), user):
                continue
        except Exception:
            pass
        os.remove(f)
        removed.append(gid)
    return removed


def open_engine(threads):
    engine = chess.engine.SimpleEngine.popen_uci(SF)
    engine.configure({"Threads": threads, "Hash": 256})
    return engine, engine.id.get("name", "Stockfish")


def stored_games(gdir, user):
    """The user's reviews on disk, newest first, each seen from the user's side. Games the user did not play stay on
    disk but are left out. A review made for the other player gets `me` switched (its top-three alternatives are
    brought up to date by upgrade_alts on the next engine run). Such a review is annotated again for the new player and
    saved, so no saved game or index entry keeps the previous player's verdict and coaching."""
    out = []
    for f in glob.glob(os.path.join(gdir, "*.json")):
        try:
            with open(f, encoding="utf-8") as fh:
                game = json.load(fh)
        except Exception:
            print("skip unreadable file", os.path.basename(f), file=sys.stderr)
            continue
        me = side_in(game.get("white"), game.get("black"), user)
        if not me:
            continue
        if game.get("me") != me:
            game.setdefault("alts_for", game.get("me"))
            game["me"] = me
            game["user"] = user
            game = coach.annotate_game(game)  # verdict, notes, opening comment and statistics from this player's side
            write_if_changed(f, dump(game))
        out.append(game)
    return sorted(out, key=lambda g: g.get("date") or "", reverse=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--pgn")
    ap.add_argument("--reannotate", action="store_true",
                    help="redo the coaching notes, grades and statistics of every saved review from its saved engine lines "
                    "(no network, no engine) and rebuild the index")
    ap.add_argument("--max-games", type=int, default=200)
    ap.add_argument("--depth", type=int, default=14)
    ap.add_argument("--time-budget", type=float, default=0, help="minutes of engine time per run (0 = no limit); "
                    "games not reached keep their older review, or wait for the next run")
    ap.add_argument("--threads", type=int, default=max(1, os.cpu_count() or 2))
    ap.add_argument("--shard", help="K/N: review only every Nth game, starting at K (for parallel backfills); "
                    "writes the game files but not index.json")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    shard = tuple(int(x) for x in a.shard.split("/")) if a.shard else None
    start = time.time()
    gdir = os.path.join(a.out, "g")
    os.makedirs(gdir, exist_ok=True)
    local = bool(a.pgn or a.reannotate)  # work on what is on disk: no retention, nothing is pruned
    if a.reannotate:
        fetched = []
    elif a.pgn:
        text = open(a.pgn, encoding="utf-8-sig").read()
        stream, fetched = io.StringIO(text), []
        while (g := chess.pgn.read_game(stream)) is not None:
            fetched.append((g, None, None))
    else:
        fetched = [(chess.pgn.read_game(io.StringIO(p)), tcl, rd) for p, tcl, rd in fetch_games(a.user, a.max_games)]
    fetched = fetched[:a.max_games]
    engine, eng = None, None
    index_path = os.path.join(a.out, "index.json")
    try:
        prev_index = json.load(open(index_path))
    except Exception:
        prev_index = {}
    games, changed, reviewed, skipped, bad = [], False, 0, 0, 0
    seen = set()  # ids of every game in this run, also those that could not be reviewed (retention keeps them)
    try:
        for n, (g, tcl, rd) in enumerate(fetched):
            if shard and n % shard[1] != shard[0]:
                continue
            gid = game_id(g) if g is not None else None
            if gid:
                dup = gid in seen
                seen.add(gid)
            why = check_game(g, a.user) or ("same game twice in this run" if dup else None)
            if why:
                bad += 1
                print(f"skip game {n + 1}{' ' + gid if gid else ''}: {why}", file=sys.stderr)
                continue
            path = os.path.join(gdir, gid + ".json")
            try:
                with open(path, encoding="utf-8") as fh:
                    old = json.load(fh)
            except Exception:
                old = None
            me = side_in(g.headers.get("White"), g.headers.get("Black"), a.user)
            out_of_time = bool(a.time_budget) and time.time() - start > a.time_budget * 60
            if reusable(old, a.depth):
                game = old
            elif out_of_time:
                skipped += 1
                if not old:
                    continue
                game = old  # older review kept until a later run re-does it
            else:
                if engine is None:
                    engine, eng = open_engine(a.threads)
                t0 = time.time()
                game = review(engine, g, a.user, a.depth, tcl)
                game["engine"] = eng
                reviewed += 1
                print(f"reviewed {gid} in {time.time() - t0:.0f}s ({len(games) + 1}/{len(fetched)})", file=sys.stderr, flush=True)
            if game.get("me") != me:  # saved for the other player: same engine lines, other side
                game.setdefault("alts_for", game.get("me"))
                game["me"] = me
            if game.get("alts_for", me) != me and not out_of_time:
                if engine is None:
                    engine, eng = open_engine(a.threads)
                n = upgrade_alts(engine, game)
                print(f"switched {gid} to {a.user}: {n} positions re-checked", file=sys.stderr, flush=True)
            game["user"] = a.user
            game["id"] = gid
            if a.pgn or (old and old.get("source") == "import"):
                # imported games stay until you remove them: importing a game (even one that is already saved) marks it,
                # and an automatic refresh that meets the game again keeps the mark. Only Chess.com games are pruned.
                game["source"] = "import"
            else:
                game.pop("source", None)
            game["rating_diff"] = rd
            game = coach.annotate_game(game)
            if write_if_changed(path, dump(game)):
                changed = True
            games.append(game)
    finally:
        if engine:
            engine.quit()
    if shard:
        print(f"shard {a.shard}: {len(games)} games ({reviewed} reviewed now)")
        return 0
    if a.reannotate:
        for g in stored_games(gdir, a.user):
            game = coach.annotate_game(g)
            if write_if_changed(os.path.join(gdir, game["id"] + ".json"), dump(game)):
                changed = True
            games.append(game)
    if not games:
        # nothing usable came in: leave every review, the index and the lessons exactly as they were
        print(f"nothing to update: {len(fetched)} games read, {bad} skipped, 0 reviewed; existing reviews are untouched", file=sys.stderr)
        return 1 if local else 0
    if local:
        games = stored_games(gdir, a.user)
    elif fetched:
        removed = prune(gdir, seen, a.user)
        if removed:
            print(f"removed {len(removed)} reviews older than the latest {a.max_games} games", file=sys.stderr)
            changed = True
    legacy = os.path.join(a.out, "games.json")
    if os.path.exists(legacy) and not local:
        os.remove(legacy); changed = True
    engines = sorted({g.get("engine") for g in games if g.get("engine")})
    index = dict(user=a.user, engine=" / ".join(engines) or prev_index.get("engine", "Stockfish"),
                 generated=prev_index.get("generated"), games=[coach.summarize(g) for g in games],
                 puzzles=[p for g in games for p in coach.puzzles(g)], pending=skipped)
    if changed or index != {**prev_index, "generated": prev_index.get("generated")} or not index["generated"]:
        index["generated"] = time.strftime("%b %d, %H:%M UTC", time.gmtime())
    write_if_changed(index_path, dump(index))
    write_if_changed(os.path.join(a.out, "lessons.json"), dump({k: list(v) for k, v in coach.LESSONS.items()}))
    print(f"wrote {len(games)} games ({reviewed} reviewed now, {skipped} waiting for a later run, {bad} skipped as invalid)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
