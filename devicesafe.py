"""WHAT AN ORDER TO A DEVICE REALLY DOES (v11): one place decides whether BUCS asks first, and one place says why a device did not obey.

The word of an order says nothing: "off" UNLOCKS an ESPHome lock and "on" OPENS an ESPHome cover. So every way to a device (the page, the phone, an agent)
asks `asks()` about the effect, never about the word.

A plug or a remote cannot know what hangs on it. The owner says it once ("what is behind it"), and BUCS keeps to what is safe for that thing:
  free     lamp, fan, television …              switched at once
  ask      geyser, pump, fridge, a door …       BUCS asks each time
  off      heater, iron, cooker                 may be switched off from afar, on only by hand at the device
  read     gas, medical devices                 BUCS shows what it reads and switches nothing"""

from __future__ import annotations

import re

import homelink

LOADS: dict[str, tuple[str, str]] = {
    "": ("not said yet", "free"),
    "light": ("a lamp", "free"), "fan": ("a fan", "free"), "tv": ("a television or screen", "free"), "audio": ("a speaker or amplifier", "free"),
    "charger": ("a charger", "free"), "computer": ("a computer or router", "ask"), "washer": ("a washing machine or dishwasher", "ask"), "ac": ("an air conditioner", "free"),
    "purifier": ("an air or water purifier", "free"), "fridge": ("a fridge or freezer", "ask"), "pump": ("a water pump", "ask"), "geyser": ("a geyser", "ask"),
    "door": ("a door, gate or lock", "ask"), "alarm": ("an alarm or siren", "ask"), "heater": ("a room heater", "off"), "iron": ("an iron or hair dryer", "off"), "cooker": ("a cooker, oven or kettle", "off"),
    "gas": ("something with gas", "read"), "medical": ("a medical device", "read"), "other": ("something else", "ask"),
}
WHY_ASK = {"fridge": "food in it could spoil", "computer": "whatever runs on it stops", "washer": "a running wash could be cut off", "pump": "a pump that runs too long can flood or run dry",
           "geyser": "it heats water and must not be forgotten", "door": "it can let somebody in", "alarm": "it can sound or silence an alarm", "other": "BUCS does not know what it does"}
OPENS = {"on", "toggle", "open"}


def load_of(d: dict) -> str:
    k = str(d.get("load") or "")
    return k if k in LOADS else ""


READS = ("read", "state", "status")
# what came through Home Assistant has no field "what is behind it": there its name says it, and "water heater" is a geyser, not a room heater
NAMED = [(k, re.compile(rf"(?<![a-z])(?:{p})s?(?![a-z])", re.I)) for k, p in (
    ("gas", "gas|lpg"), ("medical", "medical|cpap|bipap|oxygen (?:concentrator|machine)|nebuli[sz]er|insulin|infusion|dialysis|life support"),
    ("geyser", "geyser|water heater|boiler|immersion heater"), ("heater", "heater|radiant|heat lamp|heating pad|room warmer|electric blanket"), ("iron", "iron(?! (?:man|gate|door))|hair ?dryer|hair straightener|curler"),
    ("cooker", "cooker(?! hood)|oven|kettle|stove|cook ?top|hob|toaster|air ?fryer|microwave|hot ?plate|induction|grill"))]
NO_LOAD = re.compile(r"\b(?:light|(?<!heat )(?<!heater )lamp|led|bulb|hood)s?\b", re.I)


def load_by_name(name: str) -> str:
    name = re.sub(r"[_.\-]+|(?<=[a-z])(?=[A-Z])", " ", name or "")          # "RoomHeater" and "heater2" are heaters too
    return "" if NO_LOAD.search(name) else next((k for k, rx in NAMED if rx.search(name)), "")


def blocked(d: dict, action: str, p: dict | None = None) -> str | None:
    """Why BUCS does not do this at all, in words for the owner, or None."""
    if d.get("kind") == "homeassistant" and p and (no := homelink.refused(str(p.get("entity_id") or ""), str(p.get("service") or action), homelink.attrs_of(d, str(p.get("entity_id") or "")), p.get("data"))):
        return no
    name, rule = LOADS[load_of(d)]
    if action in READS and d.get("kind") != "homeassistant":              # Home Assistant does what "service" says, whatever the action is called
        return None
    if rule == "read":
        return f"You said this is {name}. BUCS only shows what it reads from it and never switches it. You can change that under EDIT, What is behind it."
    if rule == "off" and action != "off":
        return f"You said this is {name}. It can be switched off from here, but on only by hand, with somebody beside it. You can change that under EDIT, What is behind it."
    return None


def asks(d: dict, action: str, p: dict | None = None) -> str | None:
    """Why the owner is asked first, or None. By the effect, not by the word."""
    p, kind = p or {}, d.get("kind")
    if action in READS and d.get("kind") != "homeassistant":              # Home Assistant does what "service" says, whatever the action is called
        return None
    if kind == "homeassistant":
        return homelink.risky(str(p.get("entity_id") or ""), str(p.get("service") or action), homelink.attrs_of(d, str(p.get("entity_id") or "")))
    if kind == "esphome":
        ent = str(p.get("entity") or next((e.strip() for e in str(d.get("entities") or "").split(",") if e.strip()), ""))
        dom = ent.split("/", 1)[0]
        if dom == "lock" and action != "on":
            return "it unlocks something"
        if dom == "cover" and action in OPENS:
            return "it opens something"
        if dom == "button":
            return "BUCS does not know what this button does"
    if kind == "mqtt":
        return "whatever listens there will act on it"
    k = load_of(d)
    if LOADS[k][1] == "ask" and not (k == "geyser" and action == "off"):
        return WHY_ASK.get(k, "it can matter")
    return None


def effect(d: dict, action: str, p: dict | None = None) -> str:
    """The order in plain words, for the question and for the log: "unlock Front door", not "send off to 3fa2"."""
    p, n = p or {}, str(d.get("name") or "the device")
    ent = str(p.get("entity") or p.get("entity_id") or "")
    if d.get("kind") == "esphome":
        dom = (ent or str(d.get("entities") or "")).split("/", 1)[0].strip()
        w = {"lock": {"on": "lock", "off": "unlock", "toggle": "open"}, "cover": {"on": "open", "off": "close", "toggle": "move"}, "button": {}}.get(dom, {}).get(action)
        if w:
            return f"{w} {n}" + (f" ({ent})" if ent else "")
    if d.get("kind") == "homeassistant":
        return f"{str(p.get('service') or action).replace('_', ' ')} {ent or n}"
    w = {"on": "switch on", "off": "switch off", "toggle": "switch", "publish": "send a message through"}.get(action, action.replace("_", " "))
    ch = p.get("channel")
    return f"{w} {n}" + (f" (channel {ch})" if ch not in (None, "") else "")


def reason(status: int, what: str = "the device") -> str:
    """An HTTP answer that is not a yes, as a sentence that helps."""
    if status in (301, 302, 303, 307, 308):
        return f"{what} sent BUCS to another page instead of doing it. This address has no such switch."
    return {400: f"{what} did not understand the order (400).",
            401: f"{what} wants a password. Add it under EDIT.",
            403: f"{what} did not allow it (403). Check the password or token under EDIT.",
            404: f"{what} has nothing at this address (404). It may not be able to do this.",
            405: f"{what} does not take orders this way (405)."}.get(status, f"{what} reported a fault of its own ({status})." if status >= 500 else f"{what} answered {status}, which is not a yes.")
