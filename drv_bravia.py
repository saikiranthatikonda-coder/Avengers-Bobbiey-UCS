"""SONY BRAVIA TELEVISIONS: Sony's documented REST interface (JSON over http, port 80) with a pre-shared key, and IRCC-IP for the keys of the remote. Nothing leaves the own network.

The owner chooses the key on the television and types it here (field psk). BUCS asks the television which functions, inputs, apps and keys it has and offers only those.
After an order the state is read back where Sony has a question for it.

Sleep: a television that is asked all the time does not go to sleep properly. So status() asks for the power state first and nothing else in standby, and then leaves the television
alone for QUIET seconds. Until then it shows what it saw, and says so. Any order asks afresh.

Limits: in deep standby (Suspend) the REST server is off, so only a wake call helps, and that needs the MAC and Control remotely on the television. The keys of the remote and
the start of an app are not reported back. The key goes over the own network unencrypted: that is how Sony made it.

Sources, own code from the facts there:
  REF    https://pro-bravia.sony.net/remote-display-control/rest-api/reference/
  RULES  https://pro-bravia.sony.net/remote-display-control/rest-api/structure/
  GUIDE  https://pro-bravia.sony.net/remote-display-control/rest-api/guide/
  IRCC   https://pro-bravia.sony.net/remote-display-control/ircc-ip/
  PYB    https://github.com/Drafteed/pybravia (MIT), pybravia/client.py: how real sets differ from the papers"""

from __future__ import annotations

import asyncio
import contextlib
import re
import time
from urllib.parse import quote, urlsplit

import httpx

import devdrive
from devdrive import Trouble, control

PORT = 80
ANSWER, STATUS_TIME = 4.0, 10.5                     # seconds: for one answer, for one whole look (devdrive stops at 12)
STEP, SETTLE, OFF_WAIT, WAKE_WAIT = 0.5, 6.0, 10.0, 25.0
QUIET = 120.0                                       # in standby one question in two minutes: https://github.com/home-assistant/core/blob/dev/homeassistant/components/braviatv/coordinator.py
KEEP = 600.0                                        # functions, keys, apps and model are asked again after ten minutes
IRCC_IDLE = 600.0                                   # PYB send_ircc_req: after about 13 idle minutes some sets swallow the first key

F_HOST = {"key": "host", "label": "IP / hostname", "type": "text", "required": True}
KINDS = {"bravia": {"label": "Sony BRAVIA television", "control": True, "pair": None, "icon": "tv", "fields": [
    F_HOST, {"key": "psk", "label": "Pre-shared key (the one you chose on the TV)", "type": "password", "required": True, "secret": True},
    {"key": "mac", "label": "Network address (MAC), to switch it on. BUCS fills it in", "type": "text"}],
    "note": "On the TV, in the network settings: open IP control, set Authentication to Normal and Pre-Shared Key, choose a key and type the same key here. Also switch on Control remotely."}}

# control key → the names a television may use for it in getRemoteControllerInfo (REF, IRCC)
KEYS = {"up": (("Up",), "Up"), "down": (("Down",), "Down"), "left": (("Left",), "Left"), "right": (("Right",), "Right"), "ok": (("Confirm", "DpadCenter"), "OK"),
        "back": (("Return", "Back"), "Back"), "home": (("Home",), "Home"), "exit": (("Exit",), "Exit"), "menu": (("ActionMenu", "Options"), "Options"),
        "channel_down": (("ChannelDown",), "Channel down"), "channel_up": (("ChannelUp",), "Channel up")}
PLAY = {"previous": (("Prev",), "Previous"), "rewind": (("Rewind",), "Back"), "play": (("Play",), "Play"), "pause": (("Pause",), "Pause"), "stop": (("Stop",), "Stop"),
        "forward": (("Forward",), "Forward"), "next": (("Next",), "Next")}
