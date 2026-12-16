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


class PhaseAccuracy(unittest.TestCase):
    def test_each_move_is_scored_once_in_its_own_phase(self):
        calls = []
        real = coach.lichess_accuracy
        coach.lichess_accuracy = lambda cps, white_first=True: (calls.append((list(cps), white_first)), {"white": 1, "black": 2})[1]
        try:
            cps = [0, 10, 20, 30, 40, 50, 60]
            phases = ["opening", "opening", "middlegame", "middlegame", "endgame", "endgame", "endgame"]
            out = coach.phase_accuracy(cps, phases)
        finally:
            coach.lichess_accuracy = real
        self.assertEqual(set(out), {"opening", "middlegame", "endgame"})
        # evals before the first ply and after the last ply of the phase, and who moves first
        self.assertEqual(calls, [([0, 10, 20], True), ([20, 30, 40], True), ([40, 50, 60], True)])
        moves = [k for cps_, _ in calls for k in range(cps_[0] // 10, cps_[-1] // 10)]
        self.assertEqual(sorted(moves), [0, 1, 2, 3, 4, 5], "every ply exactly once")

    def test_phase_that_starts_on_blacks_move(self):
        calls = []
        real = coach.lichess_accuracy
        coach.lichess_accuracy = lambda cps, white_first=True: (calls.append((list(cps), white_first)), {"white": 1, "black": 2})[1]
        try:
            coach.phase_accuracy([0, 1, 2, 3, 4, 5], ["opening", "opening", "opening", "middlegame", "middlegame", "middlegame"])
        finally:
            coach.lichess_accuracy = real
        self.assertEqual(calls, [([0, 1, 2, 3], True), ([3, 4, 5], False)])

    def test_short_games_and_one_move_phases_are_left_out(self):
        self.assertEqual(coach.phase_accuracy([15], ["opening"]), {})
        self.assertEqual(coach.phase_accuracy([15, 20], ["opening", "opening"]), {})
        # three moves: two in the opening, one in the middlegame (too few to score)
        self.assertEqual(set(coach.phase_accuracy([15, 20, 25, 30], ["opening", "opening", "middlegame", "middlegame"])), {"opening"})
        self.assertEqual(set(coach.phase_accuracy([15, 20, 25, 30, 35], ["opening"] * 4 + ["middlegame"])), {"opening"})

    def test_the_opening_blunder_counts_in_the_opening(self):
        # 10...Kd8 is the last opening move: opening accuracy was shown as 66.0 and is really 19.6
        with open(os.path.join(FIXTURES, "6563b064-f6c8-11f1-9be8-d84f3601000f.json"), encoding="utf-8") as f:
            stored = json.load(f)
        g = coach.annotate_game(json.loads(json.dumps(stored)))
        self.assertEqual(g["acc_phase"]["opening"]["black"], 19.6)
        self.assertEqual(g["accuracy"], stored["accuracy"], "overall accuracy must not change")


class MaterialWording(unittest.TestCase):
    """Review finding 5: a missed win reports what the engine line gains, never the material balance."""
    def test_a_missed_win_reports_the_gain_not_the_balance(self):
        path = os.path.join(os.path.dirname(__file__), "regress", "da219327-f6b6-11f1-9337-ac181801000f.json")
        with open(path, encoding="utf-8") as f:
            g = coach.annotate_game(json.load(f))
        text = " ".join(g["plies"][34]["coach"]["notes"])      # 18.Qf6+ (ply 35): White starts 7 points behind and the line gains 4
        self.assertIn("a net gain of 4 points of material", text)
        self.assertNotIn("material up", text)
        every = [n for p in g["plies"] for n in (p.get("coach") or {}).get("notes", [])]
        self.assertEqual([n for n in every if "points of material up" in n], [], "no note calls a gain the final balance")


def regress(gid, edit=None):
    with open(os.path.join(os.path.dirname(__file__), "regress", gid + ".json"), encoding="utf-8") as f:
        g = json.load(f)
    if edit:
        edit(g)
    return coach.annotate_game(g)


class Brilliant(unittest.TestCase):
    """A best or near-best move that leaves material en prise is Brilliant (!!), as on Chess.com. The rule is an approximation:
    a game where Chess.com awards one (9...Nd4 against sof2an0) must be found, and the false alarms of the first version must not."""
    NEWSTYLE = "d3ff953c-f7cb-11f1-8e5e-f3c8c601000f"

    def test_the_move_chess_com_calls_brilliant_is_found_and_is_the_only_one(self):
        g = regress(self.NEWSTYLE)
        p = g["plies"][17]                                                   # 9...Nd4
        self.assertEqual((p["san"], p["cls"]), ("Nd4", "brilliant"))
        self.assertEqual(coach.mlabel(g["plies"], 17), "9… Nd4!!")
        text = " ".join(p["coach"]["notes"])
        self.assertIn("bishop on e2", text)
        self.assertIn("Bb3", text)                                           # the engine's reply: it does not take the bishop
        self.assertEqual([sum(1 for q in g["plies"] if q["cls"] == "brilliant")], [1])
        self.assertEqual((g["counts"]["black"]["brilliant"], g["counts"]["white"]["brilliant"]), (1, 0))
        self.assertIn("9… Nd4!!", g["verdict"]["comment"])

    def test_an_already_decided_game_or_a_losing_move_is_not_brilliant(self):
        def winning_already(g): g["plies"][16]["eval"] = -900                # Black was +9 before the move
        def losing_after(g): g["plies"][17]["eval"] = 400                    # and the move leaves Black clearly worse
        for edit in (winning_already, losing_after):
            self.assertNotEqual(regress(self.NEWSTYLE, edit)["plies"][17]["cls"], "brilliant", edit.__name__)

    def test_king_moves_and_castling_are_never_brilliant(self):
        g = regress("baab5494-edb5-11f1-a213-cdcce301000f")                  # 31.Kg1 was flagged by the first version
        self.assertEqual(g["plies"][60]["san"], "Kg1")
        self.assertNotEqual(g["plies"][60]["cls"], "brilliant")
        self.assertEqual(sum(1 for p in g["plies"] if p["cls"] == "brilliant" and p["san"].startswith(("K", "O-O"))), 0)

    def test_a_promotion_that_wins_a_rook_is_not_a_sacrifice(self):
        g = regress("e496db44-e5bc-11f1-9d92-b8bff601000f")                  # 12.dxc8=Q+ trades queens but wins a rook and promotes
        self.assertTrue(g["plies"][22]["san"].startswith("dxc8=Q"))
        self.assertNotEqual(g["plies"][22]["cls"], "brilliant")
        b = chess.Board("1r1q2k1/2P5/8/8/8/8/8/4K3 w - - 0 1")
        net, at, got = coach.left_en_prise(b, chess.Move.from_uci("c7b8q"), chess.WHITE)
        self.assertEqual(got, 13)                                            # the rook, plus a pawn becoming a queen
        self.assertLess(net, coach.BRILLIANT_AT_LEAST)

    def test_exchange_counts_captures_and_recaptures_with_legal_moves(self):
        self.assertEqual(coach.exchange(chess.Board("4k3/8/8/3n4/4P3/8/8/4K3 w - - 0 1"), chess.D5), 3)      # a loose knight
        self.assertEqual(coach.exchange(chess.Board("4k3/8/2p5/3n4/4P3/8/8/4K3 w - - 0 1"), chess.D5), 2)    # exd5 cxd5: a knight for a pawn
        self.assertEqual(coach.exchange(chess.Board("4r1k1/8/8/3n4/8/4N3/8/4K3 w - - 0 1"), chess.D5), 0)    # the only attacker is pinned
        self.assertEqual(coach.exchange(chess.Board("4k3/8/8/8/8/8/8/4K3 w - - 0 1"), chess.D5), 0)          # nothing there

    def test_notify_mentions_brilliant_moves(self):
        import notify
        g = regress(self.NEWSTYLE)
        g["white"] = "sof2an0"
        self.assertIn("1 brilliant move", notify.line(g)[1])


if __name__ == "__main__":
    unittest.main()


class Forks(unittest.TestCase):
    """A fork is named only when the engine line proves it: two targets worth winning (the king counts), a forking piece
    that cannot be taken for free, and a line that then wins one of them. Game d3ff953c has three forks by you, and the
    opponent's 19.h4 that allowed the last one (the four positions Chess.com comments on)."""
    GAME = "d3ff953c-f7cb-11f1-8e5e-f3c8c601000f"

    def test_your_three_forks_are_named_with_what_they_win(self):
        g = regress(self.GAME)
        want = {19: ("Nxc2+", "gives check and attacks the rook on a1", "Nxa1", "6"),
                27: ("Nc2+", "gives check and attacks the queen on e3", "Nxe3", "6"),
                37: ("Qxg2+", "gives check and attacks the rook on h1", "Qxh1+", "6")}
        for i, (san, does, cash, net) in want.items():
            p = g["plies"][i]
            self.assertEqual((p["san"], p["coach"].get("tactic")), (san, "fork"), i)
            text = p["coach"]["notes"][0]
            self.assertIn(f"{san} is a fork: it {does}", text)
            self.assertIn(cash, text)
            self.assertIn(f"a net gain of about {net} points of material", text)
            self.assertTrue(text.endswith("Nicely spotted."), "praise only for your own move")
            self.assertEqual(p["coach"]["aim"], sorted(p["coach"]["aim"]))
            self.assertFalse(any("at once" in n for n in p["coach"]["notes"]), "the plain 'attacks both' note is replaced")

    def test_the_squares_the_fork_hits_are_stored_for_the_board_arrows(self):
        g = regress(self.GAME)
        self.assertEqual([g["plies"][i]["coach"]["aim"] for i in (19, 27, 37)], [["a1", "e1"], ["e1", "e3"], ["d2", "h1"]])
        self.assertNotIn("aim", g["plies"][36]["coach"], "the move that allows a fork draws nothing: the fork is the next move")

    def test_the_opponents_move_that_allows_it_says_what_you_can_win(self):
        p = regress(self.GAME)["plies"][36]                                  # 19.h4
        self.assertEqual((p["san"], p["cls"], p["coach"].get("tactic")), ("h4", "good", "allowed_fork"))
        text = p["coach"]["notes"][0]
        self.assertIn("h4 allows a fork: Qxg2+ gives check and attacks the rook on h1", text)
        self.assertIn("you win the rook on h1", text)

    def test_the_recapture_is_part_of_the_story(self):
        text = regress(self.GAME)["plies"][27]["coach"]["notes"][0]          # Nc2+ wins the queen, the knight is lost in return
        self.assertIn("win the queen on e3 but lose the knight that took it", text)

    def test_the_opponents_fork_is_told_about_them_and_without_praise(self):
        g = regress("07a849c1-f5f8-11f1-b4e6-9376db01000f")
        p = g["plies"][15]                                                   # their Nxc2+ against your king on e1 and rook on a1
        self.assertEqual((p["san"], p["side"] == g["me"], p["coach"].get("tactic")), ("Nxc2+", False, "fork"))
        text = p["coach"]["notes"][0]
        self.assertIn("Nxc2+ is a fork: it gives check and attacks the rook on a1", text)
        self.assertIn("they win the rook on a1", text)
        self.assertNotIn("Nicely spotted", text)

    def board_and_line(self):
        g = regress(self.GAME)
        before = chess.Board(g["plies"][18]["fen"])                          # before 10...Nxc2+
        return before, coach.parse(before, g["plies"][19]["pv"])

    def test_fork_line_unit(self):
        before, line = self.board_and_line()
        f = coach.fork_line(before, line, chess.BLACK)
        self.assertEqual((f["cash"][1], f["cash"][2], f["check"]), (chess.A1, chess.ROOK, True))

    def test_a_forking_piece_that_can_be_taken_for_free_is_not_a_fork(self):
        before, line = self.board_and_line()
        before.set_piece_at(chess.B1, chess.Piece(chess.PAWN, chess.WHITE))  # a pawn now guards c2
        self.assertIsNone(coach.fork_line(before, line, chess.BLACK))

    def test_a_line_that_does_not_cash_in_is_not_a_fork(self):
        before, line = self.board_and_line()
        self.assertIsNone(coach.fork_line(before, line[:2], chess.BLACK), "too short to prove anything")

    def line(self, fen, sans):
        b = chess.Board(fen)
        line = coach.parse(b, sans)
        self.assertEqual(len(line), len(sans), "the test line must be legal")
        return b, line

    # a knight on b4 can fork the king on e1 and the rook on a1 from c2 (a pawn on d3 guards c2)
    FORKFEN = "7k/8/8/8/1n6/3p4/B6P/R3K3 b - - 0 1"

    def test_a_constructed_fork_is_found(self):
        b, line = self.line(self.FORKFEN, ["Nc2+", "Kd2", "Nxa1", "Kxd3", "Nb3", "Kc3"])
        f = coach.fork_line(b, line, chess.BLACK)
        self.assertEqual((f["cash"][1], f["cash"][2], f["net"], f["check"]), (chess.A1, chess.ROOK, 4, True))

    def test_winning_something_else_is_not_cashing_in_the_fork(self):
        b, line = self.line(self.FORKFEN, ["Nc2+", "Kd2", "Nb4", "Ke3", "Nxa2", "Kf4"])    # the bishop on a2 falls, the forked rook does not
        self.assertIsNone(coach.fork_line(b, line, chess.BLACK))

    def test_an_even_trade_is_not_a_win(self):
        b, line = self.line("6k1/8/8/8/1n6/3p4/7P/B3K2R b - - 0 1", ["Nc2+", "Kd2", "Nxa1", "Rxa1", "Kg7", "Kxd3"])   # the bishop is taken, the knight is lost in return
        self.assertIsNone(coach.fork_line(b, line, chess.BLACK))

    def test_a_capture_the_line_has_not_settled_is_not_claimed(self):
        fen = "7k/8/8/8/1n6/3p4/2Q4P/R3K3 b - - 0 1"                           # Nxc2+ takes a queen; the rook falls on the last move shown
        b, line = self.line(fen, ["Nxc2+", "Kd1", "Nxa1"])
        self.assertIsNone(coach.fork_line(b, line, chess.BLACK), "no quiet move follows, so nothing past the queen is counted")
        b, line = self.line(fen, ["Nxc2+", "Kd1", "Nxa1", "Kd2", "Kg7"])
        self.assertEqual(coach.fork_line(b, line, chess.BLACK)["cash"][1], chess.A1, "once the line settles, it is")

    def test_attacking_one_piece_is_a_threat_not_a_fork(self):
        b, line = self.line("7k/8/r7/8/8/8/8/4KB2 w - - 0 1", ["Bc4", "Kg7", "Bxa6", "Kf6", "Kd2", "Ke5"])
        self.assertIsNone(coach.fork_line(b, line, chess.WHITE))

    def test_a_king_never_forks(self):
        b, line = self.line("k7/8/8/2n1n3/8/4K3/8/8 w - - 0 1", ["Kd4", "Nb3+", "Kxe5", "Nc5", "Kd5", "Nb7"])   # Kd4 attacks two loose knights
        self.assertIsNone(coach.fork_line(b, line, chess.WHITE))

    def test_grades_are_not_changed_by_the_fork_notes(self):
        g = regress(self.GAME)
        self.assertEqual([g["plies"][i]["cls"] for i in (19, 27, 36, 37)], ["best", "best", "good", "best"])


class Hanging(unittest.TestCase):
    """A move graded Good or Excellent that leaves a piece to be won (on a simple count), when the engine's move would not
    have, gets a warning. Game fdd6588e: 13.Qh5 left the rook on a1 to the bishop on d4 and was graded Excellent because
    the game was already lost."""
    GAME = "fdd6588e-f90d-11f1-b094-d1b8d701000f"
    FEN = "r1bq1rk1/ppp2ppp/3p4/3Np3/1PPbP3/P2P3P/3BQ1P1/R3KB1n w Q - 0 13"   # before 13.Qh5

    def test_the_move_in_the_game_is_warned_about_and_keeps_its_grade(self):
        p = regress(self.GAME)["plies"][24]
        self.assertEqual((p["san"], p["cls"], p["loss"]), ("Qh5", "excellent", 1.2))
        self.assertEqual(p["coach"]["warn"], {"kind": "hangs", "piece": "rook", "sq": "a1"})
        text = p["coach"]["notes"][0]
        self.assertIn("Qh5 leaves your rook on a1 attacked by the bishop on d4, and nothing defends it", text)
        self.assertIn("On a simple count, Bxa1 wins 5 points", text)
        self.assertIn("O-O-O would have kept it safe", text)

    def test_the_same_move_by_the_opponent_is_told_as_a_chance(self):
        def flip(g): g["me"] = "black"
        p = regress(self.GAME, flip)["plies"][24]
        text = p["coach"]["notes"][0]
        self.assertIn("Qh5 leaves their rook on a1", text)
        self.assertIn("you can win 5 points with Bxa1", text)
        self.assertNotIn("would have kept it safe", text)

    def test_best_moves_and_moves_that_hang_nothing_get_no_warning(self):
        g = regress(self.GAME)
        warned = [p["san"] for p in g["plies"] if p.get("coach", {}).get("warn")]
        self.assertEqual(warned.count("Qh5"), 1)
        for p in g["plies"]:
            if p.get("coach", {}).get("warn"):
                self.assertIn(p["cls"], ("good", "excellent"))

    def test_unit(self):
        b = chess.Board(self.FEN)
        qh5, castle, qe3 = (chess.Move.from_uci(u) for u in ("e2h5", "e1c1", "e2e3"))
        self.assertEqual(coach.hang_note(b, qh5, castle, chess.WHITE, True)[1]["sq"], "a1")
        self.assertIsNone(coach.hang_note(b, qh5, qh5, chess.WHITE, True), "the engine's own move")
        self.assertIsNone(coach.hang_note(b, qh5, qe3, chess.WHITE, True), "the engine's move leaves the rook hanging just the same")
        self.assertIsNone(coach.hang_note(b, castle, qh5, chess.WHITE, True), "castling hangs nothing")

    def test_a_defended_piece_that_loses_only_the_exchange_is_not_hanging(self):
        b = chess.Board(self.FEN)
        b.set_piece_at(chess.B1, chess.Piece(chess.ROOK, chess.WHITE))       # Rb1 now guards a1: Bxa1 Rxa1 wins 5 and loses 3
        self.assertEqual(coach.left_en_prise(b, chess.Move.from_uci("e2h5"), chess.WHITE)[0], 2)
        ra2 = chess.Move.from_uci("a1a2")                                     # a move that leaves nothing at all: the gap is only 2 points
        self.assertEqual(coach.left_en_prise(b, ra2, chess.WHITE)[0], 0)
        self.assertIsNone(coach.hang_note(b, chess.Move.from_uci("e2h5"), ra2, chess.WHITE, True), "a 2-point loss is not worth a warning")

    def test_a_capture_that_does_not_answer_a_check_is_not_available(self):
        # Black's queen on g2 is attacked by the rook on g1; Re8+ gives check, and Rxg2 would not answer it
        b = chess.Board("r6k/8/8/8/8/8/6q1/4K1R1 b - - 0 1")
        self.assertIsNone(coach.hang_note(b, chess.Move.from_uci("a8e8"), chess.Move.from_uci("g2g1"), chess.BLACK, True))
        quiet = coach.hang_note(b, chess.Move.from_uci("h8g8"), chess.Move.from_uci("g2g1"), chess.BLACK, True)
        self.assertEqual(quiet[1]["sq"], "g2", "the same queen is hanging after a move that gives no check")
