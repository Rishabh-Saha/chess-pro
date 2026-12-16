"""Plain-language coaching notes for mistakes, built only from board facts and the engine lines already
stored in games.json. No engine, no network, no guessing: a note is written only when the position proves it.

annotate_game(game) regrades every move with Lichess's cutoffs, recomputes accuracy with Lichess's formula, and adds:
    ply["coach"] = {"notes": [sentences], "tag": <pattern>, "phase": ...}   tag only on inaccuracies and worse
    game["opening_info"] = where the game left opening theory
summarize(game) and puzzles(game) build the entries of docs/index.json.
"""
import json, math, os
import chess
import chess.polyglot

VERSION = 3
ORDER = ["brilliant", "great", "best", "excellent", "good", "inaccuracy", "mistake", "blunder"]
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


# Brilliant (!!): a best or near-best move that leaves material en prise. Chess.com does not publish its rule, so this is an
# approximation of what it describes: a good move that gives up (or ignores a threat to) a piece, when you are not already
# completely winning and the move does not leave you worse. "En prise" is counted exactly: every legal capture and
# recapture on the square, each side stopping whenever it likes, and what the move itself captured is taken off.
BRILLIANT_AT_LEAST = 3     # points of material left en prise, net of what the move captured (a minor piece)
BRILLIANT_NOT_ABOVE = 85   # you were not already completely winning before the move (win-chance %)
BRILLIANT_NOT_BELOW = 45   # and you are not losing after it


def exchange(board, sq):
    """Points the side to move nets by starting a capture sequence on sq (legal captures only, cheapest capturer first,
    either side may stop). 0 if there is nothing to capture there."""
    b, gains = board.copy(), []
    while len(gains) < 10:
        caps = [m for m in b.legal_moves if m.to_square == sq and b.is_capture(m)]
        if not caps:
            break
        m = min(caps, key=lambda m: VAL.get(b.piece_type_at(m.from_square), 99))
        gains.append(pv(b.piece_at(sq)))
        b.push(m)
    net = 0
    for g in reversed(gains):
        net = max(0, g - net)
    return net


def left_en_prise(before, m, mover):
    """The worst the opponent can do to the mover's pieces (knight or better) after m: (points, square, what m captured)."""
    cap = before.piece_at(m.to_square)
    got = pv(cap) if cap else (1 if before.is_en_passant(m) else 0)
    if m.promotion:
        got += VAL[m.promotion] - 1            # a pawn that promotes has gained the difference
    after = before.copy()
    after.push(m)
    worst, at = 0, None
    for sq, pc in after.piece_map().items():
        if pc.color == mover and pc.piece_type in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
            x = exchange(after, sq)
            if x > worst:
                worst, at = x, sq
    return worst - got, at, got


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


def big(board, sqs):
    """Targets that make a fork worth the name: the king, or a piece worth 3 or more."""
    return [t for t in sqs if board.piece_type_at(t) == chess.KING or VAL.get(board.piece_type_at(t), 0) >= 3]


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
            ps = d["positions"]
            if isinstance(ps, list):
                ps = {h: [1, None] for h in ps}
            _BOOK = ({int(h, 16): v for h, v in ps.items()}, {int(h, 16): n for h, n in d["names"].items()})
        except Exception:
            _BOOK = ({}, {})
    return _BOOK


class Words:
    """Same findings, told about you or about the opponent."""
    def __init__(self, mine):
        self.mine = mine
        self.Poss, self.poss, self.subj = ("Your", "your", "you") if mine else ("Their", "their", "they")
        self.other, self.other_poss = ("your opponent", "your opponent's") if mine else ("you", "your")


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
    # net material of each line once the exchanges are over (the last quiet move), from this player's side
    w1, l1, net_pl, q1 = tally(before, pl, me)
    w2, l2, net_bl, q2 = tally(before, bl, me)

    # "wins it" only when the line really ends behind in material once the exchanges are over; else "takes it"
    won_it, wins_one = ("wins it", "wins one of them") if net_pl < 0 else ("takes it", "captures one of them")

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
                add("hanging_piece", f"{san} puts {W.poss} {vn} where it can be captured: it {how}, and the engine line {won_it} ({after.san(r)}).")
            elif sq in threatened:
                add("ignored_threat", f"{W.Poss} {vn} was already under attack and {san} did not deal with it: it {how}, and the engine line {won_it} ({after.san(r)}).")
            else:
                moved = before.piece_at(m.from_square)
                if m.from_square in before.attackers(me, sq):
                    add("left_undefended", f"The {pname(moved)} {W.subj} moved was defending {W.poss} {vn}. Without it the piece {how.replace('was ', 'is ')}, and the engine line {won_it} ({after.san(r)}).")
                else:
                    add("hanging_piece", f"{san} leaves {W.poss} {vn} capturable: it {how} ({after.san(r)} in the engine line).")
    if len(pl) > 1:
        r = pl[1]
        a2 = replay(before, pl[:2])
        pc = a2.piece_at(r.to_square)
        if pc and pc.color == opp and pc.piece_type != chess.KING:
            tg = fork_targets(a2, r.to_square, me)
            if len(big(a2, tg)) >= 2 and attacker_safe(a2, r.to_square, opp) and captures_on(a2, pl[2:], set(tg), 1):
                names = " and ".join(f"{pname(a2.piece_at(t))} on {chess.square_name(t)}" for t in tg[:3])
                add("allowed_fork", f"{san} allows a fork: {after.san(r)} attacks {W.poss} {names} at once, and the engine line {wins_one}.")
        pinned_now = {s for s, p in a2.piece_map().items() if p.color == me and p.piece_type != chess.KING and a2.is_pinned(me, s)}
        pinned_then = {s for s in pinned_now if after.is_pinned(me, s)}
        for s in pinned_now - pinned_then:
            if VAL[a2.piece_type_at(s)] < 3 or r.to_square not in a2.pin(me, s):
                continue
            legal = [mv for mv in a2.legal_moves if mv.from_square == s]  # `me` is to move in a2
            if any(mv.to_square == r.to_square for mv in legal):
                continue  # the pinned piece can simply take the pinning piece, so the pin is not a problem
            used = captures_on(a2, pl[2:], {s}, 1) or net_bl - net_pl >= 2  # the engine line wins the piece or material
            if not used:
                continue
            moves = "so it cannot move" if not legal else "so it can only move along that line"
            add("allowed_pin", f"Allows a pin: {after.san(r)} pins {W.poss} {pname(a2.piece_at(s))} on {chess.square_name(s)} to {W.poss} king, {moves}.")
            break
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
            if t and w and net_bl > 0 and net_bl > net_pl and not (len(bl) > 1 and bb.is_capture(bl[1]) and bl[1].to_square == best.to_square):
                how = "undefended" if w[0] == "undefended" else f"defended but worth more than your {NAME[w[1]]}"
                add("missed_capture", f"Missed a capture: the {pname(t)} on {chess.square_name(best.to_square)} was {how}, and {before.san(best)} wins it.")
        bp = bb.piece_at(best.to_square)
        if bp and bp.piece_type != chess.KING:
            tg = fork_targets(bb, best.to_square, opp)
            if len(big(bb, tg)) >= 2 and attacker_safe(bb, best.to_square, me) and captures_on(bb, bl[1:], set(tg), 1) and net_bl > net_pl:
                names = " and ".join(f"{pname(bb.piece_at(t))} on {chess.square_name(t)}" for t in tg[:3])
                add("missed_fork", f"Missed a fork: {before.san(best)} attacks the {names} at once.")
        # the better move is quiet but attacks something the engine line then wins
        if not before.is_capture(best) and not promo:
            cb = [c for c in my_caps(before, bl, me) if c[0] >= 2 and VAL.get(c[2].piece_type, 0) >= 3]
            if cb:
                i, mv, pc = cb[0]
                recapture = i >= 1 and replay(before, bl[:i - 1]).is_capture(bl[i - 1]) and bl[i - 1].to_square == mv.to_square
                t = chess.square_name(mv.to_square)
                bb2 = replay(before, bl[:1])
                now = bb2.piece_at(mv.to_square)  # is the target already on that square after the better move?
                on_square = bool(now) and now.color == opp and now.piece_type == pc.piece_type
                direct = on_square and mv.to_square in bb2.attacks(best.to_square) if bb2.piece_at(best.to_square) else False
                opened = on_square and mv.from_square != best.to_square and mv.from_square not in before.attackers(me, mv.to_square) \
                    and mv.from_square in bb2.attackers(me, mv.to_square)
                san_cap = replay(before, bl[:i]).san(mv)
                if not recapture and net_bl >= 2 and net_bl - net_pl >= 2:
                    # winning material: still ahead once the exchanges in the line are over
                    if direct:
                        how2 = f"{before.san(best)} attacks the {pname(pc)} on {t}"
                    elif opened:
                        how2 = f"{before.san(best)} opens a discovered attack on the {pname(pc)} on {t}"
                    else:
                        how2 = f"{before.san(best)} sets up a win of a {pname(pc)}"
                    add("missed_win", f"Missed a chance to win a {pname(pc)}: {how2}, and the engine line takes it ({san_cap}), a net gain of {net_bl} points of material.")
                elif direct and abs(net_bl) < 2 and len(bl) > i + 1 and replay(before, bl[:i + 1]).is_capture(bl[i + 1]) \
                        and bl[i + 1].to_square == mv.to_square:
                    # an exchange, not a win: the capture is taken back at once
                    add("missed_threat", f"The better move {before.san(best)} attacks the {pname(pc)} on {t}. The engine line trades it off "
                        f"({san_cap} {replay(before, bl[:i + 1]).san(bl[i + 1])}) rather than winning material.")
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




