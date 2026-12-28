# 🧠 Bobbiey UCS — Project Context & Engineering Notes

The durable record of **how this platform is built and why**, plus the
non-obvious traps that cost real debugging time. Read this first when picking
the project up on a new machine, after a break, or in a fresh AI session.

> Companion docs: `MIGRATION.md` (moving machines) · `ARCHITECTURE.md` (module
> map) · `FLEET.md` (multi-node) · `README.md`.

---

## 1. What this is

A **local-first AI operational command platform** — a real-world JARVIS. It runs
entirely on the operator's own machine: a FastAPI server streaming live
telemetry over WebSockets into a cinematic HUD dashboard, driven by ten named AI
agents, with voice, vision, calendar/mail intelligence, threat monitoring, a
multi-node fleet, and an optional Web3 layer. Since v10 its centre is **HOMOSAPIEN × SUPER INTELLIGENCE**: the person and the AI listen, see, think, speak, act and run the home together.

**Design commitments** (these have shaped every decision):
- **Local-first & privacy-first** — telemetry, camera frames and voice are
  processed on-device. Camera presence is motion/description-based, **never
  facial recognition or biometrics**.
- **Real data only** — no mock/placeholder values in the dashboard. If something
  can't be measured, it says so honestly rather than inventing a number. This
  rule has been enforced repeatedly and is the single most important product
  value here.
- **Loopback-first** — binds `127.0.0.1` unless explicitly exposed.
- **Optional modules never become dependencies** — Web3 and monetization are
  off/free by default; the platform is fully usable without them.

---

## 2. Current state

| | |
|---|---|
| Roadmap | **v5.8 · 96% built** — Phases 1–5 complete, Phase 6 active (8/10) |
| Repo | `saikiranthatikonda-coder/Avengers-Bobbiey-UCS` |
| Site | https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/ (GitHub Pages from `/docs`; Netlify removed in v9.0) |
| Server | FastAPI + uvicorn, single asyncio process, port 8765 |
| Dashboard cache-bust | `?v=<VERSION>` on every script and style, plus the file's own time when the page is sent (`pagefiles.py`) |

### Phase status
1. **AI Command Dashboard** ✅ — telemetry, 8 agents, voice, vision, Google
   Calendar + Gmail, local AI, threat intelligence, emergency alerts
2. **Multi-Agent Intelligence** ✅ — Jarvis-led orchestrator, directive
   delegation, shared blackboard, priority preemption, agent-to-agent consults,
   persistent cross-agent team memory
3. **Computer Vision Operations** ✅ — multi-camera hot-switch, 3×3 zone
   monitoring with away-intrusion alerts, activity analytics
4. **Enterprise Command Platform** ✅ — append-only audit trail,
   commander/observer RBAC enforced server-side, operator profiles, compliance
   export, multi-site fleet, authenticated remote access, on-prem AI clusters
5. **Autonomous Decision Support** ✅ — propose → simulate → execute under human
   authority, supervised-autonomy whitelist, fleet-wide operations
6. **Ecosystem & Monetization** 🔨 — editions/credits/entitlements + a working
   Web3 subsystem. Remaining: live token market data, on-chain staking.

---

## 3. Module map

