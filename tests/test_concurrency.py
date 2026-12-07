"""Several participants at once on one engine, and on the portal."""
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from tests import stubs  # noqa: E402

stubs.install()
from study import engine  # noqa: E402
from tests import test_portal as tp  # noqa: E402


def test_each_reply_uses_its_own_participants_coin(tmp_path, monkeypatch):
    """LUFY keeps the per-session coin in a module global: concurrent turns must not swap coins."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "generator.json").write_text('{"backend": "gemma"}')
    monkeypatch.setenv("GENERATOR_FILE", str(tmp_path / "generator.json"))
    seen = []

    def slow_generate(related_memory, context, key_summary, user_name):
        coin = engine.generate_mod.random_number
        time.sleep(0.05)  # another thread would overwrite the global here without the lock
        seen.append((user_name, coin, engine.generate_mod.random_number))
        return f"reply to {user_name}"

    monkeypatch.setattr(engine.generate_mod, "generate", slow_generate)
    names = ["Amos", "Ellen", "Kenji", "Mira", "Noor", "Sam"]
    sessions = {n: engine.LufySession(n) for n in names}
    coins = {}
    for n, s in sessions.items():
        s.start()
        coins[n] = s.state()["coin"]

    errors = []

    def chat(n):
        try:
            for i in range(3):
                reply, _ = sessions[n].turn(f"message {i} from {n}")
                assert reply == f"reply to {n}"
        except Exception as e:  # surfaced below
            errors.append(e)

    threads = [threading.Thread(target=chat, args=(n,)) for n in names]
    [t.start() for t in threads]
    [t.join() for t in threads]

    assert not errors
    assert len(seen) == 3 * len(names)
    for name, coin_at_start, coin_at_end in seen:
        assert coin_at_start == coin_at_end == coins[name]
    for n, s in sessions.items():  # every participant's own file, own turns
        lines = open(f"memories/{n}_memories/conversation/1.txt", encoding="utf-8").read().split("\n")
        assert [ln for ln in lines if ln] and all(f"response by {n}:" in ln for ln in lines if ln)
        assert s.state()["turns"] == 3


def test_portal_serves_participants_in_parallel(tmp_path):
    """Many participants chatting at once through the portal: no lost turns, no mixed-up records."""
    c, services, now, tmp = tp.setup(tmp_path)
    codes = json.loads((tmp / "participants.json").read_text())
    names = ["Ellen", "Kenji", "Mira", "Noor", "Sam", "Tara"]
    for i, n in enumerate(names):
        c.post("/admin/adm", data={"action": "add", "name": n, "first": "AB"[i % 2]})
    codes = json.loads((tmp / "participants.json").read_text())
    tokens = [p["token"] for p in codes.values()]
    for tok in tokens:
        assert c.post(f"/p/{tok}/begin").status_code == 302

    errors = []

    def chat(tok):
        client = c.application.test_client()
        try:
            for i in range(4):
                r = client.post(f"/api/{tok}/turn", json={"text": f"hello {i}"})
                assert r.status_code == 200, r.get_json()
            assert client.post(f"/api/{tok}/stop", json={}).status_code == 200
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=chat, args=(tok,)) for tok in tokens]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors

    for code in codes:
        rec = json.loads((tmp / "data" / f"{code}.json").read_text())
        assert len(rec["sessions"]) == 1
        s = rec["sessions"][0]
        assert s["turns"] == 4 and s["ended"] is not None and s["end_reason"] == "user"
        assert s["bot"] == codes[code]["first"]
