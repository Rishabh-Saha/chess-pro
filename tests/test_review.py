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
            me = "white" if h.get("White", "").lower() == user.lower() else "black"
            game.update(v=review.VERSION, depth=depth, white=h.get("White"), black=h.get("Black"), result=h.get("Result"),
                        me=me, alts_for=me, user=user)
            self.reviewed.append(review.game_id(g))
            return game

        class Eng:
            id = {"name": "Fake"}
            def quit(self): pass

        self.upgraded = []

        def fake_upgrade(engine, game):
            self.upgraded.append(game["me"])
            game["alts_for"] = game["me"]
            return 0

        self._old = (review.review, review.open_engine, review.fetch_games, review.upgrade_alts)
        review.review = fake_review
        review.upgrade_alts = fake_upgrade
        review.open_engine = lambda threads: (Eng(), "Fake")
        review.fetch_games = lambda user, n: self.fetched
        self.addCleanup(lambda: setattr(review, "review", self._old[0]))
        self.addCleanup(lambda: setattr(review, "open_engine", self._old[1]))
        self.addCleanup(lambda: setattr(review, "fetch_games", self._old[2]))
        self.addCleanup(lambda: setattr(review, "upgrade_alts", self._old[3]))
        self.addCleanup(self.tmp.cleanup)
        os.makedirs(os.path.join(self.out, "g"))

    def run_main(self, *args, user=ME, depth="8"):
        stdout, stderr, sys.stdout, sys.stderr = sys.stdout, sys.stderr, io.StringIO(), io.StringIO()
        try:
            code = review.main(["--user", user, "--out", self.out, "--depth", depth, *args])
            return code, sys.stderr.getvalue()
        finally:
            sys.stdout, sys.stderr = stdout, stderr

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


class Caching(Patched):
    OPP = "SomeOpponent"

    def saved(self, gid):
        with open(os.path.join(self.out, "g", gid + ".json"), encoding="utf-8") as f:
            return json.load(f)

    def test_unchanged_setup_reuses_every_review(self):
        path = self.pgn_file(pgn())
        self.run_main("--pgn", path)
        self.run_main("--pgn", path)
        self.assertEqual(len(self.reviewed), 1)
        self.assertEqual(self.upgraded, [])

    def test_a_deeper_request_reanalyses_and_a_shallower_one_does_not(self):
        path = self.pgn_file(pgn())
        self.run_main("--pgn", path, depth="8")
        self.run_main("--pgn", path, depth="6")
        self.assertEqual(len(self.reviewed), 1, "a deeper saved review is good enough")
        self.run_main("--pgn", path, depth="12")
        self.assertEqual(len(self.reviewed), 2, "a shallower saved review must be redone")
        self.assertEqual(self.saved(self.files()[0])["depth"], 12)
        self.run_main("--pgn", path, depth="12")
        self.assertEqual(len(self.reviewed), 2)

    def test_old_version_is_reanalysed(self):
        path = self.pgn_file(pgn())
        self.run_main("--pgn", path)
        gid = self.files()[0]
        game = self.saved(gid)
        game["v"] = review.VERSION - 1
        with open(os.path.join(self.out, "g", gid + ".json"), "w", encoding="utf-8") as f:
            f.write(review.dump(game))
        self.run_main("--pgn", path)
        self.assertEqual(len(self.reviewed), 2)

    def test_switching_player_gives_the_other_side_without_a_new_review(self):
        path = self.pgn_file(pgn())
        self.run_main("--pgn", path)
        gid = self.files()[0]
        self.assertEqual(self.saved(gid)["me"], "white")
        code, err = self.run_main("--pgn", path, user=self.OPP)
        self.assertEqual(code, 0, err)
        self.assertEqual(len(self.reviewed), 1, "engine lines are reused")
        game = self.saved(gid)
        self.assertEqual((game["me"], game["user"], game["alts_for"]), ("black", self.OPP, "black"))
        self.assertEqual(self.upgraded, ["black"], "top-three alternatives are computed for the new player's side")
        idx = self.index()
        self.assertEqual(idx["user"], self.OPP)
        self.assertEqual([g["me"] for g in idx["games"]], ["black"])
        # and back again
        self.run_main("--pgn", path)
        self.assertEqual(self.saved(gid)["me"], "white")
        self.assertEqual(len(self.reviewed), 1)

    def test_the_winner_never_sees_the_losers_review(self):
        path = self.pgn_file(pgn())  # BongVoyage won 1-0
        self.run_main("--pgn", path)
        self.run_main("--pgn", path, user=self.OPP)
        g = self.index()["games"][0]
        self.assertEqual((g["me"], g["result"]), ("black", "1-0"))  # the opponent lost: the page shows it from their side

    def test_index_only_lists_the_players_own_games(self):
        stranger = pgn(black="Alice").replace(ME, "Bob")
        self.run_main("--pgn", self.pgn_file(pgn(), stranger), user=ME)
        self.assertEqual(len(self.index()["games"]), 1)
        self.assertEqual(len(self.files()), 1)  # the stranger's game was skipped on import

    def test_other_players_reviews_are_not_listed_or_pruned(self):
        self.seed(["x1"], white="Bob", black="Alice", me="white")
        self.seed(["x2"], white=ME, black="Alice", me="white")
        self.fetched = [(pgn(link="https://www.chess.com/game/live/1"), "rapid", None)]
        self.run_main("--max-games", "1")
        self.assertEqual(self.files(), ["1", "x1"], "own old game pruned, other player's kept")
        self.assertEqual([g["id"] for g in self.index()["games"]], ["1"])

    def test_signal_history_does_not_carry_over_between_players(self):
        import signals
        old = {"user": ME, "months": {"2026-11": {"n": 5, "k": 1, "sig": {}}}}
        self.assertEqual(signals.history_for(old, ME.lower()), old["months"])
        self.assertIsNone(signals.history_for(old, "SomeoneElse"))
        self.assertEqual(signals.history_for({"months": {"a": 1}}, ME), {"a": 1})  # a file from before users were recorded


