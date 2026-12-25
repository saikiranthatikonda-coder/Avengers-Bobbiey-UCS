"""What frontmac.py answers on a real Mac. ax.py = all parts one after the other, each in its own process with a time limit."""
import ctypes
import faulthandler
import subprocess
import sys
import tempfile
import time
from ctypes import c_bool, c_double, c_int32, c_uint16, c_uint32, c_uint64
from ctypes import c_void_p as P
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import frontmac as fm

CG = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
CG.CGEventCreateKeyboardEvent.restype, CG.CGEventCreateKeyboardEvent.argtypes = P, [P, c_uint16, c_bool]
CG.CGEventSetFlags.argtypes, CG.CGEventPost.argtypes = [P, c_uint64], [c_uint32, P]
OUT = []


def key(code, flags=0):
    for down in (True, False):
        e = CG.CGEventCreateKeyboardEvent(None, code, down)
        CG.CGEventSetFlags(e, flags)
        CG.CGEventPost(0, e)
        time.sleep(0.03)
    time.sleep(0.6)


CMD = 0x100000


def say(what):
    t0 = time.perf_counter()
    c = fm.cursor()
    ms = (time.perf_counter() - t0) * 1000
    c.pop("hwnd", None)
    OUT.append(f"{what}: {ms:.0f} ms {c}")
    return c


def raw(what="raw"):
    app = fm._app(fm.program()[0])
    e = fm._attr(app, "AXFocusedUIElement") if app else None
    row = []
    for _ in range(7):
        if e is None:
            break
        row.append("/".join(filter(None, (fm._text(e, a) for a in ("AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXIdentifier"))))[:90])
        e = fm._attr(e, "AXParent")
    OUT.append(f"{what}: " + " < ".join(row))


def spot(e):
    p, s = (c_double * 2)(), (c_double * 2)()
    a, b = fm._attr(e, "AXPosition"), fm._attr(e, "AXSize")
    if a is None or b is None:
        return None
    fm._lib[0].AXValueGetValue(a.p, 1, p)
    fm._lib[0].AXValueGetValue(b.p, 2, s)
    return p[0] + s[0] / 2, p[1] + s[1] / 2


def click_at(what, e):
    xy = spot(e) if e else None
    if not xy:
        OUT.append(f"{what}: no position")
        return
    t0 = time.perf_counter()
    u = fm.under(*xy)
    OUT.append(f"{what} at {xy}: {(time.perf_counter() - t0) * 1000:.0f} ms {u}")


def textedit():
    subprocess.run(["open", "-a", "TextEdit"], timeout=20)
    time.sleep(5)
    key(53)
    key(45, CMD)                                              # a new document
    say("new document")
    for c in (4, 14, 37, 37, 31):                             # hello
        key(c)
    key(13, CMD)                                              # close it
    time.sleep(2)
    say("the question about keeping it")
    raw()
    app = fm._app(fm.program()[0])
    win = fm._attr(app, "AXFocusedWindow")
    OUT.append("window: " + str([(fm._text(x, "AXRole"), fm._name(x)) for x in fm._many(win, "AXChildren", 12)]) + " default " + str(bool(fm._attr(win, "AXDefaultButton"))))
    for sheet in [x for x in fm._many(win, "AXChildren", 40) if fm._text(x, "AXRole") == "AXSheet"][:1]:
        kids = fm._many(sheet, "AXChildren", 20)
        OUT.append("sheet: " + str([(fm._text(x, "AXRole"), fm._name(x)) for x in kids]) + " default " + str(bool(fm._attr(sheet, "AXDefaultButton"))))
        for x in kids:
            if fm._text(x, "AXRole") == "AXButton":
                click_at("a click on " + fm._name(x), x)
    key(53)


def finder():
    d = Path(tempfile.mkdtemp())
    (d / "keep me.txt").write_text("x", encoding="utf-8")
    subprocess.run(["open", "-R", str(d / "keep me.txt")], timeout=20)
    time.sleep(5)
    say("a file selected in the Finder")
    raw()


def page(app):
    if not Path(f"/Applications/{app}.app").exists():
        OUT.append(f"{app} is not installed")
        return
    d = Path(tempfile.mkdtemp())
    (d / "p.html").write_text('<title>Shop</title><h1>Your order</h1><form><label>Name <input id=a></label> <button type=button style="font-size:40px">Pay now</button></form>'
                              '<p>Do you want to send these 3 letters?</p><button id=y>Yes</button>'
                              '<script>const f=q=>document.querySelector(q).focus();setTimeout(()=>f("#a"),500);setTimeout(()=>f("button"),14000);setTimeout(()=>f("#y"),22000)</script>', encoding="utf-8")
    t0 = time.time()
    subprocess.run(["open", "-a", app, str(d / "p.html")], timeout=20)
    time.sleep(9)
    say(f"{app}, a field")
    raw()
    time.sleep(max(0, 17 - (time.time() - t0)))
    say("“Pay now” has the keyboard")
    raw()
    a = fm._app(fm.program()[0])
    e = fm._attr(a, "AXFocusedUIElement")
    click_at("a click on it", e)
    time.sleep(max(0, 25 - (time.time() - t0)))
    say("“Yes” has the keyboard")


PARTS = {"textedit": textedit, "finder": finder, "safari": lambda: page("Safari"), "chrome": lambda: page("Google Chrome")}
if len(sys.argv) > 1:
    faulthandler.dump_traceback_later(50, exit=True)
    try:
        PARTS[sys.argv[1]]()
    except Exception as e:
        OUT.append(f"{type(e).__name__}: {e}")
    print("\n".join(OUT), flush=True)
else:
    print(f"::notice title=Allowed::{fm.allowed()} {fm.program()}", flush=True)
    for name in PARTS:
        try:
            r = subprocess.run([sys.executable, "-u", __file__, name], capture_output=True, text=True, timeout=70)
            text = (r.stdout + ("\nSTDERR " + r.stderr[-900:] if r.stderr.strip() else ""))
        except subprocess.TimeoutExpired as e:
            text = f"no end after 70 s: {str(e.stdout)[-600:]}"
        print(f"::notice title={name}::" + text.replace("%", "%25").replace("\r", "").replace("\n", "%0A"), flush=True)
