# Changelog

Meaningful changes to Bobbiey UCS, newest first. Entries before September 2026
were reconstructed from git history. See `git log` for full detail.

## [Unreleased]

## 2027-01-01 — v11.2.0 · works on every computer you put it on
- **Your key stays valid.** The install ID used to depend on the computer's name and network card. When a Mac or a laptop changed one of them, the second start said "this key belongs to another install". The ID now belongs to the computer itself and stays. Keys that stopped working this way work again after the update, without a new key, and a locked BUCS can update itself on the activation page.
- **MICROPHONE ON / OFF is a switch.** On a new computer the voice listener had to be set up by hand, so SIDEKICK was deaf and its microphone key did nothing. Now one press fetches what is missing (about 570 MB, once, and only after your yes), starts it without a restart and remembers it. You find it in LISTEN, in AUDIO LINK, under the big orb and in SIDEKICK's popup, or you type "switch the microphone on".
- **SIDEKICK's popup answers every press.**
  - Quick presses were lost: of two fast presses the second did nothing. Now each one counts, also when your hand slips a little.
  - A press on a menu that was still moving got lost, and on a Mac so did some right clicks. Both count now.
  - A press that can't work says why, instead of staying silent. A page that has to open first no longer misses what you asked for.
- **SIDEKICK likes to be touched, everywhere.** On the dashboard, the activation and sign-in pages, the loading screen and the website it chirps, sends a kiss, giggles when you tickle it, gets dizzy when you overdo it, and purrs with heart eyes when you stroke it. The mute button of the dashboard silences it, and it never sounds while you or an agent speak.
- **BUCS finds its AI by itself.** Install or sign in to Claude Code, or start Ollama, at any time: BUCS notices within a minute, no restart. THINK says whether Claude is missing or only signed out, and opens the sign-in for you. On a Mac, BUCS now finds Claude Code when it is started from the Finder.
- **OPEN BUCS TO MY NETWORK is a switch**, too. Televisions, other computers and phones without Tailscale can connect at once. Without an access password they see the sign-in page and nothing else.
- WORLD FEED shows its headlines as soon as the page opens. Before, it could say "awaiting feed…" for ten minutes after a reload.
- The Earth in the middle marks your own place, JARVIS no longer repeats the same remark every cycle, Windows 11 is called Windows 11, and hints no longer send you to a hidden settings file.

## 2026-12-31 — v11.1.0 · 82 futures, the sky over you, your day as a film
- **82 FUTURES.** Two weather centres calculate the next days many times over, each time a little differently. BUCS draws all 82 runs as lines and lets you ask them something: a walk, a run, a ride, eating outside, laundry, a drone, the stars. You see in how many futures it works, what ends the others, and the three best times. Set your own limits, and see how your appointments with a place fare.
  - Say "best time for a run tomorrow" or "in how many futures does my day hold".
- **SKY WINDOW.** What is above you right now, computed on your own PC: the Sun, the Moon with its phase, the planets, the bright stars with their constellations, and the satellites and aircraft BUCS already knows. Drag to look around, move the time through the night, and see when the ISS may pass in a dark sky. On a phone you point it at the sky.
- **DAY FILM.** Your day, your week or your year with BUCS as a short film with its own music, in 16:9 or 9:16. Every number in it is counted from real records, and the list under the film says where each one came from. Save it as a video or a picture from the browser; the phone apps show it but can't save it. Names and titles are in it only if you switch them on.
- **Weather that is free for business use, at no cost.** BUCS used to ask Open-Meteo, whose free access is for private use only. It now reads the official sources directly: NOAA's forecast, the measurements of the nearest airport, NASA's air quality, and the runs of ECMWF and NOAA. No key, no account, no bill.
  - The weather now says which airport measured it and how far away that is. Without one nearby it is the model's value, and BUCS says so.
  - ODDS works at once, without a choice of access.
  - Thunderstorms are known only when an airport nearby reports one. The chance of rain is the share of 31 model runs that bring rain. For places in the tropics it can differ noticeably from what other services show.
  - The apps for Android and iPhone work out their own forecast from the same NOAA data. When that source is silent, they use the last forecast of the past hours or ask the nearest station of Germany's weather service, which covers most of the world, and say which one. On the PC a second source steps in after 4 seconds.

## 2026-12-31 — v11.0.1 · free cloud models that answer
- **Your free OpenRouter questions belong to you.** An account without credit gets 50 free questions a day, for all free models together. BUCS's own background work used them up, and then every model looked broken. Now a free model answers only what you ask. Background work goes to your local model or to Claude.
- **A refusal says why, and until when.** LLM SWITCH, AI BRAIN ROUTER, CONNECTION and the agents say, for example, "Today's free questions of your OpenRouter account are used up. They come back at 05:30." Until then BUCS stops asking and another brain answers. Before, all you saw was "failed".
- **FREE IN THE CLOUD** in MODEL LIBRARY shows how many free questions are left today, and has a new first choice: any free model that answers right now.
- Models that think before they write get room for both, and think briefly where they can. When a free model is overloaded, another free one takes that question, never a paid one.
- A new OpenRouter key starts with a free model instead of one that costs money.

## 2026-12-31 — v11.0.0 · movement, tactics, extraordinary intelligence, and every kind of device
- **MOVEMENT PATTERNS.** BUCS remembers the aircraft it has seen, for 7 days at most, and plays the last hours again on a map. Worldwide it keeps military aircraft. Around your place it keeps all of them, but only while SURROUNDINGS RADAR is open, and only there it can see a holding pattern.
  - It points out possible holding patterns, orbits and flights that turned back, with the numbers behind each. It says "possible" and never claims to know why somebody flies.
  - Storms with their official path, the satellites over your place, ships in the northern Baltic. Each line onward is marked as an estimate, with how far such lines were wrong before.
  - MY CAMERA and MY RHYTHM show when it moves in front of your camera and when you are usually at the PC. Both are off until you switch them on, keep no pictures, and you can delete them at any time.
- **TACTICAL ANALYSIS** answers four questions: what changed since you last looked, what matters, what your options are, what you could do next. Each rank shows the sum behind it. A source that is silent is called silent.
- **TRIPWIRES.** Write down a plan: "site visit in Pune on Sunday from 10 to 2". BUCS lists what the plan rests on, you arm it, and BUCS speaks up when one of these things no longer holds. Conditions that nobody can measure are listed openly.
- **EXTRAORDINARY INTELLIGENCE**, seven powers in one section:
  - **PROOF MODE:** every sentence of an answer keeps its source or is struck out, with the reason. Code compares figures, names and quotes, not a second AI.
  - **ODDS:** how many of up to 82 weather runs meet your condition, instead of one forecast. It is off until you choose the access to Open-Meteo: free for private use, or your own key.
  - **TRACK RECORD:** dated predictions, yours and those of BUCS, scored once 20 of them are settled.
  - **DAY PREMORTEM:** the one thing that would upset most of your day, and what to do about it now.
  - **PERSONAL NORMAL:** what is usual for you at this hour. Off until you switch it on.
  - **FIND ANYTHING:** searches the folders you pick, by words, and by meaning if you have a local model for it. Files whose name says password, key, passport or similar are skipped, and lines that look like a password are hidden. A list with an ordinary name can slip through, so do not pick a folder that holds one.
  - **RIVAL EXPLANATIONS:** several possible reasons side by side, with what speaks against each.
- **SMART DEVICES.** Rings, watches, headsets, glasses, scales, speakers, cars. Of 73 kinds BUCS shows how to connect 65, and for the other 8 why it can't.
  - Sensors that use the standard Bluetooth health services connect with one press in Chrome or Edge: heart rate, blood oxygen, temperature, weight, blood pressure, glucose.
  - Apple Health through a Shortcut, Health Connect through a helper app, Ultrahuman and Garmin with your own key.
  - Readings stay in a file on your PC, are kept only when you want, and reach an AI only when you allow it. BUCS is no medical device.
  - **GLANCE:** large cards for the browser of a headset or of glasses, after you allow it at the PC.
- **EVERYDAY THINGS**, for what has no internet at all:
  - An infrared box presses the old remotes: televisions, fans, air conditioners. BUCS learns the buttons with most boxes, and knows the codes of five makers of televisions (Samsung, LG, Sony, Philips, Croma) and of some air conditioners.
  - A plug that measures power tells BUCS that the washing machine has finished, after BUCS has watched one run, or that the iron is still on.
  - Labels to print or to write on an NFC tag: point the phone at the boiler and see its manual, warranty and next service. Chores, meters, warranties.
  - **What stays yours:** say what is behind a plug or a remote. Heaters, irons and cookers can then only be switched off from afar, and gas and medical devices are only read, never switched. For what comes through Home Assistant, BUCS goes by its name there: a plug called "Room heater" can only be switched off, a plug called "Plug 3" is an ordinary plug.
- **On an iPhone:** the web app got its own first page with four steps, alerts while it is closed (iOS 16.4 or newer), and connects with a number of eight digits when the camera is no help. It needs the free Tailscale app on the iPhone and the PC, with the same account.
- **A native iPhone app, as source** (`ios/`): talk, sections, agents, questions with YES and NO, files both ways, and timers, notes, weather and news without the PC. GitHub builds it and uses it on simulated iPhones with iOS 18 and iOS 26. It is not in the App Store and nobody can install it as it is: that takes an Apple developer account that signs it.
- Say it: "what changed since I last looked", "what is circling", "set a tripwire for the picnic tomorrow from 3 to 6 pm", "what is the weak point of my day", "what is the chance of rain on Sunday afternoon", "is the washing machine done", "how do I connect my Oura ring".
- **Android app:** alarms with a clock time ("wake me at 6:30") were refused by Android itself, which reads patterns differently from our test computers. Fixed, and all 271 test sentences now run on Android 8 and 14 (emulators).
- BUCS asks the free aircraft service less often now and shows what is left of the day's allowance.
- **Tested with made-up data, imitated devices and a simulated iPhone.** No real ring, watch, headset, infrared box, plug, iPhone or Android phone was used. If something does not do what it says on yours, tell us the model.

## 2026-12-30 — v10.9.0 · buttons that really control your screens, televisions, speakers and printers
- **Real controls for connected devices**, in DEVICES and in ALL DEVICES. Each device shows only what it says it can do, and nothing changes on the page before the device has answered.
  - **Screens and televisions:** Samsung signage displays (QBR, QMR, OMR and similar) and Samsung TVs, LG, Sony, Android TV and Google TV, Chromecast, and any screen or speaker with DLNA. Power, volume, mute, input, apps, arrows, brightness, and showing a picture, a film or a web address, as far as the device offers it.
  - **Printers:** print a test page, a text or a file, with copies, colour, both sides and paper. Toner, paper and faults in plain words. BUCS says how much it prints before it does.
  - **This PC:** exact volume, the brightness of its own screen, and for monitors that allow it brightness, contrast, input and power. With two screens: arrange them and move a window over. A new input goes back by itself after 15 seconds if you don't keep it.
- **BUCS finds out what a device really is.** A printer that was added as a web device, or a display that was only "there", gets its own buttons by itself.
- **Say it:** "mute the living room TV", "volume of the bedroom TV to 30", "brightness 40", "switch the TV to HDMI 2", "print a test page". The agents have the same controls.
- **No more "refused without a reason".** What did not work says why, and what helps.
- **BUCS judges what an order does, not its word.** With locks and gates connected through ESPHome, "off" unlocked and "on" opened, and an agent could do that without asking you. Now BUCS asks. The buttons there are called LOCK and UNLOCK.
- **What is behind a plug?** Say it once under EDIT: a lamp needs no question, a geyser asks each time, a room heater can only be switched off from afar, and for gas and medical devices BUCS only reads.
- A second computer that joined with the access code reported nothing and still said that all is well. It works now, and says so when it is refused.
- Philips Hue bridges with newer software, which answer only over a secure connection, work again.
- **An agent never answers BUCS's own question.** YES, DO IT under a device is your click alone.
- **SEE AND ASK means see and ask.** With a hand-made request, a phone without FULL CONTROL could still make an agent switch a device. That door is closed.
- A phone or a second computer that is refused always hears why. About one refusal in 140 got lost on Windows and looked like "no connection".
- BUCS starts and controls devices with Python 3.10 too, as some Macs and Linux computers have it.
- All of this was tested with devices that a program imitates, not with every model. If a button does not do what it says on yours, tell us the model.

## 2026-12-29 — v10.8.0 · all your devices are one system
- **ALL DEVICES.** Every computer, phone, camera and smart device in one place, each one once: on or off, battery, processor, memory, disk, and the buttons that work for it. The same list is on the phone.
  - Two entries with the same name are joined only when Tailscale proves it, or when you say so at the PC.
- **Ask them all at once.** "Which device is low on battery?", "which computer has the most free space?", "what is offline?", "how are all my devices?" The answer comes at once, without an AI, and says which device has told nothing.
- **SHARED TASKS.** One list of what runs, what waits for you and what is done, with the device that asked for it. Start on one side, follow, answer or stop on the other. STOP ends exactly that one task.
- **RUN IT ON MY PC.** In the app, a section shows its buttons on the PC and presses them there: SHOW IT ON MY PC, ITS BUTTONS ON MY PC. When a button of a full page works only at the PC, BUCS offers to press it there.
  - This needs FULL CONTROL. Sections about keys, sign-ins, rights and money stay at the PC.
- **CONTINUE THERE.** A web page, a text, a photo or a file goes from the phone to the PC, or from the PC to the phone.
  - On the phone: share it from any app and press Send to my PC, or Ask BUCS and then OPEN IT ON MY PC. On the PC: the box in ALL DEVICES, or say "show the news on my phone" or "send milk and bread to my phone".
  - Files land in Downloads, folder BUCS. BUCS never opens a file that it received, and a text is never read as an order. Files have at most 100 MB.
- AUTOPILOT covers only tasks that were started at the PC. A task from a phone always asks.
- YES and NO answer exactly the question they stand under, also when two wait at the same time.
- A computer whose clock is wrong is no longer shown as offline.
- In the app, every answer comes into view by itself, also far down on a page. The same goes for the address and password fields under LINK.
- While you type in the app, the keyboard no longer covers what belongs to the box, as far as the screen has room: the password field, the button and the answer under it. The order bar and the tabs step aside meanwhile, also with the phone held sideways.
- The keyboard's own key does what you expect: it goes from the address to the password and then connects, and SEND sends your answer to a question of the PC.

## 2026-12-29 — v10.7.0 · SIDEKICK in every app of your phone · one scan connects it
*Finished on the same day and delivered together with v10.8.0.*
- **SIDEKICK stays beside you in every app of your phone.** Switch it on under PHONE. Tap it for its window, hold it to talk, throw it to an edge, drop it on the ✕ to close it.
  - Its window answers, takes orders for the phone and the PC, shows what waits for your YES, opens your sections, and plays. It has the moods and little sounds of the popup on the PC.
  - Android asks you once for "Display over other apps". It sees nothing of what other apps show. It goes away on the lock screen, over videos in full screen and while BUCS itself is open. The microphone runs only while you hold it or press TALK.
- **ASK BUCS about any text.** Mark a text in any app, or share it, and press Ask BUCS: explain, sum up, translate, write a reply, better words. Where the text can be changed, the new one goes straight in. The text is never treated as an order.
- **IS IT A SCAM?** checks a message for the usual tricks: a request for an OTP or PIN, "digital arrest", a blocked account, a PIN to receive money, prizes, apps and strange links. It shows the exact words it stands on. It never says that a message is safe.
- **One scan connects your phone.** MOBILE COMMAND → CONNECT A PHONE → scan the code → press CONNECT. No address and no password. The code works once, for five minutes, and only over your own Tailscale network.
  - If something is missing, both sides say in plain words what it is, with the button that solves it.
  - A phone that you let in at the PC needs no access password. A phone that you remove is out at once.
- **"Find my phone."** RING IT in MOBILE COMMAND, or just say it. The phone rings for up to 45 seconds even when it is silent, as long as it is connected. You can switch that off on the phone.
- **SEE AND ASK now means exactly that.** A phone or browser without FULL CONTROL could still give some orders to the PC in words, and say YES to a question that waited there. It can't any more: it sees, asks, writes notes and stops things. This holds for a browser that is signed in with the access password, and for messages from a linked Telegram, too.
- MOBILE COMMAND shows each phone with its battery and when it was last there.
- **It listens in eight languages:** English, Hindi, Telugu, Tamil, Kannada, Malayalam, Bengali and Gujarati, if your phone's speech recognition has them. Orders to the phone itself are understood in English.
- The web app for iPhones has every section now, from the same list as the Android app.

## 2026-12-29 — v10.6.0 · an AI model on the phone itself
*Finished on the same day and delivered together with v10.8.0.*
- **The Android app can carry its own AI.** Open SECTIONS → AI On This Phone and press GET IT. After one download it answers without internet, without your PC and without an account, even in flight mode.
  - Three models, all free: LIGHT (Qwen 3.5, 507 MB, for phones with 4 GB of memory), STANDARD (Qwen 3.5, 1.2 GB, 6 GB) and BEST (Gemma 4 by Google, 2.6 GB, 8 GB). The app checks your phone's memory and says which one is right.
  - BEST gives by far the best answers and is the only one that is good at Hindi and Telugu. STANDARD is fine for English. LIGHT is for simple English and is often wrong. The phone's speech recognition listens for English, so type your question in another language.
  - Most questions about medicine and health get a clear warning. Somebody who writes about suicide or self-harm in English, Hindi or Telugu is shown a helpline (in India 14416), not a small model's answer. That works without a model too.
  - It finds by itself how many processor cores to use, because with other apps running, more can be slower.
  - The download can be paused, goes on where it stopped, and uses mobile data only if you allow it. Every file is checked before it is used. DELETE gives the space back.
  - What you write to it stays on the phone and is not saved.
  - **It only talks.** It explains, writes, translates and sums up. It never sets an alarm, sends or opens anything, and says so. Timers, alarms, notes, calls and the weather are still done by the app itself, at once.
  - It has no live facts, and what it knows can be out of date. Asked for today's news, prices or scores, it usually says that it would be guessing.
  - With your PC on, your ten agents answer as before. When the PC does not answer, the phone's AI takes over and says so. "Ask my phone: …" always asks it, and a switch lets it answer first.
  - Small models make mistakes. Every answer is marked "can be wrong".
  - It runs on the phone's normal processor, not on its special AI chip. On Android 10 or newer it stops if the phone gets too hot.
- The app is 9 MB now instead of 0.4, because the engine of the AI is inside. No model is.
- **The camera, the microphone and the place work in the full sections of the app.** They were always refused before. Android asks you once.
- **OPERATOR VIEW:** press anywhere on the dark picture to switch the camera on. Before, only the small icon above it worked.
- When a phone runs out of memory and Android ends the page of a full section, the page opens again. Before, the whole app closed.
- STOP also cancels what is still waiting for a PC that does not answer.
- An answer that arrives no longer takes the keyboard away while you type.
- Website: the bar at the top holds all its links and the Download button again, at every width.

## 2026-12-28 — v10.5.0 · a real Android app · 136 apps in the hub
- **BUCS is a native Android app.** Not a web page in a frame: every screen is drawn by the phone. TALK, 55 SECTIONS, the AGENT ARMY, THIS PHONE and the LINK to your PC. Get it with the first QR code in MOBILE COMMAND.
  - Each section shows its live figures, bars, lists and maps, has its own buttons, and can be asked. OPEN THE FULL SECTION shows the complete dashboard section inside the app. A new section of the dashboard appears in the app by itself.
  - **It is useful with the PC switched off:** weather and air, headlines, earthquakes on a map, your phone's calendar, notes, and orders to the phone: torch, timers, alarms, calls, messages, the way to a place, apps, volume. A call or a message is prepared; you press the last button.
  - It speaks and listens with the phone's own voice, and keeps listening after a spoken answer.
  - STAY CONNECTED (off until you switch it on) brings alerts and approvals as notifications, with YES and NO. YES works only on an unlocked phone.
  - A widget, a tile beside Wi-Fi, and "share" from any app.
  - No tracking and no BUCS server in between. The rights are the same as before: a phone sees and asks; it controls the PC only after your ALLOW there, and only over an encrypted address.
  - iPhone: the web app stays the way. A native one needs Apple's paid developer account.
- **CONNECTIONS HUB: 136 apps and services** (88 more), with a search, a POPULAR page and ten groups. WhatsApp Business, Signal, LINE, Pushbullet; GitHub Actions, Power Automate, Jenkins, Windmill; Airtable, monday.com, Zendesk, HubSpot, PagerDuty, Sentry, Toggl; Kodi, Emby, Navidrome, Grocy, 3D printers; Portainer, Proxmox, Zabbix, Netdata, Prometheus; npm, PyPI, Docker Hub, Hugging Face; Steam, Chess.com, Lichess, Habitica, training logs; Stripe and Splitwise, read-only.
  - 41 cloud services were asked with a wrong key and refused it as documented; 13 more gave real data. The others were tested against stand-ins built from their documentation, not with real accounts.
- **"Take a note: buy oat milk" and "swarm: plan my week"** are orders now, in the dashboard, the popup and the app.
- **No note disappears any more.** The 31st note used to push the oldest one out without a word. 500 fit now, and BUCS says so when it is full.
- **A YES answers exactly the question you read.** Until now a late YES could answer the next question of COMPUTER USE, if a new one had come up in the meantime. Every question has its own number now.
- **REMOVE means out at once.** A phone removed at the PC lost its control immediately, but its sign-in could still read for up to 12 hours. Now its sign-ins and its live line end in the same moment.
- When agents looked at who is working, they saw only eight of the ten: DOOM and BOB were missing. All ten are read now.
- Coming bookings no longer push everything else out of the hub's feed, and a site that is down stands on top of it.
- **Alarms and timers are set silently only when every word was understood.** Otherwise the clock opens with the time filled in, and you decide.
- Long answers arrive whole in the app, even when you left it meanwhile.
- After a short failure a slow service (Airtable, monday.com …) is asked again after minutes, not after hours.
- Two rounds of independent reviews found more than 120 mistakes in the new code before this release, among them a crash and alarms at the wrong hour. They are corrected, and many of them have a test now.
- Tests: `tests/test_v105.py`, `android/test/WordsTest.java`; `tools/real_android.py` uses the app on an emulator beside a real BUCS server.

