"""What links.py and links_more.py share: how a service is described, and the few helpers every one of them needs."""

from __future__ import annotations

import base64
import re
from datetime import datetime
from urllib.parse import urlparse

URL = re.compile(r"^https?://[^\s\"'<>\\]+$", re.I)


class Bad(Exception):
    """Said to the operator as it is."""


def _ts(s) -> float | None:
    if isinstance(s, (int, float)):
        return float(s) / (1000 if s > 1e11 else 1)
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        from email.utils import parsedate_to_datetime
        try:
            return parsedate_to_datetime(str(s)).timestamp()
        except (TypeError, ValueError, IndexError):
            return None


def item(iid, kind, title, who="", ts=None, url="", unread=True) -> dict:
    return {"id": str(iid)[:200], "kind": str(kind)[:30], "title": re.sub(r"\s+", " ", str(title or "")).strip()[:200], "who": str(who or "")[:80], "ts": _ts(ts) if ts is not None else None,
            "url": url if URL.match(str(url or "")) else "", "unread": bool(unread)}


def base(c) -> str:
    u = str(c.get("url") or "").strip().rstrip("/")
    if not URL.match(u) or urlparse(u).username:
        raise Bad("the address must start with http:// or https://")
    return u


def host_is(c, *ends) -> str:
    u = base(c)
    p = urlparse(u)
    if p.scheme != "https" or not any((p.hostname or "") == e or (p.hostname or "").endswith("." + e) for e in ends):
        raise Bad(f"that is not an address of this service (it ends in {' or '.join(ends)})")
    return u


def bearer(k):
    return {"Authorization": f"Bearer {k}"}


def basic(a, b):
    return {"Authorization": "Basic " + base64.b64encode(f"{a}:{b}".encode()).decode()}


def hook(*ends, body=lambda t, x, u: {"text": "\n".join(y for y in (t, x, u) if y)[:3500]}, code=False):
    """A service that gives you an address; whoever posts to it writes into your channel. code: it says "no" inside a friendly 200 (DingTalk, WeCom, Lark)."""
    async def check(q, c):
        u = host_is(c, *ends) if ends else base(c)
        return urlparse(u).hostname

    async def send(q, c, title, text, url):
        r = await q("POST", host_is(c, *ends) if ends else base(c), json=body(title, text, url))
        if code and isinstance(r, dict) and any(isinstance(r.get(k), int) and r[k] for k in ("errcode", "code", "StatusCode")):
            raise Bad("it refused the message: " + str(r.get("errmsg") or r.get("msg") or "no reason given")[:120])
    return {"check": check, "send": send, "fields": [("url", "Webhook address", 1, "https://…")]}


json_hook = lambda t, x, u: {"source": "BUCS", "title": t, "text": x, "url": u, "time": datetime.now().astimezone().isoformat(timespec="seconds")}


def S(key, name, group, reads, fields, where, **fn):
    return {"key": key, "name": name, "group": group, "reads": reads, "fields": fields, "where": where, **fn}
