#!/usr/bin/env python3
"""Per-game review (Chess.com Game Review style) using Stockfish.

  review.py --user BongVoyage --max-games 25 --out DIR      # fetch from Chess.com API
  review.py --user BongVoyage --pgn games.pgn --out DIR     # or a local PGN
Writes DIR/games.json. Games already present in an existing games.json are reused (incremental).
"""
import argparse, io, json, math, os, shutil, sys, time, urllib.request
import chess, chess.engine, chess.pgn
import coach

SF = os.environ.get("STOCKFISH") or shutil.which("stockfish") or "/usr/games/stockfish"
CAP = 1000


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "chess-review/1.0"})
    return json.load(urllib.request.urlopen(req, timeout=30))


def fetch_games(user, max_games, skip_bullet=True):
    out = []
    for url in reversed(get_json(f"https://api.chess.com/pub/player/{user.lower()}/games/archives")["archives"]):
        for g in reversed(get_json(url)["games"]):
            if g.get("rules") != "chess" or not g.get("pgn"):
                continue
            if skip_bullet and g.get("time_class") == "bullet":
                continue
            out.append(g["pgn"])
            if len(out) >= max_games:
                return out
    return out


def win_pct(cp):  # Lichess logistic model
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def classify(wp_loss, is_best):
    if is_best: return "best"
    if wp_loss <= 2: return "excellent"
    if wp_loss <= 5: return "good"
    if wp_loss <= 10: return "inaccuracy"
    if wp_loss <= 20: return "mistake"
    return "blunder"


def acc(wp_losses):
    if not wp_losses: return None
    return round(sum(103.1668 * math.exp(-0.04354 * l) - 3.1669 for l in wp_losses) / len(wp_losses), 1)


def sc(score, pov):
    return max(-CAP, min(CAP, score.pov(pov).score(mate_score=CAP)))


DEEP = 20
VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
NAME = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook", chess.QUEEN: "queen"}
VERSION = 3


def material(board, color):
    return sum(v * (len(board.pieces(t, color)) - len(board.pieces(t, not color))) for t, v in VAL.items())


def line_san(board, pv, n=7):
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
    """Plain-language reasons, only from facts the engine lines show."""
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


