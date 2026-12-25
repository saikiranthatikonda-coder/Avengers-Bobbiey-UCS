"""What is still open about a Mac: the Finder's selection, buttons of web pages, Chrome, and an open menu. Each part in its own process with a time limit."""
import ctypes
import faulthandler
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pyautogui

import frontmac as fm

pyautogui.FAILSAFE = False
OUT = []


def say(what):
    t0 = time.perf_counter()
    c = fm.cursor()
    ms = (time.perf_counter() - t0) * 1000
    c.pop("hwnd", None)
    OUT.append(f"{what}: {ms:.0f} ms {c}")


def facts(e):
    return "/".join(filter(None, (fm._text(e, a) for a in ("AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXFilename"))))[:70]


def tree(e, depth=3, most=5):
    if depth == 0:
        return facts(e)
    kids = [tree(x, depth - 1, most) for x in fm._many(e, "AXChildren", most)]
    return facts(e) + (" [" + ", ".join(kids) + "]" if kids else "")


def focused():
    app = fm._app(fm.program()[0])
    return fm._attr(app, "AXFocusedUIElement") if app else None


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
    say(f"Finder {view}, a file is selected")
    e = focused()
    if e is None:
        return
    for a in ("AXSelectedRows", "AXSelectedChildren", "AXSelectedCells"):
        got = fm._many(e, a, 3)
        OUT.append(f"{a}: {len(got)} " + " · ".join(tree(x) for x in got)[:300])
    if view == "icnv":
        got = fm._many(e, "AXSelectedChildren", 1)
        spot = fm.middle(got[0]) if got else None
        OUT.append(f"under it at {spot}: {fm.under(*spot) if spot else None}")
        if spot:
            pyautogui.rightClick(*spot)
            time.sleep(1.5)
            say("its menu is open")
            pyautogui.press("down")
            time.sleep(0.6)
            say("the first entry is chosen")
            app = fm._app(fm.program()[0])
            OUT.append("focus " + (facts(focused()) if focused() else "none") + "; parts of the program: " + ", ".join(facts(x) for x in fm._many(app, "AXChildren", 12)))
            f = focused()
            while f:
                sel = fm._many(f, "AXSelectedChildren", 3)
                OUT.append("chosen in " + facts(f) + ": " + ", ".join(facts(x) for x in sel))
                f = fm._attr(f, "AXParent") if len(OUT) < 14 else None
            pyautogui.press("escape")


def page(what, button):
    d = Path(tempfile.mkdtemp())
    p = d / (("yes" if "Yes" in button else "pay") + ".html")
    p.write_text(f"<title>Shop</title><h1>Your order</h1><p>Do you want to send these 3 letters?</p><button id=b style='font-size:40px'>{button}</button><script>setInterval(()=>document.querySelector('#b').focus(),300)</script>", encoding="utf-8")
    if what == "Safari":
        subprocess.run(["open", "-a", "Safari", str(p)], timeout=60)
    else:
        subprocess.Popen(["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "--no-first-run", "--no-default-browser-check", f"--user-data-dir={d}/profile", "--use-mock-keychain", str(p)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(40):
        time.sleep(0.5)
        if what in fm.program()[1]:
            break
    time.sleep(5)
    say(f"{what}: “{button}” has the keyboard")
    say("asked again")
    if what != "Safari":
        app = fm._app(fm.program()[0])
        cf = fm._lib[1]
        yes = ctypes.c_void_p.in_dll(cf, "kCFBooleanTrue")
        for name in ("AXManualAccessibility", "AXEnhancedUserInterface"):
            n = cf.CFStringCreateWithCString(None, name.encode(), fm.UTF8)
            err = fm._lib[0].AXUIElementSetAttributeValue(app.p, n, yes)
            time.sleep(1.5)
            say(f"{name} → {err}")
    e = focused()
    xy = fm.middle(e) if e else None
    OUT.append(f"a click on it at {xy}: {fm.under(*xy) if xy else None}")
    OUT.append("frames: " + facts(e) if e else "no focus")


PARTS = {"finder icons": lambda: finder("icnv"), "finder list": lambda: finder("Nlsv"), "safari pay": lambda: page("Safari", "Pay now"), "safari yes": lambda: page("Safari", "Yes"), "chrome yes": lambda: page("Google Chrome", "Yes")}
if len(sys.argv) > 1:
    faulthandler.dump_traceback_later(80, exit=True)
    try:
        PARTS[sys.argv[1]]()
    except Exception as e:
        OUT.append(f"{type(e).__name__}: {e}")
    print("\n".join(OUT), flush=True)
else:
    for name in PARTS:
        try:
            r = subprocess.run([sys.executable, "-u", __file__, name], capture_output=True, text=True, timeout=100)
            text = r.stdout + ("\nSTDERR " + r.stderr[-900:] if r.stderr.strip() else "")
        except subprocess.TimeoutExpired as e:
            text = f"no end after 100 s: {str(e.stdout)[-600:]}"
        print(f"::notice title={name}::" + text.replace("%", "%25").replace("\r", "").replace("\n", "%0A"), flush=True)