# ---------------------------------------------------------------- grades and accuracy (Lichess's formulas)

def win_pct(cp):
    cp = max(-1000, min(1000, cp))
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def classify(loss, is_best):
    """Lichess's cutoffs on win-chance points lost: 5 inaccuracy, 10 mistake, 15 blunder."""
    if is_best:
        return "best"
    if loss < 2:
        return "excellent"
    if loss < 5:
        return "good"
    if loss < 10:
        return "inaccuracy"
    if loss < 15:
        return "mistake"
    return "blunder"


def move_accuracy(before, after):
    if after >= before:
        return 100.0
    raw = 103.1668100711649 * math.exp(-0.04354415386753951 * (before - after)) - 3.166924740191411 + 1
    return max(0.0, min(100.0, raw))


def lichess_accuracy(cps, white_first=True):
    """Port of lila's AccuracyPercent.gameAccuracy: the mean of a volatility-weighted mean and a harmonic mean.
    cps are White-view evals, starting with the position before the first move. Checked against lila's unit tests."""
    w = [win_pct(c) for c in cps]
    ws = max(2, min(8, (len(cps) - 1) // 10))
    windows = [w[:ws]] * max(0, min(ws, len(w)) - 2) + [w[i:i + ws] for i in range(len(w) - ws + 1)]

    def sd(xs):
        m = sum(xs) / len(xs)
        return math.sqrt(sum((x - m) ** 2 for x in xs) / len(xs))
    weights = [max(0.5, min(12.0, sd(x))) for x in windows]
    per = {True: [], False: []}
    for i in range(min(len(w) - 1, len(weights))):
        white = (i % 2 == 0) == white_first
        a = move_accuracy(w[i], w[i + 1]) if white else move_accuracy(w[i + 1], w[i])
        per[white].append((a, weights[i]))
    out = {}
    for c, k in ((True, "white"), (False, "black")):
        xs = per[c]
        if not xs:
            return None
        wm = sum(a * x for a, x in xs) / sum(x for _, x in xs)
        hm = len(xs) / sum(1 / max(1.0, a) for a, _ in xs)
        out[k] = round((wm + hm) / 2, 1)
    return out


# ---------------------------------------------------------------- notes for every move

HOME = {chess.WHITE: chess.BB_RANK_1, chess.BLACK: chess.BB_RANK_8}
MINOR_HOME = {chess.WHITE: {chess.B1: chess.KNIGHT, chess.G1: chess.KNIGHT, chess.C1: chess.BISHOP, chess.F1: chess.BISHOP},
              chess.BLACK: {chess.B8: chess.KNIGHT, chess.G8: chess.KNIGHT, chess.C8: chess.BISHOP, chess.F8: chess.BISHOP}}


def is_passed(board, sq, color):
    f, r = chess.square_file(sq), chess.square_rank(sq)
    for s in board.pieces(chess.PAWN, not color):
        if abs(chess.square_file(s) - f) <= 1 and (chess.square_rank(s) > r if color == chess.WHITE else chess.square_rank(s) < r):
            return False
    return True


def rooks_connected(board, color):
    rooks = [s for s in board.pieces(chess.ROOK, color) if chess.BB_SQUARES[s] & HOME[color]]
    return len(rooks) == 2 and not (chess.between(rooks[0], rooks[1]) & board.occupied)


def describe(before, m, mover, mine, prev_cap=None):
    """prev_cap: the square the opponent just captured on, if they did."""
    """Short facts about what a move does: develops, castles, captures, attacks, defends. No judgements."""
    after = replay(before, [m])
    if after.is_checkmate():
        return ["Checkmate."]
    opp = not mover
    pc = before.piece_at(m.from_square)
    if not pc:
        return []
    to = chess.square_name(m.to_square)
    out = []
    if m.promotion:
        out.append(f"Promotes the pawn to a {NAME[m.promotion]}.")
    if before.is_castling(m):
        side = "kingside" if chess.square_file(m.to_square) > 4 else "queenside"
        out.append(f"Castles {side}." + (" The rooks are now connected." if rooks_connected(after, mover) else ""))
    elif before.is_capture(m):
        victim = chess.Piece(chess.PAWN, opp) if before.is_en_passant(m) else before.piece_at(m.to_square)
        w = weak(before, m.to_square, opp)
        if prev_cap == to:
            out.append(f"Recaptures the {pname(victim)} on {to}.")
        elif victim.piece_type != chess.PAWN and w and w[0] == "undefended":
            out.append(f"Takes the undefended {pname(victim)} on {to}.")
        elif w and w[0] == "cheaper" and w[1] == pc.piece_type:
            out.append(f"Takes the {pname(victim)} on {to} with a {pname(pc)}, which is worth less.")
        else:
            out.append(f"Takes the {pname(victim)} on {to}" + (f" with the {pname(pc)}." if pc.piece_type != chess.PAWN else " with a pawn."))
    elif pc.piece_type in (chess.KNIGHT, chess.BISHOP) and MINOR_HOME[mover].get(m.from_square) == pc.piece_type and phase(before) == "opening":
        out.append(f"Develops the {pname(pc)} to {to}.")
    if before.is_check() and not before.is_castling(m):
        if pc.piece_type == chess.KING:
            out.append("Moves the king out of check.")
        elif before.is_capture(m) and m.to_square in before.checkers():
            out.append("Removes the piece giving check.")
        else:
            out.append("Blocks the check.")
    # new attacks by the moved piece on pieces that can be won
    new = []
    moved = after.piece_at(m.to_square)
    old_att = before.attacks(m.from_square)
    for t in after.attacks(m.to_square):
        tp = after.piece_at(t)
        if not tp or tp.color != opp or t in old_att:
            continue
        if tp.piece_type == chess.KING:
            new.append((t, tp, "king"))
        else:
            w = weak(after, t, opp)
            if w and (VAL[tp.piece_type] >= 3 or w[0] == "undefended") and (w[0] == "undefended" or w[1] == moved.piece_type):
                new.append((t, tp, w[0]))
    if len(new) >= 2:
        names = " and the ".join(("king" if k == "king" else f"{pname(tp)} on {chess.square_name(t)}") for t, tp, k in new[:3])
        out.append(f"Attacks the {names} at once.")
    elif after.is_check():
        out.append("Gives check.")
    elif new:
        t, tp, k = new[0]
        out.append(f"Attacks the {'undefended ' if k == 'undefended' else ''}{pname(tp)} on {chess.square_name(t)}"
                   + (f" with a {pname(moved)}, which is worth less." if k == "cheaper" else "."))
    # own pieces that were under threat and no longer are
    if len(out) < 2:
        for sq, p in before.piece_map().items():
            if p.color != mover or p.piece_type == chess.KING:
                continue
            w0 = weak(before, sq, mover)
            if not w0 or (p.piece_type == chess.PAWN and w0[0] != "undefended"):
                continue
            nsq = m.to_square if sq == m.from_square else sq
            if before.is_capture(m) and sq != m.from_square and not after.attackers(opp, nsq):
                continue  # the attacker was just taken; already described
            if weak(after, nsq, mover):
                continue
            if sq == m.from_square:
                out.append(f"Moves the {pname(p)} out of attack.")
            elif nsq in after.attacks(m.to_square):
                out.append(f"Defends the {pname(p)} on {chess.square_name(sq)}.")
            elif any(m.to_square in chess.SquareSet(chess.between(a, sq)) for a in before.attackers(opp, sq)):
                out.append(f"Blocks the attack on the {pname(p)} on {chess.square_name(sq)}.")
            else:
                continue
            break
    if len(out) < 2 and pc.piece_type == chess.PAWN and not m.promotion and is_passed(after, m.to_square, mover) and phase(before) != "opening":
        out.append(f"Pushes the passed pawn to {to}.")
    if len(out) < 2 and pc.piece_type == chess.ROOK and not before.is_capture(m):
        f = chess.square_file(m.to_square)
        fb = chess.BB_FILES[f]
        own, theirs = after.pieces(chess.PAWN, mover) & fb, after.pieces(chess.PAWN, opp) & fb
        if chess.square_file(m.from_square) != f and not own:
            out.append(f"Puts the rook on the {'open' if not theirs else 'half-open'} {chess.FILE_NAMES[f]}-file.")
    return out[:2]


# ---------------------------------------------------------------- what differs between the lines, for unexplained mistakes

def undeveloped(board, color):
    return sum(1 for sq, t in MINOR_HOME[color].items() if board.piece_type_at(sq) == t and board.color_at(sq) == color)


def king_pressure(board, color):
    k = board.king(color)
    if k is None:
        return 0
    zone = chess.SquareSet(chess.BB_KING_ATTACKS[k]) | chess.SquareSet(chess.BB_SQUARES[k])
    return sum(len(board.attackers(not color, s)) for s in zone)


def pawn_files(board, color):
    files = [chess.square_file(s) for s in board.pieces(chess.PAWN, color)]
    doubled = {f for f in files if files.count(f) > 1}
    isolated = {s for s in board.pieces(chess.PAWN, color)
                if not any(abs(chess.square_file(s) - f) == 1 for f in files)}
    return doubled, isolated


def mobility(board, color):
    b = board.copy(stack=False)
    b.turn = color
    if b.is_check():
        return None
    return b.legal_moves.count()


def differences(before, pl, bl, mover, mine):
    """[(kind, sentence)] comparing the played line with the better line. Facts only, not claimed causes."""
    W = Words(mine)
    m, best = pl[0], bl[0]
    san, bsan = before.san(m), before.san(best)
    after, bafter = replay(before, [m]), replay(before, [best])
    k = min(len(pl), len(bl), 6)
    k -= k % 2
    out = []
    if before.has_castling_rights(mover) and not after.has_castling_rights(mover) and not before.is_castling(m) \
            and bafter.has_castling_rights(mover):
        out.append(("castling", f"{san} gives up {W.poss} right to castle; the better move keeps it."))
    if k >= 2:
        ep, eb = replay(before, pl[:k]), replay(before, bl[:k])

        def castles(line):
            b = before.copy()
            for i, mv in enumerate(line[:k]):
                if i % 2 == 0 and b.is_castling(mv):
                    return b.san(mv)
                b.push(mv)
            return None
        cb, cp = castles(bl), castles(pl)
        home_k = chess.E1 if mover == chess.WHITE else chess.E8
        if cb and not cp and ep.king(mover) == home_k and not before.is_castling(m):
            out.append(("castling", f"The better line castles ({cb}); after the played line {W.poss} king is still in the centre."))
        if phase(before) == "opening":
            up, ub = undeveloped(ep, mover), undeveloped(eb, mover)
            if up > ub:
                out.append(("development", f"After the played line {W.subj} still have {up} knight{'s' if up != 1 else ''} or bishop{'s' if up != 1 else ''} on the starting squares, against {ub} in the better line."))
        kp, kb = king_pressure(ep, mover), king_pressure(eb, mover)
        if kp - kb >= 3:
            out.append(("king_safety", f"At the end of the played line more enemy attacks reach the squares around {W.poss} king ({kp} against {kb} in the better line)."))
        dp, ip = pawn_files(ep, mover)
        db, ib = pawn_files(eb, mover)
        if dp - db:
            f = chess.FILE_NAMES[sorted(dp - db)[0]]
            out.append(("pawns", f"The played line leaves {W.poss} pawns doubled on the {f}-file; the better line does not."))
        elif len(ip) > len(ib):
            sq = chess.square_name(sorted(ip)[0])
            out.append(("pawns", f"The played line leaves {W.poss} pawn on {sq} isolated (no friendly pawns on the files beside it)."))
        pp = {s for s in ep.pieces(chess.PAWN, not mover) if is_passed(ep, s, not mover)}
        pb = {s for s in eb.pieces(chess.PAWN, not mover) if is_passed(eb, s, not mover)}
        if len(pp) > len(pb):
            out.append(("pawns", f"The played line gives {W.other} a passed pawn on {chess.square_name(sorted(pp - pb or pp)[0])}."))
        mp, mb = mobility(ep, mover), mobility(eb, mover)
        if mp is not None and mb is not None and mb - mp >= 8:
            out.append(("activity", f"At the end of the lines {W.poss} pieces have {mp} legal moves, against {mb} in the better line."))
    pc = before.piece_at(m.from_square)
    if pc and pc.piece_type == chess.PAWN and not before.is_capture(m):
        kq = before.king(mover)
        kf, pf = chess.square_file(kq), chess.square_file(m.from_square)
        if chess.BB_SQUARES[kq] & HOME[mover] and ((kf >= 6 and pf >= 5) or (kf <= 2 and pf <= 2)) and \
                not (before.piece_type_at(best.from_square) == chess.PAWN and abs(chess.square_file(best.from_square) - kf) <= 1):
            out.append(("king_safety", f"{san} moves a pawn in front of {W.poss} castled king."))
    if pc and pc.piece_type == chess.QUEEN and phase(before) == "opening":
        bp = before.piece_at(best.from_square)
        if bp and MINOR_HOME[mover].get(best.from_square) == bp.piece_type:
            out.append(("development", f"{san} moves the queen early; the better move {bsan} develops a {pname(bp)} instead."))
    if pc and pc.piece_type not in (chess.PAWN, chess.KING) and not before.is_capture(m) and chess.BB_SQUARES[m.to_square] & HOME[mover] \
            and not chess.BB_SQUARES[m.from_square] & HOME[mover] and not chess.BB_SQUARES[best.to_square] & HOME[mover]:
        out.append(("activity", f"{san} brings the {pname(pc)} back to {W.poss} first rank."))
    seen, res = set(), []
    for kind, text in out:
        if kind not in seen:
            seen.add(kind); res.append((kind, text))
    return res[:2]


DIFF_TITLES = {"castling": "Castling given up or delayed", "development": "Slow development", "king_safety": "King weakened",
               "pawns": "Pawn weaknesses", "activity": "Pieces made passive"}


# ---------------------------------------------------------------- the game pass

def opening_info(g):
    pos, names = book()
    plies = g["plies"]
    name, exit_i = None, None
    for i, p in enumerate(plies):
        if p.get("book"):
            name = p.get("book_name") or name
        else:
            exit_i = i
            break
    info = {"name": name or g.get("opening") or "Unknown opening"}
    info["family"] = info["name"].split(":")[0].strip()
    if exit_i is None:
        return info
    p = plies[exit_i]
    before = chess.Board(START if exit_i == 0 else plies[exit_i - 1]["fen"])
    alts = []  # book moves from the position where the game left theory, the engine's choice first
    for mv in before.legal_moves:
        b = before.copy(stack=False)
        b.push(mv)
        h = chess.polyglot.zobrist_hash(b)
        if h in pos:
            san = before.san(mv)
            alts.append((san != p["best"], -pos[h][0], san, names.get(h) or pos[h][1]))
    alts.sort()
    info.update(exit=exit_i + 1, line=[q["san"] for q in plies[:exit_i]], by="me" if p["side"] == g["me"] else "opp", san=p["san"], cls=p["cls"], loss=p["loss"],
                fen=before.fen(), alts=[[s, n] for _, _, s, n in alts[:4]], best=p["best"],
                best_book=any(s == p["best"] for _, _, s, _ in alts))
    return info


PHASE_RANK = {"opening": 0, "middlegame": 1, "endgame": 2}


def phase_accuracy(cps, phases):
    """Accuracy of each phase, as {phase: {"white": x, "black": y}}.

    cps[k] is the eval (White's view) of the position before ply k, with one more entry after the last ply, and
    phases[k] is the phase of that position, so phases[k] is the phase of ply k. A phase is scored on its own
    plies: from the eval before its first ply to the eval after its last one, so the move that ends a phase counts
    in that phase and the move that starts the next one does not. The first ply may be Black's."""
    out = {}
    for ph in PHASE_RANK:
        ks = [k for k in range(len(phases) - 1) if phases[k] == ph]
        if len(ks) < 2:
            continue
        a = lichess_accuracy(cps[ks[0]:ks[-1] + 2], white_first=ks[0] % 2 == 0)
        if a:
            out[ph] = a
    return out


def brilliant_note(before, m, mover, p, at, mine):
    """One checkable sentence for a brilliant move: what it leaves en prise and what the engine's line does about it."""
    after = before.copy()
    after.push(m)
    pc, poss = after.piece_at(at), ("your" if mine else "their")
    who = sorted({NAME[after.piece_type_at(a)] for a in after.attackers(not mover, at)})
    by = " and ".join(f"the {w}" for w in who)
    won, got = exchange(after, at), left_en_prise(before, m, mover)[2]
    s = (f"{p['san']} leaves {poss} {NAME[pc.piece_type]} on {chess.square_name(at)} attacked by {by}; taking it would win {won} points on a simple count"
         + (f" (the move itself captured {got})" if got else ""))
    line = p.get("pv") or []
    if len(line) > 1:
        try:
            r = after.parse_san(line[1])
            if after.is_capture(r) and r.to_square == at:
                return s + f", and the engine line allows it ({' '.join(line[:4])}): the move still holds up."
        except ValueError:
            return s + "."
        return s + f", but the engine's best reply is {line[1]}, not the capture."
    return s + "."


# ---------------------------------------------------------------- forks

FORK_AT_LEAST = 2   # points of material the engine line must win before a fork is said to win something


def fork_line(before, line, mover):
    """The fork made by the first move of `line` (an engine line), when the line itself proves it, else None.
    A fork here: the moved piece (not the king) attacks two or more targets worth winning (the king, or a piece worth 3
    or more), it cannot simply be taken for free, and the line then captures one of those pieces, with the exchanges
    over (the line goes on to a quiet move) and the forking side at least FORK_AT_LEAST points ahead."""
    if len(line) < 3:
        return None
    m = line[0]
    pc = before.piece_at(m.from_square)
    if not pc or pc.piece_type == chess.KING or pc.color != mover:
        return None
    after = replay(before, line[:1])
    tg = big(after, fork_targets(after, m.to_square, not mover))
    if len(tg) < 2 or not attacker_safe(after, m.to_square, mover):
        return None
    kinds = {t: after.piece_type_at(t) for t in tg if after.piece_type_at(t) != chess.KING}
    b, cash = after.copy(), None
    for i, mv in enumerate(line[1:], start=1):
        if i % 2 == 0 and b.is_capture(mv) and not b.is_en_passant(mv) and kinds.get(mv.to_square) == b.piece_type_at(mv.to_square):
            cash = (i, mv.to_square, kinds[mv.to_square])  # the same piece that was forked, taken by the forking side
            break
        b.push(mv)
    if not cash:
        return None
    won, lost, net, upto = tally(before, line, mover)
    if net < FORK_AT_LEAST or cash[0] >= upto:  # the capture must be inside the settled part of the line
        return None
    return {"targets": tg, "check": any(after.piece_type_at(t) == chess.KING for t in tg), "cash": cash, "net": net, "upto": upto}


def fork_text(before, line, f, subj):
    """What the fork does and what the engine line wins with it. `subj` is who gets the material ('you' or 'they')."""
    after = replay(before, line[:1])
    names = [f"the {NAME[after.piece_type_at(t)]} on {chess.square_name(t)}" for t in f["targets"] if after.piece_type_at(t) != chess.KING]
    does = ("gives check and attacks " + " and ".join(names)) if f["check"] else ("attacks " + " and ".join(names) + " at once")
    i, sq, kind = f["cash"]
    b, sans = before.copy(), []
    for mv in line[:f["upto"]]:
        sans.append(b.san(mv))
        b.push(mv)
    back = i + 1 < f["upto"] and replay(before, line[:i + 1]).is_capture(line[i + 1]) and line[i + 1].to_square == sq
    took = NAME[replay(before, line[:i]).piece_type_at(line[i].from_square)]
    lose = f" but lose the {took} that took it," if back else ","
    return does, (f"In the engine line ({' '.join(sans)}) {subj} win the {NAME[kind]} on {chess.square_name(sq)}{lose} "
                  f"a net gain of about {f['net']} points of material.")


def fork_note(before, line, mover, mine):
    """(the note, the squares the fork hits) for a move that is a fork, or None."""
    f = fork_line(before, line, mover) if line else None
    if not f:
        return None
    does, cash = fork_text(before, line, f, "you" if mine else "they")
    return (f"{before.san(line[0])} is a fork: it {does}. {cash}" + (" Nicely spotted." if mine else ""),
            sorted(chess.square_name(t) for t in f["targets"]))


def allow_note(before, m, mover, mine, reply_line):
    """One note for a move after which the other side has a fork (`reply_line` is the engine line from there), or None."""
    after = replay(before, [m])
    f = fork_line(after, reply_line, not mover) if reply_line else None
    if not f:
        return None
    does, cash = fork_text(after, reply_line, f, "they" if mine else "you")
    return f"{before.san(m)} allows a fork: {after.san(reply_line[0])} {does}. {cash}"



# ---------------------------------------------------------------- pieces left hanging

HANG_AT_LEAST = 3   # points the opponent wins on a simple count (a minor piece), and that the engine's move would have saved


def hang_note(before, m, best, mover, mine):
    """(note, warn) for a move that leaves a piece the opponent can win on a simple count, when the engine's move would not
    have left it. The count is exact for the captures on that square (legal moves, either side may stop) but it cannot see
    deeper tactics, so the note says "on a simple count". Returns None when there is nothing to warn about."""
    net, sq, got = left_en_prise(before, m, mover)
    if sq is None or net < HANG_AT_LEAST or best is None or best == m:
        return None
    best_net = left_en_prise(before, best, mover)[0]
    if net - best_net < HANG_AT_LEAST:
        return None
    after = replay(before, [m])
    pc = after.piece_at(sq)
    atk = sorted(after.attackers(not mover, sq), key=lambda a: VAL.get(after.piece_type_at(a), 99))
    defenders = list(after.attackers(mover, sq))
    low = atk[0]
    lowt = after.piece_type_at(low)
    by = f"the {NAME[lowt]} on {chess.square_name(low)}"
    if not defenders:
        why = "nothing defends it"
    elif lowt != chess.KING and VAL[lowt] < VAL[pc.piece_type]:
        why = f"it is worth more than the {NAME[lowt]} that attacks it"
    else:
        why = "it has defenders, but the recaptures still come out ahead for the side taking it"
    caps = [c for c in after.legal_moves if c.to_square == sq and after.is_capture(c)]
    take = after.san(min(caps, key=lambda c: VAL.get(after.piece_type_at(c.from_square), 99)))
    piece, where = NAME[pc.piece_type], chess.square_name(sq)
    san = before.san(m)
    if mine:
        text = f"{san} leaves your {piece} on {where} attacked by {by}, and {why}. On a simple count, {take} wins {net} points."
        if best_net == 0:
            text += f" {before.san(best)} would have kept it safe."
    else:
        text = f"{san} leaves their {piece} on {where} attacked by {by}, and {why}. On a simple count, you can win {net} points with {take}."
    return text, {"kind": "hangs", "piece": piece, "sq": where}


def annotate_game(g):
    me_color = chess.WHITE if g["me"] == "white" else chess.BLACK
    pos, names = book()
    plies = g["plies"]
    for p in plies:
        for k in ("coach", "ph", "book", "book_name", "miss", "upgraded"):
            p.pop(k, None)
        if "cls0" in p:
            p["cls"] = p.pop("cls0")
        p["cls"] = classify(p["loss"], p["cls"] in ("best", "great", "brilliant"))
    in_book = True
    phases = []
    for i, p in enumerate(plies):
        mine = p["side"] == g["me"]
        mover = chess.WHITE if p["side"] == "white" else chess.BLACK
        sg = 1 if mover == chess.WHITE else -1
        before = chess.Board(START if i == 0 else plies[i - 1]["fen"])
        ph = phase(before)
        if phases and PHASE_RANK[phases[-1]] > PHASE_RANK[ph]:
            ph = phases[-1]  # a game never goes back a phase (a promotion can bring heavy pieces back)
        phases.append(ph)
        try:
            m = chess.Move.from_uci(p["uci"])
        except ValueError:
            continue
        h = chess.polyglot.zobrist_hash(chess.Board(p["fen"]))
        if in_book and h in pos:
            p["book"] = True
            if h in names:
                p["book_name"] = names[h]
        else:
            in_book = False
        if mine:
            p["ph"] = ph
        prev_cap = None
        if i:
            pb = chess.Board(START if i == 1 else plies[i - 2]["fen"])
            try:
                pm = chess.Move.from_uci(plies[i - 1]["uci"])
                if pb.is_capture(pm):
                    prev_cap = chess.square_name(pm.to_square)
            except ValueError:
                pass
        if "why" in p and p["cls"] in ("inaccuracy", "mistake", "blunder"):
            try:
                res = analyse(before, p, mover, mine)
            except Exception:  # never let a coaching note break a review
                res = None
            tag, notes, meta = res if res else ("other", [], {"lost": 0})
            co = {"tag": tag, "phase": ph, "notes": notes}
            if tag == "other":
                try:
                    diffs = differences(before, parse(before, p["why"]["pl"]), parse(before, p["why"]["bl"]), mover, mine)
                except Exception:
                    diffs = []
                if diffs:
                    co.update(notes=[t for _, t in diffs], sub=diffs[0][0], kind="diff")
            if not mine:
                co["opp"] = True
            p["coach"] = co
            # a miss: the opponent just erred, you were clearly better, and this move did not punish it
            if mine and i > 0 and plies[i - 1]["side"] != g["me"] and plies[i - 1]["cls"] in ("mistake", "blunder") \
                    and p["cls"] in ("mistake", "blunder") and win_pct(p["why"]["be"] * sg) >= 62:
                p["miss"] = True
        else:
            try:
                notes = describe(before, m, mover, mine, prev_cap)
            except Exception:
                notes = []
            # brilliant: a best or near-best move that leaves material en prise (see left_en_prise)
            # (king moves and castling are left out: in practice they only look like sacrifices in quiet endgames)
            if p["cls"] in ("best", "excellent") and not p.get("book") and before.legal_moves.count() >= 2 \
                    and before.piece_type_at(m.from_square) != chess.KING:
                net, at, got = left_en_prise(before, m, mover)
                prev_eval = plies[i - 1]["eval"] if i else g.get("start_eval", 15)
                if net >= BRILLIANT_AT_LEAST and win_pct(prev_eval * sg) <= BRILLIANT_NOT_ABOVE and win_pct(p["eval"] * sg) >= BRILLIANT_NOT_BELOW:
                    p["cls"] = "brilliant"
                    notes = [brilliant_note(before, m, mover, p, at, mine)] + notes[:1]
            # great: the only good move. Every other move loses at least 15 win-chance points.
            if p["cls"] == "best" and "e2" in p and not p.get("book"):
                wb, w2 = win_pct(p["eval"] * sg), win_pct(p["e2"] * sg)
                after = chess.Board(p["fen"])
                escape = bool(weak(before, m.from_square, mover))
                if wb - w2 >= 15 and wb >= 30 and w2 <= 75 and before.legal_moves.count() >= 3 and not before.is_capture(m) \
                        and not before.is_check() and not escape and not after.is_checkmate():
                    p["cls"] = "great"
                    notes = [f"The only good move: the next best loses about {wb - w2:.0f} win-chance points."] + notes[:1]
            # a fork: the engine's top move hits two targets and the line then wins one of them; or a move that allows one
            tactic, aim = None, None
            try:
                if p["cls"] in ("best", "great", "brilliant") and p.get("uci") == p.get("best_uci") and not p.get("book"):
                    line = parse(before, p.get("pv") or [])
                    fk = fork_note(before, line, mover, mine) if line and line[0] == m else None
                    if fk:
                        notes, tactic, aim = [fk[0]] + [n for n in notes if "at once" not in n][:2], "fork", fk[1]
                elif p["cls"] == "good" and i + 1 < len(plies):
                    line = parse(chess.Board(p["fen"]), plies[i + 1].get("pv") or [])
                    ak = allow_note(before, m, mover, mine, line)
                    if ak:
                        notes, tactic = [ak] + notes[:1], "allowed_fork"
            except Exception:  # never let a coaching note break a review
                pass
            # a move graded Good or Excellent that leaves a piece to be won, when the engine's move would not have
            warn = None
            try:
                if p["cls"] in ("good", "excellent") and not p.get("book") and p.get("best_uci"):
                    hn = hang_note(before, m, chess.Move.from_uci(p["best_uci"]), mover, mine)
                    if hn:
                        notes, warn = [hn[0]] + notes[:2], hn[1]
            except Exception:  # never let a coaching note break a review
                pass
            if notes:
                p["coach"] = {"notes": notes, **({"tactic": tactic} if tactic else {}), **({"aim": aim} if aim else {}), **({"warn": warn} if warn else {})}
    last = phase(chess.Board(plies[-1]["fen"])) if plies else "opening"
    phases.append(max(last, phases[-1], key=PHASE_RANK.get) if phases else last)
    g["counts"] = {s: {c: sum(1 for p in plies if p["side"] == s and p["cls"] == c) for c in ORDER} for s in ("white", "black")}
    cps = [15] + [p["eval"] for p in plies]
    acc = lichess_accuracy(cps)
    if not acc:  # one move or none: plain per-move accuracy
        acc = {}
        for side in ("white", "black"):
            xs = [move_accuracy(*(lambda a, b: (a, b) if side == "white" else (100 - a, 100 - b))(win_pct(cps[i]), win_pct(cps[i + 1])))
                  for i, p in enumerate(plies) if p["side"] == side]
            acc[side] = round(sum(xs) / len(xs), 1) if xs else None
    g["accuracy"] = acc
    # accuracy per phase: each move is scored in the phase of the position it was played from
    g["acc_phase"] = phase_accuracy(cps, phases)
    g["opening_info"] = opening_info(g)
    g["verdict"] = verdict(g)
    return g


# ---------------------------------------------------------------- index.json entries

SPENT_EDGES = (5, 15, 45)       # seconds: <5, 5-15, 15-45, 45+
CLOCK_EDGES = (0.1, 0.2, 0.5)   # share of the starting time left before the move: <10%, 10-20%, 20-50%, 50%+


def bucket(x, edges):
    for i, e in enumerate(edges):
        if x < e:
            return i
    return len(edges)


def tc_of(g):
    try:
        base, _, inc = (g.get("time_control") or "").partition("+")
        return int(base), int(inc or 0)
    except ValueError:
        return None


def summarize(g):
    me = g["me"]
    plies = g["plies"]
    tc = tc_of(g)
    mist, ph = [], {k: [0, 0, 0.0] for k in ("opening", "middlegame", "endgame")}
    spent_b, clock_b = [[0, 0] for _ in range(4)], [[0, 0] for _ in range(4)]
    for i, p in enumerate(plies):
        if p["side"] != me:
            continue
        bad = p["cls"] in ("mistake", "blunder")
        co = p.get("coach") or {}
        if p["cls"] in ("inaccuracy", "mistake", "blunder"):
            mist.append([i + 1, p["san"], p["cls"], p["loss"], co.get("tag", "other"), 1 if p.get("miss") else 0,
                         p.get("ph"), p.get("clk"), p.get("spent"), co.get("sub")])
        if p.get("ph"):
            o = ph[p["ph"]]
            o[0] += 1; o[1] += bad; o[2] = round(o[2] + p["loss"], 1)
        if "spent" in p and tc:
            spent_b[bucket(p["spent"], SPENT_EDGES)][0] += 1
            spent_b[bucket(p["spent"], SPENT_EDGES)][1] += bad
            left = (p["clk"] + p["spent"] - tc[1]) / tc[0] if tc[0] else 1
            clock_b[bucket(left, CLOCK_EDGES)][0] += 1
            clock_b[bucket(left, CLOCK_EDGES)][1] += bad
    clk20 = None
    if tc and len(plies) >= 40 and "clk" in plies[39] and "clk" in plies[38]:
        mine_i, theirs_i = (38, 39) if me == "white" else (39, 38)
        clk20 = [round(plies[mine_i]["clk"] / tc[0], 3), round(plies[theirs_i]["clk"] / tc[0], 3)]
    keys = ("v", "id", "url", "white", "black", "white_elo", "black_elo", "result", "me", "date", "time_control", "time_class",
            "opening", "termination", "accuracy", "acc_phase", "counts", "opening_info", "verdict", "rating_diff")
    s = {k: g.get(k) for k in keys}
    s.update(n=len(plies), mist=mist, ph=ph, start=[p["san"] for p in plies[:4]], tm={"spent": spent_b, "clock": clock_b, "clk20": clk20} if tc else None)
    if len(plies) >= 20:
        s["ev10"] = plies[19]["eval"]
    return s


def puzzles(g):
    """Your mistakes where one move clearly stands out, to practise later."""
    out = []
    plies = g["plies"]
    for i, p in enumerate(plies):
        if p["side"] != g["me"] or p["cls"] not in ("mistake", "blunder") or "why" not in p or "e2" not in p or p.get("book"):
            continue
        sg = 1 if p["side"] == "white" else -1
        wb, w2 = win_pct(p["why"]["be"] * sg), win_pct(p["e2"] * sg)
        if wb - w2 < 10 or wb < 35:
            continue
        co = p.get("coach") or {}
        out.append(dict(id=f"{g['id']}-{i + 1}", g=g["id"], ply=i + 1, fen=plies[i - 1]["fen"] if i else START,
                        last=plies[i - 1].get("uci") if i else None,
                        best=p["best_uci"], san=p["best"], alts=p.get("alts") or [p["best_uci"]], line=p["why"]["bl"][:6],
                        played=p["san"], cls=p["cls"], tag=co.get("tag", "other"), note=(co.get("notes") or [""])[0],
                        date=g.get("date"), opp=g["black"] if g["me"] == "white" else g["white"]))
    return out


# ---------------------------------------------------------------- the game summary at the top of the page

THEIR = {  # the opponent's error, told to you; {m} is their move
    "hanging_piece": "{m} left a piece hanging", "ignored_threat": "{m} overlooked your threat",
    "left_undefended": "{m} left a piece undefended", "allowed_fork": "{m} walked into a fork",
    "allowed_pin": "{m} walked into a pin", "allowed_mate": "{m} allowed a mating attack",
    "back_rank": "{m} left their back rank open", "lost_material": "{m} lost material in an exchange",
    "development": "{m} left them behind in development", "missed_mate": "{m} missed a forced mate",
    "missed_capture": "{m} missed free material", "missed_win": "{m} missed a chance to win material",
    "missed_fork": "{m} missed a fork", "missed_threat": "{m} missed a strong attacking move",
    "gave_back_advantage": "{m} let their advantage slip"}
YOURS = {  # your error; {m} is your move
    "hanging_piece": "you left a piece hanging with {m}", "ignored_threat": "{m} missed your opponent's threat",
    "left_undefended": "{m} left a piece undefended", "allowed_fork": "{m} allowed a fork",
    "allowed_pin": "{m} allowed a pin", "allowed_mate": "{m} allowed a forced mate", "back_rank": "{m} allowed a back-rank mate",
    "missed_mate": "{m} missed a forced mate", "missed_capture": "{m} missed free material",
    "missed_win": "{m} missed a chance to win material", "missed_fork": "{m} missed a fork",
    "missed_threat": "{m} missed a strong attacking move", "lost_material": "{m} lost material in the exchanges",
    "gave_back_advantage": "{m} let your advantage slip", "development": "{m} fell behind in development"}
HOW = [("checkmate", "by checkmate"), ("on time", "on time"), ("resignation", "by resignation"), ("abandon", "by abandonment"),
       ("stalemate", "by stalemate"), ("repetition", "by repetition"), ("agreement", "by agreement"),
       ("insufficient", "by insufficient material"), ("50", "by the 50-move rule"), ("timeout vs", "on time vs insufficient material")]


def behind(cp):
    return "behind (−10 or worse)" if cp <= -1000 else f"behind ({fmt_ev(cp)})"


def ahead(cp):
    # evals are capped at ±10, so a capped value is a decisive edge but not always a forced mate
    return "+10 or more" if cp >= 1000 else fmt_ev(cp)


def evs(cp):
    if cp >= 1000:
        return "+10 or more for you"
    if cp <= -1000:
        return "+10 or more for them"
    return fmt_ev(cp)


WORDS = {2: "two", 3: "three", 4: "four"}


def net_listing(won, lost):
    """'a knight and two pawns' / 'a rook for a bishop', after cancelling pieces traded for each other."""
    from collections import Counter
    w, l = Counter(won), Counter(lost)
    w, l = w - l, l - w

    def say(c):
        order = sorted(c, key=lambda t: -VAL.get(t, 0))
        return " and ".join(f"a {NAME[t]}" if c[t] == 1 else f"{WORDS.get(c[t], c[t])} {NAME[t]}s" for t in order)
    return say(w) + (" for " + say(l) if l else "")


def mlabel(plies, i):
    """Move label for ply index i (0-based), with ?? / ? / ! like an annotated game."""
    p = plies[i]
    n = i // 2 + 1
    mark = {"blunder": "??", "mistake": "?", "great": "!", "brilliant": "!!"}.get(p["cls"], "")
    return f"{n}{'.' if p['side'] == 'white' else '…'} {p['san']}{mark}"



def swing(plies, t, me, start_eval):
    """A specific, checkable description of a decisive move with no named tactic: how the eval moved,
    any material the engine line wins afterwards, and (for your moves) the move that was needed."""
    p = plies[t]
    sg = 1 if me == "white" else -1
    theirs = p["side"] != me
    # both evals from the view of the side that gained
    before = (start_eval if t == 0 else plies[t - 1]["eval"]) * sg * (1 if theirs else -1)
    after = p["eval"] * sg * (1 if theirs else -1)
    m = mlabel(plies, t)
    who, whose = ("you", "your") if theirs else ("your opponent", "your opponent's")
    loser = "their" if theirs else "your"
    if before <= -100 and after <= 50:
        what = f"{m} cut {loser} edge from {fmt_ev(-before)} to {fmt_ev(-after) if after < -15 else 'equal'}"
    elif before <= -100:
        what = f"{m} threw away {loser} {fmt_ev(-before)} edge and left {who} {ahead(after)}"
    elif before < 100:
        what = f"{m} swung {'an equal' if abs(before) < 50 else 'a close'} game to {ahead(after)} for {who}"
    else:
        what = f"{m} took {whose} edge from {fmt_ev(before)} to {ahead(after)}"
    why = p.get("why") or {}
    gain = ""
    if why.get("pl"):
        board = chess.Board(START if t == 0 else plies[t - 1]["fen"])
        line = parse(board, why["pl"])
        won, lost, net, _ = tally(board, line, chess.WHITE if me == "white" else chess.BLACK, n=14)
        if not theirs:
            won, lost, net = lost, won, -net
        if net >= 2 and not any(x.promotion for x in line):
            gain = f"; in the engine line {who} {'win' if theirs else 'wins'} {net_listing(won, lost)}"
    if not theirs and p.get("best") and p["best"] != p["san"]:
        what += f" ({p['best']} was the move)"
    return what + gain

def verdict(g):
    plies, me = g["plies"], g["me"]
    sg = 1 if me == "white" else -1
    res = "D" if g["result"] == "1/2-1/2" else ("W" if (g["result"] == "1-0") == (me == "white") else "L")
    term = (g.get("termination") or "").lower()
    how = next((h for k, h in HOW if k in term), "")
    head = {"W": "You won", "L": "You lost", "D": "Draw"}[res]
    out = {"res": res, "head": head, "how": how, "comment": "", "focus": None}
    n = len(plies)
    if n < 6:
        out["comment"] = "A very short game, so there is not much to review."
        return out
    w = [win_pct(g.get("start_eval", 15) * sg)] + [win_pct(p["eval"] * sg) for p in plies]
    ev = [g.get("start_eval", 15) * sg] + [p["eval"] * sg for p in plies]
    mine = [i for i, p in enumerate(plies) if p["side"] == me]
    bad = [i for i in mine if plies[i]["cls"] in ("mistake", "blunder")]
    greats = [i for i in mine if plies[i]["cls"] == "great"]
    brills = [i for i in mine if plies[i]["cls"] == "brilliant"]
    good = sum(1 for i in mine if plies[i]["cls"] in ("brilliant", "great", "best", "excellent"))

    def ph(i):
        return plies[i].get("ph") or (plies[i].get("coach") or {}).get("phase") or phase(chess.Board(START if i == 0 else plies[i - 1]["fen"]))

    s = []
    if res == "W":
        # the opponent move whose swing, after your reply, helped you most
        cand = [(w[min(i + 2, n)] - w[i], i) for i, p in enumerate(plies) if p["side"] != me]
        gain, t = max(cand) if cand else (0, None)
        if t is not None and gain >= 20:
            low = min(range(t + 1), key=lambda k: w[k])
            if w[low] <= 30 and low > 0:
                s.append(f"Nice comeback: you were {behind(ev[low])} after move {(low + 1) // 2} and turned it around.")
            tag = (plies[t].get("coach") or {}).get("tag")
            what = THEIR[tag].format(m=mlabel(plies, t)) if tag in THEIR else swing(plies, t, me, g.get("start_eval", 15))
            reply = t + 1 < n and plies[t + 1]["cls"] in ("brilliant", "great", "best", "excellent", "good")
            if reply:
                s.append(f"The game turned in the {ph(t)}: {what}, and you made them pay with {mlabel(plies, t + 1)}.")
                out["focus"] = t + 2
            else:
                s.append(f"The game turned in the {ph(t)}: {what}.")
                out["focus"] = t + 1
        elif not bad:
            s.append(f"A clean game: no mistakes or blunders, and {good} of your {len(mine)} moves were best or excellent.")
        if "checkmate" in how and plies[-1]["side"] == me:
            s.append(f"You finished it with checkmate on move {(n + 1) // 2}.")
        elif how == "on time" and ev[-1] < -150:
            s.append(f"Your opponent's clock ran out while they were ahead ({evs(ev[-1])}).")
        if greats and len(s) < 2:
            s.append(f"You{' also' if s else ''} found {len(greats)} great move{'s' if len(greats) > 1 else ''}, like {mlabel(plies, greats[0])}.")
        if not s:
            s.append(f"A steady win: your chances never dropped below {round(min(w))}%." if min(w) >= 40 else "A back-and-forth game that you came out of on top.")
    elif res == "L":
        cand = [(w[i] - w[min(i + 2, n)], i) for i in mine]
        drop, t = max(cand) if cand else (0, None)
        top = max(range(t + 1), key=lambda k: w[k]) if t is not None else 0
        if t is not None and w[top] >= 75 and top > 0:
            s.append(f"You had this one: {ahead(ev[top])} after move {(top + 1) // 2}.")
        if t is not None and drop >= 20:
            tag = (plies[t].get("coach") or {}).get("tag")
            m = mlabel(plies, t)
            what = YOURS[tag].format(m=m) if tag in YOURS else swing(plies, t, me, g.get("start_eval", 15))
            s.append(f"The game turned in the {ph(t)} when {what}.")
            out["focus"] = t + 1
            before = [i for i in mine if i < t]
            if len(before) >= 5 and len(s) < 2:
                ok = sum(1 for i in before if plies[i]["cls"] in ("brilliant", "great", "best", "excellent"))
                if ok / len(before) >= 0.6:
                    s.append(f"Up to then, {ok} of your {len(before)} moves were best or excellent.")
        if how == "on time" and ev[-1] > 150:
            s.insert(0, f"Your clock ran out while you were ahead ({evs(ev[-1])}).")
        if not s:
            s.append(f"Your opponent kept control: your chances never got above {round(max(w))}%." if max(w) < 60 else
                     f"No single move lost it: your chances slipped away a little at a time after move {(top + 1) // 2}.")
    else:
        top = max(range(n + 1), key=lambda k: w[k])
        low = min(range(n + 1), key=lambda k: w[k])
        if w[low] <= 25 and low > 0:
            s.append(f"A good save: you were {behind(ev[low])} after move {(low + 1) // 2}.")
            out["focus"] = low
        elif w[top] >= 75 and top > 0:
            s.append(f"You had winning chances: {ahead(ev[top])} after move {(top + 1) // 2}.")
            out["focus"] = top
        else:
            s.append("A balanced game from start to finish.")
    if brills and mlabel(plies, brills[0]) not in " ".join(s[:2]):     # a brilliant move is always worth a sentence, on top of the usual two
        s = s[:2] + [f"You found a brilliant move: {mlabel(plies, brills[0])}." if len(brills) == 1
                     else f"You found {len(brills)} brilliant moves, like {mlabel(plies, brills[0])}."]
        out["comment"] = " ".join(s)
    else:
        out["comment"] = " ".join(s[:2])
    return out
