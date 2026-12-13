"""Run with:  python -m unittest discover tests"""
import copy, io, json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import chess
import numpy as np
import coach
import signals


class Fit(unittest.TestCase):
    def test_recovers_known_effect(self):
        rng = np.random.default_rng(1)
        n = 20000
        x = rng.integers(0, 2, n).astype(float)
        z = rng.normal(size=n)
        y = (rng.random(n) < signals.sigmoid(-1.5 + 0.8 * x + 0.5 * z)).astype(float)
        X = np.column_stack([np.ones(n), z, x])
        b = signals.fit(X, y, lam=0.0)
        self.assertAlmostEqual(b[2], 0.8, delta=0.1)
        self.assertAlmostEqual(b[1], 0.5, delta=0.08)
        r, _, _ = signals.effect(X, b, 2)
        self.assertGreater(r, 1.6)

    def test_no_effect_gives_ratio_near_one(self):
        rng = np.random.default_rng(2)
        n = 20000
        x = rng.integers(0, 2, n).astype(float)
        y = (rng.random(n) < 0.2).astype(float)
        X = np.column_stack([np.ones(n), x])
        r, _, _ = signals.effect(X, signals.fit(X, y), 1)
        self.assertAlmostEqual(r, 1.0, delta=0.08)


class Loose(unittest.TestCase):
    def test_undefended_and_cheaper_attacker(self):
        # white knight on e5 attacked by the d6 pawn (cheaper); white rook a1 undefended but not attacked
        b = chess.Board("4k3/8/3p4/4N3/8/8/8/R3K3 w - - 0 1")
        self.assertEqual(set(signals.loose(b, chess.WHITE)), {chess.E5})
        # black queen on d8 attacked by the bishop on a5 and defended by the king: attacker is cheaper, so loose
        b = chess.Board("3qk3/8/8/B7/8/8/8/4K3 b - - 0 1")
        self.assertEqual(set(signals.loose(b, chess.BLACK)), {chess.D8})

    def test_defended_by_equal_is_safe(self):
        # knight on e5 attacked by a knight, defended by a pawn: not loose
        b = chess.Board("4k3/8/5n2/4N3/3P4/8/8/4K3 w - - 0 1")
        self.assertEqual(signals.loose(b, chess.WHITE), {})


class Judge(unittest.TestCase):
    def test_verdicts(self):
        self.assertEqual(signals.judge(1.5, 1.1, 2.0, 100), "danger")
        self.assertEqual(signals.judge(1.5, 0.9, 2.0, 100), "maybe")
        self.assertEqual(signals.judge(1.1, 1.02, 1.2, 100), "maybe")
        self.assertEqual(signals.judge(0.7, 0.5, 0.9, 100), "steady")
        self.assertEqual(signals.judge(2.0, 1.5, 3.0, 10), "too_few")


FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
IDS = ["99d63e8d-edc9-11f1-9a87-dac83501000f", "0c88930a-f3a0-11f1-8c94-91998401000f", "6563b064-f6c8-11f1-9be8-d84f3601000f"]