def review(engine, game, user, depth):
    h = game.headers
    me = "white" if h.get("White", "").lower() == user.lower() else "black"
    lim = chess.engine.Limit(depth=depth)
    deep = chess.engine.Limit(depth=DEEP)
    board = game.board()
    top = engine.analyse(board, lim)
    ev0 = sc(top["score"], chess.WHITE)
    plies, losses = [], {"white": [], "black": []}
    for i, node in enumerate(game.mainline()):
        mover = board.turn
        side = "white" if mover == chess.WHITE else "black"
        if board.is_game_over():
            break
        best = top["pv"][0]
        best_cp = sc(top["score"], mover)
        is_best = node.move == best
        if is_best:
            played_cp, pinfo = best_cp, top
        else:
            pinfo = engine.analyse(board, lim, root_moves=[node.move])
            played_cp = sc(pinfo["score"], mover)
        wp_loss = max(0.0, win_pct(best_cp) - win_pct(played_cp))
        why = None
        if not is_best and wp_loss >= 2:  # suspicious: re-check deeper before grading
            binfo = engine.analyse(board, deep)
            best = binfo["pv"][0]
            best_cp = sc(binfo["score"], mover)
            if node.move == best:
                played_cp, pinfo, is_best = best_cp, binfo, True
            else:
                pinfo = engine.analyse(board, deep, root_moves=[node.move])
                played_cp = sc(pinfo["score"], mover)
            wp_loss = max(0.0, win_pct(best_cp) - win_pct(played_cp))
            top = binfo
            if not is_best and wp_loss > 5:
                sgn = 1 if mover == chess.WHITE else -1
                why = dict(be=best_cp * sgn, pe=played_cp * sgn, bl=line_san(board, binfo["pv"]),
                           pl=line_san(board, pinfo["pv"]), text=explain(board, mover, node.move, best, binfo, pinfo), depth=DEEP)
        best_san = board.san(best)
        pv_san = line_san(board, top["pv"], 4)
        san = board.san(node.move)
        uci = node.move.uci()
        board.push(node.move)
        top = engine.analyse(board, lim) if not board.is_game_over() else None
        if board.is_checkmate():
            after_white = CAP if mover == chess.WHITE else -CAP
        else:
            after_white = played_cp if mover == chess.WHITE else -played_cp
        cls = classify(wp_loss, is_best)
        losses[side].append(wp_loss)
        ply = dict(san=san, uci=uci, fen=board.fen(), side=side, eval=after_white, cls=cls,
                   loss=round(wp_loss, 1), best=best_san, best_uci=best.uci(), pv=pv_san)
        if why:
            ply["why"] = why
        plies.append(ply)
    res = h.get("Result", "*")
    counts = {s: {c: sum(1 for p in plies if p["side"] == s and p["cls"] == c)
                  for c in ("best", "excellent", "good", "inaccuracy", "mistake", "blunder")} for s in ("white", "black")}
    return dict(
        v=VERSION, id=h.get("Link", "").rsplit("/", 1)[-1], url=h.get("Link", ""), white=h.get("White"), black=h.get("Black"),
        white_elo=h.get("WhiteElo"), black_elo=h.get("BlackElo"), result=res, me=me,
        date=h.get("Date", "").replace(".", "-") + " " + h.get("EndTime", h.get("StartTime", "")),
        time_control=h.get("TimeControl"), opening=h.get("ECOUrl", "").rsplit("/", 1)[-1].replace("-", " ")[:60],
        termination=h.get("Termination", ""), start_eval=ev0, plies=plies,
        accuracy={"white": acc(losses["white"]), "black": acc(losses["black"])}, counts=counts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--pgn")
    ap.add_argument("--max-games", type=int, default=25)
    ap.add_argument("--depth", type=int, default=14)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    path = os.path.join(a.out, "games.json")
    old = {}
    if os.path.exists(path):
        old = {g["id"]: g for g in json.load(open(path))["games"]}
    text = open(a.pgn).read() if a.pgn else "\n\n".join(fetch_games(a.user, a.max_games))
    stream, games, order = io.StringIO(text), {}, []
    engine = chess.engine.SimpleEngine.popen_uci(SF)
    engine.configure({"Threads": 2, "Hash": 256})
    eng = engine.id.get("name", "Stockfish")
    try:
        while (g := chess.pgn.read_game(stream)) and len(order) < a.max_games:
            gid = g.headers.get("Link", "").rsplit("/", 1)[-1]
            order.append(gid)
            if gid in old and old[gid].get("v") == VERSION:
                games[gid] = coach.annotate_game(old[gid]); continue
            if g.errors:
                print("skip (parse errors)", gid, file=sys.stderr); order.pop(); continue
            games[gid] = coach.annotate_game(review(engine, g, a.user, a.depth))
            print(f"reviewed {len(games)}/{a.max_games} {gid}", file=sys.stderr, flush=True)
            json.dump(dict(user=a.user, engine=eng, generated=time.strftime("%b %d, %H:%M UTC", time.gmtime()), games=[games[i] for i in order if i in games] + [o for i, o in old.items() if i not in games and o.get("v") == VERSION]), open(path, "w"), separators=(",", ":"))
    finally:
        engine.quit()
    json.dump(dict(user=a.user, engine=eng, generated=time.strftime('%b %d, %H:%M UTC', time.gmtime()), games=[games[i] for i in order if i in games]), open(path, "w"), separators=(",", ":"))
    json.dump({k: list(v) for k, v in coach.LESSONS.items()}, open(os.path.join(a.out, "lessons.json"), "w"), separators=(",", ":"))
    print("wrote", path, len(order), "games")


if __name__ == "__main__":
    main()
