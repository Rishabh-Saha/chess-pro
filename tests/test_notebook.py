"""Tests for notebook.py: repeated positions, the lines, and the plain sentences, on small made-up games."""
import json, os, sys, tempfile, unittest

import chess

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import notebook


def make_game(gid, moves, me="white", result="1-0", date="2026-12-01 10:00:00", family="Scandinavian Defense", over=None, tc="blitz", ev=None):
    """A reviewed game from a list of SAN moves. `over` maps a 1-based ply to values that replace the defaults
    (every move starts as the engine's best, so only the moves a test cares about need describing)."""
    b = chess.Board()
    plies = []
    for i, san in enumerate(moves):
        mv = b.parse_san(san)
        side = "white" if b.turn else "black"
        uci = mv.uci()
        b.push(mv)
        p = dict(san=san, uci=uci, fen=b.fen(), side=side, eval=0, cls="best", loss=0.0, best=san, best_uci=uci, pv=[san], alts=[uci], ph="opening")
        p.update((over or {}).get(i + 1, {}))
        plies.append(p)
    if ev is not None and len(plies) >= 20:
        plies[19]["eval"] = ev
    return dict(id=gid, white="Me" if me == "white" else "Them", black="Them" if me == "white" else "Me", me=me, result=result, date=date,
                time_class=tc, opening=family, opening_info=dict(name=family, family=family, exit=3, by="me", loss=6.6),
                plies=plies, accuracy={"white": 80.0, "black": 70.0})


E5 = {3: dict(cls="inaccuracy", loss=6.6, best="exd5", best_uci="e4d5", pv=["exd5", "Qxd5"], alts=["e4d5"])}     # 1.e4 d5 2.e5?! (best 2.exd5)
LINE = ["e4", "d5", "e5", "Nc6"]


class Helpers(unittest.TestCase):
    def test_result_from_your_side(self):
        self.assertEqual(notebook.result(dict(me="white", result="1-0")), "W")
        self.assertEqual(notebook.result(dict(me="white", result="0-1")), "L")
        self.assertEqual(notebook.result(dict(me="black", result="0-1")), "W")
        self.assertEqual(notebook.result(dict(me="black", result="1-0")), "L")
        self.assertEqual(notebook.result(dict(me="black", result="1/2-1/2")), "D")

    def test_key_ignores_the_move_counters(self):
        self.assertEqual(notebook.key_of("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"),
                         notebook.key_of("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 7 19"))

    def test_move_numbers(self):
        self.assertEqual(notebook.line_text(["e4", "d5", "exd5"]), "1.e4 d5 2.exd5")
        self.assertEqual(notebook.move_label(3, "exd5"), "2.exd5")
        self.assertEqual(notebook.move_label(4, "Nf6"), "2…Nf6")


