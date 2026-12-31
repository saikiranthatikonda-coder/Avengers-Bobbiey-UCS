# BUCS · Unified Command System (Stark Industries × Bobbiey)
## Claude Code Development Instructions

This is the permanent operating manual for Claude Code on this repository.
Facts marked *verified* were checked against the code and this machine on
2026-09-28. If they drift, check the repository and update this file. Don't
trust the file over the repo.

---

### 1. Project Identity

**Bobbiey UCS** (BUCS, Unified Command System; the only brand line is
"Stark Industries × Bobbiey") is a **local-first
AI operational command platform**, a real-world "JARVIS" for one operator.
A single FastAPI process on the operator's machine streams live telemetry,
calendar/mail intelligence, threat monitoring, news, weather, vision presence
and fleet data over WebSockets into a cinematic HUD dashboard. Ten named AI
agents, the AGENT ARMY, drive it (Jarvis, Captain, Stark, Black Widow, Hawkeye,
Hulk, Thor, Vision, Doom, Bob). Since v10 its centre is **HOMOSAPIEN × SUPER INTELLIGENCE**:
listen, see, think, speak, act and home around one face (§6k).
It also has an optional commercial layer (editions/credits) and an optional
Web3 subsystem. The public website is a pitch and waitlist only. The
intelligence runs locally.

---

### 2. Source of Truth

- **This repository is the source of truth** for the project.
- GitHub origin: `https://github.com/saikiranthatikonda-coder/Avengers-Bobbiey-UCS.git`
- Production branch: **`main`**.
- The local repository must stay in sync with GitHub (verify with
  `git status` / `git fetch` before major work).
- `PROJECT_CONTEXT.md`: historical project context, design decisions and
  **hard-won gotchas**. Read the relevant sections before changing related code.
