"""Fast-path intents — deterministic answers and actions with NO LLM call.

The real-time engine (realtime.py) tries these before any model is invoked:
a match answers from live data (telemetry, network, weather, agenda, threats,
news, fleet, orchestrator) or performs an allow-listed action (dashboard
navigation, browser sites, Windows apps/folders/media keys, lock), typically
in milliseconds. Anything unmatched goes to an agent (LLM).

Every handler is async (ctx, text, low) -> Result | None. `ctx` is the shared
server `state` dict, so new subsystems in later phases plug in by adding a
handler here — voice, typed and UI commands inherit them automatically.

Result keys: say (str, required) · agent (who answers) · ui (list of hub
messages, e.g. dash-cmd) · action (dict, audited) · slow (bool: the engine
acknowledges instantly before running) · run (async callable for slow work).
"""

import os
import re
import time
from datetime import datetime

import acts
import browser
import programs
import rights
import win_actions

_SECTIONS = {
    "threat": "threats", "security": "threats", "map": "map", "global": "map",
    "agenda": "agenda", "calendar": "agenda", "schedule": "agenda",
    "insight": "insights", "intel": "insights", "news": "news", "feed": "news",
    "camera": "camera", "operator": "camera", "roster": "roster", "agent": "roster",
    "readiness": "readiness", "mission": "readiness",
}

CANCEL_RE = re.compile(r"^\s*(stop|cancel|abort|never ?mind|shut up|quiet|silence|enough|"
                       r"stop talking|be quiet|that's enough)\b[\s.!]*$", re.I)


EMERGENCY_RE = re.compile(r"^\s*(?:(?:hey |ok |okay )?(?:jarvis|bucs|sidekick)[\s,.!]+)?(?:emergency stop|all stop|(?:stop|cancel|abort|halt|kill|freeze) "
                          r"(?:everything|all(?: (?:of (?:it|them|that)|tasks|agents|missions|actions|work))?))(?: (?:now|please|right now|immediately))?[\s.!]*$", re.I)


def is_emergency(text: str) -> bool:
    """v10: "stop everything", "emergency stop": agent missions and workflows too, not only what is being said or done right now."""
    return bool(EMERGENCY_RE.match(text or ""))


def is_cancel(text: str) -> bool:
    return bool(CANCEL_RE.match(text or "")) or is_emergency(text)


def _r(say, agent=None, **kw) -> dict:
    return {"say": say, "agent": agent, **kw}


# ── live-data answers ────────────────────────────────────────────
async def i_conversation(ctx, text, low):
    tts = ctx.get("tts")
    if tts is None or not hasattr(tts, "set_conversation_mode"):
        return None
    on = re.search(r"\b(conversation|focus) mode (on|enable|start)\b|\b(mute|silence|stop) (the )?(background|event|other agents?|announcements?)( voices?| stream| speech)?\b", low)
    off = re.search(r"\b(conversation|focus) mode (off|disable|stop)\b|\b(unmute|resume|enable) (the )?(background|event|other agents?|announcements?)( voices?| stream| speech)?\b", low)
    if not (on or off):
        return None
    tts.set_conversation_mode(bool(on))
    if ctx.get("hub"):
        await ctx["hub"].broadcast({"type": "conversation", "on": bool(on)})
    return _r("Conversation mode on. It's just you and me, sir, background voices are silenced." if on
              else "Conversation mode off. The team's announcements are back on.",
              action={"name": "voice.conversation_mode", "target": "on" if on else "off"})




# ── Computer Use from chat / voice ────────────────────────────────
# "Jarvis, use the computer to …" → a two-step confirm, then the SAME entry the dashboard and
# AI Core use (state["computeruse"].submit_task): commander role + host machine only, and every
# Computer Use safety gate (sensitive-action approvals, pause/stop/takeover, privacy guard,
# step/time limits, audit) still applies inside the Computer Use engine. Nothing is bypassed.
_CU_START = (
    re.compile(r"\b(?:use|take (?:over|control of)|control|operate|drive)\s+(?:the|my|this)\s+"
               r"(?:computer|pc|laptop|desktop|screen|mouse(?: and keyboard)?)\s+(?:to|and)\s+(.{3,600}?)[.!]?$", re.I),
    re.compile(r"^(?:(?:hey |ok )?jarvis[, ]+)?(?:start (?:a )?)?computer[- ]use(?: task)?[:,]?\s+(?:to\s+)?(.{3,600}?)[.!]?$",
               re.I),
    # v8.6 · more natural voice phrasings: "on my computer, open notepad and type hello",
    # "open excel and make a budget sheet on my laptop for me"
    re.compile(r"^(?:(?:hey |ok )?\w+[, ]+)?(?:can you |please |could you )?on (?:my|the|this) (?:computer|pc|laptop|desktop)[, ]+"
               r"(.{3,600}?)[.!?]?$", re.I),
    re.compile(r"^(?:(?:hey |ok )?\w+[, ]+)?(?:can you |please |could you )?(.{3,600}?) on (?:my|the|this) "
               r"(?:computer|pc|laptop|desktop|screen) for me[.!?]?$", re.I),
)
_CU_STATUS = re.compile(r"\b(status of (?:the |my )?computer[- ]use|computer[- ]use (?:task )?(?:status|progress)|"
                        r"what(?:'s| is) (?:the )?computer[- ]use (?:task )?doing|how(?:'s| is) (?:the )?computer[- ]use"
                        r"(?: task)? going|is computer[- ]use (?:still )?running|what is the computer doing)\b")
_CU_STOP = re.compile(r"\b(?:stop|cancel|abort|halt|kill)\s+(?:the\s+)?computer[- ]use(?: task)?\b")
_CU_CONFIRM = re.compile(r"^\W*(?:(?:hey |ok )?jarvis[, ]+)?(?:confirm(?:ed)?|yes(?:,? (?:go ahead|do it|start(?: it)?|confirm))?|"
                         r"go ahead|start it|do it)\W*$")
_CU_DECLINE = re.compile(r"^\W*(?:(?:hey |ok )?jarvis[, ]+)?(?:no|nope|don't|do not|cancel that|never ?mind|abort that)\b")
CU_CONFIRM_S = 60


def _current_cmd():
    try:
        import realtime
        return realtime.CURRENT_CMD.get()
    except Exception:
        return None


def _cu_gate(ctx) -> str | None:
    """Why this caller may NOT start Computer Use (None = allowed). Commander + host only."""
    if (ctx.get("rbac") or {}).get("role", "commander") != "commander":
        return "Computer Use needs the commander role, sir."
    cmd = _current_cmd()
    if cmd is None or not getattr(cmd, "host", False):
        return "Computer Use can only be started from the host machine itself, sir."
    return None


_HD = re.compile(r"^(?:(?:hey |ok )?(?:jarvis|bucs)[, ]+)?hyper ?drive[,:]?\s+(.{2,600}?)[.!]?$", re.I)


async def i_hyperdrive(ctx, text, low):
    """v9.14 HYPERDRIVE: "hyperdrive, new tab then go to github.com". Instant commands run at once
    (through the COMPUTER USE gate); anything else becomes a fast COMPUTER USE task."""
    m = _HD.match(re.sub(r"\s+", " ", text).strip())
    if not m:
        return None
    hd = ctx.get("hyperdrive")
    if hd is None:
        return _r("HYPERDRIVE isn't loaded on this install, sir.")
    why = _cu_gate(ctx)
    if why:
        return _r(why.replace("Computer Use", "HYPERDRIVE"), action={"name": "hyperdrive.go", "ok": False})
    res = await hd.go(m.group(1))
    if not res.get("ok"):
        return _r(res.get("error", "HYPERDRIVE refused that."), action={"name": "hyperdrive.go", "ok": False},
                  ui=[{"type": "dash-cmd", "target": "hyperdrive"}])
    if res.get("mode") == "countdown":
        return _r(f"Doing it in {int(res['pending']['left'])} seconds. Say cancel or press CANCEL to stop it.",
                  action={"name": "hyperdrive.countdown"}, ui=[{"type": "dash-cmd", "target": "hyperdrive"}])
    if res.get("mode") == "agent":
        return _r("On it. Sensitive steps will still pause for you, and STOP always works.",
                  action={"name": "hyperdrive.agent"}, ui=[{"type": "dash-cmd", "target": "hyperdrive"}])
    run = res.get("run") or {}
    return _r(f"Done in {run.get('ms', 0):.0f} milliseconds.", action={"name": "hyperdrive.instant", "ok": True})


_WEB = re.compile(r"^(?:(?:hey |ok )?(?:jarvis|bucs|sidekick)[, ]+)?(?:please |can you |could you )?(?:(?:use|take|with|in|on) (?:the|your|a|bucs'?s?) (?:own )?(?:web ?)?browser"
                  r"(?: to| and|,|:)?|browser task[:,]?|browse(?: the web)? (?:and|to))\s+(.{3,900}?)[.!]?$", re.I)


async def i_webhands(ctx, text, low):
    """v10: "use the browser to find …" → BUCS's own browser window (webhands.py)."""
    m = _WEB.match(re.sub(r"\s+", " ", text).strip())
    if not m:
        return None
    eng = ctx.get("computeruse")
    why = _cu_gate(ctx) or (None if eng is not None else "Computer Use isn't loaded on this install, sir.")
    if why:
        return _r(why.replace("Computer Use", "The browser"), action={"name": "browser.task", "ok": False})
    res = await eng.submit_task(m.group(1), source="browser", hands="web")
    return _r("Working on it in my own browser window. Your mouse stays free." if res.get("ok") else f"I can't: {res.get('error', 'refused')}.",
              action={"name": "browser.task", "target": m.group(1)[:80], "ok": bool(res.get("ok"))}, ui=[{"type": "dash-cmd", "target": "computeruse"}])


_SK = r"(?:the |your )?(?:side ?kick|pop ?-?up|floating window|mini window)"
_SK_OPEN = re.compile(rf"\b(?:open|show|start|launch|bring up|turn on|give me) {_SK}\b|\b(?:pop out|come out)(?: of the dashboard)?\b|"
                      r"\blive control on\b|\bturn on live control\b")
_SK_CLOSE = re.compile(rf"\b(?:close|hide|dismiss|turn off) {_SK}\b|\blive control off\b|\bturn off live control\b")


async def i_sidekick(ctx, text, low):
    """v9.19: "open sidekick" / "pop out" → the always-on-top window with live control."""
    if _SK_CLOSE.search(low):
        import sidekick
        sidekick.close(ctx)
        return _r("Sidekick closed. Live control is off.", action={"name": "sidekick.close"})
    if not _SK_OPEN.search(low) or re.search(r"\bside ?kick core\b", low):      # SIDEKICK CORE is a section
        return None
    why = _cu_gate(ctx)
    if why:
        return _r(why.replace("Computer Use", "Sidekick"), action={"name": "sidekick.open", "ok": False})
    import sidekick
    r = sidekick.launch(ctx, ctx.get("talk_port") or os.getenv("JARVIS_PORT", "8765"))
    return _r("Sidekick is up. Tell me what to do on this PC." if r.get("ok") else r["error"],
              action={"name": "sidekick.open", "ok": bool(r.get("ok"))})


_SCAN = re.compile(r"^(?:please |can you |could you )?(?:scan (?:everything|it all|(?:all|every) (?:of )?(?:the |my )?(?:sections?|panels?)|(?:the |my )?(?:whole |entire )?dashboard)|"
                   r"(?:is there |does )?any ?thing (?:here |that )?needs? (?:me|my attention)|what(?:'s| is)? (?:here )?needs? (?:me|my attention)|"
                   r"what should i (?:look at|deal with|handle) first)(?: now| right now| today| please)*\W*$")


async def i_scan(ctx, text, low):
    """v9.20: "scan everything" → every section's live reader, ranked into what needs the owner, spoken and shown in SIDEKICK CORE."""
    if not _SCAN.match(low):
        return None
    if (ctx.get("rbac") or {}).get("role", "commander") != "commander":
        return _r("Scanning every section needs the commander role.", "vision")
    import lens

    async def run(progress):
        return lens.spoken(await lens.scan(ctx))
    return _r("Reading every section now.", "vision", slow=True, run=run, action={"name": "lens.sweep"}, ui=[{"type": "dash-cmd", "target": "core"}])


_SENSES = re.compile(r"^(?:(?:hey |ok )?(?:jarvis|bucs|sidekick)[, ]+)?(?:"
                     r"(?P<hear>(?:are you (?:still |even )?listening|(?:can|do) you (?:still )?hear me)(?: now| right now| to me)?)"
                     r"|(?P<see>(?:can|do|are) you (?:see|seeing|read|reading|watch|watching|look|looking at) (?:my|the|this) (?:screen|window|display|desktop)(?: now| right now)?|what(?:'?s| is) on my (?:screen|display)(?: now| right now)?)"
                     r"|(?P<eyes>(?:what (?:can|could) you see|what are you seeing|can you see(?: anything| something)?|are your eyes (?:open|closed|on))(?: now| right now| at the moment)?)"
                     r"|(?P<all>what (?:can|could) you do (?:right now|now|at the moment)|what are your senses|(?:sense|senses|connection) (?:check|status)|which senses (?:are on|do you have)))\W*$", re.I)


async def i_connection(ctx, text, low):
    """v10: "are you listening", "what can you see", "can you see my screen", "what can you do right now" → what is really switched on."""
    m = _SENSES.match(low)
    if not m:
        return None
    import connection
    if m["hear"]:
        s = connection.listen(ctx)
        return _r("Yes, I hear you." if s["state"] == "on" else "I can read what you type, but I can't hear you. " + s["line"], ui=[{"type": "dash-cmd", "target": "core"}] if s["state"] != "on" else [])
    if m["see"]:
        s = connection.see(ctx)
        if s["state"] == "on" and s["allow"]["screen"]:
            return None                                       # it may look: the agent does, and answers from what is there
        if s["state"] == "need":
            return _r("Not yet. " + s["line"], ui=[{"type": "dash-cmd", "target": "core"}])
        return _r(("My" if low.lstrip().startswith("what") else "No, my") + " eyes are closed. Switch SCREEN on in HOMOSAPIEN × SUPER INTELLIGENCE, and I read the window in front of you. Pictures never leave this computer.",
                  ui=[{"type": "dash-cmd", "target": "core"}])
    if m["eyes"]:
        s = connection.see(ctx)
        if s["state"] == "on":
            if getattr(ctx.get("brain"), "mode", "") in ("llm", "local-llm"):
                return None                                   # the agent looks and says what is there
            open_ = [w for k, w in (("screen", "the window in front of you"), ("camera", "what is in front of the camera")) if s["allow"][k]]
            return _r(f"I can see {' and '.join(open_)}, but no AI is connected to describe it.")
        return _r("Not yet. " + s["line"] if s["state"] == "need" else "Nothing right now: my eyes are closed. Switch SCREEN or CAMERA on in HOMOSAPIEN × SUPER INTELLIGENCE. Pictures never leave this computer.",
                  ui=[{"type": "dash-cmd", "target": "core"}])
    return _r(connection.spoken(ctx), ui=[{"type": "dash-cmd", "target": "core"}])


