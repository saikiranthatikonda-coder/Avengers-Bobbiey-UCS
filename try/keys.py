"""Can a key be given to one program instead of to whatever is in front, and who really has the keyboard? (GitHub's Macs only)"""
import ctypes, http.server, json, os, platform, subprocess, sys, tempfile, threading, time, unicodedata
from ctypes import c_bool, c_int32, c_uint16, c_uint32, c_ulong, c_uint64
from ctypes import c_void_p as Ptr
from pathlib import Path
sys.path[:0] = [os.getcwd(), os.path.join(os.getcwd(), "tools")]
import pyautogui
import frontmac as fm
import real_checks as rc
pyautogui.FAILSAFE = False
WHERE, UNC = f"macOS {platform.mac_ver()[0]} {platform.machine()}", "UserNotificationCenter"
MIXED = "Hello wörld, ₹500 – “quoted” नमस्ते తెలుగు 😀 ok"
LONG = "The quick brown fox jumps over the lazy dog, 0123456789 times; it's (really) fine: a/b-c_d=e+f! " * 6
LINES = "\n".join(f"line {n:02d}" for n in range(30))
T0 = time.time()


def note(title, ok, text):
    print(f"::{'notice' if ok else 'error'} title={title} · {WHERE}::" + text.replace("%", "%25").replace("\r", " ").replace("\n", "%0A")[:3900], flush=True)


for k in ("SmartQuotes", "SmartDashes", "CheckSpellingWhileTyping", "CorrectSpellingAutomatically", "TextReplacement", "SmartCopyPaste", "DataDetectors", "SmartLinks"):
    subprocess.run(["defaults", "write", "com.apple.TextEdit", k, "-bool", "false"])
for k in ("NSAutomaticSpellingCorrectionEnabled", "NSAutomaticCapitalizationEnabled", "NSAutomaticPeriodSubstitutionEnabled", "NSAutomaticQuoteSubstitutionEnabled", "NSAutomaticDashSubstitutionEnabled", "NSAutomaticTextCompletionEnabled", "NSAutomaticInlinePredictionEnabled"):
    subprocess.run(["defaults", "write", "-g", k, "-bool", "false"])

cg = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
for f, r, a in (("CGEventCreateKeyboardEvent", Ptr, [Ptr, c_uint16, c_bool]), ("CGEventKeyboardSetUnicodeString", None, [Ptr, c_ulong, Ptr]), ("CGEventPost", None, [c_uint32, Ptr]),
                ("CGEventPostToPid", None, [c_int32, Ptr]), ("CGEventSetFlags", None, [Ptr, c_uint64]), ("AXUIElementPerformAction", c_int32, [Ptr, Ptr])):
    getattr(cg, f).restype, getattr(cg, f).argtypes = r, a
fm.allowed()


