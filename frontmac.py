"""What has the keyboard, and what a click would press, on a Mac (v10.2). It only asks and never acts.

The approval gate judges a key, a text or a click by the place where it lands (computeruse_core.at_cursor). On Windows the control helper knows that
place (reflex_win.py). A Mac tells it through its Accessibility interface, the one VoiceOver uses. The permission is the one BUCS needs to press keys at
all: System Settings > Privacy & Security > Accessibility. Without it, or in a program that says nothing about itself, the answer is only the program.
"""
from __future__ import annotations

import ctypes
import re
import subprocess
import sys
import time
from ctypes import POINTER, byref, c_bool, c_char_p, c_double, c_float, c_int32, c_long, c_uint32, c_ulong
from ctypes import c_void_p as Ptr

from gatewords import asks

MAC = sys.platform == "darwin"
UTF8, TRUSTED_WAIT = 0x08000100, 1.0
KIND = {"AXButton": "button", "AXMenuButton": "button", "AXDisclosureTriangle": "button", "AXPopUpButton": "list", "AXCheckBox": "checkbox", "AXRadioButton": "option",
        "AXTextField": "field", "AXTextArea": "field", "AXComboBox": "field", "AXSearchField": "field", "AXLink": "link", "AXMenuItem": "menu", "AXMenuBarItem": "menu",
        "AXCell": "item", "AXRow": "item", "AXOutlineRow": "item", "AXSlider": "slider", "AXIncrementor": "number", "AXWebArea": "page"}
LISTS = {"AXOutline", "AXTable", "AXList", "AXBrowser", "AXCollection"}
_lib = None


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
                (cf, "CFArrayGetValueAtIndex", Ptr, [Ptr, c_long]), (cf, "CFRetain", Ptr, [Ptr]), (cf, "CFRelease", None, [Ptr])):
            f = getattr(lib, name)
            f.restype, f.argtypes = res, args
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


def _attr(e: Ref, name: str) -> Ref | None:
    ax, cf = _lib
    if name not in _names:
        _names[name] = cf.CFStringCreateWithCString(None, name.encode(), UTF8)
    v = Ptr()
    return Ref(v.value) if ax.AXUIElementCopyAttributeValue(e.p, _names[name], byref(v)) == 0 and v.value else None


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


def program() -> tuple[int, str]:
    """(process, name) of the program in front."""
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
    p = _lib[0].AXUIElementCreateApplication(pid) if pid else None
    if not p:
        return None
    _lib[0].AXUIElementSetMessagingTimeout(p, TRUSTED_WAIT)
    return Ref(p)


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
    """What is selected in a list: its first words."""
    for a in ("AXSelectedRows", "AXSelectedChildren", "AXSelectedCells"):
        for r in _many(e, a, 1):
            return _name(r) or next((w for w in _words(r, 30, 0.1)), "")[:120]
    return ""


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
    win = _attr(app, "AXFocusedWindow")
    e = _attr(app, "AXFocusedUIElement")
    if win:
        out["title"] = _text(win, "AXTitle")[:200]
    if e:
        out.update(kind=_kind(e), name=_name(e))
        if _text(e, "AXRole") in LISTS:
            out["name"] = _row(e) or out["name"]
    box = win
    for part in (_many(win, "AXSheets", 1) or [x for x in _many(win, "AXChildren", 40) if _text(x, "AXRole") == "AXSheet"][:1]) if win else []:
        box = part                                            # a question of the program, attached to its window
    push = _attr(box, "AXDefaultButton") if box else None
    if push:
        out["default"] = _name(push)
        out["near"] = _question(push)
    elif out["kind"] in ("button", "link") and asks(out["name"]):
        out["near"] = _question(e)
    return out


def under(x: float | None = None, y: float | None = None) -> dict:
    """What a click would press at this point of the screen (without one: where the mouse is)."""
    out = {"hwnd": 0, "app": "", "title": "", "kind": "", "name": ""}
    if not allowed():
        return out
    if x is None or y is None:
        x, y = mouse()
    ax, v, pid = _lib[0], Ptr(), c_int32()
    whole = Ref(ax.AXUIElementCreateSystemWide())
    ax.AXUIElementSetMessagingTimeout(whole.p, TRUSTED_WAIT)
    if ax.AXUIElementCopyElementAtPosition(whole.p, x, y, byref(v)) or not v.value:
        app = _app(program()[0])                              # some programs answer only when they are asked themselves
        if app is None or ax.AXUIElementCopyElementAtPosition(app.p, x, y, byref(v)) or not v.value:
            return out
    e = Ref(v.value)
    ax.AXUIElementGetPid(e.p, byref(pid))
    out["hwnd"] = pid.value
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