# only harmless keys. Power, input and HDMI keys are left out on purpose: they would go round the question BUCS asks first
MORE = {"Display": "Info", "Help": "Help", "SyncMenu": "Sync menu", "CC": "Subtitles", "Audio": "Audio track", "Red": "Red", "Green": "Green", "Yellow": "Yellow", "Blue": "Blue",
        **{f"Num{n}": str(n) for n in range(10)}, "Dot": ".", "Netflix": "Netflix"}
UNSURE = {"ok": True, "sure": False, "say": "Sent. This device does not confirm it."}
BAD_KEY = "The TV does not accept the key. Compare the pre-shared key on the TV with the one under EDIT."
ODD = "Something answers at this address, but not the way a Sony TV does. Check the address under EDIT."
WEB = "localapp://webappruntime?url="               # REF setActiveApp

_known: dict[tuple, dict] = {}                      # what a television said about itself: {"at", "apis", "keys", "apps", "info", "wol"}
_asleep: dict[tuple, float] = {}                    # when it was last seen in standby
_ircc: dict[tuple, dict] = {}                       # {"path", "at"}: the address of the remote and its last use
_saving: dict[tuple, str] = {}                      # the owner's own power saving mode, while BUCS keeps the picture off


class _No(Trouble):
    """The television answered with an error number."""
    TEXT = {7: "The TV can't do that right now. Try it on its home screen or on an input.", 12: "This TV can't do that.", 14: "This TV can't do that.", 15: "This TV can't do that.",      # REF, error codes
            40003: "The TV is still busy with the last order. Try again in a moment.", 40005: "The TV is in standby. Switch it on first.", 40800: "The sound goes to a device whose volume this TV can't set. Use that device.",
            40801: "This TV does not go that loud or that quiet.", 41001: "This input is not there any more. Choose another one.", 41011: "The TV is recording, so it does not change now.",
            41012: "The TV is recording, so it does not change now.", 41400: "The TV is still busy with the last order. Try again in a moment.", 41401: "The TV could not open it. Close the app that is open now, then try again."}

    def __init__(self, code: int) -> None:
        self.code = code
        super().__init__(self.TEXT.get(code, "The TV refused that."))


class _BadKey(Trouble):
    def __init__(self) -> None:
        super().__init__(BAD_KEY)


def _obj(x) -> dict:
    return x if isinstance(x, dict) else {}


def _rows(x) -> list[dict]:
    return [i for i in x if isinstance(i, dict)] if isinstance(x, list) else []


def _txt(x, n: int = 60) -> str:
    return "".join(c for c in str(x if x is not None else "") if c.isprintable()).strip()[:n]


def _mac(x) -> str:
    m = str(x or "").strip()
    return m if re.fullmatch(r"(?:[0-9A-Fa-f]{2}[:-]?){5}[0-9A-Fa-f]{2}", m) and m.strip("0:-") else ""