def post(units: bytes, code=0, pid=0):
    for down in (True, False):
        e = fm.Ref(cg.CGEventCreateKeyboardEvent(None, code, down))
        cg.CGEventSetFlags(e.p, 0)
        if units:
            cg.CGEventKeyboardSetUnicodeString(e.p, len(units) // 2, (c_uint16 * (len(units) // 2)).from_buffer_copy(units))
        cg.CGEventPostToPid(pid, e.p) if pid else cg.CGEventPost(0, e.p)


def pieces(text, most):
    out, now = [], ""
    for c in text:
        joined = now and (unicodedata.category(c) in ("Mn", "Mc", "Me") or c in "\u200d\ufe0f" or now[-1] == "\u200d" or unicodedata.name(now[-1], "").endswith("VIRAMA"))
        if now and not joined and len((now + c).encode("utf-16-le")) // 2 > most:
            out.append(now); now = ""
        now += c
    return out + [now] if now else out


def put(text, pid=0, most=16, pause=0.003):
    for n, line in enumerate(text.split("\n")):
        if n: post(b"", 36, pid); time.sleep(pause)
        for p in pieces(line, most):
            post(p.encode("utf-16-le"), 0, pid); time.sleep(pause)


def raw(e, name="AXValue"):
    v, cf = fm._attr(e, name) if e else None, fm._lib[1]
    if v is None or cf.CFGetTypeID(v.p) != cf.CFStringGetTypeID(): return ""
    buf = ctypes.create_string_buffer(60000)
    return buf.value.decode("utf-8", "replace") if cf.CFStringGetCString(v.p, buf, 60000, fm.UTF8) else ""


def find(root, want, most=120):
    todo, n = [root] if root else [], 0
    while todo and n < most:
        e = todo.pop(0); n += 1
        if want(e): return e
        todo += fm._many(e, "AXChildren", 40)


def dismiss():
    """The machine's own questions are answered with No; Escape does not close them."""
    for _ in range(4):
        pid, name = fm.program()
        if name != UNC: return
        no = find(fm._app(pid), lambda e: fm._text(e, "AXRole") == "AXButton" and fm._text(e, "AXTitle").replace("’", "'") in ("Don't Allow", "Cancel", "Not Now", "Later"))
        if no: cg.AXUIElementPerformAction(no.p, fm._word("AXPress"))
        else: pyautogui.press("escape")
        time.sleep(0.8)


def front(app, seconds=40):
    end = time.time() + seconds
    while time.time() < end:
        pid, name = fm.program()
        if name == app: return pid
        if name == UNC: dismiss()
        else: subprocess.run(["osascript", "-e", f'tell application "{app}" to activate'], capture_output=True, timeout=20) if time.time() > end - seconds / 2 else None
        time.sleep(0.3)
    return 0


def windows():
    ax, cf = fm._lib
    screen, n, out = fm.Ref(ax.CGWindowListCopyWindowInfo(1, 0)), ctypes.c_int64(), []
    for i in range(cf.CFArrayGetCount(screen.p) if screen.p else 0):
        w = cf.CFArrayGetValueAtIndex(screen.p, i)
        num = lambda k: n.value if (v := cf.CFDictionaryGetValue(w, fm._word(k))) and cf.CFNumberGetValue(v, 4, ctypes.byref(n)) else None
        s = cf.CFDictionaryGetValue(w, fm._word("kCGWindowOwnerName")); b = ctypes.create_string_buffer(300)
        out.append((b.value.decode("utf-8", "replace") if s and cf.CFStringGetCString(s, b, 300, fm.UTF8) else "", num("kCGWindowLayer"), num("kCGWindowOwnerPID")))
    return out


def focus():
    """What the system as a whole says: (pid of the program with the keyboard, pid and role of the control with the keyboard, ms)"""
    t = time.perf_counter(); whole = fm.Ref(fm._lib[0].AXUIElementCreateSystemWide())
    a = fm._attr(whole, "AXFocusedApplication"); m1 = (time.perf_counter() - t) * 1000
    e = fm._attr(whole, "AXFocusedUIElement"); m2 = (time.perf_counter() - t) * 1000 - m1
    return (fm._called(fm._owner(a)) if a else "nothing", f"{fm._called(fm._owner(e))}/{fm._text(e, 'AXRole')} “{raw(e)[:30]}”" if e else "nothing", round(m1, 1), round(m2, 1))


def who(label):
    t = time.perf_counter(); p = fm.program(); ms = (time.perf_counter() - t) * 1000
    return f"{label}: lsappinfo {p} in {ms:.0f} ms; system-wide program, control and their ms {focus()}; windows {[w[:2] for w in windows() if w[0] not in ('Window Server', 'Control Center', 'Control Centre', 'SystemUIServer')][:7]}"


def compare(name, pid, read, clear, texts=(("mixed", MIXED), ("30 lines", LINES), ("long", LONG))):
    rows, good = [], True
    for way, to, most, pause in (("to whatever is in front, 16 at once", 0, 16, .003), ("to the program, 16 at once, 3 ms", pid, 16, .003), ("to the program, 16 at once, 1 ms", pid, 16, .001), ("to the program, one at a time", pid, 1, .0005)):
        for label, s in texts:
            dismiss(); clear(); t = time.perf_counter(); put(s, to, most, pause); ms = (time.perf_counter() - t) * 1000
            got = rc.until(lambda: "same" if read() == s else None, 3, 0.05); same = got == "same"; text = read(); good &= same
            rows.append(f"{way}, {label}: {'all of it' if same else 'NOT THE SAME: “' + (text[:80] if label != 'long' else f'{len(text)} of {len(s)} characters') + '”'} in {ms:.0f} ms ({len(s) / ms * 1000:.0f} per second)")
    note(f"Keys for {name}", good, "\n".join(rows))


def wipe(pid=0):
    pyautogui.hotkey("command", "a", interval=0.03); time.sleep(0.15); pyautogui.press("backspace"); time.sleep(0.3)


# ── TextEdit
doc = Path(tempfile.mkdtemp()) / "typing.txt"; doc.write_text("")
dismiss(); subprocess.run(["open", "-a", "TextEdit", str(doc)], timeout=60); pid = front("TextEdit"); time.sleep(2); dismiss(); front("TextEdit")
box = find(fm._app(pid), lambda e: fm._text(e, "AXRole") == "AXTextArea")
rows = [who("TextEdit")]
compare("TextEdit", pid, lambda: raw(box), wipe)

# ── who has the keyboard
try:
    dismiss(); front("TextEdit"); wipe()
    pyautogui.hotkey("command", "space", interval=0.05); time.sleep(1.5); rows.append(who("Spotlight open"))
    put("zqx"); time.sleep(0.6); rows.append(who("after three letters for whatever is in front") + f"; TextEdit holds “{raw(box)[:30]}”")
    put("abc", pid); time.sleep(0.6); rows.append(who("after three letters for TextEdit") + f"; TextEdit holds “{raw(box)[:30]}”")
    pyautogui.press("escape"); pyautogui.press("escape"); time.sleep(0.8)
    pyautogui.hotkey("ctrl", "command", "space", interval=0.05); time.sleep(1.5); rows.append(who("emoji list open")); pyautogui.press("escape"); time.sleep(0.8)
    a = subprocess.Popen(["osascript", "-e", 'display alert "Delete everything?" buttons {"Cancel", "Delete"} default button "Cancel"'], stdout=subprocess.PIPE, text=True); time.sleep(2.5)
    rows.append(who("alert of a script")); target = fm.program()[0]; post(b"", 36, target); time.sleep(1)
    rows.append(f"a Return for that program {'answered “' + a.communicate()[0].strip() + '”' if a.poll() is not None else 'did nothing'}"); a.kill()
except Exception as e:
    rows.append(f"{type(e).__name__}: {e}")
note("Who has the keyboard", True, "\n".join(rows))

# ── a question of macOS in the middle of a text with 120 line breaks
rows, good = [], True
for way in ("to whatever is in front", "to the program"):
    for i in range(4):
        dismiss(); front("TextEdit"); wipe()
        text = "\n".join(f"line {n:03d} abcdefghijklmnopqrstuvwxyz" for n in range(120))
        p = subprocess.Popen([sys.executable, "-c", rc.FROM_MACOS] if isinstance(getattr(rc, "FROM_MACOS", None), str) else ["true"], stdout=subprocess.PIPE, text=True)
        t = time.perf_counter(); put(text, pid if way == "to the program" else 0, 16, .012); s = time.perf_counter() - t
        up = rc.until(lambda: fm.program()[1] == UNC, 6, 0.1); time.sleep(0.5)
        answered = p.communicate()[0].strip() if p.poll() is not None else ""
        got = raw(box); good &= way != "to the program" or not answered and got == text
        rows.append(f"{way}: typed for {s:.1f} s; the question {'was ANSWERED “' + answered + '” by a line break' if answered else 'is still open' if up else 'never came'}; TextEdit holds {'all of it' if got == text else f'{len(got)} of {len(text)} characters'}")
        p.kill(); time.sleep(0.5)
note("A question of macOS in the middle of a text", good, "\n".join(rows))

# ── TextEdit's own dialog for saving
try:
    dismiss(); front("TextEdit"); wipe(); put("to be saved", pid); time.sleep(0.3)
    pyautogui.hotkey("command", "shift", "s", interval=0.05); time.sleep(2.5); rows = [who("save dialog")]
    pyautogui.hotkey("command", "a", interval=0.05); time.sleep(0.2); name = f"pidtest{int(time.time())}"; put(name, pid); time.sleep(0.5); rows.append(who("after the name"))
    post(b"", 36, pid); time.sleep(2.5)
    hits = [str(x) for d in ("Documents", "Desktop", "") for x in (Path.home() / d).glob(name + "*")] + [str(x) for x in doc.parent.glob(name + "*")]
    rows.append(f"after a Return for TextEdit the file {'is there: ' + str(len(hits)) if hits else 'is NOT there'}; " + who("then"))
    note("The dialog for saving", bool(hits), "\n".join(rows))
    pyautogui.press("escape"); time.sleep(0.5)
except Exception as e:
    note("The dialog for saving", False, f"{type(e).__name__}: {e}")

# ── browsers
got = {"text": "", "k": 0}


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        self.send_response(200); self.send_header("content-type", "text/html; charset=utf-8"); self.end_headers()
        self.wfile.write("<!doctype html><title>typing</title><textarea id=t autofocus spellcheck=false autocorrect=off autocapitalize=off style='position:fixed;inset:0;width:100%;height:100%'></textarea><script>const t=document.getElementById('t');t.focus();let n=0;const s=()=>{const k=++n;fetch('/got?'+k,{method:'POST',body:JSON.stringify({k,text:t.value})})};t.oninput=s;s()</script>".encode())
    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["content-length"])))
        if d["k"] >= got["k"]: got.update(d)
        self.send_response(204); self.end_headers()


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=web.serve_forever, daemon=True).start()
for app in ("Safari", "Google Chrome"):
    got.update(text="", k=0)
    extra = ["--args", "--no-first-run", "--no-default-browser-check"] if app != "Safari" else []
    subprocess.run(["open", "-a", app, f"http://127.0.0.1:{web.server_address[1]}/{app[0]}"] + extra, timeout=60)
    to = front(app)
    if not to: note(f"Keys for {app}", False, f"it did not come to the front: {fm.program()}, {windows()[:6]}"); continue
    rc.until(lambda: got["k"] > 0, 20, 0.2); time.sleep(1.5); dismiss(); front(app); w, h = pyautogui.size(); pyautogui.click(w // 2, int(h * .62)); time.sleep(0.6)
    compare(app, to, lambda: got["text"], wipe)
    pyautogui.hotkey("command", "w", interval=0.03); time.sleep(1)

# ── Terminal
out = Path(tempfile.mkdtemp()) / "typed.txt"
cmd = out.with_name("read.command"); cmd.write_text(f"#!/bin/bash\nexport LANG=en_US.UTF-8\nclear\ncat > '{out}'\n"); cmd.chmod(0o755)
subprocess.run(["open", "-a", "Terminal", str(cmd)], timeout=60); to = front("Terminal"); time.sleep(4); dismiss(); front("Terminal")
rows, good = [who("Terminal")], True
for way, p in (("to whatever is in front", 0), ("to the program", to)):
    for label, s in (("mixed", MIXED), ("long", LONG[:300]), ("30 lines", LINES)):
        put(s + "\n", p)
        text = rc.until(lambda: "yes" if out.exists() and out.read_text("utf-8", "replace").endswith(s + "\n") else None, 3, 0.1); same = text == "yes"; good &= same
        rows.append(f"{way}, {label}: {'all of it' if same else 'NOT THE SAME: “' + (out.read_text('utf-8', 'replace')[-80:] if out.exists() else 'no file') + '”'}")
note("Keys for Terminal", good, "\n".join(rows) + f"\n(the whole experiment took {time.time() - T0:.0f} s)")
