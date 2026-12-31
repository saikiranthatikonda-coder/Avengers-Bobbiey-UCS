"""The SIDEKICK popup on a real screen, used with a real mouse and real keys: stroke it, open the menu, press tiles, pick an agent and type, let it
follow, throw it, change its size, close it. Only on a test machine (CI=true): it moves the mouse and types."""

import math
import os
import platform
import sys
import threading
import time
import tkinter
import traceback
from pathlib import Path

if os.environ.get("CI") != "true":
    sys.exit("only on a test machine: this moves the mouse and types")
ROOT = Path(__file__).resolve().parent.parent


def crashed(kind, e, tb):
    text = "".join(traceback.format_exception(kind, e, tb))[-1800:]
    print(text, flush=True)
    print("::error title=SIDEKICK check crashed::" + text.replace("%", "%25").replace("\n", "%0A"), flush=True)


sys.excepthook = crashed
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tests")]
import pyautogui                                             # noqa: E402

import real_checks as rc                                     # noqa: E402
import sidekick_app as sk                                    # noqa: E402

pyautogui.FAILSAFE, pyautogui.PAUSE = False, 0
WHERE, ROWS = f"{platform.system()} {platform.release()} {platform.machine()}", []


def note(what, ok, detail=""):
    ROWS.append((ok, what, detail))
    print(("OK   " if ok else "FAIL ") + what + " · " + str(detail), flush=True)


def until(fn, sec=6.0, step=0.02):
    end = time.time() + sec
    while time.time() < end:
        x = fn()
        if x:
            return x
        time.sleep(step)
    return None


