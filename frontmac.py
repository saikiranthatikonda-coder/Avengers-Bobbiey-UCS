"""What has the keyboard, and what a click would press, on a Mac (v10.2). It only asks and never acts.

The approval gate judges a key, a text or a click by the place where it lands (computeruse_core.at_cursor). On Windows the control helper knows that
place (reflex_win.py). A Mac tells it through its Accessibility interface, the one VoiceOver uses. The permission is the one BUCS needs to press keys at
all: System Settings > Privacy & Security > Accessibility. Without it, or in a program that says nothing about itself, the answer is only the program.
"""
from __future__ import annotations

import contextlib
import ctypes
import re
import subprocess
import sys
import threading
import time
from ctypes import POINTER, byref, c_bool, c_char_p, c_double, c_float, c_int32, c_int64, c_long, c_uint32, c_ulong
from ctypes import c_void_p as Ptr

from gatewords import asks, ASKERS

MAC = sys.platform == "darwin"
UTF8, TRUSTED_WAIT, PATIENCE = 0x08000100, 1.0, 2.0
KIND = {"AXButton": "button", "AXMenuButton": "button", "AXDisclosureTriangle": "button", "AXPopUpButton": "list", "AXCheckBox": "checkbox", "AXRadioButton": "option",
        "AXTextField": "field", "AXTextArea": "field", "AXComboBox": "field", "AXSearchField": "field", "AXLink": "link", "AXMenuItem": "menu", "AXMenuBarItem": "menu",
        "AXCell": "item", "AXRow": "item", "AXOutlineRow": "item", "AXSlider": "slider", "AXIncrementor": "number", "AXWebArea": "page"}
LISTS = {"AXOutline", "AXTable", "AXList", "AXBrowser", "AXCollection"}
BROWSER = re.compile(r"\b(?:chrome|chromium|edge|safari|firefox|brave|opera|vivaldi|arc|zen|orion|duckduckgo)\b", re.I)
MENU_LAYER = 101                                              # where macOS draws every open menu
_lib = None
_late = threading.local()


def _load():
    """The two system libraries, or None where there are none."""
    global _lib
    if _lib is None and MAC:
        ax = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        for lib, name, res, args in (
                (ax, "AXIsProcessTrusted", c_bool, []), (ax, "AXUIElementCreateSystemWide", Ptr, []), (ax, "AXUIElementCreateApplication", Ptr, [c_int32]),
                (ax, "AXUIElementCopyAttributeValue", c_int32, [Ptr, Ptr, POINTER(Ptr)]), (ax, "AXUIElementCopyElementAtPosition", c_int32, [Ptr, c_float, c_float, POINTER(Ptr)]),
                (ax, "AXUIElementSetMessagingTimeout", c_int32, [Ptr, c_float]), (ax, "AXUIElementGetPid", c_int32, [Ptr, POINTER(c_int32)]),
                (ax, "AXUIElementSetAttributeValue", c_int32, [Ptr, Ptr, Ptr]), (ax, "AXValueGetValue", c_bool, [Ptr, c_uint32, Ptr]),
                (cf, "CFStringCreateWithCString", Ptr, [Ptr, c_char_p, c_uint32]), (cf, "CFStringGetCString", c_bool, [Ptr, c_char_p, c_long, c_uint32]),
                (cf, "CFGetTypeID", c_ulong, [Ptr]), (cf, "CFStringGetTypeID", c_ulong, []), (cf, "CFArrayGetTypeID", c_ulong, []), (cf, "CFArrayGetCount", c_long, [Ptr]),
                (cf, "CFArrayGetValueAtIndex", Ptr, [Ptr, c_long]), (cf, "CFRetain", Ptr, [Ptr]), (cf, "CFRelease", None, [Ptr]),
                (cf, "CFBooleanGetTypeID", c_ulong, []), (cf, "CFBooleanGetValue", c_bool, [Ptr]), (cf, "CFDictionaryGetValue", Ptr, [Ptr, Ptr]), (cf, "CFNumberGetValue", c_bool, [Ptr, c_long, Ptr]), (cf, "CFNumberGetTypeID", c_ulong, []),
                (ax, "CGWindowListCopyWindowInfo", Ptr, [c_uint32, c_uint32]), (ax, "CGRectMakeWithDictionaryRepresentation", c_bool, [Ptr, Ptr]), (cf, "CFEqual", c_bool, [Ptr, Ptr])):
            f = getattr(lib, name)
            f.restype, f.argtypes = res, args
        whole = ax.AXUIElementCreateSystemWide()
        ax.AXUIElementSetMessagingTimeout(whole, TRUSTED_WAIT)   # for every question of this process: otherwise a window waits up to 6 s
        cf.CFRelease(whole)
        _lib = (ax, cf)
    return _lib