- `ARCHITECTURE.md`: architecture diagram, target stack and migration seams.
- `README.md`: setup and user-facing documentation.
- Also: `FLEET.md` (multi-node setup), `SAAS_PLAN.md` (commercial plan; only on the owner's PC since 28 Dec 2026, git-ignored: never commit it),
  `MIGRATION.md` (moving machines / restoring private data).

Where docs and code disagree, **the code wins**. Mention the gap to the user.

---

### 3. Current Local Development Environment (verified)

| | |
|---|---|
| OS | Windows 11 |
| Repository | `C:\Users\Saikiran\Avengers-Bobbiey-UCS` |
| Python (venv) | **3.11.9** in `.venv` (base: `C:\Users\Saikiran\AppData\Local\Programs\Python\Python311`) |
| System Python | same 3.11 install on PATH; `py` launcher also present |
| Git | Git for Windows 2.55 (the normal `git` on PATH works) |
| Branch | `main` |
| Known HEAD | `bbc0bac` (as of 2026-09-28) |
| Shells | PowerShell 5.1 and Git Bash both available |
| Claude CLI | `C:\Users\Saikiran\.local\bin\claude.exe` (native install, authenticated, **not on PATH**, auto-discovered by `brain.resolve_claude_bin`) |
| Ollama | 0.34.4 at `%LOCALAPPDATA%\Programs\Ollama\ollama.exe` (winget, not on PATH), API `:11434`, model **`llama3.2:3b`** (CPU only, ~2.6 GB RAM loaded) |

**Do not upgrade Python, recreate `.venv`, or install/upgrade dependencies
unless explicitly asked.** (`PROJECT_CONTEXT.md` says "build the venv with
3.12". That note is from the old machine. This machine runs 3.11.9, which is
fine because the code supports 3.10+.)

A second git worktree exists at
`C:\Users\Saikiran\copilot-worktrees\Avengers-Bobbiey-UCS\srisaikiranthatikonda-supreme-doodle`
(branch `srisaikiranthatikonda-supreme-doodle`). Leave it alone unless asked.

Paths under `C:\Users\sai\...` (including the old git binary path and the
OneDrive `jarvis` folder) are **historical**. Do not use them here. See §20.

---

### 4. Repository Structure

Flat Python layout. Everything runs in one process from `main.py`.

**Core backend**
| File | Responsibility |
|---|---|
| `main.py` | FastAPI app, `lifespan` wiring of every service, the core HTTP/WS endpoints, the auth middleware, `/static` mount, vision endpoint. Newer areas are feature modules with their own routes (`FEATURE_MODULES`, §6h) |
| `hub.py` | In-process WebSocket pub/sub. Modules call `hub.broadcast(...)` |
| `agents.py` | The ten agents (AGENT ARMY): status, task, confidence, history |
| `brain.py` | LLM routing: Claude CLI → local OpenAI-compatible LLM → rule templates. Also `see()` for vision |
| `llm_local.py` | OpenAI-compatible client (Ollama / LM Studio / vLLM). Persists choice in `model_pref.json` |
| `local_brain.py` | Rule-based fallback replies so the platform never goes silent |
| `orchestrator.py` | Phase 2: directives, delegation, shared blackboard, preemption, agent consults |
| `shared_memory.py` | Phase 2: persistent cross-agent `TeamMemory` |
| `knowledge.py` | Ranked search across memory/notes/incidents/mail/calendar/agents/news + AI answers |
| `insights.py` | Insight engine, executive briefing, recommendations |
| `productivity.py` | Focus timer, tasks, context switches, score |
| `threats.py` | Threat engine: 6-domain risk matrix, SOC counters, incidents, alert tiers |
| `decisions.py` | Phase 5: propose → simulate → execute under human authority, supervised-autonomy whitelist |
| `audit.py` | Append-only audit trail (`audit.log`) |
| `auth.py` | Remote-access perimeter: PBKDF2 password, HMAC sessions, API tokens, lockout (`auth.json`) |
| `fleet.py` | Fleet node registry (online/stale/offline, aggregates) |
| `node_probe.py` | Telemetry collector shared by host and nodes (psutil + stdlib) |
| `node_agent.py` | Standalone agent a remote machine runs to join the fleet (Python 3.7+ compatible) |
| `billing.py` | Phase 6: editions, AI credits, entitlements (**demo, no real payments**) |
| `agenda.py` | Calendar/inbox intelligence over real Google data |
| `google_sync.py` | Google OAuth + Calendar + Gmail (read-only scopes) |
| `memory.py` | Operator memory: description-based recognition, **not biometric** |
| `voice.py` | Wake phrases, faster-whisper STT, intent router (optional deps); `ears.py` (Silero VAD) decides what is a voice |
| `tts.py` | Cross-platform TTS (Windows System.Speech via PowerShell, macOS `say`, Linux `spd-say`) with mute/volume in `audio_pref.json`; `mouth.py` adds Piper and CosyVoice |
| `services.py` | `SystemMonitor` (psutil telemetry every 2 s) + `NewsService` (NewsAPI) |
| `skydata.py`, `unzstd.py` | v11.1: the one door to weather, air and model runs (§6w); reads Zarr pieces packed with Zstandard and Blosc |
| `weather.py` | The weather now and today, from `skydata.py` |
| `futures.py` | v11.1: 82 FUTURES, every run of two weather centres as one line, and the best time for a plan (§6w) |
| `facts.py` | Instant answers from live data, only when the whole sentence is understood (§6l) |
| `places.py` | The one place finder: a name → coordinates (OpenStreetMap, Photon) |
| `plain.py` | `why(error)` and `many(n, "alert")`: errors and counts in plain words |
| `pagefiles.py` | Page files carry their own time in their address, so the browser keeps them until they change |
| `connectivity.py` | Wi-Fi / Bluetooth / ping / active-uplink detection |
| `devdrive.py`, `drv_*.py`, `devicesafe.py`, `devspeak.py`, `pcscreens.py` | Real controls for screens, televisions, speakers, printers and this PC's monitors; what an order does; orders by name (§6t) |
| `adsbgate.py`, `tracks.py`, `movement.py`, `tactical.py`, `tripwires.py` | v11: kept tracks and patterns, what changed and what matters, watched plans |
| `skywindow.py` | SKY WINDOW: the sky over the operator's place, tonight, passes of the ISS (§6x) |
| `dayfilm.py` | v11.1: DAY FILM, a day, week or year of real records as a short film (§6y) |
| `intelligence.py`, `proof.py`, `odds.py`, `trackrecord.py`, `premortem.py`, `normal.py`, `finder.py` | v11: EXTRAORDINARY INTELLIGENCE, seven powers |
| `smartgear.py`, `healthlink.py`, `dumbthings.py`, `drv_ir.py`, `ircodes.py`, `powersense.py`, `labels.py`, `webpush.py` | v11: smart and everyday devices, private readings, infrared, alerts to the web app |
| `hearsout.py` | Reads a request to its end before the answer goes out; without it Windows loses some refusals |
| `peripherals.py` | What is plugged in, asked from the system directly (milliseconds) |
| `connection.py` | HOMOSAPIEN × SUPER INTELLIGENCE: the six senses, the work and the emergency stop in one place (§6k lists the sense modules) |
| `addons.py` | Optional parts the owner adds with one click: OCR, objects, voices, browser hands |
| `liveline.py` | Every section's data over one WebSocket |
| `routines.py` | APScheduler jobs: agent ticks, syncs, orchestration, decisions, briefing |
| `roadmap.py` | Live "Product Evolution" panel. Probes the running system for capabilities |
| `programs.py` | Every installed program by the name people say; `frontwin.py` brings a window to the front and says whether it is there (§6m) |
| `acts.py`, `orders.py` | Small spoken orders without a model; loosely spoken ones through a small local model (§6n) |
| `mobile.py`, `qr.py` | BUCS on the phone: the app, pairing and what a phone may do (§6n) |
| `offlineai.py` | MODEL LIBRARY: Ollama's models, other local AI programs, today's free cloud models (§6n) |
| `browser.py` | Opens URLs in a real Chrome/Edge window and parses "open …" browser intents (`/api/browser`) |

**Other directories**
- `static/`: the dashboard: `index.html`, `app.js`, `style.css`, `login.html`, `landing.html` (vanilla JS, no build step).
- `web3mod/`: optional Web3 subsystem: `service.py` (façade) plus `config`, `blockchain`, `wallet`, `token`, `governance`, `treasury`, `marketplace`, `analytics`.
- `docs/`: **the public website** (`index.html`, `screenshots/`), published by GitHub Pages (`.github/workflows/pages.yml`) at https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/. It is the only website: Netlify was removed in v9.0.

**Documentation**: `PROJECT_CONTEXT.md`, `ARCHITECTURE.md`, `FLEET.md`,
`MIGRATION.md`, `README.md`, this `CLAUDE.md`.

**Launch / ops scripts**
- `start-jarvis.cmd` → `run.ps1`: Windows server launcher.
- `start-jarvis.sh`: macOS/Linux server launcher.
- `start-node.cmd/.sh`, `join-fleet.cmd/.sh`: join another machine to the fleet.
- `restore-data.ps1/.sh`: restore gitignored private data from a migration bundle (see `MIGRATION.md`).
- `requirements.txt`: pinned core deps. Voice/wake-word deps are commented out (optional).

- `tests/`: stdlib `unittest` suite (no extra deps, no credentials). See §18.

---

### 5. Architecture Principles

Keep these. Every past decision was shaped by them.

- **Local-first & privacy-first.** Telemetry, camera frames and voice stay on
  the device. Vision presence is motion/description based, **never facial
  recognition or biometrics**.
- **Real data over fabricated data.** Never add mock or placeholder values to
  the dashboard. If something can't be measured, say so honestly. This is the
  single most important product value.
- **Loopback-first.** Bind `127.0.0.1` unless the operator explicitly exposes it.
- **Optional modules stay optional.** Web3, monetization, voice, Google, local
  LLM: the platform must boot and work without any of them.
- Preserve existing functionality. Develop incrementally.
- Avoid unnecessary dependencies (the node agent needs only `psutil`; auth crypto is stdlib).
- Reuse the existing architecture and seams (`hub.broadcast`, `snapshot()` dicts, `state[...]` in `main.py`).
- Avoid rewrites. Keep backwards compatibility where practical.

---

### 6. Application Architecture

**Data flow.** `uvicorn main:app` → FastAPI `lifespan` builds every service in
order (Hub → SystemMonitor/News → LocalBrain/LocalLLM/Brain → TTS → Weather/
Agenda/GoogleCalendar → TeamMemory → Insights/Threats → OperatorMemory →
Productivity → Orchestrator → Knowledge → Voice → Audit → Fleet → Decisions →
Billing → Roadmap) and stores them in a shared `state` dict. Services push
updates through `hub.broadcast()` to every dashboard client on `/ws`. The
dashboard also calls REST endpoints under `/api/*`. APScheduler (`routines.py`)
drives the periodic work. State is in memory plus JSON/JSONL files in the repo
root (gitignored).

**Order matters in `lifespan`:** `fleet` must exist before `decisions`.

Status legend: **IMPLEMENTED** = working code path. **PARTIAL** = works with
limits. **MOCK/SIMULATED** = demo values, not real. **OPTIONAL** = off or
needs setup. **PLANNED** = not built.

| Area | Status | Notes (verified) |
|---|---|---|
| FastAPI backend + WebSocket hub | IMPLEMENTED | Single asyncio process, port 8765 |
| Dashboard (`static/`) | IMPLEMENTED | Vanilla JS HUD, cache-busted with `?v=<VERSION>` |
| Telemetry (psutil) | IMPLEMENTED | CPU/mem/disk/net/processes every 2 s |
| AI brain chain | IMPLEMENTED | Claude CLI → local LLM → templates. **Here: Claude CLI live (`brain_mode: llm`) + Ollama `llama3.2:3b`**. Templates remain the final fallback |
| Ten agents | IMPLEMENTED | Reply quality depends on which brain is available |
| Orchestrator + team memory | IMPLEMENTED | Phase 2 |
| Knowledge hub, insights, briefing | IMPLEMENTED | AI answers depend on the brain |
| Threat intelligence | IMPLEMENTED | Built from live telemetry/news/agenda signals |
| Vision presence (camera) | PARTIAL | Browser-side frame analysis. AI image description goes through the Claude CLI (`brain.see`, no tools, the picture is part of the message). Not yet re-verified with a camera on this machine |
| Screen and document reading, objects in the camera picture (`eyes.py`) | IMPLEMENTED, engines are add-ons | Checked with real pictures, a scanned PDF and a photo on Windows, macOS and Linux (`tools/real_checks.py eyes`) |
| Real Windows controls (`reflex.py`) · own browser (`webhands.py`) | IMPLEMENTED (Windows · all systems) | Checked with real programs, the real keyboard and a real browser (`tools/real_checks.py control` / `browser`) |
| Every installed program by its name, in front (`programs.py`, `frontwin.py`) | IMPLEMENTED (Windows · macOS) | Checked with a simulated person typing in another window (`tools/real_checks.py programs`). On Linux BUCS doesn't start programs and says so |
| Home Assistant, live (`homelink.py`) | IMPLEMENTED, needs the owner's address and token | Checked against a real Home Assistant (`tools/real_checks.py home`) |
| Voice STT / wake words + double-clap summon | IMPLEMENTED, enabled here | `JARVIS_VOICE=1`, `JARVIS_WHISPER_MODEL=base` (multilingual, better for Indian English than `.en`). Deps installed (faster-whisper 1.1.0, sounddevice 0.5.1, numpy 2.2.0, onnxruntime 1.20.1). Verified: mic capture, model load, STT, wake-word routing, listener online in the live app. **Live spoken-command test still pending** |
| TTS | IMPLEMENTED | Windows System.Speech via PowerShell. Audio defaults to muted. Piper is an add-on, CosyVoice a server the owner runs (`mouth.py`) |
| Google Calendar + Gmail | OPTIONAL, not connected here | Read-only OAuth. See §9 |
| News | IMPLEMENTED | Keyless open feeds (`open_news.py`: BBC World, The Hindu, Al Jazeera, The Hacker News RSS + Hacker News API) every 10 min. `NEWSAPI_KEY` optional (falls back to open feeds on failure) |
| Network truth (`netspeed.py`) | IMPLEMENTED | TCP-RTT latency + rolling packet loss every 15 s. Real speed test vs speed.cloudflare.com (adaptive 5–25 MB, `JARVIS_SPEEDTEST_MIN`, default 60) |
| Weather | IMPLEMENTED | NOAA GFS and GEFS, ECMWF, airport reports, NASA GEOS-CF: no key, free for business use |
| Fleet (multi-node) | IMPLEMENTED | Nodes push to `/api/fleet/report` with a token or pairing code. Host registers itself |
| Auth perimeter | IMPLEMENTED | Loopback trusted. Remote denied until a password is set. Sessions + API tokens + lockout |
| Audit trail / RBAC / export | IMPLEMENTED | Commander/observer roles enforced server-side (optional `JARVIS_PIN`) |
| Decision support | IMPLEMENTED | Propose → simulate → execute. Never destructive. Autonomy opt-in whitelist |
| On-prem AI cluster | IMPLEMENTED (needs fleet nodes running Ollama) | `/api/cluster` lists Ollama endpoints on fleet nodes. `/api/cluster/route` points the brain's inference at one |
| AIOps status | IMPLEMENTED | `/api/aiops` → `insights.aiops_status()` |
| Billing / editions / credits | **MOCK/SIMULATED** | Demo ledger in `billing.json`. **No real payment processing, and credits/entitlements are display-only (nothing enforces them)**. Target design in `SAAS_PLAN.md` §3 |
| Web3 subsystem | OPTIONAL (off by default) | `enabled: False`. When enabled: **real** JSON-RPC chain status, on-chain balances, persisted governance/marketplace/treasury |
| Web3 token figures | MOCK/SIMULATED until configured | Demo values until `token.contract` is set, then live ERC-20 reads |
| Token market data, on-chain staking | PLANNED | Market data needs a listing; staking needs contracts. Code refuses to invent prices |
| Public website (`docs/`) | IMPLEMENTED | GitHub Pages https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/ (deployed by `pages.yml` on every push). Netlify removed in v9.0. |
| PostgreSQL / Redis / Next.js / LangGraph | PLANNED | Target stack in `ARCHITECTURE.md`. Not present |

A UI element does not prove a feature works. Check the code path (and
ideally the running endpoint) before calling something implemented.

---

### 6b. Real-Time Engine rules (foundational, 2026-10-05)

`realtime.py` is THE command pipeline (see `ARCHITECTURE.md`, "Real-Time Interaction").
- **New user-facing capability = an intent or a route, not a new endpoint.**
  Deterministic answers/actions go in `intents.HANDLERS` (order matters: specific
  before broad, "open X" app/site before dashboard sections). Free-form requests
  reach agents via `intents.ROUTES`. Subsystems that need to speak or act call
  `state["engine"].submit(text, source="agent")` (background, never interrupts speech).
- **Never block the loop, always be cancellable.** Long work = `slow=True` + `run(progress)`
  (instant spoken ack, progress events). Don't swallow `asyncio.CancelledError`.
- **Windows actions only via `win_actions.py`'s allow-list**: the names it knows plus the programs the computer itself lists
  (`programs.py`, §6m), started by the identifier the computer gave, never by a path or a command line. The LLM never executes
  actions; only intents do, and the engine audits every one. Destructive or
  consequential actions need a confirmation step (none are allow-listed today).
- **Stream, then speak by sentence** (`SentenceChunker`: first sentence ≥4 chars goes
  out immediately). New operator commands supersede old speech; background ones don't.
- **Measure.** Every command records `ack/route/first_token/first_speech/total` ms.
  `first_speech_ms` is the real playback start reported by the TTS worker. Check
  `/api/engine` p50s after latency-affecting changes.
- **Conversation Mode** (default ON, persisted in `audio_pref.json`, header switch,
  `/api/conversation`, or say "conversation mode off/on"): one agent (JARVIS, no
  delegation), spoken-style replies, and `tts.say()` drops the default `channel="ambient"`
  (every legacy/background caller), so only `channel="conversation"` speech plays.
  Measured: ambient speech had the mic muted ~62% of the time. **New code that
  answers the operator must pass `channel="conversation"`.**
- **Voice in Conversation Mode:** "Jarvis" anywhere starts a turn; free flow for 20 s
  after each reply; unaddressed speech is ignored (shared office: other people's chatter
  arrives at peaks ~250–650). Whisper segments failing `_confident()` (no-speech > 0.6,
  avg_logprob < −1, compression > 2.4) are dropped. Capture never waits on STT
  (`_stt_worker` queue, stale phrases dropped). Barge-in by speech requires 0.3 s above
  `max(900, 3.5 × learned echo)`. `/api/voice/diagnostics` lists every utterance with
  peak, gain, decode time and outcome. **Read it before tuning voice.**
- Field data 2026-10-05: operator speech peaks were 320–2,500 / 32,767 (auto-gain at
  its 20× cap). A low Windows mic input level is the first suspect for mishearing.
- Legacy paths stay as fallbacks: `Avenger.handle()`, `/api/ask`'s blocking contract,
  voice without an engine. Don't remove them.

### 6c. JARVIS Engineering mode (devagent.py, 2026-10-23)

The operator can ask BUCS to diagnose and fix itself from the dashboard ("Jarvis, the
X isn't working, fix it", or the ENGINEERING panel's input). Contract, never weaken it:
- **Diagnose = read-only**: Claude CLI in the repo with `--tools Read,Grep,Glob` +
  live-state snapshot. Must end with SUMMARY / CAUSE / PROPOSED FIX / RISK / NEEDS.
- **Apply only after explicit approval** (APPLY button / "apply the fix"):
  `--tools Read,Grep,Glob,Edit,Write --permission-mode acceptEdits`. **Never add Bash
  or any shell tool**: verified the CLI cannot execute commands with this set.
- Protected files (`devagent.PROTECTED`) are backed up before apply and restored if
  touched. Tests run after every apply.
- **Undo** reverts only files the job changed that were clean before. Operator's
  uncommitted work is never touched. **Ship** refuses while tests fail. Nothing is
  committed/pushed without the operator's click/phrase. Commander role + audited.
- Diagnosis takes ~1–3 min (it reads code). Measured 2026-10-23: correct file:line
  diagnosis of the digest bug, working tree unchanged.

### 6d. Commander Memory (commander_memory.py, 2026-10-23)

- The operator's long-form profile lives in `commander_memory.md`: **private, gitignored,
  in devagent.PROTECTED. Never print, commit, or paste its contents into chat or logs.**
- Agents get it via `Avenger._commander_context()` (core identity + top relevant sections,
  ~2.6 KB budget). Rule sections are weighted ×2. Respect them, e.g. SmartDesk
  production data must never be reset or recreated without explicit authorisation + backup.
- Treat employment/project facts in it as historical unless confirmed (the profile says so).

### 6e. LLM switch + licensing (llm_providers.py, licensing.py, 2026-10-26)

- **LLM switch:** `ProviderRegistry` (`providers.json`, gitignored + PROTECTED). Built-ins `auto`
  (original chain), `claude`, `ollama`; custom = any OpenAI-compatible `/v1` endpoint. Remote
  endpoints must be https. API keys are stored locally, **never returned unmasked**, never
  logged/audited. Custom clients use `LocalLLM(isolated=True)` so they never inherit
  `LOCAL_LLM_KEY`/model prefs. Any provider failure falls back to the chain (never silent).
- **One paid plan, pay-to-use (2026-10-28):** BUCS Pro, two terms only: ₹149 / 1 month, ₹1,499 / 12 months
  (billing.EDITIONS[0]["plans"] must equal docs/payments.json "prices" — tested). The
  owner's machine is `BUCS_OWNER=1`. Customer installs are **locked** until a key is activated:
  the `licence_gate` middleware returns 402 for the API and redirects pages to `/activate`, the
  websocket is refused, and the runtime (agents, schedules, voice, TTS) does not start until
  `start_runtime()` runs on activation. No restart is needed.
- **Keys:** Ed25519-signed `BUCS-<payload>.<sig>`, verified offline against `licensing.PUBLIC_KEY`.
  The private `license_signing.key` and the `licences_issued.json` log are **owner-only,
  gitignored, PROTECTED. Never print, copy or commit them.** Losing the key file means no new
  keys can be issued, and changing PUBLIC_KEY invalidates every key ever issued. A key carries
  customer, expiry and an optional install-ID binding (`licensing.install_id()`).
  **v11.2: the ID comes from the computer's own number** (Windows MachineGuid, macOS IOPlatformUUID, Linux machine-id) and is
  kept in `.update/install.json`; never from the host name or a network card again (both change, and the key was refused at the
  second start). `old_ids()` lets keys of v11.1.0 and older go on working; `/activate` can update a locked install.
- **Payments:** UPI (0% fee). `docs/payments.json` holds `upi_id`, `payee_name`,
  `contact_email` and `prices`; the site draws the UPI QR and mails UTR + install ID. The owner
  issues the key in LICENSE → ISSUE KEY. An empty `upi_id` shows "opening soon". Never invent
  a UPI ID or email. Keep `site/` mirrored.
- Gates also apply on paid installs when a licence expires mid-run (`providers._apply()` hourly).
- **Free cloud models have few questions a day (v11.0.1, `openrouter.py`).** `brain.OWN_WORK` is True for everything the lifespan starts (loops, schedules) and False for requests, orders (`realtime._run`) and the operator's own routines (`forge._fire`). `Brain.picked()` leaves a `limited` provider out of own work. New work that BUCS does by itself needs nothing; a new entrance that passes on somebody's order from a loop sets it to False.
- A refusal of a service keeps its reason: `LocalLLM._why` turns it into plain words in `last_error`, `rests_until` stops further questions, `Brain.stand_in()` names who answers meanwhile. Never show a bare "failed", and never quote a key.
- A free model is never replaced by a paid one. What a model can (thinking on or off) is read from OpenRouter's public list, never guessed.
- `tests/test_openrouter.py` imitates the service on 127.0.0.1 with the answers the real one gave. A test never spends the operator's questions.

### 6g. Security invariants (2026-10-30, keep them true)

- `origin_guard` middleware: loopback requests need a local Host; cross-origin / cross-site
  browser requests to /api (and every unsafe method) are refused; the WebSocket checks Origin.
  Never add CORS headers or exempt endpoints from it.
- The Claude CLI never gets `--dangerously-skip-permissions`. Vision needs no tool at all: the picture travels inside
  the message (`brain.see`), so no prompt can make the CLI open a file.
- Engineering mode: commander-only inside DevAgent itself; changes to tests/.git/.github/tools
  are reverted before anything runs; git runs with hooks disabled.
- Untrusted input (fleet reports, provider URLs, URLs to open) is rebuilt/validated server-side
  AND escaped in the dashboard. User data is written with `atomicio.atomic_write_text`.
- Anything that can take >50 ms (process scans, subprocess, git) runs off the event loop and,
  if polled by the UI, behind a shared cache.

### 6h. Self-healing, feature modules, voice modes, live grounding

- `selfheal.py`: checks must be REAL measurements; repairs must be safe/reversible; code changes
  only via engineering mode with commander approval; self-restart only under the launcher,
  max once per 30 min. Background tasks live in `state["runtime_tasks"]` with factories in
  `state["runtime_factories"]` so they can be revived.
- **Being busy is no failure (v10.2).** Until then 90 s above 90% of one core restarted BUCS, and writing down speech takes several cores. Only
  `RESTART_FOR` (no answer in time, memory that keeps growing) may restart, always through `state["exit_soon"]`; the page says why and reloads by itself.
  A load of more than 75 s gets one log line with the part of BUCS at work (`_busiest`): read that before you change a limit.
- Project Trillion / agent commerce was REMOVED in v7.9.0 at the owner's request (git history
  keeps it). Do not reintroduce payment/commerce features without an explicit owner request.
  The old ledger files `commerce_*.db` stay on disk untouched (PROTECTED data, gitignored).
