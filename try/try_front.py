"""Experiment, on GitHub's Windows only: who gets a window to the front while a person works in another one, and do programs that a
background program starts come to the front at all? The person is real input (mouse and keyboard through SendInput)."""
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
        self.p = subprocess.Popen([sys.executable, str(HERE / "lab.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, creationflags=0x08000000)

    def ask(self, **m):
        self.p.stdin.write(json.dumps(m) + "\n")
        self.p.stdin.flush()
        box = []
        t = threading.Thread(target=lambda: box.append(self.p.stdout.readline()), daemon=True)
        t.start()
        t.join(12)
        if not box:
            self.p.kill()
            self.__init__()
            return {"ok": False, "error": "no answer in 12 s", "ms": 12000}
        return json.loads(box[0] or '{"ok": false, "error": "ended"}')


def lock():
    v = wt.DWORD()
    u.SystemParametersInfoW(0x2000, 0, ctypes.byref(v), 0)
    return v.value


part = sys.argv[1]
if part == "env":
    v = sys.getwindowsversion()
    note("environment", f"Windows {v.major}.{v.minor}.{v.build} · screen {u.GetSystemMetrics(0)}×{u.GetSystemMetrics(1)} · front lock {lock()} ms · taskbar {bool(u.FindWindowW('Shell_TrayWnd', None))}\n"
         f"in front: {name(front())}\n" + "\n".join("  " + name(h) for h in windows()))

elif part == "ways":
    a, ha = window("person", "-X", "20")
    b, hb = window("other", "-X", "500")
    lab, out = Lab(), []
    wp = person_in(ha)
    for way in ("plain", "today", "empty_mouse", "switch"):
        ms, ok, bad, ready = [], 0, [], 0
        for i in range(25):
            if not person_in(ha):
                bad.append("the person's window was not in front: " + name(front()))
                continue
            ready += 1
            r = lab.ask(op="front", way=way, hwnd=hb)
            good = r.get("ok") and front() == hb
            ok += bool(good)
            ms.append(r["ms"])
            if not good:
                bad.append(name(front()) + (" " + r["error"] if r.get("error") else ""))
        out.append(f"{way:12} {ok:2} of {ready} to the front, median {statistics.median(ms) if ms else 0:.0f} ms, slowest {max(ms or [0]):.0f} ms" + (f" · in front instead: {bad[-1]}" if bad else ""))
    note("ways to the front while a person works in another window", f"person ready: {wp}\n" + "\n".join(out))
    a.kill()
    # the same while the person's program does not answer
    c, hc = window("busy person", "-X", "20", "-Busy", "3")
    out = []
    for way in ("today", "empty_mouse", "switch"):
        ms, ok = [], 0
        for i in range(4):
            click(140, 160)
            time.sleep(0.7)
            r = lab.ask(op="front", way=way, hwnd=hb)
            ok += bool(r.get("ok") and front() == hb)
            ms.append(r["ms"])
        out.append(f"{way:12} {ok} of 4 to the front, ms {ms}, now in front {name(front())}")
    note("the same while the program in front does not answer", "\n".join(out))
    b.kill(), c.kill()

elif part == "start":
    a, ha = window("person", "-X", "20")
    lab, out = Lab(), []

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("content-type", "text/html")
            self.end_headers()
            self.wfile.write(b"<title>BUCS page</title><h1>hello</h1>")

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    import comtypes.client
    apps = {}
    it = comtypes.client.CreateObject("Shell.Application", dynamic=True).NameSpace("shell:AppsFolder").Items()
    for i in range(it.Count):
        apps[it.Item(i).Name.lower()] = it.Item(i).Path
    folder = str(ROOT / "docs")
    url = f"http://127.0.0.1:{srv.server_port}/"
    for label, how, arg, n in (("notepad.exe (spoken “open notepad”)", "popen", "notepad.exe", 5), ("Notepad from the Start menu (hands)", "startfile", "shell:AppsFolder\\" + apps.get("notepad", "?"), 5),
                               ("a folder", "startfile", folder, 4), ("a web page", "web", url, 3)):
        rows = []
        for i in range(n):
            ready = person_in(ha)
            before = set(windows())
            t0 = time.perf_counter()
            r = lab.ask(op="start", how=how, arg=arg)
            w = wait(lambda: next((h for h in windows() if h not in before), None), 20)
            seen = (time.perf_counter() - t0) * 1000
            if not w:
                rows.append(f"no window ({r}), in front {name(front())}")
                continue
            at = []
            for pause in (0.3, 0.7, 1.5):
                time.sleep(pause)
                at.append("front" if front() == w else "behind")
            rows.append(f"{seen:.0f} ms {'/'.join(at)}" + ("" if ready else " (person not ready)"))
            if i == 0:
                rows[-1] += f" {name(w)}"
            if at[-1] == "behind":
                r = lab.ask(op="front", way="empty_mouse", hwnd=w)
                rows[-1] += f" → empty mouse: {'front' if r.get('ok') else 'still behind'} {r['ms']} ms"
            if how != "web":
                close(w)
                time.sleep(0.3)
        out.append(label + ":\n    " + "\n    ".join(rows))
    note("programs started by a background program while a person works", "\n".join(out))
    a.kill()

elif part == "again":
    # the check that failed once: put the cursor into a field of a window, then type, 25 times
    sys.path.insert(0, str(ROOT))
    import asyncio
    import reflex

    async def go():
        a, ha = window("person", "-X", "20")
        b, hb = window("other", "-X", "500")
        h, rows, ok = reflex.Hands(), [], 0
        for i in range(25):
            person_in(ha) if i % 2 else None
            v = await h.ask("read", hwnd=hb)
            n = next((x["id"] for x in v.get("items") or [] if x["name"] == "Notes"), -1)
            f = await h.ask("act", n=n, do="focus")
            r = await h.ask("type", 30, text=f"line {i} ", hwnd=hb)
            if r.get("ok"):
                ok += 1
            else:
                rows.append(f"round {i} ({'person' if i % 2 else 'nobody'} before): focus {f}, type {r.get('error')}, in front {name(front())}")
        v = await h.ask("read", hwnd=hb)
        got = next((x.get("value", "") for x in v.get("items") or [] if x["name"] == "Notes"), "")
        note("focus and type, 25 times", f"{ok} of 25 worked; the field holds {got.count('line')} lines\n" + "\n".join(rows[:12]))
        h.close()
        a.kill(), b.kill()
    asyncio.run(go())
