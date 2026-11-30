"""Shared TLS context for every httpx client in BUCS (v9.4 performance fix).

Measured: constructing an httpx client loads the whole certifi CA bundle into a fresh SSLContext —
250–420 ms of synchronous CPU on Windows. BUCS builds short-lived clients in ~40 places, so on a
busy dashboard load several constructions in a row froze the event loop and every other request
waited (~1.2 s stalls across unrelated endpoints).

install() makes clients that ask for the default verification reuse ONE pre-built context
(same CA bundle, same checks: certificate + hostname verification stay ON). Clients that pass
their own `verify` (a path, a context, or False for vetted LAN devices) are left untouched.
"""

from __future__ import annotations

import os
import ssl

_CTX: ssl.SSLContext | None = None
_INSTALLED = False


def shared_context() -> ssl.SSLContext:
    global _CTX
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