class Ref:
    """Something the system lent us: given back when nobody needs it any more."""

    def __init__(self, ptr, keep=False):
        self.p = ptr
        if keep:
            _lib[1].CFRetain(ptr)

    def __del__(self):
        if self.p and _lib:
            _lib[1].CFRelease(self.p)


_names: dict[str, int] = {}


def _word(name: str) -> int:
    """The name of a property, as the system wants it."""
    if name not in _names:
        _names[name] = _lib[1].CFStringCreateWithCString(None, name.encode(), UTF8)
    return _names[name]


@contextlib.contextmanager
def _patience():
    """A program that is still starting takes up to a second for every single part of the answer. Two seconds, then it is a program that says nothing."""
    _late.end = time.perf_counter() + PATIENCE
    try:
        yield
    finally:
        _late.end = None


def _over() -> bool:
    return bool(getattr(_late, "end", None)) and time.perf_counter() >= _late.end


def _attr(e: Ref, name: str) -> Ref | None:
    if _over():
        return None
    v = Ptr()
    r = _lib[0].AXUIElementCopyAttributeValue(e.p, _word(name), byref(v))
    return Ref(v.value) if r == 0 and v.value else None


def _true(e: Ref, name: str) -> bool:
    v, cf = _attr(e, name), _lib[1]
    return v is not None and cf.CFGetTypeID(v.p) == cf.CFBooleanGetTypeID() and cf.CFBooleanGetValue(v.p)


def _switch_on(e: Ref, name: str) -> int:
    return _lib[0].AXUIElementSetAttributeValue(e.p, _word(name), Ptr.in_dll(_lib[1], "kCFBooleanTrue"))


def _text(e: Ref, name: str) -> str:
    v, cf = _attr(e, name), _lib[1]
    if v is None or cf.CFGetTypeID(v.p) != cf.CFStringGetTypeID():
        return ""
    buf = ctypes.create_string_buffer(4000)
    return re.sub(r"\s+", " ", buf.value.decode("utf-8", "replace")).strip() if cf.CFStringGetCString(v.p, buf, 4000, UTF8) else ""


def _many(e: Ref, name: str, most: int = 200) -> list[Ref]:
    v, cf = _attr(e, name), _lib[1]
    if v is None or cf.CFGetTypeID(v.p) != cf.CFArrayGetTypeID():
        return []
    return [Ref(cf.CFArrayGetValueAtIndex(v.p, i), keep=True) for i in range(min(most, cf.CFArrayGetCount(v.p)))]


def allowed() -> bool:
    try:
        return bool(_load() and _lib[0].AXIsProcessTrusted())
    except (OSError, AttributeError):
        return False


def holder() -> int:
    """The process that has the keyboard, as the system says it itself (about 1 ms), or 0 when it doesn't say. Spotlight has it without being the program in front."""
    if not allowed():
        return 0
    a = _attr(Ref(_lib[0].AXUIElementCreateSystemWide()), "AXFocusedApplication")
    return _owner(a) if a else 0


def program() -> tuple[int, str]:
    """(process, name) of the program that has the keyboard; of the one in front when the system doesn't say who has it."""
    pid = holder()
    file = _called(pid) if pid else ""
    name = file if file.lower() in ASKERS else pid and _text(_app(pid), "AXTitle") or file
    if name:
        return pid, name
    try:
        who = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True, timeout=2).stdout.strip()
        got = subprocess.run(["lsappinfo", "info", "-only", "pid,name", who], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return 0, ""
    pid, name = re.search(r'"pid"\s*=\s*(\d+)', got), re.search(r'"(?:LSDisplayName|name)"\s*=\s*"([^"]*)"', got)
    return int(pid[1]) if pid else 0, name[1] if name else ""


class _Point(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double)]