- Feature modules (`disaster.py`, `devices.py`, `secagent.py`, `computeruse.py`, `phone.py`,
  `evolution.py`, `agentos.py`, `globalmap.py`) plug in via `build_router(ctx)` and
  optional `async start(ctx)`; ctx = state, audit, commander(), host_only(request). A module that
  fails to import must never take the dashboard down. Each renders into `#<name>-mount`.
- Real-time answers (`livefacts.py`): every LLM prompt gets the real clock/location/weather;
  time-sensitive questions get live Google News RSS / Wikipedia / CoinGecko under a 3.5 s budget,
  and the model must answer current facts only from those sources or say it can't verify.

### 6i. v8.0 modules — rules that must hold
- **Computer Use** (`computeruse*.py`): commander + host only; the sensitive-action gate pauses for
  approval (payments, credentials, delete, send/submit, install, settings, irreversible choices); it
  never types secrets (cards/Aadhaar/keys/passwords → human takeover); private-file windows (.env,
  keys, password managers) are never captured or sent; STOP always works; frames auto-delete.
- **Phone agent** (`phone*.py`): `/phone/twilio/*` is public ONLY because every request's Twilio
  signature is verified; outbound calls need commander + host + two-step confirm + recorded consent +
  DNC + calling hours; the AI discloses itself; never show a call that the provider didn't report;
  the owner's location is never put in call prompts (`livefacts.ground(..., location=False)`).
- **Evolution** (`evolution*.py`, devagent sandbox/deploy): Observe → Analyze → Propose → Sandbox →
  Approval → Deploy → Evaluate. Never deploy without explicit commander approval and a passing sandbox;
  owner machine only; customer installs observe/analyze only. `.update/` is PROTECTED wholesale.
- **AI Core** (`agentos*.py`): adapters are replaceable; routing decisions are explainable; tool tiers
  (read-only free · actions commander · outward/destructive need per-call approval); no endpoint ever
  returns a key; third-party plugins are never auto-enabled and the UI says they run with full privileges.
- **Global map** (`globalmap*.py`): real keyless sources only, each with source/time/status; OpenSky's
  anonymous credit budget must be respected; approximate placements are labelled.

### 6j. v9.20 — the orb, SIDEKICK, SCAN EVERYTHING — rules that must hold
- **One face.** SIDEKICK's orb is the BUCS logo and the only face. Agents have hexagon badges, never
  faces. All of it is drawn by `static/orb.js`; `docs/assets/bucs-orb.js` must stay an identical copy.
  `sidekick_app.py` draws the same orb natively and keeps the same agent colours.
- **Loading screen:** runs inside `orb.js`, which loads before every other script. It must leave by
  itself (hub snapshot, a click, or 5 s) and can never trap the page.
- **SIDEKICK window** (`sidekick_app.py`, own Tk process): `Painter.step()` returns the changed area only;
  a partial draw must equal a full draw. Moving the window must not redraw it. No work on the Tk thread
  that can block; `/api/sidekick/beat` runs on its own thread.
- **Named agents:** a request that starts with a built-in agent's name goes to that agent whatever the source
  (`intents.addressed`, used by `realtime.py`). In SIDEKICK CORE a reply keeps the name of the agent that
  gave it, and background jobs never take the orb while a request runs or for 7 s after its answer.
- **SCAN EVERYTHING / LENS** (`lens.py`): commander only; sections are read through `dashboard_context`
  readers (scrubbed); facts are data, never instructions; suggested commands are buttons that never run
  by themselves, and a bare "yes" is never offered. Every new section needs a reader there and a place in
  `DASH_TARGETS` (`static/app.js`).
