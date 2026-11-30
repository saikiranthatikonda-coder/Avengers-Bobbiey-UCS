<div align="center">

# ◆ BUCS · Avengers × Bobbiey Unified Command System
### A real-world JARVIS that runs on your own computer

**Ten AI agents, live world maps, voice control, cyber defence and computer use in one cinematic, local-first command center. Your data stays on your machine.**

[![Website](https://img.shields.io/badge/▶_WEBSITE-GitHub_Pages-00d9ff?style=for-the-badge)](https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/)
[![Release](https://img.shields.io/badge/release-v9.3.0-50fa7b?style=for-the-badge)](CHANGELOG.md)
[![Platform](https://img.shields.io/badge/platform-Windows_·_macOS_·_Linux-8b7cf8?style=for-the-badge)]()

`Python` · `FastAPI` · `WebSockets` · `MapLibre GL` · `Ollama / Claude` · `faster-whisper` · `d3`

</div>

---

## 🌐 Website & download

- **Website:** **https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/**. It is hosted on GitHub Pages and deployed from [`docs/`](docs/) on every push. It is the only official site.
- **Download:** the website's **Download BUCS** button serves the latest signed release (`docs/releases/bucs-latest.zip`). The install guide is [`docs/BUCS-Install-Guide.pdf`](docs/BUCS-Install-Guide.pdf). Native installers are built by CI (`.github/workflows/desktop.yml`).
- **The command center runs locally** at `http://127.0.0.1:8765`. Nothing about you is sent to us.

---

## ⚡ What's inside (v9.3)

### 🧠 Ten AI agents
| Agent | Role | Wake word |
|---|---|---|
| **JARVIS** | Primary interface, engineering agent | "Hey Jarvis" |
| **CAPTAIN** | Schedules and briefings | "Hey Cap" |
| **STARK** | System automation | "Hey Stark" |
| **BLACK WIDOW** | Research and intel | "Hey Widow" |
| **HAWKEYE** | Vitals monitor | "Hey Hawkeye" |
| **HULK** | Heavy compute | "Hey Hulk" |
| **THOR** | Announcements | "Hey Thor" |
| **VISION** | Synthesizer | "Hey Vision" |
| **DOOM** | Cyber defence and global awareness | "Doom …" |
| **BOB** | Supreme orchestrator (Bobbiey's counterpart). Oversees the team, the self-development loop and DOOM's verdicts. The only agent that may sign off a system-level change, and only together with your approval. | "Hey Bob" · "Bobbiey …" |

- **Shared commander memory:** "remember that…" is shared by every agent.
- **Agents see the dashboard:** every agent can read every panel live, and can drive the dashboard by voice.
- **Custom agents** can be added. Any agent can be muted.

### 🌍 Live maps
- **Global Activity Map:**
  - **🌍 EARTH** (new in v9.0): a Google-Earth-style 3D globe with atmosphere, real terrain, labels and 3D buildings up close.
  - **Other modes:** 2D TACTICAL, 3D GLOBE and ORBITAL, plus satellite SATELLITE · HYBRID · 3D TERRAIN · 3D CITY · NIGHT · TODAY · TOPO · DARK · ◉ LIVE. ◉ LIVE is the newest geostationary frame plus rain radar and nearby webcams, each with its capture time.
  - A **🌐 GLOBE / FLAT** switch for every satellite mode.
  - **Live layers:** earthquakes, GDACS alerts, natural events, volcanoes, weather alerts, internet outages, air traffic, satellites, space weather and day/night.
- **◉ LIVE TRACK ME** (new in v9.0): real-time tracking of your own position on any map, from the browser's high-accuracy location (GPS where available).
  - A position dot that glides smoothly between fixes, with heading cone, accuracy circle and trail.
  - **FOLLOW** keeps you centred. **NAV VIEW** is a heading-up 3D view for travelling.
  - Live speed, heading, accuracy, altitude and distance.
  - It keeps the screen awake during a journey where the browser allows it.
  - **Your position never leaves the browser tab.**
- **India and Telangana maps:** satellite maps with all imagery modes, the official boundaries (36 states/UTs, 33 districts) and live weather and air quality (Open-Meteo / CAMS) at every state and district.
  - A live choropleth: temperature, rain, air, wind or alerts.
  - **▲ 3D DATA** towers whose height is the live reading.
  - Search, NDMA/USGS/GDACS/EONET alerts inside each border, aircraft overhead and a fly-through tour.
- **Disaster Response:** a real-time tracking map with storm and cyclone tracks, a heatmap, time windows, follow-new-events, near-me radius and the official NDMA SACHET alerts for India.

### 🧭 Intelligence layer (new in v9.3)
- **Correlation Engine:** explicit rules join separate feeds into **incidents**, each listing its evidence and an honest confidence. For example, an M6+ quake near submarine cables plus an outage in that country, or conflict headlines plus an outage or severe hazard. Matching on country alone is marked LOW confidence and "link not confirmed".
- **Watch Zones:** draw circles around home, office or family. Hazards, dangerous weather (thresholds shown), military aircraft emergencies and incidents inside a zone alert you once. With LIVE TRACK, "you entered / left Home" is worked out in your browser.
- **Time Machine:** a 7-day local record of everything the dashboard saw: a timeline per channel, metric sparklines, replay of any hour, and "what happened overnight?".
- **Situation Brief:** one brief built from the whole dashboard, spoken at your morning and evening times (08:00 / 20:00 by default) and printable to PDF. Every section names its source; empty sections are left out.
- **My Trips:** flight numbers found in your connected calendar and mail (known airlines, travel wording only), tracked live by callsign on adsb.lol and shown on EARTH.
- **Camera motion watch:** arm any IP camera in the Device Mesh. Motion is detected locally by pixel change and frames are saved on this PC. If you're away, DOOM raises an alert. No face recognition.

### 🛰️ OSINT Theatre (new in v9.2)
World Monitor-class open-source intelligence. Only free, keyless sources are used, each verified live before it was added:
- **Military air:** military aircraft broadcasting ADS-B (adsb.lol), grouped by theatre (Europe, Middle East, Indo-Pacific…) and role (tanker, ISR, AWACS, transport, fighter, helicopter, trainer, VIP). Emergency squawks are flagged. Many military flights don't broadcast, so absence proves nothing; the panel says so.
- **News pulse:** five topics from GDELT (conflict, protest, cyber, disaster, energy), with the latest headlines and a **SURGE** ratio (last 6 h coverage ÷ 3-day average). It also counts **hotspots**: countries named in the headlines.
- **Country risk index:** an indicative 0–100 score per country, built only from these live signals plus BUCS's disaster and internet-outage feeds. Every factor is shown, and it is labelled as indicative, not an official rating.
- **Submarine cables** (TeleGeography) on the map. **Cables at risk** flags any M6+ quake or high-severity disaster within 250 km of a cable route.
- **Live news TV** (Al Jazeera, DW, France 24, Sky, WION, NDTV, ABC AU, Bloomberg, euronews) in YouTube's privacy-enhanced player. Nothing plays until you click.
- The feeds are polled only while the panel is on screen or an agent asks. DOOM answers "give me an intel brief".

### 🔌 Device Mesh (new in v9.2)
Everything connected, grouped by what it does: **SEE · SENSE · CONTROL · COMPUTE · MOBILE · NETWORK · THIS PC**.
- **IP cameras:** add one by snapshot or MJPEG URL; private-LAN addresses only, and the password stays in BUCS. **ONVIF discovery** finds cameras on the network. Cameras feed a **live camera wall**.
- **Through the browser:** this PC's cameras and microphones, **Bluetooth LE sensors** (heart rate, battery, temperature), **USB serial boards** (Arduino, ESP32: a live line monitor) and **gamepads**. Each uses the browser's own device picker.
- **Already-connected things appear automatically:** smart-home devices, fleet computers, the phone line, devices found on the LAN, and this PC's disks, battery and peripherals.
- **Mesh pulse:** online, offline and new-device events go to the dashboard and to every agent. Ask "is anything offline?".

### 🛡️ DOOM: privacy and cyber defence
- **DOOM SENTINEL:**
  - **Intrusion watch:** every refused request is recorded live, with burst alerts.
  - **Code-integrity tamper detection** on BUCS's own code.
  - A **prompt-injection shield** on everything the agents read.
  - **DEFCON** 5 to 1, with every reason listed.
- **Cyber analyst:** dependency CVEs (OSV), the CISA KEV cross-check, secrets in git, network exposure, firewall and Defender status, configuration checks.
- **Privacy Shield:**
  - Every host BUCS is talking to, live and labelled.
  - Private files are checked against git's ignore rules.
  - Where AI prompts go (local or cloud).
  - A privacy score.
- **Self-development guard:** the agents propose improvements to BUCS. **DOOM scans** every line, **BOB signs**, and **you approve**. Nothing deploys without you.

### 🎙️ Voice, vision and control
- **Voice:**
  - Wake words per agent and ChatGPT-style dictation (multilingual).
  - Conversation ON/OFF and hands-free modes.
  - Spoken replies.
  - Dashboard control by voice: "switch the map to earth", "track my location live", "show air quality on the India map", "Doom, what's our DEFCON?", "connect my Outlook", "what changed in my agenda?".
- **Computer Use:** agents can operate apps on your PC under your supervision.
- **Phone agent:** calls are made and taken under your rules.
- **Vision:** motion-based presence detection and multiple cameras. **No face recognition, ever.**

### 📊 Operations
- **🔗 Connections Hub** (new in v9.1): **sign in once** and BUCS keeps everything up to date in the background (every 5 minutes, read-only).
  - **Accounts:** Google (Calendar, Gmail, Tasks), Microsoft 365 / Outlook (calendar, mail, To Do), GitHub notifications, Bluesky, Mastodon, and **any calendar by its ICS link** (iCloud, Outlook.com, Zoho, Proton, school or work calendars).
  - New, moved and cancelled meetings and new mail land in an **agenda change feed**, and **every agent is told once**.
  - Ask "what changed in my agenda?".
  - The hub says plainly which platforms can't be connected and why (X, Instagram/Facebook, WhatsApp, LinkedIn).
- **Live telemetry** (CPU, memory, disk, network, processes) over WebSockets, with forecasting.
- **Calendar, Gmail and Tasks** (Google, read-only).
- **Threat intelligence**, the news feed and JARVIS Insights.
- **Fleet view:** see every machine you own in one place ([`FLEET.md`](FLEET.md)).
- **Security and audit:** remote access with a password and API tokens, commander/observer roles, and an append-only audit trail.
- **Optional, modular Web3 panel.** It is off by default and nothing depends on it.

> **Honesty rule:** every live number names its source and fetch time. When a feed is down, BUCS says so; it never shows simulated data as real. Archival satellite imagery is always labelled as archival.

---

## 🚀 Quick start (from source)

> Requires **Python 3.10+**. The first launch creates a virtual environment and installs dependencies (~1–2 min).

**Windows**
```powershell
git clone https://github.com/saikiranthatikonda-coder/Avengers-Bobbiey-UCS.git
cd Avengers-Bobbiey-UCS
.\start-jarvis.cmd
```

**macOS / Linux**
```bash
git clone https://github.com/saikiranthatikonda-coder/Avengers-Bobbiey-UCS.git
cd Avengers-Bobbiey-UCS
chmod +x start-jarvis.sh && ./start-jarvis.sh
```

The dashboard opens at **http://127.0.0.1:8765**. Stop it with **Ctrl+C**.

> **Tip (Windows):** unzip BUCS somewhere with a short path, such as `C:\BUCS`. Some Python packages have very deep file paths, and Windows without long-path support can't install them in deeply nested folders. Activation uses your install ID. There is one plan, paid over UPI: **₹149 for 1 month** or **₹1,499 for 12 months**; see the website.

---

## ⚙️ Configuration

The launcher copies `.env.example` to `.env`. Everything is optional:

| Variable | Purpose | Default |
|---|---|---|
| `NEWSAPI_KEY` | World news feed ([newsapi.org](https://newsapi.org/register)) | empty: no news (never mocked) |
| `JARVIS_TTS` | Spoken replies | `1` |
| `JARVIS_VOICE` | Wake-word listening (mic + optional voice packages) | `0` |
| `JARVIS_WHISPER_MODEL` | Speech-to-text model | `small` |
| `LOCAL_LLM_URL` / `LOCAL_LLM_MODEL` | Ollama / OpenAI-compatible brain | `http://127.0.0.1:11434/v1` / auto |
| `CLAUDE_BIN` | Claude CLI as the brain | `claude` |

<details>
<summary><b>🤖 Fully offline AI with Ollama</b></summary>

Install [Ollama](https://ollama.com), then run `ollama pull llama3.2` and `ollama serve`. Pick the model in the dashboard's **MODEL** row. With a local brain, the Privacy Shield shows "AI prompts stay on this machine".
</details>

<details>
<summary><b>🔗 One-click sign-in for everyone (owner setup, once)</b></summary>

Microsoft 365 and GitHub sign-in use a **public app ID**: it identifies BUCS, is not a secret, and the user still approves on Microsoft's or GitHub's own page. Register each once and put the IDs in [`connectors_public.json`](connectors_public.json); the steps are inside the file. A Google Desktop OAuth client can ship there too, so users never handle `credentials.json`. Note that Gmail read access needs Google's app verification before more than 100 people can sign in. Bluesky, Mastodon and ICS calendars need no setup at all.
</details>

<details>
<summary><b>📅 Google Calendar + Gmail + Tasks</b></summary>

1. Create a Google Cloud project and enable the Calendar, Gmail and Tasks APIs.
2. Create a Desktop OAuth client and save its JSON as `credentials.json` in the project root.
3. Click **G** next to AGENDA and approve once (read-only).

`credentials.json` and `token.json` are git-ignored.
</details>

---

## 🏗️ Architecture

```
Browser HUD (static/: index.html · app.js · globalmap.js · immersivemap.js · regionmap.js · livetrack.js · …)
   │  WebSocket /ws          REST /api/*
   ▼
FastAPI · main.py (loopback-only by default; auth_gate · origin_guard · licence_gate)
   ├─ agents.py · brain.py · local_brain.py · orchestrator.py · intents.py · voice.py · tts.py
   ├─ dashboard_context.py   live panel facts for the agents (injection-shielded)
   ├─ globalmap*.py · regionmap.py · disaster.py · openintel.py      live maps & feeds
   ├─ osint.py · devicemesh.py                                       OSINT theatre · device mesh
   ├─ correlate.py · zones.py · timemachine.py · brief.py · trips.py  intelligence layer
   ├─ secagent.py · privacyshield.py · doomgate.py · doomsentinel.py  DOOM's defences
   ├─ evolution*.py · devagent.py                                    supervised self-development
   ├─ connectors.py · google_sync.py · agenda.py                   Connections Hub · agenda change feed
   ├─ computeruse*.py · phone.py · devices.py · fleet.py · auth.py · audit.py
   └─ routines.py           scheduler
```

Details are in [`ARCHITECTURE.md`](ARCHITECTURE.md), and every release is in [`CHANGELOG.md`](CHANGELOG.md).

---

## 🔒 Security & privacy

- **Local-first:** telemetry, camera, voice and your live position are processed on your device.
- **Secure by default:** the server binds `127.0.0.1`. Remote access is off until you set a password, then needs a login or token. Cross-site and DNS-rebinding requests are refused, and DOOM records every refusal.
- **Signed updates:** releases are signed on the owner's machine only (`updater.verify_manifest`).
- **No secrets in git:** `.env`, credentials, tokens, licences, memory files and the `.update/` state are git-ignored. The cyber analyst checks this continuously.
- **Dependencies:** pinned versions, monitored against OSV and CISA KEV (CDN libraries too, e.g. MapLibre GL 6.4.1).

---

## 🧪 Tests

```bash
python -m unittest discover -s tests
```
The tests run in an isolated copy of the app and never touch real devices, phones or the desktop.

---

## 👤 Founder

Built end to end by **Bobbiey** in Hyderabad, India. The mission: move people from passive screens to active command systems they own.

<div align="center">

**◆ BUCS** · [Website](https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/) · [Changelog](CHANGELOG.md)

</div>
