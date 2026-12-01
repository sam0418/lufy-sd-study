"""Portal + engine service end to end, in-process, with a fake LUFY session."""
import json
import os
import sys
import time
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from study import portal  # noqa: E402
from study.engine_server import create_app as engine_app  # noqa: E402
from study.service import ConditionService  # noqa: E402

T0 = 1795600800  # 2026-11-26 10:00 JST


class FakeSession:
    stores = {}

    def __init__(self, name, sd_first=False, tag_sd=True):
        self.st = FakeSession.stores.setdefault((sd_first, name), {"active": False})
        self.conv_dir = "/nonexistent"
        self.posted = []

    def state(self):
        return dict(self.st)

    def start(self):
        n = self.st.get("session", 0) + 1
        self.st.update(active=True, session=n, turns=0, response=f"hello {n}",
                       started_at=time.time(), last_at=time.time(), pending_post=None)
        return f"hello {n}", n

    def turn(self, q):
        self.st["turns"] += 1
        self.st["response"] = f"echo:{q}"
        self.st["last_at"] = time.time()
        return f"echo:{q}", self.st["session"]

    def close(self):
        self.st["active"] = False
        self.st["pending_post"] = self.st["session"] if self.st["turns"] else None
        return self.st["pending_post"]

    def post_session(self, s):
        self.st["pending_post"] = None


class Cfg:
    def __init__(self, tmp, key, sd):
        self.bot_key, self.condition, self.sd_first, self.tag_sd_in_control = key, "x", sd, True
        self.participants_file = str(tmp / "participants.json")
        self.log_dir = str(tmp / "logs")
        self.idle_close_min = 20


class InProcessEngines:
    """EngineClient over Flask test clients instead of HTTP."""

    def __init__(self, apps):
        self.clients = {k: a.test_client() for k, a in apps.items()}

    def call(self, bot, method, name, action, body=None):
        r = self.clients[bot].open(f"/v1/{name}/{action}", method=method, json=body)
        return r.status_code, r.get_json()


class FakeRun:
    """Stands in for subprocess: records commands, answers like tailscale/lsof/scripts would."""

    def __init__(self, funnel_on=False):
        self.calls, self.funnel_on = [], funnel_on

    def __call__(self, cmd, timeout=20):
        self.calls.append(cmd)
        if cmd[1:3] == ["funnel", "status"]:
            return (0, "# Funnel on:\nhttps://mac-mini.tailtest.ts.net (Funnel on)\n|-- / proxy http://127.0.0.1:8000"
                    if self.funnel_on else "No serve config")
        if cmd[1:3] == ["funnel", "--bg"]:
            self.funnel_on = True
        if cmd[1:3] == ["funnel", "reset"]:
            self.funnel_on = False
        return 0, ""


def setup(tmp_path, questionnaire=None, run=None):
    (tmp_path / "participants.json").write_text(json.dumps(
        {"P01": {"name": "Amos", "first": "B", "token": "tok1"}}))
    if questionnaire:
        (tmp_path / "q.json").write_text(json.dumps(questionnaire))
    FakeSession.stores.clear()
    services = {"A": ConditionService(Cfg(tmp_path, "A", False), FakeSession),
                "B": ConditionService(Cfg(tmp_path, "B", True), FakeSession)}
    cfg = portal.PortalConfig()
    cfg.participants_file = str(tmp_path / "participants.json")
    cfg.data_dir = str(tmp_path / "data")
    cfg.questionnaire_file = str(tmp_path / "q.json")
    cfg.tz = ZoneInfo("Asia/Tokyo")
    cfg.admin_token = "adm"
    cfg.generator_file = str(tmp_path / "generator.json")
    cfg.log_dir = str(tmp_path / "logs")
    cfg.public_url = "https://example.ts.net"
    now = [T0]
    app = portal.create_app(cfg, InProcessEngines({k: engine_app(s) for k, s in services.items()}),
                            clock=lambda: now[0], run=run or FakeRun())
    return app.test_client(), services, now, tmp_path


def drain(services):
    """Run queued end-of-session processing now (the worker thread is not started in tests)."""
    for svc in services.values():
        while not svc.post_q.empty():
            code, name, session = svc.post_q.get_nowait()
            svc._session(name).post_session(session)