async def i_computeruse(ctx, text, low):
    eng = ctx.get("computeruse")
    pending = ctx.get("computeruse_chat_pending")
    if pending and time.time() - pending["ts"] > CU_CONFIRM_S:
        ctx.pop("computeruse_chat_pending", None)
        pending = None
    if pending and _CU_DECLINE.match(low):
        ctx.pop("computeruse_chat_pending", None)
        return _r("Understood, I won't touch the computer.", action={"name": "computeruse.request.declined"})
    goal = next((m.group(1).strip() for rx in _CU_START if (m := rx.search(re.sub(r"\s+", " ", text).strip()))), None)      # keep the operator's casing
    if goal and not _CU_STOP.search(low):
        import autopilot
        if _cu_gate(ctx) is None and autopilot.skips(ctx, "start", goal, "chat"):
            pending, low = {"text": goal[:600]}, "confirm"     # AUTOPILOT: the order itself is the yes
    if pending and _CU_CONFIRM.match(low):
        ctx.pop("computeruse_chat_pending", None)
        why = _cu_gate(ctx)
        if why or eng is None:
            return _r(why or "Computer Use isn't loaded on this install, sir.",
                      action={"name": "computeruse.submit", "ok": False})
        cmd = _current_cmd()
        src = "voice" if getattr(cmd, "source", "") in ("voice", "clap") else "chat"
        goal = pending["text"]

        async def run(progress):
            await progress("starting Computer Use…")
            r = await eng.submit_task(goal, source=src)
            if not r.get("ok"):
                return f"Computer Use didn't start: {r.get('error', 'refused')}."
            return (f"Computer Use is running with {r.get('adapter', 'the vision model')}. Sensitive steps will pause "
                    "for your approval on the Computer Use panel, and STOP always works.")
        return _r("Starting it now, sir.", slow=True, run=run,
                  action={"name": "computeruse.submit", "target": goal[:80]},
                  ui=[{"type": "dash-cmd", "target": "computeruse"}])
    if _CU_STOP.search(low):
        if eng is None:
            return _r("Computer Use isn't loaded on this install, sir.")
        res = eng.control("stop", "operator said stop (chat/voice)")          # stopping is always allowed
        return _r("Computer Use stopped." if res.get("ok") else "Computer Use has nothing running, sir.",
                  action={"name": "computeruse.stop", "ok": bool(res.get("ok"))})
    if _CU_STATUS.search(low):
        try:
            import dashboard_context
            return _r(dashboard_context.computeruse_status_line(ctx))
        except Exception:
            return None
    if not goal:
        return None
    if eng is None:
        return _r("Computer Use isn't loaded on this install, sir.")
    why = _cu_gate(ctx)
    if why:
        return _r(why, action={"name": "computeruse.request", "ok": False})
    ctx["computeruse_chat_pending"] = {"text": goal[:600], "ts": time.time()}
    return _r(f"I'll use the computer to {goal[:200].rstrip('.')}. Sensitive steps will still pause for your "
              "approval and STOP always works. Say confirm to start, or no to cancel.",
              action={"name": "computeruse.request", "target": goal[:80]})


# ── v8.6 · voice settings by voice: mute all agents, hands-free on/off ──────────
_MUTE_AG = re.compile(r"\b(mute|silence|quiet) (all )?(the |my )?(agents?|avengers|team|agent voices?|voices of the agents)\b")
_UNMUTE_AG = re.compile(r"\b(unmute|un-mute) (all )?(the |my )?(agents?|avengers|team|agent voices?)\b|"
                        r"\bagent voices? (back )?on\b|\bturn (the )?agent voices? (back )?on\b")


async def i_agentvoice(ctx, text, low):
    tts = ctx.get("tts")
    if tts is None or not hasattr(tts, "set_muted"):
        return None
    if _UNMUTE_AG.search(low):
        tts.set_muted(False)
        if ctx.get("hub"):
            await ctx["hub"].broadcast({"type": "audio", **tts.audio_state()})
        return _r("Agent voices are back on, sir.", action={"name": "voice.agents_muted", "target": "off"})
    if _MUTE_AG.search(low):
        if ctx.get("hub"):
            await ctx["hub"].broadcast({"type": "log", "level": "info", "msg": "agent voices muted — replies stay on screen"})
        tts.set_muted(True)
        if ctx.get("hub"):
            await ctx["hub"].broadcast({"type": "audio", **tts.audio_state()})
        return _r("Agent voices muted. Replies will stay on screen.", action={"name": "voice.agents_muted", "target": "on"})
    return None


_HF = re.compile(r"\b(?:(turn|switch|set) )?hands[- ]?free(?: mode)? (on|off|enable|disable)\b|"
                 r"\b(turn|switch) (on|off) (?:the )?hands[- ]?free\b|\b(enable|disable) (?:the )?hands[- ]?free\b")


_MIC = re.compile(r"^\W*(?:please )?(?:(?:turn|switch) (on|off) (?:the |my |your )?(?:microphone|mic|voice listener)|(?:turn|switch) (?:the |my |your )?(?:microphone|mic|voice listener) (on|off)|(start|stop) (?:the )?voice listener)\W*$")


async def i_handsfree(ctx, text, low):
    mic = _MIC.match(low)
    if mic and ctx.get("voicepower") is not None:
        if (ctx.get("rbac") or {}).get("role", "commander") != "commander":
            return _r("Switching the microphone needs the commander role.")
        on = next(g for g in mic.groups() if g) in ("on", "start")
        d = await (ctx["voicepower"].on() if on else ctx["voicepower"].off())
        if not d["ok"]:
            return _r(f"Listening needs about {d['need_mb']} MB from the internet, once. Press LISTEN in SIDEKICK CORE and then SWITCH MICROPHONE ON to fetch it.",
                      ui=[{"type": "dash-cmd", "target": "core"}], action={"name": "voice.power", "target": "need"})
        return _r(d["line"] if on else "The microphone is off. Type, or press LISTEN to switch it on again.", action={"name": "voice.power", "target": "on" if on else "off"})
    m = _HF.search(low)
    if not m:
        return None
    word = next(g for g in (m.group(2), m.group(4), m.group(5)) if g)
    on = word in ("on", "enable")
    v = ctx.get("voice")
    if v is None or not hasattr(v, "set_handsfree"):
        return _r("The microphone is off, so there is no hands-free to switch. Say or type: switch the microphone on.")
    if (ctx.get("rbac") or {}).get("role", "commander") != "commander":
        return _r("Changing voice settings needs the commander role, sir.")
    await v.set_handsfree(enabled=on)
    return _r("Hands-free on. Just talk, no wake word needed." if on else
              "Hands-free off. Start with an agent's name when you need one.",
              action={"name": "voice.handsfree", "target": "on" if on else "off"})


# ── v8.6 · shared commander memory: "remember that …" / "forget …" ──────────────
_REMEMBER = re.compile(r"^(?:(?:hey |ok )?(?:jarvis|stark|tony|cap|captain|steve|widow|natasha|hawkeye|clint|hulk|banner|thor|vision|doom|bob|bobbiey|team|guys)[, ]+)?(?:please )?(?:remember|note|keep in mind|don't forget)"
                       r"(?: that|:)?\s+(?!to\b)(.{4,400}?)[.!]?$", re.I)
_FORGET = re.compile(r"^(?:(?:hey |ok )?(?:jarvis|stark|tony|cap|captain|steve|widow|natasha|hawkeye|clint|hulk|banner|thor|vision|doom|bob|bobbiey|team|guys)[, ]+)?(?:please )?forget (?:that |the fact that |about )?(.{3,200}?)[.!]?$", re.I)


async def i_remember(ctx, text, low):
    mem = ctx.get("memory")
    if mem is None or not hasattr(mem, "add_fact"):
        return None
    clean = re.sub(r"\s+", " ", text).strip()
    m = _FORGET.match(clean)
    if m and hasattr(mem, "remove_facts"):
        gone = await mem.remove_facts(m.group(1))
        return _r(f"Done. The whole team has forgotten: {'; '.join(gone)[:240]}." if gone
                  else "Nothing in the team's memory matched that, sir.",
                  action={"name": "memory.forget", "target": m.group(1)[:60], "ok": bool(gone)})
    m = _REMEMBER.match(clean)
    if not m:
        return None
    fact = m.group(1).strip()
    fact = fact[:1].upper() + fact[1:]
    if re.search(r"\b(i|i'm|i've|i'd|my|me|mine)\b", fact, re.I):      # first person → keep the commander's words
        fact = f'Commander said: "{fact}"'
    cmd = _current_cmd()
    await mem.add_fact(fact, source=getattr(cmd, "source", None) or "chat")
    return _r(f"Noted, and shared with the whole team: {fact}.", action={"name": "memory.remember", "target": fact[:60]})


# ── v8.6 · drive the dashboard by voice / chat (the UI acts like the operator's own clicks) ──
_MAP_MODES = {"earth": "sat:earth", "google earth": "sat:earth", "3d earth": "sat:earth", "realistic": "sat:earth", "2d": "2d", "tactical": "2d", "2d tactical": "2d", "flat": "2d", "3d": "3d", "globe": "3d", "3d globe": "3d", "orbital": "orbit", "orbit": "orbit",
              "satellite": "sat:sat", "hybrid": "sat:hybrid", "terrain": "sat:terrain", "3d terrain": "sat:terrain",
              "city": "sat:city", "3d city": "sat:city", "night": "sat:night", "night lights": "sat:night",
              "live": "sat:live", "live satellite": "sat:live", "today": "sat:today", "today's imagery": "sat:today",
              "topo": "sat:topo", "topographic": "sat:topo", "dark": "sat:dark", "dark tactical": "sat:dark"}
_THEMES = {"jarvis": "jarvis", "cyan": "jarvis", "stark": "stark", "red": "stark", "iron man": "stark",
           "stealth": "stealth", "mono": "stealth", "doom": "doom", "doomsday": "doom", "green": "doom"}
_MAPWORD = r"(?:the )?(?:global |activity |world )*map"


_REGION = r"(india|indian|telangana|disaster(?: response)?|hazard|threat)"
_REGION_KEY = {"india": "india", "indian": "india", "telangana": "telangana"}
_RM_METRIC = {"temperature": "temp", "temp": "temp", "heat": "temp", "rain": "rain", "rainfall": "rain", "air quality": "aqi",
              "air": "aqi", "aqi": "aqi", "pollution": "aqi", "wind": "wind", "alerts": "alerts", "hazards": "alerts"}


def _region(word: str) -> str:
    return _REGION_KEY.get(word, "disaster")


async def i_region_map(ctx, text, low):
    """v8.8: the INDIA / TELANGANA / DISASTER immersive maps by voice."""
    low = low.rstrip(" .!?")
    m = re.search(rf"\b(?:switch|change|set|turn|put|show)\s+(?:the\s+)?{_REGION}\s+map\s+(?:view\s+)?(?:to|into|on|in)\s+(?:the\s+)?([a-z0-9' ]+?)(?:\s+(?:view|mode))?$", low)
    if m and m.group(2).strip() in _MAP_MODES and _MAP_MODES[m.group(2).strip()].startswith("sat:"):
        reg, mode = _region(m.group(1)), _MAP_MODES[m.group(2).strip()].split(":")[1]
        return _r(f"Switching the {reg} map to {m.group(2).strip()}.", ui=[{"type": "ui", "action": "region-mode", "region": reg, "mode": mode}],
                  action={"name": "dashboard.region_mode", "target": f"{reg}:{mode}"})
    m = re.search(rf"\b(?:show|colou?r|paint)\s+(?:me\s+)?(?:the\s+)?(temperature|temp|heat|rainfall|rain|air quality|air|aqi|pollution|wind|alerts|hazards)\s+(?:on|across|over|for)\s+(?:the\s+)?(india|telangana)(?:\s+map)?$", low)
    if m:
        reg, met = _region(m.group(2)), _RM_METRIC[m.group(1)]
        return _r(f"Colouring the {reg.title()} map by live {m.group(1)}.", ui=[{"type": "ui", "action": "region-metric", "region": reg, "metric": met}],
                  action={"name": "dashboard.region_metric", "target": f"{reg}:{met}"})
    m = re.search(r"\b(?:tour|fly through|fly over)\s+(?:the\s+)?(india|telangana)(?:\s+map)?\b", low) \
        or re.search(r"\b(?:start|run|begin)\s+(?:the\s+)?(india|telangana|disaster)\s+(?:map\s+)?tour\b", low)
    if m:
        reg = _region(m.group(1))
        return _r(f"Starting the {reg} fly-through with live readings at each stop.", ui=[{"type": "ui", "action": "region-tour", "region": reg}],
                  action={"name": "dashboard.region_tour", "target": reg})
    m = re.search(r"\b(?:show|put|switch|turn)\s+(?:the\s+)?(india|telangana)\s+map\s+(?:in(?:to)?|to)\s+3d(?:\s+data)?\b|\b3d data (?:on|for) (?:the\s+)?(india|telangana)\b", low)
    if m:
        reg = _region(m.group(1) or m.group(2))
        return _r(f"Raising the {reg.title()} map in 3D: tower height is the live reading.", ui=[{"type": "ui", "action": "region-d3", "region": reg}],
                  action={"name": "dashboard.region_d3", "target": reg})
    m = re.search(r"\b(?:show|track)\s+(?:the\s+)?(?:aircraft|planes|flights|air traffic)\s+(?:over|above|in)\s+(india|telangana)\b", low)
    if m:
        reg = _region(m.group(1))
        return _r(f"Showing live aircraft over {reg.title()} from OpenSky.", ui=[{"type": "ui", "action": "region-air", "region": reg}],
                  action={"name": "dashboard.region_air", "target": reg})
    return None