```
main.py            FastAPI app, lifespan wiring, ALL endpoints, auth middleware
hub.py             WebSocket pub/sub bus — every module broadcasts through this
agents.py          the ten agents, AGENT ARMY (status/task/confidence/history/team memory)
lens.py            explain/ask a section, SCAN EVERYTHING (all sections → what needs you)
sidekick.py        SIDEKICK state + API; sidekick_app.py = the floating window (own Tk process)
brain.py           LLM chain: Claude CLI → local Ollama → rule templates
llm_local.py       OpenAI-compatible local client (Ollama/LM Studio)
local_brain.py     rule-based fallback so the platform never goes mute
insights.py        insight engine + executive briefing + recommendations
orchestrator.py    P2: directives, delegation, blackboard, preemption, consults
shared_memory.py   P2: persistent cross-agent TeamMemory
knowledge.py       P2: ranked search across every data source + AI answers
productivity.py    P2: focus timer, tasks, context switches, AI score
threats.py         threat engine: 6-domain matrix, SOC, incidents, trend, queue
agenda.py          calendar/inbox intelligence (real Google data only)
google_sync.py     Google OAuth + Calendar + Gmail (readonly)
memory.py          operator memory — description-based recognition, NOT biometric
vision            (in main.py) webcam frames → Claude vision
audit.py           P4: append-only audit trail
auth.py            P4: PBKDF2 password, HMAC sessions, API tokens, lockout
fleet.py           P4: node registry (online/stale/offline, aggregates)
node_probe.py      P4: shared telemetry collector (psutil + stdlib only)
node_agent.py      P4: standalone agent any laptop runs to join the fleet
decisions.py       P5: propose → simulate → execute, supervised autonomy
billing.py         P6: editions, AI credits, entitlements
web3mod/           P6: optional Web3 subsystem (7 modular services)
roadmap.py         live Product Evolution — probes the RUNNING system
routines.py        APScheduler: agent ticks, syncs, orchestration, decisions
services.py        SystemMonitor + NewsService
connectivity.py    wifi/bluetooth/ping/active-uplink detection
weather.py         Open-Meteo client
facts.py           v10.1: instant answers, only when the whole sentence is understood
places.py          v10.1: the one place finder (name → coordinates)
plain.py           v10.1: errors and counts in plain words
pagefiles.py       v10.1: page files with their own time in the address
voice.py / tts.py  faster-whisper STT + wake words / cross-platform TTS
connection.py      v10: HOMOSAPIEN × SUPER INTELLIGENCE, the six senses and the work in one place
ears.py            v10: Silero VAD, is somebody speaking?
eyes.py            v10: screen, camera and documents, with permission; eyes_core.py = the engines
mouth.py           v10: Piper (own process) or a CosyVoice server
hotline.py         v10: a Claude session that is already waiting
reflex.py          v10: real Windows controls; reflex_win.py = the helper process
webhands.py        v10: BUCS's own browser window (Playwright MCP)
programs.py        v10.2: every installed program by its name (the allow-list)
frontwin.py        v10.2: brings a window to the front, and says whether it is there
frontmac.py        v10.2: what has the keyboard on a Mac, and what a click would press; it only asks
gatewords.py       v10.2: the words on buttons that need a yes, in every language BUCS listens to
homelink.py        v10: Home Assistant over its live connection
acts.py            v10.3: "close it", "go back", "press SCAN": small orders at once, without a model
orders.py          v10.3: loosely spoken orders through a small local model, from fixed lists only
sidekick_mood.py   v10.3: SIDEKICK's moods and sounds, without a window
mobile.py          v10.3: BUCS on the phone; what a phone may do is decided at the PC. qr.py = its QR code
mobilesections.py  v10.5: what each section consists of, for the native Android app. android/ = the app (plain Java), tools/android_sign.py = its signature, tools/real_android.py = its test
links_more.py      v10.5: 88 more services for the hub; links_core.py = the shared helpers
addons.py          v10: optional parts, one click each, checked and removable
liveline.py        v10: every section's data over one WebSocket
peripherals.py     v10: what is plugged in, asked from the system directly
static/            index.html · app.js · style.css · login.html · landing.html
docs/              GitHub Pages mirror of the website
```

---

## 4. Key architectural decisions (and why)

**Roadmap probes test capability, not configuration.** `roadmap.py` verifies a
feature is *built and functional*, not that the operator finished optional setup
(connecting Google, starting Ollama, enrolling a face). Earlier it checked live
connection state, which made the version *regress* when Google disconnected.
Live connection status belongs in the Service Grid instead.

**Brain routing is explicit and persisted.** Selecting a local model sets
`force_local` in `model_pref.json`, which survives restarts and actually
redirects replies. Auto-preferring local only happens when it has *proven* fast
(<4s) — on a GPU-less machine local inference is slower than Claude.
**Vision always uses Claude** (local models here are text-only).

**Fleet nodes push, the host never polls.** Each node runs `node_agent.py` and
POSTs telemetry with a token. Nodes need only `pip install psutil` — everything
else is stdlib, so any laptop can join. The host registers *itself* as a node so
the fleet is never empty.

**The auth perimeter trusts loopback, denies remote by default.** The operator at
the console never logs in. Remote is *blocked entirely* until a password is set,
then needs a session cookie or API bearer token. Node pairing/reporting is
allowlisted so machine-to-machine traffic isn't broken by human auth.

**Web3 is a subsystem, not a theme.** 7 independent services behind a thin
façade, off by default, inert when disabled. Everything that *can* be real *is*
real (live JSON-RPC chain data, on-chain balances, persisted voting). Adopting a
real token later is a **config change**: set `token.contract` and the services
switch from configured figures to live ERC-20 reads with no code change.

