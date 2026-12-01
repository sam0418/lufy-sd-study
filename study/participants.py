"""Participant codes (shared, read-only) and LINE-user bindings (per bot).

participants.json (written by the experimenter, shared by both bots):

    {"P01": {"name": "Amos", "first": "A"},
     "P02": {"name": "Ellen", "first": "B"}}

`name` is what LUFY calls the participant and is also LUFY's memory folder
key and a regex fragment inside lufy/IPE.py, so it must be letters only.
`first` is which bot the participant talks to first each day (counterbalancing).

A participant links their LINE account by sending "join P01" to each bot.
LINE user ids differ between providers, so bindings are stored per bot in
the bot's own run directory (bindings.json).
"""
import json
import os
import re
import secrets
import threading

NAME_RE = re.compile(r"^[A-Za-z]{1,20}$")
JOIN_RE = re.compile(r"^\s*join\s+(\S+)\s*$", re.I)

_lock = threading.Lock()


class Registry:
    def __init__(self, participants_file, bindings_file="./bindings.json"):
        self.participants_file = participants_file
        self.bindings_file = bindings_file

    def codes(self):
        with open(self.participants_file, "r", encoding="utf-8") as f:
            codes = json.load(f)
        seen = {}
        for code, p in codes.items():
            if not NAME_RE.match(p.get("name", "")):
                raise ValueError(f"{code}: name must be letters only, got {p.get('name')!r}")
            if p["name"] in seen:  # the name is LUFY's memory folder key
                raise ValueError(f"{code}: name {p['name']!r} already used by {seen[p['name']]}")
            seen[p["name"]] = code
        return codes

    # ---- editing (experimenter console) --------------------------------
    def _write(self, codes):
        tmp = self.participants_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(codes, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.participants_file)

    def suggest(self):
        """Next free code (P01, P02, ...) and the first bot that keeps A-first and B-first balanced."""
        codes = self.codes() if os.path.exists(self.participants_file) else {}
        nums = [int(c[1:]) for c in codes if re.fullmatch(r"P\d+", c)]
        n = max([n for n in nums if n > 0], default=0) + 1
        firsts = [p.get("first") for p in codes.values()]
        first = "B" if firsts.count("A") > firsts.count("B") else "A"
        return f"P{n:02d}", first

    def add(self, name, first, code=None):
        """Add a participant with a fresh token. Returns the new code; raises ValueError on bad input."""
        name = (name or "").strip()
        if not NAME_RE.match(name):
            raise ValueError("名字只能用 1–20 個英文字母，不能有空格、數字或中文。")
        if first not in ("A", "B"):
            raise ValueError("先聊的 bot 要選 A 或 B。")
        with _lock:
            codes = self.codes() if os.path.exists(self.participants_file) else {}
            code = (code or self.suggest()[0]).strip().upper()
            if not re.fullmatch(r"P\d{1,3}", code):
                raise ValueError("編號要像 P01 這樣。")
            if code in codes:
                raise ValueError(f"{code} 已經存在。")
            if any(p["name"].lower() == name.lower() for p in codes.values()):
                raise ValueError(f"名字 {name} 已經有人用了，加一個字母區分。")
            codes[code] = {"name": name, "first": first, "token": secrets.token_urlsafe(16)}
            self._write(codes)
            return code

    def remove(self, code):
        with _lock:
            codes = self.codes()
            if codes.pop(code, None) is None:
                raise ValueError(f"{code} 不存在。")
            self._write(codes)

    def ensure_tokens(self):
        """Give every participant a token (kept if present). Returns the codes."""
        with _lock:
            codes = self.codes()
            missing = [p for p in codes.values() if not p.get("token")]
            for p in missing:
                p["token"] = secrets.token_urlsafe(16)
            if missing:
                self._write(codes)
            return codes

    def _bindings(self):
        if not os.path.exists(self.bindings_file):
            return {}
        with open(self.bindings_file, "r", encoding="utf-8") as f:
            return json.load(f)

    def lookup(self, line_user_id):
        """Return (code, participant dict) or (None, None)."""
        code = self._bindings().get(line_user_id)
        if code is None:
            return None, None
        return code, self.codes().get(code)

    def bound_users(self):
        codes = self.codes()
        return {uid: (c, codes[c]) for uid, c in self._bindings().items() if c in codes}

    def join(self, line_user_id, code):
        """Bind; returns (ok, message_key)."""
        code = code.upper()
        with _lock:
            codes = self.codes()
            if code not in codes:
                return False, "unknown_code"
            b = self._bindings()
            if b.get(line_user_id) == code:
                return True, "already"
            if code in b.values():
                return False, "code_taken"
            if line_user_id in b:
                return False, "already_other"
            b[line_user_id] = code
            tmp = self.bindings_file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(b, f, indent=2)
            os.replace(tmp, self.bindings_file)
            return True, "joined"
