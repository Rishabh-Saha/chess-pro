#!/usr/bin/env python3
"""Your opening notebook: what your own games say about the openings you play and the ones you meet.

usage: python notebook.py --out docs

Reads docs/index.json and docs/g/<id>.json (written by review.py) and writes docs/notebook.json. Nothing here
needs an engine: it only re-reads the evaluations and the best moves that are already saved with each game.

Two things come out of it, for all games, for rapid only and for blitz only:

  - lines: for every opening you play or face (by colour and opening family), your record, how the losses
    were spread between "already worse by move 10" and "lost later", how often you were the first to leave
    known theory and what that cost, and a few plain sentences that say what the games show.
  - spots: positions inside your first 12 moves that you reached more than once. If the move you keep
    choosing there costs you at least an inaccuracy on average, the spot is a "fix" (with the engine's choice
    and what happened each time); if you keep choosing a move that is as good as the engine's, it is a
    "keep". Fixes also come out as practice positions ("drills").

Every sentence is a count or an average over your games, with the number of games next to it. They are
patterns in a small sample, not proven causes.
"""
import argparse, collections, hashlib, json, os, sys

import chess

import coach

SPOT_PLIES = 24          # your first twelve moves
MIN_VISITS = 2           # a position counts as a spot when you reached it at least this often
FIX_LOSS = 5.0           # an inaccuracy or worse, on average, in win-chance points
KEEP_LOSS = 2.0          # "as good as the engine's choice"
MIN_FIX_N = 2            # times you chose the costly move
MIN_KEEP_N = 3
MAX_FIX, MAX_KEEP = 40, 20
FEW = 3                  # fewer games than this and a line is only listed
WORSE = -100             # centipawns, from your side, at move 10: "already clearly worse"
TAGLESS = ("other", None, "")


# ---------------------------------------------------------------- small helpers

def result(g):
    """W, D or L for the player."""
    r = g.get("result")
    if r == "1/2-1/2":
        return "D"
    won = (r == "1-0") == (g["me"] == "white")
    return "W" if r in ("1-0", "0-1") and won else "L"


def key_of(fen):
    """The position without the move counters, so the same position reached in a different order matches."""
    return " ".join(fen.split()[:4])


def line_text(sans):
    """['e4', 'd5', 'exd5'] -> '1.e4 d5 2.exd5'"""
    out = []
    for i, s in enumerate(sans):
        out.append(f"{i // 2 + 1}.{s}" if i % 2 == 0 else s)
    return " ".join(out)


def move_label(ply, san):
    """The move with its number: ply 3 'exd5' -> '2.exd5', ply 4 'Nf6' -> '2…Nf6'"""
    return f"{(ply + 1) // 2}.{san}" if ply % 2 == 1 else f"{ply // 2}…{san}"


def plural(n, word, many=None):
    return f"{n} {word if n == 1 else (many or word + 's')}"


def score(w, d, n):
    return round((w + d / 2) / n, 3) if n else None


def pct(x):
    return f"{round(100 * x)}%"


def side_eval(g, cp):
    """An evaluation from the player's side (positive is good for you)."""
    return cp if g["me"] == "white" else -cp


def ev10(g):
    return side_eval(g, g["plies"][19]["eval"]) if len(g["plies"]) >= 20 and g["plies"][19].get("eval") is not None else None


def family_of(g):
    oi = g.get("opening_info") or {}
    return oi.get("family") or (g.get("opening") or "Unknown opening")


def book_names(fen_after):
    """Is the position a named line in the opening book, and what is it called?"""
    pos, names = coach.book()
    h = chess.polyglot.zobrist_hash(chess.Board(fen_after))
    return (h in pos), (names.get(h) or (pos[h][1] if h in pos else None))


# ---------------------------------------------------------------- repeated positions

