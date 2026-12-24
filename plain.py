"""PLAIN WORDS · v10.1: how BUCS says things, on the page and aloud.

why(error)        why a service gave no answer. The panels used to show Python's own text: "ConnectError: [Errno 11001] getaddrinfo failed".
many(3, "alert")  "1 alert", "3 alerts". BUCS reads its texts aloud, and "one open incident s" is no sentence.
"""
from __future__ import annotations

import re


def many(n, word: str, words: str | None = None) -> str:
    return f"{n} {word if n == 1 else words or word + 's'}"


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
    if kind in ("JSONDecodeError", "KeyError", "IndexError", "TypeError", "AttributeError", "UnicodeDecodeError"):
        return "its answer could not be read"                      # it answered, but not in the form it promises
    return s[:160] or kind