class UpgradeAlts(unittest.TestCase):
    def test_alternatives_are_recomputed_for_the_new_side_only(self):
        import chess.engine

        class Eng:
            calls = []
            def analyse(self, board, limit, multipv=1):
                self.calls.append((board.fen(), multipv))
                moves = list(board.legal_moves)[:3]
                cps = [100, 90, -300]  # the third move is far worse than the best
                return [dict(pv=[m], score=chess.engine.PovScore(chess.engine.Cp(c), board.turn)) for m, c in zip(moves, cps)]

        start = chess.Board()
        e4 = chess.Move.from_uci("e2e4")
        after = start.copy(); after.push(e4)
        game = dict(me="black", alts_for="white", plies=[
            dict(side="white", loss=9.0, fen=after.fen(), uci="e2e4"),
            dict(side="black", loss=0.0, fen=after.fen(), uci="e7e5"),
            dict(side="black", loss=12.0, fen=after.fen(), uci="a7a6"),
        ])
        eng = Eng()
        n = review.upgrade_alts(eng, game)
        self.assertEqual(n, 1, "only the new player's inaccuracies and worse")
        self.assertEqual(eng.calls, [(after.fen(), 3)])
        self.assertNotIn("alts", game["plies"][0])
        self.assertEqual(len(game["plies"][2]["alts"]), 2, "the two moves within 5 win-chance points of the best")
        self.assertEqual(game["alts_for"], "black")

    def engine(self):
        import chess.engine

        class Eng:
            def analyse(self, board, limit, multipv=1):
                moves = list(board.legal_moves)[:3]
                cps = [100, 90, -300]
                return [dict(pv=[m], score=chess.engine.PovScore(chess.engine.Cp(c), board.turn)) for m, c in zip(moves, cps)][:multipv]
        return Eng()

    def after_e4(self):
        after = chess.Board()
        after.push(chess.Move.from_uci("e2e4"))
        return after

    def game_with(self, after, **ply):
        return dict(me="black", alts_for="white", plies=[dict(side="white", loss=0, fen=after.fen(), uci="e2e4"),
                                                         dict(side="black", loss=12.0, fen=after.fen(), uci="a7a6", **ply)])

    def test_the_second_best_evaluation_is_saved_from_whites_view(self):
        after = self.after_e4()                     # black to move: the engine's lines are scored for black
        game = self.game_with(after, best_uci=list(after.legal_moves)[0].uci())
        review.upgrade_alts(self.engine(), game)
        self.assertEqual(game["plies"][1]["e2"], -90, "second-best line: +90 for black is -90 from White's view (coach.puzzles needs it)")
        self.assertNotIn("e2", game["plies"][0], "only the new player's mistakes are touched")

    def test_the_move_the_page_shows_as_best_is_always_an_accepted_answer(self):
        after = self.after_e4()
        third = list(after.legal_moves)[2].uci()    # the engine now ranks this one far below the others
        game = self.game_with(after, best_uci=third)
        review.upgrade_alts(self.engine(), game)
        ply = game["plies"][1]
        self.assertEqual(ply["alts"][0], third)
        self.assertEqual(ply["e2"], -100, "the best alternative to the displayed best move is the engine's top line")

    def test_a_single_line_leaves_no_stale_second_best(self):
        import chess.engine
        after = self.after_e4()
        game = self.game_with(after, e2=55, best_uci=list(after.legal_moves)[0].uci())   # the only line is the best move itself

        class One:
            def analyse(self, board, limit, multipv=1):
                return [dict(pv=[list(board.legal_moves)[0]], score=chess.engine.PovScore(chess.engine.Cp(10), board.turn))]
        review.upgrade_alts(One(), game)
        self.assertNotIn("e2", game["plies"][1])


