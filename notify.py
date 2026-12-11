"""Send a push notification (via ntfy.sh) for each game that is new in docs/games.json.

usage: python notify.py OLD_GAMES_JSON NEW_GAMES_JSON PAGE_URL
Reads the topic from NTFY_TOPIC. Does nothing if it is unset or there are no new games.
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
        return {"games": []}

seen = {g["id"] for g in load(old_path)["games"]}
new = [g for g in load(new_path)["games"] if g["id"] not in seen]
if not new:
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
    mistakes = g["counts"][me]["mistake"] + g["counts"][me]["blunder"]
    return f"{res} vs {opp}", f"Accuracy {g['accuracy'][me]}%, {mistakes} mistake{'s' if mistakes != 1 else ''}/blunder{'s' if mistakes != 1 else ''}"

for g in new[:3]:
    title, body = line(g)
    send(title + " - review ready", body, f"{page}?g={g['id']}")
if len(new) > 3:
    send(f"{len(new) - 3} more games reviewed", "Open the review page.", page)
