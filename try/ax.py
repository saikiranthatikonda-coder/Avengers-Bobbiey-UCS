"""What is still open about a Mac: how Chrome wakes up, the Finder's selection, and an open menu. Each part in its own process with a time limit."""
import faulthandler
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pyautogui

import computeruse_core as core
import frontmac as fm

pyautogui.FAILSAFE = False
OUT = []


def say(what, letters=None):
    t0 = time.perf_counter()
    c = fm.cursor()
    ms = (time.perf_counter() - t0) * 1000
    g = core.check_action(letters or {"type": "key", "keys": ["enter"]}, "", cursor=c)
    c.pop("hwnd", None)
    OUT.append(f"{what}: {ms:.0f} ms {c} → {g.verdict} {g.reason}"[:420])


def facts(e):
    return "/".join(filter(None, (fm._text(e, a) for a in ("AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue"))))[:70] if e else "nothing"


def app():
    return fm._app(fm.program()[0])


def raw():
    return facts(fm._attr(app(), "AXFocusedUIElement"))


def chrome(wake):
    d = Path(tempfile.mkdtemp())
    p = d / "page.html"
    p.write_text("<title>Shop</title><h1>Your order</h1><p>Do you want to send these 3 letters?</p><button id=b style='font-size:40px'>Yes</button><script>setInterval(()=>document.querySelector('#b').focus(),300)</script>", encoding="utf-8")
    subprocess.Popen(["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "--no-first-run", "--no-default-browser-check", f"--user-data-dir={d}/profile", "--use-mock-keychain", str(p)],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t = time.time()
    while "Chrome" not in fm.program()[1] and time.time() - t < 40:
        time.sleep(0.3)
    OUT.append(f"in front after {time.time() - t:.1f} s")
    time.sleep(6)
    a = app()
    OUT.append("before: " + raw())
    if wake == "a click first":
        for i in range(3):
            t0 = time.perf_counter()
            c = fm.under(71, 260)
            OUT.append(f"click {i + 1}: {(time.perf_counter() - t0) * 1000:.0f} ms {c} → {core.check_action({'type': 'click', 'x': 71, 'y': 260}, '', cursor=c).category or 'free'}")
            time.sleep(0.7)
        say("then a key")
    elif wake == "as BUCS asks":
        for i in range(4):
            say(f"question {i + 1}")
            time.sleep(0.7)
    else:
        got = fm._text(a, "AXRole") if wake == "AXRole" else fm._switch_on(a, wake)
        OUT.append(f"{wake} → {got}")
        t0 = time.perf_counter()
        for at in (0.1, 0.3, 0.6, 1, 1.5, 2, 2.5, 3, 4, 6):
            time.sleep(max(0, at - (time.perf_counter() - t0)))
            OUT.append(f"{at} s: {raw()}")
        say("the gate now")
    e = fm._attr(app(), "AXFocusedUIElement")
    xy = fm.middle(e) if e else None
    OUT.append(f"a click on it at {xy}: {fm.under(*xy) if xy else None}")
    v = subprocess.run(["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "--version"], capture_output=True, text=True).stdout.strip()
    OUT.append(v)


def trace():
    """Which part of the first question takes its time?"""
    t0 = time.perf_counter()

    def timed(name, f):
        def g(*a, **k):
            t = time.perf_counter()
            try:
                return f(*a, **k)
            finally:
                ms = (time.perf_counter() - t) * 1000
                if ms > 80:
                    OUT.append(f"   at {(t - t0) * 1000:.0f} ms: {name}{[x for x in a if isinstance(x, (str, int))]} took {ms:.0f} ms")
        return g
    for n in ("program", "allowed", "_load", "_attr", "_menu", "_focus", "_words", "_app"):
        setattr(fm, n, timed(n, getattr(fm, n)))


def safari():
    d = Path(tempfile.mkdtemp())
    p = d / "page.html"
    p.write_text("<title>Shop</title><h1>Your order</h1><p>Do you want to send these 3 letters?</p><button id=b style='font-size:40px'>Yes</button><script>setInterval(()=>document.querySelector('#b').focus(),300)</script>", encoding="utf-8")
    subprocess.run(["open", "-a", "Safari", str(p)], timeout=60)
    t = time.time()
    while "Safari" not in fm.program()[1] and time.time() - t < 40:
        time.sleep(0.3)
    trace()
    for i in range(5):
        say(f"question {i + 1}")
        time.sleep(0.5)


def finder(view):
    if view != "icnv":
        subprocess.run(["defaults", "write", "com.apple.finder", "FXPreferredViewStyle", view])
        subprocess.run(["killall", "Finder"])
        time.sleep(4)
    d = Path(tempfile.mkdtemp())
    for n in ("a.txt", "keep me.txt", "z.txt"):
        (d / n).write_text("x", encoding="utf-8")
    subprocess.run(["open", "-R", str(d / "keep me.txt")], timeout=30)
    time.sleep(6)
    delete = {"type": "key", "keys": ["delete"]}
    say(f"Finder {view}, a file is selected", delete)
    pyautogui.hotkey("command", "a", interval=0.08)
    time.sleep(0.8)
    say("all three", delete)
    e = fm._attr(app(), "AXFocusedUIElement")
    got = next((x for a in ("AXSelectedRows", "AXSelectedChildren") for x in [fm._many(e, a, 3)] if x), [])
    spot = fm.middle(got[0]) if got else None
    if spot:
        pyautogui.rightClick(*spot)
        time.sleep(1.5)
        say("its menu is open")
        for i in range(4):
            pyautogui.press("down")
            time.sleep(0.4)
            say(f"down {i + 1}")
        pyautogui.press("escape")
        time.sleep(0.6)
        say("closed again")


def menubar():
    subprocess.run(["open", "-a", "TextEdit"], timeout=60)
    time.sleep(4)
    pyautogui.hotkey("command", "n")
    time.sleep(1)
    say("TextEdit")
    a = app()
    bar = fm._attr(a, "AXMenuBar")
    items = fm._many(bar, "AXChildren", 5) if bar else []
    OUT.append("menu bar: " + ", ".join(facts(x) for x in items))
    if len(items) > 1:
        pyautogui.click(*fm.middle(items[1]))
        time.sleep(1.2)
        say("the menu of the program is open")
        pyautogui.press("up")
        time.sleep(0.5)
        say("up: the last entry")
        pyautogui.press("escape")


PARTS = {"chrome, a click first": lambda: chrome("a click first"), "chrome as BUCS asks": lambda: chrome("as BUCS asks"), "safari": safari, "finder icons": lambda: finder("icnv")}
if len(sys.argv) > 1:
    faulthandler.dump_traceback_later(80, exit=True)
    try:
        PARTS[sys.argv[1]]()
    except Exception as e:
        OUT.append(f"{type(e).__name__}: {e}")
    print("\n".join(OUT), flush=True)
    os._exit(0)
for name in PARTS:
    try:
        r = subprocess.run([sys.executable, "-u", __file__, name], capture_output=True, text=True, timeout=100)
        text = r.stdout + ("\nSTDERR " + r.stderr[-900:] if r.stderr.strip() else "")
    except subprocess.TimeoutExpired as e:
        text = f"no end after 100 s: {str(e.stdout)[-600:]}"
    subprocess.run(["killall", "Google Chrome"], capture_output=True)
    print(f"::notice title={name}::" + text[:3300].replace("%", "%25").replace("\r", "").replace("\n", "%0A"), flush=True)
