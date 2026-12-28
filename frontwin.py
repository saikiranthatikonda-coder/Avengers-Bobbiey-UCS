"""FRONT WINDOW (Windows) · which window is in front, and bringing one there (v10.2).

Windows gives the front only to the program that had the last input. Everything else ends as a blinking button in the taskbar: measured on a
real Windows while a person went on typing in another window, half of the programs and all folders and web pages BUCS opened stayed behind it.
So whatever BUCS opens or switches to goes through here: "open my downloads" and "open Word" (win_actions.py), web pages (browser.py),
HYPERDRIVE and SIDEKICK's hands (reflex_win.py). An answer says "in front" only when Windows confirms it, and a person in the middle of a word
is not interrupted: the window waits for a short rest of their hands.

Off Windows nothing is touched: there are no windows to list, and arrive() answers that it does not know.
"""

from __future__ import annotations

import os
import platform
import re
import subprocess
import time

WIN = os.name == "nt"
BROWSERS = {"chrome", "msedge", "brave", "firefox", "opera", "vivaldi", "arc", "zen"}
OURS = re.compile(r"^BUCS(?:\s*·|\s+SIDEKICK|\s*$)")                  # the dashboard and SIDEKICK are never "the new window"

if WIN:
    import ctypes
    from ctypes import wintypes as wt
    u, k32, dwm = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32"), ctypes.WinDLL("dwmapi")      # own copies: nobody else's declarations change
    u.GetForegroundWindow.restype = u.GetAncestor.restype = u.GetLastActivePopup.restype = u.WindowFromPoint.restype = wt.HWND
    u.WindowFromPoint.argtypes = [wt.POINT]
    u.GetAncestor.argtypes = [wt.HWND, wt.UINT]
    for _f in ("SetForegroundWindow", "IsWindowVisible", "IsIconic", "BringWindowToTop", "IsWindow", "IsWindowEnabled", "GetLastActivePopup"):
        getattr(u, _f).argtypes = [wt.HWND]
    u.ShowWindowAsync.argtypes = [wt.HWND, ctypes.c_int]
    u.InvalidateRect.argtypes = [wt.HWND, ctypes.c_void_p, wt.BOOL]
    u.GetUpdateRect.argtypes = [wt.HWND, ctypes.c_void_p, wt.BOOL]
    k32.GetTickCount.restype = wt.DWORD
    u.GetWindowTextW.argtypes = u.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    u.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
    u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.c_void_p]
    u.GetGUIThreadInfo.argtypes = [wt.DWORD, ctypes.c_void_p]
    u.SendMessageTimeoutW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT, wt.UINT, ctypes.c_void_p]
    dwm.DwmGetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]
    k32.OpenProcess.restype = wt.HANDLE
    k32.CloseHandle.argtypes = [wt.HANDLE]
    k32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.c_void_p]

    class _Input(ctypes.Structure):
        _fields_ = [("type", wt.DWORD), ("rest", ctypes.c_size_t * (4 if ctypes.sizeof(ctypes.c_size_t) == 8 else 6))]       # all zero: a mouse message

    class _Last(ctypes.Structure):
        _fields_ = [("size", wt.UINT), ("tick", wt.DWORD)]

    class _Gui(ctypes.Structure):
        _fields_ = [("size", wt.DWORD), ("flags", wt.DWORD), ("active", wt.HWND), ("focus", wt.HWND), ("capture", wt.HWND), ("menu", wt.HWND), ("moving", wt.HWND),
                    ("caret", wt.HWND), ("at", wt.RECT)]


# ── looking ──
def front() -> int:
    return (u.GetForegroundWindow() or 0) if WIN else 0


def at(x: int, y: int) -> int:
    """The window under this point of the screen."""
    h = u.WindowFromPoint(wt.POINT(int(x), int(y))) if WIN else 0
    return (u.GetAncestor(h, 2) or h) if h else 0


def calm(hwnd, ms: int = 300) -> bool:
    """Wait until the program takes the next message, so that a fast text does not run ahead of it. False: it does not answer."""
    r = ctypes.c_size_t() if WIN else None
    return bool(WIN and hwnd and u.SendMessageTimeoutW(hwnd, 0, 0, 0, 2, ms, ctypes.byref(r)))


