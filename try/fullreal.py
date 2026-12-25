"""The browser's own full screen, in a visible Chrome on a test machine: does Ctrl+K open over it, and does every jump lead out of it?"""
import asyncio, base64, io, json, os, shutil, subprocess, sys, tempfile, time, urllib.request
sys.path[:0] = ["tests", "."]
import websockets
from PIL import Image, ImageChops, ImageStat
from harness import IsolatedServer
WIN = sys.platform == "win32"
chrome = r"C:\Program Files\Google\Chrome\Application\chrome.exe" if WIN else shutil.which("google-chrome")
rows, bad = [], []


def tell(name, ok, text=""):
    rows.append(f"{'PASS' if ok else 'FAIL'} · {name}" + (f" · {text}" if text or not ok else "")); print(rows[-1], flush=True)
    if not ok: bad.append(name)


STATE = """(() => {
  const fe = document.fullscreenElement, nx = document.getElementById("nexus"), ov = document.querySelector(".ss-ov"), e = document.elementFromPoint(innerWidth / 2, innerHeight * 0.25);
  return { full: fe ? (fe.id || fe.className.split(" ")[0]) : "", standin: [".gm-fs", ".im-fs", ".voice-fs", ".camfs-on"].filter(c => document.querySelector(c)).join(" "),
    nexus: !!nx && !nx.hidden, top: !!document.querySelector("dialog#nexus-over[open]"), view: ov && !ov.hidden ? ov.querySelector(".ss-ov-title").textContent.trim().slice(0, 40) : "",
    seen: !e ? "nothing" : e.closest("#nexus") ? "NEXUS" : e.closest("#sys-overlay") ? "message" : e.closest(".ss-ov") ? "view" : e.closest("#globalmap-mount") ? "map" : e.closest(".im-host") ? "region map" : "page",
    keyboard: document.activeElement.id || document.activeElement.tagName, win: [innerWidth, innerHeight] };
})()"""