def person(app, b):
    """What a person does, from a second thread; the window runs in the first."""
    s, log = app.ui, []
    root, flip = app.root, app.flip

    def flipped(*a):
        was = s["page"]
        flip(*a)
        log.append(f"flip {was or '-'}→{s['page'] or '-'}")
    app.flip = flipped
    for i in (1, 2, 3):
        root.bind(f"<Button-{i}>", lambda e, i=i: log.append(f"button {i}"), add="+")
    mid = lambda: (int(app.at[0]), int(app.at[1]))

    def spot(name):
        h = next((h for h in app.hits if h[4] == name), None)
        return h and (int(app.org[0] + (h[0] + h[2]) / 2), int(app.org[1] + (h[1] + h[3]) / 2))

    def press(name, sec=4.0):
        at = until(lambda: spot(name), sec)
        if not at:
            return False
        for _ in range(20):                                  # until the menu has come to rest, as an eye waits for it
            time.sleep(0.08)
            was, at = at, spot(name) or at
            if was == at:
                break
        pyautogui.moveTo(*at)
        time.sleep(0.15)
        pyautogui.click()
        time.sleep(0.25)
        return True
    if not until(lambda: getattr(app, "hits", None) and app.view.get("mic"), 20):
        return note("the popup opens and hears from BUCS", False, f"{app.view}")
    note("the popup opens and hears from BUCS", True, f"at {mid()}, scale {app.k:.2f}")
    x, y = mid()
    pyautogui.moveTo(x - 300, y - 200)
    time.sleep(0.4)
    left = s["gaze"][0]
    moods, frames, t0 = set(), app.count, time.time()
    for i in range(70):                                      # a stroking hand
        pyautogui.moveTo(x + int(18 * math.sin(i * 0.55)), y)
        moods.add(s["mood"])
        time.sleep(0.02)
    fps = (app.count - frames) / (time.time() - t0)
    note("the eyes follow the pointer, and stroking makes hearts", left < -0.4 and "love" in moods, f"gaze {left:.2f}, moods {sorted(moods)}, {fps:.0f} pictures a second")
    pyautogui.moveTo(x, y)
    pyautogui.click(button="right")
    note("the other mouse button opens the menu", bool(until(lambda: s["page"] == "ASK", 2)), s["page"])
    seen, act = [], app.act
    app.act = lambda name: (seen.append((time.time(), name)), act(name))[1]
    lost, late = [], 0.0
    for p in ("DO", "GO", "ARMY", "NOW", "AUTO", "PLAY", "ASK") * 3:
        n, t0 = len(seen), time.time()
        there = press(f"page:{p}")
        t1 = time.time() - 0.25                              # when the button was let go
        if not until(lambda: s["page"] == p, 2):
            lost.append(f"{p}: {'pressed' if there else 'no such key'}, page {s['page'] or 'folded'}, heard {[x[1] for x in seen[n:]]}, press {app.press}, key {spot(f'page:{p}')}, pointer {tuple(pyautogui.position())}")
        elif seen[n:]:
            late = max(late, seen[-1][0] - t1)
    note("every page opens with a click, three rounds", not lost, "; ".join(lost) or f"21 of 21, the slowest after {late * 1000:.0f} ms")
    press("page:NOW")
    now = until(lambda: app.view.get("now"), 6) or {}
    note("NOW shows measured numbers", {"cpu", "mem", "disk"} <= set(now), now)
    press("page:ASK")
    press("tile:ASK.5")
    got = until(lambda: "computer" in str(app.view.get("heard")) and app.view.get("reply"), 15)
    note("a tile asks and the answer appears", bool(got), f"{app.view.get('heard')} → {str(got)[:90]}")
    press("page:ARMY")
    press("army:doom")
    if until(lambda: app.focused, 3):
        time.sleep(0.4)
        pyautogui.write("what is the time", interval=0.02)
        time.sleep(0.2)
        pyautogui.press("enter")
    heard = until(lambda: "time" in str(app.view.get("heard")) and app.view.get("heard"), 8)
    note("tap an agent, type, and that agent is asked", str(heard).lower().startswith("doom, what is the time"), heard)
    note("the menu folds after sending", not s["page"], s["page"] or "folded")
    pyautogui.moveTo(*mid())
    log.clear()
    pyautogui.click(button="right")
    time.sleep(0.5)
    note("the menu opens again after typing", bool(s["page"]), f"{s['page'] or 'folded'}; heard: {log}; Tk {tkinter.Tcl().eval('info patchlevel')}; pointer {tuple(pyautogui.position())}, face {mid()}, there: {app.at_point(*pyautogui.position()) or 'nothing'}")
    if not s["page"]:
        app.open_menu("ASK")
    press("page:PLAY")
    size = app.paint.k
    press("tile:PLAY.5")
    note("SIZE makes it bigger at once, and it is drawn", app.paint.k > size and bool(app.hits), f"{size:.2f} → {app.paint.k:.2f}")
    press("tile:PLAY.1")
    note("DANCE dances", s["mood"] == "dance", s["mood"])
    was, at = app.face, spot("tile:PLAY.11")                 # v11.2: a quick second press used to be lost
    if at:
        pyautogui.moveTo(*at)
    time.sleep(0.2)
    for _ in range(4):
        pyautogui.click()
        time.sleep(0.09)
    time.sleep(0.4)
    note("four quick presses on a tile are four presses", app.face - was == 4, app.face - was)
    press("mic")                                             # no listener on a new computer: the press must say so, not stay silent
    note("the microphone key answers", bool(until(lambda: s.get("note"), 10)), s.get("note"))
    at = spot("tile:PLAY.1")
    if at:                                                   # a hand that slips a little while it presses
        pyautogui.moveTo(*at)
        pyautogui.mouseDown()
        time.sleep(0.05)
        pyautogui.moveTo(at[0] + 7, at[1] + 5)
        time.sleep(0.05)
        pyautogui.mouseUp()
        time.sleep(0.3)
        note("a slipping hand still presses", s["mood"] == "dance", s["mood"])
    press("tile:PLAY.0")
    note("FOLLOW ME is on", "follow" in s["flags"], s["flags"])
    note("and folds the menu by itself", not until(lambda: False, 0.4) and not s["page"], s["page"] or "folded")
    w, h = pyautogui.size()
    for i in range(20):
        pyautogui.moveTo(int(w * (0.7 - i * 0.02)), int(h * 0.5))
        time.sleep(0.03)
    time.sleep(2.2)
    far = math.hypot(app.at[0] - w * 0.32, app.at[1] - h * 0.5)
    note("it follows the pointer and stays beside it", far < app.paint.p(150), f"{far:.0f} px away, {app.paint.p(120)} wanted")
    got = []                                                 # v10.4: it follows, and still every option can be pressed
    for name in [x[0] for x in sk.ICONS if x[0] not in ("close", "stop")]:
        for i in range(12):
            pyautogui.moveTo(int(w * 0.3) + i * 3, int(h * 0.42))
            time.sleep(0.02)
        time.sleep(1.6)
        for i in range(1, 13):                               # a hand on its way to the orb, which may still be moving
            a, o = pyautogui.position(), mid()
            pyautogui.moveTo(int(a[0] + (o[0] - a[0]) * i / 12), int(a[1] + (o[1] - a[1]) * i / 12))
            time.sleep(0.02)
        at = until(lambda: spot(name), 3)
        if at:
            a = pyautogui.position()
            for i in range(1, 13):
                pyautogui.moveTo(int(a[0] + (at[0] - a[0]) * i / 12), int(a[1] + (at[1] - a[1]) * i / 12))
                time.sleep(0.015)
            time.sleep(0.12)
        got.append((name, s["hover"] == name))
    note("while it follows, the pointer reaches every option", all(ok for _n, ok in got), [n for n, ok in got if not ok] or f"{len(got)} of {len(got)}")
    press("menu")
    note("and a click opens the menu while it follows", bool(until(lambda: s["page"], 2)) and "follow" in s["flags"], s["page"])
    press("page:AUTO")
    press("tile:AUTO.0")
    on = until(lambda: (app.view.get("auto") or {}).get("mode") == "task", 4)
    press("tile:AUTO.2")
    note("AUTOPILOT goes on and off with a click", bool(on) and bool(until(lambda: (app.view.get("auto") or {}).get("mode") == "off", 4)), app.view.get("auto"))
    pyautogui.moveTo(*mid())
    pyautogui.click(button="right")
    time.sleep(0.3)
    app.flag("follow", False)
    let_go = []
    for _ in range(3):                                       # a rented Mac draws 12 to 20 pictures a second: a person would throw again
        pyautogui.moveTo(*mid())
        time.sleep(0.2)
        x, y = mid()
        way = 1 if x < w / 2 else -1                             # towards the middle, not into the nearest edge
        app.root.after(0, lambda: app.root.bind("<ButtonRelease-1>", lambda _e: let_go.append(
            f"{len(app.trail)} points over {1000 * (app.trail[-1][0] - app.trail[0][0]):.0f} ms, let go {1000 * (time.time() - app.trail[-1][0]):.0f} ms later, a picture takes {1000 * app.pace:.0f} ms"), add="+"))
        time.sleep(0.2)
        pyautogui.mouseDown()
        for i in range(8):
            to = x + i * 26 * way
            if sys.platform == "darwin":                        # a Mac knows a drag only by its own kind of event
                import Quartz as q
                q.CGEventPost(q.kCGHIDEventTap, q.CGEventCreateMouseEvent(None, q.kCGEventLeftMouseDragged, (to, y), 0))
            else:
                pyautogui.moveTo(to, y)
            time.sleep(0.012)
        pyautogui.mouseUp()
        flew = until(lambda: app.fly is not None, 0.5)
        if flew:
            break
        time.sleep(0.6)
    until(lambda: app.fly is None, 6)
    l, t, r, bt = app.area()
    note("thrown, it glides and stays on the screen", bool(flew) and l < app.at[0] < r and t < app.at[1] < bt, f"{x} → {app.at[0]:.0f}; {let_go}")
    note("sounds", True, f"played: {app.sang or 'none'}; refused by this machine: {app.dumb or 'none'}")
    pyautogui.moveTo(*mid())
    time.sleep(0.4)
    press("close")
    note("it closes", bool(until(lambda: app.quit, 4)), app.quit)