def visits(games):
    """Every move you made in your first twelve moves, except your first move or reply (the Openings page covers those), keyed by the position before it."""
    by = collections.defaultdict(list)
    for g in games:
        plies = g["plies"]
        for i, p in enumerate(plies[:SPOT_PLIES]):
            if p["side"] != g["me"] or i < 2 or not p.get("uci"):
                continue
            by[key_of(plies[i - 1]["fen"])].append(dict(
                gid=g["id"], ply=i + 1, san=p["san"], uci=p["uci"], cls=p["cls"], loss=p.get("loss") or 0.0, res=result(g),
                best=p.get("best"), best_uci=p.get("best_uci"), pv=p.get("pv") or [], alts=p.get("alts") or [],
                book=bool(p.get("book")), date=g.get("date") or "", opp=g["black"] if g["me"] == "white" else g["white"],
                me=g["me"], family=family_of(g), fen=plies[i - 1]["fen"], last=plies[i - 1].get("uci"),
                line=[q["san"] for q in plies[:i]], after=p["fen"]))
    return by


def spot_of(key, vs):
    """One position you reached several times: what you played each time, and what the engine preferred."""
    vs = sorted(vs, key=lambda v: (v["date"], v["gid"]), reverse=True)        # newest first
    top = vs[0]
    best_c = collections.Counter(v["best_uci"] for v in vs if v["best_uci"])
    best_uci = best_c.most_common(1)[0][0] if best_c else None
    best_v = next((v for v in vs if v["best_uci"] == best_uci), None)
    best_san = best_v["best"] if best_v else None
    moves = {}
    for v in vs:
        m = moves.setdefault(v["uci"], dict(san=v["san"], uci=v["uci"], n=0, loss=0.0, W=0, D=0, L=0, cls=collections.Counter(),
                                            book=v["book"], games=[]))
        m["n"] += 1
        m["loss"] += v["loss"]
        m[v["res"]] += 1
        m["cls"][v["cls"]] += 1
        m["games"].append(v["gid"])
    out = []
    for m in moves.values():
        m["avg_loss"] = round(m.pop("loss") / m["n"], 1)
        m["cls"] = m["cls"].most_common(1)[0][0]
        m["best"] = m["uci"] == best_uci
        out.append(m)
    out.sort(key=lambda m: (-m["n"], m["avg_loss"], m["uci"]))
    fix = [m for m in out if m["n"] >= MIN_FIX_N and m["avg_loss"] >= FIX_LOSS and not m["best"]]
    keep = [m for m in out if m["n"] >= MIN_KEEP_N and m["avg_loss"] <= KEEP_LOSS]
    if fix:
        kind, main = "fix", max(fix, key=lambda m: (m["n"] * m["avg_loss"], m["n"]))
    elif keep:
        kind, main = "keep", keep[0]
    else:
        return None
    ex = next(v for v in vs if v["uci"] == main["uci"])                          # the newest game with that move
    fam = collections.Counter(v["family"] for v in vs if v["uci"] == main["uci"]).most_common(1)[0]
    if kind == "keep" and fam[1] / len(vs) < 0.5:
        return None          # a position shared by many different openings says nothing about this one
    best_after = None
    if best_v:
        b = chess.Board(best_v["fen"])
        b.push_uci(best_uci)
        best_after = b.fen()
    in_book, book_name = book_names(best_after) if best_after else (False, None)
    sid = hashlib.sha1(key.encode()).hexdigest()[:10]
    return dict(id=sid, kind=kind, colour=top["me"], family=fam[0],
                fen=top["fen"], ply=ex["ply"], line=ex["line"], n=len(vs), moves=out,
                best=dict(san=best_san, uci=best_uci, book=in_book, name=book_name), main=main["uci"],
                cost=round(main["n"] * main["avg_loss"], 1) if kind == "fix" else 0.0,
                ex=dict(id=ex["gid"], ply=ex["ply"]), _v=ex, _alts=ex["alts"] or ([best_uci] if best_uci else []))


def spot_sentences(s):
    """Plain sentences for one spot."""
    m = next(x for x in s["moves"] if x["uci"] == s["main"])
    lead = f"After {line_text(s['line'])}" if s["line"] else "From the start"
    mine = move_label(s["ply"], m["san"])
    if s["kind"] == "fix":
        best = move_label(s["ply"], s["best"]["san"]) if s["best"]["san"] else None
        t = f"{lead} you played {mine} in {m['n']} of your {s['n']} games here. By the engine it cost you about {m['avg_loss']} win-chance points each time."
        if best:
            t += f" The engine's choice is {best}" + (" (a book move)." if s["best"]["book"] else ".")
        return t
    return (f"{lead} you play {mine} here ({m['n']} of {s['n']} games), and it is as good as the engine's choice "
            f"(about {m['avg_loss']} points lost on average).")


