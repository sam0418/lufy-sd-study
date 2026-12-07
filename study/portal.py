"""The web study: the only public service.

Each participant gets a personal link /p/<token>. The portal decides what
comes next (study.schedule), talks to the two condition engines on
localhost, and stores per-participant records (sessions, QA pairs,
questionnaire) in PORTAL_DATA. Participants see "LUFY A" and "LUFY B" only;
which is which lives in the engines' .env files.

    cd runs/portal && PYTHONPATH=../.. python -m study.portal
"""
import json
import os
import threading
import time
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv
from flask import Flask, abort, jsonify, redirect, render_template, request, url_for

from . import console, generator, progress, schedule, smoke
from .participants import Registry

MAX_TEXT = 2000


class PortalConfig:
    def __init__(self):
        load_dotenv(os.path.join(os.getcwd(), ".env"))  # runs/portal/.env, not next to this file
        e = os.environ.get
        self.port = int(e("PORT", "8000"))
        self.engines = {"A": e("ENGINE_A_URL", "http://127.0.0.1:8001"),
                        "B": e("ENGINE_B_URL", "http://127.0.0.1:8002")}
        self.participants_file = os.path.abspath(e("PARTICIPANTS_FILE", "../participants.json"))
        self.data_dir = os.path.abspath(e("PORTAL_DATA", "./data"))
        self.questionnaire_file = os.path.abspath(e("QUESTIONNAIRE_FILE", "../questionnaire.json"))
        self.tz = ZoneInfo(e("STUDY_TZ", "Asia/Tokyo"))
        self.sessions_per_bot = int(e("SESSIONS_PER_BOT", "4"))
        self.max_per_bot_per_day = int(e("MAX_PER_BOT_PER_DAY", "1"))
        self.target_min = float(e("SESSION_TARGET_MIN", "10"))  # 10 min since the 12/2 meeting (fatigue); LUFY used 30
        self.admin_token = e("ADMIN_TOKEN", "")  # empty = admin page off
        self.generator_file = os.path.abspath(e("GENERATOR_FILE", "../generator.json"))
        self.log_dir = os.path.abspath(e("LOG_DIR", "../logs"))
        # participants' links start with this (the Tailscale Funnel address of the Mac mini)
        self.public_url = e("PUBLIC_URL", "https://mac-mini.tailf3fdae.ts.net").rstrip("/")
        self.target_turns = int(e("TARGET_TURNS_PER_BOT", "80"))  # ~20 turns per 10-min session x 4 (estimate; adjust after the pilot)
        self.target_people = int(e("TARGET_PARTICIPANTS", "10"))


class EngineDown(Exception):
    pass


class EngineClient:
    """HTTP to the two local engines. Returns (status_code, json)."""

    def __init__(self, urls):
        self.urls = urls

    def call(self, bot, method, name, action, body=None):
        try:
            r = requests.request(method, f"{self.urls[bot]}/v1/{name}/{action}", json=body, timeout=120)
            return r.status_code, r.json()
        except (requests.RequestException, ValueError) as e:
            raise EngineDown(str(e))


class Store:
    """One JSON file per participant code; writes are atomic."""

    def __init__(self, data_dir):
        self.dir = data_dir
        os.makedirs(data_dir, exist_ok=True)
        self.locks = {}
        self.guard = threading.Lock()

    def lock(self, code):
        with self.guard:
            return self.locks.setdefault(code, threading.Lock())

    def load(self, code):
        path = os.path.join(self.dir, f"{code}.json")
        if not os.path.exists(path):
            return {"sessions": [], "questionnaire": None}
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def save(self, code, record):
        os.makedirs(self.dir, exist_ok=True)  # the folder is moved away when pilot data is archived
        path = os.path.join(self.dir, f"{code}.json")
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=2)
        os.replace(path + ".tmp", path)


