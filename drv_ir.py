"""INFRARED BOXES (v11): anything with an old remote control becomes a device of BUCS: a television, an air conditioner, a fan, a set-top box.

A box that sends infrared light stands in the room; BUCS teaches it the buttons of the remotes there. Four ways, found out by themselves:
  Broadlink RM     UDP port 80, encrypted, learns and sends    https://github.com/mjg59/python-broadlink (MIT, NOTICE below): protocol.md, device.py, remote.py
  Tasmota-IR       HTTP /cm: IRsend, IRhvac; learning is read from its console    https://tasmota.github.io/docs/Tasmota-IR/
  ESPHome          the buttons its owner wrote into it: POST /button/<name>/press    https://esphome.io/web-api/
  Home Assistant   remote.send_command and remote.learn_command of the home that is already under DEVICES    https://www.home-assistant.io/integrations/broadlink/

Light gives no answer. So BUCS says "sent", never "is on", and for an air conditioner it shows what was sent last, with the time.
What hangs on a remote has the same rules as what hangs on a plug (devicesafe.py): a heater can only be switched off from here, and gas and medical devices get no remote."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import re
import secrets
import socket
import time
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import devdrive
import devicesafe
import ircodes
from atomicio import atomic_write_text
from devdrive import Trouble, control

NOTICE = """python-broadlink (https://github.com/mjg59/python-broadlink)
The MIT License (MIT). Copyright (c) 2014 Mike Ryan. Copyright (c) 2016 Matthew Garrett
""" + ircodes.NOTICE.split("\n\n", 1)[1]

STORE = Path(__file__).resolve().parent / ".update" / "irremotes.json"
KINDS = {"irbox": {"label": "Infrared box", "control": True, "pair": None, "icon": "remote", "fields": [
    {"key": "host", "label": "IP / hostname", "type": "text", "required": True},
    {"key": "entity", "label": "Only for Home Assistant: its remote, like remote.living_room", "type": "text"},
    {"key": "user", "label": "User (optional)", "type": "text"},
    {"key": "password", "label": "Password (only if the box has one)", "type": "password", "secret": True}],
    "note": "Broadlink RM, Tasmota-IR, ESPHome or a remote in Home Assistant. BUCS finds out which one it is. The remotes and their buttons are in EVERYDAY THINGS."}}
SENT = "Sent. Infrared gives no answer, so have a look at the device."
MOST_REMOTES, MOST_BUTTONS = 60, 80
LEARN_S = 25.0


# ═══ the book of remotes ═══
class Book:
    """The named remotes and their buttons. {"id", "name", "box", "load", "maker", "buttons": [{"id", "label", "code", "off"?}], "ac"?: {"family", "state", "sent"}}"""

    def __init__(self, store: Path | None = None, now=time.time) -> None:
        self.store, self.now, self.remotes, self.turn = store or STORE, now, {}, 0
        with contextlib.suppress(OSError, ValueError, AttributeError, TypeError):
            self.remotes = {r["id"]: r for r in json.loads(self.store.read_text(encoding="utf-8"))["remotes"] if isinstance(r, dict) and r.get("id")}

    def save(self) -> None:
        self.store.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.store, json.dumps({"remotes": list(self.remotes.values())}, separators=(",", ":")))

    def of(self, box: str) -> list[dict]:
        return [r for r in self.remotes.values() if r["box"] == box]

    def add(self, box: str, name: str, load: str, maker: str = "", table: str = "", family: str = "") -> dict:
        name = " ".join(str(name or "").split())[:40]
        if not name:
            raise Trouble("Give the remote a name, for example Bedroom TV.")
        if load not in devicesafe.LOADS or not load:
            raise Trouble("Say first what this remote controls.")
        if devicesafe.LOADS[load][1] == "read":
            raise Trouble(f"BUCS never switches {devicesafe.LOADS[load][0]}, so it keeps no remote for it.")
        if len(self.remotes) >= MOST_REMOTES:
            raise Trouble(f"BUCS keeps at most {MOST_REMOTES} remotes. Remove one first.")
        if any(r["name"].lower() == name.lower() for r in self.remotes.values()):
            raise Trouble("There is a remote with this name already.")
        r = {"id": "r" + secrets.token_hex(4), "name": name, "box": box, "load": load, "maker": str(maker or "")[:30], "buttons": []}
        if table:
            if table not in ircodes.BRANDS:
                raise Trouble("BUCS has no table for this maker. Teach it the buttons.")
            r["buttons"] = [{"id": f"t{i}", **b} for i, b in enumerate(ircodes.table(table))]
            r["maker"] = ircodes.BRANDS[table]["name"]
        if family:
            if load != "ac":
                raise Trouble("Whole states are only for air conditioners.")
            r["ac"] = {"family": family, "state": ircodes.state(on=False), "sent": 0.0}
        self.remotes[r["id"]] = r
        self.save()
        return r

    def get(self, rid: str) -> dict:
        r = self.remotes.get(str(rid))
        if r is None:
            raise Trouble("That remote is not there any more.")
        return r

    def button(self, r: dict, label: str, code: dict, off: bool = False) -> dict:
        label = " ".join(str(label or "").split()).upper()[:24]
        if not label:
            raise Trouble("Give the button a name, for example POWER.")
        old = next((b for b in r["buttons"] if b["label"] == label), None)
        if old is None and len(r["buttons"]) >= MOST_BUTTONS:
            raise Trouble(f"A remote has room for {MOST_BUTTONS} buttons.")
        b = {"id": old["id"] if old else "b" + secrets.token_hex(3), "label": label, "code": code, **({"off": True} if off else {})}
        r["buttons"] = [b if x is old else x for x in r["buttons"]] if old else [*r["buttons"], b]
        self.save()
        return b

    def drop(self, rid: str, bid: str = "") -> None:
        if bid:
            r = self.get(rid)
            r["buttons"] = [b for b in r["buttons"] if b["id"] != bid]
        else:
            self.remotes.pop(rid, None)
        self.save()


_book: Book | None = None


def book() -> Book:
    global _book
    if _book is None:
        _book = Book()
    return _book


def public(r: dict) -> dict:
    """A remote for the page: what its buttons are, not the long numbers behind them."""
    rule = devicesafe.LOADS[r["load"]][1]
    return {"id": r["id"], "name": r["name"], "box": r["box"], "load": r["load"], "behind": devicesafe.LOADS[r["load"]][0], "rule": rule, "maker": r["maker"],
            "buttons": [{"id": b["id"], "label": b["label"], "what": ircodes.words(b["code"]), "off": bool(b.get("off")), "usable": usable(r, b)} for b in r["buttons"]],
            "ac": {**{k: r["ac"][k] for k in ("family", "state", "sent")}, "name": family_name(r["ac"]["family"]), "modes": modes(r["ac"]["family"]), "swing": swings(r["ac"]["family"])} if r.get("ac") else None}


def family_name(f: str) -> str:
    return ircodes.FAMILIES[f][0] if f in ircodes.FAMILIES else f.partition(":")[2].replace("_", " ").title() + " (the box knows it)"


def modes(f: str) -> list[list[str]]:
    return [[m, ircodes.MODES[m]] for m in (ircodes.FAMILIES[f][3] if f in ircodes.FAMILIES else ircodes.MODES)]


def swings(f: str) -> bool:
    return ircodes.FAMILIES[f][4] if f in ircodes.FAMILIES else True


def usable(r: dict, b: dict) -> bool:
    """A heater: only the button that its owner marked as OFF AND NOTHING ELSE. A POWER button could switch it on."""
    return devicesafe.LOADS[r["load"]][1] in ("free", "ask") or bool(b.get("off"))


# ═══ Broadlink ═══
KEY, IV = bytes.fromhex("097628343fe99e23765c1513accf8b02"), bytes.fromhex("562e17996d093d28ddb3ba695a2e6f58")      # protocol.md, "Encryption"
PORT = 80
# broadlink/__init__.py: the boxes that send infrared. The older ones (0x27…) take an order as it is, the newer ones want its length in front (remote.py, class rmminib)
RM = {0x2737: "RM mini 3", 0x278F: "RM mini", 0x2712: "RM pro", 0x272A: "RM pro", 0x273D: "RM pro", 0x277C: "RM home", 0x2783: "RM home", 0x2787: "RM pro", 0x278B: "RM plus", 0x27A1: "RM plus", 0x27A6: "RM plus",
      **dict.fromkeys((0x27B7, 0x27C2, 0x27C7, 0x27CC, 0x27CD, 0x27D0, 0x27D1, 0x27D3, 0x27DC, 0x27DE, 0x5F36, 0x6507, 0x6508), "RM mini 3"),
      **dict.fromkeys((0x2797, 0x279D, 0x27A9, 0x27C3), "RM pro+"), 0x5209: "RM4 TV mate", 0x5212: "RM4 TV mate", 0x5211: "RM4C mate", 0x6364: "RM4S",
      **dict.fromkeys((0x51DA, 0x520C, 0x5216, 0x521C, 0x610E, 0x62BC, 0x648D, 0x653A), "RM4 mini"), **dict.fromkeys((0x520D, 0x6070, 0x610F, 0x62BE, 0x6539), "RM4C mini"),
      **dict.fromkeys((0x520B, 0x5213, 0x6026, 0x61A2, 0x649B, 0x653C), "RM4 pro"), 0x5218: "RM4C pro", 0x6184: "RM4C pro"}
LOCKED = "The Broadlink box is locked for other programs. In the Broadlink app open the box, then its settings, and switch Lock device off."


class _Ask(asyncio.DatagramProtocol):
    def __init__(self) -> None:
        self.got: asyncio.Queue = asyncio.Queue()

    def datagram_received(self, data, addr) -> None:
        self.got.put_nowait((data, addr))

    def error_received(self, exc) -> None:
        self.got.put_nowait((None, exc))


async def _udp(ip: str, port: int, packet: bytes, wait: float) -> bytes:
    """One question, one answer; asked again each second, because UDP may lose it."""
    loop = asyncio.get_running_loop()
    tr, p = await loop.create_datagram_endpoint(_Ask, remote_addr=(ip, port))
    try:
        end = loop.time() + wait
        while (left := end - loop.time()) > 0:
            tr.sendto(packet)
            with contextlib.suppress(asyncio.TimeoutError):
                data, _ = await asyncio.wait_for(p.got.get(), min(1.0, left))
                if data:
                    return data
                raise ConnectionRefusedError                 # the computer there says that nobody listens
        raise asyncio.TimeoutError
    finally:
        tr.close()


def _sum(b: bytes) -> int:
    return sum(b, 0xBEAF) & 0xFFFF


def hello(now: time.struct_time | None = None, own: str = "0.0.0.0", port: int = 0) -> bytes:
    t, p = now or time.localtime(), bytearray(0x30)
    p[0x08:0x0C] = int((t.tm_gmtoff or 0) / 3600).to_bytes(4, "little", signed=True)
    p[0x0C:0x14] = t.tm_year.to_bytes(2, "little") + bytes([t.tm_min, t.tm_hour, t.tm_year % 100, t.tm_wday + 1, t.tm_mday, t.tm_mon])
    p[0x18:0x1C], p[0x1C:0x1E], p[0x26] = socket.inet_aton(own)[::-1], port.to_bytes(2, "little"), 6
    p[0x20:0x22] = _sum(p).to_bytes(2, "little")
    return bytes(p)


def greeted(d: bytes) -> dict | None:
    """The answer to hello → what box it is."""
    if len(d) < 0x40:
        return None
    return {"type": d[0x34] | d[0x35] << 8, "mac": d[0x3A:0x40][::-1], "name": d[0x40:0x7F].split(b"\0")[0].decode("utf-8", "replace")[:40], "locked": len(d) > 0x7F and bool(d[0x7F])}


class Broadlink:
    def __init__(self, ip: str, port: int, who: dict) -> None:
        self.ip, self.port, self.who, self.key, self.id, self.count, self.lock = ip, port, who, KEY, 0, secrets.randbelow(0x7FFF) | 0x8000, asyncio.Lock()

    def _aes(self, data: bytes, out: bool) -> bytes:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes as m
        c = Cipher(algorithms.AES(self.key), m.CBC(IV))
        c = c.encryptor() if out else c.decryptor()
        return c.update(data) + c.finalize()

    async def _packet(self, what: int, body: bytes, wait: float = 5.0) -> tuple[int, bytes]:
        """→ (the box's own error number, 0 is fine; what it answered)"""
        self.count = (self.count + 1 | 0x8000) & 0xFFFF
        p = bytearray(0x38)
        p[0:8] = bytes.fromhex("5aa5aa555aa5aa55")
        p[0x24:0x30] = self.who["type"].to_bytes(2, "little") + what.to_bytes(2, "little") + self.count.to_bytes(2, "little") + self.who["mac"][::-1]
        p[0x30:0x36] = self.id.to_bytes(4, "little") + _sum(body).to_bytes(2, "little")
        p += self._aes(body + bytes(-len(body) % 16), True)
        p[0x20:0x22] = _sum(p).to_bytes(2, "little")
        r = await _udp(self.ip, self.port, bytes(p), wait)
        if len(r) < 0x38 or int.from_bytes(r[0x20:0x22], "little") != (_sum(r) - r[0x20] - r[0x21]) & 0xFFFF:
            raise Trouble("The infrared box gave an answer BUCS can't read. Try it once more.")
        err = int.from_bytes(r[0x22:0x24], "little", signed=True)
        body = r[0x38:]
        return err, self._aes(body[:len(body) // 16 * 16], False) if not err and len(body) >= 16 else b""

    async def _sign_in(self) -> None:
        self.key, self.id = KEY, 0
        p = bytearray(0x50)
        p[0x04:0x14], p[0x1E], p[0x2D], p[0x30:0x34] = b"1" * 16, 1, 1, b"BUCS"
        err, a = await self._packet(0x65, bytes(p))
        if err or len(a) < 0x14:
            raise Trouble(LOCKED)
        self.id, self.key = int.from_bytes(a[:4], "little"), a[4:20]

    async def ask(self, order: int, data: bytes = b"") -> tuple[int, bytes]:
        async with self.lock:
            new = self.who["type"] >> 8 != 0x27
            body = order.to_bytes(4, "little") + data
            body = (len(body)).to_bytes(2, "little") + body if new else body
            for again in (False, True):
                if not self.id:
                    await self._sign_in()
                err, a = await self._packet(0x6A, body)
                if err != -7 or again:                       # -7: the key ran out, for example after the box was restarted
                    break
                self.id = 0
            if err or not a:
                return err, b""
            return 0, a[6:int.from_bytes(a[:2], "little") + 2] if new else a[4:]


# ═══ which box is it? ═══
_boxes: dict[tuple, dict] = {}


def _place(d: dict) -> tuple:
    return str(d.get("host") or ""), int(d.get("port") or 0), str(d.get("entity") or "")


async def box(d: dict, net) -> dict:
    """{"way": broadlink | tasmota | esphome | ha, …}. Found out once, then remembered as long as the box answers."""
    k = _place(d)
    if str(d.get("entity") or "").startswith("remote."):
        return {"way": "ha", "name": "Home Assistant", "learn": True}
    ip = await net.ip(d)
    old = _boxes.get(k)
    if old and old["ip"] == ip:
        return old
    b = await look(ip, net, int(d.get("port") or 0), d)
    if b is None:
        raise Trouble("There is no infrared box at this address that BUCS knows: no Broadlink RM, no Tasmota with infrared, no ESPHome with buttons. Is it switched on and in the same network?")
    if b["way"] == "other":
        raise Trouble("This is a Broadlink device, but not one that sends infrared.")
    if b.get("locked"):
        raise Trouble(LOCKED)
    _boxes[k] = b
    return b


async def look(ip: str, net, port: int = 0, d: dict | None = None) -> dict | None:
    async def broad():
        try:
            who = greeted(await _udp(ip, port or PORT, hello(), 2.5))
        except (OSError, asyncio.TimeoutError):
            return None
        if not who:
            return None
        if who["type"] not in RM:
            return {"way": "other", "ip": ip, "name": who["name"]}
        return {"way": "broadlink", "ip": ip, "name": f"Broadlink {RM[who['type']]}", "line": Broadlink(ip, port or PORT, who), "learn": True, "locked": who["locked"], "mac": ":".join(f"{x:02x}" for x in who["mac"])}

    async def web():
        base = _web(ip, port)
        try:
            r = await net.http("GET", base + "/cm", params=_tas(d or {}, "IRhvac {\"Vendor\":\"?\"}"), timeout=3)
            j = r.json() if r.status_code == 200 else {}
        except Exception:      # noqa: BLE001 - "not mine" has many shapes
            return None
        v = str(j.get("IRHVAC") or "") if isinstance(j, dict) else ""
        if isinstance(j, dict) and "WARNING" in j:
            raise Trouble("The box wants its password. Add it under DEVICES, EDIT.")
        if "Wrong Vendor" in v or isinstance(j, dict) and "IRHVAC" in j:
            m = re.search(r"\(([^)]+)\)", v)
            return {"way": "tasmota", "ip": ip, "name": "Tasmota infrared", "learn": True, "vendors": [x for x in (m[1] if m else "").split("|") if re.fullmatch(r"[A-Z0-9_]{2,40}", x)]}
        if isinstance(j, dict) and j.get("Command") == "Unknown":
            r = await net.http("GET", base + "/cm", params=_tas(d or {}, "IRsend"), timeout=3)
            if '"IRSend"' in r.text or '"IRsend"' in r.text:
                return {"way": "tasmota", "ip": ip, "name": "Tasmota infrared", "learn": True, "vendors": []}
        return None
    jobs = [asyncio.ensure_future(broad()), asyncio.ensure_future(web())]
    try:
        for j in asyncio.as_completed(jobs):                 # the first that knows it wins: a Broadlink box lets a web request wait for seconds
            if b := await j:
                return b
    finally:
        for j in jobs:
            j.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
    with contextlib.suppress(Exception):
        names = await _esp_buttons(ip, net, port, d or {})
        if names:
            return {"way": "esphome", "ip": ip, "name": "ESPHome", "learn": False, "presses": names}
    return None


def _web(ip: str, port: int) -> str:
    return f"http://{f'[{ip}]' if ':' in ip else ip}" + (f":{port}" if port else "")


def _tas(d: dict, cmnd: str) -> dict:
    return {**({"user": d.get("user") or "admin", "password": d["password"]} if d.get("password") else {}), "cmnd": cmnd}


def _sign(d: dict) -> dict:
    return {"auth": (d.get("user") or "admin", d["password"])} if d.get("password") else {}


async def _esp_buttons(ip: str, net, port: int, d: dict) -> list[dict]:
    """/events first sends the state of everything the device has; the buttons among it are what can be pressed."""
    import httpx
    out: dict[str, str] = {}
    with contextlib.suppress(asyncio.TimeoutError, httpx.TimeoutException):
        async with devdrive.limit(3.5), httpx.AsyncClient(timeout=3, trust_env=False, follow_redirects=False, verify=devdrive._plain_tls(), transport=net.transport) as c, c.stream("GET", _web(ip, port) + "/events", **_sign(d)) as r:
            if "event-stream" not in r.headers.get("content-type", ""):
                return []
            n = 0
            async for line in r.aiter_lines():
                n += len(line)
                if n > 400_000 or len(out) >= MOST_BUTTONS:
                    break
                if not line.startswith("data:") or "button" not in line:
                    continue
                with contextlib.suppress(ValueError, AttributeError):
                    j = json.loads(line[5:])
                    i = str(j.get("name_id") or j.get("id") or "")
                    path = i if i.startswith("button/") else "button/" + i[7:] if i.startswith("button-") else ""
                    if path and ".." not in path:
                        out[path[:200]] = str(j.get("name") or path.split("/")[-1].replace("_", " "))[:24]
    return [{"path": p, "name": n} for p, n in out.items()]


# ═══ sending ═══
def _home(d: dict):
    """The Home Assistant that is already under DEVICES, with its own address check and token."""
    import devices
    h = next((x for x in devices._devices.values() if x["kind"] == "homeassistant" and urlsplit(x.get("url", "")).hostname == d.get("host")), None)
    if h is None:
        raise Trouble("Add your Home Assistant under DEVICES first, with the same address. BUCS uses its token from there.")
    return devices, h


async def _ha(d: dict, service: str, body: dict, wait: float = 10) -> None:
    devices, h = _home(d)
    if not re.fullmatch(r"remote\.[a-z0-9_]{1,120}", str(d["entity"])):
        raise Trouble("The remote's name has to look like remote.living_room.")
    try:
        r = await devices._http(h, "POST", f"/api/services/remote/{service}", json_body={"entity_id": d["entity"], **body}, headers=devices._bearer(h), timeout=wait)
    except devices.Refused:
        raise Trouble("BUCS can't use the address of Home Assistant. Check it under DEVICES.") from None
    if r.status_code != 200:
        raise Trouble("Home Assistant did not know this remote or this command. Check that the remote is switched on there." if r.status_code in (400, 404, 500) else devicesafe.reason(r.status_code, "Home Assistant"))


async def send(d: dict, code: dict, net, toggle: int = 0) -> None:
    """One code through one box. Comes back when the box took it, otherwise with a Trouble."""
    b = await box(d, net)
    try:
        if "ha" in code:
            if b["way"] != "ha":
                raise Trouble("This button was learned by Home Assistant and lives there. Teach it again with this box.")
            return await _ha(d, "send_command", dict(code["ha"]))
        if "press" in code:
            if b["way"] != "esphome":
                raise Trouble("This button belongs to an ESPHome box. Teach it again with this box.")
            r = await net.http("POST", _web(b["ip"], int(d.get("port") or 0)) + "/" + "/".join(quote(x, safe="") for x in code["press"].split("/")) + "/press", **_sign(d))
            if r.status_code != 200:
                raise Trouble(devicesafe.reason(r.status_code, "The box"))
            return
        if b["way"] == "esphome":
            raise Trouble("An ESPHome box sends only the buttons that were written into it. Bring them in with TAKE OVER ITS BUTTONS.")
        if "tas" in code or "hvac" in code:
            if b["way"] != "tasmota":
                raise Trouble("Only a Tasmota box can send this one. Teach it again with this box.")
            cmnd = "IRsend " + json.dumps(code["tas"], separators=(",", ":")) if "tas" in code else "IRhvac " + json.dumps(code["hvac"], separators=(",", ":"))
            return await _tas_send(d, b, net, cmnd)
        hz, us = ircodes.times(code, toggle)
        if b["way"] == "broadlink":
            err, _ = await b["line"].ask(2, ircodes.to_broadlink(us))
            if err:
                raise Trouble("The infrared box did not take the code. Try it once more.")
        elif b["way"] == "tasmota":
            await _tas_send(d, b, net, "IRsend " + ircodes.to_tasmota(us, hz))
        else:
            await _ha(d, "send_command", {"command": "b64:" + base64.b64encode(ircodes.to_broadlink(us)).decode()})
    except (OSError, asyncio.TimeoutError):
        _boxes.pop(_place(d), None)
        raise


async def _tas_send(d: dict, b: dict, net, cmnd: str) -> None:
    if len(cmnd) > 1180:                                     # MQTT_MAX_PACKET_SIZE 1200 in Tasmota's my_user_config.h: longer orders are dropped without a word
        raise Trouble("This code is too long for a Tasmota box.")
    r = await net.http("GET", _web(b["ip"], int(d.get("port") or 0)) + "/cm", params=_tas(d, cmnd))
    try:
        j = r.json()
    except ValueError:
        j = {}
    if "WARNING" in j:
        raise Trouble("The box wants its password. Add it under DEVICES, EDIT.")
    v = next((v for k, v in j.items() if k.lower() in ("irsend", "irhvac")), None)
    if not (isinstance(v, dict) or str(v).lower() == "done"):
        raise Trouble("The box did not send it. Is a pin set as IRsend in its settings?" if v is None or "gpio" in str(v).lower() else "The box did not understand this code.")


# ═══ learning ═══
_learning: dict[str, asyncio.Event] = {}


def stop_learning() -> int:
    n = len(_learning)
    for e in _learning.values():
        e.set()
    return n


async def learn(d: dict, net, seconds: float = LEARN_S, name: str = "", label: str = "", step: float = 0.7, ready=None) -> dict:
    """Waits for one press of the old remote. → {"code", "family"?: which air conditioner it is}"""
    k = str(d.get("id") or d.get("host"))
    if k in _learning:
        raise Trouble("This box is listening already. Press the button on the remote, or stop it first.")
    stop = _learning[k] = asyncio.Event()
    try:
        b = await box(d, net)
        us, hvac = None, None
        if b["way"] == "esphome":
            raise Trouble("An ESPHome box does not learn from here. Its buttons are written in its own file.")
        if b["way"] == "ha":
            if ready:
                await ready()
            c = {"device": name[:40] or "bucs", "command": label[:24] or "button"}
            await _ha(d, "learn_command", {**c, "command_type": "ir", "timeout": int(seconds)}, seconds + 8)
            return {"code": {"ha": c, "learned": True}, "sure": False}
        end = time.monotonic() + seconds
        if b["way"] == "broadlink":
            err, _ = await b["line"].ask(3)
            if err:
                raise Trouble("The box did not start to listen. Try it once more.")
            if ready:
                await ready()
            while us is None and time.monotonic() < end and not stop.is_set():
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(stop.wait(), step)
                err, raw = await b["line"].ask(4)            # -5 and -10: nothing came yet
                if not err and len(raw) > 6:
                    us = ircodes.from_broadlink(raw)
        else:
            at = (await _console(d, b, net, 0))[0]
            if ready:
                await ready()
            while us is None and time.monotonic() < end and not stop.is_set():
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(stop.wait(), step)
                at, lines = await _console(d, b, net, at)
                got = next((g for g in map(_received, lines) if g), None)
                if got:
                    if got.get("tas") or got.get("hvac"):
                        return {"code": got, "family": f"tas:{got['hvac']['Vendor']}" if "hvac" in got else None}
                    if got.get("p"):
                        return {"code": got, "family": None}
                    us, hvac = got["us"], got.get("vendor")
        if stop.is_set():
            raise Trouble("Stopped. Nothing was learned.")
        if us is None:
            raise Trouble("No signal came. Hold the remote a hand's width in front of the box and press the button once.")
        try:
            code = ircodes.learned(us)
        except ValueError as e:
            raise Trouble(str(e)) from None
        return {"code": code, "family": ircodes.family_of(us) or (f"tas:{hvac}" if hvac else None)}
    finally:
        _learning.pop(k, None)


async def _console(d: dict, b: dict, net, at: int) -> tuple[int, list[str]]:
    """What Tasmota's own console page reads: GET /cs?c2=<number of the last line> answers "<number>}1<flag>}1<new lines>}1"."""
    r = await net.http("GET", _web(b["ip"], int(d.get("port") or 0)) + "/cs", params={"c2": at}, **_sign(d))
    if r.status_code != 200:
        raise Trouble("The box wants its password. Add it under DEVICES, EDIT." if r.status_code == 401 else "The box does not show its console, so BUCS can't learn with it.")
    p = r.text.split("}1")
    return (int(p[0]) if p[0].isdigit() else at), "}1".join(p[2:]).splitlines()


def _received(line: str) -> dict | None:
    """A console line with IrReceived → a code. Newer versions print large numbers of a raw code without quotes, so it is read piece by piece."""
    i = line.find('"IrReceived"')
    if i < 0:
        return None
    s = line[i:]
    g = lambda k, rx=r'"([^"]*)"': (m[1] if (m := re.search(rf'"{k}":\s*{rx}', s)) else "")      # noqa: E731
    proto, bits, data = g("Protocol")[:40], g("Bits", r"(\d+)"), g("Data")[:200]
    raw = re.search(r'"RawData":\s*\[([^\]]+)\]', s)
    vendor = (re.search(r'"IRHVAC":\s*\{"Vendor":\s*"([A-Z0-9_]+)"', s) or ("", ""))[1]
    if raw:
        t = raw[1]
        return {"us": ircodes.from_tasmota([int(x) for x in re.findall(r"\d+", t)] if "," in t else t), "vendor": vendor or None}
    h = re.search(r'"IRHVAC":\s*(\{[^{}]*\})', s)
    if h:
        with contextlib.suppress(ValueError):
            return {"hvac": json.loads(h[1]), "learned": True}
    if proto in ("NEC", "SAMSUNG") and bits == "32" and re.fullmatch(r"0x[0-9A-Fa-f]{1,8}", data):
        lo, hi, c, inv = (int(f"{x:08b}"[::-1], 2) for x in int(data, 16).to_bytes(4, "big"))
        if c ^ inv == 255:
            p = proto.lower()
            return {"p": p, "a": lo if hi == (lo if p == "samsung" else lo ^ 255) else lo | hi << 8, "c": c, "learned": True}
    if proto in ("", "UNKNOWN") or not re.fullmatch(r"0x[0-9A-Fa-f]{1,128}", data) or not bits:
        raise Trouble("The box saw a signal it does not know. Type SetOption58 1 into its console, so that it shows the whole signal, and learn it again.")
    return {"tas": {"Protocol": proto, "Bits": int(bits), "Data": data}, "learned": True}


# ═══ the driver ═══
GROUP = re.compile(r"^(?:(?P<power>POWER|ON|OFF)|(?P<sound>VOL.*|MUTE)|(?P<input>SOURCE|HDMI.*|INPUT.*|AV.*)|(?P<play>PLAY|PAUSE|STOP|FORWARD|BACKWARD))$")


def buttons_of(r: dict, prefix: bool = True) -> list[dict]:
    """The controls of one remote, in the shape every driver uses."""
    pre = f"{r['name']} · " if prefix else ""
    why = devicesafe.asks({"kind": "irbox", "load": r["load"], "name": r["name"]}, "on")
    out, a = [], r.get("ac")
    if a:
        s, k = a["state"], r["id"]
        out = [control(f"{k}.on", "button", pre + "ON", group="power", ask=why), control(f"{k}.off", "button", pre + "OFF", group="power"),
               control(f"{k}.temp", "slider", pre + "DEGREES", s["temp"], min=ircodes.COOLEST, max=ircodes.WARMEST, step=1, unit="°C", group="more"),
               control(f"{k}.mode", "choice", pre + "MODE", s["mode"], options=modes(a["family"]), group="more"),
               control(f"{k}.fan", "choice", pre + "FAN", s["fan"], options=[[f, f.capitalize()] for f in ircodes.FANS], group="more")]
        if swings(a["family"]):
            out.append(control(f"{k}.swing", "choice", pre + "SWING", "1" if s["swing"] else "0", options=[["0", "Off"], ["1", "On"]], group="more"))
    for b in r["buttons"]:
        if usable(r, b):
            m = GROUP.match(b["label"])
            out.append(control(f"{r['id']}.{b['id']}", "button", pre + b["label"], group=m.lastgroup if m else "keys", ask=None if b.get("off") else why))
    return out


async def status(d: dict, net) -> dict:
    b = await box(d, net)
    if b["way"] == "broadlink":
        try:
            await _udp(b["ip"], b["line"].port, hello(), 3)
        except (OSError, asyncio.TimeoutError):
            _boxes.pop(_place(d), None)
            raise
    elif b["way"] == "tasmota":
        await net.http("GET", _web(b["ip"], int(d.get("port") or 0)) + "/cm", params=_tas(d, "Status"), timeout=4)
    elif b["way"] == "esphome":
        await net.tcp(b["ip"], int(d.get("port") or 0) or 80, timeout=3)
    else:
        devices, h = _home(d)
        r = await devices._http(h, "GET", f"/api/states/{d['entity']}", headers=devices._bearer(h))
        if r.status_code != 200:
            raise Trouble("Home Assistant does not know this remote. Its name is under Settings, Devices, in Home Assistant.")
    rs = book().of(str(d.get("id") or ""))
    return {"online": True, "detail": f"{b['name']} · " + (f"{len(rs)} remote{'' if len(rs) == 1 else 's'}: {', '.join(r['name'] for r in rs[:6])}" if rs else "no remote yet: add one in EVERYDAY THINGS"),
            "controls": [c for r in rs for c in buttons_of(r)], "learned": {"model": b["name"], **({"mac": b["mac"]} if b.get("mac") else {})},
            "state": {"way": b["way"], "learn": b["learn"]}}


def _hvac(family: str, s: dict) -> dict:
    """A whole state in the words of Tasmota's IRhvac."""
    return {"hvac": {"Vendor": family.partition(":")[2], "Power": "On" if s["on"] else "Off", "Mode": {"fan": "Fan"}.get(s["mode"], s["mode"].capitalize()), "Celsius": "On", "Temp": s["temp"],
                     "FanSpeed": {"auto": "Auto", "low": "Low", "medium": "Medium", "high": "High"}[s["fan"]], "SwingV": "Auto" if s["swing"] else "Off"}}


def ac_code(family: str, s: dict) -> dict:
    if family.startswith("tas:"):
        return _hvac(family, s)
    try:
        return ircodes.climate(family, s)
    except (ValueError, KeyError) as e:
        raise Trouble(str(e) if isinstance(e, ValueError) else ircodes.LEARN_AC) from None


def said(s: dict) -> str:
    return f"{ircodes.MODES[s['mode']]}, {s['temp']} °C, fan {s['fan']}" if s["on"] else "off"


async def order(d: dict, key: str, value, net) -> dict:
    rid, _, what = str(key).partition(".")
    bk = book()
    r = bk.get(rid)
    if r["box"] != str(d.get("id") or ""):
        raise Trouble("This remote belongs to another box.")
    rule = devicesafe.LOADS[r["load"]][1]
    a = r.get("ac")
    if a and what in ("on", "off", "temp", "mode", "fan", "swing"):
        s = dict(a["state"])
        if what in ("on", "off"):
            s["on"] = what == "on"
        else:
            s[what] = int(float(value)) if what == "temp" else str(value) in ("1", "True") if what == "swing" else str(value)
        s = ircodes.state(**s)
        code = ac_code(a["family"], s)
        if not s["on"] and what != "off":                    # a remote that is set while the unit is off must not start it
            a["state"] = s
            bk.save()
            return {"ok": True, "say": f"{r['name']}: set to {said({**s, 'on': True})}. It goes out when you press ON."}
        await send(d, code, net)
        a["state"], a["sent"] = s, bk.now()
        bk.save()
        return {"ok": True, "sure": False, "say": f"Sent to {r['name']}: {said(s)}. Infrared gives no answer, so listen for its beep."}
    b = next((b for b in r["buttons"] if b["id"] == what), None)
    if b is None:
        raise Trouble("That button is not there any more.")
    if not usable(r, b):
        raise Trouble(f"This remote is for {devicesafe.LOADS[r['load']][0]}. It can be switched off from here, but on only by hand, with somebody beside it." if rule == "off" else "BUCS never switches this.")
    bk.turn ^= 1
    await send(d, b["code"], net, bk.turn)
    if a and b["label"] in ("OFF", "ON", "POWER"):
        a["sent"] = 0.0                                      # a learned button changed it: what was sent before is no longer what it does
        bk.save()
    return {"ok": True, "sure": False, "say": SENT}


async def find(ip: str, net) -> dict | None:
    b = await look(ip, net)
    if not b or b["way"] in ("other", "esphome"):            # a plain ESPHome device with some buttons is not yet an infrared box
        return None
    return {"kind": "irbox", "name": b["name"], "model": b["name"], "sure": 1, **({"mac": b["mac"]} if b.get("mac") else {}), **({"note": LOCKED} if b.get("locked") else {})}


async def around(seconds: float = 3.0, to: str = "255.255.255.255", port: int = PORT) -> list[dict]:
    """Broadlink boxes in the own network: one hello to everybody, as their own app does it. Only after a click."""
    loop = asyncio.get_running_loop()
    tr, p = await loop.create_datagram_endpoint(_Ask, local_addr=("0.0.0.0", 0), allow_broadcast=True)
    out: dict[str, dict] = {}
    try:
        end = loop.time() + seconds
        while (left := end - loop.time()) > 0:
            tr.sendto(hello(port=tr.get_extra_info("sockname")[1]), (to, port))
            with contextlib.suppress(asyncio.TimeoutError):
                async with devdrive.limit(min(1.0, left)):
                    while True:
                        data, addr = await p.got.get()
                        who = greeted(data) if data else None
                        if who and who["type"] in RM:
                            out[addr[0]] = {"host": addr[0], "name": f"Broadlink {RM[who['type']]}", "locked": who["locked"]}
    finally:
        tr.close()
    return list(out.values())


def esp_label(path: str) -> str:
    return unquote(path).split("/")[-1].replace("_", " ")
