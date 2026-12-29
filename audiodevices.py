"""AUDIO LINK (v9.7) — Bluetooth microphones and headphones for talking to the dashboard.

What it does
  * lists every microphone and speaker/headphone Windows knows, marks Bluetooth ones and whether
    each is connected right now (read from the Windows audio-endpoint registry: instant, no admin,
    nothing leaves this PC);
  * lets you choose what BUCS listens with and speaks through:
        system      follow the Windows default device (BUCS re-opens it when the default changes)
        bluetooth   use a Bluetooth headset whenever one is connected, otherwise the default
        <name>      always this device (if it is missing, BUCS falls back to the default and says so)
  * watches for headsets connecting / disconnecting (every 4 s) and switches live: the voice loop
    re-opens the microphone, the speaker restarts on the new device, and you hear a short notice;
  * tests: microphone level (2 s recording) and a spoken speaker check on the chosen device.
Bluetooth note: using a headset's MICROPHONE puts it in hands-free (call) mode, which is mono and
lower quality for playback too. That is how Bluetooth works (HFP), not a BUCS limit; for the best
sound, listen on the headset and talk to the PC microphone, or use a USB/2.4 GHz headset.

  GET  /api/audiolink                 devices · current choice · what is in use
  POST /api/audiolink/select             {"input": "system"|"bluetooth"|<name>, "output": ...}
  POST /api/audiolink/test-mic           2 s level test on the chosen microphone
  POST /api/audiolink/test-speaker       spoken check through the chosen output
  POST /api/audiolink/open-settings      {"page": "bluetooth"|"sound"} opens Windows Settings (host only)
Settings file: .update/audio_devices.json (private, never committed).
"""
import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

PREF_FILE = Path(__file__).resolve().parent / ".update" / "audio_devices.json"
MM = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio"
P_NAME = "{a45c254e-df1c-4efd-8020-67d146a850e0},2"      # endpoint name, e.g. "Headset"
P_BUS = "{a45c254e-df1c-4efd-8020-67d146a850e0},24"      # enumerator, e.g. BTHENUM / BTHHFENUM / USB
P_DEV = "{b3f8fa53-0004-438e-9003-51a46e139bfc},6"       # device name, e.g. "WH-1000XM5 Hands-Free AG Audio"
STATES = {1: "connected", 2: "disabled", 4: "not present", 8: "unplugged"}
BT_BUSES = ("BTHENUM", "BTHHFENUM", "BTHLEDEVICE", "BTHLE", "BTH")
WATCH_S = 4.0
LOOPBACK = ("stereo mix", "what u hear", "wave out mix", "loopback")
# PortAudio's device list is process-wide; re-initialising it while another stream plays would
# break that stream, so the voice loop (re-init) and the speaker (playback) share this lock.
PA_LOCK = threading.Lock()


def _read_endpoints() -> list[dict]:
    if sys.platform != "win32":
        return []
    import winreg
    out = []
    for kind, flow in (("Capture", "input"), ("Render", "output")):
        try:
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, MM + "\\" + kind)
        except OSError:
            continue
        i = 0
        while True:
            try:
                guid = winreg.EnumKey(k, i)
            except OSError:
                break
            i += 1
            try:
                ek = winreg.OpenKey(k, guid)
                st = int(winreg.QueryValueEx(ek, "DeviceState")[0]) & 0xF
                pk = winreg.OpenKey(ek, "Properties")
                def prop(n):
                    try:
                        v = winreg.QueryValueEx(pk, n)[0]
                        return v if isinstance(v, str) else ""
                    except OSError:
                        return ""
                name, bus, dev = prop(P_NAME), prop(P_BUS), prop(P_DEV)
            except OSError:
                continue
            if not name:
                continue
            out.append(make_endpoint(guid, flow, name, dev, bus, st))
    return out


def make_endpoint(guid: str, flow: str, name: str, dev: str, bus: str, state: int) -> dict:
    low = f"{name} {dev}".lower()
    bt = bus.upper().startswith(BT_BUSES) or "hands-free" in low or "bluetooth" in low
    hf = bus.upper() == "BTHHFENUM" or "hands-free" in low
    friendly = f"{name} ({dev})" if dev else name
    base = dev.replace("Hands-Free AG Audio", "").replace("Hands-Free", "").replace("Stereo", "").strip(" -") if bt else dev
    return {"id": guid, "flow": flow, "name": friendly, "endpoint": name, "device": dev, "bus": bus,
            "bluetooth": bt, "hands_free": hf, "headset": base or name, "state": STATES.get(state, f"state {state}"),
            "connected": state == 1}