## 2026-12-28 — v10.4.0 · no more questions when you say so · hands in every section · 48 apps
- **FOLLOW ME can be clicked.** SIDEKICK kept walking while you reached for its buttons, because it only looked at the distance to its face. Now it stands still as soon as your pointer is on it, and comes along again when you leave. Played frame by frame with hands of different speed, the old version lost 110 of 270 tries, the new one none of 324.
- **AUTOPILOT: skip the approvals.** One click for ONE TASK or for 30 MINUTES, in SIDEKICK's menu (page AUTO) or in SIDEKICK CORE. BUCS then carries a task through without asking: sending, deleting, installing, settings, closing windows, HYPERDRIVE's countdown.
  - Payments and unlocking your home still ask, unless you also press PAY & UNLOCK.
  - Never skipped, because these are not approvals: BUCS types no passwords, card numbers or one-time codes, and a permission window of Windows or macOS is answered by a person.
  - Only your own click switches it on; no agent can press it. STOP, closing SIDEKICK or the end of the task switches it off. Every step that was not asked about is in the event stream and the audit log. While it is on, SIDEKICK is orange.
- **SIDEKICK has seven pages with 72 buttons.** New: GO brings twelve sections of the dashboard to the front, AUTO holds your switches, and ASK, DO and PLAY have four more buttons each.
- **Go to a section and do something there, in one sentence.** "Go to the watchtower, press a page, type example.com and press enter." "In the signal scout section choose 7 days." "Turn on the tour in the global map." The page reports what it really did; when a button does not exist, BUCS names the ones that do.
  - The agents have the same two tools: read the controls of a section, and use them. Approvals are never pressed, and a button that deletes, sends or restarts asks first.
  - Names may be a little off: "mission swam", "conections hub", "skill desk".
  - "Open the weather" opened the forecast of the processor. It opens the weather now.
- **More to click in every section.** Each has a row of actions that belong to it, plus ASK, SAY IT and COPY. A click on any figure or line opens a small menu: explain, ask, what's new, web search, say it, copy.
- **48 more apps and services in the CONNECTIONS HUB.** Telegram (both ways: ask BUCS from your phone), Discord, Slack, Teams, ntfy, Matrix, e-mail; n8n, Zapier, Make, IFTTT, Node-RED; Todoist, Notion, Trello, Linear, Asana, ClickUp, Jira, GitLab; any mailbox; Jellyfin, Plex, Immich, Nextcloud, Frigate; Pi-hole, AdGuard, Uptime Kuma, Grafana; feeds, and any MCP server, whose tools your agents can then use.
  - Each service is asked whether the key works before it is saved. Keys stay on the PC and are never shown again. No message leaves without your word, your click, or ALERTS on.
  - "Send dinner is ready to Telegram", "add oat milk to Todoist", "run my n8n flow".
- **WATCHTOWER** watches a page, a price, a site, GitHub releases, a feed, a topic or this PC around the clock, also with the browser closed, and tells you only what changed: on the page, aloud, or in your apps. "Tell me when example.com changes."
- **SIGNAL SCOUT** collects what people said and built about any topic in the last day, week or month, from nine open sources without a key, ranked, each line with its link. SUMMARY is written by your own AI from those lines only.
- **SKILL DECK**: twelve ready-made skills in the open Agent Skills format (minutes, mail replies, decisions, project plans, fact checks, code review …), and your own SKILL.md files. A skill is know-how; it gives no rights.
- "Show the desktop" and "take a screenshot" work by voice.
- The line under DOOM in the AGENT ARMY is gone.
- Ideas came from projects that trend on GitHub (chat bridges, 30-day research, agent skills, page monitors). No code of theirs is inside.
- Tested with the real service: ntfy, GitHub and YouTube feeds, a public MCP server, and that Todoist, Notion, Linear and Telegram refuse a wrong key. All other services were tested only against stand-ins that answer like their documentation says, not with real accounts.
- Tests: `tests/test_v104.py`; `tools/real_sidekick.py` now reaches for every option while SIDEKICK follows the pointer.

## 2026-12-28 — v10.3.0 · small orders at once · the army on your phone · 29 free models
**If you use COMPUTER USE or HYPERDRIVE to type, please update: letters could end up in the wrong window (see "Typing stays where it belongs").**
- **Small orders work, at once and without an AI.** "Open calendar", "okay, close it", "open it again", "go back", "full screen", "camera off", "refresh the news", "press SCAN in the network section". On the test PC they reached the page in 0.02 to 0.16 s.
  - Before, "Jarvis, open calendar" could be answered with a status report, and "okay, close it" with "No AI model is connected".
  - "It" is what you opened last. A window that BUCS did not open is closed only after your yes; so is any button that deletes, sends or pays. An approval is never pressed for you.
- **Loose words too.** "Get rid of that map thing": a small local model picks one of fifteen fixed orders and can do nothing else. Sixteen free models took the same test of 50 sentences on 4 processors without a graphics card: Qwen2.5 1.5B got 32 of 40 orders right in 0.7 s, Granite 4.2 3B 34 of 40 in 1.7 s. The tiny "function" models failed: they took most ordinary questions for orders. BUCS uses only models that passed.
- **Nobody talks unasked.** The agents reported their status in turns ("BOB here. 10 agents on the team…", "CPU 49%, memory 90%."). That is gone. They speak when you ask, or once when something really changes.
- **MOBILE COMMAND: BUCS on your phone.** An app from the phone's own browser. Hold the orb and speak, launch the army, open every section, answer approvals, stop everything.
  - Your PC does the work. The phone is recognised by a pass that BUCS stores only as a hash.
  - A phone asks, the same four digits show on both screens, and you decide at the PC: FULL CONTROL, SEE AND ASK ONLY, or REFUSE. REMOVE locks it out at once. Control and microphone need an encrypted connection; the section shows the three steps with the free Tailscale app.
  - Passwords, keys, settings and pictures of your screen stay on the PC.
- **MISSION SWARM with the whole army.** The small circle graph with its log, now with all ten agents mirrored around JARVIS. Tap circles to choose a team, or call the WHOLE ARMY; tap an agent to see what it knows right now. STOP, READ ALOUD, COPY, RUN AGAIN. Without an AI the team still brings its facts, each with its source.
- **MODEL LIBRARY.** 29 free models for your own PC with maker, licence, size and whether they fit the free memory; GET, USE, LOAD, SPEED TEST, REMOVE. LM Studio, Jan, llama.cpp, GPT4All, KoboldCpp and vLLM are found while they run. FREE IN THE CLOUD lists today's free models from OpenRouter, and says that your questions then leave the PC.
- **The local model is ready when you are.** It stays in memory while you use it: on a laptop without a graphics card the first word came after 0.13 s instead of 9.7 s. Not when memory is short.
- **Typing stays where it belongs.** Tested on real Windows machines with other windows coming to the front while BUCS writes.
  - BUCS sent text faster than programs take it. When another window came up, the rest could land there. Now BUCS waits until the window has taken each 16 letters. At most 16 are lost, none arrive elsewhere, and BUCS says how many are written.
  - STOP now also ends a text or a HYPERDRIVE chain that is under way, within 2 ms while it types and about 30 ms in a chain. Before, they ran on to the end.
  - In a plan of several steps, the check before a step looked at the screen before the short pause, not after it. A question that came up in between could be answered. Now it is looked at right before the key.
  - After a pause BUCS went on with its old plan. Now it looks again.
  - Enter in a command window is asked about in every kind of console. On a Mac, letters were lost or slow and a line break could answer a question of macOS; both are fixed.
- **SIDEKICK has feelings.** The window on your desktop has 12 new faces and small sounds that BUCS makes itself.
  - Stroke it with the pointer and its eyes become hearts. Tickle it, throw it, wait beside it, leave it alone until it falls asleep. It leans towards your hand, and FOLLOW ME makes it come along.
  - A finished task gets stars, a question of BUCS a surprised look. It never makes a sound while you speak or while BUCS is muted, and SOUNDS switches it off.
  - The middle button, or a right click, opens a menu with five pages: ASK, DO, ARMY, NOW and PLAY. 40 buttons: ask about your day or this PC, music and volume, pick the agent that should answer, measured numbers, and play. While an agent uses the mouse, SIDEKICK stays out of its way.
- **Even rows.** The rows of the dashboard have equal columns, and both sides of the first screen are equally wide.
- **HOMOSAPIEN × SUPER INTELLIGENCE** is the new name of the command centre. The old name still works when you say it.
- The website has a new top, sections about the phone and SIDEKICK's moods, two new powers and a new share picture.
- Not tested: a real iPhone or Android phone, a real Tailscale network, and the microphone on a phone. The phone app was tested in a phone-sized browser through a stand-in for Tailscale.
- Tests: `tests/test_v103.py`, `tests/test_v1021_timing.py`; `tools/real_sidekick.py` uses the popup with a real mouse on a real Windows and a real Mac. The model comparison can be repeated with the workflow "order models".

## 2026-12-25 — v10.2.0 · every program by its name, in front of you · keys that ask first
**If you use COMPUTER USE, please update: in every version since v8.0.0 a key could send, pay or delete without the question you were promised (see "Approvals follow the cursor").**
- **"Open …" knows every program on the computer.** It knew twelve. Now it is the Start menu (Windows) or the Applications folders (macOS), by the names people say: "open Word", "launch VS Code", "open 7 zip". Several fit: BUCS asks which one. None fits: it says so. The list stays on this computer.
- **What you open is in front of you, and BUCS says so only when it is.** While you type somewhere else, Windows keeps new windows in the background. Measured with a simulated person writing in another window: v10.1.1 brought 4 of 14 programs, folders and web pages to the front, now it is 16 of 16, after 0.03 to 1.3 s. In the middle of a word BUCS waits for a pause, 1.5 s at most. A program that needs longer than ten seconds to start comes to the front too, as soon as your hands have rested for a second.
- **"Switch to Excel"** brings an open window back in about 0.1 s. "Bring up", "go back to" and "the … window" work too.
- **HYPERDRIVE works across programs.** "Open notepad then type hello then switch to Word then type hello again": the text goes only into the window that was opened. If it isn't there, the chain stops. Before, the text went into whatever was in front.
- **The programs appear while you type** "open …" in the command bar, SIDEKICK CORE, HYPERDRIVE or Ctrl+K: ↑ ↓ to choose, Enter to open. The answer on the page is the real outcome, not the order.
- **Ctrl+K finds every section by the name you'd say.** Weather, news, camera, network and licence were not found at all, and "map" led to the headphones.
- **Approvals follow the cursor.** What a key, a text or a click does depends on where it lands at that moment.
  - BUCS knew the name of a button it pressed directly, in Windows programs and in web pages. For keys, typed text and clicks made by looking at the screen it had only the AI's own words: "press Enter to send" was asked about, but an Enter the AI didn't explain went through.
  - Now BUCS asks the computer right before the step. 88 planted cases in which the AI says nothing: 50 of them would send, pay, delete, run or confirm something, and v10.1.1 let every one of them through. Now all 50 need your yes or are refused, and the 38 harmless ones run without a question.
  - "Yes" and "OK" are judged by the question they answer. "No" to "Save changes?" asks too, because your changes would be lost. BUCS knows such buttons in all 32 languages it listens to.
  - A question of the system itself (a permission, a password, an unknown publisher) is always yours to answer. BUCS can't give itself a permission by pressing Return.
  - After your YES the step goes into the window it was meant for, or nowhere.
  - HYPERDRIVE does the same. In a chain, an Enter that sends waits 4 seconds with CANCEL; deleting, paying or running a command stops there and says why. A key you order alone, such as "press enter", still acts at once on the window you are looking at, unless it would delete, pay or answer a question of the system.
  - Enter in a command window needs your yes when the AI presses it, and so does opening a terminal, the registry or Services under any of their names.
  - On a Mac BUCS asks the same interface that VoiceOver uses. Tried on real Macs, Apple silicon and Intel: a file selected in the Finder, open menus, alerts, a permission window of macOS, buttons in Safari and Chrome. The answer takes 0.02 to 0.4 s. A program that is still starting can't answer yet, so there BUCS asks you.
- **BUCS no longer restarts itself because it is busy.** SELF-HEALING took hard work for a failure: 90 seconds above 90% of one processor core, and BUCS restarted in the middle of what you were doing. Writing down speech takes several cores. Now it restarts only when it no longer answers in time or its memory keeps growing. The page says so and comes back by itself, and a long load leaves a line that names the part of BUCS at work.
- **Closing and restarting take seconds.** One slow website, or a self-test under way, kept a closed BUCS in memory: the window hung, and a restart never came back. Now it ends at the latest 9 seconds after the order, also after Ctrl+C. Restarted by SELF-HEALING, with a part of it stuck, it was back after 6.8 seconds. This update is still restarted by the old version: if it seems to hang there, close BUCS and start it again.
- **Nothing opens behind the FOCUS view or a full screen any more.** Ctrl+K opened an invisible window there that took the keyboard. "Show me the weather" moved the page behind it, and an ASK button put the cursor where nobody saw it. Now Ctrl+K lies on top, and a map stays in full screen underneath. Go to another section and it comes into the FOCUS view, or the full screen ends. "Next section" and "scroll down" move what you see.
- **Esc closes one window at a time,** also after a click on its text. Before, it did nothing then, or closed the view underneath as well.
- **Every section says its name.** Eleven of them showed only a headline in the FOCUS view and its list: "TALK. IT CLICKS." is HYPERDRIVE.
- **Fixed on the way:** "open notepad++" opened Notepad. The Tab key was refused in a password field, so a form could not be left there. The location chip below the AGENT ARMY did nothing when clicked; now it leads to TRAVEL MODE. In a browser without graphics acceleration the maps of India, Telangana and the disasters waited 25 seconds before the simple map came; now it comes at once.
- Tests: `tests/test_v102_programs.py`, `tests/test_selfheal.py`. `tools/real_checks.py programs` opens twelve programs on a real Windows machine and five on a real Mac, and answers real questions of both.

## 2026-12-24 — v10.1.1 · an order that fails says so
More than 800 of the dashboard's buttons were pressed twice: once with BUCS refusing, once with BUCS not answering.
- **STOP never claims a stop that did not happen.** HYPERDRIVE wrote "STOPPED", and the floating window's section "Stopped.", even when the order never reached BUCS. Now: "NOT STOPPED", with the way that always works: push the mouse into a screen corner. The same for CANCEL during the countdown.
- **No button fails in silence.** 41 did when BUCS didn't answer. If the section itself doesn't show the reason, it appears at the bottom of the screen with the name of the button.
- **No button stays locked.** BRIEF ME NOW, TEST SPEAKER and others stayed grey until the page was reloaded.
- **Nothing claims a success it did not have.** "Key removed from this PC" (the Google key of the 3D Earth) and "profile cleared" were shown even when BUCS had refused; also "learned", "wallet connected", "world feed refresh queued" and "dashboard audio muted".
- A refused order no longer empties OPERATOR PRODUCTIVITY or SELF-HEALING, and what you typed stays in its field.
- The speaker test says why nothing is heard: sound muted, volume at 0 or no voice on this computer.
- Shutting down: when BUCS stops before it can confirm, the page asks whether it is still there instead of assuming a clean stop.
- The website always offers the installers of the newest version, also when an older build finishes later.
- A commit made from the dashboard's engineering mode belongs to the owner of that checkout. Before, one fixed name was written into the program.
- Tests: `tests/test_v1011_orders.py`.

## 2026-12-24 — v10.1.0 · BUCS says what it knows, and says when it doesn't · a page that rests
- **The page does less than half the work.** Doing nothing, it kept the browser's main thread busy 97% of the time; now 45%, measured in turns on the same laptop on battery.
  - What is off the screen rests: animations, gauges and the 3D globe. It wakes just before you see it. What only breathes is drawn together, 30 times a second; what you touch still gets 60.
  - The globe's arrival flight starts when you get there. Before, it was over long before anybody saw it. The clock's ring no longer jumps.
  - The browser keeps BUCS's scripts and styles until they really change. Before, it asked about each of the 80 files at every opening. An edited file is new at once.
  - The radar has its first sweep ready when you reach it.
- **An instant answer only when BUCS understood the whole sentence.** The old rules looked for one word anywhere: "write an email to my manager" got a count of the inbox and "how do I free up disk space?" got "disk at 38%", even with Claude connected. Now one unknown word sends the question to the agent.
  - At once, without an AI: the weather now, tonight, on Friday or at the weekend, here or in any place; rain; the time anywhere; the date; computer, battery and network; meetings; inbox; hazards; aircraft; news; threats.
  - A question about how to do something never does it. Only requests about BUCS itself become engineering work, and "yes" or "go ahead" approves something only when nothing else is said.
- **Where you are, and how sure that is.**
  - When BUCS didn't know the place, it used its built-in example city as if you were there. Now it says that no place is known.
  - It finds the place without an open page too, and remembers the last one for a start without internet.
  - Every distance says what it is measured from: your GPS position, the middle of a place, or an estimate from your internet address, which can be another town. The radar used to call that estimate your GPS position.
  - One place finder for weather, time, TRAVEL MODE, the maps and the agents. Goa is in India again, not in Italy; states and older names like Ooty are found. A slow service gets a second try, and "no answer" is no longer reported as "no such place".
  - Instant answers, TV screens and the agents' tools give the weather of the place the dashboard is set to. The forecast shows seven days.
- **An unknown is called unknown.**
  - No "all clear" while the hazard feeds are silent, neither on the page nor in the briefing or an agent's answer.
  - The country risk index has a fixed scale. It was relative to the highest country, so one country was always at the top of the scale, even on a quiet day.
  - "Inbound" on the radar means that the aircraft's straight path passes within 15 km.
  - The news topics show which of them have answered and when the next try is. AI FRONTIER's "new" means new since your last look. The forecast card is drawn from minutes that were measured. The moon shows after sunset.
  - Errors in plain words instead of "[Errno 11001] getaddrinfo failed", and "1 incident" instead of "1 incident(s)".
- **Battery warnings** at 15% and 7%, by voice and on the page.
- **"Full screen the India map"** and the same for the global map, radar, news, agenda, threats and the Agent Army now fill the whole screen. Some stayed in their column, and a map you had not scrolled to yet stayed invisible. Leaving full screen quickly no longer jumps back into it.
- **Overlaps fixed:** the map's buttons on tablets start below its bar, the floating ⌕ button moves aside for every control, panel headers wrap instead of being squeezed, small buttons keep their words on one line.
- **Website:** the download buttons always lead to the newest installers, also when GitHub's version service doesn't answer.
- The public tests try again by themselves when GitHub has no free Mac.
- Tests: `tests/test_v101_known.py`, `tests/test_v101_sentences.py` (361 sentences and what each may and may not do).

## 2026-12-24 — v10.0.0 · HUMAN × AI CONNECTION · six senses · real controls · your home, live · a new planet
- **HUMAN × AI CONNECTION (SIDEKICK CORE grown into the command centre).** Six senses around the orb: LISTEN, SEE and THINK on one side, SPEAK, ACT and HOME on the other. Each shows whether it is on, what it is made of and its measured time, with its switch right there. A light runs along a line only when that sense really did something.
  - Below: the conversation with the time each answer took, running work with its progress, what waits for your YES, and PAUSE, INTERRUPT and EMERGENCY STOP. EMERGENCY STOP ends speech, answers, screen and browser tasks, agent missions and AI CORE runs at once.
  - CHECK tests a sense for real, here and now: BUCS listens to a sentence it made itself, reads a picture it drew, opens its own browser. The result is what was measured.
  - "What can you see?", "can you hear me?" and "what can you do right now?" are answered from the same facts, so no agent claims a sense that is off.
- **Eight open-source projects, wired into BUCS.** Nothing downloads by itself: ADD-ONS shows the maker, the licence and the size of each part; ADD fetches a fixed version and refuses a file whose checksum differs; REMOVE deletes exactly that part.
  - **Silero VAD** decides what is a voice. Until now it was loudness, so a slammed door could start a request. **Whisper** writes it down, as before, on this computer.
  - **PaddleOCR** (PP-OCRv6, 50 languages) reads the window in front, photos and documents, without installing Paddle. Scanned PDFs too, with the PDF add-on.
  - **YOLO:** the camera names 80 kinds of things with YOLOX (Apache-2.0). Ultralytics' own code is AGPL: a product that contains it must be open source as a whole, or needs their paid licence. So BUCS never contains it; a YOLO `.onnx` file you bring yourself works.
  - **Home Assistant** over its live connection: a switch pressed on the wall shows here at once. "Turn off the kitchen lights", "dim the lamp to 30 percent" and "is the back door locked?" need no AI and no internet. BUCS says it is done when the home reports it, not before. Unlocking, doors, garages, sirens, scripts and automations ask first, every time.
  - **Playwright MCP** gives BUCS its own browser window, on Windows, macOS and Linux. Your mouse and keyboard stay free while it opens pages, reads them and fills in forms.
  - **Piper** speaks with a natural voice without the internet: a British, an American and a Telugu one. It is GPL, so it is an add-on that runs as its own program. **CosyVoice** speaks through a CosyVoice server you run: enter its address in SPEAK. It needs a graphics card for a conversation; on a plain processor each second of speech took six. If either is slow or away, the computer's own voice speaks instead of leaving silence.
- **SIDEKICK uses the real controls (Windows).** Instead of looking at a picture, moving the mouse and looking again, it asks Windows for the buttons, fields and lists of a window and presses them directly. Five steps in a test window took 30 to 44 thousandths of a second; a picture step took seconds.
  - Plain commands ("type hello in the search box, tick Newsletter, then press Save") need no AI. For bigger tasks a step runs while the AI is still writing the next one.
  - The same rules as before apply to every step: Send, Delete and Pay ask first, password fields are never filled in or read, and BUCS can't press its own YES. Programs that don't say what is on them, and macOS and Linux, use pictures as before.
