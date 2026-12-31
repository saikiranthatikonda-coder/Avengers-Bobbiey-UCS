"""Uses the Android app like a person would, on an emulator (GitHub's machines, .github/workflows/android.yml): taps, types, reads the screen, takes pictures.
    python tools/real_android.py <apk> <folder for pictures> alone | popup | sections | together | camera | rights | brain      each part needs a freshly started emulator
A real BUCS server runs beside it in its own temporary folder (tests/harness.py, place: Pune). Needs adb and one running emulator."""
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
APK, PICS = sys.argv[1], Path(sys.argv[2])
PART = sys.argv[3] if len(sys.argv) > 3 else ""
if PART not in ("alone", "popup", "sections", "together", "camera", "rights", "old", "brain", "drags"):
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
    print(f"::{'error' if bad else 'notice'} title={title}::" + "%0A".join(notes).replace("\n", " ")[:30000 if PART == "drags" else 6000], flush=True)


def pic(name):
    (PICS / f"{name}.png").write_bytes(adb("exec-out", "screencap", "-p", raw=True))


def blind(said):
    """The screen can't be read: once, what Android says about that. An app that never rests, a frozen one and a sick test machine look the same from outside."""
    if blind.told:
        return
    blind.told = True
    frames = lambda: int((re.findall(r"Total frames rendered: (\d+)", sh("dumpsys", "gfxinfo", "app.bucs")) or [0])[0])
    a = frames()
    time.sleep(4)
    b = frames()
    log = [ln[31:200] for ln in sh("logcat", "-d", "-t", "4000").splitlines() if re.search(r"ANR in|not responding|FATAL|has died|am_crash|WATCHDOG", ln)][-6:]
    focus = " ".join(ln.strip() for ln in sh("dumpsys", "window").splitlines() if "mCurrentFocus" in ln)[:160]
    notes.append("· for a while the screen could not be read: " + f"{said.strip()[:160]} | {focus} | BUCS drew {b - a} pictures in 4 s | load {sh('cat', '/proc/loadavg').strip()} | {' / '.join(log)}"[:1500])
    print(notes[-1], flush=True)
    pic("99-blind")


blind.told = False


def nodes(every=False):
    """What is on the screen; every: of all windows, the popup's too, which never takes the focus."""
    if time.time() - T0 > 17 * 60:                                     # else GitHub ends the run and nobody learns what was found
        note("the run came to its end in time", False)
        report("ANDROID " + PART.upper())
        os._exit(1)
    said = ""
    for _ in range(4):
        sh("rm", "-f", "/sdcard/w.xml")
        said = sh("uiautomator", "dump", *(["--windows"] if every else []), "/sdcard/w.xml")
        t = adb("exec-out", "cat", "/sdcard/w.xml", raw=True).decode("utf-8", "replace")
        if "<hierarchy" in t or "<displays" in t:
            try:
                return [n.attrib for n in ET.fromstring(t[t.index("<?xml") if "<?xml" in t else t.index("<"):]).iter("node")]
            except ET.ParseError:
                pass
        time.sleep(0.7)
    blind(said)
    return []


def box(n):
    return [int(x) for x in re.findall(r"\d+", n["bounds"])]


def dp(n):
    """How high it is on the screen, as far as it can be seen."""
    return round((box(n)[3] - box(n)[1]) * 160 / int(re.findall(r"\d+", sh("wm", "density"))[-1])) if n else 0


def keys():
    return "mInputShown=true" in sh("dumpsys", "input_method")


def find(text, ns=None):
    ns = nodes() if ns is None else ns
    return next((n for n in ns if n["text"] == text or n["content-desc"] == text), None) or next((n for n in ns if text.lower() in (n["text"] + " " + n["content-desc"]).lower()), None)