def create_app(cfg=None, engines=None, clock=time.time, run=console.default_run):
    cfg = cfg or PortalConfig()
    engines = engines or EngineClient(cfg.engines)
    registry = Registry(cfg.participants_file)
    store = Store(cfg.data_dir)
    app = Flask(__name__)

    # ---- helpers -----------------------------------------------------
    def participant(token):
        for code, p in registry.codes().items():
            if token and p.get("token") == token:
                return code, p
        abort(404)

    def questionnaire():
        if not os.path.exists(cfg.questionnaire_file):
            return None
        with open(cfg.questionnaire_file, encoding="utf-8") as f:
            q = json.load(f)
        return q if (q.get("items") or q.get("open")) else None

    def reconcile(code, p):
        """An open session the engine has closed (idle timeout, restart) is closed here too."""
        with store.lock(code):
            rec = store.load(code)
            open_s = [s for s in rec["sessions"] if s.get("ended") is None]
            for s in open_s:
                status, st = engines.call(s["bot"], "GET", p["name"], "state")
                if status == 200 and (not st["active"] or st["session"] != s["session"]):
                    if st["session"] == s["session"]:
                        s["turns"] = st.get("turns") or s.get("turns", 0)
                    s["ended"], s["end_reason"] = clock(), "idle"
            if open_s:
                store.save(code, rec)
            return rec

    def step(code, p, rec):
        return schedule.next_step(rec, p["first"], clock(), cfg.tz, cfg.sessions_per_bot,
                                  cfg.max_per_bot_per_day, questionnaire() is not None)

    def open_session(rec):
        return next((s for s in rec["sessions"] if s.get("ended") is None), None)

    # ---- pages -------------------------------------------------------
    @app.get("/")
    def index():
        return render_template("message.html", title="LUFY study",
                               text="Please open the personal link you received from the experimenter.")

    @app.get("/p/<token>")
    def home(token):
        code, p = participant(token)
        try:
            rec = reconcile(code, p)
        except EngineDown:
            return render_template("message.html", title="Please try again later",
                                   text="The chat service is not reachable right now."), 503
        st, detail = step(code, p, rec)
        if st == "resume":
            return redirect(url_for("chat", token=token))
        if st == "qa":
            return redirect(url_for("qa", token=token))
        if st == "questionnaire":
            return redirect(url_for("survey", token=token))
        return render_template("home.html", token=token, name=p["name"], step=st, bot=detail,
                               done=schedule.progress(rec, p["first"]), total=cfg.sessions_per_bot,
                               target=int(cfg.target_min), notice=request.args.get("notice"))

    @app.post("/p/<token>/begin")
    def begin(token):
        code, p = participant(token)
        rec = reconcile(code, p)
        st, bot = step(code, p, rec)
        if st != "chat":
            return redirect(url_for("home", token=token))
        status, out = engines.call(bot, "POST", p["name"], "start", {"code": code})
        if status != 200:
            return redirect(url_for("home", token=token, notice=out.get("error", "error")))
        with store.lock(code):
            rec = store.load(code)
            if not open_session(rec):
                rec["sessions"].append({"bot": bot, "session": out["session"], "started": clock(),
                                        "ended": None, "turns": 0, "end_reason": None, "qa": None,
                                        "generator": out.get("generator")})
                store.save(code, rec)
        return redirect(url_for("chat", token=token))

    @app.get("/p/<token>/chat")
    def chat(token):
        code, p = participant(token)
        s = open_session(reconcile(code, p))
        if not s:
            return redirect(url_for("home", token=token))
        return render_template("chat.html", token=token, bot=s["bot"], target=int(cfg.target_min))

    @app.route("/p/<token>/qa", methods=["GET", "POST"])
    def qa(token):
        code, p = participant(token)
        rec = reconcile(code, p)
        st, i = step(code, p, rec)
        if st != "qa":
            return redirect(url_for("home", token=token))
        s = rec["sessions"][i]
        error = None
        if request.method == "POST":
            pairs = [{"q": request.form.get(f"q{k}", "").strip()[:MAX_TEXT],
                      "a": request.form.get(f"a{k}", "").strip()[:MAX_TEXT]} for k in range(3)]
            if all(x["q"] and x["a"] for x in pairs):
                with store.lock(code):
                    rec = store.load(code)
                    rec["sessions"][i]["qa"] = {"pairs": pairs, "at": clock()}
                    store.save(code, rec)
                return redirect(url_for("home", token=token))
            error = "Please fill in all three questions and answers."
        return render_template("qa.html", token=token, bot=s["bot"], error=error, form=request.form)

    @app.route("/p/<token>/questionnaire", methods=["GET", "POST"])
    def survey(token):
        code, p = participant(token)
        rec = reconcile(code, p)
        q = questionnaire()
        if step(code, p, rec)[0] != "questionnaire" or q is None:
            return redirect(url_for("home", token=token))
        bots = ["A", "B"] if q.get("per_bot", True) else [None]
        keys = [(it["id"], b) for it in q.get("items", []) for b in bots]
        error = None
        if request.method == "POST":
            answers = {f"{i}{'_' + b if b else ''}": request.form.get(f"{i}{'_' + b if b else ''}")
                       for i, b in keys}
            opens = {o["id"]: request.form.get(o["id"], "").strip()[:MAX_TEXT] for o in q.get("open", [])}
            if all(answers.values()):
                with store.lock(code):
                    rec = store.load(code)
                    rec["questionnaire"] = {"scales": answers, "open": opens, "at": clock()}
                    store.save(code, rec)
                return redirect(url_for("home", token=token))
            error = "Please answer every item."
        return render_template("questionnaire.html", token=token, q=q, bots=bots, error=error)

    # ---- experimenter ------------------------------------------------
    def has_data():
        return any(store.load(code)["sessions"] for code in registry.codes())

    def backend_status(name):
        b = generator.BACKENDS[name]
        if not b["base_url"]:
            return "OpenAI API"
        try:
            ok = requests.get(b["base_url"].rstrip("/") + "/models", timeout=3).status_code == 200
        except requests.RequestException:
            ok = False
        return "server running" if ok else "server NOT reachable"

    def open_sessions():
        out = []
        for code, p in registry.codes().items():
            s = open_session(store.load(code))
            if s:
                out.append({"code": code, "name": p["name"], "bot": s["bot"], "turns": s.get("turns", 0),
                            "minutes": int((clock() - s["started"]) // 60)})
        return out

    def admin_action(action, form):
        """One console button. Returns the message to show; raises ValueError for a refusal."""
        runs_dir = os.path.dirname(cfg.participants_file)
        if action == "generator":
            want = form.get("backend")
            if has_data():
                raise ValueError("已鎖定：已經有受試者資料，回覆模型不能再改（整個實驗要用同一個）。")
            if want not in generator.BACKENDS:
                raise ValueError("沒有這個模型。")
            generator.write_choice(want, cfg.generator_file)
            return f"回覆模型已改成 {want}，之後的 session 會用它。"
        if action == "add":
            code = registry.add(form.get("name"), form.get("first"))
            return f"已加入 {code}。在下面的表格按「複製連結」，傳給這位受試者。"
        if action == "remove":
            code = form.get("code", "")
            if store.load(code)["sessions"]:
                raise ValueError(f"{code} 已經有對話資料，不能刪除。"
                                 "如果是試跑資料，用最下面的「把試跑資料移開」。")
            registry.remove(code)
            return f"已刪除 {code}。"
        if action == "funnel_on":
            code, out = console.funnel(True, cfg.port, run)
            if code != 0:
                raise ValueError("對外網址打不開：" + out[-300:])
            return "對外網址已打開，受試者可以用連結進來了。"
        if action == "funnel_off":
            code, out = console.funnel(False, cfg.port, run)
            if code != 0:
                raise ValueError("對外網址關不掉：" + out[-300:])
            return "對外網址已關閉，受試者現在打不開連結。"
        if action == "start":
            ok, out = console.start_missing(run)
            if not ok:
                raise ValueError("啟動失敗：" + out[-400:])
            return "沒在跑的都啟動了。gemma 要大約 1 分鐘載入，等一下再重新整理這頁。"
        if action == "backup":
            return "已備份到 " + console.backup(runs_dir)
        if action == "archive":
            if form.get("confirm", "").strip() != "ARCHIVE":
                raise ValueError("請在框框裡輸入 ARCHIVE 確認。")
            if open_sessions():
                raise ValueError("現在有人在聊天，等沒人在線上再做。")
            if not console.stop_engines(cfg.engines, run):
                raise ValueError("LUFY A/B 停不下來，什麼都沒有移動。")
            dest, moved = smoke.archive(runs_dir, quiet=True, data_dir=cfg.data_dir, log_dir=cfg.log_dir)
            ok, out = console.start_missing(run)
            note = "" if ok else " 但 LUFY A/B 沒有重新啟動：請按「啟動沒在跑的服務」。"
            return (f"已把 {len(moved)} 個資料夾／檔案移到 {dest}（沒有刪除）。"
                    f"接著在表格裡刪掉試跑的受試者。{note}")
        raise ValueError("不認得的動作。")

    @app.route("/admin/<token>", methods=["GET", "POST"])
    def admin(token):
        if not cfg.admin_token or token != cfg.admin_token:
            abort(404)
        if request.method == "POST":
            # old form (generator radio only) had no action field
            action = request.form.get("action") or ("generator" if "backend" in request.form else "")
            try:
                return redirect(url_for("admin", token=token, msg=admin_action(action, request.form)))
            except ValueError as e:
                return redirect(url_for("admin", token=token, err=str(e)))
        locked = has_data()
        health = console.status(cfg.engines, generator.BACKENDS["gemma"]["base_url"], run)
        base = health["funnel"]["url"] or cfg.public_url
        turns, _, errors, _ = progress.summarize(cfg.log_dir)
        codes = registry.ensure_tokens()
        rows = []
        for code, p in codes.items():
            rec = store.load(code)
            done = schedule.progress(rec, p["first"])
            gens = sorted({s.get("generator") or "?" for s in rec["sessions"]})
            rows.append({"code": code, "name": p["name"], "first": p["first"], "A": done.get("A", 0),
                         "B": done.get("B", 0), "turns": sum(s.get("turns", 0) for s in rec["sessions"]),
                         "turns_A": turns.get((code, "A"), 0), "turns_B": turns.get((code, "B"), 0),
                         "errors": errors.get((code, "A"), 0) + errors.get((code, "B"), 0),
                         "generators": ", ".join(gens) or "-", "has_data": bool(rec["sessions"]),
                         "questionnaire": rec.get("questionnaire") is not None,
                         "link": f"{base}/p/{p['token']}"})
        total = sum(turns.values())
        goal = cfg.target_turns * cfg.target_people * 2
        suggest_code, suggest_first = registry.suggest()
        return render_template("admin.html", current=generator.current(cfg.generator_file),
                               backends={n: {**b, "status": backend_status(n)}
                                         for n, b in generator.BACKENDS.items()},
                               locked=locked, msg=request.args.get("msg"), err=request.args.get("err"),
                               rows=rows, total=cfg.sessions_per_bot, health=health, public=base,
                               online=open_sessions(), total_turns=total, goal=goal,
                               errors=sum(errors.values()), suggest_code=suggest_code,
                               suggest_first=suggest_first, target_turns=cfg.target_turns,
                               target_people=cfg.target_people)

    # ---- chat API ----------------------------------------------------
    def api_session(token):
        code, p = participant(token)
        return code, p, open_session(reconcile(code, p))

    @app.get("/api/<token>/chat")
    def api_chat(token):
        code, p, s = api_session(token)
        if not s:
            return jsonify(error="not_active"), 409
        status, st = engines.call(s["bot"], "GET", p["name"], "state")
        if status != 200:
            return jsonify(error=st.get("error", "error")), status
        return jsonify(bot=s["bot"], history=st["history"], elapsed=clock() - s["started"],
                       target_min=cfg.target_min)

    @app.post("/api/<token>/turn")
    def api_turn(token):
        code, p, s = api_session(token)
        if not s:
            return jsonify(error="not_active"), 409
        text = (request.json or {}).get("text", "").strip()[:MAX_TEXT]
        if not text:
            return jsonify(error="empty"), 400
        status, out = engines.call(s["bot"], "POST", p["name"], "turn", {"code": code, "text": text})
        if status != 200:
            return jsonify(error=out.get("error", "error")), status
        with store.lock(code):
            rec = store.load(code)
            for r in rec["sessions"]:
                if r.get("ended") is None:
                    r["turns"] = out["turns"]
            store.save(code, rec)
        return jsonify(text=out["text"], turns=out["turns"])

    @app.post("/api/<token>/stop")
    def api_stop(token):
        code, p, s = api_session(token)
        if not s:
            return jsonify(ok=True)
        status, out = engines.call(s["bot"], "POST", p["name"], "stop", {"code": code})
        with store.lock(code):
            rec = store.load(code)
            for r in rec["sessions"]:
                if r.get("ended") is None:
                    r["ended"], r["end_reason"] = clock(), "user"
                    if status == 200:
                        r["turns"] = out["turns"]
            store.save(code, rec)
        return jsonify(ok=True)

    @app.errorhandler(EngineDown)
    def engine_down(e):
        if request.path.startswith("/api/"):
            return jsonify(error="engine_down"), 503
        return render_template("message.html", title="Please try again later",
                               text="The chat service is not reachable right now."), 503

    @app.errorhandler(404)
    def not_found(e):
        return render_template("message.html", title="Link not found",
                               text="Please check the link you received from the experimenter."), 404

    return app


if __name__ == "__main__":
    c = PortalConfig()
    create_app(c).run(host="127.0.0.1", port=c.port, threaded=True)
