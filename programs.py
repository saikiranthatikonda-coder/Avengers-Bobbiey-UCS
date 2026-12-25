"""PROGRAMS · everything installed on this computer, by its name (v10.2).

BUCS knew twelve programs by heart; "open Word" or "open VS Code" took the long way through the AI. Now the computer itself says what is
installed: the Start menu on Windows, the Applications folders on a Mac. A name that is unmistakable starts at once and without AI, its
window comes to the front (frontwin.py), and when a name fits two programs BUCS asks which one. "Switch to Word" brings the window that is
already open.

The list is the allow-list: only what the Start menu offers can be started, never a path or a command from a sentence. Uninstallers, manuals
and web links in the Start menu are left out. The names stay on this computer: they are read when BUCS starts, kept in memory, and shown to
the operator only.
"""

from __future__ import annotations

import asyncio
import difflib
import os
import platform
import re
import time
from pathlib import Path

from fastapi import APIRouter, Request

SYSTEM = platform.system()
FRESH_S = 1800                                                # read again after half an hour, or when a name is unknown (at most once a minute)

# How people say it -> how the Start menu begins. Everything else is found by the rules in rank().
SAID = {"vs code": "visual studio code", "vscode": "visual studio code", "vs": "visual studio", "ppt": "powerpoint", "cmd": "command prompt", "command line": "command prompt",
        "app store": "microsoft store", "store": "microsoft store", "windows store": "microsoft store", "obs": "obs studio", "vlc": "vlc media player", "file manager": "file explorer",
        "gimp": "gnu image manipulation program", "intellij": "intellij idea", "acrobat": "adobe acrobat", "ms word": "word", "ms excel": "excel", "ms teams": "microsoft teams"}
MAKERS = {"microsoft", "google", "adobe", "mozilla", "apache", "jetbrains", "apple", "autodesk", "oracle", "nvidia", "amd", "intel", "hp", "dell", "lenovo", "asus", "acer", "samsung"}
SMALL = {"app", "application", "desktop", "for", "windows", "mac", "macos", "x64", "x86", "64", "32", "bit", "64bit", "32bit", "edition", "community", "professional", "enterprise",
         "personal", "home", "free", "stable", "lts", "new", "the", "work", "school", "or", "and", "workplace", "client", "launcher", "beta"}
VAGUE = {"windows", "microsoft", "google", "adobe", "new", "my", "all", "tool", "tools", "app", "apps", "program", "programs", "menu", "help", "home", "office", "data", "system", "manager",
         "center", "centre", "service", "services", "support", "update", "viewer", "editor", "client", "server", "connection", "document", "documents", "file", "files", "folder", "page",
         "web", "site", "website", "online", "desktop", "settings", "control", "player", "studio", "code", "project", "test", "view", "power", "remote", "command", "event", "disk"}
NOT_A_PROGRAM = re.compile(r"\b(?:uninstall|uninstaller|remove|repair|reset|readme|read me|release notes|whats new|change ?log|manuals?|documentation|docs|help|faqs?|licen[cs]e|website|"
                           r"on the web|online support|home ?page|getting started|user guide|report a problem)\b")
_BITS = re.compile(r"\b(?:x64|x86|arm64|64[- ]?bit|32[- ]?bit)\b")
_OLD_BITS = re.compile(r"\b(?:x86|arm64|32[- ]?bit)\b", re.I)
_STEP_FILE = re.compile(r"\.(?:txt|html?|chm|url|pdf|rtf|md|ini|log)$", re.I)