def taken(hwnd, letters: int = 1, ms: int = 1500) -> bool:
    """Wait until the program has really taken the letters that were sent to it. Windows lets a program paint only when no key is waiting any more, so
    one pixel of its window is marked for painting, and the letters are taken once it has been painted. Measured on Server 2022 and
    Windows 11: right 9 of 9 times in Chrome, Edge, WordPad and the command window, 8 or 9 in Notepad; `calm` was wrong every time in Chrome and Edge. Letters that still wait when another window comes to
    the front are lost, so nothing may be sent ahead of this. False: the program does not react at all."""
    if not WIN or not hwnd:
        return False
    one, marked, t0 = wt.RECT(0, 0, 1, 1), False, time.perf_counter()
    for _ in range(5):
        u.InvalidateRect(hwnd, ctypes.byref(one), False)          # never without a window: that would repaint the whole desktop
        if u.GetUpdateRect(hwnd, None, False):
            marked = True
            break
    if not marked:                                                # this window cannot show it: the pace of before v10.3
        time.sleep(0.008 * letters)
        return calm(hwnd, ms)
    while u.GetUpdateRect(hwnd, None, False):
        t = time.perf_counter() - t0
        if t > ms / 1000:
            return calm(hwnd, ms)                                 # busy painting, or it hangs: does it answer at all?
        time.sleep(0 if t < 0.002 else 0.0005)
    return True


def title(hwnd) -> str:
    if not WIN:
        return ""
    b = ctypes.create_unicode_buffer(400)
    u.GetWindowTextW(hwnd, b, 400)
    return b.value


def program(hwnd) -> tuple[str, int]:
    """(name of the program, its process number)"""
    if not WIN:
        return "", 0
    pid = wt.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h, name = k32.OpenProcess(0x1000, False, pid.value), ""
    if h:
        b, n = ctypes.create_unicode_buffer(500), wt.DWORD(500)
        if k32.QueryFullProcessImageNameW(h, 0, b, ctypes.byref(n)):
            name = os.path.splitext(os.path.basename(b.value))[0]
        k32.CloseHandle(h)
    return name, pid.value


def console(hwnd) -> bool:
    """A classic command window. Windows names the program that runs in it (python, ssh, node), and Enter there runs what is written all the same."""
    b = ctypes.create_unicode_buffer(60) if WIN and hwnd else None
    return bool(b is not None and u.GetClassNameW(hwnd, b, 60) and b.value == "ConsoleWindowClass")


def front_program() -> str:
    """The name of the program in front ("WindowsTerminal", "Terminal" on a Mac), or "" when that cannot be known."""
    if WIN:
        return "conhost" if console(front()) else program(front())[0]
    if platform.system() == "Darwin":
        try:
            who = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True, timeout=2).stdout.strip()
            got = subprocess.run(["lsappinfo", "info", "-only", "name", who], capture_output=True, text=True, timeout=2).stdout
            m = re.search(r'=\s*"([^"]*)"', got)
            return m[1] if m else ""
        except (OSError, subprocess.SubprocessError):
            return ""
    return ""


def here():
    """What is in front now, for back(): a window on Windows, a program on a Mac."""
    return front() if WIN else front_program()


def back(to) -> bool:
    """In front again what was in front before (an answer of here())."""
    if not to or here() == to:
        return True
    if WIN:
        return bring(to)
    try:
        subprocess.run(["open", "-a", to], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    return _until(lambda: front_program() == to, 2, 0.1)


def windows() -> list[dict]:
    """The windows a person would find in the taskbar, in the order they lie on top of each other."""
    if not WIN:
        return []
    out, top = [], front()

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, _):
        cloaked = wt.DWORD()
        dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)
        if u.IsWindowVisible(h) and title(h) and not cloaked.value and not (u.GetWindowLongW(h, -20) & 0x80):                  # no tool windows
            out.append({"hwnd": h, "title": title(h)[:200], "app": program(h)[0], "front": h == top, "small": bool(u.IsIconic(h))})
        return True
    u.EnumWindows(cb, 0)
    return out


def idle_ms() -> int:
    """How long mouse and keyboard have been resting."""
    if not WIN:
        return 1 << 30
    a = _Last(ctypes.sizeof(_Last), 0)
    return (k32.GetTickCount() - a.tick) & 0xFFFFFFFF if u.GetLastInputInfo(ctypes.byref(a)) else 1 << 30


# ── bringing one to the front ──
def _ask(h) -> None:
    u.SetForegroundWindow(h)


def _empty_mouse(h) -> None:
    """A mouse message without movement and without a button: from then on this program had the last input, and Windows lets it ask."""
    a = _Input()
    u.SendInput(1, ctypes.byref(a), ctypes.sizeof(a))
    u.SetForegroundWindow(h)


def _join(h) -> None:
    """Share the input queue of the program in front for a moment. Last, because it waits for that program."""
    me, other = k32.GetCurrentThreadId(), u.GetWindowThreadProcessId(front(), None)
    u.AttachThreadInput(me, other, True)
    u.BringWindowToTop(h)
    u.SetForegroundWindow(h)
    u.AttachThreadInput(me, other, False)