class InsufficientData(unittest.TestCase):
    """signals.py must write a valid signals.json, and exit cleanly, whatever data it is given."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = self.tmp.name
        os.makedirs(os.path.join(self.out, "g"))
        self.addCleanup(self.tmp.cleanup)

    def build(self, games, user="BongVoyage"):
        summaries = []
        for g in games:
            g = coach.annotate_game(g)
            with open(os.path.join(self.out, "g", g["id"] + ".json"), "w", encoding="utf-8") as f:
                json.dump(g, f)
            summaries.append(coach.summarize(g))
        with open(os.path.join(self.out, "index.json"), "w", encoding="utf-8") as f:
            json.dump(dict(user=user, games=summaries, puzzles=[]), f)

    def fixture(self, i=0, book=False):
        with open(os.path.join(FIXTURES, IDS[i] + ".json"), encoding="utf-8") as f:
            g = json.load(f)
        if book:  # only the moves that are still in the opening book
            g = coach.annotate_game(g)
            n = next(i for i, p in enumerate(g["plies"]) if not p.get("book"))
            self.assertGreaterEqual(n, 2)
            g["plies"] = g["plies"][:n]
        return g

    def run_main(self):
        stdout, sys.stdout = sys.stdout, io.StringIO()
        try:
            code = signals.main(["--out", self.out])
        finally:
            sys.stdout = stdout
        return code

    def result(self):
        with open(os.path.join(self.out, "signals.json"), encoding="utf-8") as f:
            return json.load(f)

    def check_valid(self, d, state):
        self.assertEqual(d["status"]["state"], state)
        self.assertTrue(d["status"]["message"])
        self.assertEqual(set(d["signals"]), set(signals.SIGNALS))
        self.assertTrue(all(v["verdict"] == "too_few" for v in d["signals"].values()))
        for key in ("totals", "labels", "months", "tags", "drills", "clear", "undecided"):
            self.assertIn(key, d)
        self.assertEqual(d["tags"], {})

    def test_zero_games(self):
        self.build([])
        self.assertEqual(self.run_main(), 0)
        d = self.result()
        self.check_valid(d, "insufficient")
        self.assertEqual(d["totals"]["moves"], 0)

    def test_no_index_at_all(self):
        self.assertEqual(self.run_main(), 0)
        self.assertFalse(os.path.exists(os.path.join(self.out, "signals.json")))

    def test_game_made_only_of_book_moves(self):
        self.build([self.fixture(book=True)])
        self.assertEqual(self.run_main(), 0)
        d = self.result()
        self.check_valid(d, "insufficient")
        self.assertEqual(d["totals"]["moves"], 0)

    def test_a_few_games_give_no_conclusions(self):
        self.build([self.fixture(i) for i in range(3)])
        self.assertEqual(self.run_main(), 0)
        d = self.result()
        self.check_valid(d, "insufficient")
        self.assertGreater(d["totals"]["moves"], 0)
        self.assertEqual(d["status"]["need_games"], signals.MIN_GAMES)
        self.assertIn("Not enough games", d["status"]["message"])

    def test_one_outcome_class_is_not_enough(self):
        rows = [dict(g=f"g{i % 12}", bad=False) for i in range(400)]
        self.assertEqual(signals.shortfall(rows)["state"], "insufficient")  # no mistakes at all
        rows = [dict(g=f"g{i % 12}", bad=True) for i in range(400)]
        self.assertEqual(signals.shortfall(rows)["state"], "insufficient")  # nothing but mistakes
        rows = [dict(g=f"g{i % 12}", bad=i % 3 == 0) for i in range(400)]
        self.assertIsNone(signals.shortfall(rows))

    def test_history_of_the_same_player_is_kept_and_another_players_is_not(self):
        self.build([self.fixture(i) for i in range(3)])
        old = dict(user="BongVoyage", months={"2026-10": {"n": 500, "k": 70, "sig": {}}})
        with open(os.path.join(self.out, "signals.json"), "w", encoding="utf-8") as f:
            json.dump(old, f)
        self.run_main()
        self.assertIn("2026-10", self.result()["months"])
        with open(os.path.join(self.out, "signals.json"), "w", encoding="utf-8") as f:
            json.dump(dict(old, user="SomeoneElse"), f)
        self.run_main()
        self.assertNotIn("2026-10", self.result()["months"])

    def test_model_failure_keeps_the_last_good_results(self):
        self.build([self.fixture(i) for i in range(3)])
        good = dict(v=1, user="BongVoyage", status=dict(state="ok"), signals={"fast": dict(n=100, verdict="danger")}, months={})
        with open(os.path.join(self.out, "signals.json"), "w", encoding="utf-8") as f:
            json.dump(good, f)
        real_short, real_model = signals.shortfall, signals.model
        signals.shortfall = lambda data: None  # pretend there is enough data
        signals.model = lambda rows: 1 / 0
        try:
            self.assertEqual(self.run_main(), 0)
        finally:
            signals.shortfall, signals.model = real_short, real_model
        self.assertEqual(self.result(), good)

    def test_model_failure_without_old_results_writes_an_explanation(self):
        self.build([self.fixture(i) for i in range(3)])
        real_short, real_model = signals.shortfall, signals.model
        signals.shortfall = lambda data: None
        signals.model = lambda rows: 1 / 0
        try:
            self.assertEqual(self.run_main(), 0)
        finally:
            signals.shortfall, signals.model = real_short, real_model
        self.check_valid(self.result(), "unavailable")

    def test_numpy_missing(self):
        self.build([self.fixture(i) for i in range(3)])
        real_short, real_np = signals.shortfall, signals.np
        signals.shortfall, signals.np = (lambda data: None), None
        try:
            self.assertEqual(self.run_main(), 0)
        finally:
            signals.shortfall, signals.np = real_short, real_np
        self.check_valid(self.result(), "unavailable")


if __name__ == "__main__":
    unittest.main()
