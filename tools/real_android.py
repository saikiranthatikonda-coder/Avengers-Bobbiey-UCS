"""Uses the Android app like a person would, on an emulator (GitHub's machines, .github/workflows/android.yml): taps, types, reads the screen, takes pictures.
    python tools/real_android.py <apk> <folder for pictures> alone | sections | rights      each part needs a freshly started emulator
A real BUCS server runs beside it in its own temporary folder (tests/harness.py, place: Pune). Needs adb and one running emulator."""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
APK, PICS = sys.argv[1], Path(sys.argv[2])
PART = sys.argv[3] if len(sys.argv) > 3 else ""
if PART not in ("alone", "sections", "rights"):
    sys.exit(__doc__)
PICS.mkdir(parents=True, exist_ok=True)
notes, bad, T0 = [], 0, time.time()
LIMIT = 15 * 60                                                      # a run that is cut off tells nothing: end by itself before that


def adb(*a, raw=False, wait=60):
    r = subprocess.run(["adb", *a], capture_output=True, timeout=wait)
    return r.stdout if raw else (r.stdout + r.stderr).decode("utf-8", "replace")


sh = lambda *a: adb("shell", *a)


def note(what, ok, seen=""):
    global bad
    bad += not ok
    notes.append(f"{'✓' if ok else '✗'} {what}" + (f": {seen}" if seen else ""))
    print(f"{time.time() - T0:5.0f}s", notes[-1][:900], flush=True)


def report(title):
    """What was found so far, where it can be read without signing in: one annotation."""
    print(f"::{'error' if bad else 'notice'} title={title}::" + "%0A".join(notes).replace("\n", " ")[:3800], flush=True)


def pic(name):
    (PICS / f"{name}.png").write_bytes(adb("exec-out", "screencap", "-p", raw=True))


def nodes():
    for _ in range(4):
        sh("rm", "-f", "/sdcard/w.xml")
        sh("uiautomator", "dump", "/sdcard/w.xml")
        t = adb("exec-out", "cat", "/sdcard/w.xml", raw=True).decode("utf-8", "replace")
        if "<hierarchy" in t:
            try:
                return [n.attrib for n in ET.fromstring(t[t.index("<?xml") if "<?xml" in t else t.index("<hierarchy"):]).iter("node")]
            except ET.ParseError:
                pass
        time.sleep(0.7)
    return []


def box(n):
    return [int(x) for x in re.findall(r"\d+", n["bounds"])]


def find(text, ns=None):
    ns = nodes() if ns is None else ns
    return next((n for n in ns if n["text"] == text or n["content-desc"] == text), None) or next((n for n in ns if text.lower() in (n["text"] + " " + n["content-desc"]).lower()), None)