async def i_livetrack(ctx, text, low):
    """v9.0 · live GPS tracking of the commander on the EARTH map (position never leaves the browser)."""
    low = low.rstrip(" .!?")
    if re.search(r"\b(stop|end|turn off|disable)\s+(the\s+)?(live\s+)?(location\s+)?track(ing)?\b|\bstop tracking me\b", low):
        return _r("Live tracking stopped.", ui=[{"type": "ui", "action": "live-track", "on": False}], action={"name": "dashboard.live_track", "target": "off"})
    if re.search(r"\b(track|follow)\s+(me|my (location|position))(\s+live)?\b|\b(start|turn on|enable)\s+(the\s+)?(live\s+)?(location\s+)?tracking\b|"
                 r"\blive track(ing)?\b|\bnavigation (mode|view)\b", low):
        return _r("Live tracking on. The map follows you; your position stays in your browser.",
                  ui=[{"type": "ui", "action": "live-track", "on": True, "nav": bool(re.search(r"\bnav(igation)?\b|\bdriving\b|\btravel", low))}],
                  action={"name": "dashboard.live_track", "target": "on"})
    return None


async def i_intel93(ctx, text, low):
    """v9.3 · brief me · what happened overnight · any incidents · where is my flight · add a watch zone."""
    low = low.rstrip(" .!?")
    if _only(r"\b(brief me|situation brief|morning brief|evening brief|daily brief|give me (a|the|my) brief(ing)?|status report|sit ?rep)\b", low):
        b = ctx.get("brief")
        if b is None:
            return _r("The situation brief isn't loaded on this install.", "captain")
        br = await b.compose("on demand")
        return _r(br["spoken"][:1500], None if re.search(r"status report|sit ?rep", low) else "captain", ui=[{"type": "dash-cmd", "target": "brief"}], action={"name": "brief.now"})
    if _only(r"\b(what happened (overnight|last night|while i was (away|asleep|out)|today|earlier)|anything happen(ed)? (overnight|while i was away)|"
                 r"time machine|replay (the )?(night|day))\b", low):
        tm = ctx.get("timemachine")
        if tm is None:
            return _r("The Time Machine isn't loaded on this install.", "vision")
        hours = 24 if "today" in low else 12
        return _r(tm.summary(hours), "vision", ui=[{"type": "dash-cmd", "target": "timemachine"}], action={"name": "timeline.summary"})
    if _only(r"\b(any (open )?incidents|incident (report|status)|correlated incidents|what('s| is) going on in the world)\b", low):
        c = ctx.get("correlate")
        if c is None:
            return _r("The correlation engine isn't loaded on this install.", "doom")
        if c.ran_at is None:
            c.run()
        return _r(c.summary(), "doom", ui=[{"type": "dash-cmd", "target": "incidents"}], action={"name": "incidents.report"})
    if _only(r"\b(where is my (flight|plane)|my flight status|is my flight (on time|delayed|airborne|in the air)|track my flight)\b", low):
        t = ctx.get("trips")
        if t is None:
            return _r("My Trips isn't loaded on this install.", "hawkeye")
        return _r(t.summary(), "hawkeye", ui=[{"type": "dash-cmd", "target": "trips"}], action={"name": "trips.status"})
    if re.search(r"\b(add|create|set up|new) (a )?(watch )?zone\b|\bwatch zones?\b", low):
        z = ctx.get("zones")
        return _r((z.summary() + " " if z else "") + "Open WATCH ZONES & INCIDENTS and click the map to place a zone.", "hawkeye",
                  ui=[{"type": "dash-cmd", "target": "zones"}], action={"name": "zones.open"})
    return None


async def i_osint_mesh(ctx, text, low):
    """v9.2 · "intel brief" (DOOM, OSINT theatre) and "device mesh status" (JARVIS)."""
    low = low.rstrip(" .!?")
    if _only(r"\b(intel(ligence)? (brief|briefing|picture|update)|osint (brief|report|status|update)|world monitor|"
                 r"military (aircraft|flights|air activity)|any (news )?surges?|country risk)\b", low):
        o = ctx.get("osint")
        if o is None:
            return _r("The OSINT theatre isn't loaded on this install.", "doom")
        o.touch()
        return _r(o.summary(), "doom", ui=[{"type": "dash-cmd", "target": "osint"}], action={"name": "osint.brief"})
    if _only(r"\b(device mesh|mesh status|what('s| is) (connected|online|offline)|anything offline|connected devices|my devices status)\b", low):
        m = ctx.get("mesh")
        if m is None:
            return _r("The device mesh isn't loaded on this install.", "jarvis")
        return _r(m.summary(), "jarvis", ui=[{"type": "dash-cmd", "target": "mesh"}], action={"name": "mesh.status"})
    return None


async def i_movement(ctx, text, low):
    """v11 · "any movement patterns?", "what is circling?" (movement.py)."""
    if _only(r"\b(movement (?:patterns?|report|status|summary)|patterns? of movement|(?:what(?:'s| is)|any(?:thing| aircraft| planes?)?) circling|storm (?:tracks?|paths?))\b", low.rstrip(" .!?")):
        m = ctx.get("movement")
        if m is None:
            return _r("Movement Patterns isn't loaded on this install.", "hawkeye")
        return _r(await m.summary(), "hawkeye", ui=[{"type": "dash-cmd", "target": "movement"}], action={"name": "movement.report"})
    return None


async def i_skywindow(ctx, text, low):
    """v11.1 · "what is above me", "where is Jupiter", "when can I see the ISS", "what's in the sky tonight" (skywindow.py). Reads only."""
    import skywindow
    return await skywindow.intent(ctx, text, low)


async def i_connections(ctx, text, low):
    """v9.1 · Connections Hub: "what changed in my agenda", "connect my outlook", "any new notifications"."""
    low = low.rstrip(" .!?")
    m = _only(r"\b(connect|link|sign in to|sign into|add)\s+(my\s+)?(outlook|microsoft 365|office 365|microsoft|github|bluesky|mastodon|"
                  r"google( calendar)?|gmail|icloud( calendar)?|apple calendar|calendar link|ics|social media|accounts?|apps?)\b", low)
    if m:
        what = m.group(3)
        return _r(f"Opening the Connections Hub: sign in to {what} there once and I'll keep the dashboard and the team updated.",
                  "captain", ui=[{"type": "dash-cmd", "target": "connections"}], action={"name": "connections.open", "target": what[:40]})
    if _only(r"\b(what('s| has| have)? changed|any (changes|updates)|what('s| is) new)\b(?:\s+(?:in|on|to|with|about|for|at|my|the|our))*\s+(agenda|calendar|schedule|meetings?|inbox|mail|accounts?)\b|"
                 r"\b(agenda|calendar|schedule) (changes|updates)\b|\bconnections? (status|report)\b", low):
        ag, cx = ctx.get("agenda"), ctx.get("connectors")
        ch = ag.recent_changes(limit=5)[::-1] if ag is not None and hasattr(ag, "recent_changes") else []
        say = ("Latest changes: " + "; ".join(f"{c['text']} ({c['source']})" for c in ch) + ".") if ch else \
              "No agenda changes since start-up: nothing new, moved or cancelled, and no new mail."
        if cx is not None:
            on = [c["name"] for c in cx.snapshot()["connectors"] if c["connected"]]
            say += f" Connected: {', '.join(on) if on else 'nothing yet: open the Connections Hub to sign in once'}."
        return _r(say, "captain", ui=[{"type": "dash-cmd", "target": "connections"}], action={"name": "connections.changes"})
    return None


# ── v9.6 · spoken-command normaliser ─────────────────────────────
# Field data (2026-12-02 morning): "Okay, scroll to the top", "Bobbie scroll to the bottom",
# "School up", "Scrooge more", "give me the morning grave" all missed the fast path and went to
# the LLM, which then SAID it had scrolled without doing anything. Fillers, a leading agent
# name and the common mis-hearings are stripped/fixed here; match() retries with this form.
_FILLER = re.compile(r"^(?:(?:ok(?:ay)?|so|and|now|hey|hi|hello|yo|um+|uh+|er+|well|right|alright|all right|please|kindly|just|then|also)[\s,]+)+")
_POLITE = re.compile(r"^(?:(?:can|could|would|will) you(?: please)?|i (?:need|want|would like)(?: you)? to|i need|i want|i'd like|"
                     r"let'?s|please|go ahead and|try to|quickly)\s+")
_LEAD_NAME = re.compile(r"^(?:jarvis|jervis|javis|jarvas|bobbiey|bobbie|bobby|bob|stark|tony|doom|cap|captain|vision|thor|hulk|"
                        r"hawkeye|widow|natasha)(?:'s)?[\s,]+")
_MISHEAR = [
    (r"^(?:school|scrooge|scrawl|stroll|squirrel|scrolls|scroll's|scrolled|scrolling|crawl|scull|skull|scroll it)\b"
     r"(?=\s+(?:up|down|to|more|back|further|a bit|a little|all the way)|$)", "scroll"),
    (r"\bmorning (?:grave|brave|breve|bread|brie|briefs|brief e|briefing)\b", "morning brief"),
    (r"\b(?:fullscreen|full-screen|fool screen|full scream|full screen mode)\b", "full screen"),
    (r"\b(?:operator's|operators|operate a|opera) view\b", "operator view"),
]


def normalize(text: str) -> str:
    """Lower-case spoken command without fillers, a leading agent name or polite preamble, with
    the usual Whisper mis-hearings of BUCS commands corrected."""
    low = re.sub(r"\b([a-z])#", r"\1 sharp", re.sub(r"(?<=\w)\+\+", " plus plus", (text or "").lower()))      # v10.2: "open notepad++" opened Notepad
    low = re.sub(r"[^\w\s'.:/-]", " ", low)
    low = re.sub(r"(?<=\w) please$", "", re.sub(r"\s+", " ", low).strip(" ."))                          # "arm the tripwires please"
    for _ in range(4):
        new = _POLITE.sub("", _LEAD_NAME.sub("", _FILLER.sub("", low))).strip(" .")
        if new == low:
            break
        low = new
    for rx, rep in _MISHEAR:
        low = re.sub(rx, rep, low)
    return re.sub(r"\s+", " ", low).strip(" .")


# spoken name → dashboard target (static/app.js DASH_TARGETS). Longest phrase wins.
VOICE_SECTIONS = {
    "global activity map": "globalmap", "global map": "globalmap", "activity map": "globalmap", "world map": "globalmap",
    "globe": "globalmap", "earth": "globalmap", "map": "globalmap",
    "india map": "india", "india": "india", "national grid": "india", "telangana map": "telangana", "telangana": "telangana",
    "osint": "osint", "osint theatre": "osint", "osint theater": "osint", "world monitor": "osint", "intelligence theatre": "osint",
    "disaster": "disaster", "disasters": "disaster", "disaster response": "disaster", "disaster map": "disaster",
    "smart devices": "smartgear", "smart gear": "smartgear", "wearables": "smartgear", "wearable devices": "smartgear",
    "device mesh": "mesh", "mesh": "mesh", "devices": "devices", "camera": "camera", "operator camera": "camera", "webcam": "camera",
    "agenda": "agenda", "calendar": "agenda", "schedule": "agenda", "news": "news", "news feed": "news",
    "threats": "threats", "threat": "threats", "security": "threats", "incidents": "incidents", "watch zones": "zones",
    "tactical analysis": "tactical", "tactical": "tactical", "tactical picture": "tactical", "civil situational awareness": "tactical",
    "tripwires": "tripwires", "trip wires": "tripwires", "tripwire": "tripwires", "my assumptions": "tripwires", "day film": "dayfilm", "film of my day": "dayfilm",
    "extraordinary intelligence": "intelligence", "super powers": "intelligence", "proof mode": "intelligence", "track record": "intelligence", "day premortem": "intelligence", "find anything": "intelligence", "rival explanations": "intelligence", "personal normal": "intelligence",
    "futures": "futures", "82 futures": "futures", "my futures": "futures", "possible futures": "futures",
    "everyday things": "things", "my things": "things", "household things": "things",
    "zones": "zones", "time machine": "timemachine", "brief": "brief", "situation brief": "brief", "trips": "trips",
    "flights": "trips", "connections": "connections", "connections hub": "connections", "roster": "roster",
    "agents": "roster", "avengers": "roster", "agent army": "roster", "army": "roster", "insights": "insights", "readiness": "readiness",
    "travel mode": "travel", "travel": "travel", "my trip location": "travel", "new location": "travel",
    "screen link": "screens", "screens": "screens", "displays": "screens", "digital screens": "screens",
    "audio link": "audio", "audio": "audio", "audio devices": "audio", "bluetooth": "audio", "headset": "audio",
    "movement patterns": "movement", "movement": "movement", "patterns of movement": "movement",
    "sky window": "skywindow", "night sky": "skywindow",
    "radar": "radar", "situational awareness": "radar", "situation awareness": "radar", "surroundings": "radar",
    "security agent": "secagent", "evolution": "evolution", "computer use": "computeruse", "phone": "phone",
    "privacy": "privacy", "sentinel": "sentinel", "ai control center": "agentos", "control center": "agentos",
    "sidekick core": "core", "core": "core", "homosapien x super intelligence": "core", "homo sapien x super intelligence": "core", "homosapien super intelligence": "core", "super intelligence": "core", "human x ai connection": "core", "human ai connection": "core", "human by ai connection": "core", "ai connection": "core",
    "connection center": "core", "connection centre": "core", "command center": "core", "command centre": "core", "senses": "core", "hyperdrive": "hyperdrive", "hyper drive": "hyperdrive", "routine forge": "forge", "routines": "forge", "forge": "forge",
    "ai frontier": "frontier", "frontier": "frontier", "model arena": "arena", "arena": "arena",
    "mobile command": "mobile", "all devices": "together", "all my devices": "together", "my devices": "together", "shared tasks": "shared", "task board": "shared", "mobile app": "mobile", "phone app": "mobile", "my phone": "mobile", "model library": "models", "ai models": "models", "models": "models", "mission swarm": "swarm", "swarm": "swarm", "predictive analytics": "predict", "trend forecast": "predict", "threat analytics": "threats", "watchtower": "watch", "watch tower": "watch", "watches": "watch", "skill deck": "skills", "skills": "skills", "signal scout": "scout", "scout": "scout", "last 30 days": "scout", "horizon": "horizon", "next 24 hours": "horizon",
    "truth engine": "truth", "truth": "truth", "agent mind": "mind", "mind": "mind",
    "world feed": "news", "watch zones and incidents": "incidents", "watch zones incidents": "incidents", "surroundings radar": "radar", "phone agent": "phone", "doom sentinel": "sentinel",
    "cyber analyst": "secagent", "threat monitor": "threats", "autonomous evolution": "evolution", "jarvis insights": "insights", "resource monitor": "system", "external hardware": "hardware",
    "command fleet": "fleet", "decision support": "decisions", "operator productivity": "productivity", "enterprise command": "enterprise", "india national grid": "india",
    "top": "top", "bottom": "bottom", "end": "bottom",
}


