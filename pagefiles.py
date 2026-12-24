"""PAGE FILES · the browser keeps the page's scripts and styles until they really change.

Every script and style in the page has an address with the version in it (?v=10.1.0). Until v10.0 the browser still asked
BUCS about each of them at every opening ("changed?" · "no", eighty times, about half a second), because a file may change
without a new version: an agent or the owner edits it. Now the address also carries the file's own time (?v=10.1.0-19b2f…).
A changed file has a new address, whoever changed it, so everything else may be kept without asking.
"""
from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent / "static"
KEEP = "private, max-age=31536000, immutable"            # this address never stands for anything else
ASK = "no-cache"                                         # keep it, but ask every time whether it changed
_REF = re.compile(r"(/static/[\w./-]+)\?v=([\w.]+)")


def _stamp(path: str) -> str | None:
    if ".." in path or not path.startswith("/static/"):
        return None
    try:
        return f"{(STATIC / path[8:]).stat().st_mtime_ns // 1_000_000:x}"
    except (OSError, ValueError):
        return None


def page(name: str) -> str:
    """A page of static/ with the time of every file in that file's address."""
    def put(m: re.Match) -> str:
        t = _stamp(m[1])
        return f"{m[1]}?v={m[2]}-{t}" if t else m[0]
    return _REF.sub(put, (STATIC / name).read_text(encoding="utf-8"))


def cache_control(path: str, v: str) -> str:
    """How long a browser may keep this address: for good only if it names the file exactly as it is now."""
    t = _stamp(path) if "-" in v else None
    return KEEP if t and v.rsplit("-", 1)[1] == t else ASK
