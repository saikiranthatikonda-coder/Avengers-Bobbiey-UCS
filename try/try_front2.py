"""Experiment, on GitHub's Windows only: BUCS's own "open …" while a person works in another window. Is the new window in front?"""
import ctypes, http.server, json, os, statistics, subprocess, sys, threading, time
from ctypes import wintypes as wt
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
assert os.environ.get("CI") == "true", "only on GitHub's machines"
u, k32 = ctypes.windll.user32, ctypes.windll.kernel32
u.GetForegroundWindow.restype = u.WindowFromPoint.restype = u.GetAncestor.restype = wt.HWND
u.WindowFromPoint.argtypes = [wt.POINT]
u.GetAncestor.argtypes = [wt.HWND, wt.UINT]
u.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
ctypes.windll.shcore.SetProcessDpiAwareness(2)


def note(title, text):
    print(f"── {title}\n{text}", flush=True)
    esc = text.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::notice title={title}::{esc[:6000]}", flush=True)


# ── the person ──
class MI(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("data", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD), ("extra", ctypes.c_size_t)]


class KI(ctypes.Structure):
    _fields_ = [("vk", wt.WORD), ("scan", wt.WORD), ("flags", wt.DWORD), ("time", wt.DWORD), ("extra", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("mi", MI), ("ki", KI)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def send(*ev):
    a = (INPUT * len(ev))(*ev)
    return u.SendInput(len(ev), a, ctypes.sizeof(INPUT))


def click(x, y):
    u.SetCursorPos(int(x), int(y))
    d, up = INPUT(type=0), INPUT(type=0)
    d.u.mi.flags, up.u.mi.flags = 2, 4
    send(d, up)


def letters(s):
    for ch in s:
        d, up = INPUT(type=1), INPUT(type=1)
        d.u.ki.scan = up.u.ki.scan = ord(ch)
        d.u.ki.flags, up.u.ki.flags = 4, 6
        send(d, up)
        time.sleep(0.01)


# ── windows ──
def title(h):
    b = ctypes.create_unicode_buffer(300)
    u.GetWindowTextW(wt.HWND(h), b, 300)
    return b.value


def klass(h):
    b = ctypes.create_unicode_buffer(100)
    u.GetClassNameW(wt.HWND(h), b, 100)
    return b.value


def pid(h):
    p = wt.DWORD()
    u.GetWindowThreadProcessId(wt.HWND(h), ctypes.byref(p))
    return p.value


def program(h):
    x, name = k32.OpenProcess(0x1000, False, pid(h)), "?"
    if x:
        b, n = ctypes.create_unicode_buffer(500), wt.DWORD(500)
        if k32.QueryFullProcessImageNameW(wt.HANDLE(x), 0, b, ctypes.byref(n)):
            name = os.path.basename(b.value)
        k32.CloseHandle(wt.HANDLE(x))
    return name


def windows():
    out = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, _):
        cloaked = wt.DWORD()
        ctypes.windll.dwmapi.DwmGetWindowAttribute(wt.HWND(h), 14, ctypes.byref(cloaked), 4)
        if u.IsWindowVisible(wt.HWND(h)) and title(h) and not cloaked.value:
            out.append(h)
        return True
    u.EnumWindows(cb, 0)
    return out


def front():
    return u.GetForegroundWindow() or 0


def name(h):
    return f"{program(h)} “{title(h)}” [{klass(h)}]" if h else "none"


def rect(h):
    r = wt.RECT()
    u.GetWindowRect(wt.HWND(h), ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def wait(fn, s=10, step=0.02):
    end = time.time() + s
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(step)
    return None


def close(h):
    u.PostMessageW(h, 0x10, 0, 0)
    if not wait(lambda: not u.IsWindow(wt.HWND(h)), 3):
        subprocess.run(["taskkill", "/F", "/PID", str(pid(h))], capture_output=True)


def window(t, *args):
    p = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HERE / "win.ps1"), "-Title", t, *args], creationflags=0x08000000)
    h = wait(lambda: next((w for w in windows() if title(w) == t), None), 40)
    assert h, f"the window {t} did not open"
    return p, h


