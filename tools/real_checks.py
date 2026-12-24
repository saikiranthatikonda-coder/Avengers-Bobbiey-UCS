"""Real checks of the open-source integrations (v10). Nothing is simulated: the programs, models and servers are the real ones, and BUCS is
a whole isolated copy that is asked through the same routes as the dashboard.

  python tools/real_checks.py voice                    Silero VAD, Whisper, Piper: a sentence is made, heard and written down again
  python tools/real_checks.py eyes PHOTO [OWN.onnx]    PaddleOCR on a picture and a PDF, YOLOX (and your own YOLO file) on a photo of cats
  python tools/real_checks.py browser                  Playwright MCP: fills in a form on a page of this script
  python tools/real_checks.py control                  Windows: BUCS's control helper on a window of this script, and Notepad
  python tools/real_checks.py home URL [CONTAINER]     a Home Assistant that was just started, with its demo integration
  python tools/real_checks.py cosyvoice URL SPEAKER    a running CosyVoice server

The isolated copy adds its parts into its own temporary folder, so the BUCS on this computer is not touched. `control` opens windows and
types with the real keyboard: it runs only in CI, or with --here. .github/workflows/integrations.yml runs all of them."""

from __future__ import annotations

import asyncio
import base64
import http.server
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from difflib import SequenceMatcher
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CI = os.environ.get("CI") == "true"
DONE: list[bool] = []
SAYS = ["Good evening. All systems are ready.", "Your next meeting starts soon, and it may rain on the way."]
TEXT = ["BUCS reads this line", "Order 48213 ships on Friday", "Press Save to keep it", "Total Rs 48,250.00 including tax", "Meeting with Priya at 3:30 PM"]


def note(name: str, ok: bool, detail: str) -> None:
    DONE.append(bool(ok))
    line = f"{'PASS' if ok else 'FAIL'} · {name} · {detail}"
    print(line, flush=True)
    if CI:                                                    # an annotation: readable on the run's page without opening the log
        esc = lambda s: s.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
        print(f"::{'notice' if ok else 'error'} title={esc(name).replace(':', '%3A').replace(',', '%2C')}::{esc(line)[:3500]}", flush=True)


def same(got: str, want: str) -> float:
    plain = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    return SequenceMatcher(None, plain(got), plain(want), autojunk=False).ratio()