def chat_once(c, bot_expected):
    r = c.get("/p/tok1")
    assert f"Start chatting with LUFY {bot_expected}" in r.get_data(as_text=True)
    r = c.post("/p/tok1/begin")
    assert r.headers["Location"].endswith("/p/tok1/chat")
    d = c.get("/api/tok1/chat").get_json()
    assert d["bot"] == bot_expected and d["history"][-1]["role"] == "bot"
    assert c.post("/api/tok1/turn", json={"text": "I'm a student"}).get_json()["text"] == "echo:I'm a student"
    assert c.post("/api/tok1/stop", json={}).status_code == 200
    r = c.get("/p/tok1")
    assert r.headers["Location"].endswith("/p/tok1/qa")
    form = {f"{x}{k}": "x" for x in "qa" for k in range(3)}
    assert c.post("/p/tok1/qa", data={**form, "a2": ""}).status_code == 200      # incomplete: stays
    assert c.post("/p/tok1/qa", data=form).status_code == 302


def test_full_day_flow(tmp_path):
    c, services, now, tmp = setup(tmp_path)
    assert c.get("/p/wrong").status_code == 404
    chat_once(c, "B")            # first = B
    chat_once(c, "A")            # same day, then A
    assert "That's all for today" in c.get("/p/tok1").get_data(as_text=True)
    rec = json.loads((tmp / "data" / "P01.json").read_text())
    assert [(s["bot"], s["turns"], s["end_reason"]) for s in rec["sessions"]] == [("B", 1, "user"), ("A", 1, "user")]
    assert len(rec["sessions"][0]["qa"]["pairs"]) == 3
    now[0] += 86400
    drain(services)
    chat_once(c, "B")            # next day


def test_idle_close_is_reconciled(tmp_path):
    c, services, now, tmp = setup(tmp_path)
    c.post("/p/tok1/begin")
    c.post("/api/tok1/turn", json={"text": "hi"})
    FakeSession.stores[(True, "Amos")]["last_at"] -= 21 * 60
    services["B"].sweep_once()
    assert c.get("/p/tok1").headers["Location"].endswith("/p/tok1/qa")
    rec = json.loads((tmp / "data" / "P01.json").read_text())
    assert rec["sessions"][0]["end_reason"] == "idle" and rec["sessions"][0]["turns"] == 1


def test_questionnaire_after_last_session(tmp_path):
    q = {"items": [{"id": "enjoy", "text": "placeholder", "scale": 7, "low": "1", "high": "7"}], "per_bot": True}
    c, services, now, tmp = setup(tmp_path, q)
    rec = {"sessions": [{"bot": b, "session": 1, "started": T0 - (d + 1) * 86400, "ended": T0 - d * 86400,
                         "turns": 3, "end_reason": "user", "qa": {"pairs": []}}
                        for d in range(4) for b in "AB"], "questionnaire": None}
    (tmp / "data").mkdir(exist_ok=True)
    (tmp / "data" / "P01.json").write_text(json.dumps(rec))
    assert c.get("/p/tok1").headers["Location"].endswith("/p/tok1/questionnaire")
    assert c.post("/p/tok1/questionnaire", data={"enjoy_A": "5"}).status_code == 200   # B missing
    assert c.post("/p/tok1/questionnaire", data={"enjoy_A": "5", "enjoy_B": "6"}).status_code == 302
    assert "finished the study" in c.get("/p/tok1").get_data(as_text=True)


def test_saving_blocks_next_session_of_same_bot(tmp_path):
    c, services, now, tmp = setup(tmp_path)
    FakeSession.stores[(True, "Amos")] = {"active": False, "session": 1, "turns": 3, "pending_post": 1}
    r = c.post("/p/tok1/begin")
    assert "notice=saving" in r.headers["Location"]


def test_admin_switch_locks_once_data_exists(tmp_path):
    c, services, now, tmp = setup(tmp_path)
    assert c.get("/admin/wrong").status_code == 404
    assert "gpt-4o" in c.get("/admin/adm").get_data(as_text=True)
    c.post("/admin/adm", data={"backend": "gemma"})
    assert json.loads((tmp / "generator.json").read_text())["backend"] == "gemma"
    c.post("/p/tok1/begin")                                   # participant data now exists
    page = c.post("/admin/adm", data={"backend": "gpt-4o"}, follow_redirects=True).get_data(as_text=True)
    assert "已鎖定" in page
    assert json.loads((tmp / "generator.json").read_text())["backend"] == "gemma"


