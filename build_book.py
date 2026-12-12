#!/usr/bin/env python3
"""Build data/book.json from the Lichess chess-openings dataset (CC0): every position reached on the way
through a named opening line, how many named lines pass through it (a rough popularity measure), the most
common opening family among those lines, and the exact opening name for the position where a named line ends.
Run once (or to refresh):  python build_book.py
"""
import collections, io, json, urllib.request
import chess, chess.pgn, chess.polyglot

BASE = "https://raw.githubusercontent.com/lichess-org/chess-openings/master/{}.tsv"
book, names, count, fam = set(), {}, {}, collections.defaultdict(collections.Counter)
for f in "abcde":
    text = urllib.request.urlopen(BASE.format(f), timeout=60).read().decode()
    for line in text.splitlines()[1:]:
        eco, name, pgn = line.split("\t")
        game = chess.pgn.read_game(io.StringIO(pgn))
        b = game.board()
        h = None
        moves = list(game.mainline_moves())
        for m in moves:
            b.push(m)
            h = chess.polyglot.zobrist_hash(b)
            book.add(h)
            count[h] = count.get(h, 0) + 1
            fam[h][name.split(":")[0].strip()] += 1
        if h is not None:
            names.setdefault(h, name)
out = {"positions": {format(h, "x"): [count[h], fam[h].most_common(1)[0][0]] for h in sorted(book)},
       "names": {format(h, "x"): n for h, n in names.items()}}
json.dump(out, open("data/book.json", "w"), separators=(",", ":"))
print(len(book), "positions,", len(names), "named")