# everyday words: they name a section only when nothing else is said ("open weather", "show the system monitor")
ALONE_SECTIONS = {
    "weather": "weather", "forecast": "weather", "weather forecast": "weather", "system": "system", "system monitor": "system", "system vitals": "system",
    "resources": "system", "hardware": "hardware", "network": "network", "fleet": "fleet", "nodes": "fleet", "computers": "fleet", "self healing": "selfheal",
    "self heal": "selfheal", "licence": "licence", "license": "licence", "enterprise": "enterprise", "decisions": "decisions", "missions": "missions",
    "productivity": "productivity", "focus": "productivity", "brain": "brain", "local ai": "brain", "local models": "brain", "open intelligence": "openintel",
    "open intel": "openintel", "ai core": "agentos", "threat matrix": "threats", "threat board": "threats", "mission readiness": "readiness", "team": "roster",
    "time machine": "timemachine", "world monitor": "osint", "privacy shield": "privacy", "call desk": "phone", "sky": "skywindow", "planetarium": "skywindow", "star map": "skywindow", "disaster centre": "disaster", "disaster center": "disaster",
}
_SEC_PRE = re.compile(r"^(?:(?:the|my|your|our|this|live|current|whole|entire|bucs)\s+)+")
_SEC_POST = re.compile(r"(?:\s+(?:section|panel|page|tab|view|card|area|part|now|please|again|here|for me|(?:of|on|in|from) (?:the |my |your )?(?:dashboard|screen|page|bucs)))+$")


def section_named(phrase: str) -> str | None:
    """v10: the section this phrase names as a whole: "the travel mode section please" is travel. A sentence that only contains such a word
    ("the truth about vaccines", "flights to Delhi") names none, and stays a question."""
    p = re.sub(r"\s+", " ", phrase or "").strip(" .?!")
    for q in (p, _SEC_POST.sub("", p), _SEC_PRE.sub("", _SEC_POST.sub("", p))):
        if q in VOICE_SECTIONS or q in ALONE_SECTIONS:
            return VOICE_SECTIONS.get(q) or ALONE_SECTIONS[q]
    return None


def _sound(s: str) -> str:
    """How a name sounds, roughly: "wotch tower" and "watchtower" are the same."""
    s = re.sub(r"[^a-z0-9]", "", s.lower())
    for a, b in (("ph", "f"), ("ck", "k"), ("sch", "sk"), ("tch", "c"), ("ch", "c"), ("sh", "c"), ("x", "ks"), ("q", "k"), ("z", "s"), ("w", "v"), ("y", "i"), ("dg", "j")):
        s = s.replace(a, b)
    s = re.sub(r"c(?=[eiy])", "s", s)
    return re.sub(r"(.)\1+", r"\1", s[:1] + re.sub(r"[aeiouh]", "", s[1:]))


def section_guess(phrase: str, sure: float = 0.8) -> str | None:
    """v10.4: the section a slightly misheard or loosely said name means ("mission forum", "threat analytic", "conections hub"). Only one that is clearly nearer than
    every other section; used where nothing but a section can be meant."""
    import difflib
    p = _SEC_PRE.sub("", _SEC_POST.sub("", re.sub(r"[^\w\s]", " ", (phrase or "").lower()).strip())).strip()
    exact = section_named(p)
    if exact or len(p) < 4:
        return exact if exact not in ("top", "bottom") else None
    best: dict[str, float] = {}
    for name, key in {**VOICE_SECTIONS, **ALONE_SECTIONS}.items():
        if key in ("top", "bottom") or len(name) < 4:
            continue
        near = difflib.SequenceMatcher(None, p.replace(" ", ""), name.replace(" ", "")).ratio()
        a, b = _sound(p), _sound(name)
        near = max(near, 0.97 * difflib.SequenceMatcher(None, a, b).ratio() if min(len(a), len(b)) > 2 else 0)
        best[key] = max(best.get(key, 0), near)
    first, second = sorted(best.items(), key=lambda x: -x[1])[:2]
    return first[0] if first[1] >= sure and first[1] - second[1] >= 0.04 else None


def section_in(low: str) -> str | None:
    best = None
    for phrase, key in VOICE_SECTIONS.items():
        if re.search(rf"\b{re.escape(phrase)}\b", low) and (best is None or len(phrase) > len(best[0])):
            best = (phrase, key)
    return best[1] if best else None


_CMD_LEAD = re.compile(r"^(?:scroll|page (?:up|down)|go (?:up|down|back|to)|jump to|take me to|move to|navigate to|"
                       r"open|show|bring up|pull up|exit full screen|leave full screen|close full screen|full screen|"
                       r"operator view|split view|close operator view|next section|previous section|brief me|morning brief|"
                       r"stop|cancel|mute|unmute|volume)\b")


def looks_like_command(text: str) -> bool:
    """A clear dashboard command (lets hands-free hear it even while auto-paused)."""
    return bool(_CMD_LEAD.match(normalize(text)))


_TOUR = re.compile(r"\b(?:live|world|globe|planet|global) tour\b|\btour (?:of )?(?:the )?(?:world|globe|planet|live events?|map)\b|\bfly me (?:around|round) the (?:world|globe|planet)\b")


async def i_ui(ctx, text, low):
    # v10 · LIVE TOUR of the planet: flies from one important live event to the next
    if _TOUR.search(low):
        on = not re.search(r"\b(?:stop|end|cancel|quit)\b", low)
        return _r("Starting the live tour. Touch the globe to stop it." if on else "Tour stopped.", ui=[{"type": "ui", "action": "map-tour", "on": on}],
                  action={"name": "dashboard.map_tour", "target": "on" if on else "off"})
    # map view / mode: "switch the map to satellite", "show the live satellite view", "map to 3d globe"
    m = re.search(rf"\b(?:switch|change|set|turn|put)\s+{_MAPWORD}\s+(?:view\s+)?(?:to|into|on)\s+(?:the\s+)?([a-z0-9' ]+?)(?:\s+(?:view|mode))?$", low) \
        or re.search(rf"\b(?:show|open|give me)\s+(?:me\s+)?(?:the\s+)?([a-z0-9' ]+?)\s+(?:view|mode)\s+(?:of|on)\s+{_MAPWORD}$", low) \
        or re.search(rf"\b(?:show|open)\s+(?:me\s+)?(?:the\s+)?([a-z0-9' ]+?)\s+{_MAPWORD}$", low)
    if m and m.group(1).strip() in _MAP_MODES:
        mode = _MAP_MODES[m.group(1).strip()]
        return _r(f"Switching the map to {m.group(1).strip()} view.", ui=[{"type": "ui", "action": "map-mode", "mode": mode}],
                  action={"name": "dashboard.map_mode", "target": mode})
    # my location on the map
    if re.search(rf"\b(?:show|take me to|go to|fly to|zoom (?:in )?to|find)\s+(?:me\s+)?my (?:location|position|place|house|home)\b", low) \
            or re.search(r"\bwhere am i\b.*\bmap\b|\bmap\b.*\bwhere am i\b", low):
        return _r("Flying the map to your location.", ui=[{"type": "ui", "action": "map-locate"}],
                  action={"name": "dashboard.map_locate"})
    # fly to a place: "show Tokyo on the map", "fly to Paris", "zoom the map to Hyderabad"
    m = re.search(rf"\b(?:show|find|locate)\s+(?:me\s+)?(.{{2,60}}?)\s+on\s+{_MAPWORD}$", low) \
        or re.search(rf"^(?:fly|zoom|take the map|move the map|pan)\s+(?:me\s+)?(?:in\s+)?(?:the map\s+)?to\s+([^:?]{{2,60}}?)(?:\s+on\s+{_MAPWORD})?$", low)
    if m:
        place = m.group(1).strip(" .?!")
        if place and place not in ("my location", "me") and not re.search(r"\b(?:lyrics|song|moon|mars|stars)\b", place):
            return _r(f"Flying the map to {place}.", ui=[{"type": "ui", "action": "map-fly", "q": place}],
                      action={"name": "dashboard.map_fly", "target": place[:60]})
    # theme
    m = re.search(r"\b(?:switch|change|set|use)\s+(?:the\s+)?(?:dashboard\s+)?(?:theme|colou?rs?|skin)\s+to\s+([a-z ]+?)(?:\s+theme)?$", low) \
        or re.search(r"\b(?:switch to|use|activate)\s+(?:the\s+)?([a-z ]+?)\s+theme$", low)
    if m and m.group(1).strip() in _THEMES:
        th = _THEMES[m.group(1).strip()]
        return _r(f"{th.title()} theme on.", ui=[{"type": "ui", "action": "theme", "theme": th}],
                  action={"name": "dashboard.theme", "target": th})
    # camera full screen
    if re.search(r"\b(?:camera|webcam|video feed)\b.*\bfull ?screen\b|\bfull ?screen\b.*\b(?:camera|webcam)\b", low):
        off = bool(re.search(r"\b(exit|leave|close|stop)\b", low))
        return _r("Leaving full screen." if off else "Camera full screen.",
                  ui=[{"type": "ui", "action": "camfs", "on": not off}], action={"name": "dashboard.camfs"})
    # v9.6 · leave any full screen (map, panel, camera)
    if re.search(r"\b(?:exit|leave|close|stop|quit|end|cancel)\s+(?:the\s+)?full ?screen\b|\bfull ?screen off\b", low):
        return _r("Leaving full screen.", ui=[{"type": "ui", "action": "fullscreen", "on": False}],
                  action={"name": "dashboard.fullscreen", "target": "off"})
    # operator view: the camera docked beside the dashboard while you scroll
    if re.search(r"\b(?:operator view|split view|split screen|camera view|view from the camera|camera beside|camera alongside|"
                 r"camera side by side|side by side camera|dock the camera|keep the camera)\b", low):
        off = bool(re.search(r"\b(?:close|exit|leave|stop|hide|end|turn off|undock|remove)\b", low))
        return _r("Operator view off." if off else "Operator view on. The camera stays beside the dashboard while you scroll.",
                  ui=[{"type": "ui", "action": "operator-view", "on": not off}],
                  action={"name": "dashboard.operator_view", "target": "off" if off else "on"})
    sec = section_in(low)
    # "<section> in full screen", "full screen the global map", "the map and full screen view"
    if re.search(r"\bfull ?screen\b", low) and sec and sec not in ("top", "bottom"):
        return _r(f"Full screen: {sec}.", ui=[{"type": "ui", "action": "fullscreen", "target": sec, "on": True}],
                  action={"name": "dashboard.fullscreen", "target": sec})
    # "scroll down to the global activity map", "take me to OSINT", "go to the disaster map"
    m = re.search(r"^(?:scroll|go|jump|take me|move|navigate|bring me|head|skip)(?:\s+(?:up|down|back|over))?\s+to\s+(?:the\s+)?(.+)$", low) \
        or re.search(r"^(?:show me|bring up|pull up)\s+(?:the\s+)?(.+?)(?:\s+(?:section|panel))?$", low)
    sec = section_named(m.group(1)) if m else None
    if sec:
        if sec in ("top", "bottom"):
            return _r("Scrolling.", ui=[{"type": "ui", "action": "scroll", "to": sec}], action={"name": "dashboard.scroll", "target": sec})
        return _r(f"Here's the {m.group(1).strip()}.", ui=[{"type": "dash-cmd", "target": sec}],
                  action={"name": "dashboard.open", "target": sec})
    # v9.17 · "explain the threat matrix", "what does the truth engine show?" → AI LENS on that section
    m = re.search(r"^(?:explain|lens|read me|walk me through)\s+(?:the\s+)?(.+?)(?:\s+(?:section|panel))?\??$", low) \
        or re.search(r"^what does (?:the\s+)?(.+?)(?:\s+(?:section|panel))?\s+(?:show|say|mean)\??$", low)
    sec = section_named(m.group(1)) if m else None
    if sec and sec not in ("top", "bottom"):
        return _r(f"Reading the {m.group(1).strip()} for you.", ui=[{"type": "ui", "action": "lens", "target": sec}],
                  action={"name": "dashboard.lens", "target": sec})
    if re.search(r"^(?:next|following) (?:section|panel)$|^(?:go|scroll|move) to the next (?:section|panel)$", low):
        return _r("Next section.", ui=[{"type": "ui", "action": "section", "dir": 1}], action={"name": "dashboard.section", "target": "next"})
    if re.search(r"^(?:previous|last|prior) (?:section|panel)$|^(?:go|scroll|move) (?:back )?to the previous (?:section|panel)$", low):
        return _r("Previous section.", ui=[{"type": "ui", "action": "section", "dir": -1}], action={"name": "dashboard.section", "target": "previous"})
    # scrolling: "scroll up", "scroll down a bit", "scroll more", "keep scrolling", "page down"
    m = re.search(r"^(?:scroll|page|move|go)\s+(up|down)\b(.*)$", low)
    if m and not re.search(r"\bto\b", m.group(2)):
        small = bool(re.search(r"\b(?:a bit|a little|slightly|little)\b", m.group(2)))
        return _r("Scrolling.", ui=[{"type": "ui", "action": "scroll", "to": m.group(1), "amount": 0.4 if small else 0.8}],
                  action={"name": "dashboard.scroll", "target": m.group(1)})
    if re.search(r"^(?:scroll(?: a bit| a little)?(?: more| further| on)?|keep scrolling|scroll down more|continue scrolling)$", low):
        return _r("Scrolling.", ui=[{"type": "ui", "action": "scroll", "to": "down", "amount": 0.8}], action={"name": "dashboard.scroll", "target": "down"})
    m = re.search(r"^(?:(?:go|scroll|jump|take me|move)\s+)?(?:all the way\s+)?(?:back\s+)?(?:(?:up|down)\s+)?to (?:the )?(top|bottom|end|start)\b", low)
    if m:
        where = "bottom" if m.group(1) in ("bottom", "end") else "top"
        return _r("Scrolling.", ui=[{"type": "ui", "action": "scroll", "to": where}], action={"name": "dashboard.scroll", "target": where})
    return None


