# BUCS · full feature guide

> The [README](README.md) is the short tour. This page lists everything, with the data source behind each feature.

## Everything inside BUCS

### 🤝 HOMOSAPIEN × SUPER INTELLIGENCE (new in v10)
One command centre around SIDEKICK's face: six senses, the conversation, running work, and what waits for your yes.

| Sense | What it does | Engine |
|---|---|---|
| **LISTEN** | Knows a voice from a door, a fan or a keyboard, and writes down what you say. Nothing leaves the computer | Silero VAD + Whisper (`ears.py`, `voice.py`) |
| **SEE** | With the SCREEN switch on it reads the window in front and notices error messages; ask "what's on my screen?". With CAMERA on it names 80 kinds of things. Drop in a photo, a document or a scanned PDF and ask about it. Pictures are never stored, private windows are never read, card numbers and keys are blacked out | PaddleOCR PP-OCRv6 in 50 languages, YOLOX or your own YOLO `.onnx` file (`eyes.py`) |
| **THINK** | Claude is already on the line, so the first word comes sooner; Ollama answers without the internet | `hotline.py`, `llm_local.py` |
| **SPEAK** | A natural voice made on your computer, or on your own CosyVoice server. If it is slow or away, the system voice speaks | Piper as an add-on, CosyVoice by address, best with a graphics card (`mouth.py`) |
| **ACT** | Presses the real buttons and fills the real fields of Windows programs in thousandths of a second: "type hello in the search box, tick Newsletter, then press Save". Works in web pages in a browser window of its own, so your mouse stays free: "use the browser to find …" | Windows UI Automation (`reflex.py`), Playwright MCP (`webhands.py`); programs that don't say what is on them, and macOS and Linux, use pictures (COMPUTER USE) |
| **EVERY PROGRAM BY NAME** | "Open Word", "launch VS Code", "switch to Excel", "open my downloads": every program of this computer by the name you'd say, in front of you also while you type elsewhere. Several fit: BUCS asks which one. None fits: it says so. After "open …" the matching programs appear while you type, in the command bar, SIDEKICK CORE, HYPERDRIVE and Ctrl+K | The Start menu (Windows) or the Applications folders (macOS), read on this computer and kept there (`programs.py`, `frontwin.py`) |
| **HOME** | "Turn off the kitchen lights", "dim the lamp to 30 percent", "which lights are on?", "is the back door locked?": live, without an AI or the internet. Unlocking, doors, garages, sirens, scripts and automations ask first | Home Assistant over its WebSocket (`homelink.py`); add it under DEVICES |

- **Honest senses:** each shows whether it is on, what it is made of and its measured time. CHECK tests it for real, here and now. Ask "what can you do right now?" or "are you listening?" and you get the same facts.
- **EMERGENCY STOP** ends speech, answers, screen and browser tasks, agent missions and AI CORE runs at once. PAUSE and INTERRUPT are next to it.
- **ADD-ONS:** each optional part with its maker, licence and size. ADD fetches a fixed version and refuses a file whose checksum differs; REMOVE deletes exactly that part. Nothing downloads by itself.
  | Part | Size | Licence |
  |---|---|---|
  | Listening (Whisper, Silero) | 85 MB, plus the speech model of about 480 MB on first use | MIT |
  | Read text, fast · accurate (PaddleOCR) | 6 · 31 MB | Apache-2.0 |
  | Open PDF files (PDFium) | 4 MB | BSD / Apache-2.0 |
  | See objects (YOLOX) | 20 MB | Apache-2.0 |
  | Piper voices · British, American, Telugu | 36 MB · 63, 64, 77 MB | GPL-3.0, a separate program · CC BY-SA, public domain |
  | Browser hands (Playwright MCP) | 19 MB, needs Node.js 20 | Apache-2.0 |
