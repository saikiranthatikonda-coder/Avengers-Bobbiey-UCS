"""Can a program ask macOS which control has the keyboard, and what is under a point? Reads only."""
import ctypes
import subprocess
import tempfile
import time
import traceback
from ctypes import POINTER, byref, c_bool, c_char_p, c_double, c_float, c_int32, c_long, c_uint32, c_ulong
from ctypes import c_void_p as P
from pathlib import Path

AX = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
CF = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
for lib, name, res, args in (
        (AX, "AXIsProcessTrusted", c_bool, []), (AX, "AXUIElementCreateSystemWide", P, []), (AX, "AXUIElementCreateApplication", P, [c_int32]),
        (AX, "AXUIElementCopyAttributeValue", c_int32, [P, P, POINTER(P)]), (AX, "AXUIElementCopyElementAtPosition", c_int32, [P, c_float, c_float, POINTER(P)]),
        (AX, "AXUIElementSetMessagingTimeout", c_int32, [P, c_float]), (AX, "AXUIElementGetPid", c_int32, [P, POINTER(c_int32)]),
        (AX, "AXValueGetValue", c_bool, [P, c_uint32, P]), (AX, "AXUIElementSetAttributeValue", c_int32, [P, P, P]),
        (CF, "CFStringCreateWithCString", P, [P, c_char_p, c_uint32]), (CF, "CFStringGetCString", c_bool, [P, c_char_p, c_long, c_uint32]),
        (CF, "CFGetTypeID", c_ulong, [P]), (CF, "CFStringGetTypeID", c_ulong, []), (CF, "CFArrayGetTypeID", c_ulong, []),
        (CF, "CFArrayGetCount", c_long, [P]), (CF, "CFArrayGetValueAtIndex", P, [P, c_long]), (CF, "CFRelease", None, [P])):
    f = getattr(lib, name)
    f.restype, f.argtypes = res, args
UTF8 = 0x08000100


def note(title, text, level="notice"):
    print(f"::{level} title={title}::" + str(text).replace("%", "%25").replace("\r", "").replace("\n", "%0A"), flush=True)


def cf(s):
    return CF.CFStringCreateWithCString(None, s.encode(), UTF8)


def attr(el, name):
    v = P()
    err = AX.AXUIElementCopyAttributeValue(el, cf(name), byref(v))
    return (v.value, err)


def text(v):
    if not v or CF.CFGetTypeID(v) != CF.CFStringGetTypeID():
        return None
    buf = ctypes.create_string_buffer(4000)
    return buf.value.decode("utf-8", "replace") if CF.CFStringGetCString(v, buf, 4000, UTF8) else ""


def facts(el):
    out = {k: text(attr(el, "AX" + k)[0]) for k in ("Role", "Subrole", "Title", "Description", "PlaceholderValue", "Help", "Identifier")}
    v = text(attr(el, "AXValue")[0])
    pid = c_int32()
    AX.AXUIElementGetPid(el, byref(pid))
    pos, size = (c_double * 2)(), (c_double * 2)()
    p, _ = attr(el, "AXPosition")
    s, _ = attr(el, "AXSize")
    if p:
        AX.AXValueGetValue(p, 1, pos)
    if s:
        AX.AXValueGetValue(s, 2, size)
    return {**{k: v for k, v in out.items() if v}, **({"value": v[:60]} if v else {}), "pid": pid.value, "rect": [round(x) for x in (*pos, *size)]}


def kids(el, name="AXChildren"):
    v, _ = attr(el, name)
    if not v or CF.CFGetTypeID(v) != CF.CFArrayGetTypeID():
        return []
    return [CF.CFArrayGetValueAtIndex(v, i) for i in range(CF.CFArrayGetCount(v))]


def focused():
    t0 = time.perf_counter()
    top = AX.AXUIElementCreateSystemWide()
    AX.AXUIElementSetMessagingTimeout(top, 1.5)
    el, err = attr(top, "AXFocusedUIElement")
    ms = (time.perf_counter() - t0) * 1000
    chain, e = [], el
    for _ in range(6):
        if not e:
            break
        chain.append(facts(e))
        e, _ = attr(e, "AXParent")
    return el, err, ms, chain


def tell(title):
    el, err, ms, chain = focused()
    note(title, f"error {err}, {ms:.1f} ms\n" + "\n".join("  " * i + str(c) for i, c in enumerate(chain)))
    return el, chain


def windows_of_front():
    top = AX.AXUIElementCreateSystemWide()
    app, err = attr(top, "AXFocusedApplication")
    if not app:
        return f"no focused program, error {err}"
    win, err = attr(app, "AXFocusedWindow")
    out = [f"program {facts(app)}", f"window {facts(win) if win else err}"]
    if win:
        for k in kids(win)[:12]:
            out.append("   " + str(facts(k)))
            for kk in kids(k)[:8]:
                out.append("      " + str(facts(kk)))
    return "\n".join(out)


def at(x, y):
    t0 = time.perf_counter()
    top, el = AX.AXUIElementCreateSystemWide(), P()
    err = AX.AXUIElementCopyElementAtPosition(top, x, y, byref(el))
    return f"at {x},{y}: error {err}, {(time.perf_counter() - t0) * 1000:.1f} ms, {facts(el.value) if el.value else None}"


def step(name, fn):
    try:
        fn()
    except Exception:
        note(name, traceback.format_exc()[-900:], "error")


def textedit():
    f = Path(tempfile.mkdtemp()) / "letter.txt"
    f.write_text("a letter", encoding="utf-8")
    subprocess.run(["open", "-a", "TextEdit", str(f)])
    time.sleep(6)
    tell("TextEdit")


def dialog():
    p = subprocess.Popen(["osascript", "-e", 'tell current application to activate', "-e", 'display dialog "Do you want to delete all 12 files?" buttons {"No", "Yes"} default button "Yes" with title "Files"'])
    time.sleep(4)
    _, chain = tell("A question with two buttons")
    note("The window of the question", windows_of_front())
    r = next((c["rect"] for c in chain if c.get("Role") == "AXButton"), None)
    if r:
        note("Under a point", at(r[0] + r[2] / 2, r[1] + r[3] / 2))
    p.kill()


def finder():
    d = Path(tempfile.mkdtemp())
    (d / "keep me.txt").write_text("x", encoding="utf-8")
    subprocess.run(["open", "-R", str(d / "keep me.txt")])
    time.sleep(5)
    tell("A file selected in Finder")


def page(app):
    d = Path(tempfile.mkdtemp())
    (d / "p.html").write_text('<title>Shop</title><h1>Your order</h1><form><label>Name <input id=a></label><button type=submit autofocus style="font-size:40px">Pay now</button></form>'
                              '<script>setTimeout(()=>document.querySelector("button").focus(),1500)</script>', encoding="utf-8")
    subprocess.run(["open", "-a", app, str(d / "p.html")])
    time.sleep(12)
    tell(f"{app}: the cursor on a button of a web page")
    time.sleep(2)
    _, chain = tell(f"{app}: asked again")
    r = next((c["rect"] for c in chain if c.get("Role") == "AXButton"), None)
    note(f"{app}: under a point", at(r[0] + r[2] / 2, r[1] + r[3] / 2) if r else at(400, 400) + "\n" + at(100, 300))


note("Allowed", f"AXIsProcessTrusted: {AX.AXIsProcessTrusted()}, macOS {subprocess.run(['sw_vers', '-productVersion'], capture_output=True, text=True).stdout.strip()}")
step("dialog", dialog)
step("textedit", textedit)
step("finder", finder)
step("safari", lambda: page("Safari"))
step("chrome", lambda: page("Google Chrome"))
