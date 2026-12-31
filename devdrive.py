"""DEVICE DRIVERS (v10.9): real controls for real screens, televisions, speakers and printers.

One file per protocol (drv_*.py), all with the same shape, so that the page, the phone and the agents draw and press every device the same way:

  KINDS   {kind: {"label", "control": True, "note", "fields": [...], "icon", "pair": None | "allow" | "code"}}   fills the ADD form of devices.py
  status(d, net)            → {"online": bool|None, "detail": str, "controls": [control, …], "auth"?: False, "state"?: {…}}
  order(d, key, value, net) → {"ok": bool, "error"?: str, "say"?: str, "sure"?: bool}      sure=False: sent, but this device never confirms
  pair_start(d, net), pair_finish(d, code, net) → {"ok": bool, "error"?: str, "wait"?: str, "secrets"?: {…}}     only where KINDS says "pair"
  find(ip, net)             → {"kind", "name", "model", …fields} | None      is this address one of mine? (one short question, optional)

A control: {"key", "type": "button" | "toggle" | "slider" | "choice" | "text" | "media", "label", "value"?, "min"?, "max"?, "options"?: [[value, label], …], "group"?: "power|sound|picture|input|play|keys|more|print", "ask"?: why BUCS asks first}

Rules: a driver offers a control only when THIS device answered that it can do it. It reads back after an order where the protocol allows it, and says so where it does not.
It never shows an optimistic state, never sends a Python error text to a person, never logs or returns a secret, and talks only to the address `net` gives it."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import mimetypes
import os
import re
import secrets
import socket
import ssl
import stat
import time
from pathlib import Path

import httpx

import devices_net

TYPES = {"button", "toggle", "slider", "choice", "text", "media"}
MODULES = ("drv_dlna", "drv_cast", "drv_samsung", "drv_webos", "drv_androidtv", "drv_bravia", "drv_printer", "drv_ir")
MAX_ANSWER = 16 * 1024 * 1024
SECRETS = ("token", "password", "client_key", "psk", "cert", "cert_key", "tls_pin", "pin")


class Trouble(Exception):
    """Something a person should read. The text is shown as it is."""


class _Limit:
    """asyncio.timeout for Python 3.10, which BUCS still runs on (Mac, Linux). Ends in asyncio.TimeoutError like the original."""

    def __init__(self, seconds: float) -> None:
        self.seconds, self.over = seconds, False

    async def __aenter__(self):
        task = asyncio.current_task()

        def end():
            self.over = True
            task.cancel()
        self.timer = asyncio.get_running_loop().call_later(self.seconds, end)
        return self

    async def __aexit__(self, kind, e, tb) -> None:
        self.timer.cancel()
        if self.over and kind is asyncio.CancelledError:
            raise asyncio.TimeoutError from e


limit = getattr(asyncio, "timeout", _Limit)


async def _start_tls(r, w, context, server_side: bool = False) -> None:
    """StreamWriter.start_tls for Python 3.10, step by step as Python 3.11 does it (asyncio/streams.py)."""
    await w.drain()
    protocol, loop = w._protocol, asyncio.get_running_loop()
    new = await loop.start_tls(w.transport, protocol, context, server_side=server_side)
    w._transport = r._transport = protocol._transport = new
    protocol._stream_writer, protocol._over_ssl = w, True


async def start_tls(r, w, context, server_side: bool = False) -> None:
    """An open line becomes an encrypted one."""
    await (w.start_tls(context) if hasattr(w, "start_tls") else _start_tls(r, w, context, server_side))


def control(key: str, type_: str, label: str, value=None, **more) -> dict:
    assert type_ in TYPES, type_
    return {"key": key, "type": type_, "label": label, "value": value, **{k: v for k, v in more.items() if v is not None}}


# ── one file for one screen ───────────────────────────────────────
KEEP = 24                  # files on offer to one device at a time; the oldest goes first


def dlna_features(mime: str) -> str:
    """What the shelf can do with a file: jump to any byte (OP=01), nothing converted (CI=0). Flag bits (pictures: interactive, film and sound: streaming):
    https://raw.githubusercontent.com/StevenLooman/async_upnp_client/development/async_upnp_client/profiles/dlna.py (DlnaOrgFlags)"""
    return "DLNA.ORG_OP=01;DLNA.ORG_CI=0;DLNA.ORG_FLAGS=" + ("00F00000" if mime.startswith("image/") else "01700000") + "0" * 24