- **Live line:** the data of every section arrives over one open connection and is pushed when it changes.
- **Tested with the real programs** on Windows, macOS and Linux: [the latest run](https://github.com/saikiranthatikonda-coder/Avengers-Bobbiey-UCS/actions/workflows/integrations.yml) lists every result with its measured time.

### 🛰 Movement, tactics, extraordinary intelligence, every device (new in v11)
| Section | What it does | Data / engine |
|---|---|---|
| **MOVEMENT PATTERNS** | Replays the aircraft tracks BUCS has kept, up to 24 hours, and points out possible holding patterns, orbits and turn-backs with their numbers. Worldwide it keeps military aircraft; around your place all of them, but only while SURROUNDINGS RADAR is open, and only there it can see a holding pattern. Storm paths, satellites over your place, ships in the northern Baltic. Lines onward are estimates with their measured error. MY CAMERA and MY RHYTHM are off until you switch them on | adsb.lol, NASA EONET, CelesTrak or AMSAT, Fintraffic (`movement.py`, `tracks.py`, `adsbgate.py`) |
| **SKY WINDOW** | The sky over your place, computed here: Sun, Moon with its phase, Mercury to Saturn, 115 bright stars, 17 constellations, the satellites and aircraft that BUCS already holds. A slider runs through the night, TONIGHT says what is worth a look and when, with the next possible pass of the ISS. On a phone the picture turns with the phone (https; direction only as good as its compass, often 10 degrees or more off, with LINE UP to correct it). Only the commander sees it | own calculation on this PC, orbits from CelesTrak or AMSAT (`skywindow.py`). Clouds are named only when a forecast is there |
| **DAY FILM** (v11.1) | Your day, yesterday, seven days or your year with BUCS as a film of 30 to 45 seconds with its own computed sound, 16:9 or 9:16. Every number is a count of real records, and the list under the film says where each came from. Too few records: no film, and it says so. No words, names or places until you press SHOW WORDS; private lines never. SAVE VIDEO and SAVE PICTURE are made by your browser, nothing is uploaded. Say "show me the film of my day" | Audit trail, engine, Time Machine, the calendar inside BUCS, productivity, track record, weather (`dayfilm.py`, `static/dayfilm.js`) |
| **TACTICAL ANALYSIS** | What changed since you last looked, what matters, your options, your next moves. Every rank shows its sum. Works without an AI; a silent source is named | 14 sources of your other sections (`tactical.py`, `correlate.py`) |
| **TRIPWIRES** | A plan becomes a list of what it rests on. Armed, code watches it and speaks up once when something no longer holds, and once when it holds again | time, weather, air, hazards, agenda, connection, devices (`tripwires.py`) |
| **PROOF MODE** | Every sentence keeps its source or is struck out | plain comparison of figures, names, quotes and words (`proof.py`) |
| **ODDS** | How many of up to 82 runs of two weather models meet up to three conditions at once | ECMWF 51 runs, NOAA GEFS 31, through dynamical.org (`odds.py`). Free for business use too |
| **MICROPHONE, NETWORK and AI switches** (v11.2) | Talking to BUCS, opening it to televisions and other computers, and connecting an AI are one press each on a new computer: no settings file, no restart | `voicepower.py`, `netpower.py`, `aiwake.py` |
| **82 FUTURES** (v11.1) | All 82 runs of two weather centres drawn as lines over the next two days. Pick a walk, a run, a ride, eating outside, laundry, a drone or the stars: BUCS counts in how many futures it works, names what ends the others, and gives the three best times. Set your own limits; see how your appointments fare | ECMWF 51 runs, NOAA GEFS 31 (`futures.py`) |
| **TRACK RECORD** | Dated predictions with a score from 20 settled ones on; weather ones settle themselves | `trackrecord.py` |
| **DAY PREMORTEM** | Takes one thing out of your day and shows what falls with it. Travel times it doesn't know are asked for, never guessed | your calendar (`premortem.py`) |
| **PERSONAL NORMAL** | What is usual for you on this weekday at this hour. Off by default, 120 days, and you can delete it at any time | this PC (`normal.py`) |
| **FIND ANYTHING** | Searches folders you pick, and names the page. PDF files need the add-on "Open PDF files". Files whose name says password, key, passport or similar are skipped, and lines that look like a password are hidden; a list with an ordinary name can slip through | an index on this PC (`finder.py`) |
| **RIVAL EXPLANATIONS** | Several reasons, what speaks against each, and the check that would tell them apart | your facts; an AI may propose, code counts (`intelligence.py`) |
| **SMART DEVICES** | 73 kinds of rings, watches, bands, headsets, glasses, speakers, scales, homes and cars, with the way to connect 65 of them and the reason why BUCS can't connect the other 8. Live readings of sensors with the standard Bluetooth health services | mostly the pages of the maker or of the standard, linked in most entries; 15 entries stand on what users report, and say so (`smartgear.py`, `healthlink.py`) |
| **GLANCE** | Large, read-only cards for the browser of a headset or glasses, after your yes at the PC | `static/glance.*` |
| **EVERYDAY THINGS** | Old remotes through an infrared box, what a machine does by its power, labels and NFC tags, chores, meters, warranties | Broadlink, Tasmota, ESPHome or Home Assistant for infrared; Shelly, Tasmota or Home Assistant for power (`dumbthings.py`, `drv_ir.py`, `ircodes.py`, `powersense.py`, `labels.py`) |

Built from the published protocols and tested with imitated devices and made-up data, not with real ones.

### 🚀 Fewer questions, more hands, more connections (new in v10.4)
| Feature | What it does | Source |
|---|---|---|
| **AUTOPILOT** | One click, and ONE TASK or 30 MINUTES run without approvals. Payments and unlocking need PAY & UNLOCK too. Passwords, one-time codes and the system's own permission windows always stay yours. STOP ends it | `autopilot.py`; every skipped question is in the audit log |
| **Hands in every section** | "Go to the watchtower, press a page, type example.com and press enter": presses, types, chooses and switches inside any section and reports what happened | `dashhands.py`, `static/dashhands.js` |
| **More to click** | A row of actions under every section, and a menu on any figure: explain, ask, what's new, web search, say it, copy | `static/sectiontools.js` |
| **WATCHTOWER** | Watches a page, a price, a site and its certificate, GitHub releases, a feed, a topic or this PC. The first look only learns; a site is "down" after two failed looks | `watchtower.py`, the addresses you give |
| **SIGNAL SCOUT** | Any topic in the last 1, 7 or 30 days. Interest, freshness and the number of places make the score | Hacker News, GitHub, Google News, arXiv, dev.to, Lobsters, Mastodon, Stack Overflow, Hugging Face (`scout.py`) |
| **SKILL DECK** | Twelve skills and your own SKILL.md files | `skills/`, the open Agent Skills format (`skills.py`) |
| **136 apps and services** | Messages, automations, work, home and media, servers, reading, projects, games and health, money, MCP. Search, POPULAR and ten groups in the hub | `links.py`, `links_more.py`; keys stay on this PC |

<details><summary>All 136 apps and services</summary>

**Messages:** Telegram, ntfy, Discord, Slack, Microsoft Teams, Google Chat, Mattermost, Rocket.Chat, Matrix / Element, Gotify, Pushover, Zulip, E-mail to yourself, WhatsApp Business, Signal, Webex, LINE, Pushbullet, Bark, Apprise, Lark / Feishu, DingTalk, WeCom, Zoho Cliq.  
**Automations:** n8n, Zapier, Make, IFTTT, Node-RED, Any webhook, Power Automate, Pipedream, Activepieces, Windmill, Huginn, GitHub Actions, Jenkins.  
**Work:** Todoist, Notion, Trello, Linear, Asana, ClickUp, Vikunja, Jira, GitLab, GitHub with a token, Any mailbox (IMAP), Airtable, monday.com, Gitea / Forgejo, Sentry, PagerDuty, Cal.com, Calendly, HubSpot, Toggl Track, Clockify, Zendesk, Freshdesk, WooCommerce, Stripe, WordPress, OpenProject, Redmine, YouTrack, Azure DevOps.  
**Home and media:** Jellyfin, Plex, Immich, Paperless-ngx, Nextcloud, Frigate cameras, OctoPrint 3D printer, Emby, Kodi, Navidrome / Subsonic, Audiobookshelf, Tautulli, Trakt, Grocy, Mealie, Klipper / Moonraker, Traccar, Tibber.  
**Reading:** Miniflux, Raindrop.io, Any feed, Last.fm, WakaTime, Obsidian, Joplin, Memos, Readwise Reader, Zotero, BookStack, Outline, linkding, Karakeep (Hoarder).  
**Servers:** AdGuard Home, Pi-hole 6, Uptime Kuma, Grafana, Healthchecks, Portainer, Proxmox VE, Netdata, Prometheus, Zabbix, Gatus, UptimeRobot, Better Stack, Syncthing, Speedtest Tracker, Traefik, Tailscale, Vercel, Cloudflare, DigitalOcean, Hetzner Cloud.  
**Projects:** A GitHub project, An npm package, A PyPI package, A Docker image, Hugging Face.  
**Games and health:** Lichess, Chess.com, Steam, Codeforces, Intervals.icu, Hevy, Habitica.  
**Money:** Firefly III, YNAB, Splitwise.  
**Agents:** MCP server.  

Tried with the real service: ntfy, feeds, MCP, Chess.com, Lichess, Codeforces, npm, PyPI, Docker Hub, Hugging Face, Gatus, Grocy, Navidrome, Netdata, Prometheus and Bark. 41 more were asked with a wrong key and refused it as documented. The rest were tested against stand-ins built from their documentation, not with real accounts.
</details>

### 🤖 The Android app (new in v10.5)
| Feature | What it does | Data / engine |
|---|---|---|
| **EVERY SECTION, NATIVE** | 66 sections of the dashboard, drawn by the phone itself: figures, bars, lists, a map you can zoom, and the section's own buttons. OPEN THE FULL SECTION shows the complete one | `android/`, `mobilesections.py`: the PC says what a section consists of, so a new section appears without a new app |
| **TALK** | The phone's own speech recognition (on the phone where Android offers it) and voice; after a spoken answer it listens again. Without recognition the PC writes it down | Android, `/api/dictate` |
| **WITHOUT THE PC** | Phone status, weather and air here, headlines, earthquakes on a map, the phone's calendar, notes | NOAA, NASA, Google News, USGS; the question about weather names a box of about 100 km around you, the one about air a point within about 14 km |
| **ORDERS TO THE PHONE** | Torch, timer, alarm, call, message, way to a place, camera, any app, volume, settings, notes. A call or a message is prepared; you press the last button | `Orders.java`, no AI, no internet |
| **STAY CONNECTED** | Alerts and what waits for your yes as notifications, with YES and NO, while the app is closed. YES only on an unlocked phone. Off until you switch it on | `Stay.java` |
| **AI ON THIS PHONE** (v10.6) | Optional, one download of 0.5 to 2.6 GB for phones with 4 GB of memory or more. Explains, writes and translates without internet. It only talks and can be wrong | llama.cpp; Qwen 3.5 or Gemma 4 |
| **SIDEKICK IN EVERY APP** (v10.7) | A small living orb over every app of an Android phone: tap for its window, hold to talk, orders to phone and PC, YES and NO, moods and games. Off until you switch it on. |
| **ASK BUCS** (v10.7) | Mark or share a text in any app: explain, sum up, translate, reply, better words, and a scam check that shows the words it stands on. |
| **ONE SCAN** (v10.7) | CONNECT A PHONE in MOBILE COMMAND: one code, one press, over your own Tailscale network. Phone cards with battery, and RING IT. |
| **ALL DEVICES** (v10.8) | Every computer, phone, camera and smart device once, with battery, processor, memory, disk and the buttons that work for it. One question to all: "which device is low on battery?" | `together.py` |
| **SHARED TASKS** (v10.8) | What runs, what waits and what is done, on the PC and the phone, with who asked for it. STOP, YES and NO from either side | `together.py` |
| **RUN IT ON MY PC** (v10.8) | A section shows its buttons on the PC and presses them there. Needs FULL CONTROL; keys, rights and money stay at the PC | `dashhands.py` |
| **CONTINUE THERE** (v10.8) | Pages, texts, photos and files from phone to PC and back, up to 100 MB each. Nothing opens by itself | `tray.py` |
| **SCREENS AND PRINTERS** (v10.9) | Real controls for Samsung, LG, Sony, Android TV, Chromecast and DLNA screens, network printers and the monitors of this PC. Only what the device says it can do, each press waits for its answer, and BUCS asks before it matters. By button, by sentence, by agent | `devdrive.py`, `drv_*.py`, `pcscreens.py` |
| **WIDGET, TILE, SHARE** | Talk or see the day from the home screen, a tile beside Wi-Fi, "share" a text to BUCS | |

No tracking, no BUCS server in between. The only code of others inside is the engine of the optional AI: llama.cpp (MIT) and the C++ library of LLVM (Apache 2.0). Android 8 or newer. On an iPhone the web app does the job. The source of a native app is in `ios/`: GitHub builds it and uses it on simulated iPhones with iOS 18 and iOS 26. It is not in the App Store and cannot be installed as it is, that takes an Apple developer account that signs it.

### 📱 On your phone, by a word, with any model (new in v10.3)
| Feature | What it does | Data / engine |
|---|---|---|
| **SMALL ORDERS** | "Close it", "open it again", "go back", "full screen it", "refresh the news", "camera off", "zoom in", "press SCAN in the network section", "close Notepad": carried out at once, without an AI. "It" is what was opened last. A window BUCS didn't open is closed only after your yes; a weighty button too; an approval is never pressed for you | `acts.py`, `static/agentlink.js` |
| **LOOSE WORDS** | "Get rid of that map thing", "camera band karo": a small local model picks one of fifteen fixed orders, never anything else. Only with a model that is already in memory. Measured: 32 of 40 spoken orders right in 0.7 s (qwen2.5:1.5b), 34 of 40 in 1.7 s (granite4.2:3b) on 4 processors without a graphics card | `orders.py` |
| **MOBILE COMMAND** | BUCS as an app on your phone: talk by holding the orb, MISSION SWARM, live facts, COMPUTER USE and approvals, every section, STOP. Your PC does the work; the phone keeps no data | `mobile.py`, `static/mobile.*`; the way in is your access password and the free Tailscale app (or your own Wi-Fi, then without microphone and control) |
| **PHONES** | A phone asks, the same four digits show on both screens, you decide at the PC: FULL CONTROL, SEE AND ASK ONLY, or REFUSE. REMOVE locks it out at once | `mobile.py`, `auth.py` |
| **MODEL LIBRARY** | 29 free models with maker, licence, size and "fits now"; GET, USE, LOAD, UNLOAD, SPEED TEST, REMOVE; any other name from ollama.com | Ollama on this computer (`offlineai.py`) |
| **OTHER LOCAL AI** | LM Studio, Jan, llama.cpp, GPT4All, KoboldCpp and vLLM are found while they run and connected with one press | their own local address |
| **FREE IN THE CLOUD** | The models that cost nothing today, read live. Needs your own free key; what you ask then leaves your PC, and the page says so | openrouter.ai's public list |
| **READY MODEL** | The local model stays in memory while it is needed, so the first word came after 0.13 s instead of 9.7 s on a laptop without a graphics card; not when memory is short | `llm_local.py` |

| **SIDEKICK'S MOODS** | 12 faces and small sounds of its own: strokes, tickles, throws, waiting, sleep; stars for a finished task, a surprised look when it needs your yes. Silent while you speak or while BUCS is muted | `sidekick_mood.py`, `sidekick_app.py` |
| **SIDEKICK'S MENU** | ASK · DO · ARMY · NOW · PLAY, 40 buttons. Each says an ordinary sentence to BUCS, so everything that asks first still asks first. FOLLOW ME, three sizes, naps | the same live data and orders as your voice |

### 🎯 Answers you can rely on (new in v10.1)
- **A button that could not do its work says so, and why** (v10.1.1). "Stopped", "cancelled", "removed" and "cleared" appear only when it really happened.
| Feature | What it does | Data / engine |
|---|---|---|
| **INSTANT ANSWERS** | "Do I need an umbrella tomorrow?", "weather in Goa this weekend", "time in Tokyo", "when is my next meeting?", "any earthquakes near me?", "is my battery charging?": answered at once, without an AI. Only when BUCS understood the whole sentence; one unknown word, and the agent answers | BUCS's own live data (`facts.py`) |
| **ONE PLACE FINDER** | The same finder for weather, time, TRAVEL MODE, the maps and the agents. It knows countries, states, towns and older names, and forgives typing errors | OpenStreetMap (Nominatim, Photon; `places.py`) |
| **HOW SURE IS IT?** | Every distance says what it is measured from: your GPS position, the middle of a place, or an estimate from your internet address. A feed that is silent is called unknown, never "all clear" | `travel.py`, `disaster.py`, every section's reader |
| **BATTERY WARNINGS** | At 15% and once more at 7%, by voice and on the page | `alwayson.py` |
| **A PAGE THAT RESTS** | Whatever is off the screen stops moving and wakes just before you see it, so the browser has its strength for what you look at | `static/sectionshell.js`, `static/app.js` |

### ⚡ AI at the speed of thought (v9.13 – v9.20)
| Feature | What it does | Data / engine |
|---|---|---|
| **SIDEKICK CORE** | The middle of HOMOSAPIEN × SUPER INTELLIGENCE: the Agent Army around one face that takes the colour of the live agent, with what it heard, the reply, the route and STOP. Tap an agent to address it | Real agent, voice and command events over the dashboard's live connection |
| **SCAN EVERYTHING** | Reads every section and ranks up to six things that need you, each with a command to press; nothing runs until you do. Also by voice: "scan everything". Without an AI it lists warnings about your own systems word for word | Every section's live reader; your selected model (`lens.py`) |
| **SIDEKICK** | Always-on-top window outside the browser: live conversation, current step, YES / NO, STOP, LIVE CONTROL, mic, and one-tap agenda, weather, news and brief. 60 frames a second while anything moves; the eyes follow your pointer across the whole screen and read along while you type; throw it and it glides and bounces. Hidden from the agent's screenshots; the agent's pointer is refused inside it; takes no keyboard focus | `sidekick.py` + `sidekick_app.py` (Tk, own process), Computer Use gate |
| **TALK** | Agents act inside the conversation: web search, page reading, live sections, files, memory, devices, dashboard commands, the PC. Up to 14 exchanges of real context | `talk.py`: loopback MCP server with a one-turn token for the Claude CLI |
| **TURN-TAKING** | Waits for unfinished sentences, joins split requests, stays silent while you speak, interrupts at normal volume, resumes after a false alarm, ignores its own voice | `turntaking.py`, local Whisper |
| **GOOGLE 3D EARTH** | 🛰 GOOGLE 3D mode in the Global Activity Map: photorealistic 3D cities with tilt and fly-to; one-card setup for your own key (checked with Google before saving); ✕ BACK TO EARTH returns to the keyless globe at the same spot | Google Map Tiles API in CesiumJS; key in `.update/earth.json` |
| **STREET VIEW · LOCATE ME** | 👁 Street View at the map centre (embedded with your key, or opens Google Maps without one); 📍 LOCATE ME flies to this device's own GPS position | Google Maps Embed API; the browser's location service |
| **GPS FIRST** | Each screen shows where its own device is; the newest good fix also drives the agents, weather, Horizon and disaster alerts. A place you choose wins until 📍 USE MY GPS. Fixes coarser than 5 km are ignored | Browser location (https or this PC); fixes kept in memory only |
| **AGENT MIND** | What every agent knows before answering (location and how it was set, connected accounts, the answering AI, microphone state, 40+ readable sections) and a live trace of each request: agent, sections read, time to first word and to done. Voice: "take me to agent mind" | `/api/awareness`; the real-time engine's own timings |
| **Basic awareness** | A short block of live facts given to every agent on every request, with an answer-first rule (no unrelated dashboard filler). Agents can now read Truth Engine, Horizon, Mission Swarm, HYPERDRIVE, AI Frontier, Model Arena and Routine Forge | BUCS's own state; slow readers warm in the background |
| **AI LENS** | A ✦ LENS button on every section: VISION explains what the panel shows right now (in short, what stands out, next step). Uses only the panel's on-screen text; offline it lists readings and warnings word for word. Ask it a question about the panel and it answers from that panel only, with the next step as a button. Also `explain <section>` in Ctrl+K and **L** in focus view | The panel's own text; your selected model |
| **ROUTINE FORGE** | Plain-English schedules ("every weekday at 8am brief me", "every 2 hours ask doom…", "on mondays at 9 plan my week"), parsed and shown before saving; runs a sourced live briefing, an agent question or a Mission Swarm on time; 24-hour timeline and a live ROUTINE INBOX. Device actions are refused | BUCS's own feeds (agenda, weather, threats, Truth Engine, AI Frontier) |
| **COMMAND NEXUS** | Ctrl+K (or /) anywhere: jump to any section by the name you'd say, the small cards (weather, news, camera, network) included; open a program; send what you typed to HYPERDRIVE, MISSION SWARM or MODEL ARENA; ask any agent with `@name …` and read the answer inline; a live pulse (Truth score, new in AI, HYPERDRIVE speed, swarm readiness) when empty. Ranking is plain rules shown as hints | BUCS's own API; PC actions go through HYPERDRIVE's safety gate |
| **HYPERDRIVE** | Talk or type, it clicks. Simple commands (scroll, shortcuts, open or switch to a program, open a site, search, type) run instantly with no AI call and are timed, also in a chain: "open notepad then type hello"; it types only into the window it opened; anything else becomes a COMPUTER USE task at PRECISE, FAST or FASTEST speed. Hold the mic orb or Ctrl+Space; say "Hyperdrive, …" anywhere. | COMPUTER USE gate on every action: sends wait 4 s with CANCEL, sensitive steps go to supervised mode, secrets never typed |
| **AI FRONTIER** | Rising AI repos of the week, latest releases of the projects you watch, trending models; NEW since your last look; each item tagged with the BUCS section it relates to; one-click Ollama pull for GGUF models; weekly brief by BLACK WIDOW | GitHub search + releases APIs, Hugging Face Hub API (keyless) |
| **MODEL ARENA** | One prompt to every connected model at once; answers side by side with measured time; you vote; personal scoreboard | Claude login, Ollama, every LLM-switch provider |
| **MISSION SWARM** | One goal → all ten agents, or the team you tap together, read their live data in parallel → VISION merges one answer citing every fact. Tap a name to see what that agent knows right now; STOP, READ ALOUD, COPY, RUN AGAIN | BUCS's own live feeds + your AI model |
| **HORIZON** | Next 24 hours: agenda over hourly forecast, rain, UV, air quality, gusts; clear windows and clashes flagged | NOAA forecast and runs, nearest airport report, NASA air quality |
| **TRUTH ENGINE** | Every feed graded fresh / aging / stale / down against its refresh budget; clock drift checked; one score with the arithmetic | BUCS's own API, public time reference |

### 🧠 The Agent Army: ten AI agents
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
  - **3D GLOBE and ORBITAL** (new in v10): the real planet, drawn by BUCS itself. NASA's day side and city lights, the sun where it is right now, today's clouds from space (EUMETSAT, every 3 hours) and NOAA's northern lights. Zoom in and it dives into SATELLITE at the same place; zoom out and it rises back.
  - **LIVE TOUR** flies through the strongest events. **HUD** clears the panels off the picture. **NEAR ME**, **PLACES** and the replay of the last 24 hours work in every view.
  - **Other modes:** 2D TACTICAL, plus satellite SATELLITE · HYBRID · 3D TERRAIN · 3D CITY · NIGHT · TODAY · TOPO · DARK · ◉ LIVE. ◉ LIVE is the newest geostationary frame plus rain radar and nearby webcams, each with its capture time.
  - A **🌐 GLOBE / FLAT** switch for every satellite mode.
  - **Live layers:** earthquakes, GDACS alerts, natural events, volcanoes, weather alerts, internet outages, air traffic, satellites, space weather and day/night.
- **◉ LIVE TRACK ME** (new in v9.0): real-time tracking of your own position on any map, from the browser's high-accuracy location (GPS where available).
  - A position dot that glides smoothly between fixes, with heading cone, accuracy circle and trail.
  - **FOLLOW** keeps you centred. **NAV VIEW** is a heading-up 3D view for travelling.
  - Live speed, heading, accuracy, altitude and distance.
  - It keeps the screen awake during a journey where the browser allows it.
  - **Your position never leaves the browser tab.**
- **India and Telangana maps:** satellite maps with all imagery modes, the official boundaries (36 states/UTs, 33 districts) and live weather and air quality (NOAA / NASA) at every state and district.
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
- **Country risk index:** an indicative 0–100 score per country on a fixed scale, built only from these live signals plus BUCS's disaster and internet-outage feeds. Every factor is shown, and it is labelled as indicative, not an official rating.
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
- **Computer Use:** agents operate apps on your PC under your supervision: through the real buttons and fields where Windows knows them, with pictures everywhere else, or in a browser window of their own.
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

## ⚙️ Configuration

The launcher copies `.env.example` to `.env`. Everything is optional:

| Variable | Purpose | Default |
|---|---|---|
| `NEWSAPI_KEY` | World news feed ([newsapi.org](https://newsapi.org/register)) | empty: no news (never mocked) |
| `JARVIS_TTS` | Spoken replies | `1` |
| `JARVIS_VOICE` | Wake-word listening, until the MICROPHONE switch in the dashboard has been used once | `0` |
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
   ├─ facts.py · places.py · plain.py · pagefiles.py    instant answers · one place finder · plain words · page files (v10.1)
   ├─ globalmap*.py · regionmap.py · disaster.py · openintel.py      live maps & feeds
   ├─ osint.py · devicemesh.py                                       OSINT theatre · device mesh
   ├─ correlate.py · zones.py · timemachine.py · brief.py · trips.py  intelligence layer
   ├─ secagent.py · privacyshield.py · doomgate.py · doomsentinel.py  DOOM's defences
   ├─ evolution*.py · devagent.py                                    supervised self-development
   ├─ connectors.py · google_sync.py · agenda.py                   Connections Hub · agenda change feed
   ├─ connection.py · ears.py · eyes*.py · mouth.py · hotline.py · homelink.py   the six senses (v10)
   ├─ computeruse*.py · reflex*.py · webhands.py                    screen, real controls, own browser
   ├─ programs.py · frontwin.py                                     every program by its name, always in front (v10.2)
   ├─ gatewords.py · frontmac.py                                    what a key or click would really press, before it is pressed (v10.2)
   ├─ addons.py · liveline.py · peripherals.py                      optional parts · one live line · what is plugged in
   ├─ phone.py · devices.py · fleet.py · auth.py · audit.py
   └─ routines.py           scheduler
```

Details are in [`ARCHITECTURE.md`](ARCHITECTURE.md), and every release is in [`CHANGELOG.md`](CHANGELOG.md).

---

## 🔒 Security & privacy

- **Local-first:** telemetry, camera, voice and your live position are processed on your device.
- **Your place:** without GPS and without a place you set, BUCS asks ip-api.com once an hour in which town your internet connection seems to be. A place you ask about goes to OpenStreetMap as a name only, never together with where you are.
- **Secure by default:** the server binds `127.0.0.1`. Remote access is off until you set a password, then needs a login or token. Cross-site and DNS-rebinding requests are refused, and DOOM records every refusal.
- **Signed updates:** releases are signed on the owner's machine only (`updater.verify_manifest`).
- **No secrets in git:** `.env`, credentials, tokens, licences, memory files and the `.update/` state are git-ignored. The cyber analyst checks this continuously.
- **Dependencies:** pinned versions, monitored against OSV and CISA KEV (map libraries too, e.g. MapLibre GL 6.4.1). Add-ons are pinned as well and checked against a checksum before they are used.

---

