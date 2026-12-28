"""REFLEX, the helper process (Windows) · reads and presses real controls through UI Automation (v10).

Screen readers do not look at pixels: Windows tells them which buttons, fields and lists a window has, and lets them press one
directly. This program does the same for BUCS. A button is pressed in about a millisecond, the pointer does not move, and
nothing is guessed from a picture.

It is its own process, so a program that answers slowly or crashes can never take BUCS down with it. It speaks JSON lines on
its input and output and has no network access of its own. It decides nothing: reflex.py checks every step first. Two rules
are enforced here as well, right before the act: a password field is never filled, and keys only go to the expected window.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import sys
import time
from ctypes import wintypes as wt

sys.coinit_flags = 0                                        # multi-threaded COM: no message loop needed
import comtypes                                             # noqa: E402
import comtypes.client                                      # noqa: E402

comtypes.client.GetModule("UIAutomationCore.dll")
from comtypes.gen import UIAutomationClient as U            # noqa: E402

import frontwin                                             # noqa: E402
from frontwin import program, title, windows                # noqa: E402
from gatewords import asks                                  # noqa: E402

A = comtypes.CoCreateInstance(comtypes.GUID("{e22ad333-b25f-460c-83d0-0581107395c9}"), interface=U.IUIAutomation2, clsctx=1)
A.ConnectionTimeout, A.TransactionTimeout = 1500, 2500
u = ctypes.windll.user32
u.GetForegroundWindow.restype = u.GetAncestor.restype = u.GetWindow.restype = u.WindowFromPoint.restype = wt.HWND
u.WindowFromPoint.argtypes = [wt.POINT]
u.GetAncestor.argtypes, u.GetWindow.argtypes = [wt.HWND, wt.UINT], [wt.HWND, wt.UINT]
u.SendMessageTimeoutW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT, wt.UINT, ctypes.c_void_p]
for f in ("IsWindowVisible", "IsWindow", "IsHungAppWindow"):
    getattr(u, f).argtypes = [wt.HWND]
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

KIND = {50000: "button", 50002: "checkbox", 50003: "list", 50004: "field", 50005: "link", 50007: "item", 50011: "menu", 50013: "option", 50015: "slider",
        50016: "number", 50019: "tab", 50024: "item", 50029: "item", 50030: "page", 50031: "button", 50035: "column"}
NAME, TYPE, RECT, ENABLED, OFF, FOCUS, PASSWORD, AUTO_ID, HELP, VALUE, READONLY, TOGGLED, SELECTED, EXPANDED = \
    30005, 30003, 30001, 30010, 30022, 30008, 30019, 30011, 30013, 30045, 30046, 30086, 30079, 30070
RUNTIME_ID, ACCESS = 30000, 30007
INVOKE, SETTABLE, EXPAND, SELECT, TOGGLE, SCROLL_TO, LEGACY = 10000, 10002, 10005, 10010, 10015, 10017, 10018
WEB = {"chrome", "msedge", "brave", "opera", "vivaldi", "electron"}
FACE = {INVOKE: "Invoke", SETTABLE: "Value", EXPAND: "ExpandCollapse", SELECT: "SelectionItem", TOGGLE: "Toggle", SCROLL_TO: "ScrollItem", LEGACY: "LegacyIAccessible"}


def one(prop, v):
    return A.CreatePropertyCondition(prop, v)


def any_of(prop, vals):
    c = one(prop, vals[0])
    for v in vals[1:]:
        c = A.CreateOrCondition(c, one(prop, v))
    return c


def cache(props, pats=()):
    c = A.CreateCacheRequest()
    for p in props:
        c.AddProperty(p)
    for p in pats:
        c.AddPattern(p)
    return c


USABLE = any_of(TYPE, list(KIND))
FACTS = cache([RUNTIME_ID, NAME, TYPE, RECT, ENABLED, OFF, FOCUS, PASSWORD, AUTO_ID, HELP, VALUE, READONLY, TOGGLED, SELECTED, EXPANDED], list(FACE))
SEEN = A.CreateOrCondition(USABLE, one(TYPE, 50020))          # one search for controls and words together
LETTERED = A.CreateAndCondition(any_of(TYPE, [50000, 50002, 50011, 50013, 50019, 50031]), A.CreateNotCondition(one(ACCESS, "")))        # with an underlined letter
LETTER = cache([NAME, TYPE, ENABLED, ACCESS])
OUTER = A.ControlViewWalker
WRITES = {"field", "number", "password", "page", "list", "item", "column"}      # a letter is written here, or looks for a row; elsewhere it answers and picks
ITEMS: dict[int, tuple] = {}                                # id -> (element, window)
NUMBERS: dict[tuple, int] = {}                              # the same control keeps its number for as long as it exists
STATE = {"off_ok": "--test" in sys.argv}


def number(e, h) -> int:
    try:
        key = (h, tuple(e.GetCachedPropertyValue(RUNTIME_ID) or ()))
    except (comtypes.COMError, TypeError):
        key = (h, id(e))
    if key not in NUMBERS:
        if len(NUMBERS) > 20000:
            NUMBERS.clear()
        STATE["last"] = STATE.get("last", 0) + 1
        NUMBERS[key] = STATE["last"]
    return NUMBERS[key]


def pattern(e, pid, cached=True):
    try:
        p = (e.GetCachedPattern if cached else e.GetCurrentPattern)(pid)
        return p.QueryInterface(getattr(U, f"IUIAutomation{FACE[pid]}Pattern")) if p else None
    except (comtypes.COMError, ValueError):
        return None


def calm(hwnd, ms: int) -> bool:
    """Does the program take a message now? This says nothing about keys that still wait: that is frontwin.taken."""
    r = ctypes.c_size_t()
    return bool(u.SendMessageTimeoutW(wt.HWND(hwnd), 0, 0, 0, 2, ms, ctypes.byref(r)))


def rect(e):
    r = e.CachedBoundingRectangle
    return [r.left, r.top, r.right, r.bottom]


def get(e, prop, default=None):
    v = e.GetCachedPropertyValue(prop)
    return default if v is None or isinstance(v, comtypes.IUnknown) else v


WOKEN: set[int] = set()


def read(hwnd=0, limit=1500) -> dict:
    """The usable controls and the visible words of a window, its open menus and pop-ups included."""
    t0 = time.perf_counter()
    front = u.GetForegroundWindow()
    hwnd = hwnd or front
    if not hwnd or not u.IsWindow(wt.HWND(hwnd)):
        return {"error": "no window is in front"}
    app, pid = program(hwnd)
    if u.IsHungAppWindow(wt.HWND(hwnd)):
        return {"error": f"{app} is not responding", "title": title(hwnd), "app": app}
    roots = [hwnd]
    if hwnd == front or u.GetAncestor(front, 3) == hwnd:
        for w in _popups(pid, hwnd):
            roots.insert(0, w)
    ITEMS.clear()
    items, texts, focus = [], [], None
    for h in roots:
        try:
            root = A.ElementFromHandle(wt.HWND(h))
            found = root.FindAllBuildCache(4, SEEN, FACTS)
            for _ in range(12 if h == hwnd and app.lower() in WEB and hwnd not in WOKEN else 0):
                if any(found.GetElement(i).CachedControlType == 50030 for i in range(min(found.Length, 400))) and found.Length > 25:
                    break
                time.sleep(0.12)                              # a browser describes its page only once somebody asks
                found = root.FindAllBuildCache(4, SEEN, FACTS)
            WOKEN.add(h)
        except comtypes.COMError as e:
            if h == hwnd:
                return {"error": f"{app or 'this window'} does not let other programs read it ({e.hresult & 0xffffffff:#x})", "title": title(hwnd), "app": app}
            continue
        for i in range(min(found.Length, 2500)):
            e = found.GetElement(i)
            if e.CachedControlType == 50020:
                n = (e.CachedName or "").strip()
                if n and len(texts) < 500 and (STATE["off_ok"] or not get(e, OFF, False)):
                    texts.append((n[:300], rect(e)))
                continue
            if len(items) >= limit:
                continue
            it = _item(e, h)
            if it:
                n = number(e, h)
                ITEMS[n] = (e, h)
                it["id"] = n
                items.append(it)
                if it.get("focus"):
                    focus = n
    for it in items:
        if not it["name"]:
            it["name"] = _near(it, texts)
    items = [it for it in items if it["name"] or it["kind"] in ("field", "page", "list")]
    for it in items:
        if it["kind"] in ("button", "link") and asks(it["name"]):
            it["near"] = _around(it, texts)                   # "Yes" means nothing without the question above it
    owned = {it["name"] for it in items}
    seen, words = set(), []
    for n, _ in texts:
        if n not in owned and n not in seen:
            seen.add(n)
            words.append(n)
    return {"hwnd": hwnd, "title": title(hwnd)[:200], "app": app, "pid": pid, "items": items, "words": words[:160], "focus": focus,
            "popup": len(roots) > 1, "ms": round((time.perf_counter() - t0) * 1000)}


def _popups(pid, main) -> list:
    out = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, _):
        if h != main and u.IsWindowVisible(h):
            p = wt.DWORD()
            u.GetWindowThreadProcessId(wt.HWND(h), ctypes.byref(p))
            if p.value == pid:
                b = ctypes.create_unicode_buffer(80)
                u.GetClassNameW(wt.HWND(h), b, 80)
                if u.GetWindow(h, 4) == main or re.search(r"#32768|Popup|Menu|DropDown|ComboLBox", b.value):
                    r = wt.RECT()
                    u.GetWindowRect(wt.HWND(h), ctypes.byref(r))
                    if r.right - r.left > 8 and r.bottom - r.top > 8:
                        out.append(h)
        return len(out) < 4
    u.EnumWindows(cb, 0)
    return out


def _item(e, h) -> dict | None:
    kind = KIND.get(e.CachedControlType)
    if not kind or not get(e, ENABLED, True) or (get(e, OFF, False) and not STATE["off_ok"]):
        return None
    r = rect(e)
    if r[2] - r[0] < 2 or r[3] - r[1] < 2:
        return None
    secret = bool(get(e, PASSWORD, False))
    it = {"kind": "password" if secret else kind, "name": re.sub(r"\s+", " ", e.CachedName or get(e, HELP, "") or "").strip()[:120], "rect": r}
    if kind in ("field", "list", "number", "slider", "page") and not secret:
        v = get(e, VALUE, "")
        if v not in ("", None):
            it["value"] = str(v)[:400]
        if kind in ("field", "page") and get(e, READONLY, False) and pattern(e, SETTABLE):
            it["readonly"] = True
        if kind == "page" and not it["name"] and "value" not in it:
            it["name"] = "text"
    if kind in ("checkbox", "button") and pattern(e, TOGGLE):
        it["on"] = get(e, TOGGLED, 0) == 1
    if kind in ("option", "tab", "item") and pattern(e, SELECT):
        it["on"] = bool(get(e, SELECTED, False))
    if get(e, FOCUS, False):
        it["focus"] = True
    return it


def _around(it, texts) -> str:
    x0, y0, x1, y1 = it["rect"]
    near = sorted((abs((b + d) / 2 - (y0 + y1) / 2) + abs((a + c) / 2 - (x0 + x1) / 2) * 0.4, n) for n, (a, b, c, d) in texts
                  if b < y1 + 60 and d > y0 - 420 and c > x0 - 700 and a < x1 + 700 and (len(n.split()) > 2 or n[-1] in "?!"))     # sentences, not labels
    return " ".join(n for _, n in near[:14])[:500]


def _near(it, texts) -> str:
    """A field without a name is called by the words beside or above it, as a person would."""
    x0, y0, x1, y1 = it["rect"]
    best, far = "", 1e9
    for n, (a, b, c, d) in texts:
        left = b < y1 and d > y0 and c <= x0 + 6
        over = c > x0 and a < x1 and d <= y0 + 6
        dist = (x0 - c) if left else (y0 - d) * 1.5 + 10 if over else 1e9
        if dist < min(far, 260):
            best, far = n, dist
    return best.rstrip(" :*")[:80]


# ── acting ──
class No(Exception):
    pass


def bring(hwnd) -> bool:
    return STATE["off_ok"] or frontwin.bring(hwnd)


def element(n):
    if n not in ITEMS:
        raise No("gone")
    e, h = ITEMS[n]
    try:
        on = e.CurrentIsEnabled
    except comtypes.COMError:
        raise No("gone")
    if not on:
        raise No("that control is switched off now")
    return e, h


def press(e, h) -> str:
    """The most direct way the control offers. "" = done, "pointer" = only a real click will do."""
    t = e.CachedControlType
    order = {50002: (TOGGLE, INVOKE), 50013: (SELECT, INVOKE), 50019: (SELECT, INVOKE), 50007: (SELECT, INVOKE), 50024: (SELECT, INVOKE), 50029: (SELECT, INVOKE),
             50003: (EXPAND, INVOKE), 50011: (INVOKE, EXPAND)}.get(t, (INVOKE, TOGGLE, SELECT, EXPAND))
    for pid in order:
        p = pattern(e, pid)
        if p is None:
            continue
        if pid == INVOKE:
            p.Invoke()
        elif pid == TOGGLE:
            p.Toggle()
        elif pid == SELECT:
            p.Select()
        elif p.CurrentExpandCollapseState == 1:
            p.Collapse()
        else:
            p.Expand()
        return ""
    p = pattern(e, LEGACY)
    if p is not None and (p.CurrentDefaultAction or ""):
        p.DoDefaultAction()
        return ""
    return "pointer"


def _called(e) -> str:
    return re.sub(r"\s+", " ", e.CachedName or get(e, HELP, "") or "").strip()[:120]


def _question(e) -> str:
    """The sentences around a control, from the nearest frame that has any: "Yes" means nothing without them."""
    it, end, up = {"rect": rect(e)}, time.perf_counter() + 0.25, e
    for _ in range(8):
        up = OUTER.GetParentElementBuildCache(up, FACTS)
        if not up:
            break
        found = up.FindAllBuildCache(4, one(TYPE, 50020), FACTS)
        texts = [((x.CachedName or "").strip()[:300], rect(x)) for x in (found.GetElement(i) for i in range(min(found.Length, 300)))]
        near = _around(it, [t for t in texts if t[0]])
        if near or up.CachedControlType in (50030, 50032) or time.perf_counter() > end:
            return near
    return ""


def _picks(h, letters: str) -> list[str]:
    """The buttons and menu entries that have one of these letters underlined. Outside a text field the letter alone presses them."""
    out = []
    for w in _popups(program(h)[1], h) + [h]:
        try:
            found = A.ElementFromHandle(wt.HWND(w)).FindAllBuildCache(4, LETTERED, LETTER)
            for x in (found.GetElement(i) for i in range(min(found.Length, 300))):
                if (get(x, ACCESS, "") or " ").strip()[-1:].lower() in letters and get(x, ENABLED, True) and x.CachedName:
                    out.append(x.CachedName.strip()[:120])
        except comtypes.COMError:
            continue
    return out[:40]


def cursor(hwnd=0, letters="", alt=False) -> dict:
    """Where the keys would go right now: the control with the keyboard, in this window (which comes to the front for it) or in the one in front.
    `letters`: which of the buttons there would take one of them for an answer (`picks`); with Alt also while a text field has the cursor."""
    if hwnd and u.GetForegroundWindow() != hwnd and not bring(hwnd):
        raise No("that window could not be brought to the front")
    start, last = time.perf_counter(), None
    just = not STATE["off_ok"] and frontwin.idle_ms() < 250     # a key that was just sent: the program may still be working on it
    while True:
        h = hwnd if STATE["off_ok"] else u.GetForegroundWindow() or 0
        app, pid = program(h) if h else ("", 0)
        app = "conhost" if frontwin.console(h) else app       # whatever runs in it: python, ssh, node
        if just and h:
            calm(h, 200)
        kind, name, e, tired = "", "", None, time.perf_counter() - start > 0.3
        try:
            if STATE["off_ok"]:                               # a hidden test window: its own memory of the cursor
                e = A.ElementFromHandle(wt.HWND(h)).FindFirstBuildCache(4, one(FOCUS, True), FACTS)
            else:
                e = A.GetFocusedElementBuildCache(FACTS)
            if e:
                kind = "password" if get(e, PASSWORD, False) else KIND.get(e.CachedControlType, "unknown")
                name = _called(e)
                if kind == "page" and not name:
                    name = "text"
                if e.CurrentProcessId != pid and not name and not tired:         # the window has just come to the front and is still settling
                    time.sleep(0.03)
                    continue
        except (comtypes.COMError, ValueError):
            e = None
            if not tired:
                time.sleep(0.03)
                continue
        if just and not tired and ((h, kind, name) != last or frontwin.idle_ms() < (100 if app.lower() in WEB | {"firefox"} else 60)):
            last = (h, kind, name)                            # only the same answer twice counts, a moment after the key
            time.sleep(0.015)
            continue
        out = {"hwnd": h, "title": title(h)[:200], "app": app, "kind": kind or "unknown", "name": name}
        try:
            if e and kind in ("button", "link") and asks(name):
                out["near"] = _question(e)
            if letters and h and app.lower() not in WEB | {"firefox"} and (alt or (kind or "unknown") not in WRITES):
                out["picks"] = _picks(h, letters)
                if out["picks"] and "near" not in out and e:
                    out["near"] = _question(e)
        except (comtypes.COMError, ValueError):
            pass
        return out


def under(x=None, y=None) -> dict:
    """What a click would press at this point of the screen (without one: where the mouse is)."""
    p = wt.POINT()
    if x is None:
        u.GetCursorPos(ctypes.byref(p))
    else:
        p.x, p.y = int(x), int(y)
    h = u.WindowFromPoint(p)
    h = (u.GetAncestor(h, 2) or h) if h else 0
    out = {"hwnd": h, "title": title(h)[:200] if h else "", "app": program(h)[0] if h else "", "kind": "", "name": ""}
    try:
        e = A.ElementFromPointBuildCache(p, FACTS)
        for _ in range(5):                                    # the words and the picture on a button belong to the button
            kind = KIND.get(e.CachedControlType, "") if e else ""
            if kind or not e:
                break
            e = OUTER.GetParentElementBuildCache(e, FACTS)
        if e and kind:
            out.update(kind="password" if get(e, PASSWORD, False) else kind, name=_called(e))
            if kind in ("button", "link") and asks(out["name"]):
                out["near"] = _question(e)
    except (comtypes.COMError, ValueError):
        pass
    return out


def still_there(at) -> None:
    if at and not STATE["off_ok"]:
        c = cursor()
        if [c["kind"], c["name"]] != list(at):
            raise No("the cursor moved to another place in the meantime, so nothing was typed")


def has_cursor(e) -> bool | None:
    """The keyboard is in this control, or in a part of it (the text of a drop-down field). None: this program doesn't say."""
    try:
        f = A.GetFocusedElement()
        for i in range(6):
            if not f:
                return False if i else None
            if A.CompareElements(f, e):
                return True
            f = A.RawViewWalker.GetParentElement(f)
        return False
    except (comtypes.COMError, ValueError):
        return None