def bring(hwnd) -> bool:
    """Put this window in front, also while somebody works in another one. True only when Windows confirms it."""
    if not WIN or not hwnd or not u.IsWindow(hwnd):
        return False
    if u.IsIconic(hwnd):
        u.ShowWindowAsync(hwnd, 9)
        _until(lambda: not u.IsIconic(hwnd), 0.4)
    want = [hwnd]
    if not u.IsWindowEnabled(hwnd):                           # its own question is open: that is what has to be seen
        p = u.GetLastActivePopup(hwnd)
        if p and p != hwnd and u.IsWindowVisible(p):
            want.insert(0, p)
    there = lambda: front() in want
    if there():
        return True
    for way, wait in ((_ask, 0.0), (_empty_mouse, 0.12), (_join, 0.2)):
        way(want[0])
        if _until(there, wait):
            _settle(want[0])
            return True
    return False


def _settle(hwnd) -> None:
    """Wait (0.2 s at most) until the window itself has taken note that it is in front, so that the next question about its cursor gets the
    settled answer. A precaution: measured without it, no text landed in a wrong field."""
    g, r, thread = _Gui(ctypes.sizeof(_Gui)), ctypes.c_size_t(), u.GetWindowThreadProcessId(hwnd, None)
    _until(lambda: u.GetGUIThreadInfo(thread, ctypes.byref(g)) and g.active == hwnd, 0.2)
    u.SendMessageTimeoutW(hwnd, 0, 0, 0, 2, 300, ctypes.byref(r))


def _until(true, seconds: float, step: float = 0.005) -> bool:
    end = time.perf_counter() + seconds
    while not true():
        if time.perf_counter() >= end:
            return False
        time.sleep(step)
    return True


# ── after something was opened ──
def words(s: str) -> str:
    return re.sub(r"[\W_]+", " ", (s or "").lower()).strip()


def belongs(w: dict, name: str) -> bool:
    """Does this window look like the program or folder of that name?"""
    n, here = words(name), f" {words(w['title'])} {words(w['app'])} "
    return bool(n) and (f" {n} " in here or n.replace(" ", "") == words(w["app"]).replace(" ", ""))


def known() -> dict[int, str]:
    """The windows before something is opened: {window: title}."""
    return {w["hwnd"]: w["title"] for w in windows()}


def arrive(before: dict[int, str], name: str = "", wait: float = 8.0, page: bool = False, start: float | None = None, polite: float = 1.5) -> dict:
    """Wait for the window that belongs to what was just opened, and bring it to the front. If somebody is typing or moving the mouse at that
    moment, it waits up to `polite` seconds for a rest.

    A new window counts; one that carries the name at once, any other after a moment. A program that is open only once has no new window:
    then the one it already had. With `page` a browser window that shows something new counts as well. Answers
    {"seen", "front", "hwnd", "title", "app", "ms"}; seen is None where windows cannot be watched (not on Windows)."""
    t0 = start or time.perf_counter()
    if not WIN:
        return {"seen": None, "front": None, "ms": 0}
    first = None
    while True:
        now, ws = time.perf_counter() - t0, [w for w in windows() if not OURS.match(w["title"])]
        new = [w for w in ws if w["hwnd"] not in before]
        w = next((w for w in new if belongs(w, name)), None)
        if w is None and new:
            first = first or now
            if page or now - first > 0.35:
                w = new[0]
        if w is None and page:
            w = next((w for w in ws if w["app"].lower() in BROWSERS and before.get(w["hwnd"]) != w["title"]), None)
        if w is None and not page and name and now > 1.2:
            w = next((w for w in ws if belongs(w, name)), None)
        if w is not None:
            if front() != w["hwnd"]:
                _until(lambda: idle_ms() > 350 or front() == w["hwnd"], polite, 0.03)
            ok = bring(w["hwnd"])
            return {"seen": True, "front": ok, "hwnd": w["hwnd"], "title": w["title"], "app": w["app"], "ms": round((time.perf_counter() - t0) * 1000)}
        if now > wait:
            return {"seen": False, "front": False, "ms": round(now * 1000)}
        time.sleep(0.03)


def later(before: dict[int, str], name: str = "", page: bool = False, start: float | None = None, until: float = 60.0, rest: float = 1.0) -> dict:
    """The window of a program that needs long to start (the first Word of the day on a busy laptop) still comes to the front, after arrive() has given
    up waiting. By now other programs may have opened windows too, so only one that carries the name counts, or a new browser window for a page.
    And by now the operator may be busy with something else: it comes at the first rest of their hands, and not at all while they go on working."""
    t0, seen = start or time.perf_counter(), {}
    while WIN and time.perf_counter() - t0 < until:
        w = next((w for w in windows() if w["hwnd"] not in before and not OURS.match(w["title"]) and (w["app"].lower() in BROWSERS if page else belongs(w, name))), None)
        if w is not None:
            seen = {"hwnd": w["hwnd"], "title": w["title"], "app": w["app"]}
            if front() == w["hwnd"] or idle_ms() > rest * 1000:
                return {"seen": True, "front": bring(w["hwnd"]), **seen, "ms": round((time.perf_counter() - t0) * 1000)}
        time.sleep(0.2)
    return {"seen": bool(seen), "front": False, **seen, "ms": round((time.perf_counter() - t0) * 1000)}
