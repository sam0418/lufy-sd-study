"""Several test participants chatting at the same time, against the running system.

Adds N temporary participants (half start with A, half with B), has them all start
a session, send TURNS messages and end it at the same moment through the website,
waits for end-of-session processing, then checks that every turn, log line and
memory file belongs to the right person. Run from the repo root with all services up:

    python -m study.concurrency_check --n 6 --turns 4
    python -m study.concurrency_check --cleanup     # remove the temporary participants

It costs a few cents (end-of-session processing uses the OpenAI API). Afterwards move
the test data aside in the console (or `python -m study.smoke --archive`) and run
--cleanup, before real participants start.
"""
import argparse
import json
import os
import statistics
import threading
import time

import requests

from .participants import Registry

RUNS = "runs"
NAMES = ["Alfa", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf", "Hotel", "India", "Juliett"]
MESSAGES = ["Hi! I'm {n}, a student from Osaka. I study engineering.",
            "My favourite food is ramen, I eat it every Friday with my friends.",
            "This weekend I want to visit Kyoto and see the temples.",
            "Thanks, talk to you tomorrow!",
            "I also play the guitar in a small band.",
            "My sister lives in Tokyo and works as a nurse."]


def engine_urls():
    return {"A": os.environ.get("ENGINE_A_URL", "http://127.0.0.1:8001"),
            "B": os.environ.get("ENGINE_B_URL", "http://127.0.0.1:8002")}


def cleanup(reg):
    codes = reg.codes()
    for code, p in list(codes.items()):
        if p["name"] in NAMES:
            reg.remove(code)
            print("removed", code, p["name"])


def run_one(base, code, p, turns, out, barrier):
    s = requests.Session()
    tok = p["token"]
    rec = {"code": code, "name": p["name"], "first": p["first"], "latencies": [], "errors": []}
    try:
        barrier.wait()
        r = s.post(f"{base}/p/{tok}/begin", allow_redirects=False, timeout=120)
        if r.status_code != 302 or not r.headers.get("Location", "").endswith("/chat"):
            rec["errors"].append(f"begin {r.status_code} {r.headers.get('Location')}")
            return
        for i in range(turns):
            text = MESSAGES[i % len(MESSAGES)].format(n=p["name"])
            t0 = time.time()
            r = s.post(f"{base}/api/{tok}/turn", json={"text": text}, timeout=180)
            rec["latencies"].append(time.time() - t0)
            if r.status_code != 200:
                rec["errors"].append(f"turn {i}: {r.status_code} {r.text[:120]}")
        r = s.post(f"{base}/api/{tok}/stop", json={}, timeout=60)
        if r.status_code != 200:
            rec["errors"].append(f"stop {r.status_code}")
    except Exception as e:  # reported below
        rec["errors"].append(repr(e))
    finally:
        out.append(rec)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--turns", type=int, default=4)
    ap.add_argument("--cleanup", action="store_true")
    args = ap.parse_args()
    reg = Registry(os.path.join(RUNS, "participants.json"))
    if args.cleanup:
        return cleanup(reg)

    people = {}
    existing = {p["name"]: c for c, p in reg.codes().items()}
    for i, name in enumerate(NAMES[:args.n]):
        code = existing.get(name) or reg.add(name, "AB"[i % 2], code=f"P{90 + i}")
        people[code] = reg.codes()[code]

    out, barrier = [], threading.Barrier(len(people))
    t0 = time.time()
    threads = [threading.Thread(target=run_one, args=(args.base, c, p, args.turns, out, barrier)) for c, p in people.items()]
    [t.start() for t in threads]
    [t.join() for t in threads]
    chat_s = time.time() - t0

    lat = [x for r in out for x in r["latencies"]]
    print(f"{len(people)} participants x {args.turns} turns at once: {chat_s:.0f} s")
    if lat:
        print(f"reply latency: median {statistics.median(lat):.1f} s, max {max(lat):.1f} s")
    errors = [(r["code"], e) for r in out for e in r["errors"]]
    for code, e in errors:
        print("ERROR", code, e)

    # end-of-session processing: one worker per engine, so it finishes one participant at a time
    urls, deadline = engine_urls(), time.time() + 60 * 15
    pending = {c: p for c, p in people.items()}
    while pending and time.time() < deadline:
        for c, p in list(pending.items()):
            st = requests.get(f"{urls[p['first']]}/v1/{p['name']}/state", timeout=30).json()
            if not st.get("pending_post"):
                pending.pop(c)
        if pending:
            time.sleep(5)
    print(f"end-of-session processing done after {time.time() - t0:.0f} s" if not pending
          else f"STILL PROCESSING after 15 min: {sorted(pending)}")

    # every log line and memory file belongs to the right participant
    problems = []
    for bot in "AB":
        path = os.path.join(RUNS, "logs", f"bot_{bot}.jsonl")
        lines = [json.loads(x) for x in open(path, encoding="utf-8")] if os.path.exists(path) else []
        for c, p in people.items():
            mine = [e for e in lines if e.get("code") == c]
            turns = [e for e in mine if e["event"] == "turn"]
            if p["first"] == bot:
                if len(turns) != args.turns:
                    problems.append(f"{c}: {len(turns)} turn lines on {bot}, expected {args.turns}")
                if any(e["event"] in ("turn_error", "post_error") for e in mine):
                    problems.append(f"{c}: errors in bot_{bot}.jsonl")
                if not any(e["event"] == "post_done" for e in mine):
                    problems.append(f"{c}: no post_done on {bot}")
                conv = os.path.join(RUNS, bot, "memories", f"{p['name']}_memories", "conversation", "1.txt")
                if not os.path.exists(conv):
                    problems.append(f"{c}: no conversation file on {bot}")
                else:
                    other = [n for n in NAMES if n != p["name"] and f"response by {n}:" in open(conv).read()]
                    if other:
                        problems.append(f"{c}: conversation file mentions {other}")
            elif turns:
                problems.append(f"{c}: turns logged on the wrong bot {bot}")
    rec_dir = os.path.join(RUNS, "portal", "data")
    for c in people:
        rec = json.load(open(os.path.join(rec_dir, f"{c}.json")))
        s = rec["sessions"][-1]
        if s["turns"] != args.turns or s["ended"] is None:
            problems.append(f"{c}: portal record turns={s['turns']} ended={s['ended']}")
    for x in problems:
        print("PROBLEM", x)
    print("OK: no errors, nothing mixed up" if not (errors or problems) else
          f"{len(errors)} errors, {len(problems)} problems")


if __name__ == "__main__":
    main()