def aim(e, h) -> None:
    """Put the keyboard into this field and see whether it stays there. Right after a window change the cursor can be elsewhere for a moment
    (measured before v10.2: in 4 of 12 rounds, for a single look, and no text went wrong). The approval gate relies on this place, so it has to be right."""
    if not bring(h):
        raise No("that window could not be brought to the front")
    there = None
    for _ in range(8):
        e.SetFocus()
        calm(h, 500)
        if STATE["off_ok"]:
            return
        there = has_cursor(e)
        if there:
            time.sleep(0.01)
            if has_cursor(e):
                return
        time.sleep(0.03)
    if there is False:
        raise No("the cursor does not go into that field, so nothing was typed")


def guard_typing(expect, leaving=False) -> None:
    if u.GetForegroundWindow() != expect and not STATE["off_ok"]:
        raise No("another window came to the front, so nothing more was typed")
    try:
        if not leaving and A.GetFocusedElement().CurrentIsPassword:
            raise No("this is a password field; only the operator fills it in")
    except comtypes.COMError:
        pass


class KB(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _I(ctypes.Union):
    _fields_ = [("ki", KB), ("pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("i", _I)]


def send(events) -> None:
    a = (INPUT * len(events))()
    for x, (vk, scan, flags) in zip(a, events):
        x.type, x.i.ki = 1, KB(vk, scan, flags, 0, 0)
    if u.SendInput(len(events), a, ctypes.sizeof(INPUT)) != len(events):
        raise No("Windows did not accept the keys (the window belongs to an administrator program)")


def type_text(text, expect) -> None:
    """Letters in small bundles, each one sent only when the program has taken the one before (frontwin.taken), so at most one bundle can go astray when
    another window comes. The window is checked before every bundle; the field too after a Tab or line break and at least every 64 letters."""
    since = 64
    for some in re.findall(r"\r\n|[\r\n\t]|[^\r\n\t]{1,16}", text):
        if since >= 64:
            guard_typing(expect)
            since = 0
        elif u.GetForegroundWindow() != expect and not STATE["off_ok"]:
            raise No("another window came to the front, so nothing more was typed")
        since += len(some) if some[0] not in "\r\n\t" else 64
        ev = []
        for ch in some.replace("\r\n", "\n").replace("\r", "\n"):
            if ch == "\n":
                ev += [(0x0D, 0, 0), (0x0D, 0, 2)]
            elif ch == "\t":
                ev += [(0x09, 0, 0), (0x09, 0, 2)]
            else:
                for unit in memoryview(ch.encode("utf-16-le")).cast("H"):
                    ev += [(0, unit, 4), (0, unit, 6)]
        send(ev)
        frontwin.taken(expect, len(some))


VK = {"enter": 13, "tab": 9, "escape": 27, "esc": 27, "space": 32, "backspace": 8, "delete": 46, "insert": 45, "home": 36, "end": 35, "pageup": 33, "pagedown": 34,
      "left": 37, "up": 38, "right": 39, "down": 40, "ctrl": 17, "shift": 16, "alt": 18, "win": 91, "capslock": 20,
      "printscreen": 44, "volumemute": 173, "volumedown": 174, "volumeup": 175, "nexttrack": 176, "prevtrack": 177, "playpause": 179, "+": 187, "-": 189,
      **{f"f{i}": 111 + i for i in range(1, 13)}}
EXT = {33, 34, 35, 36, 37, 38, 39, 40, 45, 46, 91}


def keys(names, repeat, expect) -> None:
    guard_typing(expect, leaving=set(names) in ({"tab"}, {"shift", "tab"}))         # the way out of a password field types nothing into it
    codes = []
    for n in names:
        v = VK.get(n) or (u.VkKeyScanW(ord(n)) & 0xFF if len(n) == 1 else None)
        if not v or v == 0xFF:
            raise No(f"unknown key {n}")
        codes.append(v)
    down = [(v, 0, 1 if v in EXT else 0) for v in codes]
    for _ in range(repeat):
        send(down + [(v, s, f | 2) for v, s, f in reversed(down)])


def classic(e, want: str) -> str | None:
    """The drop-down list Windows has had since 1990 answers plain messages: no opening, no searching. None = not one."""
    hw = e.CurrentNativeWindowHandle
    b = ctypes.create_unicode_buffer(80)
    if not hw or not u.GetClassNameW(wt.HWND(hw), b, 80) or "combobox" not in b.value.lower() or "comboboxex" in b.value.lower():
        return None

    def msg(code, w=0, l=None):
        r = ctypes.c_ssize_t(-1)
        return r.value if u.SendMessageTimeoutW(wt.HWND(hw), code, w, ctypes.cast(l, ctypes.c_void_p).value or 0 if l is not None else 0, 2, 1000, ctypes.byref(r)) else -1
    n, low = msg(0x146), want.lower()
    if n <= 0:
        return None
    have = []
    for i in range(min(n, 500)):
        size = msg(0x149, i)
        if size < 0 or size > 500:
            return None                                       # draws its own rows: the usual way is used instead
        t = ctypes.create_unicode_buffer(size + 1)
        msg(0x148, i, t)
        have.append(t.value)
    hit = [i for i, x in enumerate(have) if x.strip().lower() == low] or [i for i, x in enumerate(have) if low in x.lower()]
    if not hit:
        raise No(f"“{want}” is not in that list. It has: " + ", ".join(have[:12]))
    msg(0x14E, hit[0])
    parent, cid = u.GetAncestor(hw, 1), u.GetDlgCtrlID(wt.HWND(hw))
    for code in (9, 1):                                       # tell the program its list was used, as a click would
        r = ctypes.c_ssize_t()
        u.SendMessageTimeoutW(parent, 0x111, (code << 16) | (cid & 0xFFFF), hw, 2, 1500, ctypes.byref(r))
    return have[hit[0]]


def choose(e, h, text) -> dict:
    want = text.strip().lower()
    got = classic(e, text.strip())
    if got is not None:
        calm(h, 800)
        return {"ok": True, "chosen": got}
    p, opened = pattern(e, EXPAND), False
    if p is not None:
        p.Expand()
        opened = True
    else:
        inner = e.FindFirstBuildCache(4, one(TYPE, 50000), FACTS)
        opened = bool(inner) and not press(inner, h)
    calm(h, 500)
    seen: list[str] = []
    for _ in range(12):
        for w in [None] + _popups(program(h)[1], h):
            try:
                f = (e if w is None else A.ElementFromHandle(wt.HWND(w))).FindAllBuildCache(4, any_of(TYPE, [50007, 50011, 50029]), FACTS)
                rows = [f.GetElement(i) for i in range(min(f.Length, 400))]
            except comtypes.COMError:
                continue                                      # that pop-up has just closed
            seen = [x.CachedName for x in rows if x.CachedName] or seen
            hit = [x for x in rows if (x.CachedName or "").strip().lower() == want] or [x for x in rows if want in (x.CachedName or "").lower()]
            if hit:
                how = press(hit[0], h)
                if p is not None and p.CurrentExpandCollapseState == 1:
                    p.Collapse()
                calm(h, 800)
                return {"ok": not how, "chosen": hit[0].CachedName}
        time.sleep(0.04)
    if p is not None and opened:
        p.Collapse()
    raise No(f"“{text}” is not in that list." + (" It has: " + ", ".join(seen[:12]) if seen else ""))


def act(m) -> dict:
    e, h = element(m["n"])
    do, text = m["do"], m.get("text", "")
    if e.CachedIsPassword and do in ("set", "focus"):
        raise No("this is a password field; only the operator fills it in")
    s = pattern(e, SCROLL_TO)
    if s is not None and get(e, OFF, False):
        s.ScrollIntoView()
    how = ""
    if do in ("on", "off"):
        p = pattern(e, TOGGLE)
        if p is None:
            how = press(e, h)
        else:
            for _ in range(2):
                if (p.CurrentToggleState == 1) != (do == "on"):
                    p.Toggle()
    elif do == "press":
        how = press(e, h)
    elif do == "focus":
        aim(e, h)
    elif do == "set":
        p = pattern(e, SETTABLE)
        if p is not None and not get(e, READONLY, False):
            p.SetValue(text)
            got = p.CurrentValue or ""
            if re.sub(r"\s", "", got) != re.sub(r"\s", "", text):
                how = "keys"                                      # some programs ignore the direct way
        else:
            how = "keys"
        if how == "keys":
            aim(e, h)
            keys(["ctrl", "a"], 1, h)
            type_text(text if e.CachedControlType == 50030 else re.sub(r"[ \t]*\t[ \t]*", " ", text), h)         # a Tab would leave the field
            how = ""
    elif do == "choose":
        return choose(e, h, text)
    calm(h, 1500)
    if how == "pointer":
        r = e.CurrentBoundingRectangle
        return {"ok": False, "pointer": [(r.left + r.right) // 2, (r.top + r.bottom) // 2]}
    return {"ok": True, "front": u.GetForegroundWindow() == h}


def apps() -> list[dict]:
    """Everything in the Start menu, by name."""
    it = comtypes.client.CreateObject("Shell.Application", dynamic=True).NameSpace("shell:AppsFolder").Items()
    rows = [it.Item(i) for i in range(it.Count)]
    return [{"name": x.Name, "id": x.Path} for x in rows if x.Name and x.Path]


def handle(m) -> dict:
    op = m["op"]
    if op == "read":
        return read(int(m.get("hwnd") or 0))
    if op == "windows":
        return {"windows": windows()}
    if op == "act":
        return act(m)
    if op == "cursor":
        return cursor(int(m.get("hwnd") or 0), str(m.get("letters") or ""), bool(m.get("alt")))
    if op == "under":
        return under(m.get("x"), m.get("y"))
    if op == "type":
        still_there(m.get("at"))
        type_text(m["text"], int(m["hwnd"]))
        return {"ok": True}
    if op == "keys":
        still_there(m.get("at"))
        keys(m["keys"], max(1, min(50, int(m.get("repeat", 1)))), int(m["hwnd"]))
        calm(int(m["hwnd"]), 1000)
        return {"ok": True}
    if op == "at":                                            # whose window is under this point
        h = u.WindowFromPoint(wt.POINT(int(m["x"]), int(m["y"])))
        return {"hwnd": (u.GetAncestor(h, 2) or h) if h else 0}
    if op == "bring":
        return {"ok": True} if bring(int(m["hwnd"])) else {"ok": False, "error": "that window could not be brought to the front"}
    if op == "arrive":                                        # what was just opened: wait for its window and bring it to the front
        return {"ok": True, **frontwin.arrive(dict(m["before"]), m.get("app", ""), float(m.get("within", 8)), bool(m.get("page")), polite=0)}
    if op == "front":
        h = u.GetForegroundWindow() or 0
        return {"hwnd": h, "title": title(h), "app": program(h)[0] if h else "", "calm": calm(h, int(m.get("ms", 300))) if h else True}
    if op == "apps":
        return {"apps": apps()}
    if op == "launch":
        os.startfile("shell:AppsFolder\\" + m["id"])             # the same thing the Start menu does
        return {"ok": True}
    raise No(f"unknown request {op}")


def main() -> None:
    out = sys.stdout
    out.write(json.dumps({"ready": True, "pid": os.getpid()}) + "\n")
    out.flush()
    for line in sys.stdin:
        m = {}
        t0 = time.perf_counter()
        try:
            m = json.loads(line)
            r = handle(m)
        except No as e:
            r = {"ok": False, "error": str(e)}
        except comtypes.COMError as e:
            r = {"ok": False, "error": "gone" if (e.hresult & 0xffffffff) in (0x80040201, 0x800706BA, 0x80010108) else f"the program refused ({e.hresult & 0xffffffff:#x})"}
        except Exception as e:
            r = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:160]}"}
        r["i"], r["t"] = m.get("i"), round((time.perf_counter() - t0) * 1000, 1)
        out.write(json.dumps(r, ensure_ascii=True) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