class Tv:
    """One television, one question at a time (error 40003: it wants to be finished with the last one first)."""

    def __init__(self, d: dict, net) -> None:
        self.d, self.net, self.n = d, net, 0

    async def open(self) -> "Tv":
        self.ip = await self.net.ip(self.d)
        self.base = f"http://{f'[{self.ip}]' if ':' in self.ip else self.ip}" + (f":{PORT}" if PORT != 80 else "") + "/sony/"
        self.id = (self.ip, PORT)
        return self

    def _head(self) -> dict:
        psk = str(self.d.get("psk") or "")
        if any(ord(c) < 32 or ord(c) == 127 for c in psk):
            raise Trouble("The pre-shared key contains a sign that can't be sent. Type it again under EDIT.")
        return {"X-Auth-PSK": psk.encode()} if psk else {}                                             # RULES 5

    async def rpc(self, service: str, method: str, params: dict | None = None, whole: bool = False):
        """The first element of "result" (or all of it), or an exception: _No with Sony's number, _BadKey, a network fault."""
        self.n += 1                                                                                    # RULES: id from 1 on, 0 is reserved
        r = await self.net.http("POST", self.base + service, timeout=ANSWER, headers=self._head(), json={"method": method, "id": self.n, "params": [] if params is None else [params], "version": "1.0"})
        if r.status_code in (401, 403):
            raise _BadKey
        try:
            j = r.json()
        except ValueError:
            j = None
        if not isinstance(j, dict) or not ("result" in j or "error" in j):
            raise _No(12) if r.status_code == 404 else Trouble(ODD if r.status_code < 500 else "The TV has a fault of its own at the moment. Try again in a minute.")
        if "result" not in j:                                                                          # RULES 3: a success ignores "error"
            e = j["error"] if isinstance(j["error"], list) else []
            code = next((x for x in e if isinstance(x, int)), 0)
            if code in (401, 403):
                raise _BadKey
            raise _No(40005 if "not power-on" in e else code)                                          # PYB send_rest_req
        if j.get("id") != self.n:
            raise Trouble(ODD)
        res = j["result"] if isinstance(j["result"], list) else []
        return res if whole else res[0] if res else None

    async def maybe(self, service: str, method: str, params: dict | None = None, whole: bool = False):
        """For a question whose refusal only means: this television does not tell."""
        with contextlib.suppress(_No, _BadKey):
            return await self.rpc(service, method, params, whole)
        return None

    async def power(self) -> str:
        s = str(_obj(await self.rpc("system", "getPowerStatus")).get("status") or "")
        if s not in ("active", "standby"):
            raise Trouble(ODD)
        _asleep.pop(self.id, None)
        if s == "standby":
            _asleep[self.id] = time.monotonic()
        return s

    async def facts(self) -> dict:
        """What this television says it can do, asked once in ten minutes. getSystemInformation is private: it also proves the key."""
        k = _known.get(self.id)
        if k and time.monotonic() - k["at"] < KEEP and k["psk"] == hash(self.d.get("psk")):
            return k
        info = {}
        with contextlib.suppress(_No):
            info = _obj(await self.rpc("system", "getSystemInformation"))
        apis = {(str(s.get("service")), str(a.get("name"))) for s in _rows(await self.maybe("guide", "getSupportedApiInfo", {"services": ["system", "audio", "avContent", "appControl"]})) for a in _rows(s.get("apis"))}
        k = {"at": time.monotonic(), "psk": hash(self.d.get("psk")), "apis": apis, "keys": await self._codes(), "apps": await self._apps(),
             "wol": _obj(await self.maybe("system", "getWolMode")).get("enabled"), "info": {"model": _txt(info.get("model"), 40), "mac": _mac(info.get("macAddr"))}}
        _known[self.id] = k
        return k

    async def _codes(self) -> dict[str, str]:
        """REF getRemoteControllerInfo: the list is the second element of "result", the first is out of use."""
        rows = next((x for x in await self.maybe("system", "getRemoteControllerInfo", whole=True) or [] if isinstance(x, list)), [])
        return {str(x.get("name")): str(x["value"]) for x in _rows(rows) if re.fullmatch(r"[A-Za-z0-9+/]{8,64}={0,2}", str(x.get("value") or ""))}

    async def _apps(self) -> list[list[str]]:
        rows = _rows(await self.maybe("appControl", "getApplicationList"))
        return sorted(([str(a["uri"]), _txt(a.get("title")) or _txt(a["uri"])] for a in rows if a.get("uri") and not str(a["uri"]).startswith("extInput:")), key=lambda x: x[1].lower())[:300]

    async def volume(self) -> dict | None:
        """{target, now, min, max, mute} of the television's own loudspeaker, else of the first output it names."""
        rows = [v for v in _rows(await self.maybe("audio", "getVolumeInformation")) if isinstance(v.get("volume"), int)]
        v = next((v for v in rows if v.get("target") == "speaker"), rows[0] if rows else None)
        if not v or v["volume"] < 0:
            return None
        lo, hi = (v.get(k) if isinstance(v.get(k), int) else e for k, e in (("minVolume", 0), ("maxVolume", 100)))
        return {"target": str(v.get("target") or ""), "now": v["volume"], "min": lo, "max": hi if hi > lo else 100, "mute": v.get("mute") if isinstance(v.get("mute"), bool) else None}

    async def inputs(self) -> list[list[str]]:
        out = []
        for i in _rows(await self.maybe("avContent", "getCurrentExternalInputsStatus")):
            if str(i.get("uri") or "").startswith("extInput:"):                                        # RULES 7
                title, label = _txt(i.get("title")), _txt(i.get("label"))
                name = f"{title} ({label})" if title and label and label.lower() != title.lower() else title or label or _txt(i["uri"])
                out.append([str(i["uri"]), name + (", nothing connected" if i.get("connection") is False else "")])
        return out[:40]

    async def playing(self) -> dict:
        return _obj(await self.maybe("avContent", "getPlayingContentInfo"))

    async def saving(self) -> str:
        return str(_obj(await self.maybe("system", "getPowerSavingMode")).get("mode") or "")

    async def press(self, code: str) -> None:
        at = _ircc.setdefault(self.id, {"path": "ircc", "at": -IRCC_IDLE})
        if time.monotonic() - at["at"] >= IRCC_IDLE:                                                   # an empty order wakes the interface and shows whether it is called ircc or IRCC (PYB)
            if (await self._soap(at["path"], "")).status_code == 404:
                at["path"] = at["path"].swapcase()
        r = await self._soap(at["path"], code)
        if r.status_code in (401, 403):
            raise _BadKey
        if r.status_code != 200:
            raise Trouble("The TV did not take the key press. Check that Control remotely is on in its network settings.")
        at["at"] = time.monotonic()

    async def _soap(self, path: str, code: str) -> httpx.Response:
        body = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
                f'<u:X_SendIRCC xmlns:u="urn:schemas-sony-com:service:IRCC:1"><IRCCCode>{code}</IRCCCode></u:X_SendIRCC></s:Body></s:Envelope>')      # PYB send_ircc_req
        return await self.net.http("POST", self.base + path, timeout=ANSWER, content=body.encode(), headers={
            **self._head(), "Content-Type": "text/xml; charset=UTF-8", "SOAPACTION": '"urn:schemas-sony-com:service:IRCC:1#X_SendIRCC"'})             # IRCC


