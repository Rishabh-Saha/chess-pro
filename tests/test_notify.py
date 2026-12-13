"""notify.py: a push notification must not go out before the published site knows the game it links to.

The notification used to be sent right after `git push`, a minute before GitHub Pages had the new review. Tapping it
opened a site without the game, and the page showed the previous game instead."""
import json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import notify

PAGE = "https://example.github.io/chess-pro/"


def game(i, opp="rival", result="1-0"):
    return {"id": i, "me": "white", "white": "me", "black": opp, "result": result, "rating_diff": 8,
            "counts": {"white": {"mistake": 1, "blunder": 1}, "black": {}}, "accuracy": {"white": 80.5}}


def index(*ids):
    return json.dumps({"games": [{"id": i} for i in ids]})


class Clock:
    """A fake monotonic clock that only moves when the code under test sleeps."""
    def __init__(self): self.t = 0.0; self.sleeps = []
    def __call__(self): return self.t
    def sleep(self, s): self.sleeps.append(s); self.t += s


class Site:
    """A fake published site: index.json lists `ids` once `after` requests have been made."""
    def __init__(self, ids, after=0, log=None):
        self.ids, self.after, self.calls, self.urls, self.log = ids, after, 0, [], log if log is not None else []
    def get(self, url):
        self.urls.append(url); self.calls += 1; self.log.append("get")
        return index(*(self.ids if self.calls > self.after else []))


class Live(unittest.TestCase):
    def test_true_only_when_every_id_is_listed(self):
        self.assertTrue(notify.live(PAGE, ["a", "b"], get=lambda u: index("a", "b", "c")))
        self.assertFalse(notify.live(PAGE, ["a", "b"], get=lambda u: index("a")))
        self.assertFalse(notify.live(PAGE, ["a"], get=lambda u: index()))

    def test_a_network_error_or_a_page_that_is_not_json_is_not_live(self):
        def boom(u): raise OSError("down")
        self.assertFalse(notify.live(PAGE, ["a"], get=boom))
        self.assertFalse(notify.live(PAGE, ["a"], get=lambda u: "<html>404</html>"))
        self.assertFalse(notify.live(PAGE, ["a"], get=lambda u: "{}"))

    def test_asks_for_index_json_with_a_fresh_query_string_whatever_the_slash(self):
        seen = []
        for page in (PAGE, PAGE.rstrip("/")):
            notify.live(page, ["a"], get=lambda u: seen.append(u) or index("a"), now=lambda: 1234.5)
        self.assertEqual(seen, [PAGE + "index.json?t=1234500"] * 2)


class WaitUntilLive(unittest.TestCase):
    def test_no_waiting_when_the_site_is_already_live(self):
        c, site = Clock(), Site(["a"])
        self.assertTrue(notify.wait_until_live(PAGE, ["a"], 60, 10, site.get, c.sleep, c))
        self.assertEqual((c.sleeps, site.calls), ([], 1))

    def test_waits_until_the_site_lists_the_game(self):
        c, site = Clock(), Site(["a"], after=3)
        self.assertTrue(notify.wait_until_live(PAGE, ["a"], 60, 10, site.get, c.sleep, c))
        self.assertEqual((site.calls, c.sleeps), (4, [10, 10, 10]))

    def test_gives_up_after_the_timeout_and_polls_a_bounded_number_of_times(self):
        c, site = Clock(), Site(["a"], after=10**6)
        self.assertFalse(notify.wait_until_live(PAGE, ["a"], 30, 10, site.get, c.sleep, c))
        self.assertEqual(site.calls, 4)               # at 0, 10, 20 and 30 seconds, then it stops
        self.assertLessEqual(c.t, 30)

    def test_a_site_that_errors_is_retried_until_it_answers(self):
        c, n = Clock(), [0]
        def flaky(u):
            n[0] += 1
            if n[0] < 3: raise OSError("502")
            return index("a")
        self.assertTrue(notify.wait_until_live(PAGE, ["a"], 60, 10, flaky, c.sleep, c))
        self.assertEqual(n[0], 3)


class Main(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(); self.addCleanup(self.dir.cleanup)
        self.log, self.sent, self.clock = [], [], Clock()

    def files(self, old, new):
        paths = []
        for name, games in (("old.json", old), ("new.json", new)):
            p = os.path.join(self.dir.name, name)
            if os.path.exists(p): os.remove(p)             # a case with no baseline must not see the last case's file
            if games is not None:
                with open(p, "w") as f: json.dump({"games": games}, f)
            paths.append(p)
        return paths

    def run_main(self, old, new, site, page=PAGE, env=None):
        o, n = self.files(old, new)
        def sender(topic, title, body, url): self.sent.append((topic, title, url)); self.log.append("send")
        return notify.main([o, n, page], env={"NTFY_TOPIC": "t"} if env is None else env, get=site.get,
                           sleep=self.clock.sleep, clock=self.clock, sender=sender)

    def test_the_push_goes_out_only_after_the_site_lists_the_game(self):
        site = Site(["new1"], after=3, log=self.log)
        self.assertEqual(self.run_main([game("old")], [game("old"), game("new1", "zeropinging")], site), 0)
        self.assertEqual(self.log, ["get"] * 4 + ["send"])
        topic, title, url = self.sent[0]
        self.assertEqual((topic, url), ("t", PAGE + "?g=new1"))
        self.assertTrue(title.startswith("Win vs zeropinging (+8)"), title)

    def test_it_still_sends_when_the_site_never_lists_the_game(self):
        site = Site(["new1"], after=10**6, log=self.log)
        self.run_main([game("old")], [game("old"), game("new1")], site)
        self.assertEqual(len(self.sent), 1)
        self.assertLessEqual(self.clock.t, notify.WAIT_SECONDS)
        self.assertLessEqual(site.calls, notify.WAIT_SECONDS // notify.POLL_SECONDS + 1)

    def test_it_waits_for_the_games_it_sends_not_for_the_ones_it_only_counts(self):
        new = [game(f"n{i}") for i in range(5)]
        site = Site(["n0", "n1", "n2"], log=self.log)       # the site has exactly the three that get a push
        self.run_main([game("old")], [game("old")] + new, site)
        self.assertEqual(site.calls, 1)
        self.assertEqual([u for _, _, u in self.sent[:3]], [f"{PAGE}?g=n{i}" for i in range(3)])
        self.assertEqual(len(self.sent), 4)
        self.assertTrue(self.sent[3][1].startswith("2 more games reviewed"))

    def test_a_page_that_is_not_a_url_is_not_polled(self):
        site = Site([], log=self.log)
        self.run_main([game("old")], [game("old"), game("new1")], site, page="local")
        self.assertEqual((site.calls, len(self.sent)), (0, 1))

    def test_nothing_is_sent_without_a_topic_a_baseline_or_new_games(self):
        site = Site(["new1"], log=self.log)
        self.run_main([game("old")], [game("old"), game("new1")], site, env={})
        self.run_main(None, [game("old"), game("new1")], site)
        self.run_main([game("old")], [game("old")], site)
        self.assertEqual((self.sent, site.calls), ([], 0))


if __name__ == "__main__":
    unittest.main()
