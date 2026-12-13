"""ensure_pages.py: a failed GitHub Pages deployment is re-run, so a published review never stays missing."""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import ensure_pages as ep

REPO, SHA = "o/r", "abc123"


def run(id, status="completed", conclusion="success", sha=SHA, name=ep.PAGES_RUN, created="2026-12-13T20:41:00Z"):
    return {"id": id, "name": name, "head_sha": sha, "status": status, "conclusion": conclusion, "created_at": created}


class Clock:
    def __init__(self): self.t = 0.0; self.sleeps = 0
    def __call__(self): return self.t
    def sleep(self, s): self.t += s; self.sleeps += 1


class Api:
    """A fake API: `script` is a list of run lists, one per GET; the last one repeats."""
    def __init__(self, script, post_error=None): self.script, self.gets, self.posts, self.post_error = script, 0, [], post_error
    def get(self, path):
        assert path.startswith(f"/repos/{REPO}/actions/runs?head_sha={SHA}"), path
        runs = self.script[min(self.gets, len(self.script) - 1)]; self.gets += 1
        if isinstance(runs, Exception): raise runs
        return {"workflow_runs": runs}
    def post(self, path):
        self.posts.append(path)
        if self.post_error: raise OSError(self.post_error)


class Ensure(unittest.TestCase):
    def go(self, script, wait=600, **kw):
        c, api, said = Clock(), Api(script), []
        out = ep.ensure(REPO, SHA, wait=wait, every=15, get=api.get, post=api.post, sleep=c.sleep, clock=c, say=said.append, **kw)
        return out, api, c, said

    def test_a_published_commit_costs_one_call(self):
        out, api, c, _ = self.go([[run(1)]])
        self.assertEqual((out, api.gets, api.posts, c.sleeps), ("ok", 1, [], 0))

    def test_waits_for_a_deployment_that_is_still_running(self):
        out, api, c, _ = self.go([[run(1, "queued", None)], [run(1, "in_progress", None)], [run(1)]])
        self.assertEqual((out, api.gets, api.posts), ("ok", 3, []))

    def test_a_failed_deployment_is_re_run_and_then_succeeds(self):
        out, api, _, said = self.go([[run(7, conclusion="failure")], [run(7, "queued", None)], [run(7)]])
        self.assertEqual(out, "ok")
        self.assertEqual(api.posts, [f"/repos/{REPO}/actions/runs/7/rerun-failed-jobs"])
        self.assertTrue(any("re-running" in s for s in said), said)

    def test_it_gives_up_after_the_re_runs_are_used(self):
        out, api, _, _ = self.go([[run(7, conclusion="failure")]])
        self.assertEqual(out, "failed")
        self.assertEqual(len(api.posts), ep.MAX_RERUNS)

    def test_a_cancelled_deployment_means_a_newer_one_replaced_it(self):
        out, api, _, _ = self.go([[run(1, conclusion="cancelled")]])
        self.assertEqual((out, api.posts), ("superseded", []))

    def test_a_commit_that_never_gets_a_deployment_is_given_up_on_after_the_grace_period(self):
        out, api, c, _ = self.go([[]])
        self.assertEqual(out, "no-run")
        self.assertGreaterEqual(c.t, ep.GRACE_SECONDS)
        self.assertLessEqual(api.gets, ep.GRACE_SECONDS // 15 + 2)

    def test_a_deployment_that_appears_a_moment_after_the_push_is_found(self):
        out, api, _, _ = self.go([[], [], [run(1)]])
        self.assertEqual(out, "ok")

    def test_gives_up_waiting_when_the_deployment_stays_queued(self):
        out, api, c, _ = self.go([[run(1, "queued", None)]], wait=60)
        self.assertEqual(out, "timeout")
        self.assertLessEqual(api.gets, 5)

    def test_an_api_error_is_retried_not_raised(self):
        out, api, _, said = self.go([OSError("502"), [run(1)]])
        self.assertEqual(out, "ok")
        self.assertTrue(any("trying again" in s for s in said))

    def test_a_refused_re_run_ends_quietly(self):
        api = Api([[run(7, conclusion="failure")]], post_error="403 Forbidden")
        c, said = Clock(), []
        out = ep.ensure(REPO, SHA, get=api.get, post=api.post, sleep=c.sleep, clock=c, say=said.append)
        self.assertEqual((out, len(api.posts)), ("failed", 1))
        self.assertTrue(any("could not re-run" in s for s in said), said)

    def test_only_this_commits_pages_runs_count(self):
        runs = [run(1, name="Tests"), run(2, sha="other"), run(3, name=ep.PAGES_RUN, conclusion="failure", created="2026-12-13T20:00:00Z"),
                run(4, created="2026-12-13T20:30:00Z")]
        self.assertEqual(ep.latest_deployment(runs, SHA)["id"], 4)       # the newest of this commit's deployment runs
        self.assertIsNone(ep.latest_deployment([run(1, name="Tests"), run(2, sha="other")], SHA))

    def test_main_exit_codes_and_no_token(self):
        quiet, args = (lambda *_: None), ["--repo", REPO, "--sha", SHA]
        api = Api([[run(1)]])
        self.assertEqual(ep.main(args, env={"GH_TOKEN": "t"}, get=api.get, post=api.post, say=quiet), 0)
        api, c = Api([[run(1, conclusion="failure")]]), Clock()
        self.assertEqual(ep.main(args, env={"GH_TOKEN": "t"}, get=api.get, post=api.post, sleep=c.sleep, clock=c, say=quiet), 1)
        self.assertEqual(ep.main(args, env={}), 0)                              # no token: skip, never fail


if __name__ == "__main__":
    unittest.main()