def mouse() -> tuple[float, float]:
    cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    cg.CGEventCreate.restype, cg.CGEventCreate.argtypes = Ptr, [Ptr]
    cg.CGEventGetLocation.restype, cg.CGEventGetLocation.argtypes = _Point, [Ptr]
    e = Ref(cg.CGEventCreate(None))
    p = cg.CGEventGetLocation(e.p)
    return p.x, p.y


def _app(pid: int) -> Ref | None:
    p = _load()[0].AXUIElementCreateApplication(pid) if pid and _load() else None
    return Ref(p) if p else None


def _called(pid: int) -> str:
    """The name of a program by its number."""
    try:
        path = ctypes.create_string_buffer(4096)
        if ctypes.CDLL("/usr/lib/libproc.dylib").proc_pidpath(int(pid), path, 4096) > 0:
            return path.value.decode("utf-8", "replace").rsplit("/", 1)[-1]
    except (OSError, AttributeError):
        pass
    try:
        return subprocess.run(["ps", "-o", "comm=", "-p", str(pid)], capture_output=True, text=True, timeout=2).stdout.strip().rsplit("/", 1)[-1]
    except (OSError, subprocess.SubprocessError):
        return ""


def _kind(e: Ref) -> str:
    role, sub = _text(e, "AXRole"), _text(e, "AXSubrole")
    if sub == "AXSecureTextField" or role == "AXSecureTextField":
        return "password"
    return "tab" if sub == "AXTabButton" else KIND.get(role, "item" if role in LISTS else "")


def _name(e: Ref) -> str:
    for a in ("AXTitle", "AXDescription", "AXPlaceholderValue"):
        s = _text(e, a)
        if s:
            return s[:120]
    by = _attr(e, "AXTitleUIElement")
    return ((_text(by, "AXValue") or _text(by, "AXTitle")) if by else _text(e, "AXHelp"))[:120]


def _row(e: Ref) -> str:
    """What is selected in a list: "report.pdf", "report.pdf and 3 more", or nothing."""
    for a in ("AXSelectedRows", "AXSelectedChildren", "AXSelectedCells"):
        got = _many(e, a)
        if got:
            return (_first(got[0]) or "what is selected")[:100] + (f" and {len(got) - 1} more" if len(got) > 1 and a != "AXSelectedCells" else "")
    return ""


def _first(e: Ref, deep: int = 4) -> str:
    """The name of a row or a picture: its own, or the first words in it (the Finder writes a file's name into a text field, or on its picture)."""
    s = _text(e, "AXValue") if _text(e, "AXRole") in ("AXTextField", "AXStaticText", "AXTextArea") else ""
    s = s or _name(e)
    for x in _many(e, "AXChildren", 12) if not s and deep else []:
        s = _first(x, deep - 1)
        if s:
            break
    return s


def _screen() -> list[tuple[int, int, tuple]]:
    """Every window on the screen, the topmost first: (process, layer, (x, y, width, height)). About 1 ms, and no program has to answer."""
    ax, cf = _lib
    seen, n, rect, out = Ref(ax.CGWindowListCopyWindowInfo(1, 0)), c_int64(), (c_double * 4)(), []

    def number(w, key):
        v = cf.CFDictionaryGetValue(w, _word(key))
        return n.value if v and cf.CFNumberGetValue(v, 4, byref(n)) else 0
    for i in range(cf.CFArrayGetCount(seen.p) if seen.p else 0):
        w = cf.CFArrayGetValueAtIndex(seen.p, i)
        box = cf.CFDictionaryGetValue(w, _word("kCGWindowBounds"))
        there = tuple(rect) if box and ax.CGRectMakeWithDictionaryRepresentation(box, rect) else (0.0,) * 4
        out.append((number(w, "kCGWindowOwnerPID"), number(w, "kCGWindowLayer"), there))
    return out