class Spots(unittest.TestCase):
    def games(self, n, over=E5, **kw):
        return [make_game(f"g{i}", LINE, date=f"2026-12-0{i + 1} 10:00:00", over=over, **kw) for i in range(n)]

    def spots(self, games):
        return {s["id"]: s for s in (notebook.spot_of(k, v) for k, v in notebook.visits(games).items() if len(v) >= 2) if s}

    def test_a_costly_move_you_repeat_is_a_fix(self):
        sp = list(self.spots(self.games(3)).values())
        self.assertEqual(len(sp), 1)
        s = sp[0]
        self.assertEqual((s["kind"], s["ply"], s["n"], s["best"]["san"]), ("fix", 3, 3, "exd5"))
        self.assertEqual(s["cost"], round(3 * 6.6, 1))
        m = next(x for x in s["moves"] if x["san"] == "e5")
        self.assertEqual((m["n"], m["avg_loss"], m["W"]), (3, 6.6, 3))
        self.assertTrue(s["best"]["book"], "2.exd5 is a named line in the opening book")

    def test_your_first_move_and_reply_are_not_spots(self):
        by = notebook.visits(self.games(3))
        self.assertTrue(all(v["ply"] >= 3 for vs in by.values() for v in vs))

    def test_one_visit_is_not_a_spot(self):
        by = notebook.visits(self.games(1))
        self.assertTrue(all(len(v) < 2 for v in by.values()))

    def test_the_same_position_by_another_move_order_is_one_spot(self):
        a = make_game("a", ["e4", "e5", "Nf3", "Nc6", "Bc4"], over={5: dict(cls="inaccuracy", loss=7.0, best="d4", best_uci="d2d4")})
        b = make_game("b", ["Nf3", "Nc6", "e4", "e5", "Bc4"], date="2026-12-02 10:00:00", over={5: dict(cls="inaccuracy", loss=7.0, best="d4", best_uci="d2d4")})
        by = notebook.visits([a, b])
        shared = [vs for vs in by.values() if len(vs) == 2]
        self.assertEqual(len(shared), 1)
        self.assertEqual({v["gid"] for v in shared[0]}, {"a", "b"})

    def test_a_small_average_loss_is_not_a_fix(self):
        small = {3: dict(cls="good", loss=4.9, best="exd5", best_uci="e4d5", alts=["e4d5"])}
        self.assertEqual(self.spots(self.games(3, over=small)), {})

    def test_the_engines_own_move_is_not_a_fix(self):
        self.assertEqual([s for s in self.spots(self.games(3, over={})).values() if s["kind"] == "fix"], [])

    def test_a_move_as_good_as_the_engines_is_kept_after_three_games(self):
        ks = [s for s in self.spots(self.games(3, over={})).values()]
        self.assertTrue(ks and all(s["kind"] == "keep" for s in ks))
        self.assertEqual(self.spots(self.games(2, over={})), {}, "two games are not enough for a keep")

    def test_a_position_shared_by_other_openings_is_not_kept(self):
        # the same position in five games, but only two of them are this family
        gs = [make_game(f"g{i}", LINE, date=f"2026-12-0{i + 1} 10:00:00", over={}, family="Scandinavian Defense" if i < 2 else "Other Opening") for i in range(5)]
        fams = {s["family"] for s in self.spots(gs).values()}
        self.assertTrue(all(f == "Other Opening" for f in fams), fams)     # the family of the games that chose the move, never the minority one

    def test_a_fix_belongs_to_the_family_of_the_games_that_chose_the_move(self):
        # five games chose the engine's move in one family, three chose the costly move in another
        good = [make_game(f"a{i}", ["e4", "d5", "exd5", "Qxd5"], date=f"2026-12-0{i + 1} 10:00:00", over={}, family="Family A") for i in range(5)]
        bad = [make_game(f"b{i}", LINE, date=f"2026-12-1{i} 10:00:00", over=E5, family="Family B") for i in range(3)]
        fixes = [s for s in self.spots(good + bad).values() if s["kind"] == "fix"]
        self.assertEqual([s["family"] for s in fixes], ["Family B"])

    def test_a_fix_becomes_a_practice_position_in_the_usual_shape(self):
        s = next(iter(self.spots(self.games(3)).values()))
        d = notebook.drill_of(dict(s, _v=notebook.visits(self.games(3))[notebook.key_of(s["fen"])][0], _alts=["e4d5"]))
        for k in ("id", "g", "ply", "fen", "last", "best", "san", "alts", "line", "played", "cls", "tag", "note", "date", "opp"):
            self.assertIn(k, d)
        self.assertEqual((d["best"], d["san"], d["played"], d["tag"], d["src"]), ("e4d5", "exd5", "e5", "opening", "opening"))
        self.assertEqual(d["fen"].split()[1], "w", "it is the player's move")
        self.assertIn("2.e5", d["note"])
        self.assertIn("3 of your 3", d["note"])


