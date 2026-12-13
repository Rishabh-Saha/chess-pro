"""Send a push notification (via ntfy.sh) for each game that is new in docs/index.json.

usage: python notify.py OLD_INDEX_JSON NEW_INDEX_JSON PAGE_URL
Reads the topic from NTFY_TOPIC. Does nothing if it is unset, if there was no earlier index to compare with,
or if there are no new games.
"""
import json, os, sys, urllib.request

old_path, new_path, page = sys.argv[1:4]
topic = os.environ.get("NTFY_TOPIC")
if not topic:
    print("NTFY_TOPIC not set, skipping notifications"); sys.exit(0)


def load(p):
    try:
        return json.load(open(p))
    except Exception:
        return None


old, new = load(old_path), load(new_path)
if old is None or new is None:
    print("no earlier index to compare with, skipping notifications"); sys.exit(0)
seen = {g["id"] for g in old.get("games", [])}
fresh = [g for g in new.get("games", []) if g["id"] not in seen]
if not fresh:
    print("no new games"); sys.exit(0)


def send(title, body, url):
    req = urllib.request.Request(
        "https://ntfy.sh/" + topic, data=body.encode(),
        headers={"Title": title, "Click": url, "Tags": "chess_pawn"})
    urllib.request.urlopen(req, timeout=20).read()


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
    if c.get("great"):
        body += f", {c['great']} great move{'s' if c['great'] != 1 else ''}"
    comment = (g.get("verdict") or {}).get("comment")
    if comment:
        body = comment + "\n" + body
    rd = g.get("rating_diff")
    title = f"{res} vs {opp}" + (f" ({rd:+d})" if isinstance(rd, int) else "")  # ASCII only: ntfy titles are headers
    return title, body


for g in fresh[:3]:
    title, body = line(g)
    send(title + " - review ready", body, f"{page}?g={g['id']}")
if len(fresh) > 3:
    send(f"{len(fresh) - 3} more games reviewed", "Open the review page.", page)
