#!/usr/bin/env python3
"""Build a small copy of the site from the saved reviews in tests/fixtures, for the browser tests.

usage: python tests/e2e/build_site.py OUT_DIR

Copies the page and its assets from docs/, writes the index, the lessons and the signals the way review.py and
signals.py do, plus one extra blitz game so the time-control filter has something to filter."""
import copy, glob, json, os, shutil, sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path.insert(0, ROOT)
import coach, notebook, signals

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import siteguard
MARK = siteguard.MARK


def prepare(out):
    """Make OUT_DIR ready, deleting only what an earlier run of this script built (see siteguard.refusal)."""
    why = siteguard.refusal(out, ROOT)
    if why:
        sys.exit(f"refusing {out}: {why}")
    real = os.path.realpath(out)
    if os.path.isdir(real) and os.listdir(real):
        shutil.rmtree(real)   # it has the MARK: an earlier build of this script
    os.makedirs(os.path.join(real, "g"))
    open(os.path.join(real, MARK), "w").close()


out = sys.argv[1]
prepare(out)
for name in ("index.html", "board.js"):
    shutil.copy(os.path.join(ROOT, "docs", name), out)
for name in ("vendor", "pieces", "css", "js"):
    shutil.copytree(os.path.join(ROOT, "docs", name), os.path.join(out, name))
games = []
for f in sorted(glob.glob(os.path.join(ROOT, "tests", "fixtures", "*.json"))):
    with open(f, encoding="utf-8") as fh:
        games.append(coach.annotate_game(json.load(fh)))
games.sort(key=lambda g: g["date"], reverse=True)
for g in games:
    with open(os.path.join(out, "g", g["id"] + ".json"), "w", encoding="utf-8") as fh:
        json.dump(g, fh, ensure_ascii=False, separators=(",", ":"))
index = dict(user="BongVoyage", engine="Stockfish", generated="Dec 13, 00:00 UTC", pending=0,
             games=[coach.summarize(g) for g in games], puzzles=[p for g in games for p in coach.puzzles(g)])
with open(os.path.join(out, "index.json"), "w", encoding="utf-8") as fh:
    json.dump(index, fh, ensure_ascii=False, separators=(",", ":"))
with open(os.path.join(out, "lessons.json"), "w", encoding="utf-8") as fh:
    json.dump({k: list(v) for k, v in coach.LESSONS.items()}, fh)
signals.main(["--out", out])
notebook.main(["--out", out])
print(f"site with {len(games)} games, {len(index['puzzles'])} puzzles in {out}")
