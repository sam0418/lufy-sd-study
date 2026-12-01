"""Which model writes LUFY's replies: the one switch between the two study routes.

    gpt-4o  LUFY as published (OpenAI API)
    gemma   a local model behind an OpenAI-compatible server (mlx_vlm.server)

Only reply generation (lufy/generate.py and generate_first_conversation.py)
follows the switch. Importance scoring (IPE), summaries and the SD detector
always stay on gpt-4o: IPE is part of LUFY's forgetting, and the detector's
validation numbers are tied to its model.

The choice lives in one file shared by both engines (runs/generator.json), so
the two conditions can never use different generators. Each session records
the generator it started with and keeps it until it ends. The portal's admin
page writes the file and refuses to change it once participant data exists.
"""
import json
import os

from openai import OpenAI

BACKENDS = {
    "gpt-4o": {"model": "gpt-4o", "base_url": None},
    "gemma": {"model": os.environ.get("GEMMA_MODEL", "mlx-community/gemma-4-26B-A4B-it-qat-4bit"),
              "base_url": os.environ.get("GEMMA_URL", "http://127.0.0.1:8095/v1")},
}
DEFAULT = "gpt-4o"


def choice_path():
    return os.path.abspath(os.environ.get("GENERATOR_FILE", "../generator.json"))


def current(path=None):
    """The generator chosen for the study (default: gpt-4o, as in LUFY)."""
    path = path or choice_path()
    if not os.path.exists(path):
        return DEFAULT
    with open(path, encoding="utf-8") as f:
        name = json.load(f).get("backend", DEFAULT)
    if name not in BACKENDS:
        raise ValueError(f"{path}: unknown backend {name!r}; use one of {list(BACKENDS)}")
    return name


def write_choice(name, path=None):
    if name not in BACKENDS:
        raise ValueError(name)
    path = path or choice_path()
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"backend": name, **BACKENDS[name]}, f, indent=2)
    os.replace(path + ".tmp", path)


class _Completions:
    def __init__(self, client, model):
        self._client, self._model = client, model

    def create(self, model=None, **kw):  # LUFY passes model="gpt-4o"; the backend decides
        return self._client.chat.completions.create(model=self._model, **kw)


class _Chat:
    def __init__(self, client, model):
        self.completions = _Completions(client, model)


class GeneratorClient:
    """Stands in for LUFY's module-level `client`: same call, model set by the backend."""

    def __init__(self, name, factory=OpenAI):
        b = BACKENDS[name]
        kw = {"base_url": b["base_url"], "api_key": "local"} if b["base_url"] else {}
        self.name, self.model = name, b["model"]
        self.chat = _Chat(factory(**kw), b["model"])


_clients = {}


def client_for(name):
    if name not in _clients:
        _clients[name] = GeneratorClient(name)
    return _clients[name]
