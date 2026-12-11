"""Plain-language coaching notes for mistakes, built only from board facts and the engine lines already
stored in games.json. No engine, no network, no guessing: a note is written only when the position proves it.

annotate_game(game) adds, for each of the player's moves that has an engine re-check (`why`):
    ply["coach"] = {"tag": <pattern>, "phase": opening|middlegame|endgame, "notes": [sentences]}
"""
import json, os
import chess
import chess.polyglot

VERSION = 2
VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
NAME = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook", chess.QUEEN: "queen", chess.KING: "king"}
START = chess.STARTING_FEN

# one habit to practise per pattern; shown on the "Your patterns" page
LESSONS = {
    "hanging_piece": ("Pieces left hanging", "Before you press move, ask: can anything I own be captured for free after this move?"),
    "ignored_threat": ("Missed the opponent's threat", "Before every move, ask: what did my opponent's last move attack or threaten?"),
    "left_undefended": ("Moves that abandon a piece", "Before moving a piece, check what it was defending. If it leaves, does something fall?"),
    "allowed_fork": ("Allowed forks", "Look for squares where an enemy knight, pawn or queen could hit two of your pieces at once, and cover them first."),
    "allowed_pin": ("Allowed pins", "Watch for enemy bishops, rooks and queens lining up with your king; unpin or break the line early."),
    "allowed_mate": ("Allowed forced mate", "Check your king's safety every move: count the enemy pieces aimed at it and your flight squares."),
    "back_rank": ("Back-rank weakness", "Once your rooks are active, give your king air with a pawn move (h3, h6 and the like) so one check cannot end the game."),
    "missed_mate": ("Missed forced mate", "Before moving, scan every check. Forcing moves first: checks, captures, threats, for both sides."),
    "missed_capture": ("Missed free material", "Before moving, scan every capture and ask: is anything of theirs undefended or worth more than my attacker?"),
    "missed_win": ("Missed winning moves", "Before moving, ask what your opponent's last move left loose, and look for a move that attacks it or a piece they cannot defend."),
    "missed_threat": ("Missed forcing moves", "Look for moves that attack a piece with a cheaper piece: they force a reply and can win material or time."),
    "missed_fork": ("Missed forks", "When you have a knight, pawn or queen, look for a square that attacks two pieces at once."),
    "lost_material": ("Miscounted exchanges", "Before a capture, or before allowing one, add up what each side wins and loses along the whole sequence, not just the first trade."),
    "gave_back_advantage": ("Gave back winning positions", "When you are clearly better, slow down: check every reply to your move, and trade down or remove counterplay instead of hunting for more."),
    "bad_position": ("Mistakes in already-bad positions", "These moves came when you were already clearly worse, so they point to earlier moments. Look at where the advantage was lost."),
    "development": ("Slow openings", "In the first 10 moves, develop knights and bishops and castle before pushing more pawns."),
    "other": ("Positional slips", "No single tactic here. Compare your move with the engine line and ask what the better move improved."),
}
PRIORITY = ["allowed_mate", "back_rank", "hanging_piece", "ignored_threat", "left_undefended", "allowed_fork", "allowed_pin",
            "missed_mate", "missed_fork", "missed_capture", "missed_win", "missed_threat", "lost_material", "development",
            "gave_back_advantage", "bad_position"]


def pv(b):
    return VAL.get(b.piece_type, 0) if b else 0


def pname(piece):
    return NAME[piece.piece_type]


def weak(board, sq, owner):
    """Why `owner`'s piece on sq can be won, or None. Pieces only, judged on the board as it stands."""
    p = board.piece_at(sq)
    if not p or p.color != owner or p.piece_type == chess.KING:
        return None
    atk = list(board.attackers(not owner, sq))
    if not atk:
        return None
    if not board.attackers(owner, sq):
        return ("undefended", None)
    low = min(atk, key=lambda a: 99 if board.piece_type_at(a) == chess.KING else VAL[board.piece_type_at(a)])
    lt = board.piece_type_at(low)
    if lt != chess.KING and VAL[lt] < VAL[p.piece_type]:
        return ("cheaper", lt)
    return None