def main():
    with rc.Bucs() as b:
        port = int(b.s.base.rsplit(":", 1)[1])
        b.ask("/api/sidekick/live", {"on": False})
        app = sk.App(port)
        app.prefs_file = Path(os.environ.get("RUNNER_TEMP", ".")) / "sidekick_ui.json"
        app.count, app.sang, app.dumb, play, draw = 0, [], [], app.chirps.play, app.draw

        def counted():
            app.count += 1
            return draw()

        def heard(name, view):
            ok = play(name, view)
            (app.sang if ok else app.dumb).append(name)
            return ok
        app.draw, app.chirps.play = counted, heard

        def go():
            try:
                person(app, b)
            except Exception:
                note("the check itself", False, traceback.format_exc()[-600:])
            done()
        threading.Thread(target=go, daemon=True).start()
        threading.Timer(210, done).start()
        try:
            app.root.mainloop()
        except Exception as e:
            note("the window", False, repr(e))
        time.sleep(20)                                       # done() ends the program when the person has finished


def done():
    rows = "%0A".join(f"{'✓' if ok else '✗'} {w}: {str(d)[:300]}".replace("\n", " ") for ok, w, d in ROWS)
    print(f"::notice title=SIDEKICK · {WHERE}::{rows}", flush=True)
    os._exit(0 if ROWS and all(r[0] for r in ROWS) else 1)


if __name__ == "__main__":
    main()