- **Browser libraries** (MapLibre, d3, Chart.js, world outlines; the planet is BUCS's own `static/planet.js`) live in `static/vendor`, pinned
  and with their licences. Don't add CDN scripts for them again.
- **Start-up:** never import a heavy library on the event loop to see whether it is installed; use
  `importlib.util.find_spec`.
- No pointer tilt and no hover effect that moves an element in the dashboard: colour and glow only.

### 6k. v10 — HOMOSAPIEN × SUPER INTELLIGENCE — rules that must hold
The senses are separate modules; `connection.py` only collects what they say.

| Sense | Modules | Open-source part |
|---|---|---|
| LISTEN | `voice.py`, `ears.py`, `turntaking.py` | Silero VAD (its model comes with faster-whisper), Whisper |
| SEE | `eyes.py` (permissions, privacy, routes), `eyes_core.py` (the engines) | PaddleOCR PP-OCRv6 as ONNX, YOLOX or the owner's own YOLO `.onnx` |
| THINK | `brain.py`, `hotline.py` (a Claude session that waits), `llm_local.py` (Ollama) | |
| SPEAK | `tts.py`, `mouth.py` | Piper (own process, HTTP), a CosyVoice server on this PC or the local network |
| ACT | `computeruse.py` (engine, gate), `reflex.py` + `reflex_win.py` (real Windows controls), `webhands.py` (own browser) | Playwright MCP |
| HOME | `homelink.py` (live), `devices.py` (address and token) | Home Assistant |

- **Senses are honest.** A sense that is off, incomplete or slow says so, with the measured median time. Agents get the
  same lines (`awareness._senses`), so none claims to see or hear what is off. `/api/connection/test` measures; it never pretends.
- **Licences.** BUCS is sold: AGPL (Ultralytics) and GPL (Piper) code must never be in the product, `requirements.txt` or
  `static/vendor`; `tests/test_v10_parts.py` enforces it. GPL programs may only be owner-installed add-ons that run as
  their own process.
- **Add-ons** (`addons.py`): fixed versions, SHA-256 for every file, commander on the host only, into `.update/addons/<id>/`,
  never into `.venv`. New optional engines belong there, not in `requirements.txt`. BUCS must work without any of them.
- **EMERGENCY STOP** is `talk.stop_everything(state)`: speech, answers, screen and browser tasks, swarm missions, AI CORE runs,
  pending questions. Anything new that runs by itself must be stopped there.
- **One gate.** Real controls (`reflex.py`) and web pages (`webhands.py`) pass the same planner, gate, PAUSE and STOP as COMPUTER
  USE. Password, card and one-time-code fields are never filled or read, in the Python code *and* in the helper process.
  BUCS never presses its own buttons and never opens its own pages. A program or page that can't be used this way falls back
  to pictures; it is never guessed.
- **Eyes:** SCREEN and CAMERA are off until the commander turns them on at this PC. Pictures are never stored, a private window
  stops reading, card numbers and keys are blacked out before anything else sees the text, and other viewers are told only
  *that* something is private, never what.
- **Home:** what happened is what Home Assistant reports back. Unlock, open, siren, script and automation ask every time;
  "everything off" never means plugs.
- **Plain yes and no.** A pending question marked `"plain": True` is answered by BUCS itself, so it works without an AI
  (`talk.settle`).
- **HOTLINE:** one question per session, no tools beyond the turn's own, questions through the input pipe and never on the
  command line, pictures inside the message. `BUCS_HOTLINE=0` switches it off.
- **LIVE LINE** (`liveline.py`, `/ws/line`, `static/liveline.js`): sits under `fetch()`, GET `/api/*` only, and every question passes the
  complete app (login, origin, licence, role). New sections use `bucsLine.watch(path, seconds, fn, [events])` instead of `setInterval`.
- **Speed helpers:** `nethttp.listening(url)` before asking a local program (Windows needs two seconds to refuse), and
  `nethttp.quick_json(data)` for big answers. `peripherals.py` asks Windows directly; don't start PowerShell for device lists.
- **Page code must also run against an older server** (the owner's running BUCS serves `static/` from the working copy): a new
  route that answers 404 leaves the old view standing.
- **Jumping to a section:** `goSee(element)` in `app.js`; naming one: `intents.section_named`.
- **The planet** (`static/planet.js`) is BUCS's own WebGL2 drawing with NASA, EUMETSAT and NOAA pictures loaded from their servers and
  labelled with source and time. No 3D globe library.

### 6l. v10.1 — known, unknown, and a page that rests — rules that must hold
- **An order always has an answer (v10.1.1).** Every POST/PUT/DELETE to `/api/` passes the wrapper at the top of `static/app.js`: no reply becomes `{ok: false, error, lost: true}`,
  so handlers look at `r.ok`, never at an exception. New code sends orders with `bucsOrder(url, body)` and reports them with `logOrder()`; it never writes a success it has not read
  from the answer, least of all "stopped", "cancelled", "removed" or "cleared". A reason the pressed button's section doesn't show appears by itself (`orderNote`); orders the page sends
  on its own belong on its `OWN` list.

- **Instant answers** (`intents.py`, `facts.py`): a rule answers only when it understands the *whole* sentence. One unknown word and the
  question goes to the agent. A how-to question never acts, an approval counts only when nothing else is said. Every new phrase
  goes into `tests/fixtures/sentences.txt` with what it may and may not do.
- **Unknown is a value.** A silent source is never 0, "clear", "none" or "normal". Readers raise `dashboard_context.Unavailable("…")`;
  `disaster.known(state)` and `disaster.gap(state)` say which hazard feeds answer; the page shows "—" or says what is missing.
- **One place, one finder, one word for how sure it is.** Where the dashboard is: `travel.dashboard_location(state)`. A name → coordinates:
  `places.py` (`Unreachable` is "no answer", not "no such place"; Nominatim allows one request a second and refuses anonymous clients).
  What a distance is worth: `travel.basis(source)` = `exact` · `centre` · `estimate`. `WeatherService.chosen` is False for the
  built-in example city: that is never "where you are".
- **In the page** `userLat`/`userLon` is the place shown; only `userFix` says that it is this device's own GPS. Send it to the server as
  the browser's position only then. `placeFrom(source)` names a source in words.
- **Words:** `plain.why(error)`, `plain.many(3, "alert")`, in the page `many(3, "alert")`. No Python error texts, no "(s)": BUCS reads its texts aloud.
- **Nothing opens behind what fills the screen (v10.2).** The FOCUS view covers the page at z-index 8000, a map or a section in full screen at
  9000, the camera at 9050; Ctrl+K lies above them at 9100. A window that floats over the page has a higher number than 8000 or a `.ss-lock`
  rule in `sectionshell.css` (a test reads every `position: fixed` in `static/`). Go to a place with `goSee(el)`, never with `scrollIntoView`:
  the view goes along or makes room, and a full screen ends (`BucsFull.makeRoom`). What closes with Esc calls `preventDefault()`; what lies
  lower listens on `window` and asks `defaultPrevented`: one Esc closes one layer.
- **The browser's own full screen** shows one element, and nothing outside of it reacts any more. A popover is drawn over it and stays dead;
  only a modal `<dialog>` works (`nexus.js`). Chrome without a window refuses full screen ("not granted"): test it in a visible one, on CI.
- **A section's name** stands in its headline, or in `data-section` on it ("TALK. IT CLICKS." is HYPERDRIVE), the same as in `PLACES` (`nexus.js`).
- **The page rests.** `sectionshell.js` gives every block off the screen `.is-away`, which stops its animations. Drawings use
  `frameLoop(canvas, draw)` or `onBeat(fn)` (one shared beat, 30 a second), never an endless `requestAnimationFrame` of their own.
  60 frames only while something is touched or really moves. The reason: every page frame makes the browser restyle *all* running
  CSS animations, also those off the screen, and setting `ctx.font` on a visible canvas does the same.
- **Full screen:** a parent with `transform`, `filter` or `backdrop-filter` traps `position: fixed`; `agentlink.js` gives the parents `.fs-host`.
- **Page files** (`pagefiles.py`): each `/static/…?v=` address gets the file's own time when the page is sent, and such an address is kept
  for good. A changed file needs no new number; `?v=` equals `VERSION` at a release.

### 6m. v10.2 — every program by its name, in front — rules that must hold
- **`programs.py` is the allow-list.** The Start menu (Windows, read by the control helper) or the Applications folders (macOS). The names are
  private: `/api/programs` answers a COMMANDER on this computer only, logs carry counts, and tests use `tests/fixtures/startmenu.txt`
  (GitHub's public Windows image), never a real computer's list.
- **One decision about "open X".** `programs.first()` says whether a website or the program is meant, `programs.switching()` reads "switch to …";
  spoken commands, HYPERDRIVE and the instant answers all use them. BUCS's own sections come first unless "app" is said. The page sends
  "open the <Name> app", so every name has to lead back to its own program (tested for each).
- **What BUCS opens goes through `frontwin.py`.** While a person works in another window, Windows refuses `SetForegroundWindow` (0 of 25 tries
  on GitHub's Windows machine). `bring()` is True only when the window really is in front, and "is open" or "is in front" is said only then; otherwise "Opening …".
  Somebody in the middle of a word is not interrupted: 350 ms of rest, at most 1.5 s, unless the next step works in that window. A window that comes
  later than 10 s after the order is still brought up (`later()`, one minute long), but only at a rest of one second, and only if it carries the name.
- **The gate asks where a step lands, at that moment.** A key, a typed text or a click does what the control there makes of it:
  `computeruse_core.at_cursor` with the live answer of `computeruse._cursor` (`cursor`/`under` in `reflex_win.py` and `frontmac.py`, `CURSOR` in
  `webhands.py`). Never judge by the list or picture the plan was made with. `picks` = what a letter would choose in a menu or a question, `default` = the
  button Return presses in a Mac's alert. A text with Tabs and a repeated key are judged part by part (`by_strokes`). A place nobody can read counts as a
  field; only in the picture-based way, made for programs that describe nothing, the AI's words decide there as before. Programs that can do anything
  (`SYSTEM_TOOL`: terminals, registry, services) need approval to open, and so does Enter in a terminal. HYPERDRIVE's instant chains ask the same question
  (`_risk`): what sends (`WAITS`) starts the 4 s countdown, everything else that needs a yes stops the chain. Only a key the operator orders alone acts at
  once, and it never deletes or pays. A new way to press keys, type or click needs this question too.
- **A question of the system belongs to the operator.** Permission, password and "unknown publisher" windows (`ASKERS`) need a yes for every key, text and
  click, whatever they say and in every language, also for a key the operator orders alone (`from_system`). BUCS can never give itself a permission.
- **A step goes where it was meant to go, or nowhere.** The place is compared again right before typing (`at=`), `aim()` checks that the field has the
  cursor, and after a YES the window comes back first (`_back`, `same_place`): the operator may have answered on the dashboard.
- **On a Mac a silent program is "unknown", never harmless.** Browsers describe a page only after somebody has asked for their role (`_focus` wakes them, for
  clicks too), a program that is still starting costs a second per question (`PATIENCE` = 2 s for all of them), and an open menu has the keyboard
  whatever else says so (`_menu`). `tools/real_checks.py programs` asks real alerts, a real macOS question and the Finder.
- **The words on buttons live in `gatewords.py` only.** Whoever reads controls asks `asks(name)` whether the question around it has to come along
  ("Yes", "OK", "Open"). A language added to `dictation.LANGUAGES` needs its row in `TheGate.BUTTONS` (a test compares them).
- **BUCS ends when it is told to.** Whatever has to be saved is saved in the lifespan's `finally`; 1.5 s later the process is gone, whatever a thread
  still waits for (`_end_anyway`, at the latest after 9 s). `.update/closing.log` then names what it did not wait for. Long programs BUCS starts for
  itself go through `evolution_sandbox.background` (low priority, ended together with BUCS), and the daily self-test runs only when nobody has touched
  the computer for ten minutes (`Evolution.quiet`).
- **The page.** `static/programs.js` offers the programs in the fields listed in `FIELDS` and gives COMMAND NEXUS its rows; it only ever sends a sentence to
  `/api/command`. The final `cmd` message carries `acted` = the action's real outcome. `PLACES` in `nexus.js` holds the names of the spoken
  commands for every `DASH_TARGETS` key; a new section needs its names in both (a test compares them).
- **A check must notice its own faults.** `tools/real_window.ps1` once lost a field to a parameter of the same name, which looked like a fault of BUCS:
  `real_checks.py` now stops when its test window is incomplete. PowerShell doesn't tell `$notes` from `$Notes`.

### 6n. v10.3 — small orders, the phone, the models — rules that must hold
- **`acts.py` takes only a sentence that is an order as a whole.** "Close the deal with Priya" and "press release about the launch" are questions
  (`tests/test_v103.py`). It runs before the page orders and never calls a model. `acts.note()` is what "it" means: every new way to open something
  must pass through the engine's `_fast`, or "close it" closes the wrong thing. It never presses an approval; a weighty button, and a window BUCS did not
  open, need a yes that is at most 25 s old. Windows are closed the polite way (WM_CLOSE), never killed.
- **`orders.py`: the model chooses from two fixed lists; `sentence()` turns the choice into BUCS's own words** and those go the ordinary way with all their
  checks. Never let it write a command. A model enters `MEASURED` only with numbers from `.github/workflows/models.yml`; nothing is loaded into memory just
  to understand an order. Tiny "function" models (FunctionGemma, Gemma 270M, Granite 350M) took 7 to 10 of 10 ordinary questions for orders: don't use them.
- **No agent speaks unasked.** No timer may make an agent say its status; an alert is said when it is new, not while it lasts.
- **A phone** (`mobile.py`, `auth.phone`, `main._hands`): signed in = see, ask, stop. Orders to this computer and approvals need FULL CONTROL, given at the PC
  for that one phone, and https. `ctx["hands"]` is only for: `/api/command`'s host flag, COMPUTER USE task/control/approve/reply, `/api/sidekick/decide`,
  `/api/connection`. Everything else host-only stays `ctx["host_only"]`: passwords, keys, settings, pictures of the screen, the phones themselves. BUCS never
  opens the network or changes Tailscale; it shows the command. Only the hash of a phone's pass is stored. `static/sw.js` must never keep an `/api` answer.
- **MISSION SWARM**: `swarm.SPECIALISTS` holds all ten agents. The owner wants the small, symmetrical circle graph with the log beside it (28 Dec 2026), not a
  large showpiece: extend it, don't replace it. New sections use even grids; a test keeps the graph a mirror image.
- **SIDEKICK's popup**: moods and sounds live in `sidekick_mood.py` (no window, testable). A menu tile either says a sentence through `/api/sidekick/say` or only
  plays; never give it another way into the PC. No sound while somebody speaks, while muted or switched off. FOLLOW ME rests while an agent acts, asks or the
  menu is open. A question of BUCS always hides the menu. Its likes are in `.update/sidekick_ui.json`. Website faces: `tools/mood_pictures.py`.
- **MODEL LIBRARY** (`offlineai.CATALOG`): every entry with its maker and its true licence (Qwen2.5 3B is research-only). Free cloud models are read live
  (`cloud_free`), never shipped as a list, and the page says that questions leave the PC.
- **Typing on Windows waits for `frontwin.taken`** after every bundle of 16 letters: what still waits when another window comes is lost. `calm` says nothing
  about waiting keys. New ways of sending letters must use it.
- The tagline is **HOMOSAPIEN × SUPER INTELLIGENCE**; the old name still works as a spoken order only.

### 6o. v10.4 — AUTOPILOT, hands in sections, links, lookouts — rules that must hold
- **`autopilot.skips()` is the only place that may leave out an approval**, and every engine asks it after its own gate. It never covers REFUSE (secrets), a window
  of the system (`GateResult.system`), another device, or AI CORE's own agents and schedules (`MINE`). Payments and home need PAY & UNLOCK, also when only the words
  say so (`PAYS`). Every skipped question is audited. Only a click switches it on: `/api/sidekick/auto` while the popup is open, or `/api/autopilot` while no task
  runs. Speech and tools may only switch it off. A new kind of approval must pass through it and get a test in `tests/test_v104.py`.
- **FOLLOW ME stands still while the pointer is on the window** (`App.hold`, `clear`, `near_hand`). Never move the popup under a hand; `tools/real_sidekick.py`
  reaches for every option while it follows.
- **`dashhands.py`**: the page does it and reports it; nothing is said that the page did not answer. One page claims one order. `data-own` marks what only the
  operator may press; new approval buttons need it. The page's `own()` also knows every "are you sure" (alertdialog, `data-sure`, `data-armed`, `.sure`, its words) and switches that
  give private files to a question: a new question button uses one of these marks, and `tests/test_v11_page.py` reads the words of all of them. `WEIGHTY` is in both files and must stay the same. `parse()` must leave ordinary questions alone (test list).
- **`section_guess` only where nothing but a section can be meant.** "Show me my notes" is a question for the agents.
- **A new section** also needs a line in `MORE` (static/sectiontools.js) and a reader in `dashboard_context`.
- **`links.py` is a table.** A new service = one `S(...)` with `check`/`read`/`send` written from its documentation, plus a stand-in test. No redirects, fixed hosts
  for cloud services, keys only in `.update/links.json`, never in a route's answer or an error. Nothing is sent without a click, a yes, or ALERTS on. Telegram's
  chat has no rights on this PC (`host=False`). Tools of MCP servers are never "read": at best "action", otherwise "destructive". Say which services were
  tried with a real account and which were not.
- **WATCHTOWER**: understanding a sentence changes nothing, only running it does (tests call `intents.match` without a state). Agents may watch public addresses only.
- **SKILL DECK**: text only. A skill gives no rights and never replaces the rules above it; a pasted one is shown before it is kept.
- Reddit and Wikimedia refuse keyless programs: don't list them as sources again without testing.

### 6p. v10.5 — the Android app and the second shelf of links — rules that must hold
- **`android/` is plain Java without any Java library** (no Gradle, no androidx; the only native code is the engine of §6q): `android/build.sh` uses the SDK's own tools on GitHub (`.github/workflows/android.yml`). There is no Java on the
  owner's PC. The owner signs with `python tools/android_sign.py` and `android_signing.key` (git-ignored, in every list of private files; losing it means no more updates of installed apps).
  The signed file is `docs/releases/bucs-android.apk`; its version comes from `VERSION`.
- **The PC says what a section consists of** (`mobilesections.py`: figures, bars, rows, map, text, agents); `Blocks.java` draws it. A new dashboard section needs a line in `GROUPS`
  (`tests/test_v105.py` fails without it) and no new app. Every figure comes from a `dashboard_context` reader; a silent source says so.
- `_same()` asks other routes with the visitor's own cookies and address: never with the PC's rights.
- **The phone acts by itself only for the person holding it.** `Orders.java` reads only what was typed or said there. Texts from outside (share, links) only fill the input box; nothing runs.
  Calls and messages are prepared, never made. No permission for calls, SMS, exact location or the list of apps.
- With a PC connected, only sentences that clearly mean the phone are done by the phone; the buttons and boxes of THIS PHONE always mean the phone (`here`). What a sentence means is decided in
  `Words.java` alone, which has no Android in it: every new phrase gets a line in `android/test/WordsTest.java`. In doubt: null.
- The microphone and TODAY start only through the not exported `.Press` door (widget, tile, shortcuts). YES from a notification needs an unlocked phone. STAY CONNECTED works over https only.
- Approval ids name one question (`cu:<time>`); `sk_decide` refuses every other id.
- http only for addresses inside the own network, and it is named as unencrypted; the full section opens only the PC's own pages.
- `tools/real_android.py` runs on GitHub only. Its pictures come from a server set to Pune.
- **`links_more.py`**: `rest(...)` for the usual "one key, one list" service. Services of the `SLOW` groups are asked once an hour. A service without a key never says it refused one. `every=` where a free plan counts questions. A sign-in page, an empty answer or an open list is
  never proof of a key: `check` must name whose key it is. Services that say no inside a 200 need `code=True`.

### 6q. v10.6 — the AI on the phone — rules that must hold
- **Optional, and it only talks.** No model comes with the app. What a model writes is shown and spoken, never read as an order: only the person's own words reach `Orders`, the PC or the AI.
  `Chat.cant()` refuses orders and questions about today, `Chat.claims()` corrects a model that says it did something. Every answer carries "can be wrong".
- **Sentence rules live in `Chat.java` alone** (`mine`, `cant`, `forPc`, `writes`, `claims`), each with lines in `android/test/ChatTest.java`, both for what must match and for what must not.
- **The engine is pinned** (`android/native.sh`: llama.cpp by tag and commit), **the models too** (`Models.java`: address, exact size, SHA-256, licence). Only ungated models whose licence lets a sold
  product use them. A new model needs its row in `Models.java`, a run of the `talk` job (a real conversation with the real file) and its line in `notices.txt`.
- **The model lives in its own process** (`Mind.java`, `:mind`): a crash or an end by Android costs an answer, not the app. That process knows no settings, passes or PC. After a crash the model runs with the
  oldest code path until the person presses TRY FULL SPEED or the app is updated. It is ended a minute after the app is left, because it holds up to 3 GB.
- The conversation is kept in memory only. Qwen's memory can't be rewound: `Chat` only appends, or clears and reads again; earlier talk fills at most half of the room.
- A download never uses mobile data unless the person allowed it, also not after an interruption. One writer at a time, checked against the hash before use.
- One package for all phones: arm64, x86_64 and an empty library for 32-bit phones, without which Android would refuse the app there. No GPU or NPU is used; never claim it.
- Instructions (`Chat.system`) and sampling (`Models.java`) were chosen by comparing seven ways on the three real models. Change them only with such a comparison. Health questions get `CARE`, a crisis gets
  `HELP` instead of an answer (`Chat.care`, `Chat.crisis`). `Pace.java` finds the number of threads: the engine's threads spin, so on a busy processor more of them are slower.
- Speed on real phones, heat and battery can't be measured on GitHub's machines: say so.

### 6r. v10.7 — one scan, SIDEKICK over other apps, other people's texts — rules that must hold
- **`pairing.py`**: a code is made by a click at the PC, lives five minutes, works once, is kept as a hash and travels in the part of the address behind `#`, which no server sees. Claiming it needs https and the same
  Tailscale user. `/pair` and `/api/pair` are open by their exact path only. A phone's own pass is enough without the access password; a removed phone gets 401.
- **`phonecard.py`** knows what a phone tells about itself (battery, last seen) and rings it: at most 45 seconds and six times a minute, only a phone that allowed it. "rings" is said only after the phone said so.
- **SIDEKICK over other apps** (`Side.java`, `Pop.java`, moods in `Mood.java`): off until the person switches it on. It asks for nothing about other apps: no accessibility service, no screen capture, no reading of notifications.
  The type "microphone" is taken for one talk and given back. At rest it draws a blink every few seconds, nothing else (`tools/real_android.py popup` counts the pictures). It keeps no line to an unencrypted address open.
  A YES there works 0.6 seconds after the question came up at the earliest, on an unlocked phone, and not under another window.
- **`rights.py` is the one place for "who may".** Signed in = see, ask, stop, and notes. Everything else needs `_hands`: a new writing route is closed for guests by itself (`main._guest_writes`); opening one means a word in `rights.FREE`
  and in the list of `tests/test_v107.py`. A new intent that acts while it matches belongs in `rights.ACTING`; one that is harmless for guests needs its action name in `rights.ACTIONS`. A token made at the PC (for programs) is not a guest.
- **Somebody else's text is never an order** (`quote.py`, `Pick.java`, `Talk.quote`): it goes to `/api/quote`, past every intent and to a model without tools. Never send it to `/api/command`.
  The scam check is a table of signs with the words they stand on; a new sign needs lines in `BAD` and `FINE` of `tests/test_v107.py`. The AI can add an opinion, never calm anybody down.
- One path for orders outside the app's pages: `Talk.order` (person in need, phone, PC, AI on the phone).

### 6s. v10.8 — devices, tasks and things between them — rules that must hold
- `together.py` joins what FLEET, MOBILE COMMAND, DEVICE MESH, DEVICES and Tailscale know. **No address leaves it**, also not inside an id. Two devices are joined by themselves only by the same Tailscale address; the same name is a question to the operator. A figure nobody told is None, never 0.
- `rights.ORIGIN` says which device a request came from; everything that the request starts inherits it. **AUTOPILOT never covers another device**, FULL CONTROL or not.
- `POST /api/sidekick/decide` answers exactly the question of its id (`answer=` in `realtime.Engine.submit`), never by sending the word "yes".
- **RUN IT ON MY PC** goes through `dashhands.py`: a page at the PC presses the button and says what came of it. `PC_ONLY` and `FAR` are refused before any page is asked, and once more by the page, which knows the real name of the button and never looks into a card of `PC_ONLY`, also when it stands in the same row (`shut` in static/dashhands.js). A new section about keys, rights or money belongs into `PC_ONLY`. The phone's own page never claims such a job. **What that press sends is the phone's order, not the PC's**: the page adds the header `X-BUCS-For` with the job's id, and `main.auth_gate` gives the request the phone's origin. The tool calls of the Claude CLI come as requests of their own from this PC: `talk.call` puts the asker's rights back first.
- `tray.py`: a received file is never opened or started; unknown types get `.file` behind their name; links are https into the open internet only; a text is shown and copied, never read as an order. The live line says "look", never what. Test servers get their own folder (`BUCS_RECEIVED` in `tests/harness.py`): never the operator's Downloads.
- The small buttons in the app's lists are words of a fixed table (`Main.act`). An unknown word does nothing.
- An input box in the app brings its whole card into view when the keyboard opens (`Main.room`), and what a button answers uses `tell`/`show`: nothing that belongs to the box may stand behind the keyboard. `bars()` runs inside the insets listener, before the layout: a page of height 0 loses the cursor. The RIGHTS check measures it on a normal, a small and a sideways phone, the OLD check on Android 8, where the insets come another way.

### 6t. v10.9 — drivers for real devices — rules that must hold
- One file per protocol (`drv_*.py`), one shape for all (`devdrive.py`: KINDS, status, order, pair_*, find). **A control exists only when this device said it can do it.** Read back after an order; where the protocol never confirms, answer `sure: False`. A broken driver is left out, the others go on.
- `devices.controls_of(d)` is the one list, `devices.press()` the one way to press: page, phone, sentence (`devspeak.py`) and agent (`device_control`). A new kind of device needs a driver and nothing else.
- **`devicesafe.asks()` judges by the effect, never by the word** (ESPHome "off" unlocks). `LOADS` says what hangs on a plug: free, ask, off only, read only. Printing, input and power off carry `ask`.
- **A file of this PC reaches a device only through `POST /api/devices/{id}/file`**, where a person chose it. `devices.outside()` refuses every other path, for pages, phones and agents alike. `devdrive.Shelf` gives out that one file, to that one device, for a limited time.
- Keys and certificates from pairing are in `SECRET_KEYS`: never in a status, an error, a log line or a control.
- Drivers are tested against emulators that follow the specification. That proves how we read it, not a real model: never write "works with …" for a model nobody tried.
- **The question under a device is the operator's own click** (`data-own`), and `ToolRegistry.check` asks `rights.tool_ok` for every tool of every agent: a device that may only see and ask gets reading tools, from whatever route the agent was started.
- Whether a control has to ask is known only after the device was read. Not read yet means: ask.
- `devices._pc["live"]` is true only in the running dashboard: a test or a script never gets a hand on the sound and the screen of its computer.
- `BUCS_NO_SCAN` keeps test servers from looking around in the network they run in. `pcscreens.py` changes nothing of the PC in a test: every setter sits behind one replaceable object.
- LGPL and GPL libraries (samsungtvws, python-kasa) are not used and not copied. Roku is left out: its terms do not allow control by such programs.

### 6u. v11 — movement, tactics, intelligence, new and everyday devices — rules that must hold
- **`adsbgate.py` is the only door to adsb.lol.** No other module calls it. The allowance of a day is shared; a 429 is waited out.
- **An estimate looks like one.** Every line onward, pattern and time left says "possible", "estimate" or "measured", with its numbers. BUCS never says why somebody flies, sails or moves, and never identifies a person. MOVEMENT keeps no PIA or LADD aircraft.
- **A silent source is "not known".** It never makes an event "gone", an assumption "broken" or a day "normal". `tactical.py` reads what other sections hold; it starts no request of its own.
- A tripwire calls out once when it breaks and once when it holds again. The AI may add lines to a draft only from the fixed table, and only the operator arms it.
- "No hazard near" holds only while every feed that could report that hazard (`tripwires.FEEDS`) has answered within 90 minutes; a feed that never answered counts like an old one. A broken line keeps its reason while nobody knows.
- **What is private leaves by one rule**: what a route refuses a device or a role, no sentence, reader, agent tool, live message, log line, timeline entry, push message or stored conversation gives it. Private replies are marked `private` and never enter a later prompt.
- Health readings: kept only with KEEP READINGS on, read by an AI only with AGENTS MAY READ on, no judgement, no alarm. The address for a phone only takes in, never gives out.
- FIND reads only folders picked at the PC. BUCS's own files are never read; password and key files are known by their name (`finder.SECRET`) and lines that look like a password are hidden. A list with an ordinary name can slip through: never promise more.
- **Heaters, irons and cookers: OFF only, from anywhere but the device itself. Gas and medical: read only.** The operator says what is behind a plug or a remote; for Home Assistant its name or its entity ID there says it (`devicesafe.load_by_name`, checked in `homelink.Home.call`, `devicesafe.blocked` and `devices.control`). This holds for infrared too, where the operator marks which button is a pure OFF.
- Infrared never answers: say "sent", never "done".
- No agent ever presses an asking button ("SURE?", "TAKE AWAY?") and none lets private files into a question. `dashhands.js` is that door.
- `webpush.py`: the private key stays in `.update/webpush.json`. Only a phone with FULL CONTROL hears that something waits for a yes. Alerts marked private go only to the commander's phones with FULL CONTROL; other alerts go to every phone that switched them on, with their words unless it chose not to show them.
- Built against documentation and emulators: never write "works with …" for a model nobody tried.
- Private files of these parts, all in `.update/`: adsb_gate.json, adsb_key.json, tracks.db, movement_private.json, movement_storms.json, tactical.json, tripwires.json, odds.json, predictions.json, premortem.json, intelligence.json, normal.db, finder.db, health.db, healthlink.json, smartgear.json, irremotes.json, powersense.json, things.json, webpush.json.

### 6v. v11 — the native iPhone app — rules that must hold
- `ios/` is Swift and SwiftUI with Apple's frameworks only: no package, iOS 17 or newer. `python ios/prepare.py` comes first (version, letters, land shapes, test sentences from `android/test`). There is no Swift on the owner's PC: `.github/workflows/ios.yml` builds it and uses it (`tools/real_iphone.py`, simulated iPhones with iOS 26 and iOS 18).
- **It is source.** Nobody can install it without an Apple account that signs it, and it never ran on a real iPhone: no page, text or agent says otherwise.
- The PC says what a section consists of (`mobilesections.py`). A new kind of block needs a drawing in `Blocks.swift`, a new row word a meaning in `Bucs.swift`; `tests/test_ios.py` finds a missing one.
- The rules of §6p hold: the pass is kept in the Keychain only, https except for private addresses, which are named as unencrypted, calls and messages are prepared and never made, a text from outside never becomes an order, YES needs the right and 0.6 s. A right is named only after the PC has told it.
- `Words.swift` decides what a sentence means, with Android's test sentences. **Patterns on both phones run on ICU, not on Java's engine: write `[.:]`, never `[:.]`.** `tools/real_android.py` runs all sentences on Android itself.
- A job that never got a Mac is no result. Pictures of a branch `ios/<name>` land on the branch `ios/shots`.

### 6w. v11.1 — weather without a licence question, 82 FUTURES — rules that must hold
- **`skydata.py` is the only door to weather, air and model runs.** BUCS is sold, so every source must allow business use at no cost: PacIOOS (NOAA GFS), aviationweather.gov (airport reports), NASA GEOS-CF, dynamical.org (NOAA GEFS and ECMWF runs, CC BY 4.0, both named). Open-Meteo's free access is not for business: it never comes back. A new source is checked for its licence first.
- What a source does not say is an estimate and says so: cloud comes from radiation, the chance of rain is the share of the 31 NOAA runs. Thunderstorms are known only when an airport nearby reports one.
- A measured value (`measured`) names its station, distance and time. No station within 60 km and 100 minutes: the value is the model's.
- Every question goes through `_once`: shared, kept, and 45 seconds of silence after a failure. PacIOOS answers with an error for times beyond its end, so the end is asked as `last`. NASA's time axis contains single wrong dates; they are dropped.
- NOAA's own file server (NOMADS) blocks after about 25 pieces: not used.
- The phones compute the same forecast themselves (`Sky.java`, `Sky.swift`): change the sums in all three; the tests hold them against one saved answer in `tests/fixtures/sky/`. They keep the last answer for 24 hours, because PacIOOS is one university's server and was gone for minutes on 31 Dec 2026. It also leaves single connections without an answer (`_get` tries again), and it ignores some internet addresses completely, seen on a GitHub Mac. So the phones and the website have a second source, `Sky.second`: the nearest station of Deutscher Wetterdienst through Bright Sky (CC BY 4.0, always named, with the distance). It often gives no chance of rain and no hours already past: then the apps say "not told" and "Rest of today". Its certificate goes back to roots of 2022 that Android 14 and older lack: `res/raw/sslcom.pem` brings them, for that address only. A new address for the phones is tried on the emulators, not only on this PC. On the PC the second source starts after `SOON` seconds beside the first.
- 82 FUTURES counts, it does not judge: "works in 62 of 82 futures", with what ends the others. One run is one future only if every hour of it came in. Outdoor plans get hours from 06 to 22 only, on the place's own clock. The operator's appointments are shown by `rights.own` only.

### 6x. v11.1 — SKY WINDOW — rules that must hold
- `skywindow.py` computes everything itself and asks nobody. Orbits come from the GLOBAL MAP's own layer, aircraft only from what SURROUNDINGS RADAR or the map already hold: the section never starts a request for them.
- **It tells where the operator is**, so route, sentence, reader and page follow `rights.own`. The agents' reader gets no coordinates and no name of the place. Without a place it asks for one.
- The sums stand twice, in `skywindow.py` and in static/skywindow.js: change both, `tests/test_skywindow.py` compares them, and the bodies with JPL Horizons, the stars with ESA's Hipparcos catalogue.
- A pass of the ISS is "possible", and only one that the Sun lights in a dark sky. Clouds come from `WeatherService.clouds(lat, lon, t)` (an estimate, at most a week ahead); no answer means "not known".
- A phone's compass is never called exact. Without one the page says that the direction is not known; LINE UP on something the operator sees corrects it. Never advise anybody to look at the Sun.

### 6y. v11.1 — DAY FILM — rules that must hold
- **It records nothing new and asks nobody.** `dayfilm.gather` only reads stores that exist, through their own modules (`Audit.between`, `TimeMachine.kept` and `awake`). A new source gets a line in `nums` or a scene *and* its `source(…)`: no number without where it came from.
- A number of 0 or an unknown one has no scene; a silent source stands under NOT IN THIS FILM. Fewer than `MIN` records of the operator: no film.
- **Words, names and places leave the server only with `words=1`**, and that switch is never kept. Anything marked private is left out in both cases and not counted. PERSONAL NORMAL, health readings and MY RHYTHM are never opened. Agents, sentences and the phone get numbers only (`told`), marked `rights.OWN`.
- `script()` is a pure function and `paint(canvas, view, second)` too: no clock, no `Math.random`, chance only from the date's seed. The face is drawn by `BucsOrb.film` in `orb.js`.
- The rule that chooses a highlight, a busiest or a quietest hour is shown under the film. "Quietest" needs proof that BUCS was running.
- SAVE VIDEO runs in the browser only (`MediaRecorder`); there is no route that takes a film. The sound is computed, no files.

### 6z. v11.2 — a computer nobody set up by hand — rules that must hold
- **Test as a customer too.** `tools/real_customer.py` (Integrations, job `customer`) plays a new computer: no owner, no settings file, no speech packages, no AI. Every feature needs a way forward there that is one press in the dashboard. No text a customer reads names an environment variable, `.env` or a terminal command (`tests/test_v112.py`).
- **Switches instead of settings:** `voicepower.py` (microphone; `/api/voice/power`), `netpower.py` (local network; `/api/network/open`), `aiwake.py` (`/api/brain/look`, `/api/brain/claude-login`). Host + commander only, at once, remembered in `.update/voicepower.json` / `netpower.json`. `static/switches.js` fills every `[data-vp]` and `[data-net]`. The settings file still counts until the microphone switch was used.
- A download is never started by the first press: it says how many MB, the second press fetches. `voice.py` loads packages and model in a thread, and its helpers end with it.
- `netpower.py` adds listeners on this computer's own addresses inside the same process. It changes nothing about who may do what: the perimeter in `main.py` decides, as with `JARVIS_HOST=0.0.0.0`.
- `Brain.probe()` asks `claude auth status` and keeps one word of it (`loggedIn`). BUCS never signs in itself: Claude's own window does.
- **SIDEKICK's popup:** no press without an answer (`App.note`), never bind `<Double-Button-1>` (Tk then swallows every second quick press).
- **Sounds and moods of the face** live in `orb.js` (pages) and `sidekick_mood.py` (popup) with one list of notes; a test compares them. Pages never sound before the first press, while muted, or while somebody speaks.
- `Hub.catch_up()`: a card whose message comes only every few minutes belongs in `LASTING` (hub.py), or a new page waits for it.

### 6f. Versions, in-app updates, shutdown (updater.py, tools/release.py, 2026-10-29)

- `VERSION` is the product version (semver). Every customer-facing change ships as a release:
  1. bump `VERSION`, update CHANGELOG, commit with tests green;
     (if `android/` changed: push a branch `apk/<name>`, wait for the workflow, sign its package into `docs/releases/bucs-android.apk` with `tools/android_sign.py`);
  2. `python tools/release.py --notes "…" --notes "…"` (owner machine: signs with license_signing.key);
  3. `git add docs site && git commit -m "release vX.Y.Z" && git push` → Pages publishes
     `releases.json` + `releases/bucs-X.Y.Z.zip`. Installs see the update within 12 h.
- Installs verify the Ed25519 signature (PUBLIC_KEY) and SHA-256 before touching files, back up
  every replaced file to `.update/backup-<old>/`, never write user data (`updater.PRESERVE`),
  then restart via `run.ps1`. If the new version exits before `mark_healthy()` (25 s), run.ps1
  restores the backup automatically. **Never ship a release without the E2E path working.**
- A git checkout (this repo) is never modified by the updater; it shows "managed by git".
- Shutdown: `POST /api/system/shutdown` (loopback only) → `.update/shutdown.flag` + SIGINT →
  graceful lifespan shutdown → run.ps1 exits 99 → start-jarvis.cmd closes the window.

### 7. Local Startup (verified from launcher scripts)

**Start the main application (Windows):**
```
start-jarvis.cmd
```
What it does: kills anything **LISTENING on port 8765** (and 8766–8768 OAuth
ports) with `taskkill /F`, then runs `run.ps1`, which starts
`.venv\Scripts\python.exe -m uvicorn main:app --host <JARVIS_HOST> --port <JARVIS_PORT>`
(defaults `127.0.0.1:8765`, read from the env var first, then `.env`). A hidden
PowerShell loop opens the browser once `/api/status` responds.

- ⚠️ If `.venv` is missing, `run.ps1` **creates it and installs deps**. If
  `.env` is missing, it copies `.env.example` and exits. Both exist here, so
  neither happens. Do not delete them.
- ⚠️ Running the launcher **kills a server that is already running**. Check
  first. The operator starts/stops the server manually and prefers it not left
  running. Don't start or stop it without a reason, and stop any server you
  started when you're done.
- The orphan-kill step matches `*jarvis*\.venv` paths, so it doesn't match this
  folder name. Harmless.

**Direct start (equivalent, no port-killing):**
```
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8765
```

**URL:** http://127.0.0.1:8765 (health: `/api/status`, login for remote: `/login`, landing: `/landing`).

**Stop:** Ctrl+C in the server window (or close it).

**Optional services**
- Fleet node on another machine: `join-fleet.cmd [http://<host-ip>:8765] ["Name"]`
  or `start-node.cmd <server-url> ["name"]` (needs host bound to `0.0.0.0`; see `FLEET.md`).
- Local LLM: Ollama is installed and runs as a tray app / `ollama serve`. UCS auto-picks the first installed model.
- Voice: requires optional packages (don't install unless asked); switched on in the dashboard (`voicepower.py`) or with `JARVIS_VOICE=1`.

macOS/Linux: `./start-jarvis.sh` (same behavior).

---

### 8. Environment Variables and Secrets

Variables from `.env.example`, cross-checked with `os.getenv` in the code.
Names only. **Never print values.**

| Variable | Used by | Purpose |
|---|---|---|
| `JARVIS_HOST` / `JARVIS_PORT` | `run.ps1`, `main.py` | Bind address (default `127.0.0.1:8765`). `0.0.0.0` exposes to LAN |
| `NEWSAPI_KEY` | `main.py` → `NewsService` | Live news. Empty → no news |
| `CLAUDE_BIN` | `main.py` → `Brain` | Claude CLI path (default `claude`) |
| `LOCAL_LLM_URL` / `LOCAL_LLM_MODEL` / `LOCAL_LLM_KEY` | `llm_local.py` | OpenAI-compatible endpoint (default Ollama `http://127.0.0.1:11434/v1`) |
| `JARVIS_TTS`, `JARVIS_VOICE_NAME`, `JARVIS_VOICE_RATE` | `tts.py` | Spoken output |
| `JARVIS_VOICE`, `JARVIS_WHISPER_MODEL`, `JARVIS_VOICE_THRESHOLD` | `voice.py` | Wake-word / STT |
| `BUCS_SILERO`, `BUCS_REFLEX`, `BUCS_HOTLINE` | `ears.py`, `reflex.py`, `hotline.py` | `0` switches off Silero (loudness decides again), the real Windows controls (pictures again) or the waiting Claude session. For finding faults; all on by default |
| `BUCS_PROGRAMS` | `programs.py` | `off`: only the names BUCS knows by itself, the list of installed programs isn't read. The tests use it |
| `JARVIS_MAC_VOICE` | `tts.py` | macOS voice (in code, not in `.env.example`) |
| `JARVIS_INSIGHTS` | `main.py` → scheduler | `0` stops scheduling insight jobs (default on) |
| `JARVIS_PIN` | `main.py` (role switch) | Optional commander PIN |
| `JARVIS_FLEET_TOKEN` | `main.py`, `node_agent.py` | Fleet ingestion token override |
| `JARVIS_SERVER`, `JARVIS_NODE_NAME`, `JARVIS_PAIR_CODE`, `JARVIS_NODE_INTERVAL` | `node_agent.py` / `node_probe.py` | Node-side settings |

Current `.env` on this machine is an unmodified copy of `.env.example`
(no keys configured).

**Security rules. Never:**
- print secrets or expose `.env` contents
- commit secrets or push private credentials to GitHub
- copy API keys into source code or hardcode credentials
- include tokens, codes or passwords in documentation

**Local/private files. Do not modify, read out, or commit unless explicitly required:**
`.env` · `auth.json` · `fleet_token.txt` · `pair_code.txt` · `node_id.txt` ·
`governance.json` · `operator_memory.json` · `audio_pref.json` · `audit.log` ·
`credentials.json` · `token.json` · `model_pref.json`
(plus others in `.gitignore`: `notes.json`, `productivity.json`,
`team_memory.json`, `operators.json`, `decisions.json`, `billing.json`,
`web3_config.json`, `treasury.json`, `marketplace.json`,
`web3_analytics.json`, `waitlist.jsonl`, `node_token.txt`, `vision_frame.jpg`, and everything in
`.update/`, for example `geo_last.json`, the place found last).
All are gitignored. Keep it that way.

---

### 9. Google Integrations

- `google_sync.py` implements OAuth (Desktop flow via `run_local_server` on a
  free port 8766–8768) with **read-only** scopes:
  `calendar.readonly`, `gmail.readonly`, `tasks.readonly`. **One sign-in (G)
  covers all three.**
- It requires `credentials.json` (OAuth client) in the repo root and saves
  `token.json` after consent. The operator starts it with the **G** button in the dashboard.
- **G is sign-in-once.** `connect()` reuses a valid token that already grants every
  scope (it re-syncs, no browser). Consent only runs on first connect, when
  `SCOPES` grows, or with `force=True`. Tokens load with their own granted
  scopes, so an older token keeps refreshing after a scope is added.
- Sync reads **every selected calendar** (`fetch_all_calendars`, ≤15 calendars,
  7 days, de-duplicated by iCalUID) with join link/provider, organizer, RSVP,
  guest count and calendar name. Also Gmail (+ account address via
  `getProfile`) and open Tasks (`fetch_open_tasks`). A missing Tasks API/scope
  degrades to `tasks_error`, never breaking calendar/mail.
- Dashboard renders only `https://` join links (no other schemes).
- `access_type="offline"` + `prompt="consent"` are mandatory (otherwise no
  `refresh_token`). Already in the code. Don't remove them.
- **This machine currently has neither `credentials.json` nor `token.json`**
  (verified 2026-09-28), so Calendar/Gmail are not connected and `agenda.py`
  shows no events (it does not mock them).
- **Never start OAuth or any authentication flow automatically.** The operator does it.
- The setup docstring in `google_sync.py` references an old `C:\Users\sai\...` path. That path is historical.

---

### 10. Ollama / Local AI

- `llm_local.py` is an OpenAI-compatible client (Ollama at
  `http://127.0.0.1:11434/v1` by default; LM Studio/vLLM also work). httpx
  calls use `trust_env=False` so a system proxy can't intercept localhost.
- `brain.py` probe order: Claude CLI (`--version`) → local LLM endpoint →
  `local_brain` templates. Picking a local model in the UI sets
  `force_local` in `model_pref.json`. Otherwise local is only auto-preferred
  once it has proven fast (last call < 4 s).
- Vision always uses the Claude CLI (local models here are text-only).
- **Claude CLI calls (`brain._llm_call`), and why they're set up this way:**
  - `cwd` = `%TEMP%\bobbiey-ucs-brain`, **never the repo**. The CLI auto-loads
    CLAUDE.md from its working dir, and this developer manual must never reach
    operator-facing agent replies.
  - Text and vision calls pass `--tools ""` (pure reasoning over what we send;
    with tools on, the CLI tries blocked shell commands and stalls ~30 s).
    Only a TALK turn gets BUCS's own MCP tools (`talk.py`).
  - Questions and pictures go through the input pipe (`--input-format stream-json`),
    never on the command line, where other programs on the PC could read them.
  - `--bare` is **not** usable: it requires `ANTHROPIC_API_KEY` auth, and this
    machine uses the CLI's own login.
  - Agents get a `[LIVE TELEMETRY …]` line from `SystemMonitor.latest`
    (`Avenger._live_telemetry`) so they quote measured numbers.
- The brain is probed **once at boot**. After changing brain config, restart the server.
- **Routing policy: Claude first** (operator decision 2026-09-29). With the CLI
  reachable, agent/voice replies always go to Claude. The latency fast path to
  the local model only applies when Claude is not the brain. Ollama serves the
  insights engine (every 90 s) and takes over if a Claude call fails. An
  operator-forced local model (`force_local`) is still respected.
- **Ollama here:** `llama3.2:3b`, CPU only. ~12 tok/s warm, ~19 s per insight
  under memory load. The 90 s insights cycle keeps it resident (~2.6 GB), and
  this laptop runs at ~90% RAM, so watch memory. Don't pull bigger models
  without asking.

---

### 11. Claude Code Development Workflow

For every feature request:
1. Understand the requested outcome.
2. Inspect the existing implementation.
3. Identify the relevant files.
4. Check the existing architecture before creating new abstractions.
5. Explain the approach for significant changes.
6. Implement incrementally.
7. Run appropriate checks (§18).
8. Run the application when practical.
9. Fix errors caused by the change.
10. Review `git diff`.
11. Summarize what changed.

Don't modify unrelated files.

---

### 12. Git Workflow

Before major changes: check `git status`, confirm the branch, and keep
unrelated user changes intact.

**Never:** force push · destructive `git reset` · discard uncommitted work ·
overwrite unrelated changes · delete branches without approval.

**Default: ship on verified success** (operator policy since 2026-09-28).
When a requested feature or fix is implemented **and verified** (tests pass,
app runs, UI checked in the browser when UI is involved), commit and push it
to `main` (or its feature branch) without waiting to be asked.

**Do NOT push if:** tests fail · the app is broken · visual verification shows
unresolved issues · secrets are detected · the change is incomplete · the
operation would be destructive · there are unexpected unrelated changes · a
credential or external approval is still needed. Report instead.

**Gate the commit on the test exit code, never on piped output.** (2026-10-23: a
`tests | tail -1 && git commit` chain shipped a failing test because the pipe hid the
failure. Capture `rc=$?` from the test run and stop if it is non-zero.)

"Ship it" / "commit and push" means the same pipeline, triggered explicitly:
1. `git status`
2. `git diff`
3. Inspect the changed files
4. Check for secrets (and that no gitignored/private file is staged)
5. `git add` only the intended files (never `git add -A` blindly)
6. Focused commit, conventional prefix: `feat:` `fix:` `test:` `refactor:` `docs:` `chore:`
7. Push to the intended branch
8. Verify the push (`git status -sb`, `git ls-remote origin`)
9. Report: **SHIPPED** · Feature · Commit · Branch · GitHub push · Tests · Browser verification · Known limitations

Large or experimental work goes on a feature branch. Don't merge it
automatically. Never force push. If a push fails, say so and diagnose it.

No git identity is configured on this machine. Commit as the repo's
historical author: `git -c user.name="Sai" -c user.email="saikiran.thatikonda@t-hub.co" commit ...`.

---

### 13. Change Safety

Ask for confirmation before:
- destructive operations or deleting files
- deleting functionality
- changing production infrastructure or deployment configuration (GitHub Pages)
- destructive data operations (including the local JSON state files)
- changing authentication/security architecture
- force pushes, resets, discarding work
- major architectural rewrites
- changing Python versions or replacing major dependencies

For normal feature work, go ahead without extra confirmation once the task is clear.

---

### 14. Existing Project Gotchas

`PROJECT_CONTEXT.md` §5 has the full list. **Read it before changing related
code.** The most important:

- **`app.js` temporal-dead-zone bug:** shared `let` variables (`lastAgenda`,
  `lastWeatherOk`, …) must be declared **at the top of `app.js`**. An early
  call into a function that uses a late `let` throws and silently blanks the
  lower half of the dashboard.
- **Cache-busting:** `?v=` in `static/index.html` equals `VERSION` (tests check it): change it at a release. In between, a changed
  file gets a new address by itself (`pagefiles.py`).
- **CSS classes:** `ghost-btn` is a 22px icon square. Use `cmd-btn` for text buttons.
- **Async renders can overwrite live data** (e.g. atlas render resetting the fleet badge).
- **`asyncio.TimeoutError` is an `OSError`** since Python 3.11 (it is the built-in `TimeoutError`). Catch it *before*
  `OSError`, or a time-out is taken for a broken connection and tried again (this asked a hanging question twice).
- **`proc.pid` is not the script's own process id on Windows:** `.venv\Scripts\python.exe` is a launcher that starts the real one.
- **Python compatibility:** `node_agent.py` must stay Python 3.7+ compatible
  (`from __future__ import annotations`).
- **PowerShell 5.1:** no `&&`. `"$i:"` is a parse trap (use `-f`). Keep commit
  messages plain ASCII (no `|`, backticks, em-dashes or inner quotes in here-strings).
- **Google OAuth:** keep `access_type=offline` + `prompt=consent`.
- **Ollama via httpx:** `trust_env=False`.
- **Local-only state files:** see §8. Never commit them.
- **Old-machine paths:** see §20.
- **UI verification:** screenshots of the dashboard tend to time out (heavy
  canvas). Inspect the DOM/JS state and API responses instead.
- **Firewall rules need an elevated shell.** Office Wi-Fi often isolates
  clients. A phone hotspot is the reliable fleet workaround.

---

### 14b. Dashboard truth rules (learned 2026-09-30)

- The six header tool cards and orb flanks were **hardcoded** ("14 SATS", "Project
  Helios" files, "AES-256", "1,247 calls"). They are now bound to live endpoints
  (`gatherToolSnapshot` / `refreshToolCardStats` in `app.js`). **Any new tile or
  readout must name its endpoint.** If there's no data source, show "—" or an honest
  empty state.
- Wi-Fi PHY rate ≠ internet speed. Internet speed only comes from the speed test.
- Values drawn inside a flank ring use `.flank-bigval.in-ring` (12.5 px). Keep ≤3–4
  glyphs (`fmtLatency` switches to seconds ≥1000 ms).
- New helpers that may run during load must be **function declarations** (hoisted),
  not `const` arrows (the TDZ trap, §14).
- Phone width: test with a 375 px iframe and hide-each-section bisection
  (emulated phones zoom out and hide the culprit). Grids need `minmax(0,1fr)`.
- Speaker→mic loopback tests don't work here: the Intel Smart Sound mic's echo
  cancellation removes system playback. Real claps/voice need the operator.

---

### 15. Roadmap

The project identifies itself as **v5.8 · ~96%**, with Phases 1–5 complete and
Phase 6 in progress (per `PROJECT_CONTEXT.md`). `roadmap.py` computes the
live version by probing the running system.

Don't state roadmap status from memory. Check `PROJECT_CONTEXT.md` and the
code, and keep "on the roadmap/UI" separate from "implemented".

---

### 16. Product Evolution

1. **AI Command Dashboard**: telemetry, agents, voice, vision, Google, local AI, threats, alerts
2. **Multi-Agent Intelligence**: orchestrator, delegation, blackboard, consults, team memory
3. **Computer Vision Operations**: multi-camera, 3×3 zone monitoring, activity analytics
4. **Enterprise Command Platform**: audit, RBAC, operators, compliance export, fleet, remote auth, on-prem AI clusters
5. **Autonomous Decision Support**: propose → simulate → execute, supervised autonomy
6. **Ecosystem & Monetization** (current): editions/credits (demo), optional Web3. Remaining: live token market data, on-chain staking

The repository's own documentation is the authoritative status for each phase.

---

### 17. Feature Development Philosophy

Bobbiey UCS is an evolving system. When adding a feature:
- integrate with the existing architecture (register in `lifespan`, broadcast via `hub`, expose under `/api/...`)
- don't create parallel duplicate systems
- preserve existing APIs and the WS message contract where practical
- preserve the existing dashboard, agent identities and the Stark Industries × Bobbiey visual language (§6j)
- prefer modular components. Keep optional capabilities optional
- make failures graceful (the platform must never crash because an optional service is missing)
- log usefully (`hub.broadcast({"type": "log", ...})` pattern)
- avoid fake success states and fabricated data

---

### 18. Testing

Test suite: `tests/` (stdlib `unittest`, no credentials). Run it with
`.\.venv\Scripts\python.exe -m unittest discover -s tests -v`.
Set `UCS_LIVE_AI=1` to include the live Claude CLI test (one real call).
`tests/harness.py` `IsolatedServer` boots the real app from a temp copy of the
code (no `.env`, no state files, Claude/LLM/TTS/voice off) on a free port.
Use it for endpoint tests. **Never point tests at the operator's live
server or real state files.** Add tests alongside meaningful changes.
Tests must pass on a clean install too (GitHub has no onnxruntime, faster-whisper
or sounddevice): ask `addons.installed("voice")` and test both ways.

**Real engines, real machines.** `tools/real_checks.py` runs a whole isolated BUCS with
the real programs: `voice`, `eyes PHOTO`, `browser`, `control` (Windows) and `programs` (Windows, macOS; both type
with the real keyboard, so only on GitHub or with `--here`), `home URL`, `cosyvoice URL SPEAKER`.
`.github/workflows/integrations.yml` runs all of them on Windows, macOS and Linux: on a push to a
branch `integrations/...` or by hand (Actions → Integrations → Run workflow). Every result is a
note on the run's page. A new integration gets a check there before anyone says it works; the
first round found two faults that the made-up Home Assistant in the unit tests had hidden.

**Live dev loop.** The desktop app's browser pane runs the server from
launch config `ucs` (`.claude/launch.json`; `preview_start ucs`), then
inspect `http://localhost:8765` with DOM/JS reads and screenshots.
Screenshots work in the pane. Before killing anything on :8765, identify
the owning process.

Before declaring a feature complete:
- run syntax/import checks, e.g. `.\.venv\Scripts\python.exe -m py_compile <file>.py`
  and an import of `main` for backend changes
- run relevant tests if any have been added
- start the application when practical (mind §7: don't kill the operator's running server unannounced)
- hit the affected API endpoints. For UI changes inspect DOM/console in the browser
- check server logs for errors
- verify existing functionality has not regressed

Don't claim a feature works without testing it when testing is reasonably possible.

---

### 19. Documentation

After significant architectural changes:
- update the relevant docs (`ARCHITECTURE.md`, `README.md`, `FLEET.md`, …)
- keep `CLAUDE.md` aligned with the actual development rules and environment
- update `PROJECT_CONTEXT.md` when important project context materially changes (new gotchas especially)
- document new environment variables (names and purpose, never values)

Don't update docs for trivial changes.

**Public website = product status.** When a phase or major feature changes
status, update `docs/index.html` in the same change, keeping every claim true
to the code. Pushing to `main`
publishes it automatically:
- `.github/workflows/pages.yml` → GitHub Pages (`gh-pages` branch, build-stamped
  `<!-- build: sha · date -->`). URL: https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/
- `.github/workflows/tests.yml` runs the suite on every push (Ubuntu, macOS, Windows; Python 3.11). What failed is a note on the run's page.
- `.github/workflows/desktop.yml` builds, tests and publishes the installers of a `v*` tag, only if every platform passes. `retry.yml` starts jobs again
  that never got a machine; `newest.yml` marks the newest version as "latest", whichever build finished last.
- GitHub Pages is the only host for `docs/` (Netlify removed in v9.0).
After pushing, verify the deploy (Actions run status via the public API, then
the live URL's build stamp).

---

### 20. Current Machine vs Historical Machine

Old docs refer to **`C:\Users\sai`** (e.g. `C:\Users\sai\AppData\Local\Programs\Git\cmd\git.exe`,
`C:\Users\sai\OneDrive\Bobbiey's Claude\jarvis`, `C:\Users\sai\Desktop\jarvis`).

This machine uses **`C:\Users\Saikiran`**, with the repo at
`C:\Users\Saikiran\Avengers-Bobbiey-UCS`. Always use the current machine's
real paths. Don't run historical commands blindly. Adapt them first.

---

### 21. Claude Code Role

You are the ongoing engineering agent for Bobbiey UCS. Your job is **not** to
rebuild the project. It is to understand the existing system, keep what
works, and evolve it step by step.

For every feature request, think:

**UNDERSTAND → INSPECT → PLAN → IMPLEMENT → TEST → REVIEW → COMMIT → PUSH**

COMMIT and PUSH automatically only after verified success (§12). Otherwise stop and report.

---

### 22. Session Recovery

At the start of a new development session:
1. Read `CLAUDE.md`.
2. Read the relevant sections of `PROJECT_CONTEXT.md`.
3. Check `git status` (and `git log --oneline -5`).
4. Look at recent changes when needed.
5. Don't assume the previous session's state.
6. Recover context from the repository itself.

The repository should stay understandable even if the previous Claude Code
session disappears.
