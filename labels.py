"""LABELS (v11): a sticker makes any object connectable, also one without a plug, a battery or a chip.

A label is an address of this PC with a short code behind the #:  https://<this PC>/label#K7MP2WQX4D
Printed as a QR code it opens with the phone's own camera; written to an NFC tag it opens with a tap. The part behind the # never reaches a server's log.

A label OPENS A CARD AND DOES NOTHING ELSE. No code switches, unlocks or starts anything by being read, and a card of something risky has no button at all.
The page asks for the same sign-in as the rest of BUCS: a stranger who scans the sticker sees the sign-in page.

NFC sizes: an NDEF record with an address costs 1 byte per letter after the shortened beginning, plus 7 bytes around it (NFC Forum URI record type); the usual tags
hold 144 (NTAG213), 504 (NTAG215) and 888 bytes (NTAG216): https://www.nxp.com/docs/en/data-sheet/NTAG213_215_216.pdf"""

from __future__ import annotations

import datetime as dt
import re
import secrets
from urllib.parse import urlsplit

import devicesafe
import plain
import qr

LETTERS = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"         # none that look like another one
LENGTH = 10                                          # 31^10: nobody guesses one
CODE = re.compile(rf"^[{LETTERS}]{{{LENGTH}}}$")
TAGS = ((144, "every NFC tag, also the smallest (NTAG213)"), (504, "a tag of 504 bytes (NTAG215) or more"), (888, "only the largest tag (NTAG216)"))
SOON = 14                                            # days
STEADY = "The label holds the encrypted address of this PC, which stays the same."
MOVES = "This is the address of this PC in the Wi-Fi. It is not encrypted, and it can change when the router gives out new numbers; then the labels have to be printed again. Tailscale gives a lasting address: MOBILE COMMAND shows how."
NONE = "A phone can't reach this PC yet, so a label would open nothing. Connect your phone in MOBILE COMMAND first."


def new_code(taken=()) -> str:
    while (c := "".join(secrets.choice(LETTERS) for _ in range(LENGTH))) in taken:
        pass
    return c


def clean_code(text) -> str:
    """A code as somebody scanned or typed it, or "" when it is none."""
    s = re.sub(r"[^0-9A-Z]", "", str(text or "").rpartition("#")[2].upper())
    return s if CODE.match(s) else ""


def spoken(code: str) -> str:
    return f"{code[:5]} {code[5:]}"


def base(links: list[dict]) -> tuple[str, str]:
    """The best address of this PC for a sticker, from MOBILE COMMAND's list → (address without a path, what to know about it)."""
    for want in (True, False):
        for x in links or []:
            u = urlsplit(str(x.get("url") or ""))
            if bool(x.get("secure")) is want and u.scheme in ("https", "http") and u.netloc:
                return f"{u.scheme}://{u.netloc}", STEADY if want else MOVES
    return "", NONE


def address(where: str, code: str) -> str:
    return f"{where}/label#{code}" if where else ""


def tag(url: str) -> dict:
    """How large the address is on an NFC tag, and which tag has room for it."""
    short = next((p for p in ("https://www.", "http://www.", "https://", "http://") if url.startswith(p)), "")
    n = len(url[len(short):].encode()) + 7
    return {"bytes": n, "fits": next((t for size, t in TAGS if n <= size), "")}


def label(thing: dict, where: str) -> dict:
    url = address(where, thing["label"])
    return {"id": thing["id"], "name": thing["name"], "place": thing.get("place", ""), "code": spoken(thing["label"]), "url": url, "qr": qr.svg(url) if url else None, "nfc": tag(url) if url else None}


# ═══ dates ═══
def date(text) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(text or "")[:10])
    except ValueError:
        return None


def said_date(d: dt.date) -> str:
    return f"{d.day} {d:%B %Y}"


def due(job: dict, today: dt.date) -> dict:
    """A chore → when it is due and how that is said."""
    last, every = date(job.get("last")), int(job.get("every") or 0)
    nxt = date(job.get("next")) or (last + dt.timedelta(days=every) if last and every else None)
    if nxt is None:
        return {"next": None, "days": None, "state": "none" if last or not every else "due", "says": f"last done {ago(last, today)}" if last else "never done yet" if every else "no date yet"}
    n = (nxt - today).days
    return {"next": nxt.isoformat(), "days": n, "state": "late" if n < 0 else "due" if n == 0 else "soon" if n <= min(SOON, max(1, every // 4 or SOON)) else "ok",
            "says": "due today" if n == 0 else f"due since {plain.many(-n, 'day')}" if n < 0 else "due tomorrow" if n == 1 else f"due in {plain.many(n, 'day')}"}


def ago(d: dt.date | None, today: dt.date) -> str:
    if d is None:
        return "never"
    n = (today - d).days
    return "today" if n == 0 else "yesterday" if n == 1 else f"{plain.many(n, 'day')} ago" if 0 < n < 60 else said_date(d)


def warranty(thing: dict, today: dt.date) -> dict | None:
    d = date(thing.get("warranty"))
    if d is None:
        return None
    n = (d - today).days
    return {"until": d.isoformat(), "days": n, "state": "over" if n < 0 else "soon" if n <= 30 else "ok", "says": f"ended on {said_date(d)}" if n < 0 else f"ends today" if n == 0 else f"until {said_date(d)}" + (f", {plain.many(n, 'day')} left" if n <= 60 else "")}


def what(thing: dict) -> str:
    load = thing.get("load") or "other"
    return devicesafe.LOADS[load][0] if load != "other" and load in devicesafe.LOADS else f"{thing['meter']['kind']} meter" if (thing.get("meter") or {}).get("kind") in ("electricity", "water", "gas") else "a thing at home"


def risky(thing: dict) -> str | None:
    """Why the card of this thing has no switch, or None."""
    rule = devicesafe.LOADS.get(thing.get("load") or "other", devicesafe.LOADS["other"])[1]
    return None if rule == "free" and thing.get("load") else f"This is {what(thing)}, so its card only shows and notes. A label never switches it."


def card(thing: dict, today: dt.date, full: bool = True) -> dict:
    """What a phone sees after the scan. Nothing about power or about when somebody is at home. Notes only for the commander (full): people write codes and keys there."""
    return {"id": thing["id"], "name": thing["name"], "what": what(thing), "load": thing.get("load") or "other", "place": thing.get("place", ""), "model": thing.get("model", ""),
            "manual": thing.get("manual", ""), "warranty": warranty(thing, today), "notes": thing.get("notes", "") if full else "", "veiled": bool(thing.get("notes")) and not full, "jobs": [{"id": j["id"], "what": j["what"], "last": j.get("last"), "done": ago(date(j.get("last")), today), **due(j, today)} for j in thing.get("jobs", [])],
            "log": thing.get("log", [])[:8], "meter": bool(thing.get("meter")), "safe": risky(thing)}