def parse(board, sans):
    b, out = board.copy(), []
    for s in sans:
        try:
            m = b.parse_san(s)
        except ValueError:
            break
        out.append(m)
        b.push(m)
    return out


def replay(board, moves):
    b = board.copy()
    for m in moves:
        b.push(m)
    return b


def phase(board):
    heavy = sum(VAL[p.piece_type] for p in board.piece_map().values() if p.piece_type not in (chess.PAWN, chess.KING))
    queens = len(board.pieces(chess.QUEEN, chess.WHITE)) + len(board.pieces(chess.QUEEN, chess.BLACK))
    if board.fullmove_number <= 10 and heavy >= 30:
        return "opening"
    if queens == 0 and heavy <= 20 or heavy <= 14:
        return "endgame"
    return "middlegame"


def fork_targets(board, sq, victim):
    """Pieces of `victim` that the piece on sq attacks and could really win (or the king, in check)."""
    att = board.piece_at(sq)
    if not att:
        return []
    out = []
    for t in board.attacks(sq):
        p = board.piece_at(t)
        if not p or p.color != victim:
            continue
        if p.piece_type == chess.KING:
            out.append(t)
        elif not board.attackers(victim, t) or VAL[p.piece_type] > pv(att) and att.piece_type != chess.KING:
            out.append(t)
    return out


def attacker_safe(board, sq, attacker_color):
    """True if the piece on sq cannot just be taken for free (so a fork from there is real)."""
    p = board.piece_at(sq)
    mine = list(board.attackers(not attacker_color, sq))
    if not mine:
        return True
    if not board.attackers(attacker_color, sq):
        return False
    return min(99 if board.piece_type_at(a) == chess.KING else VAL[board.piece_type_at(a)] for a in mine) >= pv(p)


def captures_on(board, moves, squares, side_parity):
    """Does the engine line capture on one of `squares` with the moves at given parity (0=first mover, 1=reply)?"""
    b = board.copy()
    for i, m in enumerate(moves):
        if i % 2 == side_parity and b.is_capture(m) and m.to_square in squares:
            return True
        b.push(m)
    return False


def tally(board, moves, me, n=8):
    """Pieces each side captures in the line, up to its last quiet move, as (won, lost, net points)."""
    b, last, seq = board.copy(), 0, []
    for i, m in enumerate(moves[:n]):
        cap = b.is_capture(m)
        if cap:
            ep = b.is_en_passant(m)
            c = chess.Piece(chess.PAWN, not b.turn) if ep else b.piece_at(m.to_square)
            seq.append((i, b.turn == me, c.piece_type))
        else:
            last = i + 1
        b.push(m)
    quiet = [x for x in seq if x[0] < last] if last else seq
    won = [t for _, mine, t in quiet if mine]
    lost = [t for _, mine, t in quiet if not mine]
    return won, lost, sum(VAL.get(t, 0) for t in won) - sum(VAL.get(t, 0) for t in lost), last


def listing(types):
    if not types:
        return "nothing"
    return " and ".join(f"a {NAME[t]}" for t in types)


def fmt_ev(cp):
    return ("+" if cp > 0 else "−" if cp < 0 else "") + f"{abs(cp) / 100:.1f}"


OPP_TAGS = ["allowed_mate", "back_rank", "hanging_piece", "ignored_threat", "left_undefended", "allowed_fork", "allowed_pin",
            "lost_material", "development"]

_BOOK = None


def book():
    global _BOOK
    if _BOOK is None:
        try:
            d = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "book.json")))
            _BOOK = ({int(h, 16) for h in d["positions"]}, {int(h, 16): n for h, n in d["names"].items()})
        except Exception:
            _BOOK = (set(), {})
    return _BOOK


class Words:
    """Same findings, told about you or about the opponent."""
    def __init__(self, mine):
        self.mine = mine
        self.Poss, self.poss, self.subj = ("Your", "your", "you") if mine else ("Their", "their", "they")


def my_caps(board, moves, color, n=6):
    """(index, move, captured piece) for each capture `color` makes in the first n moves of the line."""
    b, out = board.copy(), []
    for i, mv in enumerate(moves[:n]):
        if b.turn == color and b.is_capture(mv):
            pc = chess.Piece(chess.PAWN, not color) if b.is_en_passant(mv) else b.piece_at(mv.to_square)
            out.append((i, mv, pc))
        b.push(mv)
    return out