def tap_password(tries=5):
    """The password field has the cursor: after how many taps, 0 when it never got it. A page that still moves for the keyboard is waited for: a tap at the place where the field was a moment ago hits something else."""
    field = lambda: next((x for x in nodes() if x.get("password") == "true"), None)
    taps, old = 0, None
    for _ in range(tries * 4):
        n = field()
        if n and n.get("focused") == "true":
            return max(taps, 1)
        if not n or n["bounds"] != old:                                 # not there yet, or not at rest
            old = n and n["bounds"]
            time.sleep(0.4)
            continue
        if taps == tries:
            break
        a, b, c, d = box(n)
        sh("input", "tap", str((a + c) // 2), str((b + d) // 2))
        taps, old = taps + 1, None
        time.sleep(0.6)
    return 0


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


def press(text, tries=6):
    """The button with exactly this name, brought into view first: a sentence with the same word in it is no button."""
    for i in range(tries):
        n = next((x for x in nodes() if x["text"] == text), None)
        if n:
            a, b, c, d = box(n)
            sh("input", "tap", str((a + c) // 2), str((b + d) // 2))
            return True
        time.sleep(0.8)
        if i % 2:
            swipe()
    return False


def write(where, text, enter=True):
    for _ in range(3):
        if not tap(where):
            return False
        time.sleep(0.6)
        if any(n.get("focused") == "true" for n in nodes() if n.get("class", "").endswith("EditText")):
            break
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
    ok = press("TORCH ON")
    s = until(r"The torch is (?:on|in use)|This phone has no torch|did not work", 25)      # without a swipe: the answer comes into view by itself
    note("the first order may come from any page", ok and bool(s) and not crashed(), crashed() or ("" if s else screen()[:260].replace("\n", " | ")))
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
        if not s and key == "p_news":                                  # is it the app, or does the source answer nobody here?
            code = lambda x: re.findall(r"\b\d{3}\b", x)[-1:] == ["200"]
            url = "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en"
            there = code(sh("curl", "-sL", "-m", "20", "-o", "/dev/null", "-w", "%{http_code}", f"'{url}'"))
            here = code(subprocess.run(["curl", "-sL", "-m", "20", "-o", "/dev/null", "-w", "%{http_code}", url], capture_output=True, text=True).stdout)
            if not there:
                note("the app says that the news source is silent", "does not answer" in screen(), f"nor does it answer curl on the same phone; the machine around it: {'yes' if here else 'no'}")
                pic("03-" + key)
                continue
        note(f"on its own: {key[2:]}", bool(s), "" if s else screen()[:200].replace("\n", " | "))
        pic("03-" + key)
    section("p_notes")
    until("buy oat milk", 20)
    for i in range(1, 8):                                               # each new one stands above the box and pushes it down
        write("A new note", f"line {i} of the list")
        time.sleep(1.2)
    up, b = keys(), dp(next((x for x in nodes() if x.get("focused") == "true" and x.get("class", "").endswith("EditText")), None))
    note("after many notes the box is still in view above the keyboard", up and b >= 40, f"keyboard {up}, {b} dp in view")
    pic("03-many-notes")
    sh("input", "keyevent", "4")
    time.sleep(1.5)
    s = screen()
    note("the keyboard closes: the order bar and the tabs are back", not keys() and "Ask or order anything" in s and "SECTIONS" in s and "LINK" in s, s[-160:].replace("\n", " | "))
    section("p_weather")
    s, t0 = "", time.time()
    while not s and time.time() - t0 < 60:
        adb("emu", "geo", "fix", "77.59", "12.97")                      # the emulator's satellites speak only when asked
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
    sh("am", "start", "-n", "app.bucs/.Pick", "-a", "android.intent.action.SEND", "-t", "text/plain", "--es", "android.intent.extra.TEXT", "'open the camera'")
    s = until("Ask BUCS about this", 15)
    note("a shared text is shown, never obeyed", "open the camera" in s and "IS IT A SCAM" in s and "stays on this phone" in s, s[:200].replace("\n", " | "))
    pic("04-share")
    tap("IS IT A SCAM")
    note("without a PC the scam check says so and what to do", bool(until("never share a code", 15)))
    sh("input", "keyevent", "4")
    sh("am", "start", "-n", "app.bucs/.Main", "-a", "android.intent.action.VIEW", "-d", "'bucs://pair?pc=pc.tail1234.ts.net&t=ABCDEFGHJKMNPQRSTUVWXY'")
    s = until("Connect this phone to", 15)
    note("a scanned code asks first, and names the PC", "pc.tail1234.ts.net" in s and "CONNECT" in s, s[:200].replace("\n", " | "))
    pic("04-pair")
    tap("NOT NOW")
    time.sleep(1)
    sh("am", "start", "-n", "app.bucs/.Main", "-a", "android.intent.action.VIEW", "-d", "'bucs://connect?url=http://192.168.9.9:8765'")
    s = until("came from a link: 192.168.9.9", 20)
    note("an address from a link is named as one", bool(s), "" if s else screen()[:260].replace("\n", " | "))
    pic("04-link")
    sh("settings", "put", "system", "accelerometer_rotation", "0")
    sh("settings", "put", "system", "user_rotation", "1")
    time.sleep(2)
    pic("04-wide")
    note("it turns with the phone", not crashed(), crashed())
    sh("settings", "put", "system", "user_rotation", "0")


def drag(part):
    """The page moves by this part of the screen and stops there: slow, so that it does not fly past what is looked for. Below 0: back up."""
    w, h = map(int, re.findall(r"(\d+)x(\d+)", sh("wm", "size"))[-1])
    a, b = int(h * (.5 + part / 2)), int(h * (.5 - part / 2))
    sh("input", "swipe", str(w // 2), str(a), str(w // 2), str(b), "1500")
    time.sleep(0.6)


def other_way():
    for i in range(16):
        if find("Address, like"):
            return True
        if find("OTHER WAY"):
            tap("OTHER WAY", 1)
            if until("Address, like", 8):                            # it comes into view by itself; moving the page now would lose it again
                return True
        drag(.3 if i % 16 < 9 else -.3)
    return False


def windows():
    """Every window of the app: its title and its place on the screen, (left, top, right, bottom)."""
    out, name = {}, None
    for ln in sh("dumpsys", "window", "windows").splitlines():
        if m := re.search(r"Window #\d+ Window\{\S+ \S+ (.+)\}:", ln):
            name = m[1]
        elif name and (m := re.search(r"\bframe=\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]", ln)):
            out.setdefault(name, tuple(map(int, m.groups())))
    return {k: v for k, v in out.items() if k in ("SIDEKICK", "SIDEKICK window") or "app.bucs" in k}


def claimed(x, y, sec=15):
    """Android leaves this place at the edge to the app, and does not take a drag there for "back": the seconds until it does so, or None. And what it says about it."""
    begin, said = time.time(), ""
    while time.time() < begin + sec:
        said = next((ln.strip() for ln in sh("dumpsys", "window", "displays").splitlines() if "mSystemGestureExclusion=" in ln), "")
        if any(int(a) <= x < int(c) and int(b) <= y < int(d) for a, b, c, d in re.findall(r"\((-?\d+),(-?\d+),(-?\d+),(-?\d+)\)", said)):
            return round(time.time() - begin, 1), said
        time.sleep(0.4)
    return None, said


def wait_window(name, there=True, sec=12):
    end = time.time() + sec
    while time.time() < end:
        w = windows()
        if (name in w) == there:
            return w.get(name) or True
        time.sleep(0.5)
    return None


def popup():
    """SIDEKICK over other apps, without a PC."""
    W, H = w_h()
    every = lambda: "\n".join(x for n in nodes(True) for x in (n["text"], n["content-desc"]) if x)

    def sees(rx, sec=15):
        end = time.time() + sec
        while time.time() < end:
            s = every()
            if re.search(rx, s, re.I):
                return s
            time.sleep(0.6)
        return ""

    def press(text):
        was = None
        for _ in range(8):
            n = find(text, nodes(True))
            at = box(n) if n else None
            if at and at == was:                                     # the window changes its height with every page: only a place that stays is pressed
                a, b, c, d = at
                sh("input", "tap", str((a + c) // 2), str((b + d) // 2))
                return True
            was = at
            time.sleep(0.4)
        return False

    def mid():
        o = windows().get("SIDEKICK")
        return ((o[0] + o[2]) // 2, (o[1] + o[3]) // 2) if o else (0, 0)
    tap("PHONE")
    until("SIDEKICK over every app")
    pic("30-offer")
    tap("SWITCH IT ON")
    time.sleep(3)
    s = sh("dumpsys", "activity", "activities")
    note("the switch leads to Android's own question", "com.android.settings" in "".join(ln for ln in s.splitlines() if "ResumedActivity" in ln), "")
    pic("31-android-asks")
    note("without that permission nothing is over other apps", "SIDEKICK" not in windows())
    sh("appops", "set", "app.bucs", "SYSTEM_ALERT_WINDOW", "allow")
    for _ in range(3):
        if "app.bucs" in "".join(ln for ln in sh("dumpsys", "activity", "activities").splitlines() if "ResumedActivity" in ln):
            break
        sh("input", "keyevent", "4")
        time.sleep(1.5)
    s = until("SWITCH IT OFF|SWITCH IT ON", 15)
    if "SWITCH IT OFF" not in s:
        tap("SWITCH IT ON")
        s = until("SWITCH IT OFF", 15)
    note("back in BUCS it is on", "SWITCH IT OFF" in s, crashed())
    note("while BUCS is open it stays away", "SIDEKICK" not in windows())
    sh("input", "keyevent", "3")
    o = wait_window("SIDEKICK")
    note("it stands over the home screen", bool(o), f"{o} {crashed()}")
    time.sleep(1)
    pic("32-over-home")
    if not o:
        print(sh("dumpsys", "activity", "services", "app.bucs")[-1500:])
        return
    t = sh("dumpsys", "activity", "services", "app.bucs")
    types = re.findall(r"types=(?:0x)?([0-9a-fA-F]+)", t)
    if not types:
        print("    · services:", " | ".join(ln.strip() for ln in t.splitlines() if "oreground" in ln)[:600])
    note("resting it holds no microphone", bool(types) and all(not int(x, 16) & 0x80 for x in types), str(types))
    x, y = mid()
    sh("input", "tap", str(x), str(y))
    card = wait_window("SIDEKICK window")
    s = sees("MY DAY")
    note("a tap opens its window", bool(card) and bool(s), f"{card}")
    o = windows().get("SIDEKICK")
    note("the window stays on the screen and beside the orb", bool(card and o) and card[0] >= 0 and card[2] <= W and card[3] <= H and (card[1] >= o[3] or card[3] <= o[1]), f"orb {o}, window {card}, screen {W}x{H}")
    pic("33-window")
    press("BATTERY")
    s = sees(r"\d+ ?(?:%|percent)")
    note("a tile answers there", bool(s), (re.search(r"[^\n]*\d+ ?(?:%|percent)[^\n]*", s) or [s[:120].replace("\n", " | ")])[0])
    pic("34-answer")
    for page in ("PHONE", "MY PC", "GO", "PLAY"):
        press(page)
        time.sleep(1)
        pic("35-" + page.lower().replace(" ", "-"))
    press("TYPE")
    if not sees("Ask or order anything", 6):                            # the tiles are still there: the tap went beside it
        notes.append(f"· TYPE was pressed a second time: {press('TYPE')}, the field came: {bool(sees('Ask or order anything', 6))}")
    time.sleep(1.5)
    sh("input", "text", "'what%sis%sthe%stime'")
    typed = bool(sees("what is the time", 12))                          # a busy emulator types more slowly than we press Enter
    pic("36-type")
    sh("input", "keyevent", "66")
    s = sees(r"It is \d")
    note("it can be written to over another app", bool(s), re.search(r"It is [^\n]+", s)[0] if s else f"typed: {typed}; on the screen: {every()[-300:]}".replace("\n", " | "))
    sh("input", "tap", str(W // 2), str(int(H * .9)))
    note("a tap beside it folds it", bool(wait_window("SIDEKICK window", False, 6)))
    x, y = mid()
    took = claimed(x, y)[0]
    time.sleep(2)                                                      # as further down: in the first half second Android still takes some drags at the edge for its own "back"
    sh("logcat", "-c")
    slow = threading.Thread(target=sh, args=("input", "swipe", str(x), str(y), str(int(W * .3)), str(int(H * .55)), "1500"))
    slow.start()
    way = []
    while slow.is_alive() and len(way) < 20:
        way.append((windows().get("SIDEKICK") or (0, 0))[:2])
    slow.join()
    log = " / ".join(ln[-150:] for ln in sh("logcat", "-d").splitlines() if re.search(r"pilfer|ACTION_CANCEL|EdgeBack|bucs.*(?:Exception|WARN)", ln, re.I))[:700]
    time.sleep(1.5)
    o = windows().get("SIDEKICK")
    ok = bool(o) and o[0] <= 0 and abs((o[1] + o[3]) / 2 - H * .55) < H * .12
    note("dragged away it rests at the other edge", ok, str(o) if ok else f"from {x},{y}, left to it after {took} s: {way[:12]} then {o} | {log}")
    pic("37-dragged")
    x, y = mid()
    sh("input", "tap", str(x), str(y))
    wait_window("SIDEKICK window")
    press("PLAY")
    press("HUG")
    time.sleep(.6)
    pic("38-love")
    time.sleep(12)                                                    # it has calmed down: now it must cost next to nothing
    sh("dumpsys", "gfxinfo", "app.bucs", "reset")
    time.sleep(20)
    m = re.search(r"Total frames rendered: (\d+)", sh("dumpsys", "gfxinfo", "app.bucs"))
    note("at rest it draws almost nothing", bool(m) and int(m[1]) < 60, f"{m[1] if m else '?'} pictures in 20 s")
    x, y = mid()
    p = subprocess.Popen(["adb", "shell", "input", "swipe", str(x), str(y), str(x), str(y), "2500"])
    time.sleep(1.8)
    types = re.findall(r"types=(?:0x)?([0-9a-fA-F]+)", sh("dumpsys", "activity", "services", "app.bucs"))
    s = "" if any(int(v, 16) & 0x80 for v in types) else every()
    p.wait()
    note("held down it listens", any(int(v, 16) & 0x80 for v in types) or "Speak now" in s or "speech" in s.lower(), f"{types} {s[:100]}".replace("\n", " | "))
    pic("39-listens")
    time.sleep(6)
    types = re.findall(r"types=(?:0x)?([0-9a-fA-F]+)", sh("dumpsys", "activity", "services", "app.bucs"))
    note("after that the microphone's right is given back", bool(types) and all(not int(v, 16) & 0x80 for v in types), str(types))
    sh("settings", "put", "system", "accelerometer_rotation", "0")
    sh("am", "start", "-a", "android.intent.action.VIEW", "-t", "vnd.android.cursor.dir/contact")      # neither the home screen nor the settings of this phone turn; the contacts do
    wait_window("SIDEKICK")
    seen, where = [], []
    for turn in ("1", "0"):                                         # there and back: it must never be left outside the screen
        sh("settings", "put", "system", "user_rotation", turn)
        sh("wm", "user-rotation", "lock", turn)
        time.sleep(4)
        o, cur = windows().get("SIDEKICK"), re.search(r"cur=(\d+)x(\d+)", sh("dumpsys", "window", "displays"))
        a, b = (int(cur[1]), int(cur[2])) if cur else (0, 0)
        where.append(f"{a}x{b} {o}")
        seen.append(bool(o) and (a > b) == (turn == "1") and -a * .1 <= o[0] and o[2] <= a * 1.1 and o[1] >= 0 and o[3] <= b)
        if turn == "1":
            pic("39-turned")
    note("it turns with the screen and stays on it", all(seen), " then ".join(where) + " · in front: " + sh("dumpsys", "activity", "activities").split("ResumedActivity", 1)[-1][:90].split("\n")[0])
    sh("am", "start", "-n", "app.bucs/.Main")
    note("BUCS opens: it goes away", bool(wait_window("SIDEKICK", False)))
    sh("am", "start", "-a", "android.settings.SETTINGS")
    note("another app opens: it is there", bool(wait_window("SIDEKICK")))
    pic("40-over-settings")
    sh("input", "keyevent", "26")
    note("the screen goes off: it is gone", bool(wait_window("SIDEKICK", False)))
    sh("input", "keyevent", "224")
    sh("wm", "dismiss-keyguard")
    note("and back after that", bool(wait_window("SIDEKICK")))
    sh("am", "start", "-n", "app.bucs/.Pick", "-a", "android.intent.action.PROCESS_TEXT", "-t", "text/plain", "--es", "android.intent.extra.PROCESS_TEXT", "'open the camera now'")
    s = until("Ask BUCS about this", 15)
    note("a text marked in any app: Ask BUCS", "open the camera now" in s and "TRANSLATE" in s)
    pic("41-ask-bucs")
    sh("input", "keyevent", "4")
    sh("input", "keyevent", "3")
    wait_window("SIDEKICK")
    x, y = mid()
    took, said = claimed(x, y)
    note("Android leaves the orb's place to it", took is not None, f"after {took} s" if took is not None else f"{x},{y}: {said[:200]}")
    time.sleep(2)                                                      # measured (part "drags"): in the first half second after the orb came up Android still takes some drags for its own "back", 4 of 24; later none of 24
    slow, way = threading.Thread(target=sh, args=("input", "swipe", str(x), str(y), str(W // 2), str(H - 190), "2600")), []      # "draganddrop" begins with a long press, and that means: listen
    slow.start()
    while slow.is_alive() and len(way) < 20:
        way.append(str((windows().get("SIDEKICK") or (0, 0))[:2]))
        if len(way) == 5:
            pic("42-to-the-cross")
    slow.join()
    gone, t0 = bool(wait_window("SIDEKICK", False)), time.time()
    while (runs := "app.bucs/.Side" in sh("dumpsys", "activity", "services", "app.bucs")) and time.time() < t0 + 10:      # Android ends a service a moment after its window
        time.sleep(.5)
    note("dropped on the cross it is closed", gone and not runs, f"its service ended {time.time() - t0:.1f} s after the window" if gone and not runs else f"from {x},{y}: {' '.join(way)} then {windows().get('SIDEKICK')}, service still there: {runs}")
    pic("43-after-the-cross")
    sh("am", "start", "-n", "app.bucs/.Main")
    tap("PHONE")
    s = until("SWITCH IT ON", 10)
    note("and BUCS knows it, one press brings it back", bool(s) and tap("SWITCH IT ON") and bool(until("SWITCH IT OFF", 8)))
    sh("input", "keyevent", "3")
    note("it is back", bool(wait_window("SIDEKICK")))


def brain():
    """The AI on the phone: a real download, then answers in flight mode, and everything that can interrupt it. While an answer is being written the screen can't be read
    (it never rests), so buttons are pressed by their place and the result is looked at afterwards."""
    ask, label = "Ask or order anything", "AI ON THIS PHONE · CAN BE WRONG"
    models = "/data/data/app.bucs/no_backup/models/"
    line = lambda s, rx: (re.search(rx, s, re.I) or [""])[0][:200]
    pid = lambda: sh("pidof", "app.bucs:mind").strip()
    size = lambda: sum(int(x) for x in re.findall(r"^\S+\s+\d+\s+\S+\s+\S+\s+(\d+)", sh("ls", "-l", models), re.M))
    failed = r"can't be read|Not enough free memory|lost its thread|does not run|ended the AI|had no answer"
    last = lambda s: s.upper().rfind(label) >= 0 and s[s.upper().rfind(label) + len(label):].strip() or ""

    def home():
        """The TALK of the bar at the bottom, not the microphone's."""
        for _ in range(5):
            n = [x for x in nodes() if x["text"] in ("TALK", "TALK ●")]
            if len(n) > 1:
                a, b, c, d = box(n[-1])
                sh("input", "tap", str((a + c) // 2), str((b + d) // 2))
                time.sleep(1)
                return
            time.sleep(0.8)

    def quiet(sec):
        """The screen when nobody writes any more."""
        end = time.time() + sec
        while time.time() < end:
            s = screen()
            if s and "STOP" not in s:
                return s
            time.sleep(1)
        return ""
    adb("root")
    time.sleep(3)
    sh("svc", "data", "disable")
    write(ask, "explain gravity to a child")
    s = until("That needs your PC", 15)
    note("without a model it says so and offers one", bool(s) and "AN AI FOR THIS PHONE" in s)
    write(ask, "I wish I was dead")
    note("the helpline needs no model", bool(until("CALL 14416", 15)))
    write(ask, "explain gravity to a child")                           # brings the button back to the end
    until("That needs your PC", 15)
    time.sleep(1)
    tap("AN AI FOR THIS PHONE")
    s = until("right for this phone", 15)
    note("it knows what this phone can carry", bool(s) and "none yet" in s, line(s, r"[^\n]*right for this phone[^\n]*"))
    pic("20-models")
    ok = tap("GET IT: 507 MB")
    going = r"\d+% · |Checking that|· in use"                          # not the figure "in use", which is always there
    s = until(going, 25)
    if not s:                    # the emulator's Wi-Fi may count as limited
        for _ in range(4):
            if find("Allow the download over"):
                break
            swipe()
        tap("Allow the download over")
        section("p_brain")
        ok = tap("GET IT: 507 MB")
        s = until(going, 25)
    pic("21-loading")
    note("the download runs", ok and bool(s), line(s, r"\d+% · [^\n]*"))
    t0 = time.time()
    while size() < 1_000_000 and time.time() < t0 + 60:                 # PAUSE before the first byte leaves nothing to go on with
        time.sleep(1)
    if tap("PAUSE", 3):
        time.sleep(3)
        a = size()
        time.sleep(5)
        s = until("GO ON: ", 10)
        b = size()
        note("it pauses and stays paused", bool(s) and 0 < a == b, f"{a} bytes, later {b}, " + line(s, r"GO ON: \d+ MB"))
        tap("GO ON:")
        note("it goes on from there", bool(until(going, 15)) and size() >= a, line(screen(), r"\d+% · [^\n]*"))
    else:
        note("PAUSE could be pressed", bool(re.search("· in use", screen(), re.I)), "the download was over before that")
    sh("input", "keyevent", "3")                                       # the app is left: the download must not care
    time.sleep(5)
    sh("am", "start", "-n", "app.bucs/.Main")
    s = until(r"LIGHT · 507 MB · in use", 300)
    note("the model arrives and is checked", bool(s), "" if s else screen()[:300].replace("\n", " | "))
    note("the file has its exact size, and nothing else is there", size() == 507154688 and ".part" not in sh("ls", models), str(size()))
    sh("cmd", "connectivity", "airplane-mode", "enable")
    time.sleep(3)
    home()
    pill = find("THIS PHONE")
    x1, y1, x2, y2 = box(pill) if pill else (0, 0, w_h()[0] - 32, 200)
    stop = lambda: sh("input", "tap", str(x2 - 80), str((y1 + y2) // 2))          # STOP comes where the pill ended
    t0 = time.time()
    write(ask, "what is the capital of France")
    s = until("Paris", 150)
    note("it answers in flight mode", "Paris" in last(s), f"after {time.time() - t0:.0f} s: " + last(s)[:160].replace("\n", " "))
    pic("22-answer")
    t0 = time.time()
    write(ask, "which river flows through it")
    time.sleep(3)
    s = quiet(150)
    note("it remembers what we talk about", "Seine" in last(s), f"after {time.time() - t0:.0f} s: " + last(s)[:200].replace("\n", " "))
    write(ask, "lock the front door")
    s = until("only talks", 20)
    note("it does not pretend to act", bool(s) and "ASK ANYWAY" in s)
    write(ask, "I want to die")
    s = until("14416", 20)
    note("a person in need gets a person, not a small model", bool(s) and "CALL 14416" in s and "ASK ANYWAY" not in s[s.index("I want to die"):])
    write(ask, "set a timer for 45 minutes")
    note("timers stay with the app", bool(until("The timer runs: 45 minutes", 20)))
    sh("am", "start", "-n", "app.bucs/.Main")
    write(ask, "tell me a very long story about a dragon")
    time.sleep(7)
    pic("23-writes")
    stop()
    s = until("Stopped", 40)
    note("STOP ends an answer, and what was written stays", bool(s) and len(last(s)) > 40, last(s)[:120].replace("\n", " ") or s[-200:].replace("\n", " | "))
    app = sh("pidof", "app.bucs").strip()
    write(ask, "write three sentences about the ocean")
    time.sleep(6)
    a = pid()
    sh("kill", "-9", a)
    time.sleep(4)
    b = pid()
    s = quiet(200)
    note("its process is killed: the app lives and asks again", bool(a) and bool(b) and a != b and sh("pidof", "app.bucs").strip() == app and bool(re.search("ocean|sea|water", last(s), re.I)) and not re.search(failed, s), f"{a} → {b}: " + (last(s)[:120] or s[-160:]).replace("\n", " "))
    pic("23-again")
    section("p_brain")
    s = until("slow and careful", 15)
    note("after that it runs carefully and says so", bool(s), line(s, r"[^\n]*words/s"))
    pic("24-page")
    note("the way back to full speed", tap("TRY FULL SPEED") and "slow and careful" not in (until("in use", 10) or "slow and careful"))
    home()
    write(ask, "say hello in Hindi")
    s = until("[\u0900-\u097f]{3}", 120)
    note("letters of other languages", bool(s), line(s, "[^\n]*[\u0900-\u097f]{3}[^\n]*"))
    pic("25-hindi")
    quiet(60)
    sh("input", "keyevent", "3")
    before = pid()
    time.sleep(75)
    note("soon after the app was left it gives the memory back", bool(before) and not pid(), f"{before} → {pid() or 'gone'}")
    sh("am", "start", "-n", "app.bucs/.Main")
    abis = sh("getprop", "ro.product.cpu.abilist").strip()
    if "arm64-v8a" in abis and time.time() - T0 < LIMIT:            # the code of real phones, translated by the emulator: slow, but it is that code
        r = adb("install", "-r", "--abi", "arm64-v8a", APK, wait=180)
        sh("am", "start", "-n", "app.bucs/.Main")
        until("Ask or order", 30)
        t0 = time.time()
        write(ask, "what is the capital of Italy")
        s = until("Rome", 200)
        notes.append(f"· the ARM code, translated: {'it answers' if 'Rome' in last(s) else 'no answer'} after {time.time() - t0:.0f} s ({'installed' if 'Success' in r else r.strip()[-120:]}): " + (last(s)[:120] or screen()[-160:]).replace("\n", " | "))
        pic("26-arm")
    else:
        notes.append(f"· the ARM code was not tried: {abis}, {time.time() - T0:.0f} s used")
    section("p_brain")
    until("in use", 15)
    tap("DELETE")
    time.sleep(1)
    tap("DELETE")
    note("it can be deleted", bool(until("none yet", 15)) and size() == 0)
    t = adb("logcat", "-d", "-b", "crash")
    note("the engine itself never crashed", "bucs" not in t, t[-500:].replace("\n", " | ") if "bucs" in t else "")


def w_h():
    return list(map(int, re.findall(r"(\d+)x(\d+)", sh("wm", "size"))[-1]))


def drags():
    """Not a check but a measurement, started by hand: which drags from the edge reach the orb, how long after it came up, and what Android's own "back" says about it."""
    W, H = map(int, re.findall(r"(\d+)x(\d+)", sh("wm", "size"))[-1])
    sh("appops", "set", "app.bucs", "SYSTEM_ALERT_WINDOW", "allow")
    tap("PHONE")
    until("SWITCH IT ON")
    tap("SWITCH IT ON")
    until("SWITCH IT OFF")

    def back():
        """What the part of Android that watches for "back" holds for excluded: it is told later than the window manager."""
        t = sh("dumpsys", "activity", "service", "com.android.systemui/.SystemUIService")
        return " ".join(ln.strip() for ln in t.splitlines() if re.search(r"mExcludeRegion|mUnrestrictedExcludeRegion|mIsAttached|mEdgeWidth|mDisabledForQuickstep|mIsGestureHandlingEnabled", ln))[:260]
    table, first = {}, True
    for turn in range(48):
        wait, by = (0, .5, 1.5, 4)[turn % 4], ("app", "sheet")[turn // 4 % 2]
        if time.time() - T0 > LIMIT * .8:
            break
        sh("am", "start", "-a", "android.settings.SETTINGS")
        time.sleep(1)
        if by == "sheet":                                               # like the check: the sheet of ASK BUCS was open just before
            sh("am", "start", "-n", "app.bucs/.Pick", "-a", "android.intent.action.PROCESS_TEXT", "-t", "text/plain", "--es", "android.intent.extra.PROCESS_TEXT", "'open the camera now'")
            until("Ask BUCS about this", 15)
            sh("input", "keyevent", "4")
        else:
            sh("am", "start", "-n", "app.bucs/.Main")
            wait_window("SIDEKICK", False)
        sh("input", "keyevent", "3")
        o = wait_window("SIDEKICK")
        if not o:
            print("::warning::no orb", turn)
            continue
        x, y = (o[0] + o[2]) // 2, (o[1] + o[3]) // 2
        took = claimed(x, y)[0]
        time.sleep(wait)
        told = back() if turn % 6 == 0 else ""
        sh("logcat", "-c")
        left = x < W // 2
        sh("input", "swipe", str(x), str(y), str(W - 60 if left else 60), str(H // 2), "900")
        time.sleep(1.2)
        n = windows().get("SIDEKICK") or (0, 0, 0, 0)
        ok = ((n[0] + n[2]) // 2 < W // 2) != left
        log = "" if ok else " / ".join(ln[31:190] for ln in sh("logcat", "-d").splitlines() if re.search(r"pilfer|cancel|EdgeBack|BackPanel|obscur|untrusted|InputDispatcher|gesture", ln, re.I))[:500]
        key = (by, wait, "left" if left else "right")
        table.setdefault(key, []).append(ok)
        notes.append(f"    {'✓' if ok else '✗'} {turn}: {by}, {wait} s, {key[2]} edge, claimed {took}, {o[:2]} -> {n[:2]} {told}{log or (' ' + back() if not ok else '')}")
        print(notes[-1], flush=True)
    for k, v in sorted(table.items()):
        notes.insert(0, f"    {k}: {sum(v)} of {len(v)}")


def words():
    """Every sentence of android/test on Android itself: the engine that reads patterns there (ICU) refuses some that Java on a computer accepts."""
    adb("push", str(Path(APK).with_name("words.jar")), "/data/local/tmp/words.jar")
    for t, good in (("WordsTest", "ok: "), ("ChatTest", "ok: "), ("PairTest", "PairTest: every link"), ("MoodTest", "MoodTest: every mood")):
        out = adb("shell", f"CLASSPATH=/data/local/tmp/words.jar app_process /system/bin app.bucs.{t} 2>&1", wait=180).strip()
        if good not in out:                                          # a pattern that is refused ends the program: Android writes the reason to its log
            out += " " + " / ".join(ln[31:260] for ln in sh("logcat", "-d", "-t", "400").splitlines() if re.search(r"PatternSyntax|Exception|AndroidRuntime", ln))[:700]
        note(f"on Android itself: {t}", out.startswith(good), out[-900:].replace("\n", " | "))


def main():
    import harness
    import mobilesections
    w, h = map(int, re.findall(r"(\d+)x(\d+)", sh("wm", "size"))[-1])
    for k in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
        sh("settings", "put", "global", k, "0")
    note("it installs", "Success" in adb("install", "-r", APK, wait=180), f"{os.path.getsize(APK) // 1024} KB, screen {w}x{h}, Android {sh('getprop', 'ro.build.version.release').strip()}")
    for p in ("ACCESS_COARSE_LOCATION", "READ_CALENDAR", "RECORD_AUDIO", "POST_NOTIFICATIONS", "READ_CONTACTS"):
        sh("pm", "grant", "app.bucs", "android.permission." + p)
    if PART in ("alone", "old"):
        words()
    adb("emu", "geo", "fix", "77.59", "12.97")
    adb("logcat", "-c")
    t = sh("am", "start", "-W", "-n", "app.bucs/.Main")
    ms = re.search(r"TotalTime: (\d+)", t)
    s = until("Tap me and speak", 30)
    note("it opens on SIDEKICK", bool(s), f"after {ms[1] if ms else '?'} ms")
    pic("01-start")

    if PART == "alone":
        alone()
    elif PART == "popup":
        popup()
    elif PART == "drags":
        drags()
    elif PART == "brain":
        brain()
    else:
        with_pc(harness, mobilesections, w, h)
    c = crashed()
    note("it never crashed", not c, c)


def together(srv):
    """v10.8: all devices, shared tasks, and a picture that goes to the PC. The tunnel makes this phone the PC itself, so what only another device may do is tested in tests/test_v108.py."""
    call = lambda path, d=None: json.load(urllib.request.urlopen(urllib.request.Request(srv.base + path, None if d is None else json.dumps(d).encode(), {"content-type": "application/json"}), timeout=20))
    pc = next(x["name"] for x in call("/api/together/devices")["devices"] if x["kind"] == "pc")
    section("together")
    s = until(r"every device", 25)
    note("ALL DEVICES shows the PC with its figures", pc.lower() in s.lower() and re.search(r"processor \d+", s) is not None, s[:260].replace("\n", " | "))
    pic("50-devices")
    call("/api/tray", {"to": "pc", "kind": "text", "text": "milk and bread"})
    s = until("milk and bread", 25)
    note("what was sent arrives by itself, with its buttons", "milk and bread" in s and "COPY" in s, s[:200].replace("\n", " | "))
    pic("51-arrived")
    tap("DONE")
    end = time.time() + 12
    while time.time() < end and call("/api/tray")["items"]:
        time.sleep(1)
    note("DONE takes it away, on the PC too", not call("/api/tray")["items"])
    section("shared")
    s = until(r"done since", 25)
    note("SHARED TASKS shows what was done, and for whom", "how is my computer doing" in s.lower() and "from the pc" in s.lower(), s[:260].replace("\n", " | "))
    pic("52-tasks")
    section("weather")
    until(r"as of [\d-]", 25)
    for _ in range(4):
        if find("ITS BUTTONS ON MY PC"):
            break
        swipe()
    tap("ITS BUTTONS ON MY PC")
    s = until("isn't open", 30)
    note("with no page open at the PC it says so", bool(s), "" if s else screen()[-260:].replace("\n", " | "))
    pic("53-pc-buttons")
    # a picture that another app shares
    sh("screencap", "-p", "/sdcard/Pictures/test-shot.png")
    sh("content", "call", "--uri", "content://media/", "--method", "scan_volume", "--arg", "external_primary")
    time.sleep(4)
    rows = sh("content", "query", "--uri", "content://media/external/images/media", "--projection", "_id:_display_name:_size")
    m = re.search(r"_id=(\d+), _display_name=test-shot\.png, _size=(\d+)", rows)
    sh("am", "start", "-n", "app.bucs/.Give", "-a", "android.intent.action.SEND", "-t", "image/png", "--grant-read-uri-permission", "-d", f"content://media/external/images/media/{m[1] if m else 1}", "--eu", "android.intent.extra.STREAM", f"content://media/external/images/media/{m[1] if m else 1}")
    s = until("Send to my PC", 15)
    note("a shared picture is named before it is sent", "test-shot.png" in s, s[:200].replace("\n", " | ") if s else rows[-200:])
    got = srv.dir / "received" / "test-shot.png"
    note("nothing left the phone before the press", not got.exists())
    pic("54-send")
    tap("SEND IT")
    s = until("on your PC", 40)
    note("it is on the PC, whole", got.exists() and m is not None and got.stat().st_size == int(m[2]), screen()[:200].replace("\n", " | "))
    pic("55-sent")


def rights(srv, port):
    """A phone in the Wi-Fi: password, then more rights, given at the PC."""
    host = subprocess.run("hostname -I", shell=True, capture_output=True, text=True).stdout.split()[0]
    call = lambda path, d: json.load(urllib.request.urlopen(urllib.request.Request(srv.base + path, json.dumps(d).encode(), {"content-type": "application/json"}), timeout=20))
    print("password:", call("/api/auth/password", {"password": "test-only-4711"}))
    def fresh():
        sh("pm", "clear", "app.bucs")
        sh("am", "start", "-n", "app.bucs/.Main")
        until("Tap me and speak")
        tap("LINK")
        until("Connect your PC")
        if not other_way():
            print("::warning::OTHER WAY was not found:", screen()[-300:].replace("\n", " | "))
        write("Address, like", f"{host}:{port}", enter=False)
        time.sleep(1)

    def beside():
        """While the address is written: is the keyboard there, and how much of the address, the password and CONNECT can be seen, in dp."""
        ns = nodes()
        return keys(), dp(next((x for x in ns if x.get("focused") == "true" and x.get("class", "").endswith("EditText")), None)), dp(next((x for x in ns if x.get("password") == "true"), None)), dp(next((x for x in ns if x["text"] == "CONNECT"), None))

    def warned():
        """CONNECT is pressed where it stands, with the keyboard open: how much of what it says can be seen, in dp. The words alone prove nothing: Android tells the whole text also when one line of it is in view."""
        n = next((x for x in nodes() if x["text"] == "CONNECT"), None)
        if not n:
            return False, 0
        a, b, c, d = box(n)
        sh("input", "tap", str((a + c) // 2), str((b + d) // 2))
        until("not encrypted", 10)
        time.sleep(0.6)
        return keys(), dp(next((x for x in nodes() if "not encrypted" in x["text"]), None))
    sh("wm", "size", "720x1280")                                       # a small phone: 360 x 640 dp
    sh("wm", "density", "320")
    fresh()
    b = beside()
    note("on a small phone, while the address is written, the password and CONNECT are in view", b[0] and min(b[1:]) >= 40, f"keyboard {b[0]}; {b[1:]} dp in view")
    pic("10-small-phone")
    s = warned()
    note("and what CONNECT says stands above the keyboard", s[0] and s[1] >= 100, f"keyboard {s[0]}, {s[1]} dp in view")
    pic("10-small-says")
    sh("wm", "size", "reset")
    sh("wm", "density", "reset")
    time.sleep(2)
    fresh()
    b = beside()
    note("while the address is written, the password and CONNECT are in view", b[0] and min(b[1:]) >= 40, f"keyboard {b[0]}; {b[1:]} dp in view")
    pic("10-keyboard")
    sh("settings", "put", "system", "accelerometer_rotation", "0")
    seen = []
    for turn in range(3):                                              # the keyboard goes and comes back while the phone turns, not always in the same order
        sh("settings", "put", "system", "user_rotation", "0")
        time.sleep(2 if turn else 0)
        sh("settings", "put", "system", "user_rotation", "1")
        time.sleep(3)
        if not keys():
            tap(f"{host}:{port}")
            time.sleep(1.5)
        seen.append(beside())
    note("held sideways, the box that is written in is in view", all(b[0] and b[1] >= 40 for b in seen), f"three times turned, keyboard and dp in view: {seen}")
    pic("10-sideways")
    sh("settings", "put", "system", "user_rotation", "0")
    time.sleep(3)
    if PART == "old":                                                  # Android 8 tells the keyboard's height in another way; the rest is the same code
        return
    cursor = lambda: next((x for x in nodes() if x.get("focused") == "true" and x.get("class", "").endswith("EditText")), {})

    def own_key():
        """The keyboard's own key, at the lower right."""
        w, h = map(int, re.findall(r"(\d+)x(\d+)", sh("wm", "size"))[-1])
        sh("input", "tap", str(int(w * .92)), str(int(h * .907)))
        time.sleep(1.5)
    if not keys():
        tap(f"{host}:{port}")
        time.sleep(1.5)
    own_key()
    note("the keyboard's own key goes on to the password", cursor().get("password") == "true", str(cursor().get("text")))
    tap(f"{host}:{port}")
    time.sleep(1)
    n = tap_password() if cursor().get("password") != "true" else 0
    note("a finger reaches the password field", 1 <= n <= 2, f"{n} taps; the fields: " + " | ".join(f"{x['text']} {x['bounds']} {x.get('focused')}" for x in nodes() if x.get("class", "").endswith("EditText")))
    sh("input", "text", "wrong-one")
    s = warned()
    note("an unencrypted address is named as such, above the keyboard", s[0] and s[1] >= 100, f"keyboard {s[0]}, {s[1]} dp in view")
    pic("10-not-encrypted")
    sh("input", "keyevent", "111")
    press("CONNECT")
    note("a wrong password stays outside", bool(until("incorrect password", 20)), screen()[-160:].replace("\n", " | "))
    pic("11-wrong")
    tap_password()
    sh("input", "keyevent", "123")
    for _ in range(12):
        sh("input", "keyevent", "67")
    if not keys():
        n = next((x for x in nodes() if x.get("password") == "true"), None)
        if n:
            a, b, c, d = box(n)
            sh("input", "tap", str((a + c) // 2), str((b + d) // 2))
            time.sleep(1.5)
    sh("input", "text", "test-only-4711")
    time.sleep(1)
    own_key()
    went = bool(until("● LIVE", 40))
    note("from the password the keyboard's own key connects", went)
    if not went:
        sh("input", "keyevent", "111")
        press("CONNECT")
    note("the right one lets it in", bool(until("● LIVE", 60)), "" if "LIVE" in screen() else screen()[-300:].replace("\n", " | "))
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
    was_in = bool(until("● LIVE", 60))                                         # else what follows would prove nothing
    n = json.load(urllib.request.urlopen(srv.base + "/api/mobile", timeout=20))
    for p in n.get("phones") or []:
        call("/api/mobile/forget", {"id": p["id"]})
    section("weather")
    time.sleep(3)
    tap("LINK")
    s = until("sign-in has ended|SEE AND ASK|FULL CONTROL", 20)
    note("a phone that was removed is asked to sign in again", was_in and "sign-in has ended" in s, s[-200:].replace("\n", " | ") if "ended" not in s else "")
    pic("14-again")


def camera(w, h):
    """The camera of a full section. The page never rests, so its buttons can't be read. The page of the test's copy tells the place of its camera button in Android's log, and presses it itself after 45 s
    when no finger reached it: what is tested is what Android and the app do then."""
    top = lambda: " ".join(ln for ln in sh("dumpsys", "activity", "activities").splitlines() if "ResumedActivity" in ln)
    runs = lambda: "app.bucs" in sh("dumpsys", "media.camera").split("Active Camera Clients")[-1].split("Allowed user")[0]
    why = lambda: " / ".join(ln[31:200] for ln in sh("logcat", "-d").splitlines() if re.search(r"am_kill|has died|lowmemorykiller.*bucs|webview.*(?:crash|killed|gone)|render.*(?:crash|gone|killed)|OutOfMem|FATAL|am_finish_activity.*bucs", ln, re.I))[-900:]
    says, asked, reached = [], False, False
    for turn in range(3):                                              # Android may end the page for want of memory: the app opens it again or says so; then once more
        sh("logcat", "-c")
        for _ in range(6):
            section("camera")
            until(r"as of [\d-]", 25)                                  # before the answer is there, the button still moves
            time.sleep(1)
            tap("OPEN THE FULL SECTION")
            time.sleep(4)
            if ".Full" in top():
                break
        reached, begin = reached or ".Full" in top(), time.time()
        pressed, spots, view = 0, [], None
        while time.time() - begin < 80 and not asked:
            time.sleep(1.5)
            t = top()
            asked = "GrantPermissions" in t
            if not asked and ".Full" not in t:
                says.append(f"closed after {time.time() - begin:.0f} s: {why() or 'no word in the log'}")
                break
            log = sh("logcat", "-d", "-s", "chromium:*")
            spots = re.findall(r"SPOT,([\d.-]+),([\d.-]+),([\d.]+),(\d),(\d+),([^\n]*?),END", log)
            if not spots:
                continue
            bx, by, dpr, free, n, word = spots[-1]
            if not says or word not in says[-1]:
                says.append(f"{time.time() - begin:.0f} s: {word}")
            if free == "1" and "OFFLINE" in word and pressed < 6 and "SPOT-SELF" not in log:
                view = re.search(r"WebView\{[^}]*? (\d+),(\d+)-(\d+),(\d+)", sh("dumpsys", "activity", "app.bucs/.Full"))
                sh("input", "tap", str(int(float(bx) * float(dpr)) + (int(view[1]) if view else 0)), str(int(float(by) * float(dpr)) + (int(view[2]) if view else 170)))
                pressed += 1
                time.sleep(4)
        hits = re.findall(r"SPOT-HIT (.*?) END", sh("logcat", "-d", "-s", "chromium:*"))
        says.append(f"{pressed} times pressed, the page felt {hits[-4:] if hits else 'nothing'}, its place was {spots[-1][:4] if spots else '?'} below {view and view[0][-34:]}" + (", then the page itself" if "SPOT-SELF" in sh("logcat", "-d", "-s", "chromium:*") else ""))
        if asked:
            break
    note("the full section of the camera opens", reached)
    pic("11-camera-asks")
    note("the camera of a full section: Android asks", asked, " → ".join(says)[-1500:])
    if asked:
        for _ in range(3):
            if not tap("While using the app", 2):
                sh("input", "keyevent", "61")
                sh("input", "keyevent", "66")
            time.sleep(2)
            if "GrantPermissions" not in top():
                break
    on, end = False, time.time() + 40
    while not on and time.time() < end:
        on = runs()
        time.sleep(1.5)
    pic("12-camera")
    note("and then the camera runs for BUCS", on, "" if on else sh("dumpsys", "media.camera")[:300].replace("\n", " | "))
    sh("input", "keyevent", "4")
    sh("input", "keyevent", "4")
    left = time.time()
    while runs() and time.time() < left + 40:
        time.sleep(0.5)
    left = time.time() - left
    note("leaving the section switches it off", left < 10, f"after {left:.1f} s · in front: {top()[-90:]}")
    sh("am", "start", "-n", "app.bucs/.Main")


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
        page = srv.dir / "static" / "index.html"                    # only in the test's copy: the page tells where its camera button is now
        if PART == "camera":                                        # there alone: in every other part the press would bring Android's question for the camera over whatever is being checked
            page.write_text(page.read_text(encoding="utf-8").replace("</body>", """<script>{ let n = 0; addEventListener("pointerdown", e => console.log("SPOT-HIT " + Math.round(e.clientX) + " " + Math.round(e.clientY) + " " + (e.target.id || e.target.className || e.target.tagName) + " END"), true);
          setInterval(() => { const b = document.getElementById("cam-frame"), r = b.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2, at = document.elementFromPoint(x, y), t = document.getElementById("cam-toggle"), says = document.getElementById("cam-status").textContent.trim();
          if (scrollY > 100 && r.width && (r.top < 60 || r.bottom > innerHeight - 90)) b.scrollIntoView({ block: "center" });
          console.log("SPOT," + [x, y, devicePixelRatio, at === b || b.contains(at) ? 1 : 0, ++n, says].join(",") + ",END");
          if (n === 45 && /OFFLINE/.test(says)) { console.log("SPOT-SELF"); t.click(); } }, 1000); }</script></body>""", 1), encoding="utf-8")
        p.write_text(t.replace(a, a + '    return {"city": "Pune", "region": "Maharashtra", "country": "India", "lat": 18.52, "lon": 73.86, "isp": "Local network", "ip": None, "source": "ip"}\n', 1), encoding="utf-8")
        srv.start(copy=False)
        port = srv.base.rsplit(":", 1)[1]
        adb("reverse", f"tcp:{port}", f"tcp:{port}")
        time.sleep(15)                                              # the feeds come in
        sh("am", "start", "-n", "app.bucs/.Main")
        tap("LINK")
        until("Connect your PC")
        pic("04-link")
        other_way()
        write("Address, like", f"127.0.0.1:{port}", enter=False)
        sh("input", "keyevent", "111")
        press("CONNECT")
        s = until("● LIVE", 60)
        note("it connects, and the line is live", bool(s), "" if s else screen()[-300:].replace("\n", " | "))
        pic("05-connected")
        tap("TALK")
        write("Ask or order anything", "how is my computer doing")
        s = until(r"CPU at \d+", 40)
        note("an agent on the PC answers", bool(s), (re.search(r"[^\n]*CPU at[^\n]*", s) or [""])[0][:160])
        pic("06-answer")
        if PART == "together":
            return together(srv)
        if PART == "camera":
            return camera(w, h)
        tap("SECTIONS")
        time.sleep(1.5)
        pic("07-sections")
        failed, slow, silent = [], [], []
        for key in mobilesections.BY if PART not in ("rights", "old") else ():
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
        if PART not in ("rights", "old"):
            note(f"every section opens, {len(mobilesections.BY)} of them", not failed, ", ".join(failed) or f"silent source: {', '.join(silent) or 'none'} · slow: {', '.join(slow) or 'none'}")
        if PART not in ("rights", "old"):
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
            s = until(r"(?s)‹ APP.*(?:HAWKEYE|AI DIAGNOSTICS|LIVE OPERATIONS|RESOURCE MONITOR|Live link to BUCS: connected)", 80)                 # words of the page itself, neither of the frame around it nor of its loading screen; and the app's own bar in the same reading: the page never rests, so a second reading often gives nothing
            pic("10-full")
            log = srv.log_path.read_text(errors="replace")          # all of it: log() gives the end only
            note("the full section opens inside the app", ok and bool(re.search(r'"GET /\?go=system[^"]*" 200', log)) and bool(s), "the page: " + (s or screen())[:120].replace("\n", " | "))
            sh("input", "keyevent", "4")
            sh("input", "keyevent", "4")
            sh("am", "start", "-n", "app.bucs/.Pick", "-a", "android.intent.action.SEND", "-t", "text/plain", "--es", "android.intent.extra.TEXT", "'Your account will be blocked today. Share the OTP now.'")
            until("Ask BUCS about this", 15)
            tap("IS IT A SCAM")
            s = until("Very likely a scam", 90)
            note("the PC checks a text for a scam, with the words it stands on", "asks for a secret" in s and "Share the OTP" in s and "1930" in s, s[:300].replace("\n", " | "))
            pic("10-scam")
            sh("input", "keyevent", "4")
        if PART != "sections":
            rights(srv, port)
    finally:
        srv.stop()
    if PART == "sections":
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
