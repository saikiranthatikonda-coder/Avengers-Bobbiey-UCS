"""BASIC AWARENESS · what every agent knows about BUCS before it answers anything (v9.17).

Agents were answering without basic facts about their own dashboard: they said "your calendar isn't
connected" while events sat on the agenda, quoted the city the PC guessed at startup after the operator
had set a new location, and didn't know the newest sections existed. This block fixes that. It is
short (one paragraph), built from live state on every request (cached 15 s), and only states facts:

- where the dashboard is set to be (and how: TRAVEL MODE, set on the dashboard, or detected)
- what is connected: calendar and mail accounts, events added in BUCS, tasks
- which brain is answering, and whether the microphone is actually delivering sound
- every section the agents can read, open or explain, and what they can do with them
- an answer-discipline rule: answer what was asked; no unrelated filler from other panels

Nothing private beyond what the dashboard already shows the commander; observers get no agenda counts."""

from __future__ import annotations

import time
import plain

CACHE_S = 15.0
_cache: dict = {"t": 0.0, "key": None, "text": ""}

SECTIONS = ("HOMOSAPIEN × SUPER INTELLIGENCE with SIDEKICK CORE (listen, see, think, speak, act, home; the conversation, running work, add-ons; scan everything: what needs you)", "HYPERDRIVE (voice computer control)", "ROUTINE FORGE (scheduled AI)", "AI FRONTIER", "MODEL ARENA",
            "MISSION SWARM", "EXTRAORDINARY INTELLIGENCE (proof mode, weather odds, track record, day premortem, personal normal, find anything, rival explanations)", "82 FUTURES (every weather run of the next two days, the best hour for a plan)", "Everyday things (old remotes, plugs, meters, labels, chores)", "TACTICAL ANALYSIS (what changed, what matters and why, options, next moves; rival explanations)", "TRIPWIRES (the assumptions of a plan, watched by code)", "HORIZON (next 24 hours)", "TRUTH ENGINE", "Computer Use", "Phone agent", "Evolution",
            "AI Control Center", "Custom agents", "Open intelligence", "Situation brief", "Connections hub",
            "Disaster response", "Audio link", "Screen link", "Travel mode", "Radar / surroundings", "Movement patterns (sky, storms, satellites, ships, my camera, my rhythm)", "Sky window (planets, stars, ISS passes tonight)", "OSINT theatre",
            "Watch zones & incidents", "Time machine", "DAY FILM (your day, week or year)", "Device mesh", "Devices", "Smart devices (health, wearables, headsets, glasses)", "Cyber analyst", "Privacy shield",
            "DOOM sentinel", "Global activity map", "India & Telangana maps", "Threat matrix", "Fleet", "Self-healing",
            "Agenda & inbox", "Weather", "News", "Insights", "Agent Army (the ten agents)")

RULES = ("Answer the question that was asked first, in one or two sentences. Do NOT add unrelated dashboard facts "
         "(system load, mission-board items, sightings, other panels) unless they are urgent AND bear on the question. "
         "Never say a service is not connected when the facts above show it is.")


def _commander(state) -> bool:
    return (state.get("rbac") or {}).get("role", "commander") == "commander"


def _location(state) -> str:
    try:
        from travel import dashboard_location
        h = dashboard_location(state)
    except Exception:
        h = None
    if not h:
        return "Location: not known yet."
    how = {"gps": "this device's own GPS" + (f" (±{h['accuracy_m']} m)" if h.get("accuracy_m") else ""),
           "travel": "set by the operator in TRAVEL MODE" + (" (pinned)" if h.get("pinned") else ""),
           "set": "set by the operator on the dashboard"}.get(h.get("source"), "detected from the network (approximate)")
    return f"Location: {h.get('name') or 'unnamed place'}, {how}."


def _agenda(state) -> str:
    ag = state.get("agenda")
    if ag is None:
        return "Agenda: not running."
    try:
        s = ag.snapshot()
    except Exception:
        return "Agenda: unreadable right now."
    srcs = [x for x in (s.get("sources") or []) if x and x != "local"]
    if s.get("source") == "google" and "google" not in srcs:
        srcs.insert(0, "google")
    local_n, evs, tasks = s.get("local_events") or 0, s.get("events") or [], s.get("tasks") or []
    if not _commander(state):
        return "Agenda: " + ("connected" if srcs else "no account connected") + " (details for the commander only)."
    parts = [f"accounts connected: {', '.join(srcs)}" if srcs else "no calendar or mail account connected"]
    parts.append(f"{plain.many(len(evs), 'upcoming event')} in view" + (f", {local_n} added in BUCS itself" if local_n else ""))
    if tasks:
        parts.append(f"{plain.many(len(tasks), 'open task')}")
    if s.get("emails"):
        parts.append(f"{plain.many(len(s['emails']), 'recent email')}")
    return "Agenda: " + "; ".join(parts) + "."