def analyse(before, ply, mover, mine):
    """Return (tag, [notes], meta) for one move, or None. `mine` is False for the opponent's moves."""
    why = ply["why"]
    pl, bl = parse(before, why["pl"]), parse(before, why["bl"])
    if not pl or not bl:
        return None
    me, opp = mover, not mover
    W = Words(mine)
    m, best = pl[0], bl[0]
    san = before.san(m)
    after = replay(before, pl[:1])
    found, meta = {}, {"lost": 0}

    def add(tag, text):
        found.setdefault(tag, text)

    text = why.get("text", "")
    end = replay(before, pl)
    if end.is_checkmate() and len(pl) % 2 == 0:
        king = end.king(me)
        flights = [s for s in end.attacks(king) if chess.square_rank(s) != chess.square_rank(king)]
        home = chess.square_rank(king) == (0 if me == chess.WHITE else 7)
        boxed = home and flights and all((end.piece_at(s) and end.piece_at(s).color == me) for s in flights)
        if boxed:
            add("back_rank", f"Back-rank mate: after {san}, the engine line ends in checkmate because {W.poss} king has no escape squares ({W.poss} own pieces block them).")
        else:
            add("allowed_mate", f"After {san} the engine line ends in checkmate against {W.poss} king.")
    elif "Allows a forced mate" in text:
        n = text.split("mate in ")[1].split(".")[0] if "mate in " in text else ""
        add("allowed_mate", f"{san} allows a forced mate" + (f" in {n}." if n else "."))
    threatened = {}
    if not before.is_check():
        nb = before.copy()
        nb.push(chess.Move.null())
        for sq, p in before.piece_map().items():
            if p.color == me and p.piece_type != chess.KING and VAL[p.piece_type] >= 3:
                w = weak(nb, sq, me)
                if w:
                    threatened[sq] = w
    if len(pl) > 1 and after.is_capture(pl[1]):
        r = pl[1]
        sq = r.to_square
        victim = after.piece_at(sq)
        w = weak(after, sq, me)
        recaptured = len(pl) > 2 and pl[2].to_square == sq and replay(after, pl[1:2]).is_capture(pl[2])
        got = before.piece_at(m.to_square) if before.is_capture(m) and not before.is_en_passant(m) else None
        even_trade = bool(got) and sq == m.to_square and VAL.get(got.piece_type, 0) >= VAL.get(victim.piece_type, 0) if victim else False
        if victim and victim.color == me and w and not recaptured and not even_trade:
            vn = f"{pname(victim)} on {chess.square_name(sq)}"
            how = "was undefended" if w[0] == "undefended" else f"could be taken by a {NAME[w[1]]}, which is worth less"
            meta["lost"] = VAL.get(victim.piece_type, 0)
            if sq == m.to_square:
                add("hanging_piece", f"{san} puts {W.poss} {vn} where it can be captured: it {how}, and the engine line wins it ({after.san(r)}).")
            elif sq in threatened:
                add("ignored_threat", f"{W.Poss} {vn} was already under attack and {san} did not deal with it: it {how}, and the engine line wins it ({after.san(r)}).")
            else:
                moved = before.piece_at(m.from_square)
                if m.from_square in before.attackers(me, sq):
                    add("left_undefended", f"The {pname(moved)} {W.subj} moved was defending {W.poss} {vn}. Without it the piece {how.replace('was ', 'is ')}, and the engine line wins it ({after.san(r)}).")
                else:
                    add("hanging_piece", f"{san} leaves {W.poss} {vn} capturable: it {how} ({after.san(r)} in the engine line).")
    if len(pl) > 1:
        r = pl[1]
        a2 = replay(before, pl[:2])
        pc = a2.piece_at(r.to_square)
        if pc and pc.color == opp and pc.piece_type != chess.KING:
            tg = fork_targets(a2, r.to_square, me)
            if len(tg) >= 2 and attacker_safe(a2, r.to_square, opp) and captures_on(a2, pl[2:], set(tg), 1):
                names = " and ".join(f"{pname(a2.piece_at(t))} on {chess.square_name(t)}" for t in tg[:3])
                add("allowed_fork", f"{san} allows a fork: {after.san(r)} attacks {W.poss} {names} at once, and the engine line wins one of them.")
        pinned_now = {s for s, p in a2.piece_map().items() if p.color == me and p.piece_type != chess.KING and a2.is_pinned(me, s)}
        pinned_then = {s for s in pinned_now if after.is_pinned(me, s)}
        for s in pinned_now - pinned_then:
            if VAL[a2.piece_type_at(s)] >= 3 and r.to_square in a2.pin(me, s):
                add("allowed_pin", f"Allows a pin: {after.san(r)} pins {W.poss} {pname(a2.piece_at(s))} on {chess.square_name(s)} to {W.poss} king, so it cannot move.")
                break
    w1, l1, net_pl, q1 = tally(before, pl, me)
    w2, l2, net_bl, q2 = tally(before, bl, me)
    promo = any(mv.promotion for mv in pl[:8] + bl[:8])
    if net_bl - net_pl >= 2 and not promo:
        upto = " ".join(why["pl"][:max(q1, 1)])
        add("lost_material", f"Counting the exchanges in the engine line ({upto}): {W.subj} win {listing(w1)} and lose {listing(l1)}. "
            f"After {before.san(best)} {W.subj} would win {listing(w2)} and lose {listing(l2)}, about {net_bl - net_pl} points better.")
    if "Pushes a pawn instead of developing" in text:
        rest = text[text.index("Pushes"):].split(".")[0]
        add("development", rest + "." if mine else "They pushed" + rest[len("Pushes"):] + ".")
    if mine:
        if "Misses a forced mate" in text:
            add("missed_mate", f"{text.split('.')[0]}. The mating line was {' '.join(why['bl'][:6])}.")
        bb = replay(before, bl[:1])
        if before.is_capture(best) and best.to_square != m.to_square:
            t = before.piece_at(best.to_square)
            w = weak(before, best.to_square, opp)
            if t and w and not (len(bl) > 1 and bb.is_capture(bl[1]) and bl[1].to_square == best.to_square):
                how = "undefended" if w[0] == "undefended" else f"defended but worth more than your {NAME[w[1]]}"
                add("missed_capture", f"Missed a capture: the {pname(t)} on {chess.square_name(best.to_square)} was {how}, and {before.san(best)} wins it.")
        bp = bb.piece_at(best.to_square)
        if bp and bp.piece_type != chess.KING:
            tg = fork_targets(bb, best.to_square, opp)
            if len(tg) >= 2 and attacker_safe(bb, best.to_square, me) and captures_on(bb, bl[1:], set(tg), 1):
                names = " and ".join(f"{pname(bb.piece_at(t))} on {chess.square_name(t)}" for t in tg[:3])
                add("missed_fork", f"Missed a fork: {before.san(best)} attacks the {names} at once.")
        # the better move is quiet but attacks something the engine line then wins
        if not before.is_capture(best) and not promo:
            cb = [c for c in my_caps(before, bl, me) if c[0] >= 2 and VAL.get(c[2].piece_type, 0) >= 3]
            cp = sum(VAL.get(c[2].piece_type, 0) for c in my_caps(before, pl, me) if VAL.get(c[2].piece_type, 0) >= 3)
            if cb and VAL[cb[0][2].piece_type] > cp:
                i, mv, pc = cb[0]
                recapture = i >= 1 and replay(before, bl[:i - 1]).is_capture(bl[i - 1]) and bl[i - 1].to_square == mv.to_square
                if not recapture:
                    t = chess.square_name(mv.to_square)
                    bb2 = replay(before, bl[:1])
                    direct = mv.to_square in bb2.attacks(best.to_square) if bb2.piece_at(best.to_square) else False
                    opened = mv.from_square != best.to_square and mv.from_square not in before.attackers(me, mv.to_square) \
                        and mv.from_square in bb2.attackers(me, mv.to_square)
                    san_cap = replay(before, bl[:i]).san(mv)
                    if direct:
                        how2 = f"{before.san(best)} attacks the {pname(pc)} on {t}"
                    elif opened:
                        how2 = f"{before.san(best)} opens a discovered attack on the {pname(pc)} on {t}"
                    else:
                        how2 = f"{before.san(best)} sets up a win of the {pname(pc)} on {t}"
                    add("missed_win", f"Missed a chance to win a {pname(pc)}: {how2}, and the engine line takes it ({san_cap}).")
        if not before.is_capture(best) and bb.piece_at(best.to_square) and not promo:
            for t in bb.attacks(best.to_square):
                tp = bb.piece_at(t)
                if tp and tp.color == opp and tp.piece_type != chess.KING and VAL[tp.piece_type] >= 3 and not weak(before, t, opp):
                    w = weak(bb, t, opp)
                    if w and w[0] == "cheaper" and w[1] == bb.piece_type_at(best.to_square):
                        add("missed_threat", f"The better move {before.san(best)} attacks the {pname(tp)} on {chess.square_name(t)} with a {pname(bb.piece_at(best.to_square))}, which is worth less, so they would have to respond.")
                        break
        sgn = 1 if me == chess.WHITE else -1
        mb, mp = why["be"] * sgn, why["pe"] * sgn
        if mb >= 200 and mp <= mb - 200:
            add("gave_back_advantage", f"You were clearly better ({fmt_ev(mb)} with {before.san(best)}) and {san} lets it slip to {fmt_ev(mp)}.")
        elif mb <= -200:
            add("bad_position", f"The position was already clearly worse for you ({fmt_ev(mb)} even with the best move), so this one is a smaller slip in a hard position.")
    order = PRIORITY if mine else OPP_TAGS
    for tag in order:
        if tag in found:
            mate = {"allowed_mate", "back_rank", "missed_mate"}
            extra = [] if tag in mate else [found[t] for t in order if t in found and t != tag and t not in mate | {"bad_position"}][:1]
            notes = [found[tag]] + extra
            if not mine and len(pl) > 1 and tag not in ("development",):
                notes.append(f"Your best reply in the engine line is {after.san(pl[1])}.")
            return tag, notes, meta
    return None


