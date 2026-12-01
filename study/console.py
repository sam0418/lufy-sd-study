"""System actions behind the experimenter console (the admin page).

Everything the operating guide used to do with terminal commands: check the four
services and Tailscale Funnel, start what is down, turn Funnel on or off, back up
runs/, and move pilot data aside. The portal calls these; `run` is injectable so
tests never touch the real machine.
"""
import os
import re
import shutil
import signal
import subprocess
import time

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Programs started from the portal must not inherit the portal's .env values
# (PORT, ADMIN_TOKEN, ...), or an engine would read the portal's PORT.
CLEAN_ENV_KEYS = ("PATH", "HOME", "USER", "LANG", "LC_ALL", "TMPDIR", "SHELL")


def clean_env():
    env = {k: os.environ[k] for k in CLEAN_ENV_KEYS if k in os.environ}
    env["PATH"] = env.get("PATH", "/usr/bin:/bin") + ":/usr/local/bin:/opt/homebrew/bin"
    return env


def default_run(cmd, timeout=20):
    """Run a command; returns (exit code, combined output)."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=ROOT, env=clean_env())
        return p.returncode, (p.stdout + p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, str(e)


def tailscale_bin():
    for c in (shutil.which("tailscale"), "/usr/local/bin/tailscale",
              "/Applications/Tailscale.app/Contents/MacOS/Tailscale"):
        if c and os.path.exists(c):
            return c
    return "tailscale"


def _up(url, path):
    try:
        return requests.get(url.rstrip("/") + path, timeout=3).status_code == 200
    except requests.RequestException:
        return False


def funnel_status(run=default_run):
    """{'on': bool, 'url': str|None, 'error': str|None}"""
    code, out = run([tailscale_bin(), "funnel", "status"])
    if code != 0 and "No serve config" not in out:
        return {"on": False, "url": None, "error": out[-300:] or "tailscale not available"}
    m = re.search(r"https://[\w.-]+\.ts\.net", out)
    on = "Funnel on" in out or "proxy http://127.0.0.1" in out
    return {"on": on, "url": m.group(0) if m else None, "error": None}


def status(engines, gemma_url, run=default_run):
    """Health of every part, for the top of the console."""
    return {
        "A": _up(engines["A"], "/health"),
        "B": _up(engines["B"], "/health"),
        "gemma": _up(gemma_url, "/models"),
        "funnel": funnel_status(run),
    }


def funnel(on, port, run=default_run):
    cmd = [tailscale_bin(), "funnel", "--bg", str(port)] if on else [tailscale_bin(), "funnel", "reset"]
    return run(cmd)


def start_missing(run=default_run):
    """Start gemma and any engine that is not running (both scripts skip what is already up)."""
    outs = []
    for script in ("scripts/start_gemma.sh", "scripts/run_all.sh"):
        code, out = run(["bash", os.path.join(ROOT, script)], timeout=60)
        outs.append(out)
        if code != 0:
            return False, "\n".join(outs)
    return True, "\n".join(outs)


def backup(runs_dir, dest_root=None):
    """Copy runs/ (participant data) to ~/Desktop/lufy_backup_<time>. Returns the folder."""
    dest_root = dest_root or os.path.join(os.path.expanduser("~"), "Desktop")
    dest = os.path.join(dest_root, "lufy_backup_" + time.strftime("%Y%m%d-%H%M"))
    shutil.copytree(runs_dir, dest, ignore=shutil.ignore_patterns(".env", "*.tmp"), dirs_exist_ok=True)
    return dest


def _listen_pid(port, run):
    code, out = run(["lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN"])
    return [int(x) for x in out.split() if x.isdigit()] if code == 0 else []


def stop_engines(engines, run=default_run, kill=os.kill, wait=time.sleep):
    """Stop the two engine processes (only them: found by their listening port)."""
    for url in engines.values():
        port = int(url.rsplit(":", 1)[1].split("/")[0])
        for pid in _listen_pid(port, run):
            kill(pid, signal.SIGTERM)
    for _ in range(20):
        if not any(_up(u, "/health") for u in engines.values()):
            return True
        wait(0.5)
    return False