_BRAIN_ALIASES = {"claude": "claude", "claude cli": "claude", "claude code": "claude", "cloud": "claude",
                  "ollama": "ollama", "local": "ollama", "local model": "ollama", "local ai": "ollama",
                  "llama": "ollama", "auto": "auto", "automatic": "auto", "default": "auto",
                  "smart": "smart", "smart router": "smart", "router": "smart"}
_BRAIN_NOUN = r"(?:brain|model|llm|ai|a\.i\.?)"
_BRAIN_RES = (
    re.compile(rf"\b(?:switch|change|set)\s+(?:the\s+|your\s+)?{_BRAIN_NOUN}\s+(?:over\s+)?to\s+(.+)$"),
    re.compile(rf"\b(?:use|switch to)\s+(.+?)\s+(?:as|for)\s+(?:the\s+|your\s+)?{_BRAIN_NOUN}$"),
    re.compile(r"^(?:(?:hey |ok )?jarvis[, ]+)?switch (?:over )?to (claude|ollama|local|auto|smart)"
               r"(?: (?:mode|brain|model|router))?$"),
)


_AUD_BT = re.compile(r"\b(?:use|switch (?:over )?to|connect|talk (?:through|on|with)|listen (?:through|on|with))\s+(?:my |the )?"
                     r"(?:bluetooth(?: headset| headphones| earbuds| mic(?:rophone)?)?|headset|headphones|earbuds|earphones|air ?pods|buds)\b")
_AUD_SYS = re.compile(r"\b(?:use|switch (?:back )?to|go back to)\s+(?:my |the )?(?:laptop|built[- ]in|pc|computer|default|normal|internal|system)"
                      r"\s+(?:mic(?:rophone)?|speakers?|audio|sound)\b|\b(?:use|switch (?:back )?to)\s+(?:the |my )?speakers\b")
_AUD_ASK = re.compile(r"\b(?:audio|sound) (?:status|check)\b|\bwhat audio devices\b|\bwhich (?:mic(?:rophone)?|speaker|headset|audio device)s? (?:are|is) "
                      r"(?:you|in use|being used)|\bwhat (?:mic(?:rophone)?|speaker) are you (?:using|listening)|\bis my (?:bluetooth |)(?:headset|headphones|earbuds) (?:connected|working)\b")


_SCR_VIEW = {"radar": "radar", "surroundings": "radar", "alerts": "alerts", "alert": "alerts", "threats": "alerts",
             "vitals": "vitals", "system": "vitals", "agents": "agents", "team": "agents", "news": "news",
             "headlines": "news", "command centre": "command", "command center": "command", "overview": "command",
             "dashboard": "dashboard", "clock": "command"}
_SCR_SHOW = re.compile(r"\b(?:show|put|display|cast|send|switch)\s+(?:the\s+|my\s+)?(" + "|".join(sorted(_SCR_VIEW, key=len, reverse=True))
                       + r")\s+(?:view\s+)?(?:on|to)\s+(?:the\s+|my\s+|all\s+(?:the\s+)?)?(?:tv|tvs|television|screens?|displays?|monitors?|big screen|projector)\b")
_SCR_ASK = re.compile(r"\b(?:which|what) (?:screens?|displays?|tvs?) (?:are|is) (?:connected|online|on)\b|\bscreen (?:link )?status\b")


async def i_screens(ctx, text, low):
    """v9.8 SCREEN LINK · "show the radar on the TV", "put alerts on all screens", "screen status"."""
    clean = low.strip(" .!?")
    m = _SCR_SHOW.search(clean)
    if not m and not _only(_SCR_ASK.pattern, clean):
        return None
    eng = ctx.get("screens")
    ui = [{"type": "dash-cmd", "target": "screens"}]
    if eng is None:
        return _r("No screens are connected yet. Open SCREEN LINK to connect a monitor or a TV.", "jarvis", ui=ui,
                  action={"name": "screens.status"})
    live = [d for d in eng.listing() if d["online"]]
    if not m:
        return _r((f"{len(live)} screen{'s' if len(live) != 1 else ''} online: " + ", ".join(f"{d['name']} showing {d['view']}" for d in live) + ".")
                  if live else "No screen is online right now. Open SCREEN LINK to connect one.", "jarvis", ui=ui,
                  action={"name": "screens.status"})
    view = _SCR_VIEW[m.group(1)]
    if not live:
        return _r("No screen is online right now. Connect one in SCREEN LINK first; it will show the view you choose.",
                  "jarvis", ui=ui, action={"name": "screens.view"})
    n = eng.set_all(view)
    skipped = len(live) - n
    return _r(f"Showing {view} on {n} screen{'s' if n != 1 else ''}." + (f" {skipped} TV{'s' if skipped != 1 else ''} can't show the full dashboard." if skipped else ""),
              "jarvis", ui=ui, action={"name": "screens.view"})


# ── v9.9 TRAVEL MODE · "I'm in Vijayawada for 3 days", "what's around me", "nearest hospital", "I'm back home"
_TRV_SET = re.compile(r"^(?:jarvis[, ]+)?(?:i am|i'm|im|we are|we're)\s+(?:now\s+)?(?:in|at|working from|staying in|operating from)\s+"
                      r"(?P<place>[a-z][a-z .'-]{1,40}?)(?:\s+for\s+(?P<n>\d{1,2}|a|one|two|three|four|five|six|seven|a few)\s+(?:days?|nights?))?$"
                      r"|^(?:jarvis[, ]+)?(?:set|change|switch|pin)\s+(?:my|the dashboard'?s?|the)\s+location\s+(?:to|at|as)\s+(?P<place2>[a-z][a-z .'-]{1,40}?)"
                      r"(?:\s+for\s+(?P<n2>\d{1,2}|a|one|two|three|four|five|six|seven|a few)\s+days?)?$")
_TRV_END = re.compile(r"\b(?:i'?m|i am|we'?re|we are)\s+back\s+home\b|\b(?:end|stop|turn off|exit)\s+(?:the\s+)?(?:travel mode|trip)\b")
_TRV_ASK = re.compile(r"\bwhat'?s\s+(?:around|near)\s+(?:me|here|us)\b|\b(?:my|the)\s+surroundings\b"
                      r"|\bnearest\s+(hospital|clinic|pharmacy|chemist|medical shop|police(?: station)?|petrol pump|fuel|atm|bank|ev charger|charging station|railway station|bus (?:stand|station))\b"
                      r"|\bair quality (?:here|around me)\b|\bwhere am i\b")
_TRV_NUM = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "a few": 3}
_TRV_CAT = {"hospital": "medical", "clinic": "medical", "pharmacy": "pharmacy", "chemist": "pharmacy", "medical shop": "pharmacy",
            "police": "police", "police station": "police", "petrol pump": "fuel", "fuel": "fuel", "atm": "cash", "bank": "cash",
            "ev charger": "ev", "charging station": "ev", "railway station": "transit", "bus stand": "transit", "bus station": "transit"}
_TRV_NOT_PLACES = {"home", "the office", "office", "a meeting", "the car", "trouble", "charge", "control", "the zone", "a call", "bed", "work"}


async def _trv_geocode(q: str, recent: list | None = None, home: str = "") -> dict | None:
    import places
    from travel import place_lookup
    known = place_lookup(q, recent)  # coordinates, or a place you set before (private trip file)
    if known:
        return known[0]
    return await places.find(q, home)


async def i_travel(ctx, text, low):
    clean = low.strip(" .!?")
    eng = ctx.get("travel")
    ui = [{"type": "dash-cmd", "target": "travel"}]
    if _TRV_END.search(clean):
        if eng is None or not eng.active():
            return _r("Travel mode is already off; the dashboard uses its automatic location.", "jarvis", ui=ui, action={"name": "travel.end"})
        eng.end()
        await _trv_tell(ctx, eng)
        return _r("Welcome back. Travel mode is off and the dashboard is back on its home location.", "jarvis", ui=ui, action={"name": "travel.end"})
    m = _TRV_SET.search(clean)
    if m and eng is not None:
        place = (m.group("place") or m.group("place2") or "").strip()
        if place in _TRV_NOT_PLACES:
            return None
        n = m.group("n") or m.group("n2")
        days = int(n) if n and n.isdigit() else _TRV_NUM.get(n or "", 3)
        if not n and re.match(r"^(?:jarvis[, ]+)?pin\b", clean):
            days = 0                 # "pin my location to …" = until changed
        import places
        try:
            hit = await ctx["_geocode"](place) if ctx.get("_geocode") else await _trv_geocode(place, eng.recent, places.home_country(ctx))
        except places.Unreachable:
            return _r(f"The place search doesn't answer right now, so I couldn't look up {place.title() if place.islower() else place}. Try again in a minute.", "jarvis", ui=ui, action={"name": "travel.start"})
        if not hit:
            return _r(f"I couldn't find a place called {place}. Type it in TRAVEL MODE and pick it from the list.", "jarvis", ui=ui,
                      action={"name": "travel.start"})
        res = eng.start(hit["name"], hit["lat"], hit["lon"], days, "voice")
        if not res.get("ok"):
            return _r(res.get("error", "I couldn't switch the location."), "jarvis", ui=ui, action={"name": "travel.start"})
        await _trv_tell(ctx, eng)
        span = "pinned until you change it" if not days else f"for {days} day{'s' if days != 1 else ''}"
        return _r(f"Location set: {hit['name']}, {span}. Weather, hazards and the radar now follow "
                  f"you there, and I'm gathering what's around you.", "jarvis", ui=ui, action={"name": "travel.start"})
    a = _TRV_ASK.search(clean)
    if not a or eng is None:
        return None
    s = await eng.surroundings()
    if not s.get("ok"):
        return _r("I don't have a location yet. Tell me where you are, for example: I'm in Vijayawada for 3 days.", "jarvis", ui=ui,
                  action={"name": "travel.brief"})
    place, worth = s["place"]["name"], s["place"].get("basis")
    want = a.group(1)
    off = f" from the centre of {place.split(',')[0]}" if worth in ("centre", "estimate") else " away"      # not known where in town you are: say so
    hint = " I only know your place from your internet address, so use GPS in TRAVEL MODE for the one closest to you." if worth == "estimate" else ""
    ess = ((s.get("essentials") or {}).get("data") or {}).get("categories") or []
    if want:
        if not ess:
            return _r(f"Nearby places are unavailable right now for {place}. Try again in a minute.", "jarvis", ui=ui, action={"name": "travel.brief"})
        cat = next((c for c in ess if c["key"] == _TRV_CAT.get(want)), None)
        if cat and cat.get("count") is None:
            return _r(f"I couldn't load {want}s near {place} just now; the map service didn't answer. Ask me again in a couple of minutes.",
                      "jarvis", ui=ui, action={"name": "travel.brief"})
        if not cat or not cat["nearest"]:
            return _r(f"No {want} is mapped within 5 km of {place} on OpenStreetMap.", "jarvis", ui=ui, action={"name": "travel.brief"})
        p = cat["nearest"][0]
        more = f" There are {cat['count']} within 5 km." if cat["count"] > 1 else ""
        return _r(f"Nearest {want}: {p['name']}, about {p['km']} km{off}.{more}{hint} It's on the TRAVEL MODE panel with a map link.",
                  "jarvis", ui=ui, action={"name": "travel.brief"})
    bits = [f"You're set to {place}." if s.get("mode") == "travel" else f"You seem to be in {place}." if worth == "estimate" else f"You're at home, {place}."]
    w = (s.get("weather") or {}).get("data")
    if w and w.get("temp_c") is not None:
        d0 = (w.get("days") or [{}])[0]
        bits.append(f"It's {round(w['temp_c'])} degrees, feels like {round(w['feels_c'])}" +
                    (f", {d0.get('rain_pct')}% chance of rain today" if d0.get("rain_pct") is not None else "") + ".")
    aq = (s.get("air") or {}).get("data")
    if aq and aq.get("us_aqi") is not None and aq.get("band"):
        bits.append(f"Air quality index {round(aq['us_aqi'])}, {aq['band']['label'].lower()}.")
    med = next((c for c in ess if c["key"] == "medical"), None)
    if med and med["nearest"]:
        bits.append(f"Nearest hospital or clinic: {med['nearest'][0]['name']}, about {med['nearest'][0]['km']} km{off}.{hint}")
    hz = s.get("hazards") or {}
    if hz.get("status") == "ok":
        bits.append((f"{hz['count']} active hazard{'s' if hz['count'] != 1 else ''} within {hz['radius_km']} km." if hz["count"] else
                     f"No active hazards within {hz['radius_km']} km.") + (f" {hz['gap']}" if hz.get("gap") else ""))
    else:
        bits.append("Hazards are unknown: no feed answers right now.")
    return _r(" ".join(bits), "jarvis", ui=ui, action={"name": "travel.brief"})


async def _trv_tell(ctx, eng) -> None:
    hub = ctx.get("hub")
    if hub:
        try:
            await hub.broadcast({"type": "travel", "trip": eng.public()})
        except Exception:
            pass


async def i_audio(ctx, text, low):
    """v9.7 AUDIO LINK · "use my headset", "switch back to the laptop mic", "audio status"."""
    clean = low.strip(" .!?")
    want = "bluetooth" if _AUD_BT.search(clean) else "system" if _AUD_SYS.search(clean) else None
    if want is None and not _AUD_ASK.search(clean):
        return None
    import audiodevices
    al = ctx.get("audiolink")
    if al is None:
        al = ctx["audiolink"] = audiodevices.AudioLink(ctx)
    ui = [{"type": "dash-cmd", "target": "audio"}]
    if want == "bluetooth":
        snap = al.snapshot()
        live = [h for h in snap["headsets"] if h["connected"]]
        if not live:
            al.set_pref("bluetooth", "bluetooth")      # used automatically the moment it connects
            return _r("No Bluetooth headset is connected right now. Turn it on and pair it in Bluetooth settings; "
                      "I'll switch to it automatically as soon as it connects.", "jarvis", ui=ui, action={"name": "audio.select"})
        mic_too = "speakers" not in clean and "headphones" not in clean or "mic" in clean
        al.set_pref("bluetooth" if mic_too else None, "bluetooth")
        h = live[0]["name"]
        return _r(f"Switched to {h}. " + ("I'm listening through its microphone and replying in your ears."
                                           if mic_too and live[0]["mic"] else "Replies now play in your headset."),
                  "jarvis", ui=ui, action={"name": "audio.select"})
    if want == "system":
        mic = "mic" in clean or "microphone" in clean
        spk = "speaker" in clean or "sound" in clean or "audio" in clean
        if not mic and not spk:
            mic = spk = True
        al.set_pref("system" if mic else None, "system" if spk else None)
        return _r("Back to the " + (" and ".join(x for x, on in (("built-in microphone", mic), ("default speakers", spk)) if on)) + ".",
                  "jarvis", ui=ui, action={"name": "audio.select"})
    snap = al.snapshot()
    ch = snap["chosen"]
    hs = [h["name"] for h in snap["headsets"] if h["connected"]]
    return _r(f"Listening with {ch['input'] or 'the Windows default microphone'}; replying through "
              f"{ch['output'] or 'the Windows default speaker'}. "
              + (f"Bluetooth connected: {', '.join(hs)}." if hs else "No Bluetooth headset is connected."),
              "jarvis", ui=ui, action={"name": "audio.status"})