class Bucs:
    """An isolated BUCS, asked like the dashboard asks it."""

    def __enter__(self):
        sys.path.insert(0, str(ROOT / "tests"))
        from harness import IsolatedServer
        self.s = IsolatedServer(owner=True)
        self.s.start()
        return self

    def __exit__(self, *exc):
        if exc[0]:
            print("── the end of BUCS's log ──\n" + self.s.log()[-2500:], flush=True)
        self.s.stop()

    def ask(self, path: str, body=None, raw: bytes | None = None, wait: float = 120) -> dict:
        data = raw if raw is not None else None if body is None else json.dumps(body).encode()
        r = urllib.request.Request(self.s.base + path, data=data, headers={"content-type": "application/octet-stream" if raw is not None else "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=wait) as f:
                return json.load(f)
        except urllib.error.HTTPError as e:
            return {"ok": False, "http": e.code, **json.loads(e.read() or b"{}")}

    def add(self, *ids: str) -> None:
        """Press ADD in the dashboard's list of parts and wait until the part is there."""
        for i in ids:
            t0, look = time.time(), lambda: next(a for a in self.ask("/api/addons")["items"] if a["id"] == i)
            a = look()
            if a["installed"]:
                continue
            r = self.ask("/api/addons/install", {"id": i})
            if not r.get("ok"):
                raise RuntimeError(f"{i}: {r}")
            while not (a := look())["installed"]:
                if not a["busy"] and time.time() - t0 > 5:
                    raise RuntimeError(f"{a['name']} was not installed. {self.s.log()[-900:]}")
                time.sleep(0.5)
            print(f"   added {a['name']} ({a['mb']} MB) in {time.time() - t0:.0f} s", flush=True)

    def inside(self, what: str, *args: str) -> None:
        """Run a part of this script inside the isolated copy, with the parts that were added there."""
        env = {**self.s.env(), "PYTHONUTF8": "1", "PYTHONPATH": str(self.s.dir)}
        p = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--inside", what, *args], cwd=self.s.dir, env=env, capture_output=True, text=True, encoding="utf-8", timeout=900)
        for line in p.stdout.splitlines():
            m = re.match(r"^@(PASS|FAIL)@(.+?)@(.*)$", line)
            note(m[2], m[1] == "PASS", m[3]) if m else print("   " + line, flush=True)
        if p.returncode:
            note(what, False, p.stderr[-1500:])

    def say(self, text: str) -> str:
        """A typed command and BUCS's answer to it."""
        i = self.ask("/api/command", {"text": text, "source": "ui", "speak": False})
        for _ in range(300):
            t = [t for t in self.ask("/api/connection")["turns"] if t["id"] == i.get("id")]
            if t and t[0]["stage"] in ("done", "failed", "cancelled"):
                return t[0]["reply"] or t[0]["error"]
            time.sleep(0.05)
        return "no answer within 15 seconds"


def tell(name: str, ok: bool, detail: str) -> None:
    """note(), from inside the isolated copy."""
    print(f"@{'PASS' if ok else 'FAIL'}@{name}@" + detail.replace("\n", " "), flush=True)


# ═══ VOICE: Silero VAD · Whisper · Piper ═════════════════════════════════════

def voice() -> None:
    with Bucs() as b:
        b.add("voice", "piper", "piper-northern")
        r = b.ask("/api/connection/test", {"sense": "listen"})
        note("Silero VAD, in BUCS", r.get("passed"), r.get("detail") or str(r))
        r = b.ask("/api/mouth", {"engine": "piper"})
        note("Piper chosen in BUCS", r.get("ok") and r.get("engine") == "piper", f"engine {r.get('engine')}, voice {r.get('voice')} {r.get('error') or ''}")
        r = b.ask("/api/connection/test", {"sense": "speak"})
        note("Piper speaks, in BUCS", r.get("passed"), r.get("detail") or str(r))
        b.inside("voice")


def inside_voice() -> None:
    import addons
    addons.link()
    import ears
    import mouth
    import numpy as np
    from faster_whisper import WhisperModel
    m = mouth.Mouth({}, Path("check-mouth.json"))
    m.engine = "piper"
    try:
        w = WhisperModel("small", device="cpu", compute_type="int8")
        for i, want in enumerate(SAYS):
            t0 = time.perf_counter()
            data, rate = m.make(want)
            made, x = (time.perf_counter() - t0) * 1000, mouth.at_16k(data, rate)
            ear, _ = ears.load()
            pcm = (x * 32767).astype(np.int16)
            loud = [ear.feed(pcm[k:k + 800]) for k in range(0, len(pcm) - 799, 800)]
            t0 = time.perf_counter()
            got = " ".join(s.text for s in w.transcribe(x, language="en", beam_size=1)[0]).strip()
            tell(f"Piper → Silero → Whisper, sentence {i + 1}", same(got, want) > 0.9 and max(loud) > 0.9,
                 f"{len(x) / 16000:.1f} s of speech made in {made:.0f} ms, speech probability {max(loud):.2f}, Whisper small wrote “{got}” in {(time.perf_counter() - t0) * 1000:.0f} ms")
        rng = np.random.default_rng(5)
        t = np.arange(4 * 16000) / 16000
        hum, fan = 2500 * np.sin(2 * np.pi * 120 * t), np.convolve(rng.normal(0, 9000, len(t)), np.ones(24) / 24, "same")
        claps = np.zeros(len(t))
        for at in (0.5, 0.9, 2.0, 2.4):
            claps[int(at * 16000):int(at * 16000) + 900] = rng.normal(0, 14000, 900) * np.exp(-np.arange(900) / 180)
        fired = {}
        for name, s in (("hum", hum), ("fan", fan), ("claps", claps)):
            ear, _ = ears.load()
            pcm = np.clip(s + rng.normal(0, 40, len(s)), -32768, 32767).astype(np.int16)
            fired[name] = sum(ear.feed(pcm[k:k + 800]) >= ears.ON for k in range(0, len(pcm) - 799, 800))
        tell("Noise is not taken for a voice", not any(fired.values()), "voice packets in 4 s of each: " + ", ".join(f"{k} {v}" for k, v in fired.items()))
    finally:
        m.piper.stop()


# ═══ EYES: PaddleOCR · PDF · YOLOX · your own YOLO file ══════════════════════

def draw(lines: list[str], size: int = 26):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (1000, 60 + 74 * len(lines)), "white")
    for i, t in enumerate(lines):
        ImageDraw.Draw(im).text((40, 36 + i * 74), t, font=ImageFont.load_default(size=size), fill="#101820")
    return im


def eyes(photo: str, own: str = "") -> None:
    from PIL import Image
    with Bucs() as b:
        def png(im) -> bytes:
            f = BytesIO()
            im.save(f, "PNG")
            return f.getvalue()

        def read(name: str, title: str, data: bytes, want: list[str], pages: int = 1) -> None:
            r = b.ask("/api/eyes/document?name=" + name, raw=data)
            s = same(r.get("text") or "", " ".join(want))
            note(title, r.get("ok") and s > 0.95 and r.get("pages") == pages, f"{s * 100:.1f}% of the text correct, {r.get('read')} of {r.get('pages')} pages in {r.get('ms')} ms {r.get('error') or ''}")
        b.add("voice", "ocr-fast")
        read("page.png", "PaddleOCR fast, a picture", png(draw(TEXT)), TEXT)
        b.add("ocr", "pdf")
        read("page.png", "PaddleOCR accurate, a picture", png(draw(TEXT)), TEXT)
        f = BytesIO()
        draw(TEXT).save(f, "PDF", save_all=True, append_images=[draw(TEXT[::-1])], resolution=110)
        read("two-pages.pdf", "A PDF with two pages", f.getvalue(), TEXT + TEXT[::-1], 2)
        r = b.ask("/api/connection/test", {"sense": "see"})
        note("Reading, checked by BUCS itself", r.get("passed"), r.get("detail") or str(r))

        im = Image.open(photo).convert("RGB")
        f = BytesIO()
        im.save(f, "JPEG", quality=90)
        frame = "data:image/jpeg;base64," + base64.b64encode(f.getvalue()).decode()
        closed = b.ask("/api/eyes/camera", {"frame": frame})
        note("The camera stays closed without permission", not closed.get("ok"), closed.get("error") or str(closed)[:200])

        def look(title: str) -> None:
            for _ in range(3):                                # the first look also loads the model
                r = b.ask("/api/eyes/camera", {"frame": frame})
            names = [f"{o['name']} {o['score']:.2f}" for o in r.get("objects") or []]
            note(title, sum(n.startswith("cat") for n in names) >= 2, f"{', '.join(names) or 'nothing'} in {r.get('ms')} ms, model {r.get('model')} {r.get('error') or ''}")
        b.add("objects")
        b.ask("/api/eyes/allow", {"what": "camera", "on": True})
        look("YOLOX on a photo of two cats")
        if own:
            r = b.ask("/api/eyes/model", {"path": str(Path(own).resolve())})
            note("Your own YOLO file is accepted", r.get("ok"), Path(own).name + " " + str(r.get("error") or ""))
            look("Your own YOLO file on the same photo")


# ═══ BROWSER: Playwright MCP ═════════════════════════════════════════════════

FORM = """<!doctype html><meta charset="utf-8"><title>Order form</title><h1>Order</h1>
<label>Name <input id="n"></label><label>Email <input id="e" type="email"></label><label>Password <input id="p" type="password" value="hunter2-secret"></label>
<label>Office <select id="o"><option>Pune<option>Chennai<option>Bengaluru</select></label><label><input type="checkbox" id="k"> Newsletter</label>
<button onclick="document.getElementById('r').textContent='Saved for '+n.value+', '+e.value+', '+o.value+', '+(k.checked?'with':'without')+' newsletter'">Save</button><p id="r">Not saved</p>"""


def browser() -> None:
    with Bucs() as b:
        b.add("browser")
        r = b.ask("/api/connection/test", {"sense": "browser"})
        note("BUCS's own browser opens", r.get("passed"), r.get("detail") or str(r))
        b.inside("browser")


def inside_browser() -> None:
    import webhands

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("content-type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(FORM.encode())

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}/"

    async def go() -> None:
        h = webhands.WebHands(0, "--headless", "--isolated")
        r = await h.ask("url", url=url)
        tell("A local address the task does not name is refused", not r.get("ok"), r.get("error") or "it was opened")
        h.task = f"fill in the form at {url}"
        t0 = time.perf_counter()
        r = await h.ask("url", url=url)
        opened = (time.perf_counter() - t0) * 1000
        v = await h.ask("read")
        items = {i["name"]: i["id"] for i in v.get("items") or []}
        t0, steps = time.perf_counter(), [("Name", "set", "Asha Rao"), ("Email", "set", "asha@example.com"), ("Office", "choose", "Chennai"), ("Newsletter", "on", ""), ("Save", "press", "")]
        bad = [x for name, do, text in steps if not (x := await h.ask("act", n=items.get(name, -1), do=do, text=text)).get("ok")]
        ms = (time.perf_counter() - t0) * 1000
        v = await h.ask("read")
        got = next((w for w in v.get("words") or [] if "Saved" in w), "")
        tell("Playwright MCP fills in a form", got == "Saved for Asha Rao, asha@example.com, Chennai, with newsletter",
             f"opened in {opened:.0f} ms, five fields and buttons in {ms:.0f} ms; the page says “{got}” {bad or ''}{r.get('error') or ''}")
        tell("A password on the page never reaches the AI", "hunter2" not in json.dumps(v), "the page's text was read, the secret field was blanked out")
        r = await h.ask("act", n=items.get("Password", -1), do="set", text="x")
        tell("The agent does not fill in passwords", not r.get("ok"), r.get("error") or "it was filled in")
        h.close()
    asyncio.run(go())
    srv.shutdown()


# ═══ CONTROL: the real buttons and fields of a Windows program ═══════════════

def control() -> None:
    if os.name != "nt" or not (CI or "--here" in sys.argv):
        sys.exit("this check opens windows and types with the real keyboard: Windows only, in CI or with --here")
    p = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "tools" / "real_window.ps1")], creationflags=0x08000000)
    try:
        with Bucs() as b:
            r = b.ask("/api/connection/test", {"sense": "act"})
            note("The control helper runs in BUCS", r.get("passed"), r.get("detail") or str(r))
            b.inside("control")
    finally:
        p.kill()


