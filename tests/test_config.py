"""Each service reads the .env of the directory it runs in (runs/A, runs/B, runs/portal)."""
import importlib
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_env_read_from_working_directory(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("BOT_KEY=B\nCONDITION=lufy_sd\nOPENAI_API_KEY=sk-test-123\n")
    for k in ("BOT_KEY", "CONDITION", "OPENAI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.chdir(tmp_path)
    from study import config
    importlib.reload(config)
    c = config.Config()
    assert (c.bot_key, c.condition, c.sd_first) == ("B", "lufy_sd", True)
    assert os.environ["OPENAI_API_KEY"] == "sk-test-123"
