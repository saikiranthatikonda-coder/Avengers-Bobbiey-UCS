"""The background program of the experiment: it has no window and never gets the person's input, like BUCS's helper."""
import ctypes, json, os, subprocess, sys, time, webbrowser
from ctypes import wintypes as wt

u, k32 = ctypes.windll.user32, ctypes.windll.kernel32
u.GetForegroundWindow.restype = wt.HWND
for f in ("SetForegroundWindow", "IsIconic", "BringWindowToTop"):
    getattr(u, f).argtypes = [wt.HWND]
u.SwitchToThisWindow.argtypes = [wt.HWND, wt.BOOL]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("pad", ctypes.c_ubyte * 36)]


def front():
    return u.GetForegroundWindow() or 0


def settle(h, ms=300):
    end = time.perf_counter() + ms / 1000
    while time.perf_counter() < end:
        if front() == h:
            return True
        time.sleep(0.005)
    return front() == h


def attach(h):
    me, other = k32.GetCurrentThreadId(), u.GetWindowThreadProcessId(wt.HWND(front()), None)
    u.AttachThreadInput(me, other, True)
    u.BringWindowToTop(h)
    u.SetForegroundWindow(h)
    u.AttachThreadInput(me, other, False)


def plain(h):
    u.SetForegroundWindow(h)


def today(h):                                                  # what v10.1.1 does
    u.SetForegroundWindow(h)
    if front() != h:
        attach(h)


def empty_mouse(h):                                            # a mouse message without movement or button
    a = (INPUT * 1)()
    u.SendInput(1, a, 40)
    u.SetForegroundWindow(h)


def switch(h):
    u.SwitchToThisWindow(h, True)


WAYS = {f.__name__: f for f in (plain, today, empty_mouse, switch)}


def start(how, arg):
    if how == "popen":
        subprocess.Popen(arg, close_fds=True, creationflags=0x08000000)
    elif how == "startfile":
        os.startfile(arg)
    elif how == "web":
        webbrowser.open(arg, new=2)


for line in sys.stdin:
    m = json.loads(line)
    t0 = time.perf_counter()
    r = {}
    try:
        if m["op"] == "front":
            WAYS[m["way"]](m["hwnd"])
            r["ok"] = settle(m["hwnd"])
        elif m["op"] == "start":
            start(m["how"], m["arg"])
            r["ok"] = True
    except Exception as e:
        r = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    r["ms"] = round((time.perf_counter() - t0) * 1000, 1)
    print(json.dumps(r), flush=True)