def test_console_adds_lists_and_removes_participants(tmp_path):
    c, services, now, tmp = setup(tmp_path)
    page = c.get("/admin/adm").get_data(as_text=True)
    assert "https://example.ts.net/p/tok1" in page and "編號 P02" in page   # Amos is first=B, so A is suggested
    r = c.post("/admin/adm", data={"action": "add", "name": "Ellen", "first": "A"}, follow_redirects=True)
    assert "已加入 P02" in r.get_data(as_text=True)
    codes = json.loads((tmp / "participants.json").read_text())
    assert codes["P02"]["name"] == "Ellen" and codes["P02"]["first"] == "A" and len(codes["P02"]["token"]) > 10
    assert c.get(f"/p/{codes['P02']['token']}").status_code == 200          # the new link works at once
    bad = c.post("/admin/adm", data={"action": "add", "name": "Ellen 2", "first": "A"}, follow_redirects=True)
    assert "英文字母" in bad.get_data(as_text=True)
    dup = c.post("/admin/adm", data={"action": "add", "name": "ellen", "first": "B"}, follow_redirects=True)
    assert "已經有人用了" in dup.get_data(as_text=True)
    c.post("/p/tok1/begin")                                                 # Amos now has data
    r = c.post("/admin/adm", data={"action": "remove", "code": "P01"}, follow_redirects=True)
    assert "不能刪除" in r.get_data(as_text=True)
    assert "P01" in json.loads((tmp / "participants.json").read_text())
    c.post("/admin/adm", data={"action": "remove", "code": "P02"})
    assert "P02" not in json.loads((tmp / "participants.json").read_text())
    page = c.get("/admin/adm").get_data(as_text=True)
    assert "現在誰在聊天" in page and "Amos" in page.split("現在誰在聊天")[1].split("3. 受試者")[0]


def test_console_funnel_and_start_buttons(tmp_path, monkeypatch):
    from study import console
    monkeypatch.setattr(console, "_up", lambda url, path: False)   # as if nothing runs, even on the Mac mini
    run = FakeRun()
    c, services, now, tmp = setup(tmp_path, run=run)
    page = c.get("/admin/adm").get_data(as_text=True)
    assert "打開對外網址" in page and "啟動沒在跑的服務" in page
    c.post("/admin/adm", data={"action": "funnel_on"})
    assert run.calls[-1][1:] == ["funnel", "--bg", "8000"]
    page = c.get("/admin/adm").get_data(as_text=True)
    assert "關閉對外網址" in page and "https://mac-mini.tailtest.ts.net/p/tok1" in page
    c.post("/admin/adm", data={"action": "funnel_off"})
    assert run.calls[-1][1:] == ["funnel", "reset"]
    c.post("/admin/adm", data={"action": "start"})
    assert [cmd[1].rsplit("/", 1)[1] for cmd in run.calls[-2:]] == ["start_gemma.sh", "run_all.sh"]


def test_console_archive_needs_confirmation_and_nobody_online(tmp_path, monkeypatch):
    from study import console
    run = FakeRun()
    c, services, now, tmp = setup(tmp_path, run=run)
    (tmp / "A" / "memories").mkdir(parents=True)
    monkeypatch.setattr(console, "stop_engines", lambda engines, run: True)
    r = c.post("/admin/adm", data={"action": "archive", "confirm": "no"}, follow_redirects=True)
    assert "ARCHIVE" in r.get_data(as_text=True) and (tmp / "A" / "memories").exists()
    c.post("/p/tok1/begin")                                                 # Amos is chatting
    r = c.post("/admin/adm", data={"action": "archive", "confirm": "ARCHIVE"}, follow_redirects=True)
    assert "有人在聊天" in r.get_data(as_text=True)
    c.post("/api/tok1/stop", json={})
    r = c.post("/admin/adm", data={"action": "archive", "confirm": "ARCHIVE"}, follow_redirects=True)
    assert "沒有刪除" in r.get_data(as_text=True)
    assert not (tmp / "A" / "memories").exists() and not (tmp / "data").exists()
    assert list((tmp / "_smoke_archive").glob("*/A/memories"))
    assert "已鎖定" not in c.get("/admin/adm").get_data(as_text=True)     # generator unlocked again
