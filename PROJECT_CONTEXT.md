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
skydata.py         v11.1: the one door to weather, air and model runs (NOAA, ECMWF, NASA, airports)
unzstd.py          own reader for Zstandard and Blosc pieces
futures.py         v11.1: 82 FUTURES
weather.py         the weather now, from skydata.py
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
ios/               v11: the native iPhone app as source (Swift, no packages), tools/real_iphone.py = its test on simulated iPhones
pairing.py, phonecard.py  v10.7: one scan connects a phone; its battery, and ringing it. static/pair.* = the page behind the code.
- `together.py`, `tray.py`: ALL DEVICES, SHARED TASKS, RUN IT ON MY PC (static/together.js, farhands.js); pages, texts and files between phone and PC
- `devdrive.py`, `drv_*.py`, `devicesafe.py`, `devspeak.py`, `pcscreens.py` (v10.9): drivers for screens, televisions, speakers and printers in one shape, what an order does, orders by name, this PC's own monitors and sound (static/devcontrols.js draws the buttons everywhere). `hearsout.py`: a refusal is always heard. `rights.tool_ok`: the one door every tool of every agent passes
- `adsbgate.py`, `tracks.py`, `movement.py` (v11): the one door to adsb.lol with its daily allowance, kept tracks, patterns and replay
- `skywindow.py`: SKY WINDOW, the sky over the operator's place (own astronomy and orbits, stdlib only); static/skywindow.js draws it on the dashboard and in the phone's page, where the phone's sensors turn it
- `voicepower.py`, `netpower.py`, `aiwake.py` (v11.2): the microphone, the local network and the AI as switches in the dashboard; `static/switches.js`
- `dayfilm.py` (v11.1): DAY FILM, the script of a short film from real records; `static/dayfilm.js` draws, plays, sounds and saves it. Traps: Chrome's recorder writes a WebM without its length (`withLength` adds it); a hidden tab gets no pictures, so saving waits there; a font set on a visible canvas restyles the page, so it paints off the page first; India's clocks stand half an hour apart from whole hours since 1970, so "was BUCS running" is counted in quarters
- `tactical.py`, `tripwires.py` (v11): what changed and what matters, and plans whose assumptions are watched
- `intelligence.py` with `proof.py`, `odds.py`, `trackrecord.py`, `premortem.py`, `normal.py`, `finder.py` (v11): seven powers, one section
- `smartgear.py`, `healthlink.py` (v11): the catalogue of new smart devices, live readings, the private health store, GLANCE
- `dumbthings.py`, `drv_ir.py`, `ircodes.py`, `powersense.py`, `labels.py` (v11): infrared remotes, what a plug's power tells, labels, chores, meters
- `webpush.py` (v11): alerts to the web app while it is closed. `pairing.py` also takes a number of eight digits