def _can(k: dict, service: str, method: str) -> bool:
    """The television's own list of functions decides. On a set without such a list it is enough that it answered the question that belongs to it: callers check that."""
    return (service, method) in k["apis"] or not k["apis"]


def _code(k: dict, names: tuple) -> str | None:
    return next((k["keys"][n] for n in names if n in k["keys"]), None)


def _on_button() -> dict:
    return control("power_on", "button", "Switch on", group="power")


async def status(d: dict, net) -> dict:
    tv = await Tv(d, net).open()
    seen = _asleep.get(tv.id)
    if seen is not None and time.monotonic() - seen < QUIET:
        return {"online": True, "detail": f"In standby when BUCS last looked. It asks only every {round(QUIET)} seconds so that the TV can sleep.", "controls": [_on_button()], "state": {"power": False}}
    try:
        async with devdrive.limit(STATUS_TIME):
            if await tv.power() == "standby":
                return {"online": True, "detail": "In standby.", "controls": [_on_button()], "state": {"power": False}}
            return await _look(d, tv)
    except _BadKey as e:
        return {"online": True, "detail": str(e), "auth": False, "controls": []}
    except (OSError, asyncio.TimeoutError, httpx.HTTPError):
        return {"online": False, "detail": "No answer. The TV is off or asleep, or IP control is off in its network settings.", "controls": [_on_button()] if _mac(d.get("mac")) else []}