def win_pct(cp):
    import math
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def annotate_game(g):
    me = chess.WHITE if g["me"] == "white" else chess.BLACK
    pos, names = book()
    in_book = True
    plies = g["plies"]
    for i, p in enumerate(plies):
        for k in ("coach", "ph", "book", "book_name", "miss", "upgraded"):
            p.pop(k, None)
        if "cls0" in p:
            p["cls"] = p.pop("cls0")
    for i, p in enumerate(plies):
        mine = p["side"] == g["me"]
        mover = chess.WHITE if p["side"] == "white" else chess.BLACK
        before = chess.Board(START if i == 0 else plies[i - 1]["fen"])
        h = chess.polyglot.zobrist_hash(chess.Board(p["fen"]))
        if in_book and h in pos:
            p["book"] = True
            if h in names:
                p["book_name"] = names[h]
        else:
            in_book = False
        if mine:
            p["ph"] = phase(before)
        if "why" not in p:
            continue
        try:
            res = analyse(before, p, mover, mine)
        except Exception:  # never let a coaching note break a review
            res = None
        tag, notes, meta = res if res else ("other", [], {"lost": 0})
        p["coach"] = {"tag": tag, "phase": phase(before), "notes": notes}
        if not mine:
            p["coach"]["opp"] = True
        # hanging a piece is a blunder, even when the evaluation stays just under the cutoff
        if p["cls"] == "mistake" and meta["lost"] >= 3 and p["loss"] >= 10 and tag in ("hanging_piece", "ignored_threat", "left_undefended"):
            p["cls0"], p["cls"], p["upgraded"] = "mistake", "blunder", True
        # a miss: the opponent just erred, you were clearly better, and this move did not punish it
        if mine and i > 0 and plies[i - 1]["side"] != g["me"] and plies[i - 1]["cls"] in ("mistake", "blunder") \
                and p["cls"] in ("mistake", "blunder") and win_pct(p["why"]["be"] * (1 if mover == chess.WHITE else -1)) >= 62:
            p["miss"] = True
    for side in ("white", "black"):
        for c in g["counts"][side]:
            g["counts"][side][c] = sum(1 for p in plies if p["side"] == side and p["cls"] == c)
    return g
