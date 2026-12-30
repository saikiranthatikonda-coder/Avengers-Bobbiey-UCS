"""Who may do what (v10.7). A phone or browser that is only signed in may SEE, ASK and STOP. What acts on the PC needs its right: this PC itself, or a phone that got FULL CONTROL
there, over an encrypted address (main._hands). Three doors hold to it, so that no single route or sentence has to remember it:
  gate()      every writing address of the API (main.auth_gate)
  sentence()  every order that BUCS understands by itself (intents.match): for such a caller the parts that act while they listen are not even asked
  tools       the tools of the agents (talk.call)
"""
from __future__ import annotations

import contextvars
import re
import sys

CONTROL = "This device may see, ask and stop. For orders to the PC it needs FULL CONTROL: ask for it under LINK in the app, or in MOBILE COMMAND."
HTTPS = "This phone has FULL CONTROL, but only over the encrypted address (https://….ts.net). Connect it with CONNECT A PHONE in MOBILE COMMAND."

# ── 1. addresses that a signed-in device without that right may write to: asking, stopping, its own things, and notes ──
FREE = re.compile(r"/api/(?:command(?:/cancel)?|ask|quote|knowledge/ask|lens(?:/sweep)?|connection/(?:stop|explain)|sidekick/stop|hyperdrive/stop|swarm/stop|computeruse/control"      # computeruse/control lets such a caller only stop
                  r"|agentos/(?:chat|approvals/[^/]+)|notes(?:/[^/]+)?|tasks(?:/[^/]+)?|mobile/(?:ask|claim|beat|ringing)|auth/(?:login|logout)|brief/now|(?:news|disaster|openintel)/refresh"
                  r"|livefacts/sources|together/(?:ask|tasks/stop)|tray/[0-9a-f]{16}/drop|scout/run|system/update/check|vision/analyze|presence|travel/brief)")


def may(path: str) -> bool:
    return bool(FREE.fullmatch(path.rstrip("/")))


# ── 2. sentences ──
# these handlers act while they match (they switch, take an open question, start a task): such a caller never reaches them
ACTING = {"i_autopilot", "i_conversation", "i_agentvoice", "i_handsfree", "i_remember", "i_home", "i_device", "i_sidekick", "i_webhands", "i_hyperdrive", "i_computeruse", "i_brain", "i_dev", "i_travel", "i_audio", "i_screens", "i_dashdo", "i_native", "i_vision"}
# … except to stop: that is open to every signed-in device
STOPS = {"i_computeruse", "i_autopilot"}
STOP = re.compile(r"^(?:please |jarvis |bucs |hey |[, ])*(?:(?:stop|cancel|abort|halt|kill) (?:the )?computer[- ]use(?: task)?|(?:stop|end|switch off|turn off|disable) (?:the )?auto ?pilot|auto ?pilot off)[ .!]*$", re.I)
# what the others may do for it: move the view, read, and write a note
ACTIONS = re.compile(r"computeruse\.stop|autopilot\.off|devices\.ask|dashboard\.(?:open|scroll|section|fullscreen|map_\w+|region_\w+|lens)|(?:radar|sentinel|incidents|privacy)\.report|brief\.now|connections\.\w+|mesh\.status|trips\.status|timeline\.summary|osint\.brief"
                     r"|network\.speedtest|zones\.open|note\.add|scout\.run|lens\.sweep")
ORDER = re.compile(r"^(?:please |can you |could you |will you |jarvis |bucs |sidekick |hey )*(?:open|launch|close|quit|exit|lock|unlock|mute|unmute|louder|quieter|turn (?:on|off|up|down|it|the)|switch|set (?:the|my|a|volume)|use (?:my|the|claude|gpt|gemini|ollama)|play|pause|next (?:song|track)|"
                   r"type|click|press|scroll|minimi[sz]e|maximi[sz]e|shut ?down|restart|reboot|sleep|enable|disable|activate|dim|brighten|delete|remove|install|uninstall|apply|ship|undo|approve|allow|forget|remember|project|cast|hyperdrive|autopilot|camera|volume|new tab|take a screen ?shot|start (?:a |the )?(?:task|swarm|call)|call )\b", re.I)


# which device asks: set by main.auth_gate for each request, and inherited by everything that this request starts. ("", "") = this PC itself.
ORIGIN: contextvars.ContextVar = contextvars.ContextVar("bucs_origin", default=("", "", True))


# what an AI may use for a device that may only see and ask: reading tools and a note; never the eyes at this PC, its browser or the buttons of its page
NOTES = {"memory_remember", "remember"}
HERE_ONLY = {"look_at_screen", "look_at_camera", "browser_task"}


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
