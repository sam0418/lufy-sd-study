"""The generator switch: one shared choice, model overridden, default gpt-4o."""
import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from tests import stubs  # noqa: E402

stubs.install()
from study import generator  # noqa: E402


def test_default_and_write(tmp_path):
    path = str(tmp_path / "generator.json")
    assert generator.current(path) == "gpt-4o"
    generator.write_choice("gemma", path)
    assert generator.current(path) == "gemma"


def test_client_overrides_model_and_points_to_local_server():
    seen = {}

    def factory(**kw):
        seen["init"] = kw
        create = lambda **k: seen.setdefault("call", k)  # noqa: E731
        return types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create)))

    c = generator.GeneratorClient("gemma", factory=factory)
    c.chat.completions.create(model="gpt-4o", messages=[{"role": "user", "content": "hi"}])
    assert seen["call"]["model"] == generator.BACKENDS["gemma"]["model"]
    assert seen["init"]["base_url"] == generator.BACKENDS["gemma"]["base_url"]
    g = generator.GeneratorClient("gpt-4o", factory=factory)
    assert seen["init"] == {} and g.model == "gpt-4o"
