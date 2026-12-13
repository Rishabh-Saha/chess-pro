"""Run with:  python -m unittest discover tests

review.py without Stockfish: the engine step is replaced by a saved review (tests/fixtures)."""
import copy, io, json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import chess.pgn
import review

FIX = os.path.join(os.path.dirname(__file__), "fixtures")
ME = "BongVoyage"
PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.10"]
[White "BongVoyage"]
[Black "{black}"]
[Result "1-0"]
[TimeControl "600"]
[EndTime "10:00:00 PST"]
{link}
1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# 1-0
"""


def pgn(black="SomeOpponent", link=None):
    return PGN.format(black=black, link=f'[Link "{link}"]' if link else "")


def read(text):
    return chess.pgn.read_game(io.StringIO(text))


def saved(name):
    with open(os.path.join(FIX, name + ".json"), encoding="utf-8") as f:
        return json.load(f)


class Patched(unittest.TestCase):
    """A temp output folder, no Stockfish and no network."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = self.tmp.name
        self.reviewed, self.fetched = [], []
        base = saved("99d63e8d-edc9-11f1-9a87-dac83501000f")

        def fake_review(engine, g, user, depth, tcl=None):
            game = copy.deepcopy(base)
            h = g.headers
            game.update(v=review.VERSION, depth=depth, white=h.get("White"), black=h.get("Black"),
                        me="white" if h.get("White", "").lower() == user.lower() else "black")
            self.reviewed.append(review.game_id(g))
            return game

        class Eng:
            id = {"name": "Fake"}
            def quit(self): pass

        self._old = (review.review, review.open_engine, review.fetch_games)
        review.review = fake_review
        review.open_engine = lambda threads: (Eng(), "Fake")
        review.fetch_games = lambda user, n: self.fetched
        self.addCleanup(lambda: setattr(review, "review", self._old[0]))
        self.addCleanup(lambda: setattr(review, "open_engine", self._old[1]))
        self.addCleanup(lambda: setattr(review, "fetch_games", self._old[2]))
        self.addCleanup(self.tmp.cleanup)
        os.makedirs(os.path.join(self.out, "g"))

    def run_main(self, *args):
        stderr, sys.stderr = sys.stderr, io.StringIO()
        try:
            code = review.main(["--user", ME, "--out", self.out, "--depth", "8", *args])
            return code, sys.stderr.getvalue()
        finally:
            sys.stderr = stderr

    def index(self):
        with open(os.path.join(self.out, "index.json"), encoding="utf-8") as f:
            return json.load(f)

    def files(self):
        return sorted(f[:-5] for f in os.listdir(os.path.join(self.out, "g")))

    def seed(self, ids, **extra):
        base = saved("99d63e8d-edc9-11f1-9a87-dac83501000f")
        for i in ids:
            game = {**base, "id": i, "v": review.VERSION, **extra}
            with open(os.path.join(self.out, "g", i + ".json"), "w", encoding="utf-8") as f:
                f.write(review.dump(game))

    def text(self, gid):
        with open(os.path.join(self.out, "g", gid + ".json"), encoding="utf-8") as f:
            return f.read()

    def pgn_file(self, *texts):
        path = os.path.join(self.out, "in.pgn")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n\n".join(texts))
        return path


class GameId(unittest.TestCase):
    def test_link_gives_the_chesscom_id(self):
        self.assertEqual(review.game_id(read(pgn(link="https://www.chess.com/game/live/12345"))), "12345")
        self.assertEqual(review.game_id(read(pgn(link="https://www.chess.com/game/live/12345/"))), "12345")

    def test_missing_link_gives_a_stable_id(self):
        a, b = review.game_id(read(pgn())), review.game_id(read(pgn()))
        self.assertEqual(a, b)
        self.assertTrue(a.startswith("local-"))
        self.assertNotEqual(a, review.game_id(read(pgn(black="Another"))))

    def test_unsafe_link_never_becomes_a_filename(self):
        self.assertTrue(review.game_id(read(pgn(link="https://x/../.."))).startswith("local-"))
        self.assertTrue(review.game_id(read(pgn(link="https://x/a b"))).startswith("local-"))


