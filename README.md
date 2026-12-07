# LUFY + Self-Disclosure: User Study System

![Python 3.11](https://img.shields.io/badge/python-3.11-1f2937)
![Tests](https://img.shields.io/badge/tests-23%20passed-2e7d32)
![Design](https://img.shields.io/badge/design-within--subjects-374151)
![Status](https://img.shields.io/badge/status-pilot%2012%2F3-6b7280)

**English** · [繁體中文](README.zh-TW.md)

> Private. Unpublished research — do not push to a public remote.

Does an AI chat partner that **keeps what you disclosed about yourself** feel
different from one that does not? This repository runs a within-subjects user
study that compares the original **LUFY** long-term-memory chatbot
(Sumida, Inoue & Kawahara, D&D 2025) with **LUFY + SD**, which is identical
except that, when LUFY forgets, memories containing **self-disclosure (SD)**
are kept first.

| | |
|---|---|
| **Conditions** | A = original LUFY · B = LUFY + SD. Participants only see “A” and “B” (no system names, as agreed on 2026-12-02); both bots introduce themselves as LUFY, as in the LUFY protocol |
| **Manipulation** | Forgetting order only: same prompts, retrieval, retention budget and reply model |
| **Participants** | 10, within-subjects, order of A/B balanced |
| **Sessions** | 4 per bot × about 10 min, no daily limit (about 80 turns per bot, estimate). LUFY used 30 min; shortened on 2026-12-02 to limit fatigue |
| **Not included** | A third condition with SD only (no LUFY scores) was discussed on 2026-12-02 and left out: B already combines LUFY’s ranking with SD. It may be run later offline on the collected data |
| **Measures** | As in the LUFY paper (memory QA accuracy, ratings by 3 raters, retention), plus SD-memory retention |
| **Interface** | A website used at home on a phone or computer |

---

## How it works

### Architecture

```mermaid
flowchart LR
    P["Participant<br/>phone or PC at home"] -- HTTPS --> F["Tailscale Funnel<br/>mac-mini.*.ts.net"]
    F --> W["Study website (portal)<br/>:8000"]
    E["Experimenter console<br/>/admin/token"] --- W
    W --> A["Engine A (LUFY)<br/>:8001 · original forgetting"]
    W --> B["Engine B (LUFY + SD)<br/>:8002 · SD-first forgetting"]
    A --> G["gemma-4-26B-A4B (4-bit)<br/>local reply model :8095"]
    B --> G
    A -. after each session .-> O["OpenAI gpt-4o<br/>scoring · summaries · SD detector"]
    B -. after each session .-> O
    classDef pub fill:#f3f4f6,stroke:#111827,color:#111827
    classDef local fill:#ffffff,stroke:#6b7280,color:#111827
    classDef ext fill:#e5e7eb,stroke:#6b7280,color:#111827,stroke-dasharray: 4 3
    class P,F pub
    class W,E,A,B,G local
    class O ext
```

Everything runs on one Mac mini. Only the website is public; the two engines
and the model server listen on `127.0.0.1`. Which bot is which condition lives
only in each engine’s `.env`.

### One chat turn

```mermaid
sequenceDiagram
    autonumber
    participant U as Participant
    participant W as Website
    participant L as LUFY engine (A or B)
    participant G as gemma (local)
    U->>W: message
    W->>L: turn(name, text)
    L->>L: retrieve memories (LUFY cutoffs 0.6 / 0.75)
    L->>G: LUFY prompt + retrieved memories
    G-->>L: reply (about 1.2 s raw)
    L-->>W: reply + turn count
    W-->>U: reply (about 2.5–3.3 s end to end)
```

### After each session: the only difference

```mermaid
flowchart TD
    S["Session ends<br/>(participant ends it, or 20 min idle)"] --> I["IPE scoring<br/>importance · perplexity · emotion"]
    I --> Z["summarize_wisely<br/>session summary"]
    Z --> T["SD tagging, both conditions<br/>participant’s words only · 19 categories"]
    T --> D{"Condition"}
    D -- "A" --> FA["forget_mechanism_wisely<br/>original order"]
    D -- "B" --> FB["forget_mechanism_sd_first<br/>SD memories ranked first"]
    FA --> K["Same number of memories kept"]
    FB --> K
    style FB fill:#111827,color:#ffffff,stroke:#111827
```

With no SD labels, SD-first forgetting keeps exactly what the original keeps
(`tests/test_forget_equivalence.py`). Both conditions tag SD, so reply latency
is identical and SD retention can be compared; only B uses the tags.

### What it does: a real example from the test run

![Same session, same budget: LUFY kept the session summary, LUFY + SD kept the self-introduction](docs/img/sd_first_example.png)

One scripted session on the Mac mini (2026-12-01). It shows the mechanism, not
a result: whether this changes recall and the conversation is what the study
measures.

---

## Participant experience

![Participant flow: personal link, chat, three QA pairs, other bot](docs/img/participant_flow.png)

```mermaid
flowchart LR
    H["Open personal link"] --> C1["Chat with first bot<br/>~10 min"]
    C1 --> Q1["3 QA pairs"]
    Q1 --> C2["Chat with other bot<br/>~10 min"]
    C2 --> Q2["3 QA pairs"]
    Q2 --> N{"4 sessions<br/>per bot done?"}
    N -- "no: next chat" --> C1
    N -- yes --> QN["Questionnaire<br/>(if configured)"] --> X["Done"]
```

Rules (`study/schedule.py`): bots alternate, the participant’s `first` bot
first; no daily limit, so all 8 sessions can be done in one sitting; the three
QA pairs are required before anything else; a session with no messages does not
count. Forgetting is per session (LUFY counts sessions, not days); it starts the
moment a chat ends and runs while the participant writes the QA pairs.

---

## Running the study

### 1. Start: one double-click

Double-click **`啟動控制台.command`** in Finder (or run `scripts/start_console.sh`).
It keeps the Mac awake, starts gemma, both engines and the website — skipping
whatever already runs — and opens the experimenter console.

### 2. Everything else: the console

![Experimenter console](docs/img/console.png)

| Area | What you do there |
|---|---|
| 1. System status | See whether engines A and B, gemma, the website and the public address are up; start what is down; turn the public address on or off |
| 2. Online now | Who is chatting, which bot, how many turns |
| 3. Participants | Add a participant (code and balanced first bot filled in), copy each personal link, remove someone with no data |
| 4. Numbers | Total turns against the goal (10 × 2 × 80 = 1,600) and errors |
| 5. Reply model | gemma or gpt-4o for both bots; locks once any participant has data |
| 6. Backup and pilot | Copy `runs/` to the Desktop; move pilot data aside (type `ARCHIVE`) |

### 3. Stop

```bash
scripts/stop_all.sh            # website + both engines (by listening port only)
scripts/stop_all.sh --gemma    # also the model server
```

Never `pkill mlx_vlm`: other models run on this Mac as well.

Command-line equivalents still work: `python -m study.admin links --base <url>`,
`python -m study.progress --logs runs/logs`, `python -m study.smoke` (end-to-end
check, a few cents of API) and `python -m study.smoke --archive`.

---

## Study timeline (planned)

```mermaid
gantt
    dateFormat YYYY-MM-DD
    axisFormat %m/%d
    todayMarker off
    section Collection
    First participants (4 days each)   :g1, 2026-12-08, 4d
    Remaining participants             :g2, 2026-12-14, 5d
    section Meetings
    First results to the professors    :milestone, 2026-12-14, 0d
    section Analysis
    QA test · rating · analysis        :a, 2026-12-19, 13d
```

---

## Reply model: two routes

| Route | Writes the replies | Everything else | Use |
|---|---|---|---|
| `gpt-4o` | gpt-4o, as in LUFY | gpt-4o | Same as the paper; about US$0.008 per turn (estimate) |
| `gemma` (current) | local gemma-4-26B-A4B 4-bit via `scripts/start_gemma.sh` | gpt-4o (IPE, summaries, SD detector) | Same model on both sides, so A vs B stays clean; comparing absolute numbers with the LUFY paper is descriptive only |

The choice is stored in `runs/generator.json`, set in the console, locked once
any participant has data, and recorded with every session and log line.
`python -m study.bench_generator gemma` times replies and checks that the model
uses the retrieved memory.

## SD detector

E033 v2, ported verbatim (prompt checked character for character):
`gpt-4o-2024-08-06`, the participant’s words only, 20 utterances per call,
Dou et al.’s 19 categories, `self_disclosure` scope. Frozen 2026-11-21.

| Blind test set | Precision | Recall | Cohen’s κ |
|---|---|---|---|
| E033 v2 | 0.55 | 0.75 | 0.59 |

Not re-validated on study data; reported as a limitation. Labels are stored as
`sd_labels.json`, keyed by the sha256 of each memory’s text; LUFY’s session
summaries are never tagged.

## What changed vs. LUFY

`lufy/` is LUFY-EVO `Code/` (upstream LUFY plus a `perplexity.py`
compatibility fix) at commit `86af756`, **unmodified**. Everything else is new:

| File | Role |
|---|---|
| `study/engine.py` | `chat.py`’s loop driven one message at a time; same constants, cutoffs, prompts and order of side effects (three documented differences, identical across conditions) |
| `study/forget_sd_first.py` | The manipulation |
| `study/sd_tagging.py`, `study/sd_detector.py` | SD labels per memory |
| `study/service.py`, `study/engine_server.py` | One condition as a local JSON service: per-participant lock, background end-of-session processing, idle close, recovery after a restart, turn log |
| `study/portal.py`, `study/schedule.py`, `study/templates/` | The website and the experimenter console |
| `study/console.py` | Console actions: status, Funnel, start services, backup, pilot archive |
| `study/generator.py` | The gpt-4o / gemma switch |
| `study/smoke.py`, `study/progress.py`, `study/admin.py` | End-to-end check, progress, links from the command line |

## Repository layout

```text
lufy/                 original LUFY code (unmodified)
study/                everything new (see above)
scripts/              start_console.sh · run_all.sh · start_gemma.sh · stop_all.sh
runs/                 run-time data (only *.example files are in git)
  A/ B/               one engine each: .env, memories/
  portal/             website: .env, data/ (one JSON per participant)
  logs/               bot_A.jsonl, bot_B.jsonl (every turn), *.out (server logs)
docs/                 participant guides, demo videos, meeting material, img/
tests/                23 tests; stubs replace llama_index and OpenAI
啟動控制台.command      double-click to start everything and open the console
```

## Data produced

| Where (in `runs/`) | What |
|---|---|
| `portal/data/P01.json` | Each participant’s sessions, QA pairs and questionnaire |
| `logs/bot_A.jsonl`, `bot_B.jsonl` | Every turn: text, latency, generator, condition |
| `A/memories/`, `B/memories/` | LUFY memories, `sd_labels.json`, `LUFY_count.txt` (what each forgetting step kept) |

`runs/` is excluded from git except the examples. It holds real conversations:
do not upload it anywhere.

## Setup (once)

```bash
python3 -m venv .venv
.venv/bin/pip install -r lufy/requirements.txt -r requirements-study.txt
cp runs/A/.env.example runs/A/.env           # OPENAI_API_KEY, CONDITION=lufy
cp runs/B/.env.example runs/B/.env           # OPENAI_API_KEY, CONDITION=lufy_sd, PORT=8002
cp runs/portal/.env.example runs/portal/.env # ADMIN_TOKEN (a long random string)
cp runs/participants.example.json runs/participants.json
```

| `runs/portal/.env` key | Default | Meaning |
|---|---|---|
| `ADMIN_TOKEN` | (empty = console off) | The console is `/admin/<ADMIN_TOKEN>` |
| `PUBLIC_URL` | `https://mac-mini.tailf3fdae.ts.net` | Start of participants’ links when Funnel does not report it |
| `SESSIONS_PER_BOT` | 4 | Sessions per bot per participant |
| `SESSION_TARGET_MIN` | 10 | When the “you can end now” banner appears |
| `MAX_PER_BOT_PER_DAY` | 0 | Sessions per bot per day; 0 = no limit |
| `STUDY_TZ` | Asia/Tokyo | Day boundary, used only when `MAX_PER_BOT_PER_DAY` > 0 |
| `TARGET_TURNS_PER_BOT`, `TARGET_PARTICIPANTS` | 80, 10 | Goal shown in the console (80 is an estimate: ~20 turns per 10-min session) |

## Tests

```bash
.venv/bin/python -m pytest -q tests     # no API keys needed
```

Note: `lufy/roberta/inference_large.py` sets `CUDA_VISIBLE_DEVICES=4` (the
authors’ server), so RoBERTa runs on CPU here. It only runs after a session, so
this costs time, not correctness.
