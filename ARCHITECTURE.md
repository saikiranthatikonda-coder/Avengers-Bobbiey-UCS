# Bobbiey Unified Command System — Architecture

## Current state (Phase 1 · AI Command Dashboard)

```
┌─────────────────────────── BROWSER (single-page HUD) ───────────────────────────┐
│ index.html + app.js + style.css                                                 │
│ · WebSocket /ws (live events)  · REST /api/*  · getUserMedia presence monitor   │
└──────────────────────────────────┬──────────────────────────────────────────────┘
                                   │
┌──────────────────────────────────▼──────────────────────────────────────────────┐
│ FastAPI (main.py) — single process, asyncio                                     │
│                                                                                 │
│  hub.py            in-process pub/sub → WS fan-out                              │
│  agents.py         ten agents, the AGENT ARMY (status, task, confidence)       │
│  brain.py          LLM chain: claude CLI → local LLM → rule templates           │
│  llm_local.py      OpenAI-compatible client (Ollama / LM Studio / vLLM)         │
│  insights.py       JARVIS Insights engine + executive briefings                 │
│  threats.py        Threat Intelligence engine (risk score, incident feed)       │
│  agenda.py         Calendar + inbox + calendar intelligence                     │
│  google_sync.py    Google Calendar OAuth + sync engine                          │
│  voice.py          faster-whisper STT, wake-phrases, intent router, memory      │
│  tts.py            SAPI voice output (per-utterance process)                    │
│  services.py       psutil telemetry + NewsAPI                                   │
│  weather.py        skydata.py: NOAA, NASA …                                     │
│  facts.py          instant answers, only for sentences understood completely    │
│  places.py         one place finder (OpenStreetMap, Photon)                     │
│  connectivity.py   netsh WiFi / Bluetooth / ping                                │
│  routines.py       APScheduler: agent rotation, syncs, ticks, 08:30 briefing    │
└─────────────────────────────────────────────────────────────────────────────────┘
```

State is in-memory; persistence is file-based (waitlist.jsonl, token.json).
This is correct for a single-operator local deployment.

## Real-Time Interaction & Action Engine (foundational, since 2026-10-05)

Every command, whether spoken, typed, clicked, clapped or raised by a subsystem,
goes through **one pipeline**, `realtime.Engine.submit()`:

```
 voice.py ─┐  (wake word / follow-up / "stop" / double clap)
 ask box ──┼─► Engine.submit(text, source, agent?)        realtime.py
 /api/ask ─┤        │  RECEIVED → ACK (instant, broadcast)
 /api/cmd ─┘        ▼
            intents.match()  ── fast path, no LLM ──► live data / allow-listed action
                    │ (no match)                      (win_actions.py, browser, dashboard)
                    ▼
            intents.delegate() → JARVIS keeps it or HANDOFF → specialist
                    ▼
            Avenger.handle_stream() → Brain.stream()  Claude stream-json → Ollama SSE → templates
                    │ tokens ──► {"type":"cmd","stage":"delta"} ──► dashboard LIVE COMMANDS
                    │        └─► SentenceChunker ──► TTSPlayer (persistent speaker) ──► audio
                    ▼
            DONE / FAILED / CANCELLED  + timings (ack, route, first token, first audio, total)
```

| Piece | File | Role |
|---|---|---|
| Engine | `realtime.py` | Lifecycle, events, cancellation, shared context, latency stats (`/api/engine`) |
| Fast path | `intents.py`, `facts.py` | Deterministic handlers, only for sentences they understand completely (time, telemetry, network, weather, news, agenda, threats, fleet, missions, dashboard, browser, Windows actions, cancel) + `delegate()` routing table |
| Small orders | `acts.py`, `orders.py` | "Close it", "go back", "press SCAN": before any model, 0.02 to 0.16 s to the page. A miss may ask a small local model that is already in memory for one order out of fixed lists |
| Phone | `mobile.py`, `auth.py`, `static/mobile.*` | The same engine and the same live line, from the phone's browser. `main._hands`: this PC, or a phone approved here, over https |
| Actions | `win_actions.py`, `programs.py`, `frontwin.py` | Allow-listed actions: the programs this computer itself lists, folders, media/volume keys, lock. Never a path or a command. What opens is brought to the front, and that is checked. Audited |
| Approval gate | `computeruse_core.py`, `gatewords.py`, `frontmac.py` | Before a key, a text or a click, BUCS asks the computer what it would hit at that moment (`reflex_win.py` on Windows, `frontmac.py` on a Mac, `webhands.py` in its own browser). What sends, pays, deletes, runs or confirms waits for a YES |
| Streaming | `brain.py` / `llm_local.py` | `Brain.stream()`: Claude `--output-format stream-json`, stop reading at message end (saves ~2 s), Ollama SSE |
| Speech | `tts.py` | Persistent PowerShell speaker (~1.4 s vs 2.8 s/utterance), `cancel()` barge-in in ~10 ms, real playback-start callback |
| Voice | `voice.py` | Wake word → engine. Bare wake word / double clap → `summon`. Double clap while speaking = interrupt |