def visible(eps: list[dict]) -> list[dict]:
    """Connected devices plus Bluetooth ones that are paired but switched off (so you can see them)."""
    seen, out = set(), []
    for e in sorted(eps, key=lambda e: (not e["connected"], not e["bluetooth"], e["name"].lower())):
        if not (e["connected"] or (e["bluetooth"] and e["state"] in ("unplugged", "not present"))):
            continue
        if e["flow"] == "input" and e["endpoint"].lower().startswith(LOOPBACK):
            continue                                  # "Stereo Mix" records the speakers, not you
        key = (e["flow"], e["name"].lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(e)
    return out


def pick(eps: list[dict], flow: str, pref: str, other_in_use: dict | None = None) -> dict | None:
    """The endpoint BUCS should use for `flow` under preference `pref` (None = Windows default).
    In bluetooth mode the output follows the microphone's headset: when its hands-free mic is in
    use, playback goes to the same headset's hands-free endpoint (the stereo one is suspended)."""
    live = [e for e in eps if e["flow"] == flow and e["connected"]]
    if pref in ("", "system", None):
        return None
    if pref == "bluetooth":
        bts = [e for e in live if e["bluetooth"]]
        if not bts:
            return None
        if flow == "output" and other_in_use and other_in_use.get("hands_free"):
            same = [e for e in bts if e["hands_free"] and e["headset"] == other_in_use.get("headset")]
            if same:
                return same[0]
        if flow == "output":
            stereo = [e for e in bts if not e["hands_free"]]
            return (stereo or bts)[0]
        return bts[0]
    for e in live:
        if e["name"].lower() == pref.lower():
            return e
    return None


def pa_match(pa_devices: list[dict], hostapis: list[dict], ep_name: str, flow: str) -> int | None:
    """PortAudio index for a Windows endpoint name. MME names are cut at 31 characters, so the
    prefix is compared; MME is preferred because it converts to 16 kHz for Whisper itself."""
    want = ep_name.lower()
    chans = "max_input_channels" if flow == "input" else "max_output_channels"
    best = None
    for i, d in enumerate(pa_devices):
        if d.get(chans, 0) <= 0:
            continue
        n = str(d.get("name", "")).lower().strip()
        if not n or not (want.startswith(n) or n.startswith(want[:31]) or want == n):
            continue
        api = (hostapis[d["hostapi"]]["name"] if 0 <= d.get("hostapi", -1) < len(hostapis) else "")
        rank = 0 if api == "MME" else 1 if "WASAPI" in api else 2
        if best is None or rank < best[0]:
            best = (rank, i)
    return best[1] if best else None


def load_pref() -> dict:
    try:
        d = json.loads(PREF_FILE.read_text(encoding="utf-8"))
        return {"input": str(d.get("input") or "system")[:120], "output": str(d.get("output") or "system")[:120]}
    except (OSError, ValueError):
        return {"input": "system", "output": "system"}


def save_pref(p: dict) -> None:
    try:
        PREF_FILE.parent.mkdir(parents=True, exist_ok=True)
        from atomicio import atomic_write_text
        atomic_write_text(PREF_FILE, json.dumps(p))
    except Exception:
        pass


class AudioLink:
    def __init__(self, state: dict | None = None, read=_read_endpoints, now=time.time):
        self.state = state if state is not None else {}
        self.read, self.now = read, now
        self.pref = load_pref()
        self.eps: list[dict] = []
        self.sig = None
        self.events: list[dict] = []
        self.in_use = {"input": "Windows default", "output": "Windows default"}
        self._last_read = 0.0
        self._prev: list[dict] = []

    def refresh(self) -> list[dict]:
        try:
            self.eps = self.read()
        except Exception:
            self.eps = []
        self._last_read = self.now()
        return self.eps

    def chosen(self) -> dict:
        if self.now() - self._last_read > 1.5:
            self.refresh()
        inp = pick(self.eps, "input", self.pref["input"])
        out = pick(self.eps, "output", self.pref["output"], inp)
        return {"input": inp, "output": out}

    def snapshot(self) -> dict:
        if self.now() - self._last_read > 1.5:
            self.refresh()
        ch = self.chosen()
        v = self.state.get("voice")
        bt = [e for e in self.eps if e["bluetooth"]]
        heads = {}
        for e in bt:
            h = heads.setdefault(e["headset"], {"name": e["headset"], "connected": False, "mic": False, "stereo": False})
            h["connected"] |= e["connected"]
            h["mic"] |= e["flow"] == "input" and e["connected"]
            h["stereo"] |= e["flow"] == "output" and e["connected"] and not e["hands_free"]
        warn = None
        if ch["input"] and ch["input"]["hands_free"]:
            warn = ("The headset microphone puts it in hands-free (call) mode: replies sound mono and lower "
                    "quality. For the best sound, listen on the headset and talk to the PC microphone.")
        return {
            "platform": sys.platform, "supported": sys.platform == "win32",
            "pref": self.pref,
            "inputs": [e for e in visible(self.eps) if e["flow"] == "input"],
            "outputs": [e for e in visible(self.eps) if e["flow"] == "output"],
            "headsets": sorted(heads.values(), key=lambda h: not h["connected"]),
            "chosen": {k: (e["name"] if e else None) for k, e in ch.items()},
            "in_use": {"input": getattr(v, "input_in_use", None) if v else "voice listener off",
                       "output": getattr(self.state.get("tts"), "output_in_use", None) or self.in_use["output"]},
            "mic_level": (getattr(v, "_peaks", None) or [])[-1:] if v else [],
            "voice_status": getattr(v, "status", None) if v else None,
            "warning": warn, "events": self.events[-8:][::-1],
            "privacy": "Device names are read from Windows on this PC only; audio never leaves it.",
        }

    def set_pref(self, inp: str | None = None, out: str | None = None) -> dict:
        if inp is not None:
            self.pref["input"] = str(inp)[:120] or "system"
        if out is not None:
            self.pref["output"] = str(out)[:120] or "system"
        save_pref(self.pref)
        self.apply("you changed the audio devices")
        return {"ok": True, **self.snapshot()}

    def apply(self, why: str) -> None:
        """Push the current choice to the voice loop (re-open the mic) and the speaker."""
        ch = self.chosen()
        v, tts = self.state.get("voice"), self.state.get("tts")
        rescan = why != "start"                       # a new device must be visible to PortAudio
        if v is not None and hasattr(v, "set_input"):
            v.set_input(ch["input"]["name"] if ch["input"] else None, why, rescan=rescan)
        if tts is not None and hasattr(tts, "set_output"):
            # the voice loop re-reads the device list for both; without it the speaker does
            tts.set_output(ch["output"]["name"] if ch["output"] else None, rescan=rescan and v is None)
        self.in_use = {"input": ch["input"]["name"] if ch["input"] else "Windows default",
                       "output": ch["output"]["name"] if ch["output"] else "Windows default"}

    async def _note(self, msg: str, say: str | None = None) -> None:
        self.events.append({"t": self.now(), "msg": msg})
        self.events = self.events[-30:]
        hub = self.state.get("hub")
        if hub is not None:
            try:
                await hub.broadcast({"type": "log", "level": "info", "msg": f"audio: {msg}"})
                await hub.broadcast({"type": "audio-devices", "msg": msg})
            except Exception:
                pass
        tts = self.state.get("tts")
        if say and tts is not None and getattr(tts, "enabled", False):
            try:
                r = tts.say(say, channel="conversation")
                if asyncio.iscoroutine(r):
                    await r
            except Exception:
                pass

    async def watch(self) -> None:
        """Every WATCH_S: notice headsets connecting/disconnecting and default-device changes."""
        loop = asyncio.get_running_loop()
        first = True
        while True:
            try:
                eps = await loop.run_in_executor(None, self.read)
                self.eps, self._last_read = eps, self.now()
                sig = tuple(sorted((e["id"], e["connected"]) for e in eps))
                if first:
                    self.sig, first = sig, False
                    self.apply("start")
                elif sig != self.sig:
                    old = {e["id"]: e for e in (self._prev or [])}
                    came = [e for e in eps if e["connected"] and e["bluetooth"] and not (old.get(e["id"]) or {}).get("connected")]
                    went = [e for e in old.values() if e["connected"] and e["bluetooth"]
                            and not next((x for x in eps if x["id"] == e["id"] and x["connected"]), None)]
                    self.sig = sig
                    self.apply("devices changed")
                    names = sorted({e["headset"] for e in came})
                    gone = sorted({e["headset"] for e in went} - set(names))
                    if names:
                        uses = self.pref["input"] == "bluetooth" or self.pref["output"] == "bluetooth"
                        await self._note(f"Bluetooth connected: {', '.join(names)}",
                                         f"{names[0]} connected." + (" I'm using it now." if uses else ""))
                    if gone:
                        await self._note(f"Bluetooth disconnected: {', '.join(gone)} · back to the default device")
                    if not names and not gone:
                        await self._note("audio devices changed · re-opened the microphone and speaker")
                self._prev = eps
            except Exception:
                pass
            await asyncio.sleep(WATCH_S)

    async def test_mic(self, seconds: float = 2.0) -> dict:
        """Record from the chosen microphone in a separate process (the voice loop keeps listening)."""
        ch = self.chosen()
        name = ch["input"]["name"] if ch["input"] else ""
        code = ("import json,sys,numpy as np,sounddevice as sd\n"
                "name=sys.argv[1];dev=None\n"
                "if name:\n"
                " for i,d in enumerate(sd.query_devices()):\n"
                "  n=d['name'].lower()\n"
                "  if d['max_input_channels']>0 and (name.lower().startswith(n) or n.startswith(name.lower()[:31])): dev=i;break\n"
                "a=sd.rec(int(16000*float(sys.argv[2])),samplerate=16000,channels=1,dtype='int16',device=dev);sd.wait()\n"
                "a=a[:,0].astype('float32');print(json.dumps({'peak':float(np.max(np.abs(a))),'rms':float(np.sqrt(np.mean(a**2))),"
                "'device':sd.query_devices(dev if dev is not None else sd.default.device[0])['name']}))\n")
        try:
            p = await asyncio.create_subprocess_exec(sys.executable, "-c", code, name, str(seconds),
                                                     stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            out, err = await asyncio.wait_for(p.communicate(), seconds + 20)
            d = json.loads(out.decode() or "{}")
        except Exception as e:
            return {"ok": False, "error": f"microphone test failed ({type(e).__name__})"}
        if not d:
            return {"ok": False, "error": (err or b"").decode(errors="replace").strip().splitlines()[-1:] or "no data"}
        pct = round(100 * d["peak"] / 32768, 1)
        verdict = ("silent: check the microphone is on and not muted" if d["peak"] < 200 else
                   "too quiet: raise the input volume to 80-100% or move closer" if pct < 6 else
                   "good" if pct < 85 else "very loud: lower the input volume a little")
        return {"ok": True, "device": d.get("device"), "peak_pct": pct, "rms": round(d["rms"]), "verdict": verdict,
                "seconds": seconds}

    async def test_speaker(self) -> dict:
        tts = self.state.get("tts")
        if tts is None or not getattr(tts, "enabled", False):
            return {"ok": False, "error": "spoken replies are off on this install"}
        ch = self.chosen()
        where = ch["output"]["headset"] if ch["output"] and ch["output"]["bluetooth"] else (ch["output"]["endpoint"] if ch["output"] else "your default speaker")
        line = f"Audio check. You should hear me on {where}."
        try:
            r = tts.say(line, channel="conversation")
            if asyncio.iscoroutine(r):
                await r
        except Exception as e:
            return {"ok": False, "error": type(e).__name__}
        return {"ok": True, "said": line, "device": ch["output"]["name"] if ch["output"] else "Windows default"}


def open_settings(page: str) -> dict:
    uri = {"bluetooth": "ms-settings:bluetooth", "sound": "ms-settings:sound"}.get(page)
    if not uri:
        return {"ok": False, "error": "unknown page"}
    if sys.platform != "win32":
        return {"ok": False, "error": "Windows only: open your system's Bluetooth settings"}
    try:
        os.startfile(uri)                                     # noqa: S606 (fixed allow-listed URI)
        return {"ok": True, "opened": uri}
    except OSError as e:
        return {"ok": False, "error": str(e)[:120]}


def _engine(ctx) -> AudioLink:
    st = ctx["state"]
    if "audiolink" not in st:
        st["audiolink"] = AudioLink(st)
    return st["audiolink"]


async def start(ctx) -> None:
    if sys.platform == "win32":
        await _engine(ctx).watch()


def build_router(ctx) -> APIRouter:
    r = APIRouter()

    def _gate(request: Request):
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        if not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "only from this PC"}, status_code=403)
        return None

    @r.get("/api/audiolink")
    async def audio_get():
        return await asyncio.get_running_loop().run_in_executor(None, _engine(ctx).snapshot)

    @r.post("/api/audiolink/select")
    async def audio_select(request: Request):
        g = _gate(request)
        if g:
            return g
        try:
            b = await request.json()
        except Exception:
            b = {}
        res = _engine(ctx).set_pref((b or {}).get("input"), (b or {}).get("output"))
        await ctx["audit"]("audio.select", f"input={res['pref']['input'][:40]} output={res['pref']['output'][:40]}")
        return res

    @r.post("/api/audiolink/test-mic")
    async def audio_test_mic(request: Request):
        g = _gate(request)
        if g:
            return g
        return await _engine(ctx).test_mic()

    @r.post("/api/audiolink/test-speaker")
    async def audio_test_speaker(request: Request):
        g = _gate(request)
        if g:
            return g
        return await _engine(ctx).test_speaker()

    @r.post("/api/audiolink/open-settings")
    async def audio_open_settings(request: Request):
        g = _gate(request)
        if g:
            return g
        try:
            b = await request.json()
        except Exception:
            b = {}
        await ctx["audit"]("audio.open_settings", str((b or {}).get("page"))[:20])
        return open_settings(str((b or {}).get("page") or ""))

    return r