def person_in(h):
    """The person clicks into this window and types: it is in front and has the last input."""
    l, t, r, b = rect(h)
    x, y = l + 120, t + 120
    top = u.GetAncestor(u.WindowFromPoint(wt.POINT(x, y)), 2)
    if top != h:                                              # something covers it: push that away first
        u.SetWindowPos(wt.HWND(h), wt.HWND(-1), 0, 0, 0, 0, 0x13)
        u.SetWindowPos(wt.HWND(h), wt.HWND(-2), 0, 0, 0, 0, 0x13)
    click(x, y)
    ok = wait(lambda: front() == h, 1.5)
    letters("abc")
    time.sleep(0.05)
    return bool(ok)


class Lab:
    def __init__(self):
        self.p = subprocess.Popen([sys.executable, str(HERE / "lab2.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, creationflags=0x08000000)

    def ask(self, **m):
        self.p.stdin.write(json.dumps(m) + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline() or '{"ok": false, "say": "ended"}')


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("content-type", "text/html")
        self.end_headers()
        self.wfile.write(b"<title>BUCS page " + self.path.strip("/").encode() + b"</title><h1>hello</h1>")

    def log_message(self, *a):
        pass


def trial(lab, ha, op, arg, busy):
    """One command. busy = the person goes on typing for a second after it."""
    ready = person_in(ha)
    before = {h: title(h) for h in windows()}
    t0 = time.perf_counter()
    if busy:
        threading.Thread(target=lambda: [letters("x") or time.sleep(0.08) for _ in range(12)], daemon=True).start()
    r = lab.ask(op=op, arg=arg)
    def new():
        hs = [h for h in windows() if h not in before and "powershell" not in program(h)]
        return hs or [h for h in windows() if program(h).lower() in ("msedge.exe", "chrome.exe") and before.get(h) != title(h)]
    w = wait(new, 12)
    seen = (time.perf_counter() - t0) * 1000
    at = []
    for pause in (0.4, 0.8, 1.6):
        time.sleep(pause)
        hs = new()
        at.append("F" if front() in hs else "-")
    hs = new()
    text = f"{'busy' if busy else 'calm'} {seen:5.0f} ms {''.join(at)}" + ("" if ready else " (person not ready)") + (f" answered after {r['ms']:.0f} ms" if r["ms"] > 400 else "") + ("" if r.get("ok") or r.get("opened") else f" {r}")
    if not hs:
        text += f" NO WINDOW, in front {name(front())}"
    for h in hs:
        if h not in before:
            close(h)
    time.sleep(0.4)
    return text, at[-1] == "F", (name(hs[0]) if hs else "")


a, ha = window("person", "-X", "560")
lab = Lab()
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_port}/"
part = sys.argv[1]
if part == "names":
    import comtypes.client
    it = comtypes.client.CreateObject("Shell.Application", dynamic=True).NameSpace("shell:AppsFolder").Items()
    rows = [(it.Item(i).Name, it.Item(i).Path) for i in range(it.Count)]
    for k in range(0, len(rows), 60):
        note(f"start menu {k}", "\n".join(f"{n} | {p}" for n, p in rows[k:k + 60]))
else:
    todo = {"apps": [("app", n) for n in ("notepad", "calculator", "paint", "file explorer", "task manager", "settings", "control panel", "terminal")],
            "pages": [("folder", "downloads"), ("folder", "documents"), ("page", url + "one"), ("page", url + "two"), ("tab", url + "three"), ("tab", url + "four")]}[part]
    out, front_calm, front_busy, n = [], 0, 0, 0
    for op, arg in todo:
        for busy in (False, True):
            t, ok, who = trial(lab, ha, op, arg, busy)
            n += not busy
            front_calm += ok and not busy
            front_busy += ok and busy
            out.append(f"{op} {arg.replace(url, '/')}: {t}   {who}")
    note(f"{part}: in front at the end, calm {front_calm} of {n}, busy {front_busy} of {n}", "\n".join(out))
a.kill()
os._exit(0)