def words(s: str) -> str:
    """The name as it is spoken: small letters, no signs, "Notepad++" stays different from "Notepad"."""
    s = (s or "").lower().replace("++", " plus plus ").replace("#", " sharp ").replace("&", " and ")
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]|_", " ", re.sub(r"['’]", "", s))).strip()


def _core(name: str) -> str:
    """Without the maker, the version and words like "for Windows (64-bit)"."""
    ws = words(name).split()
    kept = [w for w in ws if w not in SMALL and w not in MAKERS and not re.fullmatch(r"v?\d+(?:[a-z]\d*)?", w)]
    return " ".join(kept)


def rank(name: str, said: str) -> int:
    """How well a program's name fits what was said: 5 the same, 4 the same without maker, version and edition, 3 begins or ends with it,
    2 it is the name's beginning ("whats"), 1 sounds nearly the same, 0 no."""
    n, w = words(name), words(said)
    if not n or not w:
        return 0
    if n == w or n.replace(" ", "") == w.replace(" ", ""):
        return 5
    a, b = _core(name), _core(said) or w
    if a and (a == b or a.replace(" ", "") == b.replace(" ", "")):
        return 4
    if w not in VAGUE and len(w) > 2 and any(x.startswith(w + " ") or x.endswith(" " + w) for x in (n, a)):
        return 3
    x, y = a.replace(" ", ""), b.replace(" ", "")
    if len(y) > 3 and w not in VAGUE and x.startswith(y):     # an unfinished name
        return 2
    if len(y) > 3 and w not in VAGUE and difflib.SequenceMatcher(None, x, y).ratio() >= (0.85 if len(y) > 6 else 0.88):       # one letter wrong or missing
        return 1
    return 0


def find(items: list[dict], said: str, exact: bool = False) -> list[dict]:
    """The programs a name can mean: one = unmistakable, two to four = ask, none = not a program of this computer."""
    w = words(said)
    forms = {w, SAID.get(w, w)}                               # as it was said, and as the Start menu may call it
    best: dict[int, list[dict]] = {}
    for it in items:
        r = max(rank(it["name"], f) for f in forms)
        if r >= (4 if exact else 1):
            best.setdefault(r, []).append(it)
    if not best:
        return []
    newest: dict[str, tuple] = {}                             # "Visual Studio 2022" and "Visual Studio 2019": the newest one
    for it in best[max(best)]:
        plain = _BITS.sub(" ", it["name"].lower())
        key, age = re.sub(r"[\d\W_]+", " ", plain).strip(), ([int(x) for x in re.findall(r"\d+", plain)], not _OLD_BITS.search(it["name"]))
        if key not in newest or age > newest[key][0]:
            newest[key] = (age, it)
    return [it for _, it in newest.values()] if len(newest) <= 4 else []


APP_FIRST = {"youtube", "gmail", "google calendar", "linkedin", "netflix", "spotify", "whatsapp", "claude", "chatgpt"}
_WEB = re.compile(r"\b(?:web|website|site|page|browser|tab|online)\b")
_APP = re.compile(r"\b(?:app|application|program)\b")


def first(items: list[dict], what: str | None, low: str) -> bool:
    """A name that is a website too: does "open …" mean the installed program? Yes for the few above, for a name with a dot ("Battle.net") and
    whenever "app" is said. Never when "website", "tab" or the like is said."""
    app = _APP.search(low)
    if not what or _WEB.search(low) or not (app or what in APP_FIRST or "." in what):
        return False
    need = 4 if app and not MAKERS & set(what.split()) else 5                # "the Google Calendar app" is not Windows's Calendar
    return any(rank(x["name"], what) >= need for x in items)


# ── what is installed ──
def _usable(name: str, ident: str) -> bool:
    return bool(name.strip()) and not NOT_A_PROGRAM.search(words(name)) and not re.match(r"https?:", ident, re.I) and not _STEP_FILE.search(ident)


def _shortcuts() -> list[dict]:
    """Without the control helper: the Start menu's folders. The store's apps are missing here."""
    out, seen = [], set()
    for root in (os.environ.get("ProgramData"), os.environ.get("APPDATA")):
        d = Path(root or "?") / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        for p in (d.rglob("*.lnk") if d.is_dir() else ()):
            if p.stem.lower() not in seen and _usable(p.stem, p.name):
                seen.add(p.stem.lower())
                out.append({"name": p.stem, "id": str(p)})
    return out


def _bundles() -> list[dict]:
    out, seen = [], set()
    for d in ("/Applications", "/System/Applications", str(Path.home() / "Applications"), "/System/Library/CoreServices/Applications"):
        for pat in ("*.app", "*/*.app"):
            for p in Path(d).glob(pat):
                if p.stem.lower() not in seen and ".app/" not in str(p.parent) + "/" and _usable(p.stem, p.name):
                    seen.add(p.stem.lower())
                    out.append({"name": p.stem, "id": str(p)})
    return out


class Programs:
    def __init__(self, items: list[dict] | None = None) -> None:
        self.items, self.at, self.tried, self.why = items or [], time.time() if items else 0.0, 0.0, ""
        self.lock = asyncio.Lock()
        self.asked: tuple[float, list[dict]] = (0.0, [])
        self.on = False                                       # nothing is read before BUCS really runs (start), and never by a test

    async def refresh(self) -> None:
        if not self.on:
            return
        async with self.lock:
            if time.time() - self.tried < 2:                  # somebody else has just done it
                return
            self.tried = time.time()
            try:
                got = await self._read()
            except Exception as e:                            # a list that cannot be read is no list, and the old one stays
                self.why = f"{type(e).__name__}: {str(e)[:120]}"
                return
            if got:
                self.items, self.at, self.why = sorted(got, key=lambda x: x["name"].lower()), time.time(), ""

    async def _read(self) -> list[dict]:
        if SYSTEM == "Darwin":
            return await asyncio.to_thread(_bundles)
        if SYSTEM != "Windows":
            self.why = "programs can be opened by name on Windows and macOS"
            return []
        import reflex
        ok, _ = reflex.available()
        if ok:
            h = reflex.Hands()                                # a helper of its own: a control task that runs is not disturbed
            try:
                got = [{"name": a["name"].strip(), "id": a["id"]} for a in (await h.ask("apps", 30)).get("apps") or [] if _usable(a["name"], a["id"])]
            finally:
                h.close()
            if got:
                return got
        return await asyncio.to_thread(_shortcuts)

    async def named(self, said: str, exact: bool = False) -> list[dict]:
        """find() in the current list; an unknown name is looked for once more in a fresh one."""
        now = time.time()
        if not self.items:
            await self.refresh()
        hits = find(self.items, said, exact)
        if not hits and self.items and now - self.at > 60 and now - self.tried > 60 and len(words(said).split()) <= 4:
            await self.refresh()                              # something installed a minute ago
            hits = find(self.items, said, exact)
        return hits


CURRENT: Programs | None = None                               # for the callers without BUCS's state (win_actions.open_app)


def of(state: dict) -> Programs | None:
    return state.get("programs")


# ── the commands ──
_SURE = re.compile(r"^(?:open|launch|fire up)\b|\b(?:app|application|program)\b")            # "run the numbers", "show me maths" only sound like a program's name
_BACK = re.compile(r"^(?:bring up|pull up|show|display|go to)\b")                            # a window that is open already comes first
_SWITCH = re.compile(r"^(?:(?:switch|change|jump|go|return)(?: me)?(?: back| over)* to|bring(?! up\b)|focus(?: on)?|activate)\s+(?:the |my |back )*(.+?)(\s+(?:window|app|application|program))?"
                     r"(\s+(?:back|forward|to the (?:front|top|foreground)|(?:back )?up))?$")
_HOW_MANY = re.compile(r"^(?:which|what|how many) (?:programs|apps|applications) (?:can you (?:open|start|launch)|do (?:you know|i have)|are (?:installed|there))(?: on (?:this|my|the) (?:computer|pc|laptop|mac))?$")
_WHICH = re.compile(r"^(?:the )?(first|second|third|fourth|last|1|2|3|4)(?: one)?(?: please)?$")
_NUMBER = {"first": 0, "1": 0, "second": 1, "2": 1, "third": 2, "3": 2, "fourth": 3, "4": 3, "last": -1}


def listing(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def switching(low: str) -> tuple[str, bool] | None:
    """(what is meant, is it called by its title) when a sentence wants a window that is open already."""
    m = _SWITCH.match(low)
    return (m[1], "window" in (m[2] or "")) if m and (m[2] or m[3] or not low.startswith("bring ")) else None          # "bring me coffee" is no window


async def meant(state: dict, text: str, what: str | None) -> dict | None:
    """What a sentence (without fillers, intents.normalize) wants from the programs of this computer, or None. `what` is the thing an "open …"
    sentence names (intents._opening). {"do": "open", "program"} · {"do": "switch", "window", "name"} · {"ask": names} · {"none": name} · {"count": n}"""
    p = of(state)
    if p is None:
        return None
    low = re.sub(r"\s+", " ", (text or "").lower()).strip(" .!?")
    at, names = p.asked
    if names and time.time() - at < 25:                       # "Which one?" was just asked
        m = _WHICH.match(low)
        hits = [names[_NUMBER[m[1]]]] if m and _NUMBER[m[1]] < len(names) else find(names, re.sub(r"^(?:(?:open|the) )+", "", low))
        if len(hits) == 1:
            p.asked = (0.0, [])
            return {"do": "open", "program": hits[0]}
    if _HOW_MANY.match(low):
        if not p.items:
            await p.refresh()
        return {"count": len(p.items)}
    go = switching(low)
    if go:
        w = await asyncio.to_thread(open_window, *go)
        if w:
            return {"do": "switch", "window": w, "name": go[0]}
        hits = await p.named(go[0], exact=True)
        return {"do": "open", "program": hits[0]} if len(hits) == 1 else None
    if not what:
        return None
    if _BACK.match(low):
        w = await asyncio.to_thread(open_window, what)
        if w:
            return {"do": "switch", "window": w, "name": what}
    sure = bool(_SURE.search(low))
    if not sure and re.match(r"^[a-z ]+? (?:the|my|a) " + re.escape(what), low):
        return None
    hits = await p.named(what, exact=not sure)
    if len(hits) == 1:
        return {"do": "open", "program": hits[0]}
    if hits and sure:
        p.asked = (time.time(), hits)
        return {"ask": [x["name"] for x in hits]}
    return {"none": what} if p.items and re.search(r"\b(?:app|application|program)$", low) else None


def open_window(name: str, titles: bool = False) -> dict | None:
    """A window that is open now and belongs to the program of this name. With `titles` ("switch to the budget window") also one with these words in its title."""
    import frontwin
    ws = [w for w in frontwin.windows() if not frontwin.OURS.match(w["title"])]
    n = SAID.get(words(name), words(name))
    if len(n) < 3 or n in VAGUE and not titles:
        return None
    core = _core(n) or n
    close = core.replace(" ", "")
    app = lambda w: words(w["app"]).replace(" ", "")
    tail = lambda w: words(re.split(r"\s[-–—|]\s", w["title"])[-1])                 # "Report.docx - Word": a window's title ends with its program
    return (next((w for w in ws if app(w) == close or core in (tail(w), _core(tail(w)))), None)
            or next((w for w in ws if len(close) > 3 and app(w).endswith(close)), None)               # WINWORD, msedge, WindowsTerminal
            or (next((w for w in ws if f" {n} " in f" {words(w['title'])} "), None) if titles else None))


# ── feature module ──
def build_router(ctx) -> APIRouter:
    global CURRENT
    r = APIRouter()
    st = ctx["state"]
    CURRENT = st.setdefault("programs", Programs())

    @r.get("/api/programs")
    async def pr_list(request: Request, q: str = ""):
        if not ctx["commander"]():
            return {"ok": False, "error": "OBSERVER role: command actions are locked. Switch to COMMANDER to proceed."}
        if not ctx["host_only"](request):                     # which programs somebody has is their own business
            return {"ok": False, "error": "the programs are shown on the computer itself only"}
        p = of(st)
        hits = [x["name"] for x in p.items]
        if q.strip():
            w = words(q)
            key = lambda n: (-rank(n, w), not words(n).startswith(w), n.lower())
            hits = sorted((n for n in hits if rank(n, w) or w in words(n)), key=key)[:8]
        return {"ok": True, "count": len(p.items), "names": hits, "read": p.at or None, "why": p.why}

    return r


async def start(ctx) -> None:
    """Read the list shortly after BUCS has started, so that the first "open …" is as fast as the hundredth."""
    p = of(ctx["state"])
    p.on = os.getenv("BUCS_PROGRAMS", "on").lower() != "off"
    if not p.on:
        p.why = "switched off (BUCS_PROGRAMS=off)"
        return
    await asyncio.sleep(12)
    while True:
        if time.time() - p.at > FRESH_S:
            await p.refresh()
        await asyncio.sleep(120)