def inside_control() -> None:
    import reflex

    async def go() -> None:
        h = reflex.Hands()
        w = None
        for _ in range(60):
            w = next((w for w in (await h.ask("windows")).get("windows") or [] if w["title"] == "BUCS test window"), None)
            if w:
                break
            await asyncio.sleep(0.5)
        if w is None:
            return tell("The test window opens", False, "it did not appear")
        hwnd = w["hwnd"]

        async def read():
            v = await h.ask("read", hwnd=hwnd)
            return v, {i["name"]: i for i in v.get("items") or []}, " | ".join(v.get("words") or [])
        await read()
        t0 = time.perf_counter()
        v, items, _ = await read()
        ms = (time.perf_counter() - t0) * 1000
        num = lambda name: items.get(name, {}).get("id", -1)
        t0, steps = time.perf_counter(), [("First name", "set", "Asha"), ("Last name", "set", "Rao"), ("Office", "choose", "Chennai"), ("Newsletter", "on", ""), ("Save", "press", "")]
        bad = [(name, r) for name, do, text in steps if not (r := await h.ask("act", n=num(name), do=do, text=text)).get("ok")]
        act = (time.perf_counter() - t0) * 1000
        v, items, words = await read()
        tell("Real buttons and fields of a Windows program", "saved Asha Rao, Chennai, newsletter yes" in words, f"read in {ms:.0f} ms, five steps in {act:.0f} ms; the window says “{words[-90:]}” {bad or ''}")
        r = await h.ask("act", n=num("Password"), do="set", text="x")
        tell("The agent does not fill in passwords", not r.get("ok"), r.get("error") or "it was filled in")
        await h.ask("act", n=num("Notes"), do="focus")
        t0 = time.perf_counter()
        r = await h.ask("type", 30, text="Typed with the real keyboard: ₹ 1,240 é 你好", hwnd=hwnd)
        ms = (time.perf_counter() - t0) * 1000
        v, items, _ = await read()
        got = str(items.get("Notes", {}).get("value", ""))
        tell("Typing with the real keyboard", "Typed with the real keyboard: ₹ 1,240 é 你好" in got, f"in {ms:.0f} ms; the field holds “{got}” {r.get('error') or ''}")
        apps = (await h.ask("apps", 60)).get("apps") or []
        pad = next((a for a in apps if a["name"].lower() == "notepad"), None)
        if pad is None:
            tell("Opening a program", bool(apps), f"{len(apps)} programs are known here, Notepad is not one of them")
        else:
            before = {w["hwnd"] for w in (await h.ask("windows"))["windows"]}
            t0, r, new = time.perf_counter(), await h.ask("launch", id=pad["id"]), None
            while time.perf_counter() - t0 < 20 and not new:
                new = next((w for w in (await h.ask("windows"))["windows"] if w["hwnd"] not in before and "notepad" in (w["title"] + w["app"]).lower()), None)
                await asyncio.sleep(0.05)
            tell("Opening a program", new is not None, f"Notepad was open after {(time.perf_counter() - t0) * 1000:.0f} ms, out of {len(apps)} known programs {r.get('error') or ''}")
        h.close()
    asyncio.run(go())


