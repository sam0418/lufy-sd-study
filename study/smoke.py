"""End-to-end check of the running system, through the public portal like a participant.

Drives one participant through a session with each bot (start, a few turns,
stop, the 3 QA pairs), waits for end-of-session processing, then checks what
each engine wrote. Run from the repo root with all services up:

    python -m study.smoke --code P00                 # uses runs/participants.json
    python -m study.smoke --archive                  # move all test data aside afterwards

It costs a few cents (IPE, summaries, SD tagging and embeddings use the OpenAI
API). The transcript is saved to runs/logs/smoke_transcript.json.
"""
import argparse
import glob
import hashlib
import json
import os
import shutil
import sys
import time

import requests

RUNS = "runs"
MESSAGES = {
    1: ["Hi LUFY! I'm Test, a 24-year-old master's student from Malaysia. I study robotics at Osaka University.",
        "Not bad! My experiment failed again today, the robot arm keeps dropping the cup.",
        "I think I'll cook nasi lemak tonight to relax. My mom taught me when I was a kid.",
        "On weekends I play badminton with my lab mates near the Toyonaka campus.",
        "Thanks, it was nice talking to you!"],
}


def run_bot(base, token, n_turns):
    s = requests.Session()
    out = {"turns": []}
    home = s.get(f"{base}/p/{token}", allow_redirects=False)
    assert home.status_code == 200 and "Start chatting with LUFY" in home.text, home.text[:300]
    bot = home.text.split("Start chatting with LUFY ")[1][0]
    t0 = time.time()
    r = s.post(f"{base}/p/{token}/begin", allow_redirects=False)
    assert r.headers["Location"].endswith("/chat"), r.headers.get("Location")
    chat = s.get(f"{base}/api/{token}/chat").json()
    out.update(bot=bot, opener=chat["history"][-1]["text"], start_seconds=round(time.time() - t0, 1))
    for text in MESSAGES[1][:n_turns]:
        t0 = time.time()
        r = s.post(f"{base}/api/{token}/turn", json={"text": text})
        assert r.status_code == 200, r.text
        out["turns"].append({"user": text, "bot": r.json()["text"], "seconds": round(time.time() - t0, 1)})
    assert s.post(f"{base}/api/{token}/stop", json={}).status_code == 200
    qa = s.get(f"{base}/p/{token}", allow_redirects=False)
    assert qa.headers["Location"].endswith("/qa"), "QA form did not come after stop"
    form = {"q0": "Where am I from?", "a0": "Malaysia", "q1": "What do I study?", "a1": "Robotics",
            "q2": "What will I cook tonight?", "a2": "Nasi lemak"}
    assert s.post(f"{base}/p/{token}/qa", data=form, allow_redirects=False).status_code == 302
    return out


def wait_post(code, bots, timeout=900):
    t0 = time.time()
    while time.time() - t0 < timeout:
        done = {}
        for b in bots:
            path = os.path.join(RUNS, "logs", f"bot_{b}.jsonl")
            events = [json.loads(line) for line in open(path)] if os.path.exists(path) else []
            mine = [e for e in events if e.get("code") == code and e["event"] in ("post_done", "post_error")]
            if mine:
                done[b] = mine[-1]
        if len(done) == len(bots):
            return done
        time.sleep(10)
    raise SystemExit(f"end-of-session processing not finished after {timeout}s")


def check_files(name):
    report = {}
    for b in ("A", "B"):
        root = os.path.join(RUNS, b, "memories", f"{name}_memories")
        labels = json.load(open(os.path.join(root, "sd_labels.json"))) if os.path.exists(
            os.path.join(root, "sd_labels.json")) else {}
        count = open(os.path.join(root, "LUFY_count.txt")).read() if os.path.exists(
            os.path.join(root, "LUFY_count.txt")) else ""
        docs = json.load(open(os.path.join(root, "docstore.json")))["docstore/data"].values()
        summaries = {hashlib.sha256(d["__data__"]["text"].encode()).hexdigest() for d in docs
                     if d["__data__"]["metadata"].get("filetype") == "summary"}
        report[b] = {"key_summary": os.path.exists(os.path.join(root, "key_summary.txt")),
                     "summaries_labelled": len(summaries & set(labels)),
                     "sd_labelled": len(labels), "sd_true": sum(v.get("sd", False) for v in labels.values()),
                     "sd_errors": sum("error" in v for v in labels.values()),
                     "sd_first_line": "SD memories kept" in count,
                     "lufy_count": count.strip().splitlines()[-5:]}
    return report


def archive(runs=RUNS, quiet=False, data_dir=None, log_dir=None):
    """Move all participant data aside (nothing deleted). Stop the engines first. Returns the folder."""
    dest = os.path.join(runs, "_smoke_archive", time.strftime("%Y%m%d-%H%M%S"))
    data_dir = data_dir or os.path.join(runs, "portal", "data")
    log_dir = log_dir or os.path.join(runs, "logs")
    moved = []
    for src in glob.glob(os.path.join(runs, "[AB]", "memories")) + glob.glob(data_dir) \
            + glob.glob(os.path.join(log_dir, "bot_*.jsonl")):
        target = os.path.join(dest, os.path.relpath(src, runs))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.move(src, target)
        moved.append(src)
    if not quiet:
        print(f"moved {len(moved)} paths to {dest} (stop the services first; nothing deleted)")
    return dest, moved


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--code", default="P00")
    ap.add_argument("--turns", type=int, default=5)
    ap.add_argument("--archive", action="store_true")
    args = ap.parse_args()
    if args.archive:
        return archive()

    p = json.load(open(os.path.join(RUNS, "participants.json")))[args.code]
    result = {"generator": json.load(open(os.path.join(RUNS, "generator.json")))["backend"]
              if os.path.exists(os.path.join(RUNS, "generator.json")) else "gpt-4o"}
    result["sessions"] = [run_bot(args.base, p["token"], args.turns) for _ in range(2)]
    for s in result["sessions"]:
        lat = [t["seconds"] for t in s["turns"]]
        print(f"LUFY {s['bot']}: opener {s['start_seconds']}s, replies {min(lat)}-{max(lat)}s "
              f"(mean {sum(lat) / len(lat):.1f}s)")
    print("waiting for end-of-session processing ...")
    result["post"] = wait_post(args.code, [s["bot"] for s in result["sessions"]])
    for b, e in result["post"].items():
        print(f"  {b}: {e['event']} " + (f"in {e['seconds']:.0f}s" if "seconds" in e else e.get("error", "")[-300:]))
    result["files"] = check_files(p["name"])
    print(json.dumps(result["files"], indent=2, ensure_ascii=False))
    with open(os.path.join(RUNS, "logs", "smoke_transcript.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    f = result["files"]
    ok = all(e["event"] == "post_done" for e in result["post"].values()) and \
        f["B"]["sd_first_line"] and not f["A"]["sd_first_line"] and \
        f["A"]["summaries_labelled"] == f["B"]["summaries_labelled"] == 0
    print("SMOKE OK" if ok else "SMOKE FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
