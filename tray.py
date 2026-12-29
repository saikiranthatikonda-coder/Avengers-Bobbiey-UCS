"""CONTINUE THERE (v10.8): a page, a text, a section, a photo or a file goes from the phone to the PC, or from the PC to a phone.

GET  /api/tray                 what waits for the device that asks, and only for that one
POST /api/tray                 {"to": "pc" | <phone id>, "kind": "page" | "text" | "section", …}
POST /api/tray/file            the file itself as the body; X-To and X-Name in the head
GET  /api/tray/{id}/file       taken by the device it was sent to
POST /api/tray/{id}/drop       away with it

The list is kept in memory for 24 hours. The live line only says "look": no name, no text, no address. BUCS never opens or starts a file that it received.
A text is only shown and can be copied: it is never read as an order, whatever it says. A link is https and leads to the open internet, never to this PC or the router.
"""
from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import os
import re
import secrets
import shutil
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

import nethttp
import rights

DIR = Path(__file__).parent / ".update" / "tray"
KEEP_S, MOST, ONE_MB, ALL_MB, TEXT, IDLE_S, CHECK = 86400, 40, 100, 500, 20000, 60, 5 * 1024 * 1024
# these can only be looked at. Anything else gets ".file" behind its name, so that a double click starts nothing and Windows Explorer reads nothing from it
SAFE = set("jpg jpeg png gif webp heic heif avif bmp tif tiff svgz mp4 mov mkv webm avi 3gp m4v mp3 m4a wav ogg opus flac aac amr pdf txt md csv json log docx xlsx pptx odt ods odp rtf epub zip 7z vcf ics".split())
KEYS = re.compile(r"(?:^|\.)env(?:\.|$)|\.(?:pem|key|pfx|p12|kdbx|jks|keystore|ppk)$|^id_(?:rsa|ed25519|ecdsa|dsa)|^(?:credentials|token|auth)\.json$", re.I)
DEVICE = re.compile(r"^(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|$)", re.I)


def clean(name: str) -> str:
    """A name that is only a name: no folders, no letters that Windows reads as something else."""
    n = re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]", "", str(name or "")).replace("\\", "/").split("/")[-1]
    n = re.sub(r'[<>:"|?*]', "_", n).strip(" .") or "file"
    stem, dot, ext = n.rpartition(".")
    if not dot:
        stem, ext = n, ""
    if DEVICE.match(n):
        stem = "_" + stem
    ext = ext if re.fullmatch(r"[A-Za-z0-9]{1,8}", ext) else ""
    n = stem[:90].strip(" .") + (("." + ext) if ext else "")
    return n if ext.lower() in SAFE else n + ".file"


def link(url: str) -> str:
    """The address when it may be sent, else ""."""
    u = str(url or "").strip()
    try:
        s = urlsplit(u)
        host, port = (s.hostname or "").rstrip(".").lower(), s.port
    except ValueError:
        return ""
    if s.scheme != "https" or not host or s.username or s.password or port not in (None, 443) or len(u) > 2000 or re.search(r"[\s\x00-\x1f\\]", u):
        return ""
    try:
        if not ipaddress.ip_address(host).is_global:
            return ""
    except ValueError:
        if "." not in host or host.endswith((".local", ".localhost", ".lan", ".home", ".internal", ".ts.net", ".arpa")) or not re.fullmatch(r"[a-z][a-z0-9-]+", host.rsplit(".", 1)[-1]):
            return ""
    return u