# ═══ HOME: Home Assistant ════════════════════════════════════════════════════

def home(url: str, container: str = "") -> None:
    url = url.rstrip("/")

    def ha(path: str, body=None, token: str = "", form: bool = False):
        data = None if body is None else urllib.parse.urlencode(body).encode() if form else json.dumps(body).encode()
        h = {"content-type": "application/x-www-form-urlencoded" if form else "application/json", **({"authorization": "Bearer " + token} if token else {})}
        with urllib.request.urlopen(urllib.request.Request(url + path, data=data, headers=h), timeout=20) as f:
            return json.load(f)
    for _ in range(240):
        try:
            ha("/api/onboarding")
            break
        except Exception:
            time.sleep(1)
    code = ha("/api/onboarding/users", {"client_id": url + "/", "name": "Test", "username": "test", "password": "only-for-this-container", "language": "en"})["auth_code"]
    short = ha("/auth/token", {"client_id": url + "/", "grant_type": "authorization_code", "code": code}, form=True)["access_token"]

    async def lasting() -> str:                               # what the owner does on the profile page: a long-lived access token
        import websockets
        async with websockets.connect(url.replace("http", "ws", 1) + "/api/websocket") as ws:
            await ws.recv()
            await ws.send(json.dumps({"type": "auth", "access_token": short}))
            await ws.recv()
            n = 0

            async def ask(kind, **kw):
                nonlocal n
                n += 1
                await ws.send(json.dumps({"id": n, "type": kind, **kw}))
                while (m := json.loads(await ws.recv())).get("id") != n or m.get("type") != "result":
                    pass
                if not m.get("success"):
                    raise RuntimeError(f"Home Assistant refused {kind}: {m.get('error')}")
                return m["result"]
            rooms = {a["name"]: a["area_id"] for a in await ask("config/area_registry/list")}  # its first set-up makes a few, all empty
            room = rooms.get("Kitchen") or (await ask("config/area_registry/create", name="Kitchen"))["area_id"]
            want, have = ["light.kitchen_lights", "light.ceiling_lights", "cover.kitchen_window"], {}
            for _ in range(60):                               # the web page answers before the demo home is complete
                have = {e["entity_id"]: e.get("device_id") for e in await ask("config/entity_registry/list")}
                if set(want) <= set(have):
                    break
                await asyncio.sleep(1)
            else:
                raise RuntimeError(f"not in the demo home: {sorted(set(want) - set(have))}; there are {len(have)}: {', '.join(sorted(have)[:40])}")
            for e in want:                                    # the room belongs to the device; only a thing without one has its own
                if have[e]:
                    await ask("config/device_registry/update", device_id=have[e], area_id=room)
                else:
                    await ask("config/entity_registry/update", entity_id=e, area_id=room)
            return await ask("auth/long_lived_access_token", client_name="BUCS", lifespan=3650)
    token = asyncio.run(lasting())
    state = lambda e: ha("/api/states/" + e, token=token)["state"]
    with Bucs() as b:
        r = b.ask("/api/devices", {"kind": "homeassistant", "name": "Test home", "url": url, "token": token})
        h = {}
        for _ in range(100):
            h = (b.ask("/api/home").get("homes") or [{}])[0]
            if h.get("connected") and h.get("things"):
                break
            time.sleep(0.2)
        rooms = {x["name"]: len(x["items"]) for x in h.get("rooms") or []}
        note("BUCS connects to Home Assistant", h.get("connected") and h.get("things", 0) > 10 and rooms.get("Kitchen", 0) >= 3, f"version {h.get('version')}, {h.get('things')} things, {h.get('sensors')} sensors, rooms {rooms} {r.get('error') or h.get('error') or ''}")
        a = b.say("turn on the kitchen lights")
        on = state("light.kitchen_lights")
        c = b.say("turn off the kitchen lights")
        note("A spoken sentence switches a light", (on, state("light.kitchen_lights")) == ("on", "off"), f"“{a}” then “{c}”; Home Assistant itself says {on}, then {state('light.kitchen_lights')}")
        a = b.say("set the ceiling lights to 40 percent")
        lvl = ha("/api/states/light.ceiling_lights", token=token)["attributes"].get("brightness")
        note("Dimming", lvl and abs(lvl / 2.55 - 40) < 2, f"“{a}” brightness is now {lvl} of 255")
        was = state("lock.front_door")
        ha("/api/services/lock/lock", {"entity_id": "lock.front_door"}, token)
        time.sleep(3)
        a, held = b.say("unlock the front door"), state("lock.front_door")
        c = b.say("yes")
        time.sleep(3)
        note("A lock waits for a yes", held == "locked" and state("lock.front_door") == "unlocked" and c == "Front Door is unlocked.", f"was {was}; “{a}”, still {held}; after yes: “{c}”, {state('lock.front_door')}")
        for e in ("light.kitchen_lights", "light.ceiling_lights"):
            ha("/api/services/light/turn_on", {"entity_id": e}, token)
        time.sleep(0.5)
        a = b.say("turn off all lights in the kitchen")
        now = [state(e) for e in ("light.kitchen_lights", "light.ceiling_lights")]
        note("A whole room", now == ["off", "off"], f"“{a}” Home Assistant itself says {now}")
        a, c = b.say("what is the outside temperature"), b.say("which lights are on")
        note("Questions about the home", "°C" in a and "of them" in c, f"“{a}” · “{c}”")
        light = lambda: next((i["on"] for x in b.ask("/api/home")["homes"][0]["rooms"] for i in x["items"] if i["id"] == "light.bed_light"), None)
        old, t0 = light(), time.perf_counter()
        ha("/api/services/light/toggle", {"entity_id": "light.bed_light"}, token)
        while light() == old and time.perf_counter() - t0 < 5:
            time.sleep(0.01)
        note("A change made elsewhere shows at once", light() != old, f"seen in BUCS {(time.perf_counter() - t0) * 1000:.0f} ms after it was made in Home Assistant")
        r = b.ask("/api/connection/test", {"sense": "home"})
        note("The home, checked by BUCS itself", r.get("passed"), r.get("detail") or str(r))
        if container:
            subprocess.run(["docker", "restart", container], check=True, capture_output=True, timeout=120)
            t0, up = time.time(), False
            while time.time() - t0 < 150 and not up:
                time.sleep(1)
                h = b.ask("/api/home")["homes"][0]
                up = h.get("connected") and h.get("things", 0) > 10
            note("BUCS finds the home again after a restart", up, f"connected again {time.time() - t0:.0f} s after the restart")