def asking(x: float | None = None, y: float | None = None) -> int:
    """The process whose question of the system is on the screen, at this point if one is given, or 0. It can be there without having the keyboard."""
    if not allowed():
        return 0
    for pid, layer, (l, t, w, h) in _screen():
        if layer > 0 and w > 40 and h > 40 and (x is None or l <= x < l + w and t <= y < t + h) and _called(pid).lower() in ASKERS:
            return pid
    return 0


def scene(pid: int) -> tuple:
    """The window of this program that has its keyboard, the questions that hang on it, and whether Return presses a button there."""
    app = _app(pid)
    win = _attr(app, "AXFocusedWindow") if app else None
    return win, len(_many(win, "AXSheets", 4)) if win else 0, bool(win and _attr(win, "AXDefaultButton"))


def same_scene(a: tuple, b: tuple) -> bool:
    return a[1:] == b[1:] and bool(a[0]) == bool(b[0]) and (not a[0] or bool(_lib[1].CFEqual(a[0].p, b[0].p)))


def caret(pid: int) -> tuple | None:
    """(letters in the control with the keyboard, start and length of what is selected), or None where it doesn't say. It changes when a key arrives."""
    cf, app = _lib[1], _app(pid)
    e = _attr(app, "AXFocusedUIElement") if app else None
    count, at, n, r = _attr(e, "AXNumberOfCharacters") if e else None, _attr(e, "AXSelectedTextRange") if e else None, c_int64(), (c_long * 2)()
    if count is None or at is None or cf.CFGetTypeID(count.p) != cf.CFNumberGetTypeID() or not cf.CFNumberGetValue(count.p, 4, byref(n)) or not _lib[0].AXValueGetValue(at.p, 4, r):
        return None
    return n.value, r[0], r[1]


def _menu(app: Ref, pid: int) -> str | None:
    """An open menu has the keyboard, whatever else says so: the entry that Return would choose ("" = none yet), or None without an open menu."""
    ax = _lib[0]
    opened, chosen = False, None
    for owner, layer, rect in _screen():
        if layer != MENU_LAYER or owner != pid:
            continue
        opened, v = True, Ptr()
        if chosen or not rect[2]:
            continue
        if ax.AXUIElementCopyElementAtPosition(app.p, rect[0] + rect[2] / 2, rect[1] + min(16, rect[3] / 2), byref(v)) or not v.value:
            continue
        e = Ref(v.value)
        for _ in range(4):
            if e is None or _text(e, "AXRole") == "AXMenu":
                break
            e = _attr(e, "AXParent")
        chosen = next((_name(x) for x in _many(e, "AXChildren") if _true(x, "AXSelected")), None) if e else None
    return (chosen or "") if opened else None


def _focus(app: Ref, name: str) -> Ref | None:
    """What has the keyboard. A browser tells it only when it has noticed that somebody asks, and its first answers can be empty."""
    e = _attr(app, "AXFocusedUIElement")
    if e is None and BROWSER.search(name):
        _text(app, "AXRole")
        for wait in (0.1, 0.2, 0.4, 0.8):
            time.sleep(wait)
            e = _attr(app, "AXFocusedUIElement")
            if e is not None or _over():
                break
    return e


def _words(e: Ref, most: int = 160, seconds: float = 0.2) -> list[str]:
    """The visible words in a part of a window."""
    out, todo, end, n = [], [e], time.perf_counter() + seconds, 0
    while todo and n < most and time.perf_counter() < end:
        x = todo.pop(0)
        n += 1
        if _text(x, "AXRole") == "AXStaticText":
            s = _text(x, "AXValue") or _text(x, "AXTitle") or _text(x, "AXDescription")
            if s:
                out.append(s)
        else:
            todo += _many(x, "AXChildren", 60)
    return out


def _question(e: Ref) -> str:
    """The sentences around a control: "Save" and "Yes" mean nothing without them."""
    for _ in range(6):
        up = _attr(e, "AXParent")
        if up is None:
            return ""
        e = up
        got = " ".join(w for w in _words(e) if len(w.split()) > 2 or w[-1] in "?!")[:500]
        if got or _text(e, "AXRole") in ("AXWindow", "AXSheet", "AXWebArea"):
            return got
    return ""


