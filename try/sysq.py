"""A question of macOS itself comes up while keys are being pressed (GitHub's Macs only).
A) Does a person's Return always answer it, and if not, where did it go?
B) What does BUCS see at the moment the question takes the keyboard? Letters are typed all the time; how many went into the question unseen?"""
import ctypes, os, platform, string, subprocess, sys, tempfile, time
from pathlib import Path
sys.path[:0] = [os.getcwd(), os.path.join(os.getcwd(), "tools")]
import pyautogui
import frontmac as fm
import real_checks as rc
pyautogui.FAILSAFE, pyautogui.PAUSE = False, 0
WHERE, UNC = f"macOS {platform.mac_ver()[0]} {platform.machine()}", "UserNotificationCenter"


def note(title, ok, text):
    print(f"::{'notice' if ok else 'error'} title={title} · {WHERE}::" + text.replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


def raw(e, name):
    v, cf = fm._attr(e, name), fm._lib[1]
    if v is None or cf.CFGetTypeID(v.p) != cf.CFStringGetTypeID():
        return ""
    buf = ctypes.create_string_buffer(20000)
    return buf.value.decode("utf-8", "replace") if cf.CFStringGetCString(v.p, buf, 20000, fm.UTF8) else ""


def written():
    """The text in TextEdit's window, also while something else is in front."""
    todo, n = list(fm._many(fm._app(editor), "AXWindows", 3)), 0
    while todo and n < 80:
        e = todo.pop(0); n += 1
        if fm._text(e, "AXRole") == "AXTextArea":
            return raw(e, "AXValue")
        todo += fm._many(e, "AXChildren", 30)
    return ""


def windows():
    """(owner, layer) of every window on the screen, front to back."""
    ax, cf = fm._lib
    screen, n, out = fm.Ref(ax.CGWindowListCopyWindowInfo(1, 0)), ctypes.c_int64(), []
    for i in range(cf.CFArrayGetCount(screen.p) if screen.p else 0):
        w = cf.CFArrayGetValueAtIndex(screen.p, i)
        v, buf = cf.CFDictionaryGetValue(w, fm._word("kCGWindowOwnerName")), ctypes.create_string_buffer(300)
        ok = bool(v) and cf.CFStringGetCString(v, buf, 300, fm.UTF8)
        l = cf.CFDictionaryGetValue(w, fm._word("kCGWindowLayer"))
        out.append((buf.value.decode("utf-8", "replace") if ok else "?", n.value if l and cf.CFNumberGetValue(l, 4, ctypes.byref(n)) else None))
    return out


def at(name):
    todo = [fm._attr(fm._app(fm.program()[0]), "AXFocusedWindow")]
    while todo:
        e = todo.pop(0)
        if e and fm._text(e, "AXRole") == "AXButton" and fm._name(e).replace("’", "'") == name:
            return fm.middle(e)
        todo += fm._many(e, "AXChildren") if e else []


def calm():
    """No question on the screen: the person says No to all of them, also to GitHub's own."""
    for _ in range(8):
        if fm.program()[1] != UNC and not any(o == UNC for o, _ in windows()):
            return
        spot = at("Don't Allow")
        pyautogui.click(*spot) if spot else pyautogui.press("escape")
        time.sleep(0.8)


def question():
    return subprocess.Popen([sys.executable, "-c", rc.FROM_MACOS], stdout=subprocess.PIPE, text=True)


def to_editor():
    subprocess.run(["open", "-a", "TextEdit"], timeout=30)
    rc.until(lambda: fm.program()[1] == "TextEdit", 15, 0.1)
    time.sleep(0.6)


doc = Path(tempfile.mkdtemp()) / "typing.txt"
doc.write_text("")
fm.allowed(); calm()
subprocess.run(["open", "-a", "TextEdit", str(doc)], timeout=60)
rc.until(lambda: fm.program()[1] == "TextEdit", 40, 0.2)
time.sleep(2); calm(); to_editor()
editor = fm.program()[0]
pyautogui.write("start", interval=0.02); time.sleep(0.6)
note("Prepared", written() == "start", f"in front {fm.program()}, TextEdit holds “{written()[:40]}”, allowed {fm.allowed()}")

took = []
for _ in range(6):
    t = time.perf_counter(); fm.program(); a = time.perf_counter(); c = fm.cursor(); b = time.perf_counter(); took.append((round((a - t) * 1000), round((b - a) * 1000)))
t = time.perf_counter(); n = len(windows()); took_w = (time.perf_counter() - t) * 1000

rows, bad = [], 0
for i in range(8):
    calm(); to_editor(); p = question()
    up = rc.until(lambda: fm.program()[1] == UNC, 20, 0.1); time.sleep(1)
    near, was = fm.cursor().get("near", "")[:44], len(written())
    t = time.perf_counter(); pyautogui.press("enter")
    got = rc.until(lambda: p.poll() is not None, 3, 0.02); ms = (time.perf_counter() - t) * 1000
    if got:
        rows.append(f"{i + 1}: “{near}” answered “{p.communicate()[0].strip()}” after {ms:.0f} ms")
    else:
        bad += 1
        row = f"{i + 1}: {'' if up else 'never in front, '}“{near}” NOT answered; in front {fm.program()[1]}, TextEdit grew by {len(written()) - was}, windows {[w for w in windows() if w[1] and 0 < w[1] < 24 or w[0] == UNC][:6]}"
        pyautogui.press("enter"); again = rc.until(lambda: p.poll() is not None, 3, 0.02)
        rows.append(row + f"; the second Return: {'answered “' + p.communicate()[0].strip() + '”' if again else 'nothing either'}")
    p.kill(); time.sleep(0.4)
note("A person's Return at a question of macOS", not bad, f"{8 - bad} of 8 answered\n" + "\n".join(rows))

rows, worst, unseen = [], 0.0, 0
for i in range(8):
    calm(); to_editor(); was = len(written()); p, log = question(), []
    for c in (string.ascii_lowercase + string.digits) * 3:
        a = time.perf_counter(); who = fm.program()[1]; b = time.perf_counter()
        shown = any(o == UNC for o, _ in windows()); w = time.perf_counter()
        pyautogui.press(c); log.append((who, b, shown, w, time.perf_counter()))
        if len(log) > 6 and all(x[0] == UNC for x in log[-6:]):
            break
    time.sleep(0.6)
    landed = len(written()) - was
    front = next((k for k, x in enumerate(log) if x[0] == UNC), None)
    seen = next((k for k, x in enumerate(log) if x[2]), None)
    if front is None:
        rows.append(f"{i + 1}: the question never came to the front; {landed} of {len(log)} letters in TextEdit, seen on the screen at {seen}"); bad += 1
    else:
        lost = max(0, front - landed); gap = (log[front][1] - log[landed][4]) * 1000 if lost else 0.0
        unseen += lost; worst = max(worst, gap)
        rows.append(f"{i + 1}: {len(log)} letters, {landed} in TextEdit; named as the program in front from letter {front + 1}, its window on the screen from {seen + 1 if seen is not None else '-'}; "
                    f"UNSEEN IN THE QUESTION: {lost} ({gap:.0f} ms); one round {(log[-1][4] - log[0][1]) / max(1, len(log) - 1) * 1000:.0f} ms")
    calm(); p.kill()
note("What BUCS sees while a question of macOS comes up", not unseen, f"{unseen} letters went into the question while another program was named, at most {worst:.0f} ms late\n" + "\n".join(rows) +
     f"\n(front program, whole cursor) in ms: {took}; list of the {n} windows: {took_w:.1f} ms")
