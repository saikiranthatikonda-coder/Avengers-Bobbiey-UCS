"""Shared TLS context for every httpx client in BUCS (v9.4 performance fix).

Measured: constructing an httpx client loads the whole certifi CA bundle into a fresh SSLContext —
250–420 ms of synchronous CPU on Windows. BUCS builds short-lived clients in ~40 places, so on a
busy dashboard load several constructions in a row froze the event loop and every other request
waited (~1.2 s stalls across unrelated endpoints).

install() makes clients that ask for the default verification reuse ONE pre-built context
(same CA bundle, same checks: certificate + hostname verification stay ON). Clients that pass
their own `verify` (a path, a context, or False for vetted LAN devices) are left untouched.

listening() (v10) tells within a quarter of a second whether a program on this computer answers at a local address. Windows
takes over two seconds to refuse such a connection, and every section that asked a stopped Ollama waited for that.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import select
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit

_CTX: ssl.SSLContext | None = None
_CTX_LOCK = threading.Lock()
_INSTALLED = False


def shared_context() -> ssl.SSLContext:
    global _CTX
    with _CTX_LOCK:
        if _CTX is None:
            cafile = os.environ.get("SSL_CERT_FILE")
            capath = os.environ.get("SSL_CERT_DIR")
            if not cafile and not capath:
                try:
                    import certifi
                    cafile = certifi.where()
                except ImportError:
                    cafile = None
            _CTX = ssl.create_default_context(cafile=cafile, capath=capath)
    return _CTX


def install() -> None:
    """Patch httpx.Client / AsyncClient so the default `verify=True` uses the shared context."""
    global _INSTALLED
    if _INSTALLED:
        return
    try:
        import httpx
    except ImportError:
        return
    for cls in (httpx.Client, httpx.AsyncClient):
        orig = cls.__init__

        def __init__(self, *args, __orig=orig, **kwargs):
            if kwargs.get("verify", True) is True:
                kwargs["verify"] = shared_context()
            __orig(self, *args, **kwargs)
        cls.__init__ = __init__
    _INSTALLED = True
    # everything the first request needs is made ready beside the start, not while a page waits
    threading.Thread(target=lambda: httpx.AsyncClient(timeout=1, trust_env=False), daemon=True, name="web-client").start()


_CODES = {401: "the service wants a sign-in", 403: "the service refused the request", 404: "the service doesn't have it",
          408: "no answer in time", 429: "too many requests, the service asks to wait"}


def why(e: BaseException) -> str:
    """Why a service gave no answer, in words for the page and the agents (v10.1). The panels used to show Python's own text,
    "ConnectError: [Errno 11001] getaddrinfo failed". A sentence BUCS wrote itself is kept as it is."""
    s, kind = " ".join(str(e).split()), type(e).__name__
    code = getattr(getattr(e, "response", None), "status_code", None)
    m = re.fullmatch(r"HTTP (\d{3})", s)
    if code or m:
        n = int(code or m.group(1))
        return (_CODES.get(n) or ("the service has a problem of its own" if n >= 500 else "the service gave no usable answer")) + f" (HTTP {n})"
    if re.search(r"getaddrinfo|nodename nor servname|name or service not known|name resolution|no address associated|"
                 r"WinError 1005[01]|WinError 10065|network is unreachable|no route to host", s, re.I):
        return "not reachable (no internet connection?)"
    if "Timeout" in kind or "timed out" in s.lower():
        return "no answer in time"
    if "CERTIFICATE" in s or kind.startswith("SSL"):
        return "its security certificate could not be checked"
    if kind in ("ConnectError", "ConnectionRefusedError") or "WinError 10061" in s:
        return "not reachable"
    if kind in ("ReadError", "WriteError", "RemoteProtocolError", "ConnectionResetError", "ConnectionAbortedError"):
        return "the connection broke off"
    if kind == "JSONDecodeError":
        return "its answer could not be read"
    return s[:160] or kind


def quick_json(data):
    """An answer made of plain lists, dicts, text and numbers, written as JSON directly. FastAPI walks through every value in
    Python first, which held everything else up for 100 ms and more on the big map answers."""
    from fastapi.encoders import jsonable_encoder
    from starlette.responses import Response
    try:
        body = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError):
        body = json.dumps(jsonable_encoder(data), ensure_ascii=False, separators=(",", ":"))
    return Response(body.encode("utf-8"), media_type="application/json")


_NOBODY: dict = {}                                                # (host, port) → when nobody was there; one look serves a second


async def listening(url: str, wait: float = 0.25) -> bool:
    """False only when `url` is on this very computer and nothing listens there. Any other address is not judged: True.

    A program that listens is connected by the system itself within a millisecond, however busy it is. The answer is looked up
    after the waiting, so a moment when BUCS is busy can't turn a yes into a no."""
    u = urlsplit(url if "://" in url else "http://" + url)
    host, port = (u.hostname or "").lower(), u.port or (443 if u.scheme == "https" else 80)
    hosts = {"127.0.0.1": ["127.0.0.1"], "::1": ["::1"], "localhost": ["127.0.0.1", "::1"]}.get(host)
    if not hosts:
        return True
    if time.monotonic() - _NOBODY.get((host, port), -9.0) < 1.0:
        return False
    socks = []
    try:
        for h in hosts:
            try:
                s = socket.socket(socket.AF_INET6 if ":" in h else socket.AF_INET, socket.SOCK_STREAM)
            except OSError:
                continue                                          # no IPv6 here
            s.setblocking(False)
            s.connect_ex((h, port))
            socks.append(s)
        end, nap = time.monotonic() + wait, 0.001
        while socks:
            late = time.monotonic() > end
            _, ready, bad = select.select([], socks, socks, 0)
            for s in {*ready, *bad}:
                if s in ready and s.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR) == 0:
                    return True
                socks.remove(s)
                s.close()
            if late:
                break
            if socks:
                await asyncio.sleep(nap)
                nap = min(0.04, nap * 2)
        _NOBODY[(host, port)] = time.monotonic()
        return False
    except (ValueError, OSError):
        return True                                               # could not look: let the real request find out
    finally:
        for s in socks:
            s.close()