async def i_brain(ctx, text, low):
    """"Jarvis, switch the brain to Ollama" / "use claude as the model": the same switch as the
    LLM SWITCH modal (/api/llm/active), so it persists in providers.json and every dashboard
    updates through the "models-updated" broadcast."""
    reg = ctx.get("providers")
    if reg is None:
        return None
    clean = low.strip(" .!?")
    want = None
    for rx in _BRAIN_RES:
        m = rx.search(clean)
        if m:
            want = re.sub(r"\b(please|now|instead|the|model|brain|provider)\b", " ", m.group(1))
            want = re.sub(r"\s+", " ", want).strip(" ,.")
            break
    if want is None:
        return None
    provs = reg.list()
    pid = _BRAIN_ALIASES.get(want)
    if pid is None:
        hit = next((p for p in provs if want in (p["id"].lower(), p["name"].lower())), None) or \
              next((p for p in provs if p["name"].lower().startswith(want) or p["id"].lower().startswith(want)), None)
        pid = hit["id"] if hit else None
    if pid is None or not any(p["id"] == pid for p in provs):
        names = ", ".join(p["name"].split(" (")[0] for p in provs)
        return _r(f"I don't have a brain called {want}, sir. Available: {names}.",
                  action={"name": "brain.switch", "target": want, "ok": False})
    if (ctx.get("rbac") or {}).get("role", "commander") != "commander":
        return _r("Switching the brain needs the commander role, sir.",
                  action={"name": "brain.switch", "target": pid, "ok": False})
    p = next(p for p in provs if p["id"] == pid)
    if p.get("locked"):
        return _r("Cloud brains need a Pro licence on this install, sir. Local models stay free.",
                  action={"name": "brain.switch", "target": pid, "ok": False})
    if p.get("active"):
        return _r(f"{p['name'].split(' (')[0]} is already the active brain, sir.",
                  action={"name": "brain.switch", "target": pid})
    res = reg.set_active(pid)
    if not res.get("ok"):
        return _r(f"I couldn't switch the brain: {res.get('error', 'refused')}.",
                  action={"name": "brain.switch", "target": pid, "ok": False})
    return _r(f"Switched the brain to {p['name'].split(' (')[0]}, sir.",
              ui=[{"type": "models-updated"},
                  {"type": "log", "level": "info", "msg": f"brain switched → {pid} (by command)"}],
              action={"name": "brain.switch", "target": pid})


# v10.1 · ENGINEERING: a job starts only for a request about a part of BUCS itself. Before, any sentence with a word like "error" and a word like
# "page" or "news" started one ("there was a crash on the highway, any news"), and "should I apply for this job" applied the waiting change.
_DEV_OWN = re.compile(r"\b(?:bucs|ucs|sidekick|orb|hud|command cent(?:er|re)|(?:the|this|your) dashboard)\b")
_DEV_PART = re.compile(r"\b(?:panel|section|card|tile|widget|button|digest)\b")
_DEV_MAKE = re.compile(r"^(?:fix|debug|troubleshoot|diagnose|repair|investigate|implement)\b|\bfix (?:it|that|this)$")
_DEV_DEFECT = re.compile(r"\b(?:not|never|no longer|stopped|(?:is|are|does|do|wo|can|did)n'?t)\s+(?:\w+\s+)?(?:work|show|load|updat|respond|open|refresh|appear|display)\w*|"
                         r"\bwhy\s+(?:is|are|does|do|wo|can|did|has|have)n'?t\b.*\b(?:work|show|load|updat|respond|open|refresh|appear|display)\w*|"
                         r"\b(?:broken|frozen|stuck|crash(?:es|ed|ing)?|buggy)\b")
_DEV_STATE = re.compile(r"\b(?:blank|empty|wrong|errors?|bugs?)\b")
_DEV_NEW = re.compile(r"^(?:add|implement|build|create)\s+(?:(?:a|an|another|one more)\s+)?(?:new\s+)?(?:[\w-]+\s+){0,3}?(?:panel|section|widget|tile|(?:dashboard )?feature)\b")
_DEV_OUT = re.compile(r"^remove\s+(?:the\s+)?(.{2,30}?)\s+(?:section|panel|card|tile|widget)$")
_DEV_ELSE = re.compile(r"\b(?:my (?!dashboard)\w+ (?:code|script|app|site|page|project)|python|javascript|java|html|css|essay|thesis|homework|resume|cv|document|docs?|report|letter|website|slides?|presentation|spreadsheet|excel|"
                       r"apps?|phone|car|vehicle|tesla|power ?bi|tableau|analytics|sales|solar)\b")
_DEV_WORDS = set("""the a an my your our this that it its is are was be has have had not isn isnt doesn doesnt won wont can cant don dont aren arent didn didnt t s never no longer anymore any anything nothing something everything
 data still again always often sometimes since today now yesterday morning why what when whenever i we you open opens opening click clicks press work works working show shows showing load loads loading update updates updating
 respond responds responding refresh refreshes refreshing appear appears display displays displaying broken frozen stuck crash crashes crashed crashing buggy blank empty wrong with error errors bug bugs fix debug troubleshoot
 diagnose repair investigate please jarvis stark tony sir and or but in on of for to at from all properly correctly right panel section card tile widget button digest feed page view list live mode there seems looks stopped just
 very so does do did will could would should inbox mic microphone voice vision clock chat conversation search weather network fleet system""".split())


def dev_request(low: str) -> bool:
    s = re.sub(r"[^\w\s'-]", " ", normalize(low)).strip()
    s = re.sub(r"\s+", " ", s)
    if _DEV_ELSE.search(s):
        return False
    if _DEV_NEW.search(s):
        return True
    m = _DEV_OUT.match(s)
    if m:
        return bool(section_named(m.group(1)) or _DEV_OWN.search(s))
    make, defect, state = _DEV_MAKE.search(s), _DEV_DEFECT.search(s), _DEV_STATE.search(s)
    if _DEV_OWN.search(s):
        return bool(make or defect or state)
    if not (make or defect or (state and _DEV_PART.search(s))):
        return False
    names = {w for name in (*VOICE_SECTIONS, *ALONE_SECTIONS) for w in name.split()}
    words = re.findall(r"[a-z0-9]+", s)
    return any(w in names or w in ("inbox", "mic", "microphone", "vision", "voice", "weather") for w in words) and all(w in _DEV_WORDS or w in names for w in words)


async def i_dev(ctx, text, low):
    dev = ctx.get("dev")
    if dev is None:
        return None
    lic = ctx.get("licensing")
    if lic is not None and not lic.allows("engineering"):
        if dev_request(low):
            return _r("Engineering mode is part of BUCS Pro, sir. Activate a licence in the LICENSE panel.")
        return None
    # approvals for the open engineering job
    stage = (dev.job or {}).get("stage")
    if stage == "proposed" and _only(r"\b(?:(?:go ahead|yes|okay|ok|sure)[\s,]+(?:and\s+)?)*(?:apply(?: it| that| this| (?:the|that|this|your) (?:fix|change|patch))?|do it|go ahead|implement (?:it|that|this|the (?:fix|change))|"
                                     r"make the (?:fix|change))\b", low):
        async def run(progress):
            await progress("applying the approved fix…")
            r = await dev.apply()
            if not r.get("ok"):
                return r.get("error", "Couldn't apply it, sir.")
            t = r["tests"]
            return (f"Applied — {len(r['changed'])} file{'s' if len(r['changed']) != 1 else ''} changed, tests "
                    f"{'passing' if t['ok'] else 'FAILING'}. Say keep it, undo that, or ship it.")
        return _r("Applying the fix now, sir.", slow=True, run=run, action={"name": "dev.apply"})
    if stage == "applied":
        for pat, fn, say in ((r"\b(?:undo|revert|roll ?back)(?: it| that| this| (?:the|that|this|your) (?:fix|change|patch))?\b", dev.undo, "Reverted."),
                             (r"\b(?:ship it|commit and push(?: it)?|push it)\b", dev.ship, None),
                             (r"\b(?:(?:looks|that is|that's|it is) good[\s,]+(?:and\s+)?)?(?:keep it|keep the (?:fix|change))\b|\b(?:that |it |this )?looks good\b", dev.keep, "Kept.")):
            if _only(pat, low):
                r = await fn()
                msg = say if r.get("ok") and say else (
                    f"Shipped as {r['commit']}{'' if r.get('pushed') else ' — push failed, check GitHub access'}."
                    if r.get("ok") else r.get("error", "That didn't work."))
                return _r(msg, action={"name": f"dev.{fn.__name__}"})
    if not dev_request(low):
        return None

    async def run(progress):
        await progress("reading the code and live diagnostics…")
        r = await dev.diagnose(text)
        if not r.get("ok"):
            return "I couldn't complete the diagnosis, sir. Details are on the engineering panel."
        tail = " I have a fix ready — say apply the fix, or use the panel." if r.get("fixable") else ""
        return r["summary"] + tail
    return _r("On it, sir. I'm looking into the code now — I'll show you what I find before changing anything.",
              slow=True, run=run, action={"name": "dev.diagnose"},
              ui=[{"type": "dev-open"}])


async def i_facts(ctx, text, low):
    """v10.1 · weather, time, date, this computer, calendar, inbox, news, threats, hazards…: only when the whole sentence is understood (facts.py)."""
    import facts
    return await facts.answer(ctx, text)


def _only(rx: str, low: str):
    """v10.1 · The match, if nothing else is said: "what is online" asks BUCS, "what is online learning" asks the agent."""
    import facts
    m = re.search(rx, low)
    return m if m and facts.filler(f"{low[:m.start()]} {low[m.end():]}") else None


async def i_network(ctx, text, low):
    net = ctx.get("net")
    if net is None:
        return None
    if _only(r"\b(?:run|start|do|perform)\s+(?:an?\s+|the\s+|another\s+)?(?:internet\s+|network\s+|wifi\s+)?speed ?test\b|\bspeed ?test (now|again)\b|^speed ?test$|\btest (my |the )?(internet|connection|wifi|network)( speed)?\b", low):
        async def run(progress):
            await progress("measuring download and upload…")
            res = await net.speed_test()
            if res.get("ok"):
                return f"Internet speed: {res['down_mbps']:.0f} megabits down, {res['up_mbps']:.0f} up, {net.last_latency_ms or 0:.0f} millisecond latency."
            return f"The speed test failed, sir: {res.get('error', 'unknown error')}"
        return _r("Running a speed test now, sir. About ten seconds.", "stark", slow=True, run=run,
                  action={"name": "network.speedtest"})


async def i_privacy(ctx, text, low):
    if not _only(r"\b(privacy (report|status|score|check|shield)|who is (bucs|the dashboard|this system|it) "
                     r"(talking|connected|connecting) to|what (data )?(leaves|is leaving|left) (this|my) (machine|computer|pc)|"
                     r"is (bucs|anything) (phoning home|sending my data))\b", low):
        return None
    ps = ctx.get("privacy")
    if ps is None:
        return _r("The Privacy Shield isn't loaded on this install.", "doom")
    return _r(ps.summary(), "doom", ui=[{"type": "dash-cmd", "target": "privacy"}],
              action={"name": "privacy.report"})


async def i_memory(ctx, text, low):
    mem = ctx.get("memory")
    if mem and _only(r"\b(what do you know about me|who am i|remember about me|my memory)\b", low):
        cm = ctx.get("commander")
        if cm is not None and cm.sections:
            meta = cm.meta()
            return _r(f"I hold your commander profile: {meta['sections']} sections, including "
                      f"{', '.join(meta['titles'][:4])}. {mem.summary_text()}")
        return _r(mem.summary_text())


async def i_vision(ctx, text, low):
    if _only(r"\b(what do you see|what am i doing|look at me|see me|analys?e me|how do i look)\b", low):
        return _r("Let me take a look, sir.", "vision", ui=[{"type": "vision-request"}])


async def i_missions(ctx, text, low):
    if not _only(r"\b(what are (the )?(agents|avengers|you all|the team) doing|mission status|active (missions|directives)|team status)\b", low):
        return None
    o = ctx.get("orchestrator")
    snap = o.snapshot() if o else {}
    act = [d for d in snap.get("directives", []) if d.get("status") == "active"]
    if not act:
        return _r("No active missions, sir. The team is on routine watch.", ui=[{"type": "dash-cmd", "target": "roster"}])
    lines = "; ".join(f"{d['agent'].title()} on {d['title']}" for d in act[:4])
    return _r(f"{len(act)} active: {lines}.", ui=[{"type": "dash-cmd", "target": "roster"}])


# ── actions ───────────────────────────────────────────────────────
_OPEN = r"\b(open|launch|start|run|bring up|show|display|pull up)\b"
_OPENING = re.compile(r"^(?:open|launch|start|run|load|show|display|bring up|pull up|fire up|go to|navigate to|visit|take me to)(?: up)?(?: me)?(?: the| my| a)?\s+(.+?)"
                      r"(?:\s+(?:app|application|program|window|website|site|page|folder|up|now|please|for me|again|and maximi[sz]e(?: it)?|(?:in|on) (?:an? |the |my |this )?(?:new tab|new window|browser|chrome|edge|"
                      r"full ?screen(?: mode)?|computer|pc|laptop|screen)|full ?screen))*$")


def _opening(low: str) -> str | None:
    """v10.1 · What an "open …" command names, when it says nothing else. "How do I open a terminal in VS Code?" and "show me how google makes
    money" are questions; before, they opened the terminal and google.com."""
    m = _OPENING.match(re.sub(r"[?!,]+", " ", normalize(low)).strip())
    return m.group(1) if m else None