**The eight open-source projects are parts, not copies (v10).** BUCS is sold, so the
licence decides how each one comes in. MIT, BSD and Apache parts may be used directly (Silero,
Whisper, PaddleOCR's models, YOLOX, Playwright MCP). GPL (Piper) is an add-on the owner installs and
that runs as its own program. AGPL (Ultralytics) stays out completely; BUCS reads the open `.onnx`
file format, so an owner can still bring a model of their own. Home Assistant and CosyVoice
are the owner's own servers. PaddleOCR runs through onnxruntime because Paddle itself is
hundreds of megabytes and slow to start.

**Real controls before pictures (v10).** Windows already knows every button and field, because
screen readers need them. Asking for them takes milliseconds and can't miss. Pictures stay
for programs that don't tell. The helper is its own process, so a hanging program can't
take BUCS down with it.

**One line instead of a hundred requests (v10).** The dashboard was slow because a browser opens
six connections to one address and about a hundred questions queued for them, not because the
server was slow. LIVE LINE sends them together, through the same login and role checks.

**Decisions never act destructively.** The engine flags and reroutes; it never
deletes files or writes to remote nodes. Autonomy is opt-in and limited to a
low-risk whitelist, always audited.

---

## 5. ⚠️ Hard-won gotchas — read before debugging

These each cost significant time. They are not obvious.

### JavaScript
- **Temporal-dead-zone bug that blanks half the dashboard.** `let` stashes
  (`lastAgenda`, `lastWeatherOk`, …) must be declared **at the top of
  `app.js`**. They were declared low in the file while `refreshWeather()` — called
  early during load — referenced them, throwing a TDZ `ReferenceError` at top
  level. That **halted every remaining top-level statement**, so the fleet,
  decisions, security and session panels silently stopped populating (functions
  still *existed*, because declarations hoist — only their invocations were
  skipped). **If lower-half panels ever go blank, suspect a TDZ from an early
  call into a function that uses a late `let`.**
- **A stale `app.js` silently dropped new panels.** Since v10.1 every script and style has its own time in its address
  (`pagefiles.py`), so a changed file is always loaded and an unchanged one never asked for again. `?v=` still equals `VERSION`.
- **`ghost-btn` is a 22px icon square with a rotate-on-hover** — never use it for
  text labels. Use `cmd-btn`. Reusing `ghost-btn` produced badly overlapping
  buttons across every new panel.
- **Beware async renders overwriting live data.** The world-atlas render finished
  *after* the fleet refresh and reset the node badge to a hardcoded value.

### Claude CLI (used as the cloud brain)
- **Pictures go inside the message** (`--input-format stream-json`), so vision needs no tool and
  no permission flag. Earlier versions let the CLI open the file itself, which needed one.
- **`--effort` and other newer options** are only passed when `claude --help` lists them.

### Python / platform
- **Node agent must stay Python 3.7+ compatible.** `str | None` annotations
  (PEP 604) are evaluated at runtime on Python <3.10 and crash. Fixed with
  `from __future__ import annotations`. A Mac node on conda 3.9 hit this.
- **Avoid Python 3.14 for the venv.** Some deps don't support it. The old
  machine used 3.12. The current laptop runs **3.11.9**, which works fine.
- **Ollama via httpx needs `trust_env=False`** or the system proxy 403s
  localhost.
- **Order matters in `lifespan`** — `fleet` must be constructed *before*
  `decisions` (which takes `fleet=`), or you get `UnboundLocalError`.
- **`except OSError` also catches time-outs** (Python 3.11: `asyncio.TimeoutError` *is* `TimeoutError`, a kind of
  `OSError`). Put the time-out first.
- **Windows takes over two seconds to refuse a local connection.** Ask `nethttp.listening(url)` first.
- **FastAPI walks through every value of an answer.** Big ones held the whole program up for 100 ms and
  more; `nethttp.quick_json` doesn't.

### Approvals, follow mode and outside services (v10.4)
- FOLLOW ME ran away from the hand because it only knew the distance to the orb, while its buttons reach 300 px to the side. Play such things frame by frame
  (`Follow` in `tests/test_v104.py`) with several speeds of the hand.
- `intents.match` is called by tests with an empty state: a handler that already acts while it understands writes into the operator's real files. Act in `do`/`run`.
- `DASH_TARGETS.weather` pointed at the processor forecast for months; a name table needs a look at the page, not only at the names.
- Python 3.11: no same quotes inside an f-string's braces.

### Orders and their answers (v10.1.1)
`window.fetch` is wrapped once, at the top of `static/app.js`. Reads (GET) may travel over the live line; orders (POST, PUT, DELETE) always come
back with an answer: when BUCS does not reply, the caller gets status 503 with `{ok: false, error, lost: true}`. The wrapper remembers the last
thing pressed; if the order fails and that button's section (or the open dialog, or the alert stack) does not show the reason within 0.9 s,
`orderNote()` shows it at the bottom of the screen. The page's own background orders are on the `OWN` list and never shown.

### Places and browser speed (v10.1)
- **Open-Meteo's place list knows no Indian or US states and no older names:** "Goa" became Genoa, "California" a town in Missouri.
  Nominatim knows them and rates how important a hit is; it wants a client name and at most one request a second.
- **An animation costs even when nobody sees it.** Each page frame restyles every running CSS animation on the page. With 80 blocks
  on the page that was most of the work. Pausing what is off the screen (`.is-away`) and drawing on one shared beat halved it.
- **Things that quietly ask for 60 frames a second:** a `transition` for its whole length, the Web Animations API when its time is set by
  script, a `requestAnimationFrame` loop that skips frames, `ctx.font = …` on a canvas in the page (it forces a style pass).
- **A "browser location" can be the server's own estimate** coming back: the page used one variable for both. Now `userFix` tells them apart.

### Real engines (v10)
- **A fake server hides faults.** The unit tests' Home Assistant answered a ping with "result"; the real one
  says "pong", so BUCS thought it was dead. Only the check against a real one found it.
- **Home Assistant makes the rooms Living Room, Kitchen and Bedroom itself** during its first set-up, empty.
- **Piper's very first start can take over half a minute** (37 s on a new Mac). `mouth.py` lets the system voice speak
  after 6 s and goes on getting ready.
- **CosyVoice's own server needs `python-multipart`**, which its requirements only bring in through the demo page. Measured on
  GitHub's processors (2026-12-24, CosyVoice-300M-SFT): 1.8 s of speech in 9.8 s, 3.2 s in 19.0 s, both understood word for word. So `mouth.PATIENCE_S`
  hands over to the system voice there; it is meant for a machine with a graphics card. Its installation needs PyPI beside PyTorch's own index.
- **Whisper writes "3.30" for "three thirty".** Compare what was meant, not letters.

### Windows / PowerShell
- *(Old machine only)* the `system32` git was a stub, so the real binary
  `C:\Users\sai\AppData\Local\Programs\Git\cmd\git.exe` had to be used. The
  current laptop's `git` on PATH (Git for Windows 2.55) is fine.
- **Claude CLI on Windows** is installed natively at `~\.local\bin\claude.exe`,
  often not on PATH. `brain.py` auto-discovers it, runs it from a neutral cwd
  (so the dev `CLAUDE.md` never reaches agent replies) and tool-less for
  text. Details in `CLAUDE.md` §10.
- **PowerShell 5.1:** no `&&`; `"$i:"` is a parse trap (use `-f` formatting);
  `New-Item` has no `-LiteralPath` (use `[System.IO.Directory]::CreateDirectory`);
  **commit messages with `|`, backticks, em-dashes or inner quotes break
  here-strings** — keep them plain ASCII.
- **Firewall rules need an elevated shell.**
- **`run.ps1` reads `JARVIS_HOST` from `.env`** (fixed) — it used to read only the
  OS env var, so editing `.env` silently didn't change the bind address.

### Google OAuth
- **`access_type=offline` + `prompt=consent` are mandatory**, or the saved token
  has no `refresh_token` and every later load fails with
  *"missing fields refresh_token"*.

### Networking
- **Corporate/office Wi-Fi often blocks device-to-device traffic** (client
  isolation), which stops fleet nodes from reaching the host even when the host
  is configured perfectly. A **phone hotspot** is the reliable workaround.

### Ops
- **The operator starts/stops the server manually** (`start-jarvis.cmd`) and
  prefers it **not left running**. Audio defaults to **muted** (`audio_pref.json`)
  because agent TTS speaking unprompted was unwanted; there's a 🔊 header control.
- **Screenshots of the dashboard time out** (heavy canvas animation) — verify UI
  by inspecting the DOM via JS instead. It's more rigorous anyway.

---

## 6. State files (gitignored — these ARE your data)

`.env` · `credentials.json` · `token.json` · `auth.json` · `fleet_token.txt` ·
`pair_code.txt` · `node_id.txt` · `model_pref.json` · `audio_pref.json` ·
`notes.json` · `operator_memory.json` · `productivity.json` · `team_memory.json` ·
`audit.log` · `operators.json` · `decisions.json` · `billing.json` ·
`web3_config.json` · `governance.json` · `treasury.json` · `marketplace.json` ·
`web3_analytics.json` · `waitlist.jsonl` ·
`.update/` (among others `links.json`, `watch.json`, `scout.json`, `skills/`)

They are excluded from git deliberately (secrets + personal data). **Back them up
separately** — see `MIGRATION.md`.

---

## 7. Where to pick up next

- **Phase 6 remaining:** live token market data (needs a listing) and on-chain
  staking (needs contracts).
- **Web3 optional slots:** `explorer_api_key` unlocks real transaction history;
  `walletconnect_project_id` would add mobile QR pairing (needs their SDK —
  deliberately not bundled; EIP-6963 already covers desktop wallets).
- **Website:** GitHub Pages deploys `docs/` automatically on every push.