def middle(e: Ref) -> tuple[float, float] | None:
    """The middle of a control on the screen."""
    p, s = (c_double * 2)(), (c_double * 2)()
    a, b = _attr(e, "AXPosition"), _attr(e, "AXSize")
    if a is None or b is None or not _lib[0].AXValueGetValue(a.p, 1, p) or not _lib[0].AXValueGetValue(b.p, 2, s):
        return None
    return p[0] + s[0] / 2, p[1] + s[1] / 2


def cursor() -> dict:
    """Where the keys would go right now. `default` = the button a Return presses in this window, whatever has the keyboard."""
    pid, name = program()
    out = {"hwnd": pid, "app": name, "title": "", "kind": "", "name": ""}
    app = _app(pid) if allowed() else None
    if app is None:
        return out
    with _patience():
        return _reads(app, pid, name, out)


def _reads(app: Ref, pid: int, name: str, out: dict) -> dict:
    win, e, entry = _attr(app, "AXFocusedWindow") or next(iter(_many(app, "AXWindows", 1)), None), _focus(app, name), _menu(app, pid)
    if win:
        out["title"] = _text(win, "AXTitle")[:200]
    if entry is not None:
        return {**out, "kind": "menu", "name": entry}
    if e:
        out.update(kind=_kind(e), name=_name(e))
        if _text(e, "AXRole") in ("AXTextArea", "AXWebArea"):
            out["lines"] = True                              # a text of several lines belongs there
        if _text(e, "AXRole") in LISTS:
            out["name"] = _row(e)                             # the name of the list itself says nothing about what is selected
    box = win
    for part in (_many(win, "AXSheets", 1) or [x for x in _many(win, "AXChildren", 40) if _text(x, "AXRole") == "AXSheet"][:1]) if win else []:
        box = part                                            # a question of the program, attached to its window
    push = _attr(box, "AXDefaultButton") if box else None
    if push:
        out["default"] = _name(push)
        out["near"] = _question(push)
    elif out["kind"] in ("button", "link") and asks(out["name"]):
        out["near"] = _question(e)
    elif not out["kind"] and (_over() or BROWSER.search(name) or box and _text(box, "AXSubrole") in ("AXDialog", "AXSystemDialog")):
        out["kind"] = "unknown"                               # a page, a question or a busy program that says nothing about itself may well be a form
        out["near"] = " ".join(_words(box))[:500] if box else ""
    return out


def _at(x: float, y: float, app: Ref | None) -> Ref | None:
    """The control at this point. Some programs answer only when they are asked themselves."""
    ax, v = _lib[0], Ptr()
    whole = Ref(ax.AXUIElementCreateSystemWide())
    if ax.AXUIElementCopyElementAtPosition(whole.p, x, y, byref(v)) or not v.value:
        if app is None or ax.AXUIElementCopyElementAtPosition(app.p, x, y, byref(v)) or not v.value:
            return None
    return Ref(v.value)


def _owner(e: Ref) -> int:
    pid = c_int32()
    _lib[0].AXUIElementGetPid(e.p, byref(pid))
    return pid.value


def under(x: float | None = None, y: float | None = None) -> dict:
    """What a click would press at this point of the screen (without one: where the mouse is)."""
    out = {"hwnd": 0, "app": "", "title": "", "kind": "", "name": ""}
    if not allowed():
        return out
    if x is None or y is None:
        x, y = mouse()
    with _patience():
        return _hits(x, y, out)


def _hits(x: float, y: float, out: dict) -> dict:
    pid, name = program()
    app = _app(pid)
    if app and BROWSER.search(name):
        _focus(app, name)                                     # wakes it: a browser describes its page only to somebody who has asked before
    e = _at(x, y, app)
    if e is None:
        return out
    out["hwnd"] = _owner(e)
    out["app"] = name if out["hwnd"] == pid else _called(out["hwnd"])
    for _ in range(5):                                        # the words and the picture on a button belong to the button
        kind = _kind(e)
        if kind:
            out.update(kind=kind, name=_name(e))
            if kind in ("button", "link") and asks(out["name"]):
                out["near"] = _question(e)
            break
        e = _attr(e, "AXParent")
        if e is None:
            break
    return out
