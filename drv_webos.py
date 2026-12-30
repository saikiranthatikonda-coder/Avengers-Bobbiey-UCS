"""LG TELEVISIONS (webOS), over SSAP: small JSON messages in a websocket, port 3001 (secure) or 3000 on old sets. Nothing leaves the own network.

Pairing: pair_start looks whether an LG television answers, pair_finish puts the question on its screen and waits until somebody chooses Accept there. The key it gives is kept
(client_key), and so is the fingerprint of its certificate (tls_pin). A television that shows another certificate later never gets the key.
status() signs in, asks everything in one go and closes again. It never puts the question on the screen: a key the television refused is not tried a second time.
What the television did not name or answer is not offered. After an order the state is read back.

Limits: switching on works only by a wake call (needs the MAC and a setting on the television; mostly over cable). The remote keys are never confirmed by the television.
Sets with only port 3000 talk without encryption. Changing the sound output is not offered: the television does not tell which outputs it has.
BUCS introduces itself with its own unsigned list of rights, as LG's Connect SDK does, not with LG's signed test identity that many programs copy.

Written from protocol facts in two Apache-2.0 projects, no code taken over:
  SDK  https://github.com/ConnectSDK/Connect-SDK-Android-Core  (LG's own: WebOSTVServiceSocketClient, WebOSTVService, WebOSTVDeviceService, WebOSTVMouseSocketConnection)
  AIO  https://github.com/home-assistant-libs/aiowebostv       (webos_client.py, endpoints.py, handshake.py, buttons.py, tests/conftest.py)"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import re
from urllib.parse import urlsplit

import websockets

import devdrive
from devdrive import Trouble, control

WSS_PORT, WS_PORT = 3001, 3000                      # AIO webos_client.py: WSS_PORT, WS_PORT; the secure one first
CONNECT, ANSWER, STATUS_TIME = 2.0, 4.0, 10.5       # seconds: to connect, for an answer, for one whole look (devdrive stops at 12)
PAIR_WAIT = 90.0                                    # AIO: the television itself takes the question away after 120 s
STEP, SETTLE, OFF_WAIT, WAKE_WAIT, KEY_REST = 0.5, 6.0, 12.0, 25.0, 0.15
MAX_MSG = 8 * 1024 * 1024                           # AIO: MAIN_WS_MAX_MSG_SIZE

F_HOST = {"key": "host", "label": "IP / hostname", "type": "text", "required": True}
F_MAC = {"key": "mac", "label": "Network address (MAC), to switch it on. BUCS fills it in when it is paired", "type": "text"}
KINDS = {"webostv": {"label": "LG television (webOS)", "control": True, "pair": "allow", "icon": "tv", "fields": [F_HOST, F_MAC],
                     "note": "On the TV: switch on LG Connect Apps in the network settings. Then press PAIR and choose Accept on the TV. To switch it on from here, also allow Wake on LAN or Mobile TV On."}}

# the rights BUCS asks for, no more than it uses. Names: SDK WebOSTVDeviceService.java; READ_POWER_STATE: AIO handshake.py
RIGHTS = ["LAUNCH", "CONTROL_AUDIO", "CONTROL_DISPLAY", "CONTROL_INPUT_JOYSTICK", "CONTROL_INPUT_MEDIA_PLAYBACK", "CONTROL_INPUT_TV", "CONTROL_MOUSE_AND_KEYBOARD", "CONTROL_POWER",
          "CONTROL_TV_SCREEN", "READ_APP_STATUS", "READ_CURRENT_CHANNEL", "READ_INPUT_DEVICE_LIST", "READ_INSTALLED_APPS", "READ_NETWORK_STATE", "READ_POWER_STATE", "READ_RUNNING_APPS",
          "WRITE_NOTIFICATION_TOAST"]
LIVE_TV = "com.webos.app.livetv"                    # AIO webos_client.py set_current_app_state
# control key → the name of the button. AIO buttons.py; the first seven also in SDK WebOSTVMouseSocketConnection.java and sendSpecialKey("ENTER")
KEYS = {"up": ("UP", "Up"), "down": ("DOWN", "Down"), "left": ("LEFT", "Left"), "right": ("RIGHT", "Right"), "ok": ("ENTER", "OK"), "back": ("BACK", "Back"),
        "home": ("HOME", "Home"), "exit": ("EXIT", "Exit"), "menu": ("QMENU", "Quick settings"), "info": ("INFO", "Info")}
MORE = [("GUIDE", "Guide"), ("LIST", "Channel list"), ("CC", "Subtitles"), ("RED", "Red"), ("GREEN", "Green"), ("YELLOW", "Yellow"), ("BLUE", "Blue")] + [(str(n), str(n)) for n in range(10)]
PLAY = {"play": ("media.controls/play", "Play", "playing"), "pause": ("media.controls/pause", "Pause", "paused"), "stop": ("media.controls/stop", "Stop", ""),        # AIO endpoints.py
        "rewind": ("media.controls/rewind", "Back", ""), "forward": ("media.controls/fastForward", "Forward", "")}
UNSURE = {"ok": True, "sure": False, "say": "Sent. This device does not confirm it."}
NOT_PAIRED = "Not paired with BUCS. Press PAIR, then choose Accept on the TV."

_QUIET = logging.getLogger("bucs.webos")            # websockets writes every message, so also the key, into its log at level DEBUG: not here
_QUIET.propagate, _QUIET.disabled = False, True
_refused: set[str] = set()                          # keys the television no longer knows (as a hash): asking again would put its question on the screen every time


class _Gone(OSError):
    """Nobody answers at this address."""


class _Cut(ConnectionError):
    """The television ended the connection."""


class _No(Trouble):
    """The television said no."""
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__({"404": "This TV can't do that.", "401": "The TV does not let BUCS do that. Press PAIR and accept it on the TV once more."}.get(
            code, "The TV refused that. It may not be possible in this app or at this moment."))


class _Unpaired(Trouble):
    pass


class _Booting(Trouble):
    def __init__(self) -> None:
        super().__init__("The TV is not ready for orders yet. Try again in a moment. If it stays like this, press PAIR again.")


class _Changed(Trouble):
    pass


ODD = "Something answers at this address, but not the way an LG TV does. Check the address under EDIT."


def _obj(x) -> dict:
    return x if isinstance(x, dict) else {}


def _rows(x) -> list[dict]:
    return [i for i in x if isinstance(i, dict)] if isinstance(x, list) else []


def _txt(x, n: int = 60) -> str:
    return "".join(c for c in str(x if x is not None else "") if c.isprintable()).strip()[:n]


def _macs(d: dict) -> list[str]:
    return [m.strip() for m in str(d.get("mac") or "").split(",") if re.fullmatch(r"(?:[0-9A-Fa-f]{2}[:-]?){5}[0-9A-Fa-f]{2}", m.strip())]


def _mark(d: dict) -> str:
    return hashlib.sha256(f"{d.get('host')}|{d.get('client_key')}".encode()).hexdigest()


def _want(value, now: bool) -> bool:
    return (not now) if value in (None, "", "toggle") else value if isinstance(value, bool) else str(value).strip().lower() in ("1", "true", "on", "yes")


def _socket(ip: str, port: int, tls=None, path: str = "/", size: int = MAX_MSG):
    kw = {"proxy": None} if int(websockets.__version__.split(".")[0]) >= 15 else {}      # from 15 on it would use a proxy of this PC: https://websockets.readthedocs.io/en/stable/topics/proxies.html
    name = f"[{ip.split('%')[0]}]" if ":" in ip else ip
    return websockets.connect(f"{'wss' if tls else 'ws'}://{name}:{port}{path}", host=ip, port=port, ssl=tls, open_timeout=CONNECT, close_timeout=1, ping_interval=None, compression=None,
                              max_size=size, logger=_QUIET, **kw)


class Link:
    """One conversation: connect, hello, model, then sign_in. In this order: newer televisions want the model question before the sign-in (AIO _get_pre_reg_system_info)."""

    def __init__(self, d: dict, net, pairing: bool = False) -> None:
        self.d, self.net, self.pairing = d, net, pairing
        self.ws, self.pin, self.model, self.version, self.n = None, "", "", 0, 0

    async def __aenter__(self) -> "Link":
        self.ip = await self.net.ip(self.d)
        await self._dial()
        try:
            await self._hello()
        except BaseException:
            await self.ws.close()
            raise
        return self

    async def __aexit__(self, *_x) -> None:
        with contextlib.suppress(OSError, websockets.WebSocketException):
            await self.ws.close()

    async def _dial(self) -> None:
        known = str(self.d.get("tls_pin") or "") if not self.pairing else ""
        for port, tls in ((WSS_PORT, True), (WS_PORT, False)):
            if known and not tls:                   # paired over the secure way: never hand the key to the open one
                break
            try:
                self.ws = await _socket(self.ip, port, self.net.tls_own_cert() if tls else None)
            except (OSError, EOFError, asyncio.TimeoutError, websockets.WebSocketException):
                continue
            if tls:
                self.pin = hashlib.sha256(self.ws.transport.get_extra_info("ssl_object").getpeercert(binary_form=True)).hexdigest()
                if known and not hmac.compare_digest(known, self.pin):
                    await self.ws.close()
                    raise _Changed("This is not the TV that was paired: it shows another certificate. If you reset or replaced the TV, press PAIR again.")
            return
        raise _Gone("no answer")

    async def _next(self, end: float) -> dict:
        left = end - asyncio.get_running_loop().time()
        if left <= 0:
            raise asyncio.TimeoutError
        try:
            raw = await asyncio.wait_for(self.ws.recv(), left)
        except websockets.ConnectionClosed:
            raise _Cut("closed") from None
        try:
            return _obj(json.loads(raw)) if isinstance(raw, str) else {}
        except ValueError:
            return {}

    async def _send(self, msg: dict) -> None:
        try:
            await self.ws.send(json.dumps(msg))
        except websockets.ConnectionClosed:
            raise _Cut("closed") from None

    async def _hello(self) -> None:
        end = asyncio.get_running_loop().time() + ANSWER
        await self._send({"id": "hello", "type": "hello", "payload": {"deviceModel": "BUCS", "appId": "bucs", "appName": "BUCS"}})      # the fields of SDK helloTV()
        m = await self._next(end)
        if m.get("type") == "error":
            raise _Booting
        if m.get("type") != "hello":
            raise Trouble(ODD)
        v = re.match(r"\d+", str(_obj(m.get("payload")).get("deviceOSReleaseVersion") or ""))         # AIO screen_state_assumed
        self.version = int(v.group()) if v else 0
        await self._send({"id": "get_sys_info", "type": "request", "uri": "ssap://system/getSystemInfo", "payload": {}})
        with contextlib.suppress(asyncio.TimeoutError):
            while (m := await self._next(end)).get("id") != "get_sys_info":
                pass
            self.model = _txt(_obj(m.get("payload")).get("modelName"), 40)

    async def sign_in(self, key: str = "") -> str:
        """The key, or an exception. Only a pairing link waits for a person."""
        ask = {"forcePairing": False, "pairingType": "PROMPT", "manifest": {"manifestVersion": 1, "permissions": RIGHTS}, **({"client-key": key} if key else {})}         # AIO handshake.py, SDK sendRegister()
        end = asyncio.get_running_loop().time() + ANSWER
        await self._send({"type": "register", "id": "register_0", "payload": ask})
        asked = False
        while True:
            try:
                m = await self._next(end)
            except asyncio.TimeoutError:
                if not asked:
                    raise
                raise Trouble("Nobody accepted on the TV in time. Press PAIR again and choose Accept on the TV.") from None
            if str(m.get("id")) != "register_0":
                continue
            p = _obj(m.get("payload"))
            if m.get("type") == "registered":
                got = str(p.get("client-key") or key)
                if not got:
                    raise Trouble("The TV gave no key. Press PAIR again.")
                return got
            if m.get("type") == "error":
                if self.pairing or not key:
                    raise Trouble("The TV said no. Press PAIR again and choose Accept on the TV.")
                raise _Booting          # AIO: 400 while it starts, although the key is good
            if p.get("pairingType") and not self.pairing:
                raise _Unpaired(NOT_PAIRED)
            if p.get("pairingType"):
                asked, end = True, asyncio.get_running_loop().time() + PAIR_WAIT

    async def many(self, wait: float = 0, **asks) -> dict:
        """{name: (uri, payload)} → {name: answer | _No | None (no answer in time)}. One connection, all questions at once, answers in any order."""
        ids, out = {}, dict.fromkeys(asks)
        for name, (uri, payload) in asks.items():
            self.n += 1
            ids[str(self.n)] = name
            await self._send({"id": self.n, "type": "request", "uri": "ssap://" + uri, "payload": payload})
        end = asyncio.get_running_loop().time() + (wait or ANSWER)
        while ids:
            try:
                m = await self._next(end)
            except asyncio.TimeoutError:
                break
            name = ids.pop(str(m.get("id")), None)
            if name is None:
                continue
            p = _obj(m.get("payload"))
            good = m.get("type") == "response" and (p.get("returnValue") or p.get("subscribed"))      # AIO _parse_response
            out[name] = p if good else _No(str(m.get("error") or "")[:3])
        return out

    async def ask(self, uri: str, payload: dict | None = None, wait: float = 0) -> dict:
        r = (await self.many(wait, a=(uri, payload or {})))["a"]
        if r is None:
            raise asyncio.TimeoutError
        if isinstance(r, _No):
            raise r
        return r

    async def read(self, uri: str) -> dict:
        """A question whose refusal is only an empty answer."""
        r = (await self.many(a=(uri, {})))["a"]
        return r if isinstance(r, dict) else {}

    async def power(self) -> str | None:
        return _power(await self.read("com.webos.service.tvpower/power/getPowerState"))

    async def app(self) -> str:
        return str((await self.read("com.webos.applicationManager/getForegroundAppInfo")).get("appId") or "")

    async def volume(self) -> dict:
        return _volume(await self.read("audio/getVolume"), await self.read("audio/getStatus"))

    async def button(self, name: str) -> None:
        """The remote has its own socket; the television says where. Only its port and path count: BUCS stays at the checked address."""
        try:
            u = urlsplit(str((await self.ask("com.webos.service.networkinput/getPointerInputSocket")).get("socketPath") or ""))
            port = u.port
        except ValueError:
            u, port = urlsplit(""), None
        if u.scheme not in ("ws", "wss"):
            raise Trouble("The TV did not open its remote for BUCS. Try again.")
        tls = self.net.tls_own_cert() if u.scheme == "wss" else None
        async with _socket(self.ip, port or (443 if tls else 80), tls, (u.path or "/") + (f"?{u.query}" if u.query else ""), 8192) as ws:
            await ws.send(f"type:button\nname:{name}\n\n")                                             # SDK WebOSTVMouseSocketConnection.button()
            await asyncio.sleep(KEY_REST)


def _power(p) -> str | None:
    """on, dark (picture off, sound on), off, or None: this television does not tell. AIO _is_tv_on and POWER_OFF_PROCESSING."""
    if not isinstance(p, dict) or not p:
        return None
    s, doing = p.get("state"), str(p.get("processing") or "").lower()
    if s in (None, "", "Power Off", "Suspend", "Active Standby") or any(x in doing for x in ("power off", "active standby", "suspend")):
        return "off"
    return "dark" if s == "Screen Off" else "on"


def _volume(v, st) -> dict:
    """{now, max, set: can a number be set, step: louder and quieter, mute}. Newer sets put it under volumeStatus (AIO set_volume_status_state)."""
    v, st = _obj(v), _obj(st)
    s = _obj(v.get("volumeStatus")) or v
    now, out = s.get("volume"), str(s.get("soundOutput") or "")
    now = now if isinstance(now, int) and not isinstance(now, bool) else None
    top = s.get("maxVolume")
    mute = next((m for m in (st.get("mute"), s.get("muteStatus"), v.get("muted")) if isinstance(m, bool)), None)
    # https://github.com/home-assistant/core/blob/dev/homeassistant/components/webostv/media_player.py: -1 or lineout = no volume at all, external_speaker = steps only, volumeSyncable or supportvolume = false: steps only
    can = now is not None and out != "lineout" and (now >= 0 or out == "external_speaker")
    number = can and now >= 0 and out != "external_speaker" and (out.startswith("tv_") or bool(s.get("volumeSyncable", s.get("supportvolume", True))))
    return {"now": now if can and now >= 0 else None, "max": top if isinstance(top, int) and 0 < top <= 1000 else 100, "set": number, "step": can, "mute": mute}


def _inputs(a) -> list[dict]:
    return [{"id": str(i["id"]), "app": str(i.get("appId") or ""), "label": _txt(i.get("label")) or _txt(i["id"])} for i in _rows(_obj(a).get("devices")) if i.get("id")][:40]


def _apps(a, inputs: list[dict]) -> list[list[str]]:
    """Without the inputs: some sets list them as apps too, and an input change is asked about first."""
    skip = {i["app"] for i in inputs}
    return sorted(([str(p["id"]), _txt(p.get("title")) or _txt(p["id"])] for p in _rows(_obj(a).get("launchPoints")) if p.get("id") and str(p["id"]) not in skip), key=lambda x: x[1].lower())[:300]


def _learned(tv: Link, conn) -> dict:
    macs = [_txt(_obj(_obj(conn).get(k)).get("macAddress"), 17) for k in ("wiredInfo", "wifiInfo")]    # AIO WOL_INTERFACES
    macs = [m for m in macs if _macs({"mac": m}) and m.strip("0:-")]
    return {k: v for k, v in (("mac", ",".join(dict.fromkeys(macs))), ("model", tv.model)) if v}


def _wake_button(d: dict) -> list[dict]:
    return [control("power_on", "button", "Switch on", group="power")] if _macs(d) else []


async def status(d: dict, net) -> dict:
    try:
        async with devdrive.limit(STATUS_TIME), Link(d, net) as tv:
            if not d.get("client_key") or _mark(d) in _refused:
                return {"online": True, "detail": NOT_PAIRED, "auth": False, "controls": []}
            await tv.sign_in(str(d["client_key"]))
            return await _look(d, tv)
    except _Unpaired:
        _refused.add(_mark(d))
        return {"online": True, "detail": NOT_PAIRED, "auth": False, "controls": []}
    except _Changed as e:
        return {"online": True, "detail": str(e), "auth": False, "controls": []}
    except _Booting as e:
        return {"online": True, "detail": str(e), "controls": []}
    except _Cut:
        return {"online": None, "detail": "The TV ended the connection. It may be switching off. Look again in a moment.", "controls": _wake_button(d)}
    except (_Gone, asyncio.TimeoutError):
        return {"online": False, "detail": "No answer. The TV is off, or LG Connect Apps is off in its network settings.", "controls": _wake_button(d)}


async def _look(d: dict, tv: Link) -> dict:
    a = await tv.many(services=("api/getServiceList", {}), power=("com.webos.service.tvpower/power/getPowerState", {}), vol=("audio/getVolume", {}), aud=("audio/getStatus", {}),
                      inputs=("tv/getExternalInputList", {}), apps=("com.webos.applicationManager/listLaunchPoints", {}), fg=("com.webos.applicationManager/getForegroundAppInfo", {}),
                      media=("com.webos.media/getForegroundAppInfo", {}), conn=("com.webos.service.connectionmanager/getinfo", {}), keys=("com.webos.service.networkinput/getPointerInputSocket", {}))
    a = {k: v if isinstance(v, dict) else None for k, v in a.items()}
    learned, name = _learned(tv, a["conn"]), tv.model or "LG TV"
    power = _power(a["power"])
    if power == "off":
        return {"online": True, "detail": f"{name} is in standby.", "controls": _wake_button({**d, **learned}), "state": {"power": False}, "learned": learned}
    named = {str(s.get("name")) for s in _rows(_obj(a["services"]).get("services"))}
    v, inputs, fg = _volume(a["vol"], a["aud"]), _inputs(a["inputs"]), str(_obj(a["fg"]).get("appId") or "")
    apps = _apps(a["apps"], inputs)
    here = next((i for i in inputs if i["app"] and i["app"] == fg), None)
    app = next((t for i, t in apps if i == fg), "")
    c: list[dict] = []
    if "system" in named or a["power"]:
        c.append(control("power_off", "button", "Switch off", group="power", ask="the TV switches off" + ("" if _macs({**d, **learned}) else ", and BUCS can't switch it on again")))
    if v["set"]:
        c.append(control("volume", "slider", "Volume", v["now"], min=0, max=v["max"], group="sound"))
    if v["step"]:
        c += [control("volume_down", "button", "Quieter", group="sound"), control("volume_up", "button", "Louder", group="sound")]
    if v["mute"] is not None:
        c.append(control("mute", "toggle", "Mute", v["mute"], group="sound"))
    if power == "dark":
        c.append(control("screen_on", "button", "Picture on", group="picture"))
    elif power == "on" and tv.version >= 5:         # AIO LEGACY_SCREEN_OS_VERSION: older sets may lack it, and no question tells
        c.append(control("screen_off", "button", "Picture off, sound on", group="picture", ask="the picture goes dark"))
    if inputs:
        c.append(control("input", "choice", "Input", here["id"] if here else None, options=[[i["id"], i["label"]] for i in inputs], group="input", ask="the picture changes and may stay dark"))
    if apps:
        c.append(control("app", "choice", "App", fg if app else None, options=apps, group="input"))
    if "system.launcher" in named or apps:
        c.append(control("open_url", "text", "Open a web page", go="OPEN", group="input"))
    if "system.notifications" in named:
        c.append(control("message", "text", "Show a message on the TV", max=200, go="SHOW", group="picture"))
    if "media.controls" in named or a["media"]:
        c += [control(k, "button", label, group="play") for k, (_u, label, _s) in PLAY.items()]
    if fg == LIVE_TV:
        c += [control("channel_down", "button", "Channel down", group="keys"), control("channel_up", "button", "Channel up", group="keys")]
    if _obj(a["keys"]).get("socketPath"):
        c += [control(k, "button", label, group="keys") for k, (_n, label) in KEYS.items()] + [control("more_keys", "choice", "More keys", options=[list(x) for x in MORE], group="keys")]
    says = [f"{name} is on"] + ([here["label"] if here else app] if here or app else []) + (["picture off"] if power == "dark" else [])
    says += ["sound off"] if v["mute"] else [f"volume {v['now']}"] if v["now"] is not None else []
    return {"online": True, "detail": ", ".join(says) + ".", "controls": c, "learned": learned,
            "state": {"power": True, "screen": power != "dark", "volume": v["now"], "muted": v["mute"], "input": here["id"] if here else None, "app": fg or None}}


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
    if key == "power_on":
        return await _wake(d, net)
    if not d.get("client_key") or _mark(d) in _refused:
        raise Trouble(NOT_PAIRED)
    try:
        async with Link(d, net) as tv:
            await tv.sign_in(str(d["client_key"]))
            power = await tv.power()
            if power == "off":
                if key == "power_off":              # a second "off" can switch it on again (AIO power_off)
                    return {"ok": True, "say": "The TV is already off."}
                raise Trouble("The TV is in standby. Switch it on first.")
            return await (_off(d, net, tv) if key == "power_off" else _do(tv, key, value, power))
    except _Unpaired:
        _refused.add(_mark(d))
        raise
    except _Cut:
        raise Trouble("The TV ended the connection before it answered. Look at the TV, then try again.") from None


async def _do(tv: Link, key: str, value, power: str | None) -> dict:
    if key in ("volume", "volume_up", "volume_down"):
        return await _sound(tv, key, value)
    if key == "mute":
        now = (await tv.volume())["mute"]
        if now is None:
            raise Trouble("This TV does not tell whether its sound is off, so BUCS can't switch that.")
        want = _want(value, now)
        await tv.ask("audio/setMute", {"mute": want})
        got = await _until(tv.volume, lambda v: v["mute"] is want)
        return {"ok": True} if got["mute"] is want else {"ok": False, "error": "The TV did not change it. Its sound may go to another device."}
    if key == "input":
        inputs = _inputs(await tv.ask("tv/getExternalInputList"))
        to = next((i for i in inputs if i["id"] == str(value)), None)
        if not to:
            raise Trouble("This TV has no such input. Choose one from its list.")
        await tv.ask("tv/switchInput", {"inputId": to["id"]})
        return await _front(tv, to["app"], to["label"])
    if key == "app":
        apps = _apps(await tv.ask("com.webos.applicationManager/listLaunchPoints"), _inputs(await tv.read("tv/getExternalInputList")))
        to = next((x for x in apps if x[0] == str(value)), None)
        if not to:
            raise Trouble("This app is not on the TV. Choose one from its list.")
        await tv.ask("system.launcher/launch", {"id": to[0]})
        return await _front(tv, to[0], to[1])
    if key == "open_url":
        r = await tv.ask("system.launcher/open", {"target": _web(value)})                              # SDK launchBrowser(): the answer names the app in "id"
        return await _front(tv, str(r.get("id") or ""), "the page")
    if key == "message":
        text = " ".join(str(value or "").split())
        if not 1 <= len(text) <= 200:
            raise Trouble("Write a message of 1 to 200 letters.")
        await tv.ask("system.notifications/createToast", {"message": text, "iconData": "", "iconExtension": ""})      # AIO send_message()
        return {"ok": True, "say": "The TV took the message."}
    if key in ("screen_off", "screen_on"):
        want = "dark" if key == "screen_off" else "on"
        if power != want:
            await tv.ask(f"com.webos.service.tvpower/power/turn{'Off' if want == 'dark' else 'On'}Screen")
            power = await _until(tv.power, lambda p: p == want)
        return {"ok": True} if power == want else UNSURE if power is None else {"ok": False, "error": "The TV did not change its picture."}
    if key in PLAY:
        uri, label, state = PLAY[key]
        await tv.ask(uri)
        async def playing() -> list[str]:
            return [str(x.get("playState")) for x in _rows((await tv.read("com.webos.media/getForegroundAppInfo")).get("foregroundAppInfo"))]
        if not state or not (got := await playing()):
            return UNSURE
        got = got if state in got else await _until(playing, lambda s: state in s)
        return {"ok": True} if state in got else {"ok": False, "error": f"The app on the TV did not react to {label}."}
    if key in ("channel_up", "channel_down"):
        async def channel() -> str:
            return str((await tv.read("tv/getCurrentChannel")).get("channelId") or "")
        was = await channel()
        await tv.ask("tv/channelUp" if key == "channel_up" else "tv/channelDown")
        now = await _until(channel, lambda x: x and x != was) if was else ""
        return UNSURE if not was else {"ok": True} if now and now != was else {"ok": False, "error": "The TV stayed on the same channel."}
    name = KEYS[key][0] if key in KEYS else str(value) if key == "more_keys" and str(value) in {n for n, _l in MORE} else ""
    if not name:
        raise Trouble("The LG TV has no such button in BUCS.")
    try:
        await tv.button(name)
    except (OSError, asyncio.TimeoutError, websockets.WebSocketException):
        raise Trouble("The TV did not take the key press. Try again.") from None
    return UNSURE


async def _front(tv: Link, app: str, label: str) -> dict:
    """Is it on the screen now?"""
    if not app or not await tv.app():
        return UNSURE
    got = await _until(tv.app, lambda a: a == app)
    return {"ok": True, "say": f"The TV shows {label}."} if got == app else {"ok": False, "error": f"The TV took the order but does not show {label} yet. Look at the TV."}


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


async def _sound(tv: Link, key: str, value) -> dict:
    v = await tv.volume()
    if not v["step"] or (key == "volume" and not v["set"]):
        raise Trouble("The sound goes to a device whose volume this TV can't set." + (" Use Louder and Quieter." if v["step"] else " Use that device."))
    if key == "volume":
        try:
            n = round(float(value))
        except (TypeError, ValueError, OverflowError):
            n = -1
        if not 0 <= n <= v["max"]:
            raise Trouble(f"Choose a volume from 0 to {v['max']}.")
        await tv.ask("audio/setVolume", {"volume": n})
        got = (await _until(tv.volume, lambda x: x["now"] == n))["now"]
        return {"ok": True, "say": f"Volume {n}."} if got == n else UNSURE if got is None else {"ok": False, "error": f"The TV stayed at volume {got}."}
    up = key == "volume_up"
    if v["now"] is not None and v["now"] == (v["max"] if up else 0):
        return {"ok": True, "say": f"The volume is already at {v['now']}."}
    await tv.ask("audio/volumeUp" if up else "audio/volumeDown")
    if v["now"] is None:
        return UNSURE
    got = (await _until(tv.volume, lambda x: x["now"] != v["now"]))["now"]
    return UNSURE if got is None else {"ok": True, "say": f"Volume {got}."} if got != v["now"] else {"ok": False, "error": f"The TV stayed at volume {got}."}


async def _is_on(d: dict, net) -> bool | None:
    """True or False as the television says it, None: it answers but does not tell. No answer: OSError or TimeoutError."""
    async with devdrive.limit(2 * ANSWER), Link(d, net) as tv:
        if not d.get("client_key") or _mark(d) in _refused:
            return None
        try:
            await tv.sign_in(str(d["client_key"]))
        except Trouble:
            return None
        p = await tv.power()
        return None if p is None else p != "off"


async def _off(d: dict, net, tv: Link) -> dict:
    with contextlib.suppress(_Cut, asyncio.TimeoutError):          # AIO power_off(): the answer is unreliable while it goes off
        await tv.ask("system/turnOff", wait=2)
    try:
        p = await _until(tv.power, lambda x: x == "off", OFF_WAIT)
        if p is not None:
            return {"ok": True, "say": "The TV is off."} if p == "off" else {"ok": False, "error": "The TV is still on. Try again, or use its own remote."}
    except (OSError, asyncio.TimeoutError):                        # it hung up (webOS 3.5 never says off before that, AIO POWER_OFF_PROCESSING): is it still there?
        await asyncio.sleep(STEP)
    try:
        on = await _is_on(d, net)
    except (OSError, asyncio.TimeoutError):
        return {"ok": True, "say": "The TV is off."}
    return UNSURE if on is None else {"ok": True, "say": "The TV is off."} if not on else {"ok": False, "error": "The TV is still on. Try again, or use its own remote."}


async def _wake(d: dict, net) -> dict:
    macs = _macs(d)
    if not macs:
        raise Trouble("BUCS does not know the network address (MAC) of this TV yet. Switch it on by hand once and press REFRESH.")
    end = asyncio.get_running_loop().time() + WAKE_WAIT
    with contextlib.suppress(OSError, asyncio.TimeoutError):
        if await _is_on(d, net):
            return {"ok": True, "say": "The TV is already on."}
    while True:
        for _ in range(3):                                         # AIO WOL_PACKET_COUNT: a sleeping television can miss a single one
            for m in macs:
                await net.wake(m)
            await asyncio.sleep(0.1)
        await asyncio.sleep(STEP)
        with contextlib.suppress(OSError, asyncio.TimeoutError):
            on = await _is_on(d, net)
            if on:
                return {"ok": True, "say": "The TV is on."}
            if on is None and not d.get("client_key"):
                return {"ok": True, "sure": False, "say": "The TV answers. Pair it so that BUCS can see whether it is on."}
        if asyncio.get_running_loop().time() >= end:
            return {"ok": False, "error": "BUCS sent the wake call, but the TV did not come on. Allow Wake on LAN or Mobile TV On in its settings. A network cable works best."}


# ── pairing and finding ───────────────────────────────────────────
async def pair_start(d: dict, net) -> dict:
    """Is it there? The question itself comes with pair_finish, so that nothing stays open in between."""
    try:
        async with Link(d, net, pairing=True):
            return {"ok": True, "wait": f"Look at the TV now: it asks whether BUCS may control it. Choose Accept with its remote within {round(PAIR_WAIT)} seconds."}
    except Exception as e:      # noqa: BLE001 - whatever answers there, a person reads the result
        return {"ok": False, "error": _pair_fault(e, d)}


async def pair_finish(d: dict, code, net) -> dict:
    """Puts the question on the screen and comes back as soon as somebody chose Accept. No code is needed."""
    try:
        async with Link(d, net, pairing=True) as tv:
            same = not d.get("tls_pin") or hmac.compare_digest(str(d["tls_pin"]), tv.pin)
            key = await tv.sign_in(str(d.get("client_key") or "") if same else "")
            conn = None
            with contextlib.suppress(_Cut):
                conn = await tv.read("com.webos.service.connectionmanager/getinfo")
            _refused.discard(_mark({**d, "client_key": key}))
            return {"ok": True, "secrets": {"client_key": key, "tls_pin": tv.pin}, "learned": _learned(tv, conn)}
    except Exception as e:      # noqa: BLE001
        return {"ok": False, "error": _pair_fault(e, d)}


def _pair_fault(e: BaseException, d: dict) -> str:
    if isinstance(e, _Cut):
        return "The TV ended the connection. Press PAIR again and choose Accept on the TV."
    if isinstance(e, (OSError, asyncio.TimeoutError)):
        return "The TV does not answer. Switch it on, and switch on LG Connect Apps in its network settings. Then press PAIR again."
    return devdrive.plain(e, d.get("name") or "The TV")


async def find(ip: str, net) -> dict | None:
    """Says hello, nothing else. Nothing appears on the screen."""
    try:
        async with devdrive.limit(5.5), Link({"host": ip}, net) as tv:
            return {"kind": "webostv", "host": ip, "name": f"LG {tv.model}".strip() if tv.model else "LG TV", "model": tv.model, "sure": 3}
    except (Trouble, OSError, asyncio.TimeoutError):
        return None