class ImportMark(Patched):
    """Review finding 1: the mark that protects an imported game from automatic retention must survive refreshes."""
    LINK = "https://www.chess.com/game/live/50"

    def source(self, gid):
        return json.loads(self.text(gid)).get("source")

    def refresh(self, *ids):
        self.fetched = [(pgn(link=f"https://www.chess.com/game/live/{i}"), "rapid", None) for i in ids]
        return self.run_main("--max-games", str(len(ids)))

    def test_an_automatic_refresh_keeps_the_mark_and_the_game_survives_retention(self):
        self.run_main("--pgn", self.pgn_file(pgn(link=self.LINK)))
        self.assertEqual(self.source("50"), "import")
        self.refresh(50)                       # the same game comes back from Chess.com
        self.assertEqual(self.source("50"), "import", "a refresh must not remove the import mark")
        self.refresh(51, 52)                   # now game 50 is outside the latest games
        self.assertIn("50", self.files(), "an imported game is never pruned")
        self.refresh(51, 52)
        self.assertIn("50", self.files())

    def test_importing_a_game_that_is_already_saved_marks_it(self):
        self.refresh(50)
        self.assertIsNone(self.source("50"), "a game fetched from Chess.com is not an import")
        self.run_main("--pgn", self.pgn_file(pgn(link=self.LINK)))
        self.assertEqual(self.source("50"), "import")
        self.refresh(51, 52)
        self.assertIn("50", self.files())

    def test_chesscom_games_are_still_pruned(self):
        self.refresh(50)
        self.refresh(51, 52)
        self.assertEqual(self.files(), ["51", "52"])


class SwitchedPlayer(Patched):
    """Review finding 3: a saved review made for the other player is redone for this one, on disk and in the index."""
    OPP = "SomeOpponent"

    def test_a_stored_game_picked_up_from_disk_is_annotated_and_saved_for_the_new_player(self):
        import coach
        self.run_main("--pgn", self.pgn_file(pgn(link="https://www.chess.com/game/live/60")))      # reviewed for ME (white)
        before = json.loads(self.text("60"))
        self.assertEqual(before["me"], "white")
        # a different game is imported as the opponent, so game 60 is not run again: it is only read back from disk
        self.run_main("--pgn", self.pgn_file(pgn(link="https://www.chess.com/game/live/61")), user=self.OPP)
        after = json.loads(self.text("60"))
        want = json.loads(review.dump(coach.annotate_game({**copy.deepcopy(before), "me": "black", "user": self.OPP})))
        self.assertEqual(after, want, "the saved review is annotated from the new player's side")
        self.assertNotEqual([p.get("coach") for p in before["plies"]], [p.get("coach") for p in after["plies"]],
                            "the coaching differs between the two sides, so this test would notice a stale one")
        entry = [g for g in self.index()["games"] if g["id"] == "60"][0]
        self.assertEqual(entry, json.loads(json.dumps(coach.summarize(want))), "the index shows the same perspective")
        self.assertEqual(entry["me"], "black")


if __name__ == "__main__":
    unittest.main()
