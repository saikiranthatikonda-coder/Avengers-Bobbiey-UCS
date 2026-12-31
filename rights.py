"""Who may do what (v10.7). A phone or browser that is only signed in may SEE, ASK and STOP. What acts on the PC needs its right: this PC itself, or a phone that got FULL CONTROL
there, over an encrypted address (main._hands). Three doors hold to it, so that no single route or sentence has to remember it:
  gate()      every writing address of the API (main.auth_gate)
  sentence()  every order that BUCS understands by itself (intents.match): for such a caller the parts that act while they listen are not even asked
  tools       the tools of the agents (talk.call)
What a route refuses a device or a role, no other way gives it either: part 3 marks what is the commander's own (his body, plans, habits, files) and
decides who hears it, for every answer, live message, log line, push message and kept conversation.
"""
from __future__ import annotations

import contextlib
import contextvars
import re
import sys

CONTROL = "This device may see, ask and stop. For orders to the PC it needs FULL CONTROL: ask for it under LINK in the app, or in MOBILE COMMAND."
HTTPS = "This phone has FULL CONTROL, but only over the encrypted address (https://….ts.net). Connect it with CONNECT A PHONE in MOBILE COMMAND."

# ── 1. addresses that a signed-in device without that right may write to: asking, stopping, its own things, and notes ──
FREE = re.compile(r"/api/(?:command(?:/cancel)?|ask|quote|knowledge/ask|lens(?:/sweep)?|connection/(?:stop|explain)|sidekick/stop|hyperdrive/stop|swarm/stop|computeruse/control"      # computeruse/control lets such a caller only stop
                  r"|agentos/(?:chat|approvals/[^/]+)|notes(?:/[^/]+)?|tasks(?:/[^/]+)?|mobile/(?:ask|claim|beat|ringing|push)|auth/(?:login|logout)|brief/now|(?:news|disaster|openintel)/refresh"
                  r"|livefacts/sources|together/(?:ask|tasks/stop)|tray/[0-9a-f]{16}/drop|scout/run|system/update/check|vision/analyze|presence|travel/brief|healthlink/phone|things/label/[0-9A-Za-z]{10}/done)")


def may(path: str) -> bool:
    return bool(FREE.fullmatch(path.rstrip("/")))


# ── 2. sentences ──
# these handlers act while they match (they switch, take an open question, start a task): such a caller never reaches them
ACTING = {"i_autopilot", "i_conversation", "i_agentvoice", "i_handsfree", "i_remember", "i_home", "i_device", "i_sidekick", "i_webhands", "i_hyperdrive", "i_computeruse", "i_brain", "i_dev", "i_travel", "i_audio", "i_screens", "i_dashdo", "i_native", "i_vision"}
# … except to stop: that is open to every signed-in device
STOPS = {"i_computeruse", "i_autopilot"}
STOP = re.compile(r"^(?:please |jarvis |bucs |hey |[, ])*(?:(?:stop|cancel|abort|halt|kill) (?:the )?computer[- ]use(?: task)?|(?:stop|end|switch off|turn off|disable) (?:the )?auto ?pilot|auto ?pilot off)[ .!]*$", re.I)
# what the others may do for it: move the view, read, and write a note
ACTIONS = re.compile(r"computeruse\.stop|autopilot\.off|devices\.ask|dashboard\.(?:open|scroll|section|fullscreen|map_\w+|region_\w+|lens)|(?:radar|movement|sentinel|incidents|privacy|tactical)\.report|brief\.now|connections\.\w+|mesh\.status|trips\.status|timeline\.summary|osint\.brief"
                     r"|network\.speedtest|zones\.open|note\.add|scout\.run|lens\.sweep|smartgear\.way|odds\.ask|futures\.ask|things\.ask")
ORDER = re.compile(r"^(?:please |can you |could you |will you |jarvis |bucs |sidekick |hey )*(?:open|launch|close|quit|exit|lock|unlock|mute|unmute|louder|quieter|turn (?:on|off|up|down|it|the)|switch|set (?:the|my|a|volume)|use (?:my|the|claude|gpt|gemini|ollama)|play|pause|next (?:song|track)|"
                   r"type|click|press|scroll|minimi[sz]e|maximi[sz]e|shut ?down|restart|reboot|sleep|enable|disable|activate|dim|brighten|delete|remove|install|uninstall|apply|ship|undo|approve|allow|forget|remember|project|cast|hyperdrive|autopilot|camera|volume|new tab|take a screen ?shot|start (?:a |the )?(?:task|swarm|call)|call )\b", re.I)


# which device asks: set by main.auth_gate for each request, and inherited by everything that this request starts. ("", "") = this PC itself.
ORIGIN: contextvars.ContextVar = contextvars.ContextVar("bucs_origin", default=("", "", True))


# what an AI may use for a device that may only see and ask: reading tools and a note; never the eyes at this PC, its browser or the buttons of its page
NOTES = {"memory_remember", "remember"}
HERE_ONLY = {"look_at_screen", "look_at_camera", "browser_task"}


OWN_TOOLS = {"tripwire_draft", "day_premortem"}      # tools that take or give the commander's plans


def tool_ok(name: str, tier: str) -> bool:
    return origin()["full"] or (tier == "read" or name in NOTES) and name not in HERE_ONLY | {"dashboard_controls"}


def origin() -> dict:
    i, name, full = ORIGIN.get()
    return {"id": i, "name": name, "full": full}


def device() -> tuple[str, str]:
    return ORIGIN.get()[:2]