class CheckGame(unittest.TestCase):
    def test_valid_game(self):
        self.assertIsNone(review.check_game(read(pgn()), ME))
        self.assertIsNone(review.check_game(read(pgn()), ME.lower()))

    def test_reasons(self):
        self.assertIn("not a readable", review.check_game(None, ME))
        self.assertIn("no moves", review.check_game(read(PGN.format(black="x", link="").split("\n1.")[0] + "\n*\n"), ME))
        self.assertIn("did not play", review.check_game(read(pgn()), "someone else"))
        self.assertIn("PGN errors", review.check_game(read(pgn().replace("2. Qh5", "2. Qh9")), ME))
        self.assertIn("custom position", review.check_game(read(pgn().replace("[Result", '[FEN "8/8/8/8/8/8/8/K6k w - - 0 1"]\n[Result')), ME))
        self.assertIn("variant", review.check_game(read(pgn().replace("[Result", '[Variant "Chess960"]\n[Result')), ME))


class Import(Patched):
    def test_pgn_without_link_is_reviewed(self):
        code, _ = self.run_main("--pgn", self.pgn_file(pgn()))
        self.assertEqual(code, 0)
        self.assertEqual(len(self.files()), 1)
        self.assertTrue(self.files()[0].startswith("local-"))
        self.assertEqual(len(self.index()["games"]), 1)

    def test_importing_twice_makes_no_duplicates_and_no_reanalysis(self):
        path = self.pgn_file(pgn())
        self.run_main("--pgn", path)
        self.run_main("--pgn", path)
        self.assertEqual(len(self.files()), 1)
        self.assertEqual(len(self.reviewed), 1, "second import must reuse the saved review")
        self.assertEqual(len(self.index()["games"]), 1)

    def test_same_game_twice_in_one_file(self):
        code, err = self.run_main("--pgn", self.pgn_file(pgn(), pgn()))
        self.assertEqual(len(self.files()), 1)
        self.assertIn("same game twice", err)

    def test_import_keeps_existing_reviews_and_lists_them(self):
        self.seed(["aaa", "bbb", "ccc"])
        self.run_main("--pgn", self.pgn_file(pgn()))
        self.assertEqual(len(self.files()), 4)
        self.assertEqual(len(self.index()["games"]), 4)

    def test_failed_or_empty_import_deletes_nothing(self):
        self.seed(["aaa", "bbb"])
        for text in ("", "not a pgn at all", pgn(black="x").replace("BongVoyage", "Stranger"), pgn().replace("2. Qh5", "2. Qh9")):
            code, err = self.run_main("--pgn", self.pgn_file(text))
            self.assertEqual(code, 1, text[:30])
            self.assertEqual(self.files(), ["aaa", "bbb"], text[:30])
            self.assertIn("untouched", err)

    def test_skipped_games_are_logged_with_a_reason(self):
        _, err = self.run_main("--pgn", self.pgn_file(pgn(), pgn().replace("BongVoyage", "Stranger")))
        self.assertIn("did not play", err)
        self.assertEqual(len(self.files()), 1)


class Retention(Patched):
    def fetch(self, n, start=0):
        self.fetched = [(pgn(link=f"https://www.chess.com/game/live/{start + i}"), "rapid", None) for i in range(n)]

    def test_latest_games_are_kept_and_older_pruned(self):
        self.seed(["old1", "old2"])
        self.fetch(3)
        code, _ = self.run_main("--max-games", "3")
        self.assertEqual(code, 0)
        self.assertEqual(self.files(), ["0", "1", "2"])

    def test_empty_fetch_deletes_nothing(self):
        self.seed(["aaa", "bbb"])
        before = self.text("aaa")
        self.fetched = []
        code, _ = self.run_main()
        self.assertEqual(code, 0)
        self.assertEqual(self.files(), ["aaa", "bbb"])
        self.assertEqual(self.text("aaa"), before)

    def test_fetch_of_only_invalid_games_deletes_nothing(self):
        self.seed(["aaa"])
        self.fetched = [("garbage", "rapid", None)]
        self.run_main()
        self.assertEqual(self.files(), ["aaa"])

    def test_imported_games_survive_automatic_pruning(self):
        self.run_main("--pgn", self.pgn_file(pgn()))
        local = self.files()
        self.fetch(2)
        self.run_main("--max-games", "2")
        self.assertEqual(self.files(), sorted(["0", "1"] + local))

    def test_a_game_that_cannot_be_reviewed_now_keeps_its_old_file(self):
        self.seed(["7"], v=1)  # old review, and the new fetch cannot be reviewed within the time budget
        self.fetch(1, start=7)
        self.run_main("--time-budget", "0.0001")
        self.assertIn("7", self.files())


if __name__ == "__main__":
    unittest.main()