def drill_of(s):
    """A fix spot as a practice position, in the same shape as the positions made from your mistakes."""
    v = s["_v"]
    main = next(x for x in s["moves"] if x["uci"] == s["main"])
    return dict(id="nb-" + s["id"], g=v["gid"], ply=v["ply"], fen=v["fen"], last=v["last"], best=s["best"]["uci"], san=s["best"]["san"],
                alts=s["_alts"], line=(v["pv"] or [s["best"]["san"]])[:6], played=main["san"], cls=main["cls"], tag="opening",
                note=spot_sentences(s), date=v["date"], opp=v["opp"], src="opening", n=s["n"])


# ---------------------------------------------------------------- lines (colour and opening family)

def line_of(colour, family, games, spots, overall):
    n = len(games)
    r = collections.Counter(result(g) for g in games)
    w, d, l = r["W"], r["D"], r["L"]
    games = sorted(games, key=lambda g: (g.get("date") or "", g["id"]), reverse=True)
    accs = [g["accuracy"][g["me"]] for g in games if (g.get("accuracy") or {}).get(g["me"]) is not None]
    evs = [e for e in (ev10(g) for g in games) if e is not None]
    names = collections.defaultdict(lambda: collections.Counter())
    for g in games:
        names[(g.get("opening_info") or {}).get("name") or g.get("opening") or family][result(g)] += 1
    var = sorted(([nm, sum(c.values()), c["W"], c["D"], c["L"]] for nm, c in names.items()), key=lambda x: (-x[1], x[0]))[:6]
    starts = collections.Counter(tuple(q["san"] for q in g["plies"][:6]) for g in games if len(g["plies"]) >= 6)
    typical = list(starts.most_common(1)[0][0]) if starts else []
    exits = [g["opening_info"] for g in games if (g.get("opening_info") or {}).get("exit")]
    mine = [oi for oi in exits if oi.get("by") == "me"]
    lost = [g for g in games if result(g) == "L"]
    early = sum(1 for g in lost if ev10(g) is not None and ev10(g) <= WORSE)
    later = sum(1 for g in lost if ev10(g) is not None and ev10(g) > WORSE)
    tags = collections.Counter()
    for g in games:
        for p in g["plies"]:
            if p["side"] == g["me"] and p.get("ph") == "opening" and p["cls"] in ("inaccuracy", "mistake", "blunder"):
                t = (p.get("coach") or {}).get("tag")
                if t not in TAGLESS:
                    tags[t] += 1
    mine_spots = [s for s in spots if s["colour"] == colour and s["family"] == family]
    fixes = sorted((s for s in mine_spots if s["kind"] == "fix"), key=lambda s: (-s["cost"], s["id"]))
    keeps = sorted((s for s in mine_spots if s["kind"] == "keep"), key=lambda s: (-s["n"], s["id"]))
    sc = score(w, d, n)

    learn = []
    if n >= FEW:
        tail = f", against {pct(overall)} as {colour.capitalize()} overall" if overall is not None else ""
        learn.append(dict(k="record", t=f"{plural(n, 'game')}: {w} won, {d} drawn, {l} lost ({pct(sc)}){tail}."))
    if len(lost) >= 2 and early + later:
        learn.append(dict(k="early", t=f"Of your {plural(early + later, 'loss', 'losses')} with a move-10 evaluation, {early} {'was' if early == 1 else 'were'} already clearly worse by move 10 "
                                       f"(an opening problem) and {later} {'was' if later == 1 else 'were'} level or better then and lost later."))
    if len(mine) >= FEW:
        avg_exit = sum((o["exit"] + 1) // 2 for o in mine) / len(mine)
        cost = sum(o.get("loss") or 0 for o in mine) / len(mine)
        learn.append(dict(k="theory", t=f"You were the first to leave known theory in {len(mine)} of {len(exits)} games, around move {avg_exit:.0f}; "
                                        f"that move cost about {cost:.1f} win-chance points on average."))
    if tags:
        t, c = tags.most_common(1)[0]
        if c >= 2 and t in coach.LESSONS:
            learn.append(dict(k="slip", t=f"Your most frequent opening slip in this line: {coach.LESSONS[t][0].lower()} ({plural(c, 'time')}). {coach.LESSONS[t][1]}"))
    for s in fixes[:3]:
        learn.append(dict(k="fix", t=spot_sentences(s), spot=s["id"]))
    for s in keeps[:1]:
        learn.append(dict(k="keep", t=spot_sentences(s), spot=s["id"]))

    if n < FEW:
        status = "few"
    elif any(next(x for x in s["moves"] if x["uci"] == s["main"])["n"] >= 3 for s in fixes) or (l >= 3 and sc <= 0.4):
        status = "work"
    elif n >= 4 and sc >= 0.65 and not fixes:
        status = "strong"
    else:
        status = "ok"
    return dict(id=f"{colour}|{family}", colour=colour, family=family, n=n, W=w, D=d, L=l, score=sc, status=status,
                acc=round(sum(accs) / len(accs), 1) if accs else None, ev10=round(sum(evs) / len(evs)) if evs else None,
                var=var, typical=typical, left_me=len(mine), left_n=len(exits), early=early, later=later,
                learn=learn, spots=[s["id"] for s in fixes + keeps], games=[g["id"] for g in games],
                lost_pts=round(sum(s["cost"] for s in fixes), 1))


def build_set(games):
    by = visits(games)
    spots = []
    for key, vs in by.items():
        if len(vs) >= MIN_VISITS:
            s = spot_of(key, vs)
            if s:
                spots.append(s)
    fixes = sorted((s for s in spots if s["kind"] == "fix"), key=lambda s: (-s["cost"], s["id"]))[:MAX_FIX]
    keeps = sorted((s for s in spots if s["kind"] == "keep"), key=lambda s: (-s["n"], s["id"]))[:MAX_KEEP]
    spots = fixes + keeps
    overall = {}
    for c in ("white", "black"):
        gs = [g for g in games if g["me"] == c]
        r = collections.Counter(result(g) for g in gs)
        overall[c] = score(r["W"], r["D"], len(gs))
    groups = collections.defaultdict(list)
    for g in games:
        groups[(g["me"], family_of(g))].append(g)
    lines = [line_of(c, f, gs, spots, overall[c]) for (c, f), gs in groups.items()]
    order = {"work": 0, "ok": 1, "strong": 2, "few": 3}
    lines.sort(key=lambda x: (order[x["status"]], -x["lost_pts"], -x["n"], x["id"]))
    drills = [drill_of(s) for s in fixes]
    for s in spots:
        for k in ("_v", "_alts"):
            s.pop(k, None)
        s["moves"] = [dict(m, games=m["games"][:4]) for m in s["moves"]]
    return dict(n=len(games), overall=overall, lines=lines, spots=spots, drills=drills, fixes=[s["id"] for s in fixes])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="docs")
    a = ap.parse_args(argv)
    ip = os.path.join(a.out, "index.json")
    if not os.path.exists(ip):
        print(f"notebook: {ip} not found; run review.py first")
        return 1
    with open(ip, encoding="utf-8") as fh:
        idx = json.load(fh)
    games = []
    for s in idx.get("games", []):
        f = os.path.join(a.out, "g", s["id"] + ".json")
        if os.path.exists(f):
            with open(f, encoding="utf-8") as fh:
                games.append(json.load(fh))
    sets = {}
    for name, keep in (("all", lambda g: True), ("rapid", lambda g: g.get("time_class") == "rapid"), ("blitz", lambda g: g.get("time_class") == "blitz")):
        gs = [g for g in games if keep(g)]
        if gs:
            sets[name] = build_set(gs)
    out = dict(v=1, user=idx.get("user"), sets=sets)
    path = os.path.join(a.out, "notebook.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)
    a_ = sets.get("all", {})
    print(f"notebook: {len(games)} games, {len(a_.get('lines', []))} lines, {len(a_.get('spots', []))} repeated positions, {len(a_.get('drills', []))} drills")
    return 0


if __name__ == "__main__":
    sys.exit(main())
