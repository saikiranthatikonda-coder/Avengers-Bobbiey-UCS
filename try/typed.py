"""What BUCS really types on a Mac: v10.2.0's way and a way through Unicode events; in TextEdit, Safari, Chrome and Terminal. (GitHub's Macs only)"""
import ctypes, http.server, json, os, platform, subprocess, sys, tempfile, threading, time, unicodedata
from ctypes import c_bool, c_int, c_uint16, c_uint32, c_ulong, c_uint64
from ctypes import c_void_p as Ptr
from pathlib import Path
sys.path[:0] = [os.getcwd(), os.path.join(os.getcwd(), "tools")]
import pyautogui
import frontmac as fm
import real_checks as rc
import computeruse_screen as scr
pyautogui.FAILSAFE = False
WHERE = f"macOS {platform.mac_ver()[0]} {platform.machine()}"
MIXED = "Hello wörld, ₹500 – “quoted” नमस्ते తెలుగు 😀 ok"
LONG = "The quick brown fox jumps over the lazy dog, 0123456789 times; it's (really) fine: a/b-c_d=e+f! " * 6


def note(title, ok, text):
    print(f"::{'notice' if ok else 'error'} title={title} · {WHERE}::" + text.replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


for k in ("SmartQuotes", "SmartDashes", "CheckSpellingWhileTyping", "CorrectSpellingAutomatically", "TextReplacement", "SmartCopyPaste", "DataDetectors", "SmartLinks"):
    subprocess.run(["defaults", "write", "com.apple.TextEdit", k, "-bool", "false"])
for k in ("NSAutomaticSpellingCorrectionEnabled", "NSAutomaticCapitalizationEnabled", "NSAutomaticPeriodSubstitutionEnabled", "NSAutomaticQuoteSubstitutionEnabled", "NSAutomaticDashSubstitutionEnabled", "NSAutomaticTextCompletionEnabled", "NSAutomaticInlinePredictionEnabled"):
    subprocess.run(["defaults", "write", "-g", k, "-bool", "false"])

cg = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
cg.CGEventCreateKeyboardEvent.restype, cg.CGEventCreateKeyboardEvent.argtypes = Ptr, [Ptr, c_uint16, c_bool]
cg.CGEventKeyboardSetUnicodeString.restype, cg.CGEventKeyboardSetUnicodeString.argtypes = None, [Ptr, c_ulong, Ptr]
cg.CGEventPost.restype, cg.CGEventPost.argtypes = None, [c_uint32, Ptr]
cg.CGEventSetFlags.restype, cg.CGEventSetFlags.argtypes = None, [Ptr, c_uint64]
fm.allowed()


def post(units: bytes, code=0):
    for down in (True, False):
        e = fm.Ref(cg.CGEventCreateKeyboardEvent(None, code, down))
        cg.CGEventSetFlags(e.p, 0)
        if units:
            buf = (c_uint16 * (len(units) // 2)).from_buffer_copy(units)
            cg.CGEventKeyboardSetUnicodeString(e.p, len(units) // 2, buf)
        cg.CGEventPost(0, e.p)


def pieces(text, most):
    """Whole characters with their marks, as many as fit into `most` units."""
    out, now = [], ""
    for c in text:
        joined = now and (unicodedata.combining(c) or unicodedata.category(c) in ("Mn", "Mc", "Me") or c in "\u200d\ufe0f" or now[-1] == "\u200d" or unicodedata.name(now[-1], "").endswith("VIRAMA"))
        if now and not joined and (len((now + c).encode("utf-16-le")) // 2 > most):
            out.append(now); now = ""
        now += c
    return out + [now] if now else out


def new_way(text, most=1, pause=0.002):
    for line_no, line in enumerate(text.split("\n")):
        if line_no: post(b"", 36); time.sleep(pause)
        for p in pieces(line, most):
            post(p.encode("utf-16-le")); time.sleep(pause)


def raw(e, name):
    v, cf = fm._attr(e, name), fm._lib[1]
    if v is None or cf.CFGetTypeID(v.p) != cf.CFStringGetTypeID(): return ""
    buf = ctypes.create_string_buffer(40000)
    return buf.value.decode("utf-8", "replace") if cf.CFStringGetCString(v.p, buf, 40000, fm.UTF8) else ""


def area():
    todo, n = list(fm._many(fm._app(fm.program()[0]), "AXWindows", 3)), 0
    while todo and n < 80:
        e = todo.pop(0); n += 1
        if fm._text(e, "AXRole") == "AXTextArea": return e
        todo += fm._many(e, "AXChildren", 30)


def calm():
    for _ in range(4):
        if fm.program()[1] != "UserNotificationCenter": return
        pyautogui.press("escape"); time.sleep(0.8)


def clear():
    pyautogui.hotkey("command", "a", interval=0.03); time.sleep(0.1); pyautogui.press("backspace"); time.sleep(0.25)


old = scr.Input()
WAYS = {"v10.2.0": lambda s: old.type_text(s), "one at a time, 2 ms": lambda s: new_way(s, 1, .002), "one at a time, 0.5 ms": lambda s: new_way(s, 1, .0005), "up to 16 at once, 3 ms": lambda s: new_way(s, 16, .003)}


def compare(name, read):
    rows, good = [], True
    for way, put in WAYS.items():
        for label, s in (("mixed", MIXED), ("two lines", "first\nsecond"), ("long", LONG)):
            clear(); calm(); t = time.perf_counter(); put(s); ms = (time.perf_counter() - t) * 1000
            got = rc.until(lambda: read() if read() == s else None, 2.5, 0.05) or read()
            same = got == s; good &= same or way == "v10.2.0"
            rows.append(f"{way}, {label}: {'all of it' if same else 'NOT THE SAME: “' + (got[:70] if label != 'long' else f'{len(got)} of {len(s)} characters') + '”'} in {ms:.0f} ms ({len(s) / ms * 1000:.0f} per second)")
    note(f"Typing in {name}", good, "\n".join(rows))


doc = Path(tempfile.mkdtemp()) / "typing.txt"; doc.write_text("")
calm(); subprocess.run(["open", "-a", "TextEdit", str(doc)], timeout=60)
rc.until(lambda: fm.program()[1] == "TextEdit", 40, 0.2); time.sleep(2); calm()
box = area()
compare("TextEdit", lambda: raw(box, "AXValue"))

got = {"text": ""}


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        self.send_response(200); self.send_header("content-type", "text/html; charset=utf-8"); self.end_headers()
        self.wfile.write("<!doctype html><title>typing</title><textarea id=t autofocus spellcheck=false autocorrect=off autocapitalize=off style='position:fixed;inset:0;width:100%;height:100%'></textarea><script>const t=document.getElementById('t');t.focus();let n=0;t.oninput=()=>{const k=++n;fetch('/got?'+k,{method:'POST',body:JSON.stringify({k,text:t.value})})}</script>".encode())
    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["content-length"])))
        if d["k"] >= got.get("k", 0): got.update(d)
        self.send_response(204); self.end_headers()


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=web.serve_forever, daemon=True).start()
for app in ("Safari", "Google Chrome"):
    got.clear(); got.update(text="", k=0)
    subprocess.run(["open", "-a", app, f"http://127.0.0.1:{web.server_address[1]}/{app[0]}"], timeout=60)
    if not rc.until(lambda a=app: fm.program()[1] == a, 40, 0.3): note(f"Typing in {app}", False, f"it did not come to the front: {fm.program()}"); continue
    time.sleep(5); calm(); w, h = pyautogui.size(); pyautogui.click(w // 2, int(h * .62)); time.sleep(0.6)
    got.update(text="", k=0) if False else None
    compare(app, lambda: got["text"])
    pyautogui.hotkey("command", "w", interval=0.03); time.sleep(1)

out = Path(tempfile.mkdtemp()) / "typed.txt"
cmd = out.with_name("read.command"); cmd.write_text(f"#!/bin/bash\nexport LANG=en_US.UTF-8\nclear\ncat > '{out}'\n"); cmd.chmod(0o755)
subprocess.run(["open", "-a", "Terminal", str(cmd)], timeout=60); rc.until(lambda: fm.program()[1] == "Terminal", 40, 0.3); time.sleep(4); calm()
rows, good, want = [], True, ""
for way, put in WAYS.items():
    for label, s in (("mixed", MIXED), ("long", LONG[:300])):
        put(s + "\n"); want = s + "\n"
        text = rc.until(lambda: (out.read_text("utf-8", "replace") or "").endswith(want) and "yes", 3, 0.1)
        same = text == "yes"; good &= same or way == "v10.2.0"
        rows.append(f"{way}, {label}: {'all of it' if same else 'NOT THE SAME: “' + out.read_text('utf-8', 'replace')[-70:] + '”'}")
note("Typing in Terminal", good, "\n".join(rows))