- **Answers start sooner.** One connection to Claude stands ready for the next question: the first word came after 0.8 to 1.7 seconds instead of 1.6 to 2.4 in the same test. Pictures now travel inside the question, so the AI needs no file access to look at them, and your questions are no longer written into the Claude CLI's own history.
- **Every section gets its data over one live line.** A browser opens six connections at most and the dashboard asks about a hundred questions while it loads, so most waited in a queue. Now they go out together and each answer shows as soon as it is there; what changes is pushed. It goes back to normal requests by itself.
- **GLOBAL ACTIVITY MAP rebuilt.**
  - **3D GLOBE and ORBITAL are a new planet**, drawn by BUCS itself: NASA's day side and city lights, the sun where it is right now, today's real clouds (EUMETSAT, every 3 hours, with the time) and NOAA's northern lights. It appears at once and turns smoothly; globe.gl and its 1.9 MB are gone.
  - Zoom in and it dives into SATELLITE at the same place; zoom out and it rises back. Every option works in every view: layers, events, NEAR ME, PLACES, replay of the last 24 hours, LIVE TOUR, TILT, SPIN, and HUD to clear the picture.
  - SATELLITE fills the frame. Its eleven looks are small pictures to choose from, and live clouds lie over the globe.
- **Sections that were slow or slightly wrong.**
  - Bluetooth, cameras, sound devices and drives come straight from Windows in milliseconds (before: a three-second PowerShell every half minute), and Bluetooth tells connected from paired.
  - A stopped Ollama is noticed at once; every section that asked it waited two seconds. The big map answers no longer hold up everything else.
  - "Write a poem about rain" is written, not typed word for word. Section names jump straight to their place. Labels on the India and Telangana maps never cover each other. The orb rests when nothing moves.
- **Fixed on the way:** a chat question that hung was asked twice; "yes" to a home action got "No AI model is connected" when there was no AI, although the action was done.
- **Website:** a new section shows the six senses at work with the numbers that were measured, and links to every result.
- **Tested for real.** `tools/real_checks.py` runs the real engines through a whole BUCS on GitHub's Windows, macOS and Linux machines (`integrations.yml`): Piper speaks, Silero and Whisper listen to it, PaddleOCR reads pictures and a scanned PDF, YOLO finds two cats, Playwright fills in a form, a real CosyVoice server speaks, the real keyboard types in a real window, and a real Home Assistant switches its lights. New unit tests: `tests/test_v10_*.py`.

## 2026-12-23 — v9.20.0 · THE ORB · AGENT ARMY · SIDEKICK CORE · SCAN EVERYTHING · maps that load · new website
- **The orb is the BUCS brand.** SIDEKICK's face is the header logo, the loading screen, the browser and app icon, and the centre of the website. It takes the colour of the agent that is live. It is the only face in BUCS: the agents have badges.
- **New loading screen.** Ten agent coils light up in mirrored pairs and feed SIDEKICK in the middle; when BUCS is ready the ring opens like a camera iris onto the page and the orb flies to its place as the logo. It never holds the page back for more than about 5 seconds, a click skips it, and with reduced motion it only fades.
- **SIDEKICK window rebuilt to react at once.**
  - 60 frames a second while anything moves (it was 14 to 33), drawing only the part that changed.
  - The eyes follow the pointer anywhere on the screen, open wider when it moves fast, blink at a click elsewhere, and read along while you type. Pressing the orb gives sparks and ripples.
  - Dragging sticks to your hand, and a throw glides and bounces off the screen edges. Buttons show their new state at once.
  - A small card shows your words, a live voice wave and what it is doing; after a few quiet seconds it folds into the orb. Icon buttons: stop, live control, mic, type, agenda, weather, news, brief.
  - The dashboard's SIDEKICK button is now a mini orb beside the volume.
- **SIDEKICK CORE (new section).** The Agent Army around one face. Real events decide the colour and the route shown; tap an agent to address it.
- **SCAN EVERYTHING (new, `POST /api/lens/sweep`, or say "scan everything").** Reads every section through its live reader and sends those facts to the AI you selected, which ranks up to six things that need you and connects sections. Each can carry a command; nothing runs until you press it, bare approvals ("yes", "go ahead") are never offered, and the usual confirmations still apply. With no AI it lists warnings about your own systems word for word and says so. The last scan is still there after a reload.
- **Ask a section.** ✦ LENS now answers questions about the panel it is on, from that panel's text only, and can offer the next step as a button.
- **Maps.**
  - A map waited for every satellite tile before it appeared and gave up after 25 seconds, even in a background tab, so one slow tile hid it. It now appears as soon as it can draw, counts only time on screen, and tries again by itself.
  - MapLibre, d3, globe.gl, Chart.js and the world outlines are served by BUCS itself (`static/vendor`, pinned, licences included) instead of two CDNs. Satellite imagery still comes from the internet.
  - India and Telangana refit after the browser is zoomed or resized; the credits bar no longer covers the satellite controls.
  - Every map fills its frame. Some were drawn smaller than their panel after loading, because the map library ignores the first size change. The whole outline of India and Telangana stays clear of the buttons, and the world map fits its panel without cutting its sides.
- **AGENT ARMY** replaces the Avengers roster: a hexagon badge with the agent's own colour and job icon. Cards no longer cut off text; the agent at work takes the full width and shows its task.
- **Call an agent by name.** "doom, are we under attack?" typed or tapped now reaches DOOM (only voice did this before). A reply stays under the name of the agent that gave it, and the orb stays with that agent for a few seconds, when another agent starts a job.
- **Clearer without an AI.** BUCS says no model is connected and how to connect one, instead of repeating part of its own instructions back. SCAN EVERYTHING no longer lists "all clear" as something that needs you.
- **Faster start.** The server froze for several seconds after starting while it loaded the AI libraries just to see whether they were installed. It now checks without loading them.
- **Overlaps fixed**, checked from 50% to 200% zoom: LOCATION and USE MY GPS, the header's status chips at 1561-2300 px, the banner beside the theme buttons, the INTEL ticker, tool labels, the camera title and placeholder, the QUICK ACCESS edit button, the last process row, the power button beside the banner on laptops, and AGENDA's buttons. The floating COMMAND button folds to its icon after a few seconds.
- **DOOM** answers questions on quantum computing and post-quantum encryption.
- **Website rebuilt.** From about 33 screens to about 9: new command bar and first screen, a SIDEKICK demo you can press (labelled as scripted), Meet your Agent Army, a screenshot explorer, and DOOM's orb with a small quantum chip. The background falls from stars through clouds to street level. The pricing intro, the DOOM mask and the questions section are gone. It says Unified Command System, and the brand is Stark Industries × Bobbiey throughout.
- Tests: `tests/test_v920_orb.py`.

## 2026-12-22 — v9.19.0 · SIDEKICK · agents that finish the job · real turn-taking · new DOOM mask
- **SIDEKICK (new).** A small always-on-top window outside the browser, opened with ⧉ SIDEKICK or by voice ("open sidekick", "pop out"). It shows what BUCS heard, its reply and the current step, with YES / NO, STOP, HAND BACK, LIVE CONTROL and MIC.
  - While LIVE CONTROL is on, a spoken request starts using the mouse and keyboard without a separate confirmation, and plain commands ("new tab", "scroll down") run with no AI call. Closing the window, or losing contact for 4 seconds, turns it off.
  - Talk to a running task: corrections reach its next step; "pause", "continue", "take over" and "stop" work by voice. BUCS says when it needs something and when it is done.
  - The window is hidden from the agent's screenshots, never takes keyboard focus, and the agent's pointer and typing are refused inside it, so the AI cannot press its own YES.
- **Agents finish the job (TALK, new).** Chat agents used to run with every tool off and saw three exchanges cut to 70-90 characters. They now see up to 14 full exchanges and have tools: web search, public page reading, every live section, calendar, weather, approved folders, memory, devices, plugins, dashboard commands and the PC. Needs the Claude brain; other brains keep the previous behaviour with the longer memory.
  - Requests with several steps ("open notepad and write …") are no longer cut short by the instant command that matched the first step.
  - Actions after reading outside text (web, mail, news, files) always ask first (opening a dashboard section or scrolling is not an action). Agents can never open SIDEKICK or switch LIVE CONTROL themselves. The question is written by BUCS from the real arguments. Pages open only from search results, pages already read, or addresses you gave; private and local addresses are refused, on redirects too. A spoken yes can approve a send, never a payment, delete or credential.
- **Turn-taking (rebuilt).**
  - BUCS no longer starts talking while you are speaking, and an interruption works at normal volume (the old bar was fixed at 900, above ordinary speech). It stops at once, checks the words, and carries on if it only heard itself or a noise.
  - A sentence that stops mid-thought waits for the rest; words added right after a request join it. Requests can be 25 seconds long (was 11). Unclear speech gets "Say it again?" instead of silence. "On it, sir" is said only when an answer is slow.
- **Website:** SIDEKICK section; the DOOM mask is redrawn as a close-up with chrome plates, hard shadows, riveted eye frames, a wedge nose, an open mouth grille and a riveted chin (original artwork).
- Tests: `tests/test_v919_talk.py`.

## 2026-12-18 — v9.18.1 · website: DOOM mask redrawn
- The DOOM section's emblem is redrawn to match the classic look: a bright green hood around a riveted steel faceplate, a scowling V-shaped brow over deep-set, slanted, glowing green eyes, a long angular nose, curved cheekbones, a grim slit mouth with a short grille, a chin plate and a neck collar. It is an original vector drawing in the site's own palette, not a copy of any existing artwork.