def _open(path: Path):
    """→ (the open file, what makes it this very file, its size). Looked up on the open file itself, so that nobody can swap it in between."""
    if not path.is_file():                               # a pipe would block here for ever
        raise OSError("no file")
    f = open(path, "rb")
    try:
        s = os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode):
            raise OSError("no file")
        return f, (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns), s.st_size
    except BaseException:
        f.close()
        raise


class Shelf:
    """A television fetches a picture or a film itself. BUCS listens only on this PC, so it opens a small separate door for that:
    one chosen file, under an address nobody can guess, for the one device it is meant for, for a limited time. Nothing else can be reached there.
    The door closes by itself when the last file has run out."""

    def __init__(self) -> None:
        self.items: dict[str, dict] = {}
        self.servers: dict[str, asyncio.AbstractServer] = {}
        self.open: set[asyncio.StreamWriter] = set()
        self._loop = self._timer = None

    async def put(self, data: bytes | Path, mime: str, to_ip: str, name: str = "file", minutes: float = 240) -> str:
        loop = asyncio.get_running_loop()
        if self._loop is not loop:                       # a door belongs to the loop that opened it
            self.servers, self.open, self._loop, self._timer = {}, set(), loop, None
        self.clear()
        if not re.fullmatch(r"[\w.+-]+/[\w.+-]+", mime or "", re.ASCII):
            mime = "application/octet-stream"
        who = None
        if not isinstance(data, bytes):                  # a link is followed now, and the file remembered: what lies there later under the same name does not go out
            try:
                data = await asyncio.to_thread(lambda: Path(data).resolve(strict=True))
                f, who, _ = await asyncio.to_thread(_open, data)
                f.close()
            except (OSError, ValueError, RuntimeError, TypeError):
                raise Trouble("BUCS can't find this file any more. Choose it again.") from None
        own = own_ip(to_ip)
        if own not in self.servers:
            new = await asyncio.start_server(self._serve, own, 0)
            if own in self.servers:                      # somebody else opened it in the meantime
                new.close()
            else:
                self.servers[own] = new
        key = secrets.token_urlsafe(24)
        ext = Path(name).suffix
        if not re.fullmatch(r"\.[A-Za-z0-9]{1,8}", ext):
            ext = mimetypes.guess_extension(mime) or ""
        self.items[key] = {"data": data, "who": who, "mime": mime, "to": to_ip, "until": time.time() + minutes * 60, "taken": 0}
        for k in [k for k, v in self.items.items() if v["to"] == to_ip][:-KEEP]:
            self.items.pop(k)
        self._later()
        host = f"[{own}]" if ":" in own else own
        return f"http://{host}:{self.servers[own].sockets[0].getsockname()[1]}/{key}{ext}"

    def taken(self, url: str) -> int | None:
        """How many bytes of this file the device has fetched. 0: it never came for it (often a firewall on this PC). None: not on the shelf any more."""
        it = self.items.get(self._key(url.partition("://")[2].partition("/")[2]))
        return it["taken"] if it else None

    @staticmethod
    def _key(path: str) -> str:
        return path.lstrip("/").split("?")[0].split(".")[0]

    def clear(self) -> None:
        now = time.time()
        for k in [k for k, v in self.items.items() if v["until"] <= now]:
            self.items.pop(k)

    def _later(self) -> None:
        if self._timer:
            self._timer.cancel()
        self._timer = self._loop.call_later(max(0.05, min(v["until"] for v in self.items.values()) - time.time() + 0.05), self._sweep) if self.items else None

    def _sweep(self) -> None:
        self._timer = None
        self.clear()
        if self.items:
            return self._later()
        for s in self.servers.values():
            s.close()
        self.servers.clear()

    async def close(self) -> None:
        self.items.clear()
        if self._timer:
            self._timer.cancel()
            self._timer = None
        for s in self.servers.values():
            s.close()
        self.servers.clear()
        for w in list(self.open):                        # a device that is still fetching is cut off
            w.transport.abort()

    async def _serve(self, r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        self.open.add(w)
        try:
            head = (await asyncio.wait_for(r.readuntil(b"\r\n\r\n"), 10)).decode("latin-1")
            first, *lines = head.split("\r\n")
            method, path, *_ = first.split(" ")
            hdr = {k.strip().lower(): v.strip() for k, _, v in (x.partition(":") for x in lines if ":" in x)}
            it = self.items.get(self._key(path))
            peer = (w.get_extra_info("peername") or ("",))[0]
            no = b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
            if not it or it["until"] <= time.time() or peer != it["to"] or method not in ("GET", "HEAD"):
                w.write(no)
                return
            f = None
            if isinstance(it["data"], bytes):
                size = len(it["data"])
            else:
                try:
                    f, who, size = await asyncio.to_thread(_open, it["data"])
                except OSError:                          # the file was moved or deleted meanwhile
                    w.write(no)
                    return
                if who != it["who"] or method == "HEAD":
                    f.close()
                if who != it["who"]:                     # another file has taken its place
                    w.write(no)
                    return
                f = None if f.closed else f
            a, b, code = 0, size - 1, "200 OK"
            # one range, GET only (RFC 9110, 14.2: Range on any other method is ignored); a range that makes no sense or several at once: the whole file
            rng = re.fullmatch(r"bytes=\s*([0-9]{0,18})-([0-9]{0,18})\s*", hdr.get("range", "")) if method == "GET" and size else None
            if rng and (rng[1] or rng[2]) and not (rng[1] and rng[2] and int(rng[2]) < int(rng[1])):
                a, b = (int(rng[1]), min(int(rng[2] or size), size - 1)) if rng[1] else (max(0, size - int(rng[2])), size - 1)
                if a >= size:
                    if f:
                        f.close()
                    w.write(f"HTTP/1.1 416 Range Not Satisfiable\r\nContent-Range: bytes */{size}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
                    return
                code = "206 Partial Content"
            h = [f"HTTP/1.1 {code}", f"Content-Type: {it['mime']}", f"Content-Length: {max(0, b - a + 1)}", "Accept-Ranges: bytes", "Connection: close", "Cache-Control: no-store",
                 "transferMode.dlna.org: " + ("Interactive" if it["mime"].startswith("image/") else "Streaming"), "contentFeatures.dlna.org: " + dlna_features(it["mime"])]
            if code.startswith("206"):
                h.append(f"Content-Range: bytes {a}-{b}/{size}")
            try:
                w.write(("\r\n".join(h) + "\r\n\r\n").encode("latin-1"))
                if f:
                    await asyncio.to_thread(f.seek, a)
                left = b - a + 1 if method == "GET" else 0
                while left > 0 and (chunk := await asyncio.to_thread(f.read, min(262144, left)) if f else it["data"][b + 1 - left:b + 1 - left + 262144][:left]):
                    w.write(chunk)
                    await asyncio.wait_for(w.drain(), max(1, it["until"] - time.time()))      # a paused film may wait, but not past its time
                    left -= len(chunk)
                    it["taken"] += len(chunk)
            finally:
                if f:
                    f.close()
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ValueError, OSError) as e:
            if isinstance(e, (asyncio.TimeoutError, TimeoutError)):
                w.transport.abort()
        finally:
            self.open.discard(w)
            with contextlib.suppress(Exception):
                w.close()


def own_ip(to_ip: str) -> str:
    """The address of this PC that faces that device (no packet is sent)."""
    fam = socket.AF_INET6 if ":" in to_ip else socket.AF_INET
    with socket.socket(fam, socket.SOCK_DGRAM) as s:
        s.connect((to_ip, 9))
        return s.getsockname()[0]


@functools.lru_cache(1)
def _plain_tls() -> ssl.SSLContext:
    return Net.tls_own_cert()


@functools.lru_cache(1)
def _public_tls() -> ssl.SSLContext:
    return httpx.create_ssl_context()


# ── the network, as a driver may use it ───────────────────────────
class Net:
    """Everything goes to the one address that was checked to be in the own network."""

    def __init__(self, transport=None) -> None:
        self.shelf, self.transport = Shelf(), transport

    async def ip(self, d: dict) -> str:
        """The device's checked address. Refuses anything outside the own network."""
        try:
            return await asyncio.to_thread(devices_net.vet_host, str(d.get("host") or ""))
        except ValueError as e:
            raise Trouble("This device has no address yet. Add its IP address under EDIT." if "required" in str(e) else
                          "This address is not in your own network, so BUCS does not send orders there. Check it under EDIT." if "private-LAN" in str(e) else
                          "BUCS can't find this address in your network. Check it under EDIT and see that the device is switched on.") from None

    async def http(self, method: str, url: str, *, timeout: float = 5.0, verify: bool = True, **kw) -> httpx.Response:
        if verify is True or verify is False:            # httpx would read the whole list of authorities for every single request (0.2 s in which the dashboard stands still)
            verify = _plain_tls() if not verify or url[:5].lower() == "http:" else await asyncio.to_thread(_public_tls)
        async with httpx.AsyncClient(timeout=timeout, trust_env=False, follow_redirects=False, verify=verify, transport=self.transport) as c, c.stream(method, url, **kw) as r:
            body = bytearray()
            async for part in r.aiter_bytes():
                body += part
                if len(body) > MAX_ANSWER:               # a broken or hostile device must not fill the memory of this PC
                    raise Trouble("The device sent far more than BUCS expected, so BUCS stopped reading.")
            return httpx.Response(r.status_code, headers=[(k, v) for k, v in r.headers.multi_items() if k.lower() not in ("content-encoding", "transfer-encoding", "content-length")],
                                  content=bytes(body), request=r.request, extensions=r.extensions)

    async def tcp(self, ip: str, port: int, tls: ssl.SSLContext | None = None, timeout: float = 4.0):
        return await asyncio.wait_for(asyncio.open_connection(ip, port, ssl=tls, **({"server_hostname": ip} if tls else {})), timeout)

    @staticmethod
    def tls_own_cert(certfile: str | None = None, keyfile: str | None = None) -> ssl.SSLContext:
        """For devices that made their own certificate: nobody signs those. The driver remembers its fingerprint at pairing (tls_pin) and compares it."""
        c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        c.check_hostname, c.verify_mode = False, ssl.CERT_NONE
        if certfile:
            c.load_cert_chain(certfile, keyfile)
        return c

    async def wake(self, mac: str) -> None:
        """Wake-on-LAN: six times FF, then the address sixteen times. Nobody answers it, so the caller looks again afterwards."""
        try:
            m = bytes.fromhex(re.sub(r"[:.\s-]", "", str(mac or "")))
        except ValueError:
            m = b""
        if len(m) != 6:
            raise Trouble("BUCS does not know this device's network address (MAC), so it can't wake it. Switch it on once by hand.")
        def send():
            for own in devices_net.local_ipv4() or [""]:
                with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    s.bind((own, 0))
                    for port in (9, 7):
                        s.sendto(b"\xff" * 6 + m * 16, ("255.255.255.255", port))
        await asyncio.to_thread(send)


NET = Net()
DRIVERS: dict[str, object] = {}
KINDS: dict[str, dict] = {}


def load() -> None:
    import importlib
    for name in MODULES:
        try:
            m = importlib.import_module(name)
        except ModuleNotFoundError as e:
            if e.name != name:
                print(f"[devices] {name} is left out: {e.name} is not installed")
            continue
        except Exception as e:      # noqa: BLE001 - one broken driver must not take the other devices with it
            print(f"[devices] {name} is left out: {type(e).__name__}")
            continue
        for k, a in m.KINDS.items():
            DRIVERS[k], KINDS[k] = m, a


def plain(e: BaseException, name: str = "The device") -> str:
    """A fault in words for a person."""
    if isinstance(e, Trouble):
        return str(e)
    if isinstance(e, (asyncio.TimeoutError, TimeoutError, httpx.TimeoutException)):
        return f"{name} did not answer in time. Is it switched on and in the same network?"
    if isinstance(e, (httpx.RemoteProtocolError, httpx.DecodingError)):
        return f"{name} broke off or gave an answer BUCS can't read. Try it once more."
    if isinstance(e, ssl.SSLError):
        return f"{name} answered, but no secure connection came about."
    if isinstance(e, (OSError, httpx.HTTPError)):
        return f"{name} can't be reached. Is it switched on and in the same network?"
    return f"{name} gave an answer BUCS can't read."


async def status(d: dict, net: Net | None = None) -> dict:
    try:
        return await asyncio.wait_for(DRIVERS[d["kind"]].status(d, net or NET), 12)
    except Exception as e:      # noqa: BLE001 - whatever a device sends, the list must stay up
        return {"online": False if isinstance(e, (OSError, asyncio.TimeoutError, httpx.HTTPError)) and not isinstance(e, (ssl.SSLError, httpx.RemoteProtocolError, httpx.DecodingError)) else None, "detail": plain(e, d.get("name") or "The device"), "controls": []}


async def order(d: dict, key: str, value=None, net: Net | None = None) -> dict:
    try:
        return await asyncio.wait_for(DRIVERS[d["kind"]].order(d, key, value, net or NET), 45)
    except Exception as e:      # noqa: BLE001
        return {"ok": False, "error": plain(e, d.get("name") or "The device")}


async def identify(ip: str, net: Net | None = None) -> dict | None:
    """What is at this address, really? Every driver asks its own short question; the first that knows the device wins, in the order of MODULES."""
    mods = [m for m in dict.fromkeys(DRIVERS.values()) if hasattr(m, "find")]
    async def one(m):
        try:
            return await asyncio.wait_for(m.find(ip, net or NET), 6)
        except Exception:      # noqa: BLE001 - "not mine" has many shapes
            return None
    found = [f for f in await asyncio.gather(*(one(m) for m in mods)) if f]
    return max(found, key=lambda f: f.get("sure", 1), default=None)