async def main(base):
    port = 9333
    prof = tempfile.mkdtemp()
    p = subprocess.Popen([chrome, f"--remote-debugging-port={port}", f"--user-data-dir={prof}", "--window-size=1536,860", "--window-position=0,0", "--no-first-run", "--no-default-browser-check", "--mute-audio",
                          "--disable-search-engine-choice-screen", *([] if WIN else ["--no-sandbox", "--disable-dev-shm-usage", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"]), "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(150):
            try: tab = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json")) if t["type"] == "page"); break
            except Exception: await asyncio.sleep(.2)
        async with websockets.connect(tab["webSocketDebuggerUrl"], max_size=90_000_000) as ws:
            n, waiting, errs = 0, {}, []

            async def rd():
                async for raw in ws:
                    m = json.loads(raw)
                    if m.get("id") in waiting: waiting.pop(m["id"]).set_result(m)
                    elif m.get("method") == "Runtime.exceptionThrown": errs.append((m["params"]["exceptionDetails"].get("exception") or {}).get("description", "?")[:200])
            t = asyncio.ensure_future(rd())

            async def send(method, **kw):
                nonlocal n
                n += 1; f = asyncio.get_running_loop().create_future(); waiting[n] = f
                await ws.send(json.dumps({"id": n, "method": method, "params": kw})); return (await f).get("result", {})

            async def js(expr):
                r = await send("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
                if r.get("exceptionDetails"): print("THREW", str((r["exceptionDetails"].get("exception") or {}).get("description"))[:300], expr[:100])
                return r.get("result", {}).get("value")

            async def key(k, code, vk, mod=0, text=""):
                a = dict(key=k, code=code, windowsVirtualKeyCode=vk, modifiers=mod)
                await send("Input.dispatchKeyEvent", type="keyDown" if text else "rawKeyDown", **a, **({"text": text} if text else {})); await send("Input.dispatchKeyEvent", type="keyUp", **a)

            async def state(wait=.7):
                await asyncio.sleep(wait); return await js(STATE)

            async def full(sel):                             # some machines refuse the first time; the stand-in the page shows then is another test
                for _ in range(4):
                    s = await once(sel)
                    if s["full"]: break
                    if s["standin"]: await js(f"document.querySelector({json.dumps(sel)}).click()"); await asyncio.sleep(1)
                return s

            async def once(sel):                             # a real click first: only a person may start full screen
                for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
                    await send("Input.dispatchMouseEvent", type=kind, x=4, y=400, button="none" if kind == "mouseMoved" else "left", clickCount=0 if kind == "mouseMoved" else 1)
                await js(f"document.querySelector({json.dumps(sel)}).click()"); return await state(2)

            async def shot(): return Image.open(io.BytesIO(base64.b64decode((await send("Page.captureScreenshot", format="png"))["data"]))).convert("RGB")
            ctrl_k = lambda: key("k", "KeyK", 75, 2)
            esc = lambda: key("Escape", "Escape", 27)
            MAP, INDIA = '#globalmap-mount [data-sa="fs"]', '.india-panel [data-ic="fs"]'
            await send("Runtime.enable"); await send("Page.enable"); await send("Page.bringToFront"); await send("Page.navigate", url=base + "/"); await asyncio.sleep(12)
            if WIN:                                          # Chrome goes full screen only as the active window, as it is for whoever clicks in it
                import pyautogui
                pyautogui.click(14, 420); await asyncio.sleep(1)
            await js('goSee(document.getElementById("globalmap-mount"))'); await asyncio.sleep(2.5)
            s = await full(MAP); tell("the map is in the browser's own full screen", s["full"] == "globalmap-mount" and not s["standin"], json.dumps(s))
            before = await shot(); await ctrl_k(); s = await state(1.0); after = await shot()
            box = await js('(() => { const r = document.querySelector("#nexus .nx-box").getBoundingClientRect(); return [r.x, r.y, r.right, r.bottom].map(Math.round); })()')
            k = after.width / s["win"][0]; crop = tuple(int(v * k) for v in box)
            diff = sum(ImageStat.Stat(ImageChops.difference(before.crop(crop), after.crop(crop))).mean) / 3
            tell("Ctrl+K opens over it", s["full"] == "globalmap-mount" and s["nexus"] and s["top"] and s["seen"] == "NEXUS" and s["keyboard"] == "nx-in" and diff > 8, f"{json.dumps(s)}, box {box}, the picture changed there by {diff:.0f} of 255")
            await send("Input.insertText", text="open notepad"); s = await state(.5); first = await js('document.getElementById("nx-in").value'); tell("it can be written into", first == "open notepad", first)
            if WIN:                                          # a real key of the keyboard: the browser itself hears Esc first
                import pyautogui
                pyautogui.press("esc"); s = await state(1.2); tell("a real Esc: the browser leaves the full screen, the window stays", not s["full"] and s["nexus"] and s["seen"] == "NEXUS", json.dumps(s))
                pyautogui.press("esc"); s = await state(.8); tell("a second Esc closes it", not s["nexus"] and not s["full"], json.dumps(s))
            else:
                await esc(); s = await state(); tell("Esc closes only the window", s["full"] == "globalmap-mount" and not s["nexus"], json.dumps(s))
            if not (await js(STATE))["full"]: await js('goSee(document.getElementById("globalmap-mount"))'); await asyncio.sleep(1.5); await full(MAP)
            if WIN:                                          # everything with the real keyboard: Ctrl+K, the word, Enter
                pyautogui.hotkey("ctrl", "k"); await asyncio.sleep(.5); pyautogui.write("radar", interval=.02); await asyncio.sleep(.6); s = await js(STATE); word = await js('document.getElementById("nx-in").value')
                tell("written with a real keyboard, in full screen", bool(s["full"]) and s["top"] and word == "radar", f"{json.dumps(s)}, the field holds “{word}”"); pyautogui.press("enter")
            else:
                await ctrl_k(); await asyncio.sleep(.5); await js('document.getElementById("nx-in").select()'); await send("Input.insertText", text="radar"); await asyncio.sleep(.6); await key("Enter", "Enter", 13, 0, "\r")
            s = await state(2.2); tell("a section chosen there comes into the FOCUS view", not s["full"] and not s["standin"] and "RADAR" in s["view"] and s["seen"] == "view", json.dumps(s))
            await esc(); s = await state(); tell("Esc closes the view", not s["view"], json.dumps(s))
            await js('goSee(document.getElementById("globalmap-mount"))'); await asyncio.sleep(1.5); a = await full(MAP); await js('execDashCmd("news")'); s = await state(2.6)
            seen = await js('(() => { const r = document.querySelector("#news-list").getBoundingClientRect(); return r.top < innerHeight - 40 && r.bottom > 40; })()'); tell("“show me the news” leads out of it", bool(a["full"]) and not s["full"] and bool(seen), json.dumps([a["full"], s, seen]))
            await js('goSee(document.getElementById("globalmap-mount"))'); await asyncio.sleep(1.5); a = await full(MAP); await js('orderNote("TEST", "a note")'); await asyncio.sleep(.4)
            note = await js('(() => { const r = document.getElementById("order-note").getBoundingClientRect(), e = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return !!e && !!e.closest("#order-note"); })()'); tell("what an order could not do is said over it", bool(a["full"]) and note)
            await js('sysOverlay("X", "TEST", "BUCS is stopping")'); s = await state(1.4); m = await js('!!document.elementFromPoint(innerWidth / 2, innerHeight / 2).closest("#sys-overlay")'); tell("the message that BUCS stops is seen", not s["full"] and m, json.dumps(s))
            await js('document.getElementById("sys-overlay").hidden = true; window._bucsStopping = false')
            await js('goSee(document.querySelector(".india-panel"))'); await asyncio.sleep(4); a = await full(INDIA); await ctrl_k(); s = await state(1.0); tell("the same over a region map", bool(a["full"]) and s["full"] == a["full"] and s["top"] and s["seen"] == "NEXUS", json.dumps([a, s]))
            r = await js('(() => { const r = document.querySelector("#nexus .nx-back").getBoundingClientRect(); return [r.x + 30, r.bottom - 60]; })()')
            for kind in ("mousePressed", "mouseReleased"): await send("Input.dispatchMouseEvent", type=kind, x=r[0], y=r[1], button="left", clickCount=1)
            s = await state(.6); tell("a click beside it closes it, the map stays in full screen", s["full"] == a["full"] and not s["nexus"] and not s["top"], json.dumps(s))
            await js('AgentLink.run({ action: "fullscreen", on: false })'); s = await state(1.2); tell("“exit full screen” ends it", not s["full"] and not s["standin"] and not s["nexus"], json.dumps(s))
            tell("no error in the page", not errs, str(errs[:3]) if errs else "")
            t.cancel()
    finally:
        p.terminate()


srv = IsolatedServer(owner=True)
try:
    srv.start(); asyncio.run(asyncio.wait_for(main(srv.base), 200))
except Exception as e:
    tell("the check ran to its end", False, f"{type(e).__name__}: {e}")
finally:
    srv.stop()
esc_ = lambda s: s.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
print(f"::{'error' if bad else 'notice'} title=Full screen on {sys.platform}::{esc_(chr(10).join(rows))[:3900]}")
sys.exit(bool(bad))