class Lines(unittest.TestCase):
    def build(self, results, ev=None, **kw):
        games = [make_game(f"g{i}", LINE, date=f"2026-12-{i + 1:02d} 10:00:00", result=r, over=E5, ev=ev, **kw) for i, r in enumerate(results)]
        return games, notebook.build_set(games)

    def test_a_line_with_many_losses_needs_work(self):
        _, s = self.build(["0-1", "0-1", "0-1", "1-0"])
        line = s["lines"][0]
        self.assertEqual((line["n"], line["W"], line["L"], line["status"]), (4, 1, 3, "work"))
        self.assertEqual(line["score"], 0.25)

    def test_many_losses_alone_need_work_even_without_a_repeated_costly_move(self):
        games = [make_game(f"g{i}", LINE, date=f"2026-12-{i + 1:02d} 10:00:00", result=r, over={}) for i, r in enumerate(["0-1", "0-1", "0-1", "1-0"])]
        self.assertEqual(notebook.build_set(games)["lines"][0]["status"], "work")

    def test_a_good_record_is_strong_but_an_even_one_is_only_ok(self):
        def status(rs):
            gs = [make_game(f"g{i}", LINE, date=f"2026-12-{i + 1:02d} 10:00:00", result=r, over={}) for i, r in enumerate(rs)]
            return notebook.build_set(gs)["lines"][0]["status"]
        self.assertEqual(status(["1-0", "1-0", "1-0", "1/2-1/2"]), "strong")     # 88%
        self.assertEqual(status(["1-0", "1-0", "0-1", "0-1"]), "ok")              # 50%
        self.assertEqual(status(["1-0", "1-0", "1-0", "0-1"]), "strong")          # 75%
        self.assertEqual(status(["1-0", "1-0", "0-1", "1/2-1/2"]), "ok")          # 62%: below the strong line

    def test_a_line_that_goes_well_is_strong(self):
        games = [make_game(f"g{i}", LINE, date=f"2026-12-{i + 1:02d} 10:00:00", result="1-0", over={}) for i in range(4)]
        self.assertEqual(notebook.build_set(games)["lines"][0]["status"], "strong")

    def test_few_games_are_listed_but_not_judged(self):
        games = [make_game(f"g{i}", LINE, date=f"2026-12-{i + 1:02d} 10:00:00", result="0-1", over={}) for i in range(2)]
        self.assertEqual(notebook.build_set(games)["lines"][0]["status"], "few")

    def test_the_sentences_carry_their_counts(self):
        _, s = self.build(["0-1", "0-1", "0-1", "1-0"])
        txt = " | ".join(x["t"] for x in s["lines"][0]["learn"])
        self.assertIn("4 games: 1 won, 0 drawn, 3 lost (25%)", txt)
        self.assertIn("first to leave known theory in 4 of 4", txt)
        self.assertIn("you played 2.e5 in 4 of your 4 games", txt)

    def test_losses_are_split_into_early_and_late_by_the_move_10_evaluation(self):
        games = []
        for i, (r, ev) in enumerate([("0-1", -300), ("0-1", 20), ("0-1", 30)]):
            games.append(make_game(f"g{i}", LINE + ["Nf3", "Bf5", "d4", "e6", "Be2", "Nf6", "O-O", "Be7", "c4", "O-O", "Nc3", "Qd7", "Be3", "Rfd8", "Qd2", "a6"], date=f"2026-12-{i + 1:02d} 10:00:00", result=r, over=E5, ev=ev))
        line = notebook.build_set(games)["lines"][0]
        self.assertEqual((line["early"], line["later"]), (1, 2))
        txt = next(x["t"] for x in line["learn"] if x["k"] == "early")
        self.assertIn("1 was already clearly worse", txt)
        self.assertIn("2 were level or better", txt)

    def test_colours_and_families_are_kept_apart(self):
        a = make_game("a", LINE, over=E5)
        b = make_game("b", ["d4", "d5", "c4", "e6"], me="black", family="Queen's Gambit", over={})
        ids = {x["id"] for x in notebook.build_set([a, b])["lines"]}
        self.assertEqual(ids, {"white|Scandinavian Defense", "black|Queen's Gambit"})


class Files(unittest.TestCase):
    def raw(self, d):
        with open(os.path.join(d, "notebook.json"), "rb") as fh:
            return fh.read()

    def read(self, d):
        return json.loads(self.raw(d))

    def docs(self, games):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "g"))
        with open(os.path.join(d, "index.json"), "w") as fh:
            json.dump(dict(user="Me", games=[dict(id=g["id"]) for g in games]), fh)
        for g in games:
            with open(os.path.join(d, "g", g["id"] + ".json"), "w") as fh:
                json.dump(g, fh)
        return d

    def test_no_games_still_gives_a_valid_file(self):
        d = self.docs([])
        self.assertEqual(notebook.main(["--out", d]), 0)
        self.assertEqual(self.read(d)["sets"], {})

    def test_no_index_is_reported_and_writes_nothing(self):
        d = tempfile.mkdtemp()
        self.assertEqual(notebook.main(["--out", d]), 1)
        self.assertFalse(os.path.exists(os.path.join(d, "notebook.json")))

    def test_time_controls_get_their_own_sets_and_the_output_is_stable(self):
        games = [make_game(f"r{i}", LINE, date=f"2026-12-0{i + 1} 10:00:00", over=E5, tc="rapid") for i in range(2)] + \
                [make_game(f"b{i}", LINE, date=f"2026-12-1{i} 10:00:00", over=E5, tc="blitz") for i in range(3)]
        d = self.docs(games)
        notebook.main(["--out", d])
        first = self.raw(d)
        sets = json.loads(first)["sets"]
        self.assertEqual({k: v["n"] for k, v in sets.items()}, {"all": 5, "rapid": 2, "blitz": 3})
        self.assertEqual(sets["blitz"]["lines"][0]["n"], 3)
        notebook.main(["--out", d])
        self.assertEqual(self.raw(d), first, "the same games give the same bytes")

    def test_a_missing_game_file_is_skipped(self):
        games = [make_game("a", LINE, over=E5), make_game("b", LINE, over=E5, date="2026-12-02 10:00:00")]
        d = self.docs(games)
        os.remove(os.path.join(d, "g", "b.json"))
        self.assertEqual(notebook.main(["--out", d]), 0)
        self.assertEqual(self.read(d)["sets"]["all"]["n"], 1)


if __name__ == "__main__":
    unittest.main()
