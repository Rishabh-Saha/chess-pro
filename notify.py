"""Send a push notification (via ntfy.sh) for each game that is new in docs/index.json.

usage: python notify.py OLD_INDEX_JSON NEW_INDEX_JSON PAGE_URL
Reads the topic from NTFY_TOPIC. Does nothing if it is unset, if there was no earlier index to compare with,
or if there are no new games.

GitHub Pages publishes a minute or so after the push. A notification that arrives before that opens a site that does
not know the game yet, so every notification waits until the published index.json lists the games it links to
(for at most WAIT_SECONDS; after that it is sent anyway, and the page keeps looking for the game by itself)."""
import json, os, sys, time, urllib.request

WAIT_SECONDS = 420
POLL_SECONDS = 10


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def http_get(url):
    req = urllib.request.Request(url, headers={"Cache-Control": "no-cache", "User-Agent": "chess-pro-notify"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8")


def send(topic, title, body, url):
    req = urllib.request.Request(
        "https://ntfy.sh/" + topic, data=body.encode(),
        headers={"Title": title, "Click": url, "Tags": "chess_pawn"})
    urllib.request.urlopen(req, timeout=20).read()


def live(page, ids, get=http_get, now=time.time):
    """True if the published index.json lists every id. A fresh query string gets past the CDN's copy."""
    try:
        data = json.loads(get(f"{page.rstrip('/')}/index.json?t={int(now() * 1000)}"))
    except Exception:
        return False
    have = {g.get("id") for g in data.get("games", [])}
    return all(i in have for i in ids)


def wait_until_live(page, ids, timeout=WAIT_SECONDS, every=POLL_SECONDS, get=http_get, sleep=time.sleep, clock=time.monotonic):
    """Poll until the site lists the games, or give up after `timeout` seconds. Returns whether it is live."""
    end = clock() + timeout
    while True:
        if live(page, ids, get):
            return True
        if clock() >= end:
            return False
        sleep(every)


def line(g):
    me = g["me"]
    opp = g["black"] if me == "white" else g["white"]
    if g["result"] == "1/2-1/2":
        res = "Draw"
    else:
        res = "Win" if (g["result"] == "1-0") == (me == "white") else "Loss"
    c = g["counts"][me]
    bad = c.get("mistake", 0) + c.get("blunder", 0)
    acc = (g.get("accuracy") or {}).get(me)
    body = f"Accuracy {acc}%, {bad} mistake{'s' if bad != 1 else ''}/blunder{'s' if bad != 1 else ''}"
    if c.get("brilliant"):
        body += f", {c['brilliant']} brilliant move{'s' if c['brilliant'] != 1 else ''}"
    if c.get("great"):
        body += f", {c['great']} great move{'s' if c['great'] != 1 else ''}"
    comment = (g.get("verdict") or {}).get("comment")
    if comment:
        body = comment + "\n" + body
    rd = g.get("rating_diff")
    title = f"{res} vs {opp}" + (f" ({rd:+d})" if isinstance(rd, int) else "")  # ASCII only: ntfy titles are headers
    return title, body


def main(argv, env=None, get=http_get, sleep=time.sleep, clock=time.monotonic, sender=send):
    old_path, new_path, page = argv[:3]
    topic = (env if env is not None else os.environ).get("NTFY_TOPIC")
    if not topic:
        print("NTFY_TOPIC not set, skipping notifications")
        return 0
    old, new = load(old_path), load(new_path)
    if old is None or new is None:
        print("no earlier index to compare with, skipping notifications")
        return 0
    seen = {g["id"] for g in old.get("games", [])}
    fresh = [g for g in new.get("games", []) if g["id"] not in seen]
    if not fresh:
        print("no new games")
        return 0
    shown = fresh[:3]
    if page.startswith("http"):
        if wait_until_live(page, [g["id"] for g in shown], get=get, sleep=sleep, clock=clock):
            print("the site lists the new games")
        else:
            print(f"the site did not list the new games within {WAIT_SECONDS} s; sending anyway (the page keeps looking for them)")
    for g in shown:
        title, body = line(g)
        sender(topic, title + " - review ready", body, f"{page}?g={g['id']}")
    if len(fresh) > 3:
        sender(topic, f"{len(fresh) - 3} more games reviewed", "Open the review page.", page)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