def asker():
    """The command that is being worked on in this task, or None (a click at the PC, a timer)."""
    cmd = getattr(sys.modules.get("realtime"), "CURRENT_CMD", None)
    return cmd.get(None) if cmd is not None else None


def reaches(handler: str, low: str) -> bool:
    """May a guest's sentence come to this handler at all?"""
    return handler not in ACTING or handler in STOPS and bool(STOP.match(low))


def guest() -> bool:
    cmd = asker()
    return cmd is not None and not getattr(cmd, "host", False)


# ── 3. what is the commander's own ──
OWN, HERE, VEILED = "own", "here", "something of the commander's own"              # for the commander, at this PC or on a phone with FULL CONTROL over https · for the commander at this PC itself


def own(state) -> bool:
    """May whoever asks hear and change what is the commander's own?"""
    return (state.get("rbac") or {}).get("role", "commander") == "commander" and origin()["full"] and not guest()


def hears(state, level) -> bool:
    """May whoever asks get something with this mark? "" is for everybody who is signed in."""
    return not level or own(state) and (level != HERE or not device()[0])


class Seen:
    """What a piece of work has touched, when no command of the engine stands behind it."""
    private = ""


READ: contextvars.ContextVar = contextvars.ContextVar("bucs_read", default=None)


@contextlib.contextmanager
def reading(level: str = ""):
    """Everything in this block: did it read what is the commander's own? With a level it is marked from the start."""
    box, out = Seen(), READ.get()
    box.private = level
    var = READ.set(box)
    try:
        yield box
    finally:
        READ.reset(var)
        if out is not None and box.private and out.private != HERE:
            out.private = box.private


def mark(state, level=OWN) -> None:
    """The work of this moment has read something of the commander's own: from now on everything it says is only for who may hear that."""
    if level and own(state):
        for x in (asker(), READ.get()):
            if x is not None and getattr(x, "private", "") != HERE:
                x.private = HERE if level == HERE else OWN


def level() -> str:
    """The mark of the work of this moment."""
    marks = {getattr(asker(), "private", ""), getattr(READ.get(), "private", "")}
    return HERE if HERE in marks else OWN if OWN in marks else ""


def tag() -> dict:
    """For a live message: {"private": …} when what is being done is the commander's own."""
    return {"private": lv} if (lv := level()) else {}


KEPT = ("type", "id", "stage", "t_ms", "source", "agent", "event", "status", "confidence", "route", "intent", "path", "marks", "acted", "ts", "private")


def heard(state, m: dict) -> dict | None:
    """What whoever listens on the live line gets of this message: all of it, or only that something happens, or nothing. rights.ORIGIN says who listens."""
    if not hears(state, m.get("private")):
        if "others" in m:                                       # what the sender says to everybody else
            return {**m["others"], "ts": m.get("ts")}
        return {**{k: m[k] for k in KEPT if k in m}, "text": "", "reply": ""} if m.get("type") in ("cmd", "voice") or m.get("type") == "agent" and m.get("event") == "status" else None
    if m.get("type") == "voice" and any(words(str(m.get(k) or ""), state) for k in ("text", "command")):      # said aloud at the PC, before a command exists
        return {**m, "private": OWN} if own(state) else {**m, "text": "", "command": ""}
    return m


# the same in the middle of a longer sentence, which no handler takes as a whole: "tell me the weather and set a tripwire for …"
_WITHIN = re.compile(r"\btrip ?wires? (?:for|on|if|when) .{6,}|\b(?:find|search|look (?:for|up))\b.{2,120}? in my (?:files|documents|folders|papers)\b|\bsearch (?:my|in my|through my) (?:files|documents|folders|papers) for .{2,}", re.I)


def words(text: str, state=None) -> bool:
    """Does the sentence itself say what a route refuses the others: a plan, a prediction, a file that is looked for, the reading of a meter?"""
    if not text:
        return False
    import dumbthings
    import intelligence
    import intents
    import trackrecord
    import tripwires
    if _WITHIN.search(text):
        return True
    th = (state or {}).get("things")
    for t in {text, intents.no_please(text), intents.normalize(text)}:
        s = re.sub(r"^(?:(?:hey |ok )?(?:jarvis|bucs)[, ]+|please |can you |could you )+", "", re.sub(r"\s+", " ", (t or "").replace("\u2019", "'")).strip(" .!?"), flags=re.I)
        if any(rx.match(s) for rx in (tripwires._SET, tripwires._END, intelligence._FIND, intelligence._RIVAL, trackrecord._SAY)) or th is not None and (dumbthings.understand(s, th) or {}).get("do") == "reading":
            return True
    return False


def refused(state, say: str) -> dict:
    """A clear no, in the words of the section. Only a device can ask for more rights; an observer at the PC can't."""
    return {**({} if (state.get("rbac") or {}).get("role", "commander") != "commander" else {"needs": "control"}), "say": say, "intent": "rights"}


def refusal() -> dict:
    return {"say": CONTROL, "intent": "rights", "needs": "control"}


def judge(res: dict | None) -> dict | None:
    """What a guest gets of an understood sentence."""
    if not res or res.get("intent") == "rights":
        return res
    name = str((res.get("action") or {}).get("name") or "")
    acts = bool(res.get("do") or res.get("run"))
    ui = all(m.get("type") == "dash-cmd" or m.get("type") == "ui" and m.get("action") not in ("camfs", "operator-view", "live-track", "theme") for m in res.get("ui") or [])
    return res if ui and (ACTIONS.fullmatch(name) if name else not acts) else refusal()


def order(text: str) -> bool:
    return bool(ORDER.match(re.sub(r"\s+", " ", (text or "").replace("\u2019", "'")).strip(" ,.!")))