class Tray:
    def __init__(self, state: dict, folder: Path | None = None, downloads: Path | None = None, now=time.time) -> None:
        self.state, self.dir, self.now = state, folder or DIR, now
        self.saves = downloads or Path(os.environ.get("BUCS_RECEIVED") or Path.home() / "Downloads" / "BUCS")      # the variable is for tests
        self.items: list[dict] = []
        self.runs: dict[str, int] = {}
        try:                                                     # the list was in memory: what is left on the disk belongs to nobody
            for p in self.dir.iterdir():
                if p.is_file():
                    p.unlink()
        except OSError:
            pass

    def tidy(self) -> None:
        old = [x for x in self.items if self.now() - x["ts"] > KEEP_S]
        for to in {x["to"] for x in self.items}:                   # each device has its own number: traffic to one never pushes out what waits for another
            mine = [x for x in self.items if x["to"] == to]
            old += mine[:max(0, len(mine) - MOST)]
        for x in old:
            self.drop(x)

    def drop(self, x: dict) -> None:
        if x in self.items:
            self.items.remove(x)
        if x.get("path"):
            try:
                Path(x["path"]).unlink()
            except OSError:
                pass

    def of(self, me: str) -> list[dict]:
        self.tidy()
        return [{k: v for k, v in x.items() if k not in ("path", "to")} for x in self.items[::-1] if x["to"] == me]

    def one(self, i: str, me: str) -> dict | None:
        self.tidy()
        return next((x for x in self.items if x["id"] == i and x["to"] == me), None)

    def add(self, to: str, frm: str, **kw) -> dict:
        x = {"id": secrets.token_hex(8), "to": to, "from": frm, "ts": self.now(), **kw}
        self.items.append(x)
        self.tidy()
        return x

    def used(self) -> int:
        return sum(x.get("size") or 0 for x in self.items if x.get("path"))

    def place(self, name: str) -> Path:
        """A new name in the folder for received files. What is there already is never touched."""
        self.saves.mkdir(parents=True, exist_ok=True)
        stem, _, ext = name.rpartition(".")
        for n in range(1, 1000):
            p = self.saves / (name if n == 1 else f"{stem} ({n}).{ext}")
            try:
                p.open("xb").close()                               # taken at once: two files of one name can't meet
                return p
            except FileExistsError:
                continue
        raise OSError("too many files of that name")

    async def take_in(self, body, name: str, to: str, frm: str, who: str, may) -> dict:
        """The file as it arrives, piece by piece, written outside the event loop. Broken off, too big or no longer allowed: nothing stays."""
        if KEYS.search(name):
            return {"ok": False, "error": "Keys and password files are not sent."}
        if self.runs.get(who, 0) >= 2:
            return {"ok": False, "error": "Two files are on their way already. Wait for one of them."}
        self.runs[who] = self.runs.get(who, 0) + 1
        self.dir.mkdir(parents=True, exist_ok=True)
        name = clean(name)
        part, size, h, buf, seen, out = self.dir / (secrets.token_hex(8) + ".part"), 0, hashlib.sha256(), bytearray(), 0, None
        try:
            out = await asyncio.to_thread(open, part, "wb")

            def put(b: bytes):
                h.update(b)
                out.write(b)
            it = body.__aiter__()
            while True:
                try:
                    piece = await asyncio.wait_for(it.__anext__(), IDLE_S)
                except StopAsyncIteration:
                    break
                size += len(piece)
                buf += piece
                if size > ONE_MB * 1024 * 1024:
                    return {"ok": False, "error": f"A file may have at most {ONE_MB} MB."}
                if to != "pc" and self.used() + size > ALL_MB * 1024 * 1024:
                    return {"ok": False, "error": "Too much is waiting already. Take or drop some of it first."}
                if size - seen > CHECK:
                    seen = size
                    if not may() or (await asyncio.to_thread(shutil.disk_usage, self.dir)).free < 500 * 1024 * 1024:
                        return {"ok": False, "error": "It was stopped: this device may no longer send, or the PC's disk is nearly full."}
                if len(buf) >= 1024 * 1024:
                    await asyncio.to_thread(put, bytes(buf))
                    buf.clear()
            if buf:
                await asyncio.to_thread(put, bytes(buf))
            await asyncio.to_thread(out.close)
            if not size:
                return {"ok": False, "error": "That file is empty."}
            if not may():
                return {"ok": False, "error": "This device may no longer send."}
            if to == "pc":
                def save():
                    p = self.place(name)
                    try:
                        try:
                            os.replace(part, p)
                        except OSError:                             # Downloads is on another drive
                            shutil.copyfile(part, p)
                    except BaseException:                           # a full disk leaves no half file under a good name
                        p.unlink(missing_ok=True)
                        raise
                    if os.name == "nt":                          # as for a download: Windows warns before it is used
                        try:
                            with open(f"{p}:Zone.Identifier", "w", encoding="ascii") as z:
                                z.write("[ZoneTransfer]\r\nZoneId=3\r\n")
                        except OSError:
                            pass
                    return p.name
                got = await asyncio.to_thread(save)
                x = self.add(to, frm, kind="file", name=got, size=size, saved=True)
            else:
                keep = part.with_suffix(".bin")
                os.replace(part, keep)
                x = self.add(to, frm, kind="file", name=name, size=size, sha256=h.hexdigest(), path=str(keep))
            return {"ok": True, "id": x["id"], "name": x["name"], "saved": bool(x.get("saved"))}
        except asyncio.TimeoutError:
            return {"ok": False, "error": "Nothing came for a minute. Try again."}
        except OSError:
            return {"ok": False, "error": "The PC could not write it to its disk."}
        finally:
            self.runs[who] -= 1
            if out is not None and not out.closed:
                out.close()
            try:
                part.unlink()
            except OSError:
                pass


def get(state: dict) -> Tray:
    if "tray" not in state:
        state["tray"] = Tray(state)
    return state["tray"]


class Send(BaseModel):
    to: str = Field("pc", max_length=40)
    kind: str = "text"
    text: str = Field("", max_length=TEXT)
    title: str = Field("", max_length=200)
    url: str = Field("", max_length=2000)
    go: str = Field("", max_length=40)
    open: bool = False                       # a page: open it there at once