async def i_windows(ctx, text, low):
    if _only(r"\block (my |the )?(computer|pc|screen|workstation|laptop)\b", low):
        return _r(None, action={"name": "win.lock"}, do=win_actions.lock_screen)
    if _only(r"\b(?:show|go to|clear) (?:me )?(?:the |my )?desktop\b|\bminimi[sz]e (?:everything|all(?: (?:the )?windows)?)\b", low):
        return _r(None, action={"name": "win.desktop"}, do=lambda: win_actions.shortcut("desktop"))
    if _only(r"\b(?:take|make|grab|save) (?:a |the )?(?:screen ?shot|screen ?grab|snapshot of (?:the|my) screen)\b", low):
        return _r(None, action={"name": "win.screenshot"}, do=lambda: win_actions.shortcut("snapshot"))
    m = _only(r"\b(?:turn |crank |put )?(?:the |your )?(volume|sound) (up|down)(?: by (\d+))?(?: percent|%)?(?: a (?:bit|little|lot))?|\b(turn|crank) (?:up|down) the (?:volume|sound)\b", low)
    if m:
        direction = m.group(2) or re.search(r"\b(up|down)\b", m.group(0)).group(1)
        steps = int(m.group(3)) // 2 if m.group(3) else 5      # one key ≈ 2%
        return _r(None, action={"name": f"win.volume_{direction}"},
                  do=lambda: win_actions.media_key(f"volume_{direction}", steps))
    if re.search(r"^\s*(mute|unmute)( (the )?(sound|audio|volume|computer))?\s*[.!]?$", low):
        return _r(None, action={"name": "win.mute"}, do=lambda: win_actions.media_key("mute"))
    for phrase, key in (("pause", "play_pause"), ("play music", "play_pause"), ("resume", "play_pause"),
                        ("next track", "next"), ("next song", "next"), ("skip song", "next"),
                        ("previous track", "previous"), ("previous song", "previous")):
        if re.search(rf"^\s*{phrase}(?:\s+(?:the|my|this|that|it|music|songs?|video|movie|playback|playing|track|audio|spotify|youtube|please|now|for me|again))*\s*[.!]?$", low):
            return _r(None, action={"name": f"win.media_{key}"}, do=lambda k=key: win_actions.media_key(k))
    what = _opening(low)
    if what in win_actions.APPS:
        return _r(None, action={"name": "win.open_app", "target": what}, do=lambda n=what: win_actions.open_app(n))
    if what in ("downloads", "documents", "desktop", "pictures", "music", "videos") and re.search(r"\bfolder\b|\bmy\b", low):
        return _r(None, action={"name": "win.open_folder", "target": what}, do=lambda f=what: win_actions.open_folder(f))


# well-known sites by spoken name (browser.parse_browser_intent only knows
# explicit URLs/domains like "open youtube.com")
SITES = {
    "youtube": "https://www.youtube.com", "gmail": "https://mail.google.com",
    "google calendar": "https://calendar.google.com", "google drive": "https://drive.google.com",
    "google maps": "https://maps.google.com", "maps": "https://maps.google.com",
    "google": "https://www.google.com", "github": "https://github.com",
    "linkedin": "https://www.linkedin.com", "netflix": "https://www.netflix.com",
    "spotify": "https://open.spotify.com", "whatsapp": "https://web.whatsapp.com", "whatsapp web": "https://web.whatsapp.com",
    "bucs website": "https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/",
    "bobbiey website": "https://saikiranthatikonda-coder.github.io/Avengers-Bobbiey-UCS/",
}


def browser_intent(text: str) -> dict | None:
    """{url, name, fullscreen} when the sentence is a command to open a website and nothing else."""
    what = _opening((text or "").lower())
    if what and re.fullmatch(r"https?://\S+|(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/\S*)?|world ?monitor(?:\.app)?", what):
        return browser.parse_browser_intent(text)
    if what in SITES:
        return {"url": SITES[what], "name": what.title(), "fullscreen": bool(re.search(r"\bfull ?screen\b", text.lower()))}
    return None


async def i_browser(ctx, text, low):
    intent = browser_intent(text)
    if not intent:
        return None
    known = programs.of(ctx)
    if known and programs.first(known.items, _opening(low), low):
        got = await i_programs(ctx, text, low)
        if got:
            return got

    def do():
        try:
            res = browser.open_url(intent["url"], fullscreen=intent["fullscreen"])
        except Exception as e:
            res = {"opened": False, "error": str(e)}
        fs = " in fullscreen" if intent["fullscreen"] else ""
        ok = bool(res.get("opened"))
        return {"ok": ok, "say": f"Opening {intent['name']}{fs}, sir." if ok
                else f"Unable to open {intent['name']}. {res.get('error', '')}", "browser": res}
    return _r(None, action={"name": "browser.open", "target": intent["url"]}, do=do,
              ui=[{"type": "browser", "event": "opened", "url": intent["url"], "name": intent["name"],
                   "fullscreen": intent["fullscreen"]}])


def _program(hit: dict) -> dict:
    return _r(None, action={"name": "win.open_app", "target": hit["name"]}, do=lambda: win_actions.open_program(hit["name"], hit["id"]))


async def i_programs(ctx, text, low):
    """v10.2: any program of this computer by its name, and "switch to Word" for a window that is open. Last, so BUCS's own sections and commands
    keep their names; "open the weather app" is the program."""
    got = await programs.meant(ctx, normalize(text), _opening(low))
    if not got:
        return None
    if "count" in got:
        return _r(f"I can open {got['count']} programs of this computer by name. Say “open” and the name." if got["count"] else "I could not read which programs this computer has.")
    if "none" in got:
        return _r(f"There is no program called {got['none']} on this computer.")
    if "ask" in got:
        return _r(f"That can be {programs.listing(got['ask'])}. Which one?")
    if got["do"] == "switch":
        name = got["name"] if got["name"] != got["name"].lower() else got["name"][:1].upper() + got["name"][1:]
        return _r(None, action={"name": "win.switch", "target": name}, do=lambda: win_actions.switch_to(got["window"]["hwnd"], name))
    return _program(got["program"])


_OPEN_SECTION = re.compile(r"^(?:open|show|display|bring up|pull up|launch|see|view)(?: up)?(?: me)?\s+(.+)$")


_SEC_WORD = re.compile(r"(?:threat|map|insight|feed|camera|agent|mission|schedule|calendar|alert)s?|security|global|agenda|intel(?:ligence)?|news|operator|roster|readiness|cent(?:er|re)|status|list|overview|matrix|board|and|the|my|all")


async def i_dashboard(ctx, text, low):
    if not re.search(_OPEN, low):
        return None
    m = _OPEN_SECTION.match(normalize(low))
    what = m.group(1) if m else ""
    sec = section_named(what)
    if sec and sec not in ("top", "bottom"):                  # v10: every section opens by its own name
        return _r(f"Here's the {_SEC_PRE.sub('', _SEC_POST.sub('', what))}.", ui=[{"type": "dash-cmd", "target": sec}],
                  action={"name": "dashboard.open", "target": sec})
    if not all(_SEC_WORD.fullmatch(w) for w in _SEC_PRE.sub("", _SEC_POST.sub("", what or low)).split()):
        return None                                           # anything else in it: a question or a task, not the name of a section
    for word, target in _SECTIONS.items():
        if re.search(rf"\b{word}", low):
            return _r(f"Bringing up {target} now, sir.", ui=[{"type": "dash-cmd", "target": target}],
                      action={"name": "dashboard.open", "target": target})


# order matters: actions that start with "open" (apps, sites) before dashboard
# sections, specific questions before broad ones
async def i_home(ctx, text, low):
    """v10 HOME LINK: a sentence that names something in the operator's Home Assistant."""
    import homelink
    return await homelink.intent(ctx, text, low)


async def i_native(ctx, text, low):
    """v10.3: "close it", "go back", "camera off", "refresh the news", "press SCAN" (acts.py)."""
    return acts.understand(ctx, low)


async def i_dashdo(ctx, text, low):
    """v10.4: "go to the model library and press speed test", "in threat analytics choose 2 h" (dashhands.py)."""
    import dashhands
    return await dashhands.intent(ctx, text, low)


_MY_PHONE = r"(?:my |the )?(?:(?:lost |android )?phone|iphone|mobile(?: phone)?)"
_PHONE = [(k, re.compile(r"^\W*(?:please |can you |could you )?(?:" + p + r")(?: please| now)?[.!?]*$", re.I)) for k, p in (
    ("stop", rf"(?:stop ringing {_MY_PHONE}|stop {_MY_PHONE} (?:from )?ringing)"),
    ("ring", rf"(?:ring|buzz|find|locate) {_MY_PHONE}|(?:make|let) {_MY_PHONE} ring|where(?:'s| is| did i (?:put|leave)) {_MY_PHONE}|i (?:can'?t|cannot) find {_MY_PHONE}|i(?:'ve| have)? lost {_MY_PHONE}"),
    ("how", rf"how(?:'s| is| much) {_MY_PHONE}(?:'s)?(?: battery)?(?: doing)?|(?:what(?:'s| is) )?{_MY_PHONE}(?:'s)? battery(?: level)?|is {_MY_PHONE} (?:connected|online|charging|charged)"),
    ("pair", rf"(?:connect|pair|link|add) (?:a |another |a new )?(?:new )?{_MY_PHONE}(?: (?:to|with) (?:the |my |this )?(?:pc|computer|bucs))?"))]


async def i_phone(ctx, text, low):
    """v10.7: "find my phone", "how is my phone's battery", "connect my phone" (mobile.py, phonecard.py). The code itself always needs a click."""
    st = ctx
    q = re.sub(r"\s+", " ", text.replace("\u2019", "'")).strip()
    k = next((k for k, p in _PHONE if p.match(q)), None)
    auth, cards = (st.get("talk_ctx") or {}).get("auth"), st.get("phone_cards")
    if k is None:
        return None
    ui = [{"type": "dash-cmd", "target": "mobile"}]
    phones = [{**p, **cards.card(p["id"])} for p in auth.phone_list()] if auth and cards else []
    if k == "pair":
        return {**_r("Here is MOBILE COMMAND. Press CONNECT A PHONE there, then scan the code with your phone."), "ui": ui, "intent": "phone"}
    if not phones:
        return {**_r("No phone is connected yet. In MOBILE COMMAND, press CONNECT A PHONE and scan the code."), "ui": ui, "intent": "phone"}
    live = [p for p in phones if p["live"]]
    if k == "how":
        p = live[0] if live else min(phones, key=lambda p: p["seen_min"])
        if p["heard_s"] is None:
            return {**_r(f"{p['name']} has not told me its battery yet. It does when BUCS is opened on it."), "ui": ui, "intent": "phone"}
        old = "" if p["live"] else f" That was {max(1, round(p['heard_s'] / 60))} minutes ago; it is not connected now."
        bat = f"at {p['battery']} percent" + (" and charging" if p["charging"] else "") if p["battery"] is not None else "connected"
        return {**_r(f"{p['name']} is {bat}.{old}"), "ui": ui, "intent": "phone"}
    if (ctx.get("rbac") or {}).get("role", "commander") != "commander":
        return _r("Only the commander may ring a phone.")
    if k == "stop":
        r = cards.ring
        p = next((p for p in phones if r and cards.wanted(r["id"]) and p["id"] == r["id"]), None)
        if p is None:
            return {**_r("No phone rings now."), "ui": ui, "intent": "phone"}
    elif len(live) > 1:                                                # the one in the hand must not ring instead of the lost one
        return {**_r(f"{len(live)} phones are connected: {' and '.join(p['name'] for p in live[:3])}. Press RING IT at the right one."), "ui": ui, "intent": "phone"}
    else:
        p = live[0] if live else min(phones, key=lambda p: p["seen_min"])
    act = {"name": "phone.ring" if k == "ring" else "phone.hush", "target": p["name"]}

    async def run(_p=None):
        r = await (st["phone_ring"] if k == "ring" else st["phone_hush"])(p["id"])
        act["ok"] = r["ok"]
        return (f"I asked {p['name']} to ring. Press I FOUND IT on it." if k == "ring" else "It is quiet again.") if r["ok"] else r["error"]
    return {"say": None, "agent": "captain", "slow": True, "run": run, "ui": ui, "action": act, "intent": "phone"}


_TRAY_SEC = re.compile(r"^(?:please |jarvis |bucs |sidekick |hey )*(?:show|open|put|send|bring) (?:me )?(?:the |my )?(.{2,40}?)(?: section| page| panel)? (?:on|to|onto) (?:my |the )(?:phone|mobile|cell ?phone)[ .!]*$", re.I)
_TRAY_TXT = re.compile(r"^(?:please |jarvis |bucs |sidekick |hey )*(?:send|text) (?:the (?:words?|text|note|message) )?[\"\u201c']?(.{2,2000}?)[\"\u201d']? to (?:my |the )(?:phone|mobile|cell ?phone)[ .!]*$", re.I | re.S)


async def i_tray(ctx, text, low):
    """v10.8: "show the news on my phone", "send milk and bread to my phone" (tray.py). It lands on the phone as a card; nothing opens there by itself."""
    import rights
    q = re.sub(r"[ \t]+", " ", text.replace("\u2019", "'")).strip()
    a, b = _TRAY_SEC.match(q), _TRAY_TXT.match(q)
    send, auth, cards = ctx.get("tray_send"), (ctx.get("talk_ctx") or {}).get("auth"), ctx.get("phone_cards")
    if not (a or b) or send is None or auth is None:
        return None
    phones = [{**p, **cards.card(p["id"])} for p in auth.phone_list() if p["id"] != rights.device()[0]] if cards else []
    import mobilesections
    sec = section_named(a.group(1).lower()) if a else None
    sec = next((k for k, v in mobilesections.BY.items() if sec in (k, v[3])), None) if sec else None
    if not phones or not sec and (not b or re.match(r"(?:this|that|it|these|those|the|my|a|an|me|him|her|them|everything)\b", b.group(1), re.I)):
        return None                                                    # "send this to my phone": what "this" is, the connected apps or the agents find out
    p = max(phones, key=lambda p: (p["live"], -p["seen_min"]))
    act = {"name": "tray.send", "target": p["name"]}

    async def run(_p=None):
        r = await send({"to": p["id"], "kind": "section", "go": sec} if sec else {"to": p["id"], "kind": "text", "text": b.group(1)}, rights.device()[1] or "THIS PC")
        act["ok"] = r["ok"]
        return r["error"] if not r["ok"] else f"It is on {p['name']}." if p["live"] else f"It waits for {p['name']} and appears there when BUCS is opened on it."
    return {"say": None, "agent": "captain", "slow": True, "run": run, "ui": [], "action": act, "intent": "tray"}