async def _look(d: dict, tv: Tv) -> dict:
    k = await tv.facts()
    v, inputs, now, saving = await tv.volume(), await tv.inputs(), await tv.playing(), await tv.saving()
    mac, name, uri = _mac(d.get("mac")) or k["info"]["mac"], k["info"]["model"] or "Sony TV", str(now.get("uri") or "")
    here = next((n for u, n in inputs if u == uri), "")
    c: list[dict] = []
    if _can(k, "system", "setPowerStatus"):
        c.append(control("power_off", "button", "Switch off", group="power", ask="the TV switches off" + ("" if mac and k["wol"] is not False else ", and BUCS may not be able to switch it on again")))
    if v and _can(k, "audio", "setAudioVolume"):
        c += [control("volume", "slider", "Volume", v["now"], min=v["min"], max=v["max"], group="sound"), control("volume_down", "button", "Quieter", group="sound"), control("volume_up", "button", "Louder", group="sound")]
    if v and v["mute"] is not None and _can(k, "audio", "setAudioMute"):
        c.append(control("mute", "toggle", "Mute", v["mute"], group="sound"))
    if saving == "pictureOff" and _can(k, "system", "setPowerSavingMode"):
        c.append(control("screen_on", "button", "Picture on", group="picture"))
    elif saving and _can(k, "system", "setPowerSavingMode"):
        c.append(control("screen_off", "button", "Picture off, sound on", group="picture", ask="the picture goes dark"))
    if inputs and _can(k, "avContent", "setPlayContent"):
        c.append(control("input", "choice", "Input", uri if here else None, options=inputs, group="input", ask="the picture changes and may stay dark"))
    if k["apps"] and _can(k, "appControl", "setActiveApp"):
        c.append(control("app", "choice", "App", options=k["apps"], group="input"))
    if ("appControl", "getWebAppStatus") in k["apis"]:                                                 # REF: only sets with this function have the web page starter
        c.append(control("open_url", "text", "Open a web page", go="OPEN", group="input"))
    c += [control(x, "button", label, group="play") for x, (names, label) in PLAY.items() if _code(k, names)]
    c += [control(x, "button", label, group="keys") for x, (names, label) in KEYS.items() if _code(k, names)]
    if more := [[n, label] for n, label in MORE.items() if n in k["keys"]]:
        c.append(control("more_keys", "choice", "More keys", options=more, group="keys"))
    title = here or _txt(now.get("title"))
    says = [f"{name} is on"] + ([title] if title else []) + (["picture off"] if saving == "pictureOff" else []) + (["sound off"] if v and v["mute"] else [f"volume {v['now']}"] if v else [])
    return {"online": True, "detail": ", ".join(says) + ".", "controls": c, "learned": {a: b for a, b in k["info"].items() if b},
            "state": {"power": True, "screen": saving != "pictureOff", "volume": v["now"] if v else None, "muted": v["mute"] if v else None, "input": uri if here else None}}


# ── orders ────────────────────────────────────────────────────────
async def _until(read, good, wait: float = 0):
    """Read until it is as ordered, or the time is over. Returns what was read last."""
    end = asyncio.get_running_loop().time() + (wait or SETTLE)
    while True:
        got = await read()
        if good(got) or asyncio.get_running_loop().time() >= end:
            return got
        await asyncio.sleep(STEP)