def build_router(ctx) -> APIRouter:
    r, st, auth = APIRouter(), ctx["state"], ctx["auth"]
    get(st)

    def me() -> str:
        return rights.origin()["id"] or "pc"

    def name() -> str:
        return rights.origin()["name"] or "THIS PC"

    def full(request: Request) -> bool:
        return bool((ctx.get("hands") or ctx["host_only"])(request) and ctx["commander"]())

    def there(to: str) -> str:
        """The name of the device it goes to, or ""."""
        return "THIS PC" if to == "pc" else next((p["name"] for p in auth.phone_list() if p["id"] == to), "")

    async def look(to: str) -> None:
        await st["hub"].broadcast({"type": "tray", "to": to})

    async def send(d: dict, frm: str) -> dict:
        """Also for the spoken order (intents.i_tray)."""
        t, to = get(st), d["to"]
        whom = there(to)
        if not whom:
            return {"ok": False, "error": "that device is not connected with BUCS"}
        kw = {"kind": d["kind"]}
        if d["kind"] == "page":
            u = link(d.get("url", ""))
            if not u:
                return {"ok": False, "error": "Only secure pages (https) from the open internet can be sent."}
            kw.update(url=u, host=urlsplit(u).hostname, title=d.get("title") or urlsplit(u).hostname)
        elif d["kind"] == "text":
            if not d.get("text", "").strip():
                return {"ok": False, "error": "there is nothing to send"}
            kw.update(text=d["text"])
        elif d["kind"] == "section":
            import mobilesections
            if d.get("go") not in mobilesections.BY:
                return {"ok": False, "error": "no such section"}
            kw.update(go=d["go"], title=mobilesections.BY[d["go"]][0])
        else:
            return {"ok": False, "error": "page, text or section"}
        x = t.add(to, frm, **kw)
        await ctx["audit"]("tray.send", f"{d['kind']} from {frm} to {whom}" + (f" · {kw['host']}" if "host" in kw else ""))
        await look(to)
        return {"ok": True, "id": x["id"], "to": whom}
    st["tray_send"] = send

    @r.get("/api/tray")
    async def ls():
        return nethttp.quick_json({"ok": True, "items": get(st).of(me()), "full": rights.origin()["full"],
                                   "to": ([{"id": "pc", "name": "THE PC"}] if me() != "pc" else []) + [{"id": p["id"], "name": p["name"]} for p in auth.phone_list() if p["id"] != me()] if rights.origin()["full"] else []})

    @r.post("/api/tray")
    async def post(req: Send, request: Request):
        if not full(request):
            return JSONResponse({"ok": False, "error": rights.CONTROL, "needs": "control"}, status_code=403)
        d = await send(req.model_dump(), name())
        if d["ok"] and req.to == "pc" and req.open:                # the phone showed the address and its owner pressed: that is the press
            if req.kind == "page":
                import browser
                res = await asyncio.to_thread(browser.open_url, link(req.url), False, False)
                d["opened"] = bool(res.get("opened"))
            elif req.kind == "section":
                await st["hub"].broadcast({"type": "dash-cmd", "target": req.go})
                d["opened"] = True
            if d.get("opened") and (x := get(st).one(d["id"], "pc")):
                get(st).drop(x)
                await look("pc")
        return d

    @r.post("/api/tray/file")
    async def file_in(request: Request):
        to = request.headers.get("x-to", "pc")
        if not full(request):
            return JSONResponse({"ok": False, "error": rights.CONTROL, "needs": "control"}, status_code=403)
        if not there(to):
            return {"ok": False, "error": "that device is not connected with BUCS"}
        size = request.headers.get("content-length", "")
        if size.isdigit() and int(size) > ONE_MB * 1024 * 1024:
            return JSONResponse({"ok": False, "error": f"A file may have at most {ONE_MB} MB."}, status_code=413)
        d = await get(st).take_in(request.stream(), unquote(request.headers.get("x-name", ""))[:300], to, name(), me(), lambda: full(request) and bool(there(to)))
        if d["ok"]:
            await ctx["audit"]("tray.file", f"a file from {name()} to {there(to)}")
            await look(to)
        return d

    @r.get("/api/tray/{i}/file")
    async def file_out(i: str):
        x = get(st).one(i, me())
        if x is None or not x.get("path"):
            return JSONResponse({"ok": False, "error": "it is no longer there"}, status_code=404)
        return FileResponse(x["path"], filename=x["name"], media_type="application/octet-stream", headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})

    @r.post("/api/tray/{i}/drop")
    async def drop(i: str):
        x = get(st).one(i, me())
        if x is not None:
            get(st).drop(x)
            await look(me())
        return {"ok": x is not None}
    return r
