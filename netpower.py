"""OPEN TO MY NETWORK · one press (v11.2). Televisions, nodes and phones without Tailscale reach BUCS only when it also answers in the local network.

Until now that meant JARVIS_HOST=0.0.0.0 in the settings file and a restart. The switch opens the same BUCS on the addresses this computer has in its own
network, at once, and closes it again. The security perimeter (main.py) stays exactly the same: whoever comes over the network sees a sign-in page, and
without an access password or a phone let in at this PC gets nothing.

Only on the computer itself, only by the commander, and the choice is remembered.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import socket
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import devices_link

FILE = Path(__file__).parent / ".update" / "netpower.json"
LOCAL = ("127.0.0.1", "localhost", "::1", "")
_ONE: list = []
LOOK_S = 20                                                      # a laptop moves to another Wi-Fi: its address changes


def addresses() -> list[str]:
    from devices_net import local_ipv4
    return list(dict.fromkeys(local_ipv4()))[:6]


class Net:
    def __init__(self, state: dict, app=None, file: Path = None, ips=addresses, port: int | None = None) -> None:
        self.state, self.app, self.file, self.ips, self.port = state, app, file or FILE, ips, port
        self.fixed = os.getenv("JARVIS_HOST", "127.0.0.1") not in LOCAL          # the settings file opened it already
        self.open: dict[str, tuple] = {}                         # address -> (server, task)
        self.task, self.err = None, ""

    def wanted(self) -> bool:
        try:
            return json.loads(self.file.read_text(encoding="utf-8")).get("on") is True
        except (OSError, ValueError, AttributeError):
            return False

    def keep(self, on: bool) -> None:
        with contextlib.suppress(OSError):
            self.file.parent.mkdir(exist_ok=True)
            self.file.write_text(json.dumps({"on": on}), encoding="utf-8")

    def my_port(self) -> int:
        return int(self.port or self.state.get("talk_port") or devices_link.PORT)

    def view(self) -> dict:
        ips = self.ips() if self.fixed else sorted(self.open)
        on = self.fixed or self.task is not None
        auth = self.state.get("auth")
        locked = bool(getattr(auth, "password_set", False))
        line = ("Only this computer reaches BUCS." if not on else self.err or "No network is connected. BUCS opens as soon as there is one." if not ips
                else "Open to devices in your network. " + ("They sign in with your access password." if locked else "They see the sign-in page; nobody gets further until you set an access password or let a phone in."))
        return {"ok": True, "on": on, "fixed": self.fixed, "password": locked, "urls": [f"http://{i}:{self.my_port()}" for i in ips], "line": line}

    async def _serve(self, ip: str) -> None:
        import uvicorn

        class Quiet(uvicorn.Server):
            @contextlib.contextmanager
            def capture_signals(self):                           # stopping belongs to the main server
                yield
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if os.name != "nt":
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            else:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            s.bind((ip, self.my_port()))
        except OSError as e:
            s.close()
            self.err = f"Another program already uses port {self.my_port()} there." if e.errno in (48, 98, 10048, 10013) else "The network did not let BUCS in."
            return
        srv = Quiet(uvicorn.Config(self.app, lifespan="off", log_level="warning", access_log=False, server_header=False))
        self.open[ip] = (srv, asyncio.create_task(srv.serve(sockets=[s])))
        for _ in range(200):                                     # "open" is said only when it is
            if srv.started or self.open[ip][1].done():
                break
            await asyncio.sleep(0.01)
        self.err = ""

    async def _shut(self, ip: str) -> None:
        srv, t = self.open.pop(ip)
        srv.should_exit = True
        await asyncio.wait([t], timeout=2)
        if not t.done():
            srv.force_exit = True
            await asyncio.wait([t], timeout=2)

    async def look(self) -> None:
        """Open where there is an address, close where there is none any more."""
        have = await asyncio.to_thread(self.ips)
        for ip in [i for i in self.open if i not in have or self.open[i][1].done()]:
            await self._shut(ip)
        for ip in have:
            if ip not in self.open:
                await self._serve(ip)

    async def _watch(self) -> None:
        while True:
            await asyncio.sleep(LOOK_S)
            with contextlib.suppress(OSError):
                await self.look()

    async def on(self) -> dict:
        if not self.fixed and self.task is None:
            await self.look()
            self.task = asyncio.create_task(self._watch())
            devices_link.BIND = os.environ["JARVIS_HOST"] = "0.0.0.0"            # what every panel reads to know whether others can reach BUCS
        self.keep(True)
        return self.view()

    async def off(self, forget: bool = True) -> dict:
        if forget:
            self.keep(False)
        if self.task is not None:
            self.task.cancel()
            self.task = None
            for ip in list(self.open):
                await self._shut(ip)
            devices_link.BIND = os.environ["JARVIS_HOST"] = "127.0.0.1"
        return self.view()


class Switch(BaseModel):
    on: bool


def _net(ctx) -> Net:
    st = ctx["state"]
    if "netpower" not in st:
        st["netpower"] = Net(st, ctx.get("app"))
        _ONE[:] = [st["netpower"]]
    return st["netpower"]


def build_router(ctx) -> APIRouter:
    r, n = APIRouter(), _net(ctx)

    @r.get("/api/network/open")
    async def np_get(request: Request):
        if not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "only at the computer BUCS runs on"}, status_code=403)
        return await asyncio.to_thread(n.view)

    @r.post("/api/network/open")
    async def np_set(s: Switch, request: Request):
        if not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "BUCS is opened to a network only at the computer it runs on."}, status_code=403)
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "Observer role: only the commander opens BUCS to the network."}, status_code=403)
        if n.fixed and not s.on:
            return {**n.view(), "ok": False, "error": "The settings file of BUCS opens it (JARVIS_HOST). Change it there."}
        d = await (n.on() if s.on else n.off())
        await ctx["audit"]("network.open", "open to the local network" if s.on else "this computer only")
        await ctx["state"]["hub"].broadcast({"type": "net-power", **d})
        return d

    return r


async def start(ctx) -> None:
    n = _net(ctx)
    if n.wanted() and not n.fixed:
        await n.on()


async def stop() -> None:
    if _ONE:
        await _ONE[0].off(forget=False)