async def order(d: dict, key: str, value, net) -> dict:
    tv = await Tv(d, net).open()
    if key == "power_on":
        return await _on(d, tv)
    if key == "power_off":
        return await _off(tv)
    if await tv.power() == "standby":
        raise Trouble("The TV is in standby. Switch it on first.")
    if key in ("volume", "volume_up", "volume_down", "mute"):
        return await _sound(tv, key, value)
    if key in ("screen_off", "screen_on"):
        return await _screen(tv, key == "screen_on")
    if key == "input":
        to = next((i for i in await tv.inputs() if i[0] == str(value)), None)
        if not to:
            raise Trouble("This TV has no such input. Choose one from its list.")
        await tv.rpc("avContent", "setPlayContent", {"uri": to[0]})
        got = await _until(tv.playing, lambda p: p.get("uri") == to[0])
        return {"ok": True, "say": f"The TV shows {to[1]}."} if got.get("uri") == to[0] else UNSURE if not got.get("uri") else {"ok": False, "error": f"The TV took the order but does not show {to[1]} yet. Look at the TV."}
    k = await tv.facts()
    if key == "app":
        to = next((a for a in k["apps"] if a[0] == str(value)), None)
        if not to:
            raise Trouble("This app is not on the TV. Choose one from its list.")
        return await _start(tv, to[0], to[1])
    if key == "open_url":
        url = _web(value)
        if ("appControl", "getWebAppStatus") not in k["apis"]:
            raise Trouble("This TV can't open web pages by an order.")
        r = await _start(tv, WEB + quote(url, safe=""), "the page")
        if not r["ok"]:
            return r
        async def page() -> dict:
            return _obj(await tv.maybe("appControl", "getWebAppStatus"))
        shows = lambda p: p.get("active") is True and str(p.get("url") or "").rstrip("/") == url.rstrip("/")      # noqa: E731
        got = await _until(page, shows)
        return {"ok": True, "say": "The TV shows the page."} if shows(got) else UNSURE if got.get("active") is True else {"ok": False, "error": "The TV took the order but does not show the page yet. Look at the TV."}
    names = (KEYS.get(key) or PLAY.get(key) or ((str(value),) if key == "more_keys" and str(value) in MORE else (), ""))[0]
    code = _code(k, names)
    if not code:
        raise Trouble("This TV has no such button.")
    await tv.press(code)
    return UNSURE


async def _start(tv: Tv, uri: str, name: str) -> dict:
    try:
        await tv.rpc("appControl", "setActiveApp", {"uri": uri})
    except _No as e:
        if e.code != 41402:                                                                            # REF: taken, but it can't tell whether the start will be completed
            raise
        return UNSURE
    return {"ok": True, "say": f"The TV says that it opened {name}."}


def _web(value) -> str:
    url = str(value or "").strip()
    try:
        u = urlsplit(url)
        good = u.scheme in ("http", "https") and u.hostname and not u.username and not u.password and len(url) <= 2000 and url.isprintable() and " " not in url and (u.port or 1)
    except ValueError:
        good = False
    if not good:
        raise Trouble("Write a full web address, like https://example.org")
    return url


async def _sound(tv: Tv, key: str, value) -> dict:
    v = await tv.volume()
    if not v or (key == "mute" and v["mute"] is None):
        raise Trouble("The sound goes to a device whose volume this TV can't set. Use that device.")
    if key == "mute":
        want = (not v["mute"]) if value in (None, "", "toggle") else value if isinstance(value, bool) else str(value).strip().lower() in ("1", "true", "on", "yes")
        await tv.rpc("audio", "setAudioMute", {"status": want})
        got = await _until(tv.volume, lambda x: bool(x) and x["mute"] is want)
        return UNSURE if not got else {"ok": True} if got["mute"] is want else {"ok": False, "error": "The TV did not change it. Its sound may go to another device."}
    if key == "volume":
        try:
            n = round(float(value))
        except (TypeError, ValueError, OverflowError):
            n = v["min"] - 1
        if not v["min"] <= n <= v["max"]:
            raise Trouble(f"Choose a volume from {v['min']} to {v['max']}.")
        say, good = str(n), lambda x: bool(x) and x["now"] == n                                        # REF setAudioVolume: a string, "N", "+N" or "-N"
    else:
        up = key == "volume_up"
        if v["now"] == (v["max"] if up else v["min"]):
            return {"ok": True, "say": f"The volume is already at {v['now']}."}
        say, good = "+1" if up else "-1", lambda x: bool(x) and x["now"] != v["now"]
    await tv.rpc("audio", "setAudioVolume", {"target": v["target"], "volume": say})
    got = await _until(tv.volume, good)
    return UNSURE if not got else {"ok": True, "say": f"Volume {got['now']}."} if good(got) else {"ok": False, "error": f"The TV stayed at volume {got['now']}."}


