"""Run with:  python -m unittest discover tests"""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import chess
import numpy as np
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


if __name__ == "__main__":
    unittest.main()
