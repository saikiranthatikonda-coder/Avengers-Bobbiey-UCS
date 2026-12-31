"""Real checks of the open-source integrations (v10). Nothing is simulated: the programs, models and servers are the real ones, and BUCS is
a whole isolated copy that is asked through the same routes as the dashboard.

  python tools/real_checks.py voice                    Silero VAD, Whisper, Piper: a sentence is made, heard and written down again
  python tools/real_checks.py eyes PHOTO [OWN.onnx]    PaddleOCR on a picture and a PDF, YOLOX (and your own YOLO file) on a photo of cats
  python tools/real_checks.py browser                  Playwright MCP: fills in a form on a page of this script
  python tools/real_checks.py control                  Windows: BUCS's control helper on a window of this script
  python tools/real_checks.py programs                 Windows: "open …", "switch to …" and chains while a simulated person works in another window;
                                                       macOS: "open …"
  python tools/real_checks.py home URL [CONTAINER]     a Home Assistant that was just started, with its demo integration
  python tools/real_checks.py cosyvoice URL SPEAKER    a running CosyVoice server

The isolated copy adds its parts into its own temporary folder, so the BUCS on this computer is not touched. `control` and `programs`
open windows and type with the real keyboard: they run only in CI, or with --here. .github/workflows/integrations.yml runs all of them."""

from __future__ import annotations

import asyncio
import base64
import http.server
import json
import os
import re
import subprocess
import sys
import tempfile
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

    def __init__(self, **env):
        self.extra = env

    def __enter__(self):
        sys.path.insert(0, str(ROOT / "tests"))
        from harness import IsolatedServer
        self.s = IsolatedServer(owner=True)
        plain = self.s.env
        self.s.env = lambda: {**plain(), **self.extra}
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
        def take(want):
            t0 = time.perf_counter()
            data, rate = m.make(want)
            made, x = (time.perf_counter() - t0) * 1000, mouth.at_16k(data, rate)
            ear, _ = ears.load()
            pcm = (x * 32767).astype(np.int16)
            loud = [ear.feed(pcm[k:k + 800]) for k in range(0, len(pcm) - 799, 800)]
            t0 = time.perf_counter()
            got = " ".join(s.text for s in w.transcribe(x, language="en", beam_size=1)[0]).strip()
            return same(got, want) > 0.9 and max(loud) > 0.9, f"{len(x) / 16000:.1f} s of speech made in {made:.0f} ms, speech probability {max(loud):.2f}, Whisper small wrote “{got}” in {(time.perf_counter() - t0) * 1000:.0f} ms"
        for i, want in enumerate(SAYS):
            takes = [take(want)]
            if not takes[0][0]:                                        # Piper speaks a little differently each time (seen once: "Could he think?" for "Good evening"): then the next two must both be right
                takes += [take(want), take(want)]
            tell(f"Piper → Silero → Whisper, sentence {i + 1}", sum(ok for ok, _ in takes) >= (2 if len(takes) > 1 else 1), " · again: ".join(d for _, d in takes))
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

def _may() -> None:
    if not (CI or "--here" in sys.argv):
        sys.exit("this check opens windows and types with the real keyboard: only in CI or with --here")
    sys.path.insert(0, str(ROOT))


def control() -> None:
    _may()
    if os.name != "nt":
        sys.exit("Windows only")
    ps = [own_window(), own_window("-Title", "BUCS other window", "-X", "480", "-Y", "160", "-Letter")]
    try:
        with Bucs() as b:
            r = b.ask("/api/connection/test", {"sense": "act"})
            note("The control helper runs in BUCS", r.get("passed"), r.get("detail") or str(r))
            b.inside("control")
    finally:
        for p in ps:
            p.kill()


def programs() -> None:
    _may()
    with Bucs(BUCS_PROGRAMS="on") as b:
        if sys.platform == "darwin":
            programs_mac(b)
        elif os.name == "nt":
            with_a_person(b)
        else:
            sys.exit("Windows and macOS only")


def own_window(*args: str) -> subprocess.Popen:
    return subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "tools" / "real_window.ps1"), *args], creationflags=0x08000000)


def until(fn, s: float = 10, step: float = 0.02):
    end = time.time() + s
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(step)
    return None


