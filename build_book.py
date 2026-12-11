#!/usr/bin/env python3
"""Build data/book.json from the Lichess chess-openings dataset (CC0): every position reached on the way
through a named opening line, plus the opening name for the position where a named line ends.
Run once (or to refresh):  python build_book.py
"""
import io, json, urllib.request
import chess, chess.pgn, chess.polyglot

BASE = "https://raw.githubusercontent.com/lichess-org/chess-openings/master/{}.tsv"
book, names = set(), {}
for f in "abcde":
    text = urllib.request.urlopen(BASE.format(f), timeout=60).read().decode()
    for line in text.splitlines()[1:]:
        eco, name, pgn = line.split("\t")
        game = chess.pgn.read_game(io.StringIO(pgn))
        b = game.board()
        h = None
        for m in game.mainline_moves():
            b.push(m)
            h = chess.polyglot.zobrist_hash(b)
            book.add(h)
        if h is not None:
            names.setdefault(h, name)
out = {"positions": sorted(format(h, "x") for h in book), "names": {format(h, "x"): n for h, n in names.items()}}
json.dump(out, open("data/book.json", "w"), separators=(",", ":"))
print(len(book), "positions,", len(names), "named")
