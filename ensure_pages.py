"""Make sure GitHub Pages published the latest commit, and re-run the deployment if it failed.

usage: python ensure_pages.py --repo OWNER/NAME --sha COMMIT [--wait SECONDS]
Reads a token from GH_TOKEN (the workflow's own token; it needs `actions: write` to re-run a deployment).

Why: a Pages deployment sometimes fails on GitHub's side ("Deployment failed, try again later"). The commit with the new
reviews is then never published, and no later run fixes that, because later runs find nothing new to commit. The
notification for that game linked to a site that did not have it. This runs after every refresh: it waits for the
deployment of the latest commit, and re-runs the failed job (up to MAX_RERUNS times). Finding nothing to do costs one
API call. It never fails the workflow: the caller turns a bad outcome into a warning."""
import argparse, json, os, sys, time, urllib.request

API = "https://api.github.com"
PAGES_RUN = "pages build and deployment"
MAX_RERUNS = 2
GRACE_SECONDS = 90        # how long a just-pushed commit may take to get its deployment run
POLL_SECONDS = 15
WAIT_SECONDS = 600


def request(method, path, token):
    req = urllib.request.Request(API + path, method=method, headers={
        "Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "chess-pro-pages"})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read().decode("utf-8")
    return json.loads(body) if body else {}


def latest_deployment(runs, sha):
    """The newest Pages deployment run of this commit, or None."""
    mine = [r for r in runs if r.get("name") == PAGES_RUN and r.get("head_sha") == sha]
    return max(mine, key=lambda r: (r.get("created_at") or "", r.get("id") or 0), default=None)


def ensure(repo, sha, wait=WAIT_SECONDS, every=POLL_SECONDS, get=None, post=None, sleep=time.sleep, clock=time.monotonic,
           token=None, say=print):
    """Returns "ok", "failed", "superseded", "no-run" or "timeout"; re-runs a failed deployment on the way."""
    get = get or (lambda p: request("GET", p, token))
    post = post or (lambda p: request("POST", p, token))
    start, end, reruns = clock(), clock() + wait, 0
    while True:
        try:
            run = latest_deployment(get(f"/repos/{repo}/actions/runs?head_sha={sha}&per_page=30").get("workflow_runs", []), sha)
        except Exception as e:                     # a network or API hiccup: look again until the time is up
            say(f"could not read the Pages deployment ({e}); trying again")
            run = "error"
        if run is None and clock() - start >= GRACE_SECONDS:
            say("no Pages deployment was started for this commit")
            return "no-run"
        if run not in (None, "error"):
            status, concl = run.get("status"), run.get("conclusion")
            if status == "completed":
                if concl == "success":
                    say("the latest commit is published")
                    return "ok"
                if concl == "cancelled":
                    say("the deployment was cancelled, a newer one replaced it")
                    return "superseded"
                if reruns >= MAX_RERUNS:
                    say(f"the deployment {concl} again; giving up after {reruns} re-runs")
                    return "failed"
                say(f"the deployment {concl}; re-running it ({reruns + 1} of {MAX_RERUNS})")
                try:
                    post(f"/repos/{repo}/actions/runs/{run['id']}/rerun-failed-jobs")
                except Exception as e:
                    say(f"could not re-run it ({e})")
                    return "failed"
                reruns += 1
        if clock() >= end:
            say("gave up waiting for the Pages deployment")
            return "timeout"
        sleep(every)


def main(argv=None, env=None, **kw):
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--sha", required=True)
    ap.add_argument("--wait", type=int, default=WAIT_SECONDS)
    a = ap.parse_args(argv)
    token = (env if env is not None else os.environ).get("GH_TOKEN") or (env if env is not None else os.environ).get("GITHUB_TOKEN")
    if not token and "get" not in kw:
        print("no token, skipping")
        return 0
    out = ensure(a.repo, a.sha, wait=a.wait, token=token, **kw)
    return 0 if out in ("ok", "superseded") else 1


if __name__ == "__main__":
    sys.exit(main())
