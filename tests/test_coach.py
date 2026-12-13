"""Run with:  python -m unittest discover tests"""
import json, os, re, sys, unittest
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


FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


def annotated(gid):
    """A saved review, re-annotated from its stored engine lines (no engine needed)."""
    with open(os.path.join(FIXTURES, gid + ".json"), encoding="utf-8") as f:
        return coach.annotate_game(json.load(f))


def ply(game, move_no, san):
    i = next(i for i, p in enumerate(game["plies"]) if p["san"] == san and i // 2 + 1 == move_no)
    return i, game["plies"][i]


class Tactics(unittest.TestCase):
    """The explanations must not contradict the board or the engine line (reported over 200 games)."""

    def test_pinned_rook_that_can_take_the_pinner_is_not_called_stuck(self):
        # 32.Rac1 Qxc1 Rxc1: the "pinned" rook on f1 simply captures the queen
        g = annotated("99d63e8d-edc9-11f1-9a87-dac83501000f")
        _, p = ply(g, 32, "Rac1")
        text = " ".join(p["coach"]["notes"])
        self.assertNotIn("cannot move", text)
        self.assertNotIn("pin", text.lower())
        self.assertNotEqual(p["coach"]["tag"], "allowed_pin")

    def test_equal_queen_trade_is_not_a_win(self):
        # 9...Bb4+ : the better move Qg4 leads to Qxd1+ Rxd1, a queen trade
        g = annotated("0c88930a-f3a0-11f1-8c94-91998401000f")
        _, p = ply(g, 9, "Bb4+")
        text = " ".join(p["coach"]["notes"])
        self.assertNotEqual(p["coach"]["tag"], "missed_win")
        self.assertNotIn("win a queen", text)
        self.assertIn("trades it off", text)
        self.assertIn("Qxd1+ Rxd1", text)

    def test_every_claim_in_every_saved_note_matches_the_board(self):
        for gid in ("99d63e8d-edc9-11f1-9a87-dac83501000f", "0c88930a-f3a0-11f1-8c94-91998401000f", "6563b064-f6c8-11f1-9be8-d84f3601000f"):
            g = annotated(gid)
            for i, p in enumerate(g["plies"]):
                c = p.get("coach")
                if not c or "why" not in p:
                    continue
                before = chess.Board(chess.STARTING_FEN if i == 0 else g["plies"][i - 1]["fen"])
                mover = before.turn
                pl, bl = coach.parse(before, p["why"]["pl"]), coach.parse(before, p["why"]["bl"])
                text = " ".join(c["notes"])
                _, _, net_pl, _ = coach.tally(before, pl, mover)
                _, _, net_bl, _ = coach.tally(before, bl, mover)
                if c["tag"] == "allowed_pin":
                    s = chess.parse_square(re.search(r" on ([a-h][1-8]) to ", text).group(1))
                    a2 = coach.replay(before, pl[:2])
                    legal = [m for m in a2.legal_moves if m.from_square == s]
                    self.assertEqual("cannot move" in text, not legal, (gid, i, text))
                if c["tag"] == "missed_win":
                    self.assertGreaterEqual(net_bl, 2, (gid, i, text))
                    self.assertGreaterEqual(net_bl - net_pl, 2, (gid, i, text))
                    m = re.search(r"attacks the (\w+) on ([a-h][1-8])", text)
                    if m:
                        t = coach.replay(before, bl[:1]).piece_at(chess.parse_square(m.group(2)))
                        self.assertTrue(t and t.color != mover and chess.piece_name(t.piece_type) == m.group(1), (gid, i, text))
                if "wins it" in text or "wins one of them" in text:
                    self.assertLess(net_pl, 0, (gid, i, text))


class Synthetic(unittest.TestCase):
    """Small positions where the right answer is known."""

    def test_pinned_knight_cannot_move_but_pinned_rook_moves_along_the_pin(self):
        b = chess.Board("4k3/8/8/8/4r3/8/4N3/4K3 w - - 0 1")  # Ne2 pinned by Re4: no legal knight moves
        self.assertTrue(b.is_pinned(chess.WHITE, chess.E2))
        self.assertFalse([m for m in b.legal_moves if m.from_square == chess.E2])
        b = chess.Board("4k3/8/8/8/4r3/8/4R3/4K3 w - - 0 1")  # Re2 pinned by Re4: it can take or slide on the file
        self.assertTrue(b.is_pinned(chess.WHITE, chess.E2))
        self.assertTrue([m for m in b.legal_moves if m.from_square == chess.E2])

    def test_tally_stops_at_the_last_quiet_move(self):
        b = chess.Board("4k3/8/8/3q4/8/8/3R4/3RK3 w - - 0 1")
        line = [chess.Move.from_uci(u) for u in ("d2d5", "e8e7")]
        w, l, net, _ = coach.tally(b, line, chess.WHITE)
        self.assertEqual((w, l, net), ([chess.QUEEN], [], 9))
        # a trade: rook takes rook, king retakes, then a quiet move: material is even
        b = chess.Board("3rk3/8/8/8/8/8/8/3RK3 w - - 0 1")
        line = [chess.Move.from_uci(u) for u in ("d1d8", "e8d8", "e1e2")]
        w, l, net, _ = coach.tally(b, line, chess.WHITE)
        self.assertEqual((w, l, net), ([chess.ROOK], [chess.ROOK], 0))


if __name__ == "__main__":
    unittest.main()