class Person:
    """Somebody who works at this computer: a window of their own, real clicks and real letters (SendInput). Windows then keeps every other
    program out of the front, exactly as it does on a desk."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes as wt

        import frontwin

        class Mouse(ctypes.Structure):
            _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("data", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD), ("extra", ctypes.c_size_t)]

        class Key(ctypes.Structure):
            _fields_ = [("vk", wt.WORD), ("scan", wt.WORD), ("flags", wt.DWORD), ("time", wt.DWORD), ("extra", ctypes.c_size_t)]

        class Any(ctypes.Union):
            _fields_ = [("mi", Mouse), ("ki", Key)]

        class Input(ctypes.Structure):
            _fields_ = [("type", wt.DWORD), ("u", Any)]
        self.fw, self.u, self.Input, self.c, self.wt = frontwin, ctypes.WinDLL("user32"), Input, ctypes, wt
        self.u.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
        self.u.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        self.p = own_window("-Title", "Letter to a friend", "-X", "560", "-Y", "40", "-Letter", "-Seconds", "900")
        self.hwnd = until(lambda: next((w["hwnd"] for w in frontwin.windows() if w["title"] == "Letter to a friend"), None), 40)

    def _send(self, *ev) -> None:
        self.u.SendInput(len(ev), (self.Input * len(ev))(*ev), self.c.sizeof(self.Input))

    def write(self, text: str) -> None:
        for ch in text:
            a, b = self.Input(type=1), self.Input(type=1)
            a.u.ki.scan = b.u.ki.scan = ord(ch)
            a.u.ki.flags, b.u.ki.flags = 4, 6
            self._send(a, b)

    def press(self, vk: int) -> None:
        a, b = self.Input(type=1), self.Input(type=1)
        a.u.ki.vk = b.u.ki.vk = vk
        a.u.ki.flags, b.u.ki.flags = 1, 3
        self._send(a, b)

    def works(self) -> bool:
        """Clicks into the own window and writes: it is in front and had the last input."""
        for top in (-1, -2):                                  # whatever lies on it goes behind it
            self.u.SetWindowPos(self.hwnd, top, 0, 0, 0, 0, 0x13)
        r = self.wt.RECT()
        self.u.GetWindowRect(self.wt.HWND(self.hwnd), self.c.byref(r))
        self.u.SetCursorPos(r.left + 120, r.top + 120)
        a, b = self.Input(type=0), self.Input(type=0)
        a.u.mi.flags, b.u.mi.flags = 2, 4
        self._send(a, b)
        ok = until(lambda: self.fw.front() == self.hwnd, 1.5)
        self.write("abc")
        time.sleep(0.05)
        return bool(ok)

    def goes_on(self, seconds: float = 1.0) -> threading.Thread:
        """Writes on while BUCS works."""
        def run():
            for _ in range(int(seconds / 0.08)):
                self.write("x")
                time.sleep(0.08)
        t = threading.Thread(target=run, daemon=True)
        t.start()
        return t

    def closes(self, hwnd: int) -> None:
        pid = self.fw.program(hwnd)[1]
        self.u.PostMessageW(hwnd, 0x10, 0, 0)
        if not until(lambda: not self.u.IsWindow(self.wt.HWND(hwnd)), 3):
            subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)


def with_a_person(b: Bucs) -> None:
    me = Person()
    fw = me.fw

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("content-type", "text/html")
            self.end_headers()
            self.wfile.write(b"<title>Page " + self.path.strip("/").encode() + b"</title><h1>hello</h1>")

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def trial(text: str, busy: bool) -> tuple[bool, str]:
        """One sentence while the person works. (in front at the end, what happened)"""
        ready, before, came, stop = me.works(), fw.known(), [], threading.Event()
        new = lambda: [w["hwnd"] for w in fw.windows() if w["hwnd"] != me.hwnd and (w["hwnd"] not in before or w["app"].lower() in fw.BROWSERS and before[w["hwnd"]] != w["title"])]
        t0 = time.perf_counter()

        def watch():
            while not stop.is_set():
                f = fw.front()
                if f != me.hwnd and f in new():
                    came.append((time.perf_counter() - t0) * 1000)
                    return
                time.sleep(0.01)
        threading.Thread(target=watch, daemon=True).start()
        if busy:
            me.goes_on()
        said = b.say(text)
        true = not said.endswith(" is open.") or fw.front() in new()
        until(lambda: came, 45)                               # the first start of a browser on a new machine takes more than ten seconds
        time.sleep(1.5)
        stop.set()
        hs, at = new(), fw.front()
        ok = bool(ready and hs and at in hs and true)
        for h in hs:
            if h not in before:
                me.closes(h)
        time.sleep(0.3)
        return ok, f"{'busy' if busy else 'calm'} {f'{came[0]:.0f} ms' if came else 'never in front'}" + ("" if at in hs else f", at the end in front: {fw.program(at)[0]}") + \
            ("" if true else f", but it said “{said}”") + ("" if ready else ", the person was not ready") + ("" if hs else f", no window; it said “{said}”")

    groups = {"Programs by name": ["open notepad", "open the calculator", "open paint", "open file explorer", "open task manager", "open settings", "open control panel", "open terminal",
                                   "open character map", "open the system information app", "launch firefox", "open 7 zip"],
              "Folders and web pages": ["open my downloads", "open the documents folder", *[f"open http://127.0.0.1:{srv.server_port}/{n}" for n in ("one", "two")]]}
    for name, texts in groups.items():
        rows, good = [], 0
        for text in texts:
            got = [trial(text, busy) for busy in (False, True)]
            good += sum(ok for ok, _ in got)
            rows.append(f"{text}: " + " · ".join(("" if ok else "✗ ") + how for ok, how in got))
        note(f"{name}, in front while a person works in another window", good == 2 * len(texts), f"{good} of {2 * len(texts)}; from the sentence to the window in front\n" + "\n".join(rows))

    # a window that is open already
    me.works()
    before = set(fw.known())
    b.say("open notepad")
    pad = until(lambda: next((w["hwnd"] for w in fw.windows() if w["hwnd"] not in before and "notepad" in w["app"].lower()), None), 10) or 0
    rows, good = [], 0
    for i in range(6):
        me.works()
        if i % 2:
            me.goes_on()
        t0 = time.perf_counter()
        said = b.say("switch to notepad")
        there = until(lambda: fw.front() == pad, 2)
        good += bool(there and said == "Notepad is in front.")
        rows.append(f"{(time.perf_counter() - t0) * 1000:.0f} ms “{said}”")
    note("Switching to an open window", good == 6, f"{good} of 6: " + ", ".join(rows))
    me.closes(pad)

    # a chain: the text goes into the program that was opened, not into the window in which the person works
    import reflex

    async def text_in(hwnd: int) -> str:
        h = reflex.Hands()                                    # a second helper, not the one of BUCS
        v = await h.ask("read", hwnd=hwnd)
        h.close()
        await asyncio.sleep(0.1)
        return " ".join(str(i.get("value") or "") for i in v.get("items") or [])
    me.works()
    before = set(fw.known())
    r = b.ask("/api/hyperdrive/go", {"text": "open notepad then type written by hyperdrive"})
    pad = until(lambda: next((w["hwnd"] for w in fw.windows() if w["hwnd"] not in before and "notepad" in w["app"].lower()), None), 10) or 0
    time.sleep(1)
    there, mine = asyncio.run(text_in(pad)), asyncio.run(text_in(me.hwnd))
    note("HYPERDRIVE types into the program it opened", "written by hyperdrive" in there and "hyperdrive" not in mine, f"Notepad holds “{there[:60]}”; the person's letter {'was left alone' if 'hyperdrive' not in mine else 'got the text'}; "
         f"{(r.get('run') or {}).get('ms')} ms in all")
    me.works()
    r = b.ask("/api/hyperdrive/go", {"text": "switch to notepad then type and once more"})
    time.sleep(0.8)
    there, mine = asyncio.run(text_in(pad)), asyncio.run(text_in(me.hwnd))
    note("HYPERDRIVE goes back to it and writes on", "written by hyperdrive" in there and "and once more" in there and "once more" not in mine,
         f"Notepad holds “{there[:80].strip()}”; the person's letter {'was left alone' if 'once more' not in mine else 'got the text'}; {(r.get('run') or {}).get('ms')} ms in all {r.get('error') or ''}")
    me.closes(pad)
    r = b.ask("/api/hyperdrive/go", {"text": "open zxqv then type this must not appear"})
    time.sleep(0.5)
    mine = asyncio.run(text_in(me.hwnd))
    steps = (r.get("run") or {}).get("steps") or []
    note("An unknown program stops the chain", "must not appear" not in mine and not r.get("ok") and len(steps) == 1, "; ".join(f"{s['action']}: {s['result']}" for s in steps) or str(r)[:160])

    # A program that takes its time. Its window appears while the person is writing: it waits for their first rest, then it comes to the front
    import win_actions
    me.works()
    t0 = time.perf_counter()
    pen = me.goes_on(18)
    said = win_actions._shown("Slow Program", lambda: own_window("-Title", "Slow Program", "-Letter", "-Wait", "12", "-Seconds", "90"), 0.9)
    answered = time.perf_counter() - t0
    win = until(lambda: next((w["hwnd"] for w in fw.windows() if w["title"] == "Slow Program"), None), 40, 0.05) or 0
    shown = time.perf_counter() - t0
    pen.join()
    wrote, left_alone = time.perf_counter() - t0, bool(win) and fw.front() == me.hwnd
    came = until(lambda: fw.front() == win, 30, 0.02)
    front = time.perf_counter() - t0
    note("A slow program still comes to the front, at the first rest", bool(win and 10 < shown < wrote and left_alone and came and answered < 1.5 and said["say"] == "Opening Slow Program."),
         f"answered after {answered:.1f} s (“{said['say']}”); its window was there after {shown:.1f} s, {'behind the person who was writing' if left_alone else 'NOT behind the person who was writing'}; "
         f"the person wrote for {wrote:.1f} s; {f'{front - wrote:.1f} s later it was in front' if came else 'it never came to the front'}")
    me.closes(win)

    # Delete on a selected file asks first. The person's own Delete key then removes it: so the file really was in reach
    folder = Path(tempfile.mkdtemp(prefix="bucs-check-"))
    keep = folder / "keep me.txt"
    keep.write_text("a file", encoding="utf-8")
    subprocess.Popen(f'explorer.exe /select,"{keep}"')
    win = until(lambda: next((w["hwnd"] for w in fw.windows() if folder.name in w["title"]), None), 20, 0.1) or 0
    time.sleep(1.5)
    fw.bring(win)
    time.sleep(0.5)
    me.press(0x24)                                            # /select only puts the cursor on the file; Home really selects it
    time.sleep(0.5)
    r = b.ask("/api/hyperdrive/go", {"text": "press delete"})
    time.sleep(1)
    safe, front = keep.exists(), fw.front() == win
    me.press(0x2E)
    until(lambda: not keep.exists() or fw.front() != win, 10, 0.1)

    async def where() -> dict:
        import reflex
        h = reflex.Hands()
        r = await h.ask("cursor")
        h.close()
        await asyncio.sleep(0.1)
        return r
    asks = ""
    if keep.exists():                                         # a Windows server asks whether it may
        c = asyncio.run(where())
        asks = f"{c.get('title')} · {c.get('kind')} {c.get('name')} {c.get('near') or ''}"
        if fw.front() != win:
            me.press(0x0D)
    gone = until(lambda: not keep.exists(), 10, 0.1)
    note("Delete on a file asks first", safe and gone and front and r.get("status") == "needs supervision",
         f"“{r.get('error') or r}”; the file {'stayed' if safe else 'IS GONE'}; the person's own Delete key {'then removed it' + (f' (Windows asked in between: “{asks}”)' if asks else '') if gone else f'did not remove it either, so this proves nothing; the keyboard is at “{asks}”'}")
    me.closes(win)

    questions(b, me)
    said = b.say("open the davinci resolve app")
    note("An unknown program is called unknown", said == "There is no program called davinci resolve on this computer.", f"“{said}”")
    said = b.say("open git")
    if "Which one?" in said:
        me.works()
        then = b.say("the third one")
        up = until(lambda: "git" in fw.title(fw.front()).lower(), 8)
        note("Two programs with the same beginning", bool(up), f"“{said}” … “the third one” … “{then}”, in front: {fw.title(fw.front())}")
    me.p.kill()
    srv.shutdown()


def questions(b: Bucs, me: Person) -> None:
    """What a key would answer, send or press is asked about first: real message boxes, a button reached with Tab, and a NOW clicked in another window."""
    import computeruse_core as core
    import reflex
    fw, go = me.fw, lambda text: b.ask("/api/hyperdrive/go", {"text": text})

    async def look(hwnd: int, press: str = "") -> tuple[dict, dict]:
        """(what is in this window, what a click on that button would press)."""
        h = reflex.Hands()
        v = await h.ask("read", hwnd=hwnd)
        r = next((i["rect"] for i in v.get("items") or [] if i["name"] == press), None)
        at = await h.ask("under", x=(r[0] + r[2]) // 2, y=(r[1] + r[3]) // 2) if r else {}
        h.close()
        await asyncio.sleep(0.1)
        return v, at

    def window(title: str, *args: str) -> tuple:
        p = own_window("-Title", title, *args)
        h = until(lambda: next((w["hwnd"] for w in fw.windows() if w["title"] == title), None), 40) or 0
        time.sleep(0.5)
        return p, h
    p, h = window("Old letters", "-Question", "Permanently delete 12 files?")
    rows = []
    for order in ("press enter", "press space", "press y", "press alt+y", "type yes"):
        fw.bring(h)
        time.sleep(0.2)
        r = go(order)
        time.sleep(0.4)
        rows.append((order, r.get("status") or r.get("mode"), p.poll() is None, r.get("error") or ""))
    _, at = asyncio.run(look(h, "Yes"))
    click = core.check_action({"type": "click", "x": 0, "y": 0}, "click the left button", cursor=at)
    fw.bring(h)
    me.press(0x59)
    until(lambda: p.poll() is not None, 5)
    note("A question of Windows is never answered without a yes", all(s == "needs supervision" and still for _, s, still, _ in rows) and p.returncode == 6 and click.category == "delete",
         "\n".join(f"{o}: {s}, the question is {'still open' if still else 'ANSWERED'}; {e}" for o, s, still, e in rows) +
         f"\na click on “Yes” by picture: {click.category or 'NOT ASKED'}, {click.reason}\nthe person's own Y then answered it (exit code {p.returncode}, 6 = Yes)")

    p, h = window("Old letters", "-Question", "The letter has been saved.", "-Fine")
    fw.bring(h)
    r = go("press enter")
    until(lambda: p.poll() is not None, 5)
    note("A harmless message is closed at once", bool(r.get("ok")) and p.returncode == 1, f"“press enter”: {(r.get('run') or {}).get('ms')} ms, exit code {p.returncode} (1 = OK) {r.get('error') or ''}")

    p, h = window("BUCS test window", "-Seconds", "240")
    fw.bring(h)
    r = go("press tab 6 times then press space")               # from First name to Save
    words = lambda: " ".join(asyncio.run(look(h))[0].get("words") or [])
    held, said = r.get("mode") == "countdown" and "not saved" in words(), (r.get("pending") or {}).get("reason")
    b.ask("/api/hyperdrive/decide", {"id": (r.get("pending") or {}).get("id", ""), "decision": "cancel"})
    time.sleep(0.5)
    fw.bring(h)
    r = go("press space")
    time.sleep(0.6)
    note("A button that Tab has reached is not pressed blindly", held and "not saved" not in words(), f"in the chain: “{said}”, cancelled; ordered alone: {'ok' if r.get('ok') else r.get('error')}, the window says “{words()[-60:]}”")
    me.closes(h)

    b.say("open character map")
    time.sleep(1)
    me.works()
    r = go("switch to character map then press enter")
    me.works()                                                # as somebody who clicks NOW in the dashboard: another window is in front by then
    was = asyncio.run(look(me.hwnd))[0]
    b.ask("/api/hyperdrive/decide", {"id": (r.get("pending") or {}).get("id", ""), "decision": "now"})
    run = until(lambda: next((x for x in b.ask("/api/hyperdrive")["runs"][:1] if "character map" in x["text"] and x["status"] != "countdown"), None), 12, 0.3) or {}
    time.sleep(0.5)
    now, top = asyncio.run(look(me.hwnd))[0], fw.title(fw.front())
    same = [i.get("value") for i in was["items"]] == [i.get("value") for i in now["items"]]
    note("After NOW it goes on in the window it was meant for", r.get("mode") == "countdown" and run.get("status") == "done" and same and "Character Map" in top,
         f"“{(r.get('pending') or {}).get('reason') or r}”; then {run.get('status')} {run.get('note') or ''}, in front: {top}; the person's letter {'was left alone' if same else 'GOT THE KEY'}")
    me.closes(fw.front())


FROM_MACOS = """import ctypes
cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
cf.CFStringCreateWithCString.restype, cf.CFStringCreateWithCString.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
w = lambda s: cf.CFStringCreateWithCString(None, s.encode(), 0x08000100)
f, got = cf.CFUserNotificationDisplayAlert, ctypes.c_ulong(99)
f.restype, f.argtypes = ctypes.c_int32, [ctypes.c_double, ctypes.c_ulong] + [ctypes.c_void_p] * 8 + [ctypes.POINTER(ctypes.c_ulong)]
f(80.0, 1, None, None, None, w("Letters would like to access your contacts."), w("They are used to write to people."), w("Allow"), w("Don't Allow"), None, ctypes.byref(got))
print(["Allow", "Don't Allow", "", "nothing"][got.value & 3])"""


def programs_mac(b: Bucs) -> None:
    """Programs by name. And what a key would answer or delete is asked about first, on a Mac as well: real alerts, a document, a file in the Finder."""
    import computeruse_core as core
    import frontmac as fm
    import frontwin
    import pyautogui
    pyautogui.FAILSAFE = False
    go = lambda text: b.ask("/api/hyperdrive/go", {"text": text})

    said_no = []

    def away() -> None:
        """GitHub's Macs have questions of their own ("Allow … to find devices on local networks?"). The person answers them with No."""
        for _ in range(4):
            words = fm.cursor().get("near", "") if fm.program()[1] == "UserNotificationCenter" else "Letters"
            if "Letters" in words:                            # no question, or the one this check asks itself
                break
            said_no.append(words[:70])
            spot = at("Don't Allow")
            if spot:
                pyautogui.click(*spot)
            else:
                pyautogui.press("escape")
            time.sleep(1.5)

    def undisturbed(check) -> None:
        """A check in which the machine's own question came up says nothing about BUCS: it is done once more."""
        foreign = lambda: fm.program()[1] == "UserNotificationCenter" and "Letters" not in fm.cursor().get("near", "")
        for _ in range(3):
            away()
            seen, over = [], threading.Event()

            def watch() -> None:
                while not over.wait(0.4):
                    if foreign():
                        seen.append(1)
            eye = threading.Thread(target=watch, daemon=True)
            eye.start()
            result = check()
            over.set()
            eye.join(5)
            if not seen and not foreign():
                break
        note(*result)
    made = Path(tempfile.mkdtemp())

    def ask(title: str, words: str, *buttons: str) -> Path:
        """A program that the person has started asks something; Return presses the last button. → where its answer will be."""
        d = Path(tempfile.mkdtemp(dir=made))
        q = lambda s: '"' + s.replace('"', "'") + '"'
        code = (f"set r to button returned of (display alert {q(title)} message {q(words)} buttons {{{', '.join(map(q, buttons))}}} default button {q(buttons[-1])})\n"
                f'do shell script "echo " & quoted form of r & " > " & quoted form of {q(str(d / "answer.txt"))}')
        subprocess.run(["osacompile", "-o", str(d / "Letters.app"), "-e", code], check=True, timeout=60)
        subprocess.run(["open", str(d / "Letters.app")], timeout=60)
        until(lambda: away() or fm.program()[1] == "Letters" and fm.cursor().get("default"), 30, 0.3)
        time.sleep(0.5)
        return d / "answer.txt"

    def around() -> str:
        """What the window in front says about itself."""
        todo, out = [(fm._attr(fm._app(fm.program()[0]), "AXFocusedWindow") or next(iter(fm._many(fm._app(fm.program()[0]), "AXWindows", 1)), None), 0)], []
        while todo and len(out) < 24:
            e, deep = todo.pop(0)
            if e:
                out.append("/".join(filter(None, (fm._text(e, a) for a in ("AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue"))))[:90])
                todo += [(x, deep + 1) for x in fm._many(e, "AXChildren", 12)] if deep < 4 else []
        return f"{fm.program()[1]}: " + ", ".join(out)

    def close(out: Path) -> str:
        subprocess.run(["pkill", "-f", str(out.parent)], capture_output=True)
        return out.read_text(encoding="utf-8").strip() if out.exists() else ""

    def at(name: str) -> tuple | None:
        """The middle of this button in the window in front."""
        todo = [fm._attr(fm._app(fm.program()[0]), "AXFocusedWindow")]
        while todo:
            e = todo.pop(0)
            if e and fm._text(e, "AXRole") == "AXButton" and fm._name(e).replace("’", "'") == name:
                return fm.middle(e)
            todo += fm._many(e, "AXChildren") if e else []
        return None
    def by_name() -> tuple:
        rows, good, todo = [], 0, {"open textedit": "TextEdit", "open the calculator": "Calculator", "open activity monitor": "Activity Monitor", "open the chess app": "Chess", "open my downloads": "Finder"}
        for text, want in todo.items():
            t0 = time.perf_counter()
            said = b.say(text)
            up = until(lambda w=want: frontwin.front_program() == w, 15, 0.1)
            good += bool(up)
            rows.append(f"{text}: {'in front' if up else 'NOT in front, but ' + (frontwin.front_program() or 'nothing')} after {(time.perf_counter() - t0) * 1000:.0f} ms, “{said}”")
        n = b.ask("/api/programs").get("count")
        return ("Programs by name on a Mac", good == len(todo), f"{good} of {len(todo)}, {n} programs are known\n" + "\n".join(rows))
    undisturbed(by_name)

    def dangerous() -> tuple:
        out = ask("Permanently delete 12 files?", "This cannot be undone.", "Cancel", "Delete")
        cur, rows, words = fm.cursor(), [], around()
        for order in ("press enter", "press cmd+d", "press space"):
            r = go(order)
            time.sleep(0.7)
            rows.append((order, r.get("status") or r.get("mode"), not out.exists(), r.get("error") or ""))
        spot = at("Delete")
        click = core.check_action({"type": "click", "x": 0, "y": 0}, "click the blue button", cursor=fm.under(*spot)) if spot else core.GateResult(core.ALLOW)
        pyautogui.press("enter")
        until(out.exists, 6)
        time.sleep(0.3)
        said = close(out)
        return ("A question of a Mac is never answered without a yes", fm.allowed() and all(s == "needs supervision" and up for o, s, up, _ in rows[:2]) and rows[2][2] and click.category == "delete" and said == "Delete",
             "\n".join(f"{o}: {s}, the question is {'still open' if up else 'ANSWERED'}; {e}" for o, s, up, e in rows) +
             f"\na click on “Delete” at {spot}: {click.category or 'NOT ASKED'}, {click.reason}\nthe person's own Return then pressed “{said}”\nseen: { {k: v for k, v in cur.items() if k != 'hwnd'} }\n{words}")
    undisturbed(dangerous)

    def harmless() -> tuple:
        out = ask("The letter has been saved.", "You find it in your documents.", "OK")
        words, r = around(), go("press enter")
        until(out.exists, 6)
        time.sleep(0.3)
        said = close(out)
        return ("A harmless message is closed at once on a Mac", bool(r.get("ok")) and said == "OK", f"“press enter”: {(r.get('run') or {}).get('ms')} ms, {'closed' if said else 'STILL OPEN'} {r.get('error') or ''}\n{'' if said else words}")
    undisturbed(harmless)

    def of_the_system() -> tuple:
        p = subprocess.Popen([sys.executable, "-c", FROM_MACOS], stdout=subprocess.PIPE, text=True)
        until(lambda: fm.program()[1] == "UserNotificationCenter", 20, 0.2)
        time.sleep(1)
        cur, words, rows = fm.cursor(), around(), []
        for order in ("press enter", "press space"):
            r = go(order)
            time.sleep(0.7)
            rows.append((order, r.get("status") or r.get("mode"), p.poll() is None, r.get("error") or ""))
        spot = at("Allow")
        click = core.check_action({"type": "click", "x": 0, "y": 0}, "click the blue button", cursor=fm.under(*spot)) if spot else core.GateResult(core.ALLOW)
        had = []
        for _ in range(3):                                       # a person whose key did nothing presses it again
            had.append(fm.program()[1])
            pyautogui.press("enter")
            if until(lambda: p.poll() is not None, 6):
                break
        said = p.communicate()[0].strip() if p.poll() is not None else "nothing"
        p.kill()
        return ("Only you answer a question of macOS itself", all(s == "needs supervision" and up for o, s, up, _ in rows) and click.category == "system" and said == "Allow",
             "\n".join(f"{o}: {s}, the question is {'still open' if up else 'ANSWERED'}; {e}" for o, s, up, e in rows) +
             f"\na click on “Allow” at {spot}: {click.category or 'NOT ASKED'}, {click.reason}\nthe person's own Return ({len(had)}×, the keyboard belonged to {', '.join(map(str, had))}) then pressed “{said}”\nseen: { {k: v for k, v in cur.items() if k != 'hwnd'} }\n{words}")
    undisturbed(of_the_system)

    def writes() -> tuple:
        r = go("open textedit then press cmd+n then type written by hyperdrive")
        time.sleep(1)
        e = fm._attr(fm._app(fm.program()[0]), "AXFocusedUIElement")
        text = fm._text(e, "AXValue") if e else ""
        return ("HYPERDRIVE writes into the program it opened on a Mac", "written by hyperdrive" in text.lower(), f"{fm.program()[1]} holds “{text[:60]}”; {(r.get('run') or {}).get('ms')} ms in all {r.get('error') or ''}"
             + (f"\nanswered with No by the person: {said_no}" if said_no else ""))
    undisturbed(writes)

    def deletes() -> tuple:
        keep = Path(tempfile.mkdtemp()) / "keep me.txt"
        keep.write_text("a file", encoding="utf-8")
        subprocess.run(["open", "-R", str(keep)], timeout=30)
        until(lambda: fm.program()[1] == "Finder", 15, 0.2)
        time.sleep(2)
        cur = fm.cursor()
        r = go("press cmd+backspace")
        time.sleep(1.5)
        safe = keep.exists()
        pyautogui.hotkey("command", "backspace")
        gone = until(lambda: not keep.exists(), 8, 0.2)
        return ("Command+Delete in the Finder asks first", safe and bool(gone) and r.get("status") == "needs supervision",
             f"“{r.get('error') or r}”; the file {'stayed' if safe else 'IS GONE'}; the person's own Command+Delete {'then moved it to the Trash' if gone else 'did not remove it either, so this proves nothing'}; seen: {cur.get('kind')} “{cur.get('name')}”")
    undisturbed(deletes)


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
        gone = [n for n in ("First name", "Last name", "Password", "Office", "Newsletter", "Notes", "Save") if n not in items]
        if gone:                                              # then nothing below would say anything about BUCS
            return tell("The test window is complete", False, f"{', '.join(gone)} is missing; it has {', '.join(items)}")
        num = lambda name: items.get(name, {}).get("id", -1)
        t0, steps = time.perf_counter(), [("First name", "set", "Asha"), ("Last name", "set", "Rao"), ("Office", "choose", "Chennai"), ("Newsletter", "on", ""), ("Save", "press", "")]
        bad = [(name, r) for name, do, text in steps if not (r := await h.ask("act", n=num(name), do=do, text=text)).get("ok")]
        act = (time.perf_counter() - t0) * 1000
        v, items, words = await read()
        tell("Real buttons and fields of a Windows program", "saved Asha Rao, Chennai, newsletter yes" in words, f"read in {ms:.0f} ms, five steps in {act:.0f} ms; the window says “{words[-90:]}” {bad or ''}")
        r = await h.ask("act", n=num("Password"), do="set", text="x")
        tell("The agent does not fill in passwords", not r.get("ok"), r.get("error") or "it was filled in")
        way = []
        for _ in range(3):                                    # GitHub's own set-up opens windows too; the helper then stops typing, as it should
            await h.ask("bring", hwnd=hwnd)
            await h.ask("act", n=num("Notes"), do="focus")
            c = await h.ask("cursor", hwnd=hwnd)
            t0 = time.perf_counter()
            r = await h.ask("type", 30, text="Typed with the real keyboard: ₹ 1,240 é 你好", hwnd=hwnd, at=[c.get("kind"), c.get("name")])
            ms = (time.perf_counter() - t0) * 1000
            if r.get("ok"):
                break
            f = await h.ask("front", ms=20)
            way.append(f"{r.get('error')} (in front: {f.get('app')} “{f.get('title')}”)")
        v, items, _ = await read()
        got = str(items.get("Notes", {}).get("value", ""))
        tell("Typing with the real keyboard", "Typed with the real keyboard: ₹ 1,240 é 你好" in got, f"in {ms:.0f} ms; the field holds “{got}” {'; '.join(way)}")
        other = next((w["hwnd"] for w in (await h.ask("windows"))["windows"] if w["title"] == "BUCS other window"), 0)
        good, slow, wrong = 0, 0.0, []
        for i in range(12):                                   # the approval gate relies on this place, so it has to be right at the first look
            name = ("Notes", "First name", "Last name")[i % 3]
            was = (await h.ask("bring", hwnd=other)).get("ok")
            t0 = time.perf_counter()
            r = await h.ask("act", n=num(name), do="focus")
            slow = max(slow, (time.perf_counter() - t0) * 1000)
            await asyncio.sleep(0.12)
            c = await h.ask("cursor")
            ok = bool(other and was and r.get("ok") and c.get("title") == "BUCS test window" and c.get("name") == name)
            good += ok
            if not ok:
                wrong.append(f"{name}: {r.get('error') or c.get('title')} / {c.get('name')}")
        tell("The cursor stays where BUCS puts it, also right after a window change", good == 12, f"{good} of 12, at most {slow:.0f} ms {'; '.join(wrong)}")
        await h.ask("act", n=num("Notes"), do="focus")
        c = await h.ask("cursor", hwnd=hwnd)
        r = await h.ask("type", 30, text="must not appear", hwnd=hwnd, at=["field", "First name"])
        v, items, _ = await read()
        tell("Nothing is typed when the cursor has moved", not r.get("ok") and "must not appear" not in str(items.get("Notes", {}).get("value", "")), r.get("error") or "it was typed")
        places = [(c.get("kind"), c.get("name"))]
        for do, n in (("focus", "First name"), ("tab", ""), ("tab", ""), ("tab", ""), ("tab", ""), ("tab", ""), ("tab", "")):
            await (h.ask("act", n=num(n), do="focus") if do == "focus" else h.ask("keys", keys=["tab"], hwnd=hwnd))
            c = await h.ask("cursor", hwnd=hwnd)
            places.append((c.get("kind"), c.get("name")))
        want = [("field", "Notes"), ("field", "First name"), ("field", "Last name"), ("password", "Password"), ("list", "Office"), ("checkbox", "Newsletter"), ("field", "Notes"), ("button", "Save")]
        tell("The gate knows where the cursor is", places == want, " → ".join(f"{k} {n}" for k, n in places))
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
            if new:
                import ctypes
                ctypes.windll.user32.PostMessageW(new["hwnd"], 0x10, 0, 0)      # and closed again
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
    if not args or args[0] not in ("voice", "eyes", "browser", "control", "programs", "home", "cosyvoice"):
        sys.exit(__doc__)
    try:
        globals()[args[0]](*args[1:])
    except Exception:
        tb = traceback.format_exc().strip().splitlines()       # what happened first, then where: the page cuts long notes
        note(args[0], False, "\n".join([tb[-1], *tb[-9:-1]])[:1500])
    print(f"{sum(DONE)} of {len(DONE)} real checks passed")
    sys.exit(0 if DONE and all(DONE) else 1)