def _brain_and_mic(state) -> str:
    b = state.get("brain")
    mode = getattr(b, "mode", "offline") if b is not None else "offline"
    prov = getattr(b, "provider_name", None) if b is not None else None
    brain = {"llm": "Claude", "local-llm": "a local model (Ollama)"}.get(mode, "offline templates (no AI model connected)")
    if prov:
        brain = f"{prov} (chosen in the LLM switch)"
        now, why = b.stand_in() if hasattr(b, "stand_in") else ("", "")
        if why:
            brain = f"{now}, because {prov} does not answer: {why}"
    mic = ""
    v = state.get("voice")
    if v is not None:
        try:
            d = v.diagnostics()
            if d.get("status") == "listening" and not d.get("noise_rms") and not d.get("mic_peaks"):
                mic = " Microphone: open but delivering pure silence (likely muted in Windows or by the laptop's mic key)."
            elif d.get("mic_quiet"):
                mic = " Microphone: working but very quiet (input volume low)."
            else:
                mic = " Microphone: working."
        except Exception:
            mic = ""
    return f"Answering brain: {brain}.{mic}"


def _live_sections(state) -> str:
    bits = []
    fg = state.get("forge")
    if fg is not None:
        try:
            on = [r for r in fg.items if r.get("enabled")]
            bits.append(f"{plain.many(len(on), 'routine')} scheduled in ROUTINE FORGE")
        except Exception:
            pass
    hd = state.get("hyperdrive")
    if hd is not None:
        try:
            st = hd.stats
            bits.append(f"HYPERDRIVE {'busy' if hd.busy else 'idle'}, {plain.many(st.get('instant', 0), 'instant run')} so far")
        except Exception:
            pass
    sw = state.get("swarm")
    if sw is not None and getattr(sw, "busy", False):
        bits.append("a Mission Swarm is running now")
    return ("Live: " + "; ".join(bits) + ".") if bits else ""


def _senses(state) -> str:
    """What is really switched on, so that no agent claims to see or do what it can't (or the other way round)."""
    try:
        import connection
        return "Your senses right now (HOMOSAPIEN × SUPER INTELLIGENCE): " + " ".join(connection.lines(state))
    except Exception:
        return ""


def block(state: dict | None) -> str:
    """The awareness paragraph for an agent prompt. Never raises; '' when there is no state."""
    st = state or {}
    if not st:
        return ""
    key = (id(st), _commander(st))
    now = time.time()
    if _cache["key"] == key and now - _cache["t"] < CACHE_S:
        return _cache["text"]
    try:
        lines = [_location(st), _agenda(st), _brain_and_mic(st), _senses(st), _live_sections(st),
                 "Dashboard sections you can read, open (\"take me to …\") or explain with AI LENS (\"explain …\"): "
                 + ", ".join(SECTIONS) + ".",
                 "You can also schedule jobs (ROUTINE FORGE), run a Mission Swarm or a Model Arena round, and control "
                 "this PC through HYPERDRIVE, whose safety gate checks every action.", RULES]
        text = "[BUCS AWARENESS — true right now; use it, don't recite it:\n" + "\n".join(f"• {x}" for x in lines if x) + "]\n"
    except Exception:
        text = ""
    _cache.update(t=now, key=key, text=text)
    return text


# ── AGENT MIND panel (static/mind.js): the same facts, structured ─────────────────
def facts(state: dict | None) -> dict:
    st = state or {}
    cmd = _commander(st)
    try:
        from travel import dashboard_location
        here = dashboard_location(st)
    except Exception:
        here = None
    out = {"ok": True, "commander": cmd,
           "location": ({"name": here.get("name"), "source": here.get("source"), "pinned": here.get("pinned")} if here and cmd
                        else {"source": (here or {}).get("source")} if here else None),
           "agenda": _agenda(st).replace("Agenda: ", "", 1),
           "brain": _brain_and_mic(st).split(" Microphone:")[0].replace("Answering brain: ", "").rstrip("."),
           "mic": None, "live": _live_sections(st).replace("Live: ", "").rstrip(".").split("; ") if _live_sections(st) else [],
           "rules": RULES}
    m = _brain_and_mic(st)
    if " Microphone:" in m:
        txt = m.split(" Microphone:", 1)[1].strip().rstrip(".")
        out["mic"] = {"text": txt, "state": "muted" if "silence" in txt else "quiet" if "quiet" in txt else "ok"}
    try:
        import dashboard_context as dc
        out["readers"] = [{"key": k, "title": v[0]} for k, v in dc.SECTIONS.items()]
        last = dict(dc.LAST or {})
        out["last_grounding"] = {"ts": last.get("ts"), "sections": last.get("sections") or [],
                                 "chars": last.get("chars")} if last else None
    except Exception:
        out["readers"], out["last_grounding"] = [], None
    return out


def build_router(ctx):
    from fastapi import APIRouter
    r = APIRouter()

    @r.get("/api/awareness")
    async def awareness_state():
        st = ctx["state"]
        d = facts(st)
        d["block_chars"] = len(block(st))
        return d

    return r