async def i_things(ctx, text, low):
    """v11: the operator's own things without an app: "is the washing machine finished", "set the bedroom AC to 23", "I cleaned the AC filter" (dumbthings.py)."""
    import dumbthings
    return await dumbthings.intent(ctx, text, low)


async def i_device(ctx, text, low):
    """v10.9: an order to one connected device by its name, or to the screens of this PC (devspeak.py)."""
    import devspeak
    r = await devspeak.intent(ctx, text)
    return {**_r(r["say"]), "agent": "stark", "action": {"name": "devices.press"}, "intent": "devices"} if r else None


async def i_devices_all(ctx, text, low):
    """v10.8: one question, one answer from every connected device (together.py). No AI is needed for it."""
    import rights
    import together
    w = together.understand(text)
    if w is None or w["kind"] == "smart" and ctx.get("home"):
        return None
    await together.get(ctx).ready()
    ms, _ = together.get(ctx).machines()
    if rights.guest():
        ms = together.veiled(ms)
    if not any(m["agent"] for m in ms) and w["what"] == "on" and not w["kind"]:
        return None                                                    # nothing of its own is connected: the agents answer from the sections
    return {**_r(together.tell(w, ms)["say"]), "agent": "stark", "ui": [{"type": "dash-cmd", "target": "together"}], "action": {"name": "devices.ask"}, "intent": "devices"}


async def i_links(ctx, text, low):
    """v10.4: "send dinner is ready to telegram", "add milk to todoist" (links.py)."""
    import links
    return await links.intent(ctx, text, low)


async def i_tactical(ctx, text, low):
    """v11: "tactical analysis", "what changed since I last looked", "what matters most now" (tactical.py). Reads only."""
    import tactical
    return await tactical.intent(ctx, text, low)


async def i_dayfilm(ctx, text, low):
    """v11.1: "show me the film of my day", "make a film of my week", "play my year" (dayfilm.py). Reads only."""
    import dayfilm
    return await dayfilm.intent(ctx, text, low)


async def i_tripwires(ctx, text, low):
    """v11: "set a tripwire for the site visit tomorrow 3 to 6 pm" drafts, "arm the tripwires" arms (tripwires.py)."""
    import tripwires
    return await tripwires.intent(ctx, text, low)


async def i_intelligence(ctx, text, low):
    """v11: "what are the odds it stays dry tomorrow", "what breaks my day", "find the invoice in my files" (intelligence.py)."""
    import intelligence
    return await intelligence.intent(ctx, text, low)


async def i_futures(ctx, text, low):
    """v11.1: "best time for a run tomorrow", "show my futures" (futures.py). It only reads."""
    import futures
    return await futures.intent(ctx, text, low)


async def i_watch(ctx, text, low):
    """v10.4: "tell me when example.com changes" (watchtower.py)."""
    import watchtower
    return await watchtower.intent(ctx, text, low)


async def i_gear(ctx, text, low):
    """v11: "what's my heart rate?" and "can I connect my Oura ring?" (smartgear.py). It only reads."""
    import smartgear
    return await smartgear.intent(ctx, text, low)


# dictated for sure: with a colon, "that", "saying", or "note to self". "Note that …" alone belongs to the team's memory (i_remember).
_NOTE = re.compile(r"^\W*(?:please )?(?:(?:take|make|write|add|save) (?:down )?a (?:quick )?note(?::| that:?| saying:?)|note(?: down)?:|note down that|note to self[:,]?)\s+(?P<t>.{2,})$", re.I)
# spoken without a colon: not when the next word asks for a text to be written ("make a note about …", "… thanking the team")
_NOTE_BARE = re.compile(r"^\W*(?:please )?(?:(?:take|make|add) (?:down )?a (?:quick )?note,? (?!(?:to|about|on|of|in|for|from|as|with|please|now|down|and|then|when|if|every|\w+ing)\b)"
                        r"|note down,? (?!(?:the (?:main|key|most|important)|this|that|these|those|please|what|how|everything|all|\w+ing)\b))(?P<t>.{2,})$", re.I)
_SWARM = re.compile(r"^\W*(?:please )?(?:(?:start|launch|run|send) (?:a |the )?(?:mission )?swarm(?:(?: (?:on|for|to|about))?:| (?:on|for|to|about))|(?:mission )?swarm:)\s+(?P<t>.{4,})$", re.I)


async def i_note(ctx, text, low):
    """v10.5: "take a note: buy oat milk" """
    q = re.sub(r"\s+", " ", text).strip().replace(" :", ":")
    m = _NOTE.match(q) or _NOTE_BARE.match(q)
    add = ctx.get("note_add")
    if not m or add is None:
        return None
    t, act = m["t"].strip(), {"name": "note.add", "target": ""}

    async def run(_p=None):
        if len(t) > 200:
            act["ok"] = False
            return "A note holds 200 characters. This one is longer, so I did not save it."
        r = await add(t)
        act["ok"] = r["ok"]
        return "Noted." if r["ok"] else f"I did not save it: {r.get('error', 'the note is empty')}."
    return {"say": None, "agent": "captain", "slow": True, "run": run, "ui": [{"type": "dash-cmd", "target": "productivity"}], "action": act, "intent": "note"}


async def i_swarm(ctx, text, low):
    """v10.5: "swarm: plan my week": all ten agents on one goal, like the button of MISSION SWARM."""
    m = _SWARM.match(re.sub(r"\s+", " ", text).strip().replace(" :", ":"))
    if not m or ctx.get("app") is None:
        return None
    if (ctx.get("rbac") or {}).get("role", "commander") != "commander":
        return _r("Only the commander may start a swarm.")
    goal, act = m["t"].strip(), {"name": "swarm.run", "target": m["t"].strip()[:80]}

    async def run(_p=None):
        import swarm
        r = swarm.get(ctx).start(goal, ctx["app"])
        act["ok"] = r["ok"]
        return "All ten are on it. MISSION SWARM shows who finds what, and the answer." if r["ok"] else f"The swarm did not start: {r['error']}."
    return {"say": None, "agent": "jarvis", "slow": True, "run": run, "ui": [{"type": "dash-cmd", "target": "swarm"}], "action": act, "intent": "swarm"}


async def i_scout(ctx, text, low):
    """v10.4: "scout solar panels for the last week" (scout.py)."""
    import scout
    return await scout.intent(ctx, text, low)


async def i_section_near(ctx, text, low):
    """v10.4, last of all: a section whose name was nearly right. Programs, websites and every other command had their turn."""
    m = re.match(r"^(?P<v>open|show(?: me)?|go to|take me to|scroll to|jump to|bring up|pull up|navigate to|move to|switch to)\s+(?P<n>.+?)(?P<w>\s+(?:section|panel|page|card|tab))?$", normalize(low))
    if not m or "." in m["n"] or len(m["n"].split()) > 5 or re.match(r"(?:my|a|an|some|all) ", m["n"]) and not m["w"]:
        return None
    if not m["w"] and m["v"].startswith(("show", "switch")):         # "show me my notes" is a question for the agents, not a section
        return None
    sec = section_guess(m["n"], 0.8 if m["w"] else 0.87)
    if sec is None:
        name = re.sub("^the ", "", m["n"])
        return _r(f"There is no section called {name}. Press control and K to see them all.", action={"name": "dashboard.open", "ok": False}) if m["w"] and re.search(r"section|panel", m["w"]) else None
    name = next(n for n, k in {**ALONE_SECTIONS, **VOICE_SECTIONS}.items() if k == sec)
    return _r(f"Here's the {name}.", ui=[{"type": "dash-cmd", "target": sec}], action={"name": "dashboard.open", "target": sec})


async def i_autopilot(ctx, text, low):
    """v10.4: "autopilot off", "is the autopilot on?", "skip all approvals" (autopilot.py)."""
    import autopilot
    return autopilot.understand(ctx, text)


HANDLERS = [i_autopilot, i_phone, i_devices_all, i_tray, i_links, i_dayfilm, i_tactical, i_tripwires, i_watch, i_futures, i_intelligence, i_gear, i_scout, i_note, i_swarm, i_conversation, i_agentvoice, i_handsfree, i_remember, i_things, i_home, i_device, i_sidekick, i_scan, i_connection, i_webhands, i_hyperdrive, i_computeruse, i_brain, i_dev, i_skywindow, i_facts, i_intel93, i_movement, i_osint_mesh,
            i_connections, i_livetrack, i_region_map, i_travel, i_audio, i_screens, i_dashdo, i_native, i_ui, i_windows, i_browser, i_network, i_privacy, i_memory, i_vision, i_missions, i_dashboard, i_programs, i_section_near]


_HOWTO = re.compile(r"\bhow (?:do|does|did|to|can|could|should|would|come)\b|^\W*why\b|\bshow me how\b")


async def match(ctx: dict, text: str) -> dict | None:
    """What a sentence means, with the rights of whoever said it (rights.py)."""
    res = await _match(ctx, text)
    if not rights.guest():
        return res
    return rights.judge(res) if res else rights.refusal() if rights.order(normalize(text)) or rights.order(text) else None


def no_please(text: str) -> str:
    """The sentence without a last "please". rights.words() reads it the same way: what is understood in this form is private in this form."""
    return re.sub(r"(?<=\S),? please\W*$", "", re.sub(r"\s+", " ", text or "").strip(), flags=re.I)


async def _match(ctx: dict, text: str) -> dict | None:
    """First matching fast-path intent, or None (→ agent/LLM path). Tried as said first, then in
    normalised form (fillers, a leading agent name and known mis-hearings removed)."""
    low = re.sub(r"\s+", " ", (text or "").lower()).strip()
    if not low:
        return None
    if _HOWTO.search(low) and not re.search(r"\bhow do i look\W*$", low):      # v10.1: "how do I lock my computer automatically?" used to lock it
        for t, l in ((text, low), (normalize(text), normalize(text))):      # "take a note: ask Ben how to fix it": the how belongs to the note, not to the question
            if l and (res := await _match_once(ctx, t, l, [i_note, i_swarm, i_scout, i_gear])):
                return res
        return await _match_once(ctx, text, low, [i_dev]) if not rights.guest() and re.match(r"\W*(?:\w+\W+)?why\b", low) and dev_request(low) else None
    res = await _match_once(ctx, text, low)
    whole = re.sub(r"\s+", " ", text).strip()
    said = no_please(whole)
    if res is None and said != whole:                                       # "... with 70% by Friday please": the normalised form below has no % and no degrees
        res = await _match_once(ctx, said, said.lower())
    if res is None:
        norm = normalize(text)
        if norm and norm != low.strip(" .!?"):
            res = await _match_once(ctx, norm, norm)
            if res is not None:
                res["normalized"] = norm
    return res


async def _match_once(ctx: dict, text: str, low: str, handlers: list | None = None) -> dict | None:
    guest = rights.guest()
    for h in handlers or HANDLERS:
        if guest and not rights.reaches(h.__name__, low):          # these act while they match
            continue
        try:
            res = await h(ctx, text, low)
        except Exception as e:                    # a broken handler must never block the LLM path
            res = None
            if ctx.get("hub"):
                await ctx["hub"].broadcast({"type": "log", "level": "warn",
                                            "msg": f"intent {h.__name__} failed: {e}"})
        if res:
            res["intent"] = res.get("intent") or h.__name__[2:]
            return res
    return None


# ── delegation: which specialist owns a free-form request ─────────
ROUTES = [
    ("bob",     r"\b(sign[- ]?off|approv(e|al|als)|oversee|supervis\w*|orchestrat\w*|self[- ]?(develop\w*|improv\w*|evol\w*)|"
                r"evolution|governance|whole team|team (status|report|overview)|system[- ]level|who should handle)\b"),
    ("captain", r"\b(schedule|meeting|calendar|brief(ing)?|remind|plan my|agenda|today's plan)\b"),
    ("stark",   r"\b(cpu|process|system|disk|code|script|automate|performance|laptop|computer|windows|driver|bug)\b"),
    ("hulk",    r"\b(memory|ram|gpu|compute|heavy|model|cluster|benchmark)\b"),
    ("doom",    r"\b(cyber|hack(ed|er|ers|ing)?|breach(ed|es)?|malware|ransomware|phishing|scam|vulnerab\w*|cves?|"
                r"exploit\w*|firewall|exposure|attack surface|harden\w*|security (posture|scan|audit|score)|"
                r"intrusion|threat hunt\w*|sitrep|global (situation|awareness))\b"),
    ("widow",   r"\b(research|investigate|intel|news|threat|security|risk|who is|what happened)\b"),
    ("hawkeye", r"\b(monitor|watch|anomal|alert|vitals|spike)\b"),
    ("thor",    r"\b(announce|email|mail|message|draft|write to|tell everyone)\b"),
    ("vision",  r"\b(summari[sz]e|synthesi[sz]e|connect the dots|big picture|analy[sz]e)\b"),
]


# "doom, are we safe" · "hey widow what is new": the request starts with an agent's name. A bare name needs a comma
# (or "hey" before it): "vision board ideas" is not for VISION.
_WHO = {"jarvis": "jarvis", "captain america": "captain", "captain": "captain", "cap": "captain", "stark": "stark", "tony": "stark",
        "iron man": "stark", "black widow": "widow", "widow": "widow", "natasha": "widow", "hawkeye": "hawkeye", "hulk": "hulk", "thor": "thor",
        "vision": "vision", "doctor doom": "doom", "dr doom": "doom", "doom": "doom", "bobbiey": "bob", "bobby": "bob", "bob": "bob"}
_NAMED = "|".join(sorted(_WHO, key=len, reverse=True))
_ADDRESS = re.compile(rf"^\W*(?:(?:hey|ok|okay|hi|hello)[\s,]+({_NAMED})\b[\s,:]*|({_NAMED})\s*[,:]\s*)(?=\w)", re.I)


def addressed(text: str) -> str | None:
    """The built-in agent a request is addressed to by name, or None."""
    m = _ADDRESS.match(text or "")
    return _WHO[(m[1] or m[2]).lower()] if m else None


def delegate(text: str) -> str | None:
    """Specialist for an unaddressed request, or None (JARVIS keeps it)."""
    low = (text or "").lower()
    for agent, pat in ROUTES:
        if re.search(pat, low):
            return agent
    return None
