"""Run with:  python -m unittest discover tests"""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import chess
import coach


class LichessAccuracy(unittest.TestCase):
    """The cases from lila's modules/analyse/src/test/AccuracyPercentTest.scala (initial eval 15)."""
    CASES = [([], None), ([15], None), ([15, 15], (100, 1, 100, 1)), ([-900, -900], (10, 5, 100, 1)),
             ([15, 900], (100, 1, 10, 5)), ([-900, 0], (10, 5, 10, 5)), ([15] * 20, (100, 1, 100, 1)),
             ([15] * 20 + [-900], (50, 5, 100, 1)), ([15] * 21 + [900], (100, 1, 50, 5)),
             ([-50, 15] * 5, (76, 8, 76, 8)), ([-50, 15] * 50, (76, 8, 76, 8)),
             ([-135, 15] * 50, (54, 8, 54, 8)), ([-435, 15] * 50, (20, 8, 20, 8))]

    def test_lila_cases(self):
        for cps, exp in self.CASES:
            r = coach.lichess_accuracy([15] + cps)
            if exp is None:
                self.assertIsNone(r, cps)
            else:
                self.assertAlmostEqual(r["white"], exp[0], delta=exp[1], msg=str(cps)[:40])
                self.assertAlmostEqual(r["black"], exp[2], delta=exp[3], msg=str(cps)[:40])


class Grades(unittest.TestCase):
    def test_lichess_cutoffs(self):
        self.assertEqual(coach.classify(0, True), "best")
        self.assertEqual(coach.classify(1.9, False), "excellent")
        self.assertEqual(coach.classify(4.9, False), "good")
        self.assertEqual(coach.classify(5.0, False), "inaccuracy")
        self.assertEqual(coach.classify(10.0, False), "mistake")
        self.assertEqual(coach.classify(15.0, False), "blunder")


class Notes(unittest.TestCase):
    def note(self, fen, uci, prev_cap=None):
        b = chess.Board(fen)
        return coach.describe(b, chess.Move.from_uci(uci), b.turn, True, prev_cap)

    def test_develops(self):
        self.assertIn("Develops the knight to f3.", self.note(chess.STARTING_FEN, "g1f3"))

    def test_castles(self):
        fen = "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"
        self.assertTrue(self.note(fen, "e1g1")[0].startswith("Castles kingside."))

    def test_recapture(self):
        # 1.e4 d5 2.exd5 Qxd5: the queen takes back on d5
        fen = "rnbqkbnr/ppp1pppp/8/3P4/8/8/PPPP1PPP/RNBQKBNR b KQkq - 0 2"
        self.assertIn("Recaptures the pawn on d5.", self.note(fen, "d8d5", prev_cap="d5"))

    def test_checkmate(self):
        fen = "6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1"
        self.assertEqual(self.note(fen, "a1a8"), ["Checkmate."])


if __name__ == "__main__":
    unittest.main()