## 2026-12-18 — v9.18.0 · GOOGLE 3D EARTH · STREET VIEW · GPS-FIRST location · dashboard × agents website
- **GOOGLE 3D EARTH (new, optional key).** The Global Activity Map's satellite view gains 🛰 GOOGLE 3D: Google's photorealistic 3D tiles (the same 3D data Google Earth uses) rendered with CesiumJS. Google does not allow Google Earth itself to be embedded; this is the official route.
  - One-card setup: enable the Map Tiles API (and Maps Embed API for Street View), create a key restricted to the dashboard's address, paste it. BUCS checks it with Google first (presenting the dashboard's own address, so restricted keys pass) and stores it in `.update/earth.json` (private, gitignored). It is sent only to the commander's dashboard, because Google's tiles are fetched by the browser. ⚿ REMOVE KEY deletes it.
  - Opens where the map is looking, with ◢ TILT and ✕ BACK TO EARTH (returns to the keyless globe at the same spot). Google's logo and data credits stay on screen. No Cesium ion account is used.
  - Without a key nothing changes: 🌍 EARTH, TODAY (NASA's daily pass) and ◉ LIVE (newest geostationary frame, radar, nearby webcams) are all keyless.
- **👁 STREET VIEW** at the map centre: embedded with your key, or Google Maps' own Street View in a new tab without one.
- **📍 LOCATE ME** on the satellite view and in Google 3D: this device's own GPS position with its accuracy, marked YOU.
- **GPS FIRST.** The dashboard now shows where the device opening it actually is.
  - Each screen asks its own browser for a high-accuracy position and shows it. The newest good fix is reported to BUCS (only when it moves more than 100 m or every 10 minutes), so the agents, weather, Horizon and disaster alerts use it too. Fixes coarser than 5 km are ignored; fixes are kept in memory only.
  - A place you choose (a TRAVEL MODE trip or pin, or the weather card) wins until you press **📍 USE MY GPS** next to LOCATION, or end the trip. The choice is remembered across restarts (`.update/location.json`).
  - A chip beside LOCATION says what decides it: your GPS with its accuracy, another device's GPS, a place you chose, or the approximate network location. Browsers only share GPS over https or on the PC itself; screens opened over plain http on the network say so.
- **Website.**
  - The site now leads with the dashboard: "a live command dashboard with 40+ sections and ten AI agents that read, explain and run every one of them". New **THE DASHBOARD × THE AGENTS** section: 30 live sections in five groups wired to the agent that leads each one (from how BUCS routes questions); hover or tap an agent or a section to light the links and see something to ask.
  - The DOOM section's emblem is now a proper DOOM mask: hood, iron faceplate, heavy brow, glowing eye slits, nose ridge, riveted cheeks, mouth grille and chin.
  - **Fix: the Earth didn't show on phones.** It was pushed to the bottom edge behind the hero text, and on a slow mobile connection it gave up after 20 seconds. Now it sits where it can be seen and appears as soon as the first imagery arrives. Phones get lighter rendering (no 3D terrain, fewer pixels) and a minute to load. A still Earth image shows while it loads, and whenever 3D can't run (reduce motion on, no WebGL, offline).
- Tests: `tests/test_v918_earth_gps.py` (GPS precedence, manual override and restart, coarse/invalid/stale fixes, every consumer, key format and Google's answers, referrer handling, key privacy, wiring, palettes, website sections, DOOM mask, mobile globe, live-server GPS and key flows).

## 2026-12-18 — v9.17.0 · AGENT MIND · basic awareness for every agent · one location everywhere
- **Basic awareness (all agents, every request).** A compact block of facts that are true right now is put in front of every answer, on both reply paths:
  - where the dashboard is set to be, and how (TRAVEL MODE, set on the dashboard, or detected);
  - which calendar and mail accounts are connected, how many events are in view (including events added in BUCS itself), open tasks;
  - which AI is answering, and whether the microphone is actually sending sound;
  - every section the agents can read, open ("take me to …") or explain ("explain …"), and what they can do (ROUTINE FORGE, Mission Swarm, Model Arena, HYPERDRIVE with its safety gate);
  - an answer-discipline rule: answer the question first, and don't add unrelated dashboard facts (system load, mission-board items, sightings) unless they are urgent and relevant. Never say a service is not connected when it is.
  - Observers get no agenda details. The offline fallback strips the block, so it is never repeated back.
- **Fix: "your calendar isn't connected" when it was.** Events added in BUCS, ICS and Outlook calendars now count. The agenda answer only says nothing is connected when there is truly nothing; the inbox answer likewise.
- **Fix: location didn't update after moving it.** There is now one rule for where you are (TRAVEL MODE → the place set on the weather card → the detected location), used by the header, weather, Horizon, disaster alerts, the agents' clock line and their weather reader.
  - Setting a place on the weather card while a trip is active moves the trip with it (it used to win silently).
  - Every open screen re-reads its location the moment it changes, from any screen or by voice. GPS no longer overrides a place you set.
  - The agents' weather is fetched for that place; a reading from somewhere else is never quoted.
- **Agents can read 7 more sections:** Truth Engine, Horizon, Mission Swarm, HYPERDRIVE, AI Frontier, Model Arena, Routine Forge. The slow ones (a cold Truth audit, GitHub for AI Frontier) keep running in the background, and the latest result is served from then on.
- **Voice:** "take me to" HYPERDRIVE, Routine Forge, AI Frontier, Model Arena, Mission Swarm, Horizon, Truth Engine and Agent Mind. "Explain the truth engine" / "what does the OSINT panel show" opens AI LENS on that section.
- **AGENT MIND (new section).** What the team knows right now, plus a constellation of every readable section that lights up as an answer reads them, and a live trace of each request (agent, sections read, time to first word and to done, or "no AI call" for instant answers). Built from the real-time engine's own events; nothing estimated.
- **Muted-microphone warning.** Eight seconds of exact silence from the mic (muted in Windows or by the laptop's mic key) raises an alert saying so, instead of voice commands silently failing.
- **Website.** New interactive AGENT MIND demo: pick or type a request and watch it reach an agent, light up the sections it reads and stream the answer. It is labelled as scripted examples. Also a scroll-progress HUD and an AGENT MIND live card.
- Tests: `tests/test_v917_awareness.py` (location priority and propagation, trip moving, agenda honesty, new readers and routing, voice targets and LENS intent, awareness content, privacy and discipline, muted mic, panel wiring, palette, website demo, one live-server flow).

## 2026-12-17 — v9.16.0 · AI LENS on every section · ROUTINE FORGE (AI on a schedule, in plain English)
- **AI LENS (new, on every section).** Each section frame has a ✦ LENS button (also **L** in focus view, and `explain <section>` in Ctrl+K).
  - VISION reads exactly the text the section is showing and answers: *in short*, what stands out, and a next step only if the panel itself suggests one. The model is told to use only that text, so it can't add numbers that aren't there.
  - With no AI connected it still works: it lists the panel's readings and warnings word for word and says no AI was used. Zero counts ("0 down") and long explanations are not treated as warnings. Panels that load when scrolled into view are given a few seconds to fill first; if one is still loading, LENS says so.
  - Identical panel text within 90 s reuses the last answer. Commander only.
- **ROUTINE FORGE (new section).** Write a schedule the way you'd say it: `every weekday at 8am brief me`, `every day at 7:30 pm ask captain what's left for tomorrow`, `every 2 hours ask doom if anything new threatens me`, `on mondays at 9 plan my week`.
  - A live preview shows how BUCS understood the sentence (schedule → job) before you save. Also from Ctrl+K: type a sentence starting with "every…".
  - Three jobs: a live briefing from BUCS's own feeds (agenda, the next 24 hours from Open-Meteo, threats and security scan, Truth Engine, new AI releases), every line with its source and merged by the AI when one is connected; a question to any agent; or a full Mission Swarm.
  - Results land in the ROUTINE INBOX and are pushed live to every open dashboard. A 24-hour timeline shows every upcoming run. Pause, run now or delete any routine.
  - Safety: routines never move the mouse or press keys; sentences like "open…", "send…", "buy…", "delete…" are refused and pointed to HYPERDRIVE. Shortest repeat 15 minutes, up to 12 routines; runs missed while BUCS was off are not replayed in a burst. Stored in `.update/forge.json` (private, gitignored). Commander only.
- **COMMAND NEXUS** gains LENS and FORGE actions, a "routines on" chip in the live pulse, and ROUTINE FORGE among the featured sections.
- Tests: `tests/test_v916_lens_forge.py` (extraction, strict AI prompt, offline honesty, caching, plain-English parsing and refusals, next-run maths, scheduler firing once, pause, restart without bursts, limits, wiring, design tokens).

## 2026-12-17 — v9.15.0 · COMMAND NEXUS · one design language across dashboard, site and repo · section audit
- **COMMAND NEXUS (new).** Press Ctrl+K (⌘K, or "/") anywhere in the dashboard, or the ⌕ COMMAND button.
  - Fuzzy-jump to any of the 40+ sections by its name line or title; it opens in FOCUS view. A single word ranks sections first; letters spread far apart don't count as a match.
  - What you type can go to HYPERDRIVE (the server's Computer Use gate decides; a countdown opens the HYPERDRIVE panel so CANCEL is on screen), MISSION SWARM, MODEL ARENA, or any agent (`@widow …`), whose answer appears inline in the agent's colour.
  - Hints are plain rules: "open / go to / search / press / type…" → HYPERDRIVE first; "plan / am I / brief me…" → MISSION SWARM first.
  - Empty box: a LIVE PULSE (Truth score, new in AI, HYPERDRIVE average, swarm readiness), every number read from BUCS's own API. Recent picks stay in this browser only.
  - Built only from the dashboard's design tokens, so it follows the JARVIS, STARK, STEALTH and DOOMSDAY themes.
- **One design language.** The dashboard's palette and fonts are now the palette and fonts everywhere.
  - HYPERDRIVE, AI FRONTIER, MODEL ARENA, MISSION SWARM, HORIZON and the TRUTH ENGINE use the dashboard's theme variables (accent, Stark accent, warn, success, error, text) instead of fixed colours, so they change with the theme like the older panels. The air-quality strip keeps the official US EPA colours.
  - The website uses the dashboard's exact background, text, dim text, accents, title gradient and status colours (73 colours remapped); agent colours match agents.py. The README banner wordmark and the social preview card use the dashboard's title gradient.
- **Fix: offline replies no longer quote internal context.** With no AI model connected, the local fallback answered "You said: [LIVE TELEMETRY …" because agents put live context ahead of the question. It now strips that context first (telemetry, dashboard facts, team memory and the private commander profile, which could otherwise have been repeated back).
- **Section audit.** Every dashboard section was loaded in a clean browser: no script errors, no failing calls. All 124 GET endpoints answered; the only non-OK replies are deliberate (search with no text, unpaired screen). Fixed the dashboard's missing favicon (404).
- **Installers.** v9.14's desktop installers were not published because GitHub had no Apple Silicon runner free for 15 minutes; this release rebuilds all platforms.
- Tests: `tests/test_v915_nexus.py` (context stripping and no leaks, palette conformance for dashboard and site, Nexus wiring and safe endpoints, agent colours, fuzzy ranking).

## 2026-12-16 — v9.14.0 · HYPERDRIVE voice computer control, AI FRONTIER, MODEL ARENA · a new look for the repo and site
- **HYPERDRIVE · voice computer control (new section).** Inspired by the new wave of fast voice computer control (OpenAI Skydive and its open-source alternative Freefall), built on BUCS's own Computer Use safety gate.
  - Talk (hold the mic orb, or Ctrl+Space) or type. Say "Hyperdrive, …" from anywhere in BUCS.
  - Simple commands run instantly with no AI call and are timed per step: scrolling, common shortcuts (new tab, reopen tab, copy, paste, volume, show desktop…), `press ctrl+shift+t`, `type "…"`, `open notepad`, `go to github.com`, `search for X on youtube/github/wikipedia/hugging face/reddit/maps`, `wait 2 s`. Chain them with "then".
  - Anything else becomes a supervised Computer Use task at PRECISE, FAST or FASTEST speed (settle time, screenshot size and actions per look tuned per tier).
  - Every action passes the Computer Use gate. Typing followed by Enter, and other sends, wait 4 s with CANCEL and DO IT NOW. Sensitive steps (credentials, payments, deletes, installs) never run instantly; they go to the supervised agent. Protected combos such as ctrl+alt+delete are refused.
  - STOP, Esc twice or a screen corner stops everything. Commander and this PC only. Live action stream, agent screen view and stats.
- **AI FRONTIER · what changed in AI (new section).** AI moves daily; this keeps the dashboard in step.
  - Rising AI repositories of the week (GitHub search on LLM, agents, computer use, MCP), the latest releases of the projects you watch (Ollama, llama.cpp, vLLM, Freefall, Claude Code, Codex by default; editable, up to 12), and trending Hugging Face models.
  - Each item is tagged with the BUCS section it relates to by fixed keyword rules (HYPERDRIVE, MISSION SWARM, LOCAL AI, VISION…). NEW markers since your last look. GGUF models pull into your local Ollama in one click.
  - A spam and unsafe-content filter. Each source keeps its last good list if it fails. Weekly brief by BLACK WIDOW (labelled AI). Keyless public APIs; state in `.update/frontier.json` (private).
- **MODEL ARENA (new section).** One prompt to every connected model at once (Claude login, local Ollama, every provider you added to the LLM switch). Answers stream in side by side with measured time and length; you pick the best; a personal scoreboard stays on your PC (`.update/arena.json`, private).
- **Repo and website.** New animated README banner and a social preview card (`docs/assets/og.png`, wired into og:/twitter: tags). New real screenshots of HYPERDRIVE, AI FRONTIER and the TRUTH ENGINE. README and FEATURES lead with the new sections. The website gets a v9.14 showcase ("Talk. It clicks."), three new live cards, and updated hero, menu and pricing lines.
- Truth Engine rows give feed names more room.
- Tests: `tests/test_v914_hyperdrive.py` (23 tests: parser, safety gate, countdown and cancel, agent hand-off, Frontier relevance, filter and fallbacks, Arena rounds and votes, wiring). No test drives the real mouse or keyboard.

## 2026-12-15 — v9.13.0 · MISSION SWARM, HORIZON and TRUTH ENGINE · a website that shows what you get
- **MISSION SWARM · AI orchestration (new section).** Give the team one goal ("plan my next 24 hours", "am I exposed to anything right now?").
  - JARVIS picks the specialists by fixed keyword rules and shows why each was chosen.
  - Each specialist reads its own live domain at the same time: CAPTAIN the agenda, THOR the next 24 hours, BLACK WIDOW the headlines, DOOM threats and the security scan, HAWKEYE vitals, health and network, STARK the fleet and devices.
  - Every fact gets a source id ([S1], [S2]…). Each agent answers from its facts only; VISION merges the answers into one recommendation that keeps the citations. Hover a citation to see the fact and its source.
  - The run is drawn live as a graph and a log (hub message `swarm`). With no AI connected the team returns its facts unchanged and says so.
  - Commander only, one mission at a time, audited. API: `GET /api/swarm`, `POST /api/swarm/run`.
- **HORIZON · next 24 hours (new section).** Your agenda laid over the hourly forecast and air quality for where you are (a pinned or travel location first).
  - One live strip: temperature, rain chance, US AQI, night, the best clear windows, sunrise, sunset, your events and a moving NOW line.
  - Each event is checked against its own hours for rain, very high UV, unhealthy air, strong gusts, heat, cold and thunderstorms. Every flag shows the numbers it came from, using fixed thresholds listed under the strip.
  - PLAN MY DAY asks the AI to advise from the measured facts only (labelled as AI); with no AI it shows the plain summary.
  - Sources: Open-Meteo forecast and Open-Meteo Air Quality (CAMS). The position sent is rounded to 0.01°. API: `GET /api/horizon`, `GET /api/horizon/advice`.
- **TRUTH ENGINE · live data accuracy (new section).** Audits every live feed through BUCS's own API, every 30 seconds while visible.
  - Each feed is graded on the age of its last good reading against its refresh budget: fresh, aging (up to 3×), stale, down. Answer times are measured.
  - Feeds you have not set up, and on-demand feeds nobody has opened yet, are listed but left out of the score.
  - The TRUTH SCORE is plain arithmetic, shown under the gauge.
  - The PC clock is checked against a public time reference (HTTP Date header, ±1 s), because every timestamp depends on it.
  - API: `GET /api/truth`. The network probe now records when it last ran.
- **Website.**
  - New "Ask once" showcase right after the hero, with an illustration of each new section (labelled as illustrations).
  - "Your first 10 minutes with BUCS" timeline, with an honest note on timings.
  - Three new live cards, a value strip under pricing (₹1,499 ÷ 365 = ₹4.11 a day), and a small GET IT bar that appears after the hero, hides over pricing and downloads, and can be dismissed.
  - The pricing list now says 10 agents (it still said 8). A NEW link in the hero and a v9.13 link in the menu.

## 2026-12-09 — v9.12.0 · Connected screens show the real, live dashboard, controlled from your touchpad
- **Why screens showed something else:** SCREEN LINK started every screen on "Command centre", a summary wall (clock, weather, vitals, alerts, agents, headlines). The full dashboard was only an option further down the SHOW list.
- **Now every screen of this PC opens the full, live dashboard.** This covers a second monitor, a projector, a TV on HDMI, the OPEN DISPLAY WINDOW button and CAST TO TV.
  - It is the real dashboard, with the same live data, not a picture of it.
  - On a monitor or HDMI TV you can click and type in it like the main window. Messages and IDENTIFY from the panel still appear on top.
  - The summary walls (command centre, radar, alerts, vitals, agents, headlines) are still in each screen's SHOW list.
  - A SHOW choice saved by an earlier version no longer keeps new screens on the summary wall.
- **🖱 Control a casted screen from the laptop's touchpad:**
  - **Turning it on:** while casting (or after OPEN DISPLAY WINDOW / SHOW HERE), press **🖱 CONTROL WITH TOUCHPAD** in SCREEN LINK, then click the overlay once to capture the touchpad.
  - **Using it:** a cursor appears on the TV. You move it with the touchpad, tap or click to press buttons, use two fingers to scroll (inside lists, or the whole page), and press and drag to pan maps. Typing goes into the box you clicked, and Enter submits.
  - **Stopping:** Esc gives the touchpad back to the laptop, and SEND ESC sends the Esc key to the TV. A SPEED slider sets the cursor speed, and BUCS remembers it.
  - **Privacy:** the input travels only over the cast connection or between the dashboard and the window it opened. Nothing goes through the network, and a paired TV can't be controlled this way.
- **Clearer instructions in the panel:**
  - **CAST TO TV** shows the live dashboard on the TV; use 🖱 CONTROL WITH TOUCHPAD to work it from the laptop. Mirroring the tab (Chrome menu ⋮ → Cast… → Sources → Cast tab) also works.
  - **WIRELESS DISPLAY:** DUPLICATE mirrors this screen exactly. EXTEND makes the TV a second screen, then DETECT SCREENS → SHOW HERE puts a live dashboard on it.
  - **Paired smart TVs** keep a display-only wall, because their pairing pass can't control BUCS. For the full dashboard on a TV, open the BUCS address in the TV's browser and sign in with your password.
- **Website:** new SCREEN LINK card in "What's running today".

## 2026-12-08 — v9.11.0 · The live link heals itself, and BUCS runs 24/7 until you stop it
- **Why the live link dropped on long runs:**
  - **The server crashed and stayed down.** The Windows launcher (Start BUCS → run.ps1) only relaunched after updates. After any crash it stopped and waited for a key press.
  - **A stale stop flag.** An old `.update/shutdown.flag` could be left behind. The next unexpected exit was then treated as "shut down from the dashboard", and the BUCS window closed on its own.
  - **A slow tab was muted for good.** When a background tab fell 500 messages behind, the server unsubscribed it but kept its socket open. The tab stayed connected and received nothing.
  - **The console froze the server.** Clicking inside the BUCS console window starts a text selection (Windows QuickEdit). Every log line then blocks until the selection ends, so the whole server hangs.
  - **The PC went to sleep.** Windows logged the laptop sleeping on low battery several times in the past week, and BUCS stops while the PC sleeps.
- **The launchers never give up:**
  - Any unexpected exit (crash, out of memory, killed) relaunches the server. They wait 2 s, then longer after repeated quick failures, up to 60 s. This applies to run.ps1, start-jarvis.sh and the desktop app.
  - Stop flags left from an earlier run are cleared at start.
  - BUCS only stays stopped after the dashboard's ⏻ SHUT DOWN, Ctrl+C, or closing the BUCS window.
- **The dashboard reconnects by itself, for as long as the tab is open:**
  - **Retries:** they back off from 1 s to 10 s while BUCS is away, and retry at once when the network returns, the PC wakes or the tab is shown again.
  - **Stalled or hung connections:** a socket that has gone quiet for 15 s is replaced (the server now sends a heartbeat every 5 s when there is nothing else to send). A connect that hangs is dropped after 8 s.
  - **After a BUCS restart:** the panels re-read their data. If BUCS came back on a new version, the page reloads.
  - **Background tabs:** the tab asks Chrome not to freeze it while it sits in the background.
  - **The LIVE LINK LOST banner** shows the reconnect attempt, and the event stream logs one line per outage instead of one per retry.
- **Server side:**
  - A tab that falls behind loses only its oldest queued messages and stays subscribed.
  - A send that can't finish in 30 s closes the socket, so the tab reconnects instead of hanging.
  - QuickEdit is switched off for the BUCS console.
- **New ALWAYS ON · 24/7 switch** (in the ⏻ power popover, host PC only):
  - **Keeps the PC awake** while BUCS runs. The display may still turn off.
  - **Starts BUCS again when you sign in to Windows**, from a small script in your Startup folder. Turning the switch off removes it.
  - Closing the lid, the power button or a nearly empty battery still sleep the PC, so keep it plugged in. The dashboard reconnects after wake.
  - The setting is kept in the private `.update/alwayson.json`.
  - The power popover is now placed on the screen itself, so the header can't cut it off.
- **Website:** new TRAVEL MODE, 📌 PINNED LOCATION, ALWAYS ON · 24/7 and FULL-SIZE PANELS cards in "What's running today", and the self-healing card mentions the automatic reconnect.

## 2026-12-07 — v9.10.0 · Pin your exact location everywhere, and full-height sections
- **📌 Pin the location until you change it:** TRAVEL MODE now has a **PIN · UNTIL I CHANGE IT** choice next to the day counts. A pinned location never expires; END sets the dashboard back to automatic.
- **Exact coordinates:** paste a position such as `18.5204, 73.8567` into the place box (copy it from any map app) to pin the exact spot. This is the fix for new areas the public place search doesn't know yet.
- **Places you set are remembered:** they are kept only in the private `.update/travel.json`, so typing the name again finds them even when the public geocoder can't.
- **The location you set is used everywhere:**
  - the header, the weather card, disaster alerts, the radar and the fleet map (as before);
  - **GLOBAL ACTIVITY MAP:** the YOU marker, 📍 MY LOCATION and ◎ TRACK THIS DASHBOARD go to the pinned spot, and the operator card says "📌 PINNED" with its source;
  - **INDIA** and **TELANGANA** maps now show an amber **YOU** pin, and ◉ CITY flies to it.
  - All of them move as soon as the location changes, from the panel, by voice or from another tab.
- **No more wrong "detected" places:** a browser position that is only accurate to more than ±5 km (Wi-Fi/IP guesses on PCs without GPS, often 50 km off) no longer replaces the location. On the global map, a coarse browser fix never moves a location you pinned.
- **Voice:** "pin my location to <place>" pins it until changed; "I'm in <place> for 3 days" still sets a trip.
- **Full-height sections, no scrolling inside them:**
  - sections now show at their full size by default;
  - **↕** on a section's toolbar makes that one section compact (capped height, scrolls inside), and BUCS remembers your choice;
  - only the long live feeds keep their own scroll: the event stream, the world news feed and the disaster alert list;
  - the open-data lists and the orchestration list show in full.

## 2026-12-06 — v9.9.0 · Travel mode: the dashboard follows you, and shows what's around you
- **Why it's needed:** when you work from another town, the PC usually can't tell. Public-IP location follows your mobile carrier, which is often a city hundreds of km away, and Windows' location service falls back to the same guess (±50 km). Until now the dashboard kept showing your home city.
- **New TRAVEL MODE · SURROUNDINGS panel:**
  - **Setting the place:** type where you are (or use ⌖ GPS when the PC has a precise fix) and pick how many days, from 1 to 30.
  - **What follows the trip:** the weather card, the location readout, disaster "near you" alerts, the surroundings radar, the fleet map and the AI's context all switch to the trip.
  - **Changing or ending it:** +1 DAY / −1 DAY adjust the trip, END TRIP returns to automatic, and the trip also ends on its own when its days are up.
  - **Now:** temperature, feels-like, humidity, wind, US AQI with PM2.5 and health advice, sunrise and sunset, UV, and local time and elevation.
  - **Outlook:** a 4-day forecast with rain chance, UV and wind. Click a day for details plus umbrella, high-UV and heat tags.
  - **Essentials nearby (5 km, nearest first):** hospitals and clinics, pharmacies, police, fuel, ATMs and banks, EV charging, and rail and bus stations, each with a map link.
  - **Hazards within 500 km:** from the live disaster feeds (USGS, GDACS, NASA EONET and India's NDMA Sachet alerts).
  - **Local news:** headlines that mention the place.
- **Honest about sources:** every section names its source and fetch time, and one that can't be reached says so. A category that failed to load is never shown as "none nearby". Nearby places come from OpenStreetMap through Photon, then Nominatim, then Overpass, because these public map services are often busy. Slow lookups finish in the background while the rest of the panel shows right away.
- **Voice:**
  - "I'm in Vijayawada for 3 days" / "set my location to Goa for 2 days";
  - "what's around me" / "nearest hospital" / "nearest ATM";
  - "I'm back home".
- **Privacy:**
  - the trip is stored only in `.update/travel.json`, which is private;
  - services receive the position rounded to about 1 km, and the news search receives only the place name;
  - the dashboard's existing place-name lookup for browser GPS now also rounds the position before sending it;
  - changing the location is commander-only, only possible from this PC, and audited.

## 2026-12-05 — v9.8.2 · Fresh installs work again
- **Fix: new installs could fail to start.** `opentelemetry-api` 1.46.0 was released on 4 December and changed an interface that FastAPI 0.162 uses internally. Any install made after that, including the 9.8.1 installer builds and a fresh `pip install -r requirements.txt`, failed every request, so the dashboard never came up. BUCS now pins the last working version, 1.45.2, and a test keeps the pin in place until FastAPI is upgraded.
- Existing installs that were already running are not affected: their installed packages did not change.

## 2026-12-04 — v9.8.1 · Layout fixes: nothing spills out of its card
- **Weather card:** the refresh button no longer gets squeezed or pushed out of the card. When space is tight, the header wraps the time and buttons onto their own line, and a long city name ends with "…".
- **Privacy outbound filter:** the tabs wrap, so "LABELLED BY YOU" is visible instead of cut off at the edge.
- **India and Telangana maps:** the map-style buttons wrap, so TODAY, TOPO, DARK and LIVE no longer sit hidden off the edge.
- **World clocks:** the five tiles are equal width and no longer overflow a narrow side panel.
- **Global map space-weather chip:** it ends with "…" instead of being cut mid-word, and the full reading is in its tooltip.
- **Phones:**
  - the BRAIN, TTS, VOICE and FEED status pills go two per row, so their values ("LOCAL", "OFF") stay readable;
  - the CPU, memory, disk and network cards go two per row instead of overflowing.
- Icon buttons (↻, ⌖) keep their size in any row.
- Checked with a stricter scanner at 390, 1024, 1280, 1440, 1600 and 1920 px wide. The scanner flags any button that sticks out of its card, any squeezed icon, and any clipped label.

## 2026-12-03 — v9.8.0 · Screen Link, Radar v2, compact interactive sections
- **New SCREEN LINK panel: put BUCS on a monitor or TV.** There are four ways to connect:
  - **Monitor on this PC:** detect attached screens and open a display window on any of them;
  - **Cast to TV:** Chrome's cast picker. The display page is rendered by this PC and sent to the TV;
  - **Wireless display:** opens the Windows Cast panel (Miracast). Buttons switch Windows between Duplicate, Extend, Second screen only (asks first) and PC screen only;
  - **Smart TV / any browser:** open the shown network address on the TV. It displays a 6-character code; type the code into the dashboard to approve it.
- **Display page (`/display`)** shows the full-screen views Command centre, Alerts, Vitals, Agents, News and Radar. The full dashboard view is offered only for windows on this PC.
- **Controlling paired screens from the dashboard:**
  - choose the view per screen;
  - send a message banner;
  - IDENTIFY a screen;
  - remove a screen.
- **Screen security:**
  - a TV only pairs with your approval;
  - codes expire after 10 minutes;
  - a TV only gets a curated read-only feed, never secrets or history;
  - only a hash of its pass is kept in `.update/screens.json`, which is private;
  - every owner action is commander-only and audited.
- **Radar v2:**
  - smoother tracking: positions between updates are projected for up to 60 s and labelled as estimates;
  - flight trails, climb/descent trends, closest-approach distance and time;
  - emergency squawk alerts, stale-contact fading, sector ring and altitude profile;
  - a click-to-follow detail card with a link to the public ADS-B record;
  - keyboard navigation;
  - a compact three-column layout, about 30% shorter.
- **Every section is more compact and navigable:**
  - tall sections are capped, and each gets a toolbar: full height, FOCUS mode, and collapse. FOCUS is an immersive full-screen view with ◀ ▶, swipe and Esc. A collapsed section shows a live one-line summary;
  - related sections sit two-up on wide screens;
  - the dashboard is about 25% shorter overall. The Global Activity Map keeps its full size.
- **New LIVE PULSE strip:** 10 real-time tiles built from real data only, each clickable to jump to its section.
- **Sections now do what they are named for:**
  - **Privacy:** label files;
  - **Sentinel:** event timeline and a dry-run shield test;
  - **Threat Analytics:** drill-down;
  - **Fleet and Self-Healing:** history charts;
  - **Time Machine:** browse snapshots;
  - **Brief:** open past briefs.
- **Alignment fixes across the dashboard:**
  - Operator View camera header: the dock icon no longer misaligns;
  - panel titles with info chips;
  - connection rows, mesh lanes, tabs, file lists, map chips and the version chip;
  - checked at 390, 1024, 1280 and 1600 px wide.
- **Voice:**
  - "show the radar on the TV";
  - "put the alerts on the big screen";
  - "which screens are connected";
  - "scroll to screen link".

## 2026-12-03 — v9.7.0 · Audio Link: talk to the dashboard through a Bluetooth headset
- **New AUDIO LINK panel** for Bluetooth microphones and headphones:
  - lists every microphone and speaker Windows knows, marks Bluetooth ones and shows which are connected right now. It reads the Windows audio registry: instant, no admin rights, nothing leaves the PC;
  - **Listen with** / **Reply through** choices: Windows default, **Bluetooth headset (automatic)**, or one specific device;
  - **PAIR NEW DEVICE** opens Windows Bluetooth settings; **SOUND SETTINGS** opens Windows sound settings;
  - **TEST MIC** records 2 s from the chosen microphone and reports the level, with a fix if it is too quiet. **TEST SPEAKER** speaks a check line on the chosen output;
  - live microphone meter and an activity log of headsets connecting and disconnecting.
- **Automatic switching.** BUCS checks for headsets every 4 s. When one connects (in automatic mode), the voice listener re-opens the microphone on it, replies play in your ears, and you hear "<headset> connected". When it disconnects or runs out of range, BUCS goes back to the default devices on its own.
- **The microphone can be changed live.** The voice loop can now switch devices without a restart. It resamples headsets that can't record at 16 kHz, and falls back to the default microphone (with a notice) if a device disappears or stops sending audio.
- **Spoken replies on any device.** Windows speech can only play to the default device, so for a chosen device BUCS renders each reply to a file and plays it there. Barge-in ("stop", double clap) still cuts it off instantly.
- **Bluetooth call mode explained.** Using a headset's microphone switches it to hands-free (call) quality. BUCS then plays replies on the same headset's hands-free output, and the panel explains the trade-off: for the best sound, listen on the headset and talk to the PC microphone.
- **Voice commands:**
  - "use my headset" / "use my Bluetooth headphones";
  - "switch back to the laptop mic" / "use the speakers";
  - "audio status" / "which microphone are you using";
  - "scroll to audio link".
- Your audio choice is kept in `.update/audio_devices.json`, which is private and never committed.

## 2026-12-02 — v9.6.0 · Voice that acts, surroundings radar, offline AI, working header cards
- **Voice commands that really act.** Field data from the owner's morning session showed why voice felt slow and unreliable:
  - The fast command path missed "Okay, scroll to the top", "Bobbie scroll to the bottom", "School up", "Scrooge more" and "the morning grave" (brief). Those went to the cloud model (2–5 s), which then *said* "Scrolling up" or "the map is full screen" without anything happening.
  - Commands are now normalised first: fillers ("okay", "can you", "I need"), a leading agent name and the common mis-hearings of BUCS words are removed or corrected. All of the morning's misses now run instantly.
  - New spoken commands: "scroll to <any section>", "full screen the <section>" (map, OSINT, disaster, India, Telangana and more), "exit full screen", "next/previous section", "scroll down a bit", "operator view".
  - The AI may no longer claim a dashboard action it can't perform. It gives the exact words to say instead.
  - Hands-free mode that paused itself after silence now still hears a clear command.
- **Faster speech recognition.**
  - End of speech is detected after 0.7 s of silence instead of 1.0 s.
  - Greedy decoding: benchmarked on 12 BUCS commands, it gives the same accuracy as beam search and is 5–20% faster.
  - BUCS command words are passed to Whisper as hints.
  - A very quiet microphone (the main cause of mis-hearings) is now detected and you're told how to fix it.
- **Surroundings radar** (new panel, voice "what's around me"):
  - live aircraft around the dashboard's location from community ADS-B (adsb.lol), with bearing, distance, altitude, speed and heading;
  - aircraft heading toward you, with an approximate ETA;
  - disaster and alert events and your watch zones in range;
  - a sweeping radar display with fading blips, a range selector of 25–400 km, and a filterable contact list.
  The position sent to adsb.lol is rounded to 0.1° (about 11 km).
- **Offline AI, hassle-free.** BUCS now finds Ollama, starts it when it's installed but not running, recommends a free model for this PC's memory, downloads it with live progress, and switches every agent to offline in one click. It starts automatically when the offline brain is selected.
- **Header cards do real work:**
  - **AI Diagnostics:** full self-test (brain, voice, microphone, instant commands, reply speed, each with a fix) plus the offline AI controls.
  - **Fleet Uplink:** pairing code and the exact join command.
  - **Threat Scanner:** run a security scan now; acknowledge all incidents.
  - **Mission Board:** give any agent a mission.
  - **Security Logs:** search and CSV export.
  - **Network Activity:** latency test; which apps are online right now.
- **Operator view.** Dock the camera beside the dashboard (resizable split) and keep scrolling. The camera never leaves the browser.
- **Smoother motion.** Panels glide in as you scroll, numbers count up, and modals ease in. Reduced-motion settings are respected.
- **Website:**
  - the loader shows for about 3 s;
  - the credit strip over the hero globe is gone (map credits moved to the footer);
  - sections reveal smoothly and stats count up, with no hover shifts.

## 2026-12-01 — v9.5.0 · ONVIF one-click cameras, fairer risk index, instant OSINT
- **ONVIF one-click camera add** (Device Mesh). Found an ONVIF camera on the LAN? Press ADD, enter its username and password, and BUCS asks the camera for its own snapshot address (GetCapabilities → GetProfiles → GetSnapshotUri). The password is sent only as a WS-Security digest, never in plain text. LAN hosts only; a snapshot address on another host is refused; a wrong password gets a clear message.
- **Fairer country risk index** (OSINT). Counting English headlines made heavily covered countries look dangerous. Now:
  - only conflict and protest headlines count as pressure;
  - pressure is compared with the country's own daily average (after 3 days of history, capped at ×4), so a country scores high only when it is unusually busy;
  - before that baseline exists, the conflict-and-protest share of its headlines is used;
  - outages and official disaster alerts (medium or higher) still add to the score.
- **Instant OSINT at startup.** The last pulse and military-air picture are saved on your PC and shown at once, marked "saved N min ago · refreshing", until fresh data arrives.
- **Long-run soak test** (headless Chrome, 20 min, every panel started):
  - dashboard script time fell from about 21 s to 0.46 s per minute;
  - JS heap stayed flat (22 → 24 MB), event listeners 968 → 970, map markers stable;
  - server memory 200 → 101 MB; no leaks found.
- **Smoother dashboard.** Animated canvases (waveform, orbital globe) are capped at 30 fps and pause off-screen or when the tab is hidden. The camera scan line moves on the GPU. The voice panel and heatmap redraw only when they change.
- **README redesign.** A short, visual README with a banner, feature grid and screenshots; the full reference moved to `FEATURES.md`.

## 2026-12-01 — v9.4.0 · Accuracy, layout and speed audit
- **Accuracy (no unmeasured claims).** A code-wide sweep found agent lines that stated things nothing had measured, chosen at random:
  - JARVIS said "**All eight Avengers** active and synchronized" (there are ten, and nothing measures "synchronized") and "diagnostics green across the board". It now reports the measured team size, how many agents are working, and CPU and memory.
  - CAPTAIN said "all units reporting on schedule". It now gives the real next meeting from the connected calendars, or says honestly that no calendar is connected.
  - DOOM picked at random between "the perimeter is quiet" and "still warming up". It now uses the DOOM Sentinel's measured summary.
  - STARK's "everything within tolerance" appears only when CPU, memory and disk are actually within limits.
  - BLACK WIDOW no longer guesses "no news source configured".
  - THOR's "all realms calm" and VISION's "picture remains stable" were removed.
  - Insights' "perimeter clean, feeds current" now reads "no rule triggered".
  - Also checked: the dashboard HTML has no hard-coded data values, there is no `Math.random` in any dashboard script, and the Web3 pre-launch figures are labelled "PRE-LAUNCH · CONFIGURED". A test now guards the removed phrases.
- **Layout audit:** automated checks at 1920, 1600, 1440, 1366, 1024, 768 and 375 px.
  - Checked for page overflow, elements spilling out of their panels, overlapping sections, overlapping items in every grid and flex container, empty panels, and broken values on screen ("undefined", "NaN", "null", "[object Object]", "Invalid Date").
  - Result: clean. The two "spills" first reported were content inside collapsed sections that the browser hadn't re-measured.
  - Fixed the one console error: alert vibration is no longer attempted before the first tap.
- **Speed:**
  - **Shared TLS context** (`nethttp.py`). Building an httpx client loaded the whole CA bundle synchronously, measured at 250–420 ms, and BUCS builds clients in about 40 places. Each one froze the server, so unrelated requests stalled about 1.2 s during dashboard load. Clients now reuse one context: ten clients take 163 ms instead of 2.5–4 s. Certificate and hostname verification stay on (a test confirms an expired certificate is still rejected).
  - **Compression** of large responses. The stylesheet goes from 227 KB to 43 KB and the map GeoJSON from 152 KB to 41 KB. Event streams are excluded.
  - **Request coalescing** in the dashboard. Panels asking for the same `/api` data at the same moment share one request (four identical calls on every load before).
  - **Single-flight** for the local-model list, and a 30 s back-off when Ollama isn't running. On Windows a refused local connection costs about 2 s, and every AI Control Center refresh used to wait for it.
  - **Result on a warm reload:** 61% less data transferred (about 1,950 KB down to 767 KB), the slowest 10% of data requests 1,180 ms down to 188 ms, median 119 ms, full page load 473 ms.
- **CI workflow:**
  - The Tests workflow skips website-only and docs-only pushes (every "release vX" commit). Website claims are still guarded by the Pages workflow's `tests.test_site`.
  - A newer push cancels a superseded run.
  - Runs have a 30-minute limit.
- **Tests:** `tests/test_v94.py` (6).

## 2026-12-01 — v9.3.0 · Intelligence layer: correlation engine, watch zones, time machine, situation brief, my trips, camera motion
- **fix: removed the pointer-driven 3D card tilt** and every hover effect that moved an element (cards, stats, agenda/news/inbox rows, buttons).
  - Tilting moved buttons under the cursor while you aimed, which made clicks miss in several sections.
  - A transformed card also traps fixed-position dialogs inside it (for example the Connections Hub sign-in).
  - Cards now glow on hover without moving. A test keeps any `:hover … translate` from coming back.
- **fix (CI): the GitHub "Tests" workflow had failed on Linux, Windows and macOS since v9.2.0.** `test_computeruse` assumed the optional `anthropic` SDK was installed; v9.2.0 stopped installing it by default. The test now provides a stand-in. The release gate runs the whole suite with `anthropic` blocked, as on CI.
- **feat: CORRELATION ENGINE** (`correlate.py`). Every 2 min, explicit rules join separate feeds into **incidents** with their evidence chain and an honest confidence. Incidents open, update, close (kept 24 h) and alert at high severity. The rules:
  - cable risk: an M6+ quake or severe disaster within 250 km of a cable route. LOW on its own; MEDIUM with a same-country outage.
  - disaster + outage: LOW, because a country match alone can't prove a link; MEDIUM only when the event is critical.
  - developing crisis: ≥2 conflict/protest headlines plus an outage or a severe hazard.
  - military emergency near a severe event.
  - major event: a severe event while disaster news is surging.

  Earthquakes count by magnitude (M6+), not by the feed's "significant" label.
- **feat: WATCH ZONES** (`zones.py`). Circles around the places you care about. Each event alerts once (dashboard alert plus Time Machine):
  - hazards and official alerts inside the zone;
  - dangerous weather from one batched Open-Meteo call (rain ≥ 7.5 mm/h, heat ≥ 40 °C, cold ≤ −15 °C, wind ≥ 62 km/h, thunderstorms);
  - military aircraft emergencies;
  - incidents.

  Zones are stored only in `.update/zones.json`. With LIVE TRACK, "you entered / left Home" is worked out in the browser, so your position still never leaves it.
- **feat: TIME MACHINE** (`timemachine.py`). A 7-day local SQLite record:
  - the first sighting of every hazard and outage;
  - OSINT emergencies and surges, DEFCON changes;
  - device-mesh and agenda changes;
  - incidents, zone alerts and camera motion;
  - metrics (DEFCON, military airborne, active hazards, incidents, devices online, privacy and cyber scores).

  The panel has a stacked timeline per channel, sparklines, replay of any hour, and "what happened overnight?".
- **feat: SITUATION BRIEF** (`brief.py`).
  - One brief built from the whole dashboard: agenda, changes, weather, zones, incidents, world, security, devices, trips, and everything since the last brief.
  - Each section names its source; empty sections are left out.
  - Spoken at your morning and evening times (08:00 / 20:00 by default; times and speech configurable). It can be read aloud in the browser and printed to PDF, and earlier briefs are kept.
  - The old 08:30 executive briefing is now text-only, so mornings aren't spoken twice.
- **feat: MY TRIPS** (`trips.py`).
  - Flight numbers found in your connected calendar and mail. They are matched only for 60 known airlines, and only when the text uses travel wording, so "AI 2025 summit" is not a flight.
  - Tracked live by ICAO callsign on adsb.lol (36 h before, 12 h after; undated mail flights only for 3 days).
  - Shown on EARTH, with an alert if your flight squawks an emergency.
- **feat: CAMERA MOTION WATCH** (Device Mesh).
  - Arm any IP camera and set sensitivity 1–10. Frames are compared locally by pixel change (no recognition of people or faces) every 5 s, at most one event per minute.
  - Frames are saved under `.update/mesh_motion/` (last 40 per camera).
  - Motion while you're away (presence) raises a DOOM alert.
- **fix:** the OSINT summary no longer reports "0 military aircraft" before the first fetch ("not fetched yet").
- **Agents:** new `incidents`, `timeline` and `trips` facts sections. Voice:
  - "brief me" (CAPTAIN)
  - "what happened overnight?" (VISION)
  - "any incidents?" (DOOM)
  - "where is my flight?" (HAWKEYE)
  - "add a watch zone"
- **Website:** four more "live inside the dashboard" cards (12 in all). **README:** intelligence layer.
- **Tests:** `tests/test_v93.py` (13).

## 2026-11-30 — v9.2.1 · Privacy Shield labels found by the clean-install check
- A clean install of v9.2.0 from the website (new folder, new venv, no reuse) confirmed the fixes: pip completes, `anthropic` is not installed, setuptools 84.2.1. Its Privacy Shield still showed three news hosts as unlabelled: Hacker News (`hn.algolia.com`), BBC feeds (`feeds.bbci.co.uk`) and FeedBurner RSS. They are now labelled.

## 2026-11-30 — v9.2.0 · OSINT THEATRE, DEVICE MESH, fresh-install fixes, new website loader
- **Fresh-install audit.** The live `bucs-latest.zip` was downloaded and installed the way a customer would, run on a separate port, activated with a signed test licence and audited. All 270 endpoints, all 13 panels and every website claim were checked. Fixed:
  - **pip install failed on Windows** in a nested folder: `anthropic`'s ~140-character internal paths exceed the 260-character limit without long-path support. It is optional (Computer Use's native adapter, used only with `ANTHROPIC_API_KEY`), so it is no longer installed by default. The launcher's failure message now suggests a short folder such as `C:\BUCS`.
  - **Every new install was flagged by the cyber analyst** because Python 3.11 venvs ship `setuptools` 65.5 (path traversal and command-injection CVEs). The launchers now upgrade setuptools, and `requirements.txt` pins `setuptools>=78.1.1` (existing installs pick it up on update).
  - The Privacy Shield labels Smithsonian volcano reports and the connectivity check (previously "unlabelled").
- **feat: OSINT THEATRE** (`osint.py`, new panel). World Monitor-class intelligence, using free keyless sources verified live:
  - military aircraft on ADS-B (adsb.lol), grouped by theatre and role, with emergency squawks;
  - a GDELT news pulse across five topics with SURGE ratios and headline hotspots;
  - an indicative **Country Risk Index** with every factor shown;
  - TeleGeography **submarine cables** on the map, plus **cables at risk** (M6+ quakes and severe disasters within 250 km);
  - **live news TV** (9 verified official channels, privacy-enhanced embed, plays on click only).

  GDELT is paced at one request per 12 s with real back-off on 429 responses. Feeds are demand-driven. Polymarket, the GDELT GEO API and UCDP were evaluated and left out: blocked from this network, missing, or needing a key.
- **feat: DEVICE MESH** (`devicemesh.py`, new panel). Everything connected, grouped by function (SEE · SENSE · CONTROL · COMPUTE · MOBILE · NETWORK · THIS PC), watched every 15 s:
  - IP cameras by snapshot or MJPEG URL: private-LAN only, credentials stay server-side, frames are proxied through BUCS, with basic and digest auth.
  - ONVIF WS-Discovery and a live camera wall.
  - Browser-linked Bluetooth LE (heart rate, battery, temperature), Web Serial line monitor, gamepads, and this PC's cameras and microphones.
  - Smart devices, fleet nodes, the phone line, LAN discoveries and this PC's hardware are aggregated automatically.
  - A **mesh pulse** (online, offline, new) is told to the agents. An unconfigured phone line reads "not set up", not "offline".
- **Agents:** new `osint` and `mesh` facts sections. Voice: "give me an intel brief" (DOOM) and "is anything offline?" / "device mesh status" (JARVIS).
- **Website:**
  - The roadmap section is **removed** and replaced by **LIVE INSIDE THE DASHBOARD**: 8 cards for features shipping today, each naming its data sources.
  - The loading screen is rebuilt as **UNIFICATION**, a canvas sequence. A dotted globe assembles, the ten agents arrive on orbit and beam into the core, and eight systems tick online over a radar sweep, ending "UNIFIED · ALL SYSTEMS NOMINAL" with an iris-open reveal.
  - It finishes in under 3 s, can be skipped with a click or key press, respects reduced motion and can never trap the page.
- **README:** OSINT Theatre, Device Mesh, Windows short-path tip.
- **Tests:** `tests/test_v92.py` (13).

## 2026-11-30 — v9.1.0 · CONNECTIONS HUB: sign in once, always up to date, every agent informed
- **feat: CONNECTIONS HUB** (`connectors.py`, new dashboard panel). Each account is a one-time, read-only sign-in. A background loop then re-syncs every 5 minutes:
  - **Google** (Calendar · Gmail · Tasks): the existing sign-in. Its app file can now be uploaded in the panel, or shipped once in `connectors_public.json`, so users never handle `credentials.json`.
  - **Microsoft 365 / Outlook** (calendar · mail · To Do): device-code sign-in. BUCS shows a short code and you approve at microsoft.com/devicelogin. No password is typed into BUCS.
  - **GitHub** notifications: device-code sign-in at github.com/login/device.
  - **Bluesky** notifications: handle + app password. Main passwords are refused, and only session tokens are kept.
  - **Mastodon** notifications (any server): BUCS registers itself on your server and the approval redirects back to the dashboard. The `state` value is checked.
  - **Any calendar by ICS link** (iCloud, Outlook.com, Zoho, Proton, school/work). Supports recurring events (DAILY/WEEKLY/MONTHLY/YEARLY, INTERVAL, COUNT, UNTIL, BYDAY), EXDATE, overrides, time zones and all-day events. The link must be a public https address; local and private addresses are refused.
  - **Honest "not possible yet" list:**
    - X: needs a paid API plan.
    - Instagram and Facebook: business or creator accounts only, after Meta's app review.
    - WhatsApp: no personal-account API.
    - LinkedIn: no personal feed or messages for third-party apps.
  - **Security:**
    - Tokens are kept in `.update/connectors.json` (git-ignored) and are never returned by any endpoint.
    - Connecting, disconnecting and syncing are commander only and audited.
    - Disconnecting deletes the tokens and removes that account's data from the dashboard at once.
- **feat: unified agenda.** Events, mail and tasks from every connected account merge into AGENDA / INBOX / TASKS, each labelled with its source. A Google re-sync no longer drops other accounts' events.
- **feat: AGENDA CHANGE FEED.** New, moved and cancelled meetings and new mail are recorded after each account's first sync, so start-up doesn't flood it.
  - They show in the hub and the event log.
  - The AGENDA panel refreshes instantly.
  - A change to a meeting in the next 3 hours raises a dashboard alert.
- **feat: agents stay informed.**
  - Every agent receives an **[AGENDA UPDATES]** note with the changes it hasn't heard yet. It arrives once per agent, within two hours of the change, injection-shielded.
  - The `agenda` facts now include the connected sources and recent changes.
  - A new `connections` facts section covers accounts, sync status, social notifications and changes.
  - Voice: "what changed in my agenda?" (CAPTAIN answers), "connect my Outlook / GitHub / Bluesky…".
- **Privacy Shield** labels Microsoft Graph, Microsoft sign-in, Bluesky and iCloud hosts.
- **Docs:** README (Connections Hub, owner one-time app-ID setup), website capability card, `connectors_public.json` with step-by-step registration notes.
- **Tests:** `tests/test_v91.py` (14), all offline with faked providers:
  - ICS parsing;
  - the private-address guard;
  - change detection;
  - agents told once;
  - the Bluesky, Microsoft device, GitHub, Mastodon state and ICS flows;
  - no token appears in any response.

## 2026-11-30 — v9.0.0 · 🌍 EARTH globe, ◉ LIVE TRACK, 3D region data, GitHub Pages only
- **feat: 🌍 EARTH mode** on the global activity map, now the default satellite mode. It is a Google-Earth-style 3D globe:
  - MapLibre globe projection;
  - a deep-space sky, an atmospheric limb and horizon haze;
  - Esri imagery on real AWS Terrarium terrain, with place labels;
  - OpenStreetMap 3D buildings as you descend. Terrain switches off from zoom 14 so the camera never sinks into hills.
- **feat: 🌐 GLOBE / FLAT** switch for every satellite mode (remembered per browser).
- **feat: ◉ LIVE TRACK ME** (`static/livetrack.js`): real-time tracking of the commander's own position on the global, India, Telangana and Disaster maps. It uses the browser's high-accuracy location (GPS where available).
  - A position dot that glides between fixes, a heading cone, an accuracy circle and a trail.
  - FOLLOW mode, and a heading-up 3D **NAV VIEW** (pitch 62°, zoom 16–17) for travelling.
  - Live speed, heading, accuracy with an honest quality label, altitude and distance travelled.
  - A jump filter, so a much worse Wi-Fi fix can't teleport the dot.
  - It keeps the screen awake while tracking, where the browser allows it.
  - **Privacy:** the position never leaves the browser tab. There is no request, storage or URL use; a test enforces it. The agents only see on/off, fix count, accuracy and speed.
- **feat: India and Telangana maps.**
  - **▲ 3D DATA** towers: each state or district is extruded by its live reading.
  - A state/district/city **search**.
  - A ◉ live-track button.
  - Compact cards in the narrow panels.
- **fix:**
  - A map's fallback full-screen (when the browser refuses the Fullscreen API) was trapped inside its panel and covered by other panels. The map now moves to the page root while expanded and returns afterwards.
- **voice:** "switch the map to earth", "track my location live", "start navigation mode", "stop tracking", "show the Telangana map in 3D".
- **Website hosting: GitHub Pages only.**
  - Removed `.github/workflows/netlify.yml`, `netlify.toml` and the legacy `site/` mirror (17 duplicate files, including release zips).
  - `tools/release.py`, `tools/make_upi_qr.py`, `.gitattributes` and the site tests now use `docs/` only.
  - Every Netlify link now points to https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/: the dashboard's WEBSITE link, the agents' "open the BUCS website", the news user-agent and the README.
- **docs:** the README is rewritten with accurate v9.0 information: ten agents, the maps, DOOM's defences, install and plan, security and tests. CLAUDE.md, PROJECT_CONTEXT.md, ROADMAP.md and SAAS_PLAN.md are updated for GitHub Pages.
- **Website:** EARTH and LIVE TRACK mode cards; 3D data and search on the region-map card.
- **Tests:** `tests/test_v90.py` (6).

## 2026-11-27 — v8.9.0 · DOOM SENTINEL: intrusion watch, code integrity, injection shield, DEFCON
- **feat: DOOM SENTINEL** (`doomsentinel.py`, new DOOM panel). It is a live defence layer on top of the cyber analyst, the Privacy Shield and the DOOM GATE. Everything is measured on this machine.
  - **INTRUSION WATCH:** records every request the perimeter refuses:
    - unauthenticated remote API calls;
    - requests made while remote access is off;
    - cross-site and DNS-rebinding attempts stopped by the origin guard;
    - failed logins and locked-out sources.

    It keeps only the IP, the path without its query string, the reason and the time, in memory. It never keeps headers, cookies, tokens or bodies. It shows a 24-hour hourly chart, the top sources and a breakdown by kind. 12 refusals from one source within 5 minutes raise an **intrusion-burst alert** and an audit entry. The perimeter's decisions are unchanged: `main.py` only reports them through `_perimeter_event`.
  - **CODE INTEGRITY:**
    - The security-perimeter files are SHA-256 fingerprinted at start. A change on disk while BUCS runs is **TAMPER**: a critical alert plus an audit entry.
    - Every 5 minutes, `git status` lists code changed outside a commit and **new untracked executables or scripts** in the app folder.
    - Run it on demand with INTEGRITY CHECK. After reviewing a change, ACCEPT CURRENT CODE (commander only, audited) makes it the new reference.
  - **INJECTION SHIELD:** every block of dashboard facts handed to an agent is screened. Phrases matching any of 8 patterns are replaced with "[instruction removed by DOOM]" and counted per source:
    - override and role-hijack phrases;
    - jailbreak markers;
    - fake system tags;
    - prompt extraction;
    - data exfiltration;
    - piped shell one-liners and encoded PowerShell;
    - tool hijack.

    Only the pattern name and source are recorded, never the text.
  - **DEFCON 5 to 1:** one threat level from tamper, intrusion bursts, critical findings, the cyber-analyst score, code changed outside a commit, the refusal rate, injections and the privacy score. Every reason is listed.
- **DOOM, upgraded:**
  - DOOM's standing brief now starts with the Sentinel.
  - DOOM answers "what's our DEFCON?", "any intrusions?" and "is the code intact?" (the last one runs a live integrity check).
  - A new `sentinel` facts section is readable by every agent.
  - The DOOM GATE now treats `doomsentinel.py` as security-perimeter code: any self-written change to it needs your review.
- **API:** `GET /api/sentinel`, `POST /api/sentinel/scan`, `POST /api/sentinel/rebaseline` (both POSTs are commander only).
- **Website:** DOOM gains INTRUSION WATCH, CODE INTEGRITY, INJECTION SHIELD and DEFCON cards. The rule now reads "Sentinel watches · DOOM scans · BOB signs · you approve".
- **Dashboard:** voice/agent dashboard targets for `sentinel`, `india` and `telangana`.
- **Tests:** `tests/test_v89.py` (9), including an end-to-end check that a cross-site attack on the running server is refused and recorded.

## 2026-11-27 — v8.8.0 · Immersive INDIA, TELANGANA and DISASTER RESPONSE maps (and the first release of v8.7.0)
v8.7.0 below was finished but never published on its own. It ships in this release.
- **feat: immersive INDIA and TELANGANA maps.** The two side maps beside the global activity map are now full MapLibre satellite maps.
  - They have the same nine imagery modes as the global map: SATELLITE, HYBRID, 3D TERRAIN, 3D CITY, NIGHT, TODAY, TOPO, DARK and ◉ LIVE (the newest geostationary frame plus rain radar, each with its capture time).
  - They show the official boundaries: 36 states/UTs and 33 Telangana districts. `tools/geo_lonlat.py` converts the existing projected outlines exactly; the result is `static/geo/india_ts_ll.json`.
  - **Live info points:** every state and district carries the current Open-Meteo weather and CAMS air quality, measured at the polygon's geometric centre and labelled that way. India also has 14 metro cities. The data comes from one batched request, cached for 10 minutes (weather) and 30 minutes (air).
  - **Live choropleth:** colour the map by TEMP, RAIN, AIR, WIND or ALERTS. Hover a region for its value; click it for a live card with weather, air quality and the active alerts inside its border.
  - **Hazards inside the boundary:** USGS, GDACS, NASA EONET and NDMA SACHET alerts, found by point-in-polygon on the official outline, plus events near it. High and critical alerts pulse.
  - **✈ Aircraft overhead** from the OpenSky data the global map already fetches, with no extra API call.
  - **▶ TOUR:** a cinematic fly-through with the live card at each stop. Extremes readout (hottest, coolest, worst air, wettest, alerts) with fly-to buttons. Orbit, tilt and fullscreen.
  - **Fallback:** the classic SVG maps remain when WebGL or the CDN is unavailable.
  - Backend: `regionmap.py`, `GET /api/regionmap/{india|telangana}`.
- **feat: DISASTER RESPONSE tracking map.** The equirectangular SVG map is now an immersive MapLibre map (DARK by default, with eight imagery modes including ◉ LIVE radar over storms).
  - Severity-sized events, with pulsing rings on high and critical ones.
  - **Storm, cyclone and volcano tracks** from NASA EONET (the disaster feed now keeps each event's path).
  - Density **HEAT** map, **6 H / 24 H / 3 D / ALL** time windows, and a near-me radius ring.
  - **◉ FOLLOW NEW** flies to each new high-severity event as it arrives. Also ◎ ME, ⚠ WORST and ▶ TOUR, plus a live tracking line showing totals, tracks, the newest event and the count of new events since the page opened.
  - Clicking a list item flies the map to it. The existing filters dim the map too.
- **feat: voice and agents drive the new maps.**
  - Example commands: "switch the Telangana map to live", "show air quality on the India map", "tour Telangana", "show aircraft over India", "switch the disaster map to night lights".
  - A new `regions` dashboard-context section lets every agent answer "which Telangana district is hottest?" or "how is Warangal?" from the live map data.
- **engine:** `static/immersivemap.js` is one shared map engine for all three maps. It loads lazily when the map scrolls into view.
- **fix:** MapLibre's stylesheet made the map container `position: relative`, collapsing it, and `[hidden]` overlays with `display: flex` stayed visible. Both are now guarded.
- **Website:** new INDIA · TELANGANA live state grids and DISASTER RESPONSE tracking-map cards.
- **Tests:** `tests/test_v88.py` (9).

## 2026-11-27 — v8.7.0 · BOB joins as the 10th agent, DOOM's Privacy Shield and self-development guard, security hardening
- **feat: BOB (Bobbiey), the supreme orchestrator and 10th agent.** BOB is the commander's own AI counterpart and sits above the team.
  - Oversees every agent, the recursive self-development loop and DOOM's security verdicts.
  - The only agent that may sign off a system-level change, and only together with the commander's approval.
  - Wake words: "Hey Bob", "Bobbiey". Questions about approvals, oversight and team status are routed to BOB.
  - Has a standing brief (self-development, cyber analyst, missions), a local measured briefing, a speaking slot and orchestrator patrols.
- **feat: DOOM GATE.** DOOM scans every self-written code change before it can deploy, in both the evolution loop and engineering mode. The scan is static analysis of the exact bytes and only judges the lines being added.
  - **BLOCK:** touching private files, embedding credentials, `eval`/`exec`, `shell=True`/`os.system`, unsafe deserialisation, disabled TLS verification, or recursive deletes.
  - **REVIEW:** security-perimeter code, new outbound hosts, new subprocess calls, or widened CORS.
  - BOB never signs a BLOCK, and signs a REVIEW only with the commander's explicit acknowledgement.
  - In engineering mode, a blocked change is reverted automatically.
  - The evolution panel shows DOOM's verdict and BOB's sign-off.
- **feat: PRIVACY SHIELD**, a new DOOM panel where everything is measured on this PC:
  - Every remote host the BUCS process is connected to, live, labelled by the hostname BUCS itself requested. Unknown hosts are flagged UNLABELLED.
  - Private files on disk (names and sizes only), each checked against git's ignore rules.
  - Where AI prompts go (local or cloud).
  - Remote-access state.
  - A privacy score with each deduction explained.
  - DOOM answers "who is BUCS talking to?" and "privacy report" from this data, and every agent can read it.
- **security:**
  - Upgraded **MapLibre GL to 6.4.1** in both the dashboard and the website (GHSA-jrc7-96c5-q579, attribution XSS). It is now loaded as an ES module, and all nine satellite modes were verified.
  - Upgraded **python-dotenv to 1.2.2** (GHSA-mf9w-mj56-hr94; BUCS only used `load_dotenv`, so it was not exposed).
  - **Pinned** the floating CDN versions (d3, topojson-client, world-atlas) to exact releases, to close a supply-chain risk.
  - Dashboard facts given to the agents are now explicitly marked as **data, not instructions**, as a prompt-injection guard.
  - Integration audit: the loopback-only perimeter, password-gated remote access, and CSRF and DNS-rebinding guards were confirmed for every state-changing endpoint. An OSV audit found 0 known vulnerabilities in the remaining dependencies.
- **Website:**
  - **Ten agents** throughout: BOB in the roster, the hero stats and the command core.
  - DOOM's Privacy Shield and self-development guard cards.
  - "DOOM scans · BOB signs · you approve."
- **CI:** a new `Publish website (Netlify)` workflow deploys `docs/` to avengers-bobbiey.netlify.app on every push, once the `NETLIFY_AUTH_TOKEN` repository secret is added. Until then it skips cleanly.
- **Tests:** `tests/test_v87.py` (15). It caught and fixed a path-normalisation bug that would have let the gate miss `.env` and `.update/`.

## 2026-11-27 — v8.6.0 · Agents see and drive the dashboard, shared memory, voice modes, more map modes
- **Agents see your screen.** The open dashboard reports each panel's title and visible text, plus the map view, mode and selection, the theme and any open dialog.
  - Agents read this through a new "On screen now" section, so "what does the world clocks panel say?" is answered from what's displayed.
  - Every panel title has a **◇ ASK** chip that asks an agent about that panel.
  - The report is bounded and scrubbed, and goes only to this BUCS server.
- **Agents drive the dashboard by voice or chat**, using the same functions as the buttons:
  - "Switch the map to live satellite / today / topo / dark / 3D globe."
  - "Show Tokyo on the map" (geocoding by Open-Meteo) and "show me my location."
  - "Doom theme," "camera full screen" and "scroll down."
- **One shared memory of the commander.** "Remember that I prefer short answers" is stored once and every agent sees it on every reply. "Forget …" removes it for all of them.
- **Voice modes are now three separate switches** in a bar under the orb:
  - **CONVERSATION:** ON means agents listen to the room. OFF means only "Hey Jarvis…" at the start of a sentence reaches them.
  - **HANDS-FREE:** ON means no wake word is needed. OFF means you say an agent's name.
  - **AGENT VOICES:** mute every agent; replies stay on screen.
  - Voice commands: "mute all agents," "unmute agents," "hands-free on/off."
- **fix:** the long voice status no longer spills across the orb. It lives in the new voice bar.
- **Computer Use by voice** now understands natural phrasings ("on my computer, open Notepad and type…", "… on my laptop for me"). A spoken confirm, sensitive-step approvals and STOP still apply.
- **Global Activity Map:**
  - **📍 MY LOCATION** in every view: exact when the browser shares its position, otherwise the dashboard's city, labelled as such.
  - New satellite modes:
    - **TODAY:** NASA's newest daily pass, dated by GIBS, which fades to sharp archive imagery up close.
    - **TOPO:** a topographic map.
    - **DARK:** a dark tactical canvas.
- **Website:**
  - The "YOU" core is redrawn: a solid hexagon with a crisp label and the caption on its own pill, so nothing overlaps.
  - The voice section now covers dictation, conversation and hands-free, screen awareness, dashboard control, shared memory and Computer Use by voice.
  - The map section lists the new modes and the LIVE close-up.
  - The launch section is removed, and the loader says nine agents.
- **Tests:** `tests/test_v86.py` (15 tests).

## 2026-11-27 — v8.5.1 · Conversation ON/OFF, roomier command bar, steady clock, website polish
- **Conversation ON / OFF is back in the header** (replaces the "HANDS-FREE" label):
  - **ON:** just talk, no wake word.
  - **OFF is now strict.** Talk with colleagues in the room is never taken as a task. Only a sentence that *starts* with a wake phrase ("Hey Jarvis…", "Hey Doom…") reaches an agent. Names mentioned mid-sentence, bare names and the old follow-up window after a reply no longer trigger anything. After an explicit summon (a double clap, or just "Hey Jarvis"), your next sentence is still heard without repeating the wake phrase.
- **The command bar no longer overlaps:**
  - The box grows to about five lines as dictated or typed text fills it. Enter sends, Shift+Enter starts a new line.
  - The mic sits inside the box, and ▶ sits beside it.
  - The agent picker ("TO · AUTO") and the 🎙 VOICE settings moved to their own row.
  - In the narrow left panel, the recording strip shows your words on their own full-width line.
- **fix: the top-right clock no longer shifts the header every second.** The display font's digits have different widths, so the clock now reserves the widest time.
- **Website:**
  - The small globe beside "The Interface Between AI and Humans" is replaced by the **Command Core**, a flat illustration of you at the centre with the nine agents. Commands pulse out and answers pulse back, and agents hand work to each other. Hover an agent to see its role.
  - The location panel is gone. The browser now asks for location when the page opens. If you allow it, the background flies to your exact position; if not, it shows a demo location. Your coordinates stay in your browser.
  - The Doomsday countdown has been removed.

## 2026-11-27 — v8.5.0 · Voice dictation in the command bar, LIVE satellite close-up
- **feat: VOICE DICTATION** (ChatGPT-style). A 🎙 mic inside the command bar:
  - Tap it (or press Alt+M) and speak. A recording strip shows a live waveform, a timer, ✕ cancel (Esc) and ✓ done (Enter).
  - Your words land in the box as editable text. Press ▶ / Enter to send. An optional setting sends immediately instead.
  - **Local and private by default.** Whisper runs on this PC (the same model as the voice loop, shared when it is loaded). Audio is transcribed in memory and never stored, logged or sent anywhere else.
  - **Multilingual.** Auto-detects ~99 languages and shows which one it heard, or you can pick one (Hindi, Telugu, Tamil and 30 more in the menu). It can also translate to English.
  - Optional **Browser engine** that shows live words as you speak. It is clearly labelled: audio goes to the browser's speech service.
  - **New agent picker** next to the box (AUTO or any agent). Starting with a name ("Doom, scan my network…") picks that agent automatically, and @name still works.
  - Text already in the box is passed to Whisper as context, so names and context carry over.
  - The hands-free voice loop ignores what it hears while you dictate, so nothing is answered twice.
  - Clear messages explain microphone permission, missing microphones and insecure-page problems.
  - Endpoints: `GET /api/dictate/status`, `POST /api/dictate`, `POST /api/dictate/hold`.
- **feat: GLOBAL ACTIVITY MAP · ◉ LIVE mode** (SATELLITE view). The close-up now shows real live layers, each with its capture time:
  - The newest **geostationary weather-satellite frame** for wherever you are looking, refreshed every 10–15 minutes. Frames typically appear 20–40 minutes after capture.
    - Coverage: GOES-West/East (Americas), Meteosat MTG (Europe/Africa), Meteosat IODC (India and the Indian Ocean) and Himawari (East Asia and Australia).
    - At night it switches to the infrared band automatically.
    - The frame time is read from the provider, never guessed.
  - **RainViewer radar**, refreshed every 10 minutes.
  - **Live public webcams near the view.** They come from the Windy Webcams API, using your own free key, which is stored locally and never shown back.
    - Webcams appear as map markers and in a list showing each camera's image age.
    - A picture-in-picture player shows the live stream or today's timelapse.
  - The ground imagery underneath stays archival and is labelled "not live". No free source offers real-time street-level satellite imagery.
- **Tests:** `tests/test_dictation.py` (17) and `tests/test_globalmap_live.py` (13). Both run offline, with no microphone, no model download and no network.

## 2026-11-27 — v8.4.0 · DOOM, hands-free conversation, satellite map, immersive website
- **feat: DOOM joins the team.** A ninth built-in agent for cyber defense and global awareness:
  - Handles threat hunting, CVEs, exposure, hardening, phishing and scams, and global situations.
  - Cyber requests ("was I hacked?", "any CVEs?", "sitrep") are now routed to DOOM. Research and news stay with Black Widow.
  - DOOM always receives the Cyber Analyst, threat board and disaster facts, and its background reports quote only measured posture.
  - It proposes; you approve. It never claims to have run, blocked or changed anything.
  - Wake phrases: "Hey Doom", "Doctor Doom", "Dr Doom".
- **feat: HANDS-FREE conversation** (replaces Conversation Mode):
  - Just talk, back to back, with no wake word. Every sentence goes to the agent you are talking to.
  - Start a sentence with a name ("Doom, …", "Cap, …") to switch; that agent stays active. A name mid-sentence never switches.
  - "Stop" interrupts. "Go quiet" pauses, and any agent's name resumes.
  - Pauses itself after 10 minutes of silence. The delay can be set from 0 to 240 minutes, where 0 means never.
  - The header button shows who you are talking to, and every agent's card has a 🎙 TALK HANDS-FREE button.
  - Changing these settings requires the commander role.
- **fix:** agent names now match only as whole words. For example, "author" no longer wakes Thor, and "doomsday" no longer wakes Doom.
- **feat: GLOBAL ACTIVITY MAP · SATELLITE view** with five modes:
  - Satellite and Hybrid (Esri World Imagery).
  - 3D Terrain (AWS Terrarium elevation).
  - 3D City (OpenFreeMap extruded buildings).
  - Night (NASA Black Marble).
  - Live layers are plotted on top, alongside ◎ TRACK THIS DASHBOARD (honest IP-based accuracy), orbit, and fullscreen.
  - Imagery is labelled "not a live feed".
- **feat: camera fullscreen.** Use the ⛶ button, double-click, or F. The fullscreen view shows a clock and the camera label; Esc exits.
- **feat: DOOMSDAY theme and Easter eggs:**
  - A fourth theme (⬢ iron & emerald).
  - A countdown on DOOM's card to Dec 18, 2026.
  - Hidden extras to find: try the Konami code, or type "assemble" or "doom".
- **Website:**
  - The background is now an immersive 3D satellite flight that zooms from space toward a demo location, or toward your own after you click "📍 Fly to my location". Your location stays in your browser.
  - New sections: the Doomsday launch countdown, DOOM, hands-free conversation, and a preview of the satellite map.
  - The site now says nine agents, includes Easter eggs, and adds a trademark notice.
- **Tests:** a new test file for DOOM and nine new hands-free conversation tests. The existing tests were updated for the nine-agent roster.

## 2026-11-25 — v8.3.1 · Remaining edit abilities in the feature sections
- **Devices:** you can now edit a device after adding it. Change its name, room/group and connection settings from its detail view (✎ EDIT).
  - A password or token left blank stays as stored; it is only replaced if you type a new one.
  - Changed addresses are re-checked and must still be on your local network.
  - Every edit is audited. Credentials are never shown.
- **Cyber Analyst:** the scan schedule can now be changed (✎ SCHEDULE). Set how often the full scan (1–48 h) and the light check (10–240 min) run, or pause automatic scans. The change applies immediately and survives a restart.
- **Computer Use:** you can save tasks as templates, load a template back into the task box, and delete templates. Clicking a past task re-uses it. Running a task still goes through RUN TASK and every safety gate.
- Already editable before this release: phone contacts (including consent and do-not-call), AI Core memory entries, and accept-risk with undo.
- **Tests:** a new test file covers device editing, the scan schedule and templates, including restarts and observer refusals. One flaky snapshot test was made stable.

## 2026-11-22 — v8.3.0 · Custom agents, Open Intelligence, edit everything
- **feat: CUSTOM AGENTS.** Build your own team members:
  - Set name, 3-letter tag, role, persona, wake phrases, colour and icon, voice, and model (the active brain by default).
  - Choose which dashboard sections each agent may read and which AI Core tools it may use. The tier policy still applies, so destructive tools always need approval per call.
  - Start from templates, use the "test this agent" box, and duplicate, disable, export or import agents.
  - Custom agents join the Avengers roster (marked CUSTOM), answer by name in the command bar or by wake phrase, and receive only the dashboard facts they are allowed.
  - Built-in agents can't be deleted, but their persona can be overridden and reset.
- **feat: OPEN INTELLIGENCE.** A new live deck fed only by free, keyless, openly licensed public data, with every item linked to its source:
  - Air quality at your location with a 24 h forecast (Open-Meteo/CAMS).
  - WHO disease outbreak news.
  - Upcoming rocket launches (Launch Library 2).
  - Near-earth asteroid approaches (NASA/JPL).
  - Live ISS position.
  - Exchange rates (Frankfurter/ECB).
  - New arXiv papers by category.
  - The Hacker News front page.
  - Mauna Loa CO₂ (NOAA GML).
  - Public holidays (Nager.Date).
  - Sun and moon, computed locally.

  How it behaves:
  - Each source has its own cache, rate-limit-safe refresh, status and as-of time.
  - Your location is rounded to 0.1° before it is sent anywhere.
  - Real-data sparklines and a "what changed since you last looked" highlight.
  - Customisable: show, hide and reorder panels, arXiv categories, FX base currency and watch-list, holiday countries, refresh interval.
  - JARVIS answers from it: "what's the air quality?", "any launches this week?", "USD to INR?", "top arXiv papers?".
- **feat: edit the core dashboard.** Everything saves on the server, syncs across tabs and is commander-gated:
  - World clocks: add, remove, reorder.
  - Quick-access buttons: choose which ones appear.
  - Weather location: search and override.
  - World-feed sources.
  - Notes: edit in place, pin, reorder.
  - Local agenda events and tasks: create, edit, complete, delete, reorder.
  - Threat incidents: acknowledge, resolve, re-open, add notes.
  - Decisions: autonomy whitelist, restore dismissed proposals.
  - Operators: rename, change role, remove.
  - Daily deep-work goal.
- **feat: feature sections.**
  - Disaster response: near-me radius setting and mute an event.
  - Global map: saved places.
  - Feed parsers re-verified.

## 2026-11-06 — v8.2.1 · Desktop build fix
- **ci:** the Apple Silicon installer now builds on GitHub's `macos-15` image (the `macos-14` image was retired, so v8.2.0's installers could not be built). The app still targets macOS 11+. No app changes beyond v8.2.0.

## 2026-11-06 — v8.2.0 · Agents see the whole dashboard, every item links to its source
- **feat: JARVIS and every agent can read every dashboard section.**
  - Ask about anything on screen and the answer comes from that section's live data, naming the section. For example: "what did the cyber analyst find?", "any quakes near me?", "what's on the global map near India?", "last phone call summary", "which model are you using?", "dashboard overview" / "sitrep".
  - Coverage: 25 sections, each read server-side with a time budget. A failing section never breaks the others.
  - Agents also get a read-only `dashboard_read` tool.
  - Secrets, keys, IDs and full phone numbers are never included.
  - Observers see only what the dashboard already shows them.
- **feat: Computer Use from chat or voice.** "Jarvis, use the computer to …" asks you to confirm.
  - It runs only for the commander on the host machine, and every Computer Use safety gate still applies: approval before sensitive actions, pause/stop/take-over, privacy guard.
  - "Computer use status" and "stop computer use" work by voice or chat.
  - The dashboard scrolls to the panel when a task starts.
- **feat: every data item links to its original source,** opening in a new tab:
  - News and intel: the articles.
  - Disasters: USGS, GDACS, NASA EONET, NDMA SACHET, CVE/KEV pages on NVD, IODA, and the service status pages.
  - Global map: flights on ADS-B Exchange, satellites on N2YO/CelesTrak, space weather on NOAA SWPC.
  - Weather: Open-Meteo.
  - Your accounts: calendar, tasks and mail open in Google.
  - Cyber findings: OSV and NVD.
  - Evolution research: PyPI.
  - Chat answers: live-fact citations.

  Data from this machine has no web page, so it is labelled with its real source instead of a made-up link. Only http(s) links are allowed, all opened with `noopener noreferrer`.
- **fix: text buttons no longer spin on hover.** RECONNECT NOW, TEST and the edit buttons were rotating 120°; only the ↻ refresh icons rotate now.

## 2026-11-04 — v8.1.0 · Cleaner header: centred UCS title, new system controls, mic modes removed
- **Removed: the mic ON / SLEEP / OFF / TALK section (owner decision).**
  - The microphone always listens for its wake words, as before v7.9.
  - Removed with it: the header buttons, the keyboard shortcuts, the `/api/voice/mic` and `/api/voice/talk` endpoints, and the spoken and typed "mic off / go to sleep / wake up" commands.
  - A previously saved mic choice is no longer read.
- **UNIFIED COMMAND SYSTEM is pinned to the exact centre of the header** at every window width, and glides as the window is resized.
  - On narrower windows it moves to its own centred row instead of disappearing.
  - The header never makes the page scroll sideways.
- **Redesigned system controls:**
  - The version chip has a hex emblem and status light, and shows UP TO DATE, UPDATE (pulsing green) or DEV BUILD.
  - The power core has an orbiting ring and a crisp power icon.
  - Shutting down now asks in an in-theme confirmation instead of the browser's pop-up. It closes with Esc, Cancel or a click outside.
- **Dashboard:** the logo tooltip no longer carries the old "= Avengers" collaboration line.

## 2026-11-04 — v8.0.1 · Every click updates everywhere and is saved
- **fix: LLM CORE badge under the orb now follows the active brain.**
  - It used to show the insights engine's model, and `/api/models` took about 18 s whenever Ollama wasn't running. The model list is now cached briefly and fails fast.
  - The orb tile, the insights MODEL chip, AI DIAGNOSTICS, Local AI, AI BRAIN ROUTER, the service grid and the LLM SWITCH all update within about 0.2 s of a switch made from any panel, tab, voice or typed command.
- **fix: settings changed in one tab now update every open tab**, through one server sync message. This covers:
  - the brain and its providers
  - notes and productivity
  - role and operators
  - decisions and autonomy
  - licence and commander profile
  - fleet code
  - self-heal
  - AI Core routing, memory, agents, workflows and plugins
  - evolution settings
- **fix:** after a lost connection, the dashboard re-reads every shared setting so missed changes aren't lost.
- **fix: forms keep what you are typing.** The phone settings, AI Core routing and folders, the devices MQTT box and the Computer Use model no longer lose unsaved edits on the periodic refresh, and save buttons show a saving state.
- **feat: typed commands.** "Jarvis, switch the brain to ollama" and "mic off / sleep / wake up" now work from the command bar, not only by voice.
- **fix: the mic pill** shows MIC OFF or SLEEP instead of READY.
- **fix: the audio mute/volume and conversation toggles** show the server's real state, even when a request fails.
- **feat: remembered view choices.** The clock popover (stopwatch, timer, last tab), camera choice, disaster filters, map mode and layers are remembered. Theme and clock settings follow across tabs.
- **feat: Evolution LOOP SETTINGS** control (heartbeat, evaluation window, test interval) that takes effect immediately.
- **fix:** critical and high cyber-analyst findings now reach the threat feed and count toward the threat matrix's security score.
- **fix:** SHOW ON MAP from disaster and threat cards now finds the right point.
- **Website:** removed the "Stark Industries × Bobbiey = Avengers: a collaboration…" line.

## 2026-11-04 — v8.0.0 · Desktop apps, Computer Use, Phone agent, Evolution loop, AI Core, Global Activity Map
- **feat: DESKTOP APPS for Windows, macOS (Apple Silicon + Intel) and Linux:**
  - Each installer bundles its own Python 3.11, so customers don't need to install anything first.
  - Windows: per-user installer (no admin) with Start Menu and Desktop shortcuts and a clean uninstall that keeps your data.
  - macOS: `BUCS.app` in a DMG, with a Dock menu (Open Dashboard, Show Logs, Quit).
  - Linux: `BUCS-Linux-x64.AppImage` (glibc 2.35+), which adds a menu entry.
  - Every installer is built and then install-, launch-, update-, rollback- and uninstall-tested on clean GitHub runners for every OS. It is published only when every test passes.
  - The website detects your OS and offers the matching download, with install steps and system requirements.
  - Signing status: the builds are not yet signed with Apple Developer ID or a Windows certificate, so macOS asks for "Open Anyway" once and Windows SmartScreen asks for "Run anyway" once. Signing switches on automatically once the owner's certificates are added.
- **fix: macOS zip package:**
  - `Start BUCS.command` is executable and finds Python 3.10+.
  - It explains clearly when only Apple's Python 3.9 is present.
  - Windows-only tools are no longer called on macOS or Linux.
- **feat: COMPUTER USE agent:**
  - Sees the screen and acts on it, using the Claude CLI, the Anthropic API or a local Ollama vision model.
  - Before any sensitive action (payments, credentials, delete, send/submit, install, settings) it pauses and asks for your approval.
  - Pause, Stop and Take over work at any time. It never types secrets, and private-file windows are never captured.
- **feat: AI PHONE AGENT:**
  - Real inbound and outbound calls through Twilio, with live transcripts, summaries, consent recording, a do-not-call list and calling hours. The AI discloses that it is an AI.
  - Calls are shown only when Twilio reports them.
  - Needs the owner's Twilio account and a public URL.
- **feat: AUTONOMOUS EVOLUTION loop:**
  - Observe → Analyze → Propose → Test in a sandbox → Request approval → Deploy → Evaluate.
  - Nothing is deployed without the commander's explicit approval and a passing sandbox. Deploys run on the owner machine only, and `.update/` is protected.
- **feat: AI CORE:**
  - Provider registry covering Ollama, Claude and OpenAI-compatible providers, with routing that explains its decisions.
  - Tool calling with permission tiers.
  - RAG memory (semantic search after `ollama pull nomic-embed-text`).
  - Agents and workflows.
  - A plugin system; third-party plugins are never auto-enabled.
- **feat: GLOBAL ACTIVITY MAP (BUPIS rebuilt):**
  - Real, live layers: earthquakes, GDACS, NASA EONET, volcanoes, NWS/NDMA alerts, internet outages (IODA), live aircraft (OpenSky), satellites (CelesTrak, with AMSAT as fallback) and space weather (Kp, aurora).
  - Every layer shows its source, time and status.
- **Dashboard:**
  - Every mock or simulated value is removed, and every card opens a detail view backed by real data, with loading, error and empty states.
  - The new header clock opens world clocks, sunrise/sunset and a stopwatch/timer.
  - The header temperature is removed; Weather has its own section.
  - The "= AVENGERS" line is removed from the brand.
- **fix: MIC ON / SLEEP / OFF:**
  - TALK works even without conversation mode.
  - OFF now actually releases the microphone, and ON reopens it.
  - The control shows loading and error states with the real microphone status.
- **Website:**
  - New high-quality 3D Earth hero and 3D system showcase.
  - Downloads for Windows, macOS and Linux.
- **Security:** Twilio webhook signatures are verified, every new endpoint is commander/host-gated, and no endpoint returns a key.

## 2026-11-03 — v7.9.0 · Mic modes, live answers, disaster response, devices, cyber analyst
- **Refocus:** Project Trillion / agent commerce is removed: the code, the dashboard card, its docs and its tests. The old ledger files stay on disk untouched.
- **feat: MIC ON / SLEEP / OFF + TALK:**
  - **SLEEP** takes only deliberate commands: "Jarvis …", an agent wake phrase, a double-clap or the TALK button. Background talk and follow-up windows are ignored.
  - **OFF** releases the microphone.
  - **TALK** (or Ctrl+Space) makes your next sentence a command. Ctrl+Shift+M toggles the mic.
  - Say "Jarvis, go to sleep", "Jarvis, wake up" or "mic off". The choice is remembered.
- **feat: accurate real-time answers:**
  - Every answer knows the real date, time, your location and the latest measured weather.
  - Questions about current events, scores, prices or office-holders are checked against live sources fetched in about 1 s: news from the last 7 days, Wikipedia and CoinGecko.
  - The answer must cite them, or say it couldn't verify live instead of guessing.
- **feat: DISASTER RESPONSE · REAL-TIME EVENTS:**
  - Live earthquakes (USGS), disasters (GDACS, NASA EONET) and Indian alerts (NDMA SACHET) on a world map, marked "near you" within 500 km.
  - Digital events: newly added actively-exploited vulnerabilities (CISA KEV), status of major services, internet outages (IODA).
  - Preparedness guidance and alerts for new severe events.
- **feat: DEVICES & CONNECTIVITY:**
  - Add and control smart devices through local APIs: Home Assistant (covering Matter, Zigbee, Z-Wave and thousands of brands), MQTT, Philips Hue, Shelly, Tasmota, ESPHome, WLED and generic HTTP.
  - mDNS/SSDP discovery.
  - Secure by design: private-network addresses only, tokens masked, commander-only and every action audited.
  - **Node connectivity** detects LAN, Wi-Fi, Tailscale, WireGuard, ZeroTier, Cloudflare Tunnel, SSH, Bluetooth and cellular, with join steps for each.
- **feat: CYBER ANALYST · AUTONOMOUS DEFENCE:**
  - Continuous real scans: dependency vulnerabilities (OSV), CISA KEV, secret hygiene, open ports, firewall/Defender and app config.
  - Keeps its threat intel and finding history up to date.
  - Proposes code fixes to engineering mode; nothing is applied without your approval.
- **security:** acting on the analyst's first scan:
  - The web framework is upgraded (fastapi 0.162, starlette 1.10). This fixes CVE-2026-48710, which CISA lists as actively exploited.
  - certifi is upgraded, removing the compromised emSign roots.
  - urllib3, oauthlib, pyasn1, filelock and setuptools are also upgraded.
  - Posture score went from 21 to 85; no critical or high findings remain.
- **website:**
  - A real-time 3D hero: an arc reactor inside a holographic globe, with the 8 agents in orbit.
  - An interactive agent constellation, capability cards that tilt in 3D, a "New in BUCS" showcase and a command-console demo.
  - Respects reduced-motion settings and works on mobile.
- **clean download:** customers now get `bucs-latest.zip`, which contains only the app in a `BUCS/` folder. No website, tests, owner tools or planning docs (`.gitattributes` export-ignore covers GitHub's zip too).
- **test:** 233 tests (mic modes, live grounding, disaster feeds, device adapters and security, cyber analyst).

## 2026-10-30 — v7.8.0 · Agent Commerce Market Radar, x402 seller, opportunity pipeline
- **feat: AGENT COMMERCE MARKET RADAR** inside the existing Project Trillion card (owner-only, read-only, `commerce/radar.py`):
  - Live evidence from the Coinbase x402 Bazaar (per-endpoint 30-day calls and unique payers), agenteconomy.to (on-chain totals), nohumans.directory (probe reliability, new APIs, what agents search for), x402-list.com, PayAPI Market and Base mainnet USDC logs (independent payer check).
  - Every figure shows its source, time, coverage and verification. Mainnet only; never summed across sources.
  - **Listing farms are detected and excluded:** 8 wallets list 77% of Bazaar endpoints with about 1 call each.
  - Niche opportunities ranked by seller-level demand, a top-20 competitor table with a BUCS score, top repeat-purchase and estimated-revenue lists (labelled EST.), failing listings, sources. Refresh at most every 30 min.
- **feat: Revenue Opportunity Pipeline:** save an opportunity with its evidence, model unit economics (always labelled estimates), approve/reject, convert to a **draft** service (never sold until it has a tested executor), track directory listings. Additive tables with a database backup first.
- **feat: x402 seller** for Website Extraction:
  - Agents pay per request in USDC: verify, then deliver, then settle **only on success**, so a failed request is never charged.
  - Booked in USDC, apart from rupees. MCP server and `/.well-known/x402` manifest for discovery.
  - OFF until the owner sets a wallet address; Base Sepolia test network by default.
  - Owner-set x402 price.
- **feat: genuine customers only:** payments from the owner's test wallets, directories' verification purchases and self-transfers are classified apart and never counted as customers.
- **feat: PayAPI listing draft:** the exact payload plus the blockers still in the way. BUCS never submits listings itself.
- **quality:** Website Extraction returns machine-readable error codes. A site's 403/429 block page or a JavaScript-only page is a failure, not a charged result. Adds clean text and a quality score.
- **security:** DNS-rebinding fix for Website Extraction. The vetted IP is the one connected to (`_PinnedBackend`).
- **docs:** `TRILLION_MARKET_REPORT.md` covers the 10 opportunities, 20 competitors with evidence, first 3 services, a customer-acquisition plan, the path to the first genuine paying agent, and the smallest changes.
- **test:** x402 (terms in both protocol versions, invalid payment, failed delivery never settled, USDC kept apart from INR, repeat buyers, discovery, off until configured, price change, test purchases never counted as customers), pipeline (owner-only, estimates only, backup before migration, never auto-deployed), radar (owner-only, rate limit, dedup, directory purchase labelling), DNS rebinding. 183 tests.
- Razorpay is unchanged: still unconfigured, test mode.

## 2026-10-30 — v7.7.0 · Self-healing core + Project Trillion (phase 1)
- **feat: SELF-HEALING · AUTONOMIC CORE** (`selfheal.py`). Every 30 s BUCS measures itself: event-loop lag, its own CPU and RAM, background tasks, scheduler, and weather/news/Google freshness and AI routing. It **repairs** what is safe: it revives crashed background tasks (now named and restartable), refreshes stale feeds and restarts a stopped scheduler. It asks the connected AI for a **grounded diagnosis** (only measured data in the prompt) and can hand that diagnosis to engineering mode, where a fix still needs your approval. **Self-restart** through the launcher is the last resort: only under the launcher (`BUCS_LAUNCHER=1`), at most once per 30 min, with no restart loops. Dashboard card plus live push; the header status lights jump to it. Real repair log, with toggleable auto-repair.
- **feat: PROJECT TRILLION · AGENT COMMERCE** (owner-only, `commerce/`, see PROJECT_TRILLION.md):
  - Service catalogue with schemas, prices and limits. Only **Website Extraction** is sold; the other 6 are honestly *planned*.
  - Hash-chained append-only ledger with separate test and live books.
  - Razorpay gateway: orders, server-side payment verification, capture, signed webhooks, refunds, settlement recon.
  - Public order/checkout/result API and owner admin: pricing, pause, limits, allowlist, agent API keys, typed-confirmation refunds, settlement sync.
  - Delivery only after the gateway confirms the right order, exact amount, INR and captured. Nothing is automatic for money out.
  - Shows "not configured" with ₹0 until Razorpay keys are added.
- **fix:** connectivity probes killed on timeout (no hung netsh/PowerShell), and `/api/connectivity` shared and cached (was 7.5 s per tab).
- **test:** `tests/test_selfheal.py` (task revival, stale-feed refresh, repair off, restart only under launcher and never looping, grounded diagnosis, live endpoint) and `tests/test_commerce.py` (11: catalogue honesty, forged signature, wrong amount, another order's payment, capture, idempotency/duplicate prevention, webhook signature/replay/re-fetch, failure → owner refund only with confirmation, ledger-only figures, tamper detection, owner-only admin, spending caps, SSRF). 163 tests.

## 2026-10-30 — v7.6.0 · Security hardening, 200× faster process monitor, weather fix
- **fix (root cause of "weather: timeout"):** the PROCESS MONITOR re-scanned every process on every request with psutil, which is O(n²) on Windows (~2 s of CPU per sweep on 358 processes). Each open dashboard polled it every 6 s, so the server sat at 100% of a core and even trivial requests took ~7 s; weather was just the panel that reported it. New `procscan.py` reads all processes in one `NtQuerySystemInformation` call (**10 ms**, verified against psutil), and one shared snapshot serves every viewer (≤1 scan / 4 s). Part of the load came from ~20 leftover headless Chrome instances started by our own screenshot scripts; those were closed.
- **weather:** identical requests share one upstream call; server timeout (8 s) now sits under the dashboard's (15 s); an outage shows the last good reading marked CACHED instead of "timeout"; a newer GPS location queues a refresh instead of being dropped.
- **security (independent review, every finding verified before fixing):**
  - **Browser-origin guard:** web pages open in the owner's browser can no longer act as the local user (CSRF), DNS rebinding is blocked by a Host allowlist, and foreign pages can't read the live WebSocket feed. `JARVIS_ALLOWED_HOSTS` adds extra host names.
  - **Vision:** the Claude CLI may Read only a private copy of the current frame (path-scoped permission rule; `--dangerously-skip-permissions` removed); client-supplied vision prompts are ignored. Verified live: it still describes the frame and refuses any other file.
  - **Engineering mode:** commander-only on every route (API, chat, voice); a fix that touches `tests/`, `.git/`, `.github/` or `tools/` is fully reverted and nothing runs; git hooks disabled for its commits/pushes; deleted protected files are restored; ship/undo no longer block the server.
  - **LLM providers:** a stored API key no longer follows a base-URL change.
  - **Fleet:** node reports rebuilt from a strict schema (stored XSS, crash on bad types, SSRF via the Ollama port); dashboard escapes those fields; constant-time fleet-token check.
  - **PIN:** operator switching can no longer bypass the commander PIN; constant-time compare + lockout after 5 wrong tries.
  - **Browser open:** only http(s) web URLs; a URL can never become a browser switch, local path or custom protocol.
  - **Data integrity:** 14 user-data writes (auth, memory, notes, operators, billing, productivity, team memory, web3…) are now crash-safe (temp file + atomic replace).
  - **Waitlist:** public endpoint size- and rate-capped.
- **test:** `tests/test_security.py` (origin guard on a live server, WebSocket origin, fleet sanitising, provider key, URL opening, weather coalescing/outage, scanner speed) + engineering-mode lock/refusal tests. 147 tests.

## 2026-10-29 — v7.5.4 · Shimmering logo, one-line header at every zoom
- **brand:** STARK INDUSTRIES × BOBBIEY now uses the shimmering gradient motion the AVENGERS title had, slightly larger (0.98rem at 1920 px, 1.1rem on wide screens).
- **fix:** zooming in (a narrower page) wrapped the right-hand header group and pushed the clock onto a second line, making the header taller. The header now stays one 70 px row from 2200 px to 1100 px (measured at 8 widths). It compacts in steps instead of wrapping: CONVERSATION → CONV, a dot-only link pill (status on hover), smaller theme buttons, the header temperature hidden ≤1450 px (the weather card still shows it), the volume slider hidden ≤1300 px (mute stays), and a narrower banner. With the banner hidden (≤1100 px) the header switches to two columns, so the right group stays on the right.

## 2026-10-29 — v7.5.3 · Header row
- **ui:** dashboard logo is a single line, **STARK INDUSTRIES × BOBBIEY** (the "= AVENGERS" row is removed; the positioning stays in the logo's hover text). The system module is now one row that fills the whole gap between the logo and the UNIFIED COMMAND SYSTEM box, at exactly the same height and top edge (40 px): live status on the left, version + ⏻ on the right. Labels adapt by width (full ≥2100 px, SECURE · LIVE at standard widths, dots with hover names on laptops). Measured at 2200/1920/1600/1366/1280 px: equal heights, nothing clipped, ⏻ always inside.

## 2026-10-29 — v7.5.2 · New brand mark + system module
- **brand:** the logo is now the equation **STARK INDUSTRIES × BOBBIEY = AVENGERS**: the collaboration that puts the power of the Avengers AI agents in people's hands, so people and AI work as one team. It is used in the dashboard (hover shows the positioning), on the activation screen, and on the website (nav logo + a positioning line in the hero).
- **ui:** a new HUD module between the logo and the centre banner holds **SECURE CHANNEL** and **LIVE TELEMETRY** as real live indicators (green while the dashboard's live link is connected and telemetry is streaming, amber otherwise), the version/update pill, and ⏻ shutdown. The banner subline is removed; it reads just UNIFIED COMMAND SYSTEM. Compact labels below 1560 px; checked at 1920/1366/1280 with nothing clipped.

## 2026-10-29 — v7.5.1 · Header layout
- **ui:** the version/update pill and the ⏻ shutdown button moved into the empty space between the AVENGERS title and the UNIFIED COMMAND SYSTEM banner, centred in that gap (measured: 40/42 px clearance at 1366 px, 158/127 px at 1920 px).

## 2026-10-29 — v7.5.0 · One-click shutdown + signed in-app updates
- **feat:** **⏻ shutdown** in the dashboard header (and on the activation screen for locked installs). It confirms, then stops BUCS the same way Ctrl+C does (agents, voice, schedules and TTS shut down through the lifespan), and the launcher window closes by itself. Host machine only.
- **feat:** **in-app updates.** A `vX.Y.Z` pill in the header turns into **UPDATE → vX.Y.Z** when a newer signed release is published (checked at boot and every 12 h, or on demand). **UPDATE & RESTART** downloads the package, verifies the owner's Ed25519 signature and SHA-256, backs up every file it replaces, never touches user data (licence, settings, memory, tokens), and restarts. If the new version fails to start, the launcher **rolls back automatically**.
- **feat:** `tools/release.py` publishes a release: it builds the package from the committed version (`git archive`, app files only, ~440 KB), signs the manifest, and writes `docs/releases.json` + `docs/releases/`. `VERSION` file added (7.5.0); the footer now shows the real version.
- **fix (caught by E2E):** `BUCS_UPDATE_URL` was read before `.env` loaded, so it was ignored. It is now read when the updater starts.
- **verified end to end** with a separate install run by the real `run.ps1`: 7.5.0 → 7.5.1 (back in 6 s, `.env` and licence kept), a deliberately broken 7.5.2 rolled back to 7.5.1 in 3.5 s, and dashboard shutdown exited the launcher with code 99.
- **test:** `tests/test_updater.py` (signature/tamper, version order, package install keeps user data + backs up, checksum and path-traversal refusal, git checkout untouched, rollback disarm, real server shutdown).

## 2026-10-29 — First-customer install guide
- **docs:** one-page A4 **BUCS Install & Activate** guide (`docs/BUCS-Install-Guide.pdf`) with real screenshots: download, Python + PATH, `Start BUCS.cmd` (incl. the SmartScreen "More info → Run anyway" step and the `Avengers-Bobbiey-UCS-main` folder name), install ID, UPI payment, activation, troubleshooting, and what's included. It uses an example install ID, never a real one. Linked from the site's Get Started section; regenerate with `tools/guide/`.

## 2026-10-28 — Privacy: QR-only payments; official India on the world map; alignment
- **privacy:** the website no longer publishes the UPI ID or payee name as text (they were in the public `payments.json` and the page). It now shows only pre-generated, amount-filled QR images per plan (`docs/pay/`, made by `tools/make_upi_qr.py`, which takes the UPI ID on the command line so it is never stored in the repo). The "open UPI app" link is gone because it carried the ID in plain text. A test blocks any UPI ID, payee name or `upi://` link from the site.
- **fix:** the world map drew India from Natural Earth's de-facto line. India is now drawn from the official boundary (same dataset as the India panel, dissolved to lon/lat: `static/geo/india_world.json`, 16 KB), and neighbours are masked underneath so no de-facto border shows through. The map now fits the panel's real shape and the inhabited band (56°S–74°N) instead of a fixed box with empty side bars. Countries show names on hover.
- **fix:** location rows split words mid-word ("SERILINGAMPALL / Y") and cut the network name at 38 characters. Rows now wrap only at spaces, with tighter letter spacing and the full network name (IP on hover). Checked at 290/260/220 px column widths and with an automated whole-page audit for split words and clipped text.
- **fix:** OPEN LLM SWITCH (and other text buttons) spun 120° on hover; only single-glyph icon buttons rotate now.

## 2026-10-28 — Live launch: install path replaces early access
- **site:** early access / waitlist removed (the product is live). New **GET STARTED** section with a download button (GitHub ZIP), requirements (Windows 10/11, Python 3.11+), and five steps from install → activation screen (install ID) → UPI payment → key → ACTIVATE. The hero and nav point to it; the pricing form links back to it for anyone without an install ID.
- **feat:** `Start BUCS.cmd` for customers. The first launch checks for Python 3.11+ (opens python.org if missing), creates the environment, installs dependencies (cleans up and explains on failure), copies `.env`, and adds a **BUCS** desktop shortcut. It no longer stops to ask for a NewsAPI key.
- **fix:** the launcher only opened the browser once `/api/status` answered, which is 402 on a locked customer install, so the activation screen never opened by itself. It now waits on `/api/license` (up to the full first-setup time).
- **fix:** "days left" rounds up, so a key that is still valid never shows "0 days".
- **verified end to end:** a copy built from exactly the downloadable files (no private files) ran as a customer, opened the activation screen with its install ID, accepted a key signed with the owner key and bound to that ID, and unlocked the dashboard and API.

## 2026-10-28 — Two plans, live UPI payments, right-column fit, Web3 hidden
- **pricing:** exactly two plans, ₹149 for 1 month and ₹1,499 for 12 months (billing.py plans = payments.json = website, enforced by a test). The issue form offers the same two terms.
- **payments live:** UPI ID decoded from the operator's PhonePe QR, plus payee name and contact email in `docs/payments.json`. The website draws an amount-filled UPI QR per plan and shows the UPI ID masked (it contains a phone number).
- **fix:** agenda and world feed were squashed to one line when the right column became fixed-height. Each block now has a real share: agenda/news grow from 150 px, inbox 76 px, vision digest 84 px (scrolls), webcam 16:9, schedule summary 2 lines. Measured: it fits 1170 px with real Google data, with no overflow.
- **fix:** the Web3 widgets now stay hidden until the module is enabled (CSS `display:grid` was overriding `[hidden]`).
- **fix:** boot jobs (first Google sync, briefings) no longer get silently skipped when the scheduler starts later than their 6-second slot. Google now syncs within seconds of boot instead of after 5 minutes.

## 2026-10-28 — One paid plan over UPI, accurate maps, new cards, layout fixes
- **feat:** **One plan, pay to use.** BUCS Pro ₹1,499/month (3 mo ₹4,497 · 12 mo ₹17,988). Customer installs stay locked until a key is activated: the API returns 402, pages redirect to a new `/activate` screen showing the install ID, the websocket is refused, and agents/voice/schedules don't start. Activation brings every system online instantly, with no restart.
- **feat:** **Owner-signed licence keys** (Ed25519, verified offline, no third party, no fees). Each key carries the customer, an expiry and an optional install-ID binding. LICENSE → **ISSUE KEY** on the owner machine signs a key, logs it, and offers copy and a pre-filled email. Forged, tampered or expired keys and keys for another install are refused. LemonSqueezy removed.
- **site:** a single plan card plus a **UPI payment panel**: scannable QR for the chosen term, an open-UPI-app link, and a "send payment details" form (email + UTR + install ID → your inbox, 0% fees). It shows "opening soon" until `docs/payments.json` has a UPI ID. The waitlist form falls back to email on GitHub Pages.
- **feat:** **AI BRAIN ROUTER** card (which route answered, share, last latency, one-click provider switch) and **MARKET WATCH** (live BTC/ETH/SOL/POL in USD + INR from CoinGecko, cached 2 min). They fill the empty grid slots beside Web3 Command Center and Community & Events.
- **fix:** India and Telangana maps rebuilt from real boundary data: official India boundary with 36 states/UTs and state lines, and Telangana with its 33 districts. Hover shows names.
- **fix:** the centre column no longer stretches or leaves gaps. It alone sets the row height (side columns scroll internally); the process/traffic row fills between 190 and 280 px; the event stream stays at 190 px.
- **fix:** LLM switch buttons (TEST clipped, pen icon spinning), empty boxes from CSS overriding `hidden`, and truncated map titles. Removed `say "hey <agent>"` from the orb on standby.
- **test:** owner-signed key suite (issue, forge/tamper, binding, expiry, public key matches the owner key), and a customer-mode server (402, /activate, forged key, websocket refused). 136 tests.

## 2026-10-26 — LLM switch, real licensing, interactive sections, website checkout
- **feat:** **LLM SWITCH** (click the LLM row / AI MODEL tile). Choose Auto, Claude, Ollama or **any OpenAI-compatible model** (presets: OpenAI, Anthropic, Gemini, Groq, OpenRouter, DeepSeek, Mistral, Together, LM Studio, custom). Each one gets **SAVE + TEST** (a real round-trip with measured latency), USE, edit and remove. Keys are stored locally and only ever shown masked. Failures fall back to the original chain.
- **feat:** **Licensing** (`licensing.py`). The owner machine (`BUCS_OWNER=1`) has everything unlocked. Customer installs run Community until a LemonSqueezy licence key is activated in **LICENSE → ACTIVATE**. Cloud brains, Google sync and engineering mode are enforced server-side. Validation runs daily with a 7-day offline grace, plus re-verify and release-seat actions. The demo edition switch is now owner-only.
- **feat:** **Every section is interactive.** All 53 section titles open an info panel: what the section is, the live values read from its real endpoint, and the data source. Nothing is invented.
- **site:** the pricing buttons read `docs/payments.json`: a LemonSqueezy checkout URL makes the plan a real BUY button with overlay checkout, and an empty one stays an honest waitlist button. Added how-buying-works steps, a bring-any-model strip, an animated featured card, and removed the "every edition is live" claim.
- **ui:** event stream fixed at 190 px; the process/traffic row takes the remaining height (shows up to 12 processes).
- **test:** `tests/test_licensing_providers.py` (12), site checkout guards; billing smoke test now asserts that customers cannot mint a paid edition.

## 2026-10-23 — Commander Memory (long-form private profile)
- **fix:** operator memory silently truncated profiles: UI input 200 chars, server 240 chars per fact, only 40 facts kept. A ~25 KB memory protocol was cut to ~200 chars.
- **feat:** `commander_memory.py` stores a full profile (paste/edit or upload .md/.txt, up to 300,000 chars) **locally only** (`commander_memory.md`: gitignored, protected from engineering-mode edits). It is split into sections; every agent request gets an always-on core identity plus the most relevant sections (dependency-free BM25-lite, title-aware, **rule sections weighted ×2** so "never reset production data" outranks descriptions). Engineering-mode diagnoses also receive the operator's rules.
- **ui:** COMMANDER PROFILE block in Operator Memory (status, editor with replace/append/clear, upload). Facts now 500 chars × 100.
- **verified:** a real 7,901-char profile became 25 sections. JARVIS answered "how should you address me", refused dropping production tables citing the operator's rules, and listed accelerator startups, all from the profile.
- **test:** `tests/test_commander_memory.py` (synthetic profile).

## 2026-10-23 — Event stream no longer grows the page
- **fix:** the previous fill fix used flex-basis auto, so every new log line enlarged the panel and the page kept extending. The stream now takes only the leftover height (flex-basis 0 + contain: size) and scrolls internally; 260 px fixed on single-column layouts. Verified: +300 lines → panel/page height +0 px.

## 2026-10-23 — Gyroscope alignment, centre-column fill, links card
- **fix:** orb gyroscope rings used three unrelated tilts (one off-axis rotateY), so they wandered around the globe. They are now concentric (measured ≤0.08 px centre offset through the spin), share one tilt, and sit at 0°/60°/120°.
- **fix:** empty frame below Process Monitor / Network Traffic. The centre panel stretches to the tallest column but the event stream was capped at 220 px; it now fills the column (capped only in single-column layouts).
- **ui:** website link moved out of the UNIFIED COMMAND SYSTEM banner into a **BUCS · ON THE WEB** card (website, GitHub Pages mirror, source).

## 2026-10-23 — Google API enablement guidance + header fix
- **fix:** a Google Cloud project with Calendar/Gmail/Tasks switched off produced a raw 403 dump. BUCS now recognises "API not enabled" per service, shows an **Enable Google APIs** panel on G with one-click links for the exact project and a Re-check & Sync button, and clears each issue as soon as that API works.
- **fix:** header items overflowed onto the UNIFIED COMMAND SYSTEM banner below ~1600 px (the right-hand group needs ~650 px). It now wraps into two right-aligned rows (29 px clearance at 1280).

## 2026-10-23 — Engineering mode, Google setup in the dashboard, digest fix, 3D layer
- **feat:** **JARVIS Engineering mode** (`devagent.py`). Say or type an issue, and JARVIS diagnoses BUCS's own code read-only with live diagnostics, proposes a fix, and applies it only on approval (edit tools, **no shell**), runs the tests, then offers Keep / Undo (reverts only its own changes) / Ship (commit + push). Secrets are restored if touched. Commander-only, audited. Dashboard ENGINEERING panel streams what it reads.
- **feat:** **G button guided setup.** Without `credentials.json` it opens a 6-step in-dashboard guide with direct Google Cloud links, accepts the downloaded OAuth client file (validated: rejects service-account keys and junk; stored locally, gitignored), then signs in.
- **fix:** Vision Digest was only written by the 08:30 briefing over the websocket, so it was empty all day and after reloads. Now a continuous real-data synthesis every 3 min, served at `/api/digest`.
- **ui:** removed LIVE COMMANDS and VOICE COMMAND REFERENCE. Added 3D orb gyroscope rings (state-tinted, mic-reactive) and pointer-tilt card depth (no layout shift; off for touch / reduced motion).
- **test:** `tests/test_devagent.py` (approval gate, undo isolation, secret restore, ship gate, routing, client-file validation).

## 2026-10-05 — Orb lights up while listening
- **feat:** the voice orb glows while BUCS hears you. Halo, ring glow and core brightness scale with the **live mic level** (measured: halo 22 → 76 px, brightness 1.10 → 1.64 from quiet to loud speech). A steady cyan **engaged** glow shows when JARVIS is waiting for your follow-up (voice.py broadcasts the window). Thinking and speaking glow in their colours. Respects reduced motion.

## 2026-10-05 — Conversation Mode + voice that hears the operator
- **fix (root cause):** background agent speech (13 utterances / 2 min) kept the mic muted **62% of the time**, discarding the operator's words. **Conversation Mode** (default on, header switch, `/api/conversation`, or by voice) voices only replies to the operator (`tts.say(channel="conversation")`), keeps ambient speech on screen, talks to one agent (JARVIS), and replies in plain spoken style. Markdown is never read aloud.
- **fix:** Whisper hallucinations and other people's chatter. Low-confidence segments are dropped (no-speech / logprob / repetition), temperature re-decodes removed (one decode took 14 s), phantom phrases ("Thank you.") ignored. In Conversation Mode "Jarvis" anywhere starts a turn, follow-ups need no name for 20 s, and unaddressed speech is ignored.
- **fix:** the mic loop no longer waits on transcription (worker queue; stale phrases dropped), which removed stalls and bursty late replies.
- **feat:** barge-in by speaking over JARVIS (loud-speech gate above his learned echo), live mic meter, `/api/voice/diagnostics` (every utterance: text, peak, gain, decode ms, outcome).
- **test:** 10 new (conversation mode, routing, confidence, phantoms, source hygiene). 104 total.

## 2026-10-05 — Real-Time Interaction & Action Engine (foundational)
- **feat:** `realtime.py` is one pipeline for voice, typed, UI, API and clap commands: received → instant ack → fast-path or delegated agent → streamed reasoning → sentence-by-sentence speech → done/failed/cancelled, broadcast live with timings. `/api/command` (non-blocking), `/api/command/cancel`, `/api/engine` (p50/p95 latency). `/api/ask` keeps its contract and now runs on the engine.
- **feat:** `intents.py` fast path, no LLM, 0–2 ms: time/date, CPU/memory/disk/battery, internet speed/latency (+ "run a speed test" with instant ack and progress), weather, news, threats, calendar, inbox, memory, vision, missions, dashboard sections, named websites, and **Windows actions** (`win_actions.py` allow-list: apps, folders, volume/media keys, lock), all audited.
- **feat:** streaming brain. Claude `stream-json` (first token ~1.9 s; stops reading at message end, cutting ~2 s from every call incl. existing ones: 5 s → 3 s) and Ollama SSE. Skips MCP connector start-up (`--strict-mcp-config`).
- **feat:** persistent Windows speaker (~1.4 s vs 2.8 s per utterance), `cancel()` barge-in in ~10 ms, real playback-start metric. New operator commands supersede old speech.
- **feat:** interruption. "stop / cancel / never mind" (no wake word needed while busy), dashboard ■ STOP / Esc / per-command ×, double clap while JARVIS speaks. Cancelling kills the CLI subprocess.
- **feat:** delegation + handoff events (JARVIS → Captain/Stark/Hulk/Widow/Hawkeye/Thor/Vision), shared conversation context across voice and text, LIVE COMMANDS console with stage chips, streaming text, timings and cancel; the summon card streams replies.
- **test:** `tests/test_engine.py` (22) + engine smoke tests. 94 total.

## 2026-10-01 — Truthful command center, real network, open news, voice + clap
- **fix (honesty):** the six header tool cards, their pop-up panels and the orb flanks showed **hardcoded fake data** ("14 SATS · 87% COV", "Project Helios" mission files, invented security logs, "1,247 calls / 1.2M tokens", "AES-256", "SEC-7", "14 SAT · 6 NODE"). All are now bound to live endpoints: AI diagnostics, **Fleet Uplink**, threat engine, **Mission Board** (orchestrator directives), audit trail, network. SHIELD says HIGH RISK, not "BREACH".
- **feat:** `netspeed.py` real network truth. Latency is a TCP round trip (was a full HTTPS timing pinned at "999"), rolling packet loss, and a real internet speed test (Cloudflare, adaptive payload, every 60 min + on-demand button). The NETWORK tile shows measured Mbps instead of the Wi-Fi PHY rate.
- **feat:** `open_news.py` keyless news. BBC World, The Hindu, Al Jazeera, The Hacker News RSS + Hacker News API, merged/deduped/interleaved, every 10 min, with article age. NewsAPI is now optional.
- **feat:** double-clap summons JARVIS (pop-up card, spoken "Yes, sir? I'm listening.", 15 s no-wake-word window).
- **fix (voice):** adaptive trigger level (a fixed 300 RMS clipped quiet speech), auto-gain before Whisper, beam-5 decoding with a short hint + hotwords (the long prompt invited hallucinations), 1.0 s end-of-speech, 12 s conversation mode after answers, and the dashboard now shows transcripts that had no wake word.
- **fix (UI):** orb ring values no longer overlap the rings. Phone layout no longer forces 587 px (map row, bottom strip, tile grid, card subtitles). `prefers-reduced-motion` support. Website link in the header banner.
- **fix:** agents no longer announce "CPU 0%, memory 0%" before the first telemetry sample.
- **test:** `tests/test_realtime.py` (clap detector, conversation mode, network loss/RTT, RSS parsing, news fallback). 69 tests.

## 2026-09-29 — Google one-sign-in upgrade + GitHub Pages
- **feat:** one G sign-in now covers Calendar, Gmail **and Google Tasks**. Sync reads every selected calendar (not just primary) with join links (Meet/Zoom/Teams), organizer, RSVP state, guest count and calendar name. The dashboard shows JOIN buttons, RSVP/calendar tags, declined meetings dimmed, and open/overdue tasks.
- **fix:** clicking G while signed in deleted the saved login and forced a new consent. It now just re-syncs. Tokens refresh with their own granted scopes.
- **ci:** `.github/workflows/pages.yml` publishes `docs/` to GitHub Pages on every push (build-stamped). `.github/workflows/tests.yml` runs the suite on every push.
- **test:** `tests/test_google.py` (8 tests, fake Google API). 57 total.

## 2026-09-29 — Voice, orchestrator fix, website, commercialization
- **fix:** the orchestrator tick crashed on every cycle when no calendar meeting existed (`f"{None:.0f}"` in an inactive rule), so Phase 2 delegation never ran on machines without Google. 3 real-tick tests.
- **feat (setup):** voice restored. faster-whisper 1.1.0 + sounddevice + numpy in the existing venv, `base` model. Wake-word/intent tests added.
- **site:** `docs/` is the canonical website (newer 4-edition pricing, phases 1–5 shipped). `site/` re-synced. Root `netlify.toml` enables Git-based deploys. Removed a "live subscription" overclaim. `tests/test_site.py` guards mirror, prices and claims.
- **docs:** `SAAS_PLAN.md` rewritten as a code-grounded commercialization plan (sellable matrix, billing gap, Web3 real vs demo, risks, path to revenue).

## 2026-09-29 — Local AI tier
- Installed Ollama 0.34.4 + `llama3.2:3b` on the dev laptop (machine setup, no repo change).
- **fix:** Claude-first routing. The latency fast path no longer lets a warm local model pre-empt Claude for agent/voice replies. Local keeps insights and failover. 4 routing tests added (36 total).

## 2026-09-28 — Test foundation + cleanup
- **fix:** switching the demo edition (`POST /api/billing/edition`) crashed with HTTP 500 (`.name` on a dict). The edition saved, but the audit entry and UI response were lost.
- **test:** `tests/test_smoke.py` + `tests/harness.py` boot a real UCS server from an isolated temp copy (no `.env`, no state files, no credentials). 32 tests total.
- **docs:** old-machine references classified. MIGRATION/PROJECT_CONTEXT mark `C:\Users\sai` and "use 3.12" as historical. README no longer claims a "mock feed". The `google_sync.py` setup comment uses the project root.

## 2026-09-28 — Claude brain restored
- **fix:** UCS finds the native Claude CLI at `~\.local\bin` when it isn't on PATH. The brain is live again (`brain_mode: llm`).
- **fix:** CLI calls run from a neutral temp dir, so the developer `CLAUDE.md` no longer leaks into agent replies.
- **fix:** text replies run tool-less (`--tools ""`): no blocked shell attempts, 40 s → ~12 s. Vision is limited to the Read tool.
- **feat:** agents receive a measured live-telemetry line, so they quote real CPU/memory figures instead of guessing.
- **test:** first test suite, `tests/test_brain.py` (stdlib unittest, 12 tests, optional live CLI check).
- **docs:** added `ROADMAP.md` and this `CHANGELOG.md`. `CLAUDE.md` updated with the ship-on-success git policy and the live dev loop.

## 2026-09-28 — Development environment restored
- Added `CLAUDE.md`, the operating manual for Claude Code on this repository (`0eef8e1`).
- Verified the repo on the new Windows machine (Python 3.11.9 venv).

## 2026-09-02 — Migration tooling
- Laptop-migration guide (`MIGRATION.md`), `PROJECT_CONTEXT.md` engineering record, `restore-data.ps1/.sh` (`bbc0bac`).

## 2026-07-24 → 07-27 — Phase 6 Ecosystem
- Monetization editions, AI credits, entitlements (demo billing) and the optional modular Web3 Command Center (`df0e540`).
- Web3 turned from mock-up into a working subsystem: real JSON-RPC, on-chain balances, persisted governance (`f2169f1`).
- Accurate Telangana boundary in the regional map (`12119c0`).

## 2026-07-21 — Fleet and launcher fixes
- One-command fleet join scripts (`a03ca45`). Node agent works on Python 3.7+ (`90c1cf5`).
- `run.ps1` honors `JARVIS_HOST` from `.env` (`55dd6cb`). Audio mute and volume control (`f3ab941`).

## 2026-07-09 → 07-15 — Phase 4 and 5 completion
- Multi-site fleet (`7b6601d`), short pairing codes (`864a2a0`), authenticated remote access (`c04367e`).
- On-prem AI clusters and fleet-wide autonomy (`f49e670`). Fixed the `app.js` TDZ bug that blanked half the dashboard (`d739474`).
- Data-accuracy pass: real geo, battery, uplink, throughput (`3737942`).

## 2026-07-08 — Phases 2–5 foundations
- Multi-Agent Intelligence (`22f59bb`, `abd344d`), Computer Vision Operations (`206803d`),
  Enterprise Command (`43f2686`), Autonomous Decision Support (`9f89af1`).
- Google OAuth `refresh_token` fix, persistent brain choice (`ef82112`, `10e9588`).

## 2026-07-06 → 07-07 — Vision, memory, real data
- Claude webcam vision (`c471645`), faster voice path (`9d1f6ad`), operator memory (`64f306e`).
- Removed all mock/seed data. Gmail bridge (`9ec24e7`).

## 2026-06-12 → 06-15 — v0.1.0
- Initial AI command dashboard: 8 agents, voice, vision, threat intel, insights, landing site (`56d8c66`).
- d3 Earth globe, Ollama model manager, cross-platform launchers, GitHub Pages copy (`977ac20`, `5255f9c`).