def tap_password(tries=5):
    for _ in range(tries):
        n = next((x for x in nodes() if x.get("password") == "true"), None)
        if n:
            a, b, c, d = box(n)
            sh("input", "tap", str((a + c) // 2), str((b + d) // 2))
            time.sleep(0.6)
            return True
        time.sleep(0.8)
    return False


def tap(text, tries=5):
    for _ in range(tries):
        n = find(text)
        if n:
            a, b, c, d = box(n)
            sh("input", "tap", str((a + c) // 2), str((b + d) // 2))
            return True
        time.sleep(0.8)
    return False


def screen():
    return "\n".join(x for n in nodes() for x in (n["text"], n["content-desc"]) if x)


def until(text, sec=15):
    end = time.time() + sec
    while time.time() < end:
        s = screen()
        if re.search(text, s, re.I):
            return s
        time.sleep(0.6)
    return ""


def write(where, text, enter=True):
    if not tap(where):
        return False
    time.sleep(0.6)
    want = text.replace("'", "")
    for _ in range(3):
        sh("input", "text", "'" + want.replace(" ", "%s") + "'")
        for _ in range(4):                                            # a busy emulator types more slowly than we press Enter
            if any(want in n.get("text", "") for n in nodes() if n.get("class", "").endswith("EditText")):
                break
            time.sleep(0.6)
        else:
            sh("input", "keyevent", "123")
            sh("input", "keyevent", *["67"] * (len(want) + 8))
            continue
        break
    if enter:
        sh("input", "keyevent", "66")
    return True


def section(key):
    sh("am", "start", "-n", "app.bucs/.Main", "-a", "app.bucs.SECTION", "--es", "key", key)


def swipe():
    w, h = map(int, re.findall(r"(\d+)x(\d+)", sh("wm", "size"))[-1])
    sh("input", "swipe", str(w // 2), str(int(h * .7)), str(w // 2), str(int(h * .2)), "300")
    time.sleep(0.8)


def crashed():
    t = adb("logcat", "-d", "-s", "AndroidRuntime:E")
    return "\n".join(ln.split("AndroidRuntime:")[-1].strip() for ln in t.splitlines() if "app.bucs" in t and "AndroidRuntime" in ln)[:900]


def alone():
    """Without a PC."""
    # the very first order comes from another page than TALK: this once closed the app
    tap("PHONE")
    until("TORCH ON")
    ok = tap("TORCH ON")
    swipe()
    s = until(r"The torch is (?:on|in use)|This phone has no torch|did not work", 15)
    note("the first order may come from any page", ok and bool(s) and not crashed(), crashed())
    pic("02-phone")
    tap("TALK")
    write("Ask or order anything", "note buy oat milk")
    note("a note is kept on the phone", bool(until("Noted on this phone")))
    write("Ask or order anything", "what is the time")
    note("the phone answers by itself", bool(until(r"It is \d")), (re.search(r"It is [^\n]+", screen()) or [""])[0])
    write("Ask or order anything", "set a timer for 1 minute and 30 seconds")
    s = until("The timer runs|no clock app", 12)
    note("a timer", bool(s), (re.search(r"The timer runs[^\n]*|This phone has no clock[^\n]*", s) or [""])[0])
    sh("am", "start", "-n", "app.bucs/.Main")
    write("Ask or order anything", "write a poem about the sea")
    note("without a PC it says what it can't do", bool(until("That needs your PC")))
    pic("02-alone")
    for key, want in (("p_phone", "battery"), ("p_notes", "buy oat milk"), ("p_news", "OPEN THE SOURCE"), ("p_quakes", "strongest of the last"), ("p_agenda", "next seven days"), ("p_tools", "TORCH ON")):
        section(key)
        s = until(want, 60)                                             # a source may be silent for a moment: the app asks again by itself
        note(f"on its own: {key[2:]}", bool(s), "" if s else screen()[:200].replace("\n", " | "))
        pic("03-" + key)
    section("p_weather")
    s, t0 = "", time.time()
    while not s and time.time() - t0 < 60:
        adb("emu", "geo", "fix", "73.86", "18.52")                      # the emulator's satellites speak only when asked
        s = until("seven days", 2)
        if not s and "does not know where" in screen():
            section("p_weather")
    note("on its own: weather, for the place where the phone is", bool(s), "" if s else screen()[:200].replace("\n", " | "))
    pic("03-p_weather")
    for t in ("app.bucs.TALK", "app.bucs.TODAY"):                       # another app must not open the microphone or send an order
        sh("am", "start", "-n", "app.bucs/.Main", "-a", t)
    time.sleep(1.5)
    s = screen()
    note("no other app can start the microphone or an order", "Listening" not in s and "agenda today" not in s, s[:160].replace("\n", " | ") if "agenda" in s else "")
    sh("am", "start", "-n", "app.bucs/.Main", "-a", "android.intent.action.SEND", "-t", "text/plain", "--es", "android.intent.extra.TEXT", "'open the camera'")
    note("a shared text only fills the box", bool(until("Sum this up: open the camera")))
    sh("am", "start", "-n", "app.bucs/.Main", "-a", "android.intent.action.VIEW", "-d", "'bucs://connect?url=http://192.168.9.9:8765'")
    note("an address from a link is named as one", bool(until("came from a link: 192.168.9.9")))
    pic("04-link")
    sh("settings", "put", "system", "accelerometer_rotation", "0")
    sh("settings", "put", "system", "user_rotation", "1")
    time.sleep(2)
    pic("04-wide")
    note("it turns with the phone", not crashed(), crashed())
    sh("settings", "put", "system", "user_rotation", "0")


def main():
    import harness
    import mobilesections
    w, h = map(int, re.findall(r"(\d+)x(\d+)", sh("wm", "size"))[-1])
    for k in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
        sh("settings", "put", "global", k, "0")
    note("it installs", "Success" in adb("install", "-r", APK, wait=180), f"{os.path.getsize(APK) // 1024} KB, screen {w}x{h}, Android {sh('getprop', 'ro.build.version.release').strip()}")
    for p in ("ACCESS_COARSE_LOCATION", "READ_CALENDAR", "RECORD_AUDIO", "POST_NOTIFICATIONS", "READ_CONTACTS"):
        sh("pm", "grant", "app.bucs", "android.permission." + p)
    adb("emu", "geo", "fix", "73.86", "18.52")
    adb("logcat", "-c")
    t = sh("am", "start", "-W", "-n", "app.bucs/.Main")
    ms = re.search(r"TotalTime: (\d+)", t)
    s = until("Tap me and speak", 30)
    note("it opens on SIDEKICK", bool(s), f"after {ms[1] if ms else '?'} ms")
    pic("01-start")

    if PART == "alone":
        alone()
    else:
        with_pc(harness, mobilesections, w, h)
    c = crashed()
    note("it never crashed", not c, c)


def rights(srv, port):
    """A phone in the Wi-Fi: password, then more rights, given at the PC."""
    host = subprocess.run("hostname -I", shell=True, capture_output=True, text=True).stdout.split()[0]
    call = lambda path, d: json.load(urllib.request.urlopen(urllib.request.Request(srv.base + path, json.dumps(d).encode(), {"content-type": "application/json"}), timeout=20))
    print("password:", call("/api/auth/password", {"password": "test-only-4711"}))
    sh("pm", "clear", "app.bucs")
    sh("am", "start", "-n", "app.bucs/.Main")
    until("Tap me and speak")
    tap("LINK")
    until("Connect your PC")
    write("Address, like", f"{host}:{port}", enter=False)
    tap_password()
    sh("input", "text", "wrong-one")
    sh("input", "keyevent", "111")
    tap("CONNECT")
    note("an unencrypted address is named as such", bool(until("not encrypted")))
    tap("CONNECT")
    note("a wrong password stays outside", bool(until("incorrect password", 20)), screen()[-160:].replace("\n", " | "))
    pic("11-wrong")
    tap_password()
    sh("input", "keyevent", "123")
    for _ in range(12):
        sh("input", "keyevent", "67")
    sh("input", "text", "test-only-4711")
    sh("input", "keyevent", "111")
    tap("CONNECT")
    note("the right one lets it in", bool(until("● LIVE", 25)), "" if "LIVE" in screen() else screen()[-300:].replace("\n", " | "))
    tap("ASK FOR MORE POWER")
    s = until(r"Press ALLOW on the PC", 15)
    d = json.load(urllib.request.urlopen(srv.base + "/api/mobile", timeout=20))
    wait = (d.get("waiting") or [{}])[0]
    note("the same number on both screens", bool(wait.get("code")) and wait["code"] in s, str(wait.get("code")))
    pic("12-code")
    if wait.get("id"):
        call("/api/mobile/decide", {"id": wait["id"], "allow": "control"})
    note("the PC allows it, the phone knows", bool(until(r"SEE AND ASK(?!, FOR)", 20)))
    time.sleep(2)
    pic("13-allowed")
    n = json.load(urllib.request.urlopen(srv.base + "/api/mobile", timeout=20))
    note("the PC knows it, with the right it gave", [p["control"] for p in n.get("phones") or []] == [True])
    was_in = "LIVE" in screen()                                         # else what follows would prove nothing
    n = json.load(urllib.request.urlopen(srv.base + "/api/mobile", timeout=20))
    for p in n.get("phones") or []:
        call("/api/mobile/forget", {"id": p["id"]})
    section("weather")
    time.sleep(3)
    tap("LINK")
    s = until("sign-in has ended|SEE AND ASK|FULL CONTROL", 20)
    note("a phone that was removed is asked to sign in again", was_in and "sign-in has ended" in s, s[-200:].replace("\n", " | ") if "ended" not in s else "")
    pic("14-again")


def with_pc(harness, mobilesections, w, h):
    class Srv(harness.IsolatedServer):
        def env(self):
            return {**super().env(), "JARVIS_HOST": "0.0.0.0"}
    srv = Srv(owner=True)
    srv.host = "0.0.0.0"
    try:
        harness.copy_app(srv.dir)
        p = srv.dir / "main.py"
        t, a = p.read_text(encoding="utf-8"), "async def _resolve_geo() -> dict:\n"
        p.write_text(t.replace(a, a + '    return {"city": "Pune", "region": "Maharashtra", "country": "India", "lat": 18.52, "lon": 73.86, "isp": "Local network", "ip": None, "source": "ip"}\n', 1), encoding="utf-8")
        srv.start(copy=False)
        port = srv.base.rsplit(":", 1)[1]
        adb("reverse", f"tcp:{port}", f"tcp:{port}")
        time.sleep(15)                                              # the feeds come in
        sh("am", "start", "-n", "app.bucs/.Main")
        tap("LINK")
        until("Connect your PC")
        pic("04-link")
        write("Address, like", f"127.0.0.1:{port}", enter=False)
        sh("input", "keyevent", "111")
        tap("CONNECT")
        s = until("● LIVE", 25)
        note("it connects, and the line is live", bool(s), "" if s else screen()[-300:].replace("\n", " | "))
        pic("05-connected")
        tap("TALK")
        write("Ask or order anything", "how is my computer doing")
        s = until(r"CPU at \d+", 40)
        note("an agent on the PC answers", bool(s), (re.search(r"[^\n]*CPU at[^\n]*", s) or [""])[0][:160])
        pic("06-answer")
        tap("SECTIONS")
        time.sleep(1.5)
        pic("07-sections")
        failed, slow, silent = [], [], []
        for key in mobilesections.BY if PART != "rights" else ():
            title, t0 = mobilesections.BY[key][0], time.time()
            if t0 - T0 > LIMIT:
                failed.append(f"{key} and what follows: no time left")
                break
            try:
                with urllib.request.urlopen(srv.base + "/api/mobile/section/" + key, timeout=20) as r:
                    code, d = r.status, json.load(r)
                why = str(d.get("why") or "")
                if re.match(r"(?:Key|Type|Attribute|Name|Index|Value|UnboundLocal|ZeroDivision|Assertion)Error\b", why):      # a mistake in the code is no silent source
                    code = why
            except OSError as e:
                code, why = str(e), ""
            section(key)
            s = ""
            while time.time() - t0 < 25:
                s = screen()                                        # title and answer on the same picture: not the page before
                if title in s and re.search(r"as of [\d-]|not available now", s):
                    break
            else:
                s = ""
            wrong = next((x for x in ("no such section", "The PC refused it", "not as BUCS does", "Your PC does not answer", "Sign in", "lives on your PC") if x in s), "")
            if code != 200 or not s or wrong or crashed():
                failed.append(f"{key} ({code}, {wrong or 'no answer'})")
            if why or "not available now" in s:
                silent.append(f"{key} ({why[:50]})" if why else key)
            if time.time() - t0 > 9:
                slow.append(key)
            if key in ("weather", "globalmap", "threats", "roster", "radar", "system", "news", "core", "models"):
                time.sleep(1.2)
                pic("08-" + key)
        if PART != "rights":
            note(f"every section opens, {len(mobilesections.BY)} of them", not failed, ", ".join(failed) or f"silent source: {', '.join(silent) or 'none'} · slow: {', '.join(slow) or 'none'}")
        if PART != "rights":
            section("weather")
            until("as of")
            sh("input", "swipe", str(w // 2), str(int(h * .7)), str(w // 2), str(int(h * .2)), "300")
            sh("input", "swipe", str(w // 2), str(int(h * .7)), str(w // 2), str(int(h * .2)), "300")
            ok = tap("SUNSET")
            swipe()
            s = until(r"(?:sunset|sets) at \d{1,2}:\d\d", 25)
            note("a button of a section answers there", ok and bool(s), (re.search(r"[^\n]*(?:unset|sets) at[^\n]*", s) or [""])[0][:120])
            pic("09-button")
            section("system")                                       # a short page: its last button is on the screen
            until("HOW IS THIS PC")
            ok = tap("OPEN THE FULL SECTION")
            s = until(r"HAWKEYE|AI DIAGNOSTICS", 40)                 # words of the page itself, neither of the frame around it nor of its loading screen
            pic("10-full")
            log = srv.log_path.read_text(errors="replace")          # all of it: log() gives the end only
            note("the full section opens inside the app", ok and "‹ APP" in screen() and bool(re.search(r'"GET /\?go=system[^"]*" 200', log)) and bool(s), "the page: " + (s or screen())[:120].replace("\n", " | "))
            sh("input", "keyevent", "4")
            sh("input", "keyevent", "4")
        if PART != "sections":
            rights(srv, port)
    finally:
        srv.stop()
    if PART != "rights":
        adb("reverse", "--remove-all")                                 # else the tunnel answers for a PC that is gone
        note("when the PC goes, it says so", bool(until("NO PC", 20)))
        tap("TALK")
        write("Ask or order anything", "set a timer for 2 minutes and 5 seconds")
        s = until("The timer runs|no clock app|does not answer", 20)
        note("with the PC off the phone does what it can itself", "The timer runs: 2 minutes 5 seconds" in s, s[-160:].replace("\n", " | ") if "The timer runs" not in s else "")
        sh("am", "start", "-n", "app.bucs/.Main")
        write("Ask or order anything", "write a poem about the sea")
        note("and says so when it can't", bool(until("Your PC does not answer", 20)))
        pic("15-off")


try:
    main()
except Exception as e:                                             # a broken test is a failed test
    import traceback
    traceback.print_exc()
    note("the test ran to its end", False, f"{type(e).__name__}: {e}")
report("ANDROID " + (PART or "ALL").upper())
sys.exit(1 if bad else 0)