# ═══ COSYVOICE ═══════════════════════════════════════════════════════════════

def cosyvoice(url: str, speaker: str) -> None:
    with Bucs() as b:
        b.add("voice")
        r = b.ask("/api/mouth", {"url": url, "speaker": speaker, "rate": 22050, "engine": "cosyvoice"})
        note("CosyVoice chosen in BUCS", r.get("ok") and r.get("engine") == "cosyvoice", r.get("error") or f"server {url}, speaker {speaker}")
        r = b.ask("/api/connection/test", {"sense": "speak"}, wait=300)
        print("   checked by BUCS itself:", r, flush=True)
        b.inside("cosyvoice", url, speaker)


def inside_cosyvoice(url: str, speaker: str) -> None:
    import addons
    addons.link()
    import mouth
    from faster_whisper import WhisperModel
    m = mouth.Mouth({}, Path("check-mouth.json"))
    m.cosy.update(url=url, speaker=speaker, rate=22050)
    m.engine = "cosyvoice"
    w = WhisperModel("small", device="cpu", compute_type="int8")
    for i, want in enumerate(SAYS):
        t0 = time.perf_counter()
        data, rate = m.make(want)
        made, x = time.perf_counter() - t0, mouth.at_16k(data, rate)
        got = " ".join(s.text for s in w.transcribe(x, language="en", beam_size=1)[0]).strip()
        tell(f"CosyVoice speaks, sentence {i + 1}", same(got, want) > 0.85, f"{len(x) / 16000:.1f} s of speech made in {made:.1f} s on this processor; Whisper wrote “{got}”")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--here"]
    if args[:1] == ["--inside"]:
        sys.path.insert(0, os.getcwd())
        globals()["inside_" + args[1]](*args[2:])
        sys.exit()
    if not args or args[0] not in ("voice", "eyes", "browser", "control", "home", "cosyvoice"):
        sys.exit(__doc__)
    try:
        globals()[args[0]](*args[1:])
    except Exception:
        tb = traceback.format_exc().strip().splitlines()       # what happened first, then where: the page cuts long notes
        note(args[0], False, "\n".join([tb[-1], *tb[-9:-1]])[:1500])
    print(f"{sum(DONE)} of {len(DONE)} real checks passed")
    sys.exit(0 if DONE and all(DONE) else 1)