**Measured on the dev laptop (2026-10-05):** fast path 0–2 ms end-to-end. Claude path
first token ~1.9 s, first audio ~2.5 s, total ~2.5–3.5 s for short replies (previously
~5 s to generate + 2.8 s speech start). Cancel mid-stream ~0.5 s (CLI process killed).

**Extension contract for every phase:** add a fast-path handler to `intents.HANDLERS`
(or a route to `intents.ROUTES`), or call `state["engine"].submit(text, source="agent")`
from a subsystem. Events, timings, cancellation, context, speech and the dashboard
console come for free.

## HOMOSAPIEN × SUPER INTELLIGENCE (v10)

Six senses, each a module of its own behind the pipeline above. `connection.py` collects their state for the
command centre, for the agents and for "what can you see?".

```
 microphone ─► ears.py (Silero VAD) ─► voice.py (Whisper) ─┐
 screen ─┐                                                 │
 camera ─┼─► eyes.py ─► eyes_core.py (PaddleOCR · YOLOX) ──┤        ┌─► Claude, already waiting (hotline.py)
 papers ─┘   permission · private windows · nothing stored ├─► Engine.submit() ─► brain.py ─► Ollama, offline
 home   ◄─► homelink.py ◄═ WebSocket ═► Home Assistant ────┤        └─► no AI at all: intents, home, plain commands
 typing, SIDEKICK, routines ───────────────────────────────┘                │
                                                                            ▼
                     ┌───────────────────────── the gate: Send · Delete · Pay · Unlock ask first ───┐
                     ▼                              ▼                               ▼               ▼
        reflex.py ◄═ JSON lines ═► reflex_win.py   webhands.py ◄═ MCP ═►            homelink.py     mouth.py ─► tts.py
        real Windows controls (own process)        Playwright's own browser         the home        Piper · CosyVoice ·
        no controls? computeruse.py with pictures  window                                           system voice
```

| Rule | Where |
|---|---|
| Optional engines are add-ons: fixed version, checksum, own folder, removable | `addons.py` |
| Programs with a GPL licence run as their own process and are never shipped | `mouth.py` (Piper) |
| Anything that may crash or hang is not in BUCS's process: controls, Piper, the browser | `reflex_win.py`, `webhands.py` |
| One EMERGENCY STOP for everything | `talk.stop_everything` |
| Data reaches the page over one line, through the same login and role checks | `liveline.py`, `static/liveline.js` |

**Measured 2026-12-24.** Owner's laptop: first word of an answer 0.8–1.7 s from the waiting session, 1.6–2.4 s without it.
GitHub's machines (Windows, macOS, Linux): text in a picture 0.13–0.28 s (fast) and 0.31–0.67 s (accurate), objects in a photo
0.05–0.12 s, a sentence spoken by Piper 0.2–0.5 s once it is running (1 s on a busy laptop), a form with five fields and buttons in a web page 0.2–0.4 s, five steps
in a Windows program 0.03–0.04 s, a change in Home Assistant visible after 0.007 s. CosyVoice needs a graphics card: on a
plain processor each second of speech took six.

## Target stack & migration path

| Layer     | Today                  | Target (Phase 3-4)        | Migration trigger                |
|-----------|------------------------|---------------------------|----------------------------------|
| Frontend  | Vanilla JS HUD         | Next.js + TS + Tailwind + Framer Motion | >1 operator, auth'd sessions |
| Backend   | FastAPI ✅ (keep)      | FastAPI (unchanged)       | —                                |
| Database  | in-memory + JSONL      | PostgreSQL                | history queries, multi-device    |
| Memory    | Python dicts           | Redis                     | multi-process / worker split     |
| AI runtime| claude CLI + Ollama ✅ | Ollama-first              | already supported                |
| Agents    | custom asyncio         | LangGraph                 | Phase 2 agent-to-agent delegation|
| Vision    | frame-diff + PaddleOCR + YOLOX ✅ (v10) | video understanding | a model that is fast enough on a laptop |
| Voice     | Silero + Whisper + Piper / CosyVoice ✅ (v10) | speech-to-speech model | runs locally at conversation speed |
| Auth      | password, sessions, API tokens, roles ✅ | single sign-on | several operators                |

### Why not rewrite now
The current asyncio monolith ships value daily and has zero infra cost. Each
target component slots in behind an existing seam:
- `hub.py` broadcast API → swap internals to Redis pub/sub, callers unchanged.
- `agenda/threats/insights` snapshot() dicts → become SQLAlchemy queries.
- `Avenger.handle()` → becomes a LangGraph node; roster/UI contract unchanged.
- The HUD's WS message contract is the API spec a Next.js client would consume.

### Phase roadmap
1. **AI Command Dashboard** — this repo, running now ✅
2. **Multi-Agent Intelligence** — LangGraph delegation between Avengers, shared task board (`task_queue` fields already in place)
3. **Computer Vision Ops** — OpenCV/MediaPipe service publishing to the hub; multi-camera; zones (presence contract already defined: active/idle/away/no-user)
4. **Enterprise Command Platform** — Postgres + Redis + Next.js + OAuth logins, multi-site
5. **Autonomous Decision Support** — insights engine gains propose→simulate→approve→execute loop with human sign-off
