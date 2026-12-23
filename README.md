<div align="center">

<img src="docs/assets/readme/banner.svg" alt="BUCS · Unified Command System" width="100%">

### Talk. It clicks. Ten AI agents act, with your approval.

**Your own command center for the AI age: voice computer control, a team of agents that works in parallel, live world intelligence and a core that defends itself, on your PC, with any model.**

[![Release](https://img.shields.io/badge/release-v9.20.0-00d9ff?style=flat-square)](CHANGELOG.md)
[![Tests](https://github.com/saikiranthatikonda-coder/Avengers-Bobbiey-UCS/actions/workflows/tests.yml/badge.svg)](https://github.com/saikiranthatikonda-coder/Avengers-Bobbiey-UCS/actions/workflows/tests.yml)
![Platforms](https://img.shields.io/badge/Windows%20·%20macOS%20·%20Linux-0b2236?style=flat-square)
![Local-first](https://img.shields.io/badge/privacy-local--first-2bd46f?style=flat-square)
![Any model](https://img.shields.io/badge/models-Claude%20·%20OpenAI%20·%20Gemini%20·%20Ollama-7c6cff?style=flat-square)

[**🌐 Website**](https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/) · [**⬇️ Download**](https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/#get) · [**📖 All features**](FEATURES.md) · [**📝 Changelog**](CHANGELOG.md)

<img src="docs/assets/readme/dashboard.jpg" alt="The BUCS command dashboard" width="100%">

</div>

## ◉ New in v9.20: one face, and an Agent Army behind it

- **The orb is BUCS.** SIDEKICK's face is now the logo, the loading screen, the app icon and the floating window. It takes the colour of whichever agent is working.
- **A SIDEKICK window that feels alive.** It draws 60 times a second, its eyes follow your pointer across the whole screen, and you can throw it: it glides and bounces off the edges.
- **SIDEKICK CORE.** A new dashboard section: talk, type or tap an agent, and see who took the request.
- **SCAN EVERYTHING.** One press, or "scan everything", reads every section and lists what needs you, most important first, each with a command you can press. Nothing runs until you do.
- **Maps that load.** Map libraries now ship with BUCS, a slow satellite tile no longer hides a map, and maps refit when you zoom.
- **AGENT ARMY.** Ten agents, each with its own colour and badge; the one at work opens up to show its task. Start with a name ("doom, are we under attack?") and that agent answers.

<p align="center"><img src="docs/assets/readme/core.jpg" alt="SIDEKICK CORE: one face in the middle of ten agents, with HAWKEYE answering a question" width="72%"></p>

## ⧉ New in v9.19: SIDEKICK, and conversations that finish the job

<img src="docs/assets/readme/sidekick.png" alt="SIDEKICK: the floating orb with your words, its reply, a live voice wave and icon buttons" width="420">

- **SIDEKICK.** Press **⧉ SIDEKICK** or say "open sidekick": a small window stays on top of every app. Talk to it and it uses the mouse and keyboard while you watch. Correct it as it works ("no, the other one"), or say "pause", "continue" or "stop".
- **Agents finish the job.** They remember the conversation, search the web, read public pages, use your live sections, files and devices, and carry a request with several steps through to the end (with the Claude brain).
- **Real turn-taking.** BUCS waits while you think, joins a sentence you paused in, never starts talking while you speak, stops at normal speaking volume when you interrupt, and ignores its own voice.
- **You stay in charge.** Sending needs a yes. Payments, deletes and credentials need a click. Anything it does after reading outside text needs your yes, so a web page can never make it act.

## 🛰 New in v9.18: Google 3D Earth, GPS-first location

- **Google 3D Earth.** The Global Activity Map gains a 🛰 GOOGLE 3D mode: Google's photorealistic 3D cities (the same 3D data Google Earth uses) with your own free Google Cloud key, set up in one card. Without a key, the keyless 🌍 EARTH, TODAY (NASA's pass from today) and ◉ LIVE (newest weather-satellite frame, radar, nearby webcams) modes work as before.
- **👁 Street View** at any spot on the map, and **📍 Locate me**: your device's own GPS position, drawn on whichever map is showing.
- **GPS first.** The dashboard shows where the device opening it actually is. That fix also feeds the agents, weather, Horizon and disaster alerts. Choose a place yourself (Travel Mode or the weather card) and it wins until you press **📍 USE MY GPS**.

## ◉ New in v9.17: Agent Mind, one location everywhere

- **Every agent knows the basics before it answers:** where you are and how that was set, which calendars and mailboxes are connected (events added in BUCS count too), which AI is answering, whether the microphone is really sending sound, and every section it can read, open or explain. They're told to answer the question first, with no unrelated filler.
- **AGENT MIND (new section).** See exactly what the team knows, plus a live trace of each request: which agent took it, which sections it read, and the measured time to first word and to done.
- **One location everywhere.** A place set on the weather card or in Travel Mode now moves the header, weather, Horizon, disaster alerts and the agents together, and every open screen updates straight away.
- **Muted-mic warning.** If Windows or the laptop's mic key has muted the microphone, BUCS says so instead of silently hearing nothing.

<p align="center"><img src="docs/assets/readme/mind.jpg" alt="AGENT MIND: what the agents know right now and a live trace of each request" width="88%"></p>

## ✦ New in v9.16: AI Lens and Routine Forge

- **AI LENS.** Every section has a ✦ LENS button. One click and VISION explains what that panel shows right now: in short, what stands out, and the next step if the panel suggests one. It uses only the panel's on-screen text; with no AI connected it lists the readings and warnings word for word. Also from Ctrl+K: `explain osint`.
- **ROUTINE FORGE.** Write a schedule the way you'd say it, e.g. `every weekday at 8am brief me` or `every 2 hours ask doom if anything new threatens me`. BUCS shows how it understood you before saving, then runs a sourced live briefing, an agent question or a Mission Swarm on time, and pushes the result to the ROUTINE INBOX. Routines never move the mouse or press keys.

<p align="center"><img src="docs/assets/readme/forge.jpg" alt="ROUTINE FORGE: plain-English schedules, a 24-hour timeline and the routine inbox" width="88%"></p>

<p align="center"><img src="docs/assets/readme/lens.jpg" alt="AI LENS explaining the Truth Engine panel from what it shows on screen" width="88%"></p>

## ⌘ New in v9.15: Command Nexus

Press **Ctrl+K** anywhere. One box reaches every one of 40+ sections by name, hands what you type to HYPERDRIVE, MISSION SWARM or MODEL ARENA, or asks any agent (`@widow …`) and shows the answer right there. Empty, it opens on a live pulse read from BUCS's own API.

<p align="center"><img src="docs/assets/readme/nexus.jpg" alt="COMMAND NEXUS: Ctrl+K palette with a live pulse and the flagship sections" width="72%"></p>

## ⚡ New in v9.14: AI at the speed of thought

<img src="docs/assets/readme/hyperdrive.jpg" alt="HYPERDRIVE: voice computer control with a countdown before anything that submits" width="100%">

<table>
<tr>
<td width="33%" valign="top">

### ⚡ Hyperdrive
Talk, it clicks. "New tab then go to github.com" runs instantly with no AI wait; anything else becomes a fast, supervised Computer Use task. A countdown before sends, STOP always works.

</td>
<td width="33%" valign="top">

### 🚀 AI Frontier
The week's rising AI repos, the releases of the projects you watch, and trending models, each mapped to the BUCS section it powers. Pull a GGUF model into Ollama in one click.

</td>
<td width="33%" valign="top">

### ⚔️ Model Arena
One prompt to every model you have, side by side, with measured speed. You pick the winner; your own scoreboard decides which AI you trust.

</td>
</tr>
</table>

<img src="docs/assets/readme/frontier.jpg" alt="AI FRONTIER: rising AI repositories, releases and trending models" width="100%">

## ✨ What it does

<table>
<tr>
<td width="33%" valign="top">

### 🐝 Mission Swarm
Give the team one goal. Specialists read their live data in parallel and VISION merges one answer with a source on every fact.

</td>
<td width="33%" valign="top">

### 🌅 Horizon
Your next 24 hours: your agenda laid over the hourly forecast and air quality, with the clashes flagged.

</td>
<td width="33%" valign="top">

### ✅ Truth Engine
Every live feed graded fresh, aging, stale or down, with your PC's clock checked. One score, arithmetic shown.

</td>
</tr>
</table>

<table>
<tr>
<td width="33%" valign="top">

### 🧠 Ten AI agents
JARVIS, DOOM, BOB and seven more. Talk to them by voice; they see every panel and act only with your approval.

</td>
<td width="33%" valign="top">

### 🌍 Live Earth
A 3D globe with real terrain, live satellite and radar, and GPS tracking that follows you while you travel.

</td>
<td width="33%" valign="top">

### 🛰️ OSINT theatre
Military air activity, news surges, a country risk index and undersea cables at risk, all from open sources.

</td>
</tr>
<tr>
<td valign="top">

### 🧭 Incidents & zones
Separate feeds joined into incidents with their evidence. Draw zones around the places you care about.

</td>
<td valign="top">

### 🛡️ DOOM security
Intrusion watch, code-tamper detection, a prompt-injection shield and one honest DEFCON level.

</td>
<td valign="top">

### 🔌 Device mesh
Cameras, sensors, smart home, computers and Bluetooth/USB boards, grouped by what they do and watched live.

</td>
</tr>
<tr>
<td valign="top">

### 🔗 Sign in once
Google, Outlook, GitHub, Bluesky, Mastodon or any calendar link. Every agent hears when your agenda changes.

</td>
<td valign="top">

### ⏪ Time Machine
Seven days of everything the dashboard saw, kept on your PC. Ask "what happened overnight?"

</td>
<td valign="top">

### 🎙️ Daily brief
A spoken morning and evening briefing from the whole dashboard, plus your flights tracked live.

</td>
</tr>
</table>

## 📸 A look inside

<table>
<tr>
<td width="50%"><img src="docs/assets/readme/earth.jpg" alt="EARTH globe mode"><br><sub><b>🌍 EARTH</b>: 3D globe with live layers</sub></td>
<td width="50%"><img src="docs/assets/readme/osint.jpg" alt="OSINT theatre"><br><sub><b>🛰️ OSINT</b>: military air, cables, news pulse</sub></td>
</tr>
<tr>
<td><img src="docs/assets/readme/truth.jpg" alt="Truth Engine"><br><sub><b>✅ Truth Engine</b>: every live feed graded, clock checked</sub></td>
<td><img src="docs/assets/readme/hyperdrive.jpg" alt="Hyperdrive"><br><sub><b>⚡ Hyperdrive</b>: instant voice commands with a safety countdown</sub></td>
</tr>
<tr>
<td><img src="docs/assets/readme/regions.jpg" alt="India and Telangana live grids"><br><sub><b>🗺️ India · Telangana</b>: live weather and air quality as 3D data</sub></td>
<td><img src="docs/assets/readme/disaster.jpg" alt="Disaster tracking map"><br><sub><b>🌪️ Disaster tracking</b>: quakes, storms and official alerts in real time</sub></td>
</tr>
</table>

## 🚀 Quick start

```bash
git clone https://github.com/saikiranthatikonda-coder/Avengers-Bobbiey-UCS.git
cd Avengers-Bobbiey-UCS
./start-jarvis.sh        # Windows: start-jarvis.cmd
```

The first launch sets itself up, then opens **http://127.0.0.1:8765**. Or grab the installer from the [website](https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/#get).

> 💡 On Windows, unzip to a short folder such as `C:\BUCS`.

## 🔒 Private by design

| | |
|---|---|
| 🏠 **Local-first** | Runs on `127.0.0.1`. Camera, voice, location and your data stay on your machine. |
| 🧾 **Honest data** | Every number names its source and time. If a feed is down, BUCS says so, never fakes it. |
| ✋ **You approve** | Agents propose; risky actions wait for you. Self-written code is scanned by DOOM first. |
| 🔐 **Signed updates** | Releases are signed and verified before they install. |

<div align="center">

<sub>Built with Python · FastAPI · MapLibre · Ollama / Claude · faster-whisper</sub><br>
<sub>Made in Hyderabad, India, by <b>Bobbiey</b></sub>

</div>