async def _screen(tv: Tv, on: bool) -> dict:
    """REF setPowerSavingMode: pictureOff is one of the saving modes, so the owner's own mode is kept for later."""
    was = await tv.saving()
    if not was:
        raise Trouble("This TV can't switch only its picture off.")
    if (was != "pictureOff") == on:
        return {"ok": True}
    mode = _saving.pop(tv.id, "off") if on else "pictureOff"
    await tv.rpc("system", "setPowerSavingMode", {"mode": mode})
    if not on:
        _saving[tv.id] = was
    got = await _until(tv.saving, lambda m: m == mode)
    return {"ok": True} if got == mode else {"ok": False, "error": "The TV did not change its picture."}


async def _off(tv: Tv) -> dict:
    if await tv.power() == "standby":
        return {"ok": True, "say": "The TV is already off."}
    await tv.rpc("system", "setPowerStatus", {"status": False})
    try:
        got = await _until(tv.power, lambda s: s == "standby", OFF_WAIT)
    except (OSError, asyncio.TimeoutError, httpx.HTTPError):       # REF getPowerStatus: some sets do not answer any more once they are off
        got = "standby"
    return {"ok": True, "say": "The TV is off."} if got == "standby" else {"ok": False, "error": "The TV is still on. Try again, or use its own remote."}


async def _on(d: dict, tv: Tv) -> dict:
    """In light standby a REST order is enough. In deep standby only a wake call reaches it, and then the screen needs the REST order too (GUIDE, Recovery from Suspend State)."""
    end, mac, woke = asyncio.get_running_loop().time() + WAKE_WAIT, _mac(d.get("mac")) or _known.get(tv.id, {}).get("info", {}).get("mac", ""), False
    _asleep.pop(tv.id, None)
    while True:
        try:
            if await tv.power() == "active":
                return {"ok": True, "say": "The TV is on." if woke else "The TV is already on."}
            await tv.rpc("system", "setPowerStatus", {"status": True})
            woke = True
            if await _until(tv.power, lambda s: s == "active") == "active":
                return {"ok": True, "say": "The TV is on."}
        except _No:
            raise Trouble("The TV did not switch on. Switch on Control remotely in its network settings, then try again.") from None      # REF setPowerStatus: an error when Remote start is off
        except (OSError, asyncio.TimeoutError, httpx.HTTPError):
            if not mac:
                raise Trouble("The TV is asleep and BUCS does not know its network address (MAC) yet. Switch it on by hand once and press REFRESH.") from None
            for _ in range(3):                                     # GUIDE: send it several times
                await tv.net.wake(mac)
                await asyncio.sleep(0.1)
            woke = True
        if asyncio.get_running_loop().time() >= end:
            return {"ok": False, "error": "BUCS sent the wake call, but the TV did not come on. Switch on Control remotely in its network settings. A network cable works best."}
        await asyncio.sleep(STEP)


async def find(ip: str, net) -> dict | None:
    """REF getInterfaceInformation needs no key and changes nothing."""
    try:
        i = _obj(await (await Tv({"host": ip}, net).open()).rpc("system", "getInterfaceInformation"))
    except (Trouble, OSError, asyncio.TimeoutError, httpx.HTTPError):
        return None
    if "interfaceVersion" not in i or str(i.get("productCategory") or "tv").lower() != "tv":           # sets for Europe may send empty names
        return None
    model = _txt(i.get("modelName"), 40)
    return {"kind": "bravia", "host": ip, "name": f"Sony {model}" if model else "Sony TV", "model": model, "sure": 3}
