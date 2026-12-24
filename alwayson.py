"""ALWAYS ON (24/7): keep BUCS running until you stop it yourself.

What stops a long-running BUCS, and what this module does about each:

* The Windows console freezes the server. Clicking inside the BUCS console window starts
  a text selection (QuickEdit), and every log line the server prints then blocks until the
  selection ends: the whole server hangs and the dashboard shows LIVE LINK LOST. QuickEdit
  is switched off for the BUCS console whenever BUCS runs under its launcher.
* The PC goes to sleep. With ALWAYS ON, BUCS asks Windows (or macOS) to keep the system
  awake while it runs. The display may still turn off. Closing the lid, pressing the power
  button or a nearly empty battery still sleep the PC: keep it plugged in. When the PC
  wakes, the dashboard reconnects by itself.
* The battery runs empty. BUCS says so in time, by voice and on the dashboard: at 15% and
  once more at 7% (v10.1, whether or not ALWAYS ON is set).
* The PC restarts (Windows Update, power cut). With ALWAYS ON, BUCS starts again when you
  sign in to Windows, from a small script in your Startup folder. Turning ALWAYS ON off
  removes that script.
* The server crashes. The launchers (run.ps1, start-jarvis.sh, the desktop app) relaunch
  it after any unexpected exit, whether or not ALWAYS ON is set. BUCS only stays stopped
  after the dashboard's shutdown button, Ctrl+C or closing the BUCS window.

The setting is stored in .update/alwayson.json (private to this PC).
"""

import asyncio
import json
import os
import sys
import threading
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from atomicio import atomic_write_text

HERE = Path(__file__).resolve().parent
IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ENABLE_QUICK_EDIT_MODE = 0x0040
ENABLE_EXTENDED_FLAGS = 0x0080
STD_INPUT_HANDLE = -10

AUTOSTART_NAME = "BUCS always on.cmd"
AUTOSTART_MARK = "Added by BUCS ALWAYS ON"
REASSERT_S = 60


def under_launcher() -> bool:
    return os.getenv("BUCS_LAUNCHER") == "1"


# ── console freeze (Windows QuickEdit) ─────────────────────────────────
def disable_quickedit(kernel32=None) -> bool:
    """Switch QuickEdit off for this console so a click in the window can't freeze the
    server. Returns True when the console mode was changed. No console = nothing to do."""
    if kernel32 is None:
        if not IS_WIN:
            return False
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
        except Exception:
            return False
    try:
        import ctypes
        h = kernel32.GetStdHandle(STD_INPUT_HANDLE)
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(h, ctypes.byref(mode)):
            return False
        if not mode.value & ENABLE_QUICK_EDIT_MODE:
            return False
        new = (mode.value | ENABLE_EXTENDED_FLAGS) & ~ENABLE_QUICK_EDIT_MODE
        return bool(kernel32.SetConsoleMode(h, new))
    except Exception:
        return False


# ── keep the system awake ──────────────────────────────────────────────
def _win_setter():
    import ctypes
    f = ctypes.windll.kernel32.SetThreadExecutionState
    f.restype = ctypes.c_uint32
    return lambda flags: f(ctypes.c_uint32(flags))


class KeepAwake:
    """Holds a 'system required' power request while active. Windows ties the request to
    the calling thread, so one dedicated thread sets it, re-asserts it every minute and
    clears it on stop. macOS uses `caffeinate -i -w <pid>`. `setter` is for tests."""

    def __init__(self, setter=None) -> None:
        self._setter = setter
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._caff = None
        self.active = False

    @property
    def supported(self) -> bool:
        return self._setter is not None or IS_WIN or IS_MAC

    def start(self) -> None:
        if not self.supported:
            return
        if IS_MAC and self._setter is None:
            if self._caff is None or self._caff.poll() is not None:
                import subprocess
                try:
                    self._caff = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
                    self.active = True
                except Exception:
                    self.active = False
            return
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="bucs-keepawake", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            setter = self._setter or _win_setter()
        except Exception:
            self.active = False
            return
        while not self._stop.is_set():
            try:
                self.active = bool(setter(ES_CONTINUOUS | ES_SYSTEM_REQUIRED))
            except Exception:
                self.active = False
            self._stop.wait(REASSERT_S)
        try:
            setter(ES_CONTINUOUS)                 # give the PC its normal sleep back
        except Exception:
            pass
        self.active = False

    def stop(self) -> None:
        if self._caff is not None:
            try:
                self._caff.terminate()
            except Exception:
                pass
            self._caff = None
            self.active = False
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)
        self._thread = None


# ── start again after a restart (Windows Startup folder) ───────────────
def startup_dir() -> Path | None:
    appdata = os.environ.get("APPDATA")
    if not IS_WIN or not appdata:
        return None
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


class Autostart:
    def __init__(self, folder: Path | None = None, target: Path | None = None) -> None:
        self.folder = folder if folder is not None else startup_dir()
        self.target = target if target is not None else HERE / "Start BUCS.cmd"

    @property
    def file(self) -> Path | None:
        return self.folder / AUTOSTART_NAME if self.folder else None

    @property
    def supported(self) -> bool:
        # the desktop app has its own launcher; this covers the folder install (Start BUCS.cmd)
        return bool(self.folder) and self.target.exists() and os.getenv("BUCS_DESKTOP") != "1"

    @property
    def installed(self) -> bool:
        f = self.file
        try:
            return bool(f and f.exists() and AUTOSTART_MARK in f.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            return False

    def script(self) -> str:
        return ("@echo off\r\n"
                f"REM {AUTOSTART_MARK}: starts BUCS when you sign in to Windows.\r\n"
                "REM Turn ALWAYS ON off in the BUCS dashboard to remove this file.\r\n"
                f'start "BUCS" /min "{self.target}"\r\n')

    def install(self) -> bool:
        if not self.supported:
            return False
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self.file, self.script())
            return True
        except Exception:
            return False

    def remove(self) -> bool:
        if not self.installed:                    # never delete a file BUCS didn't write
            return False
        try:
            self.file.unlink()
            return True
        except Exception:
            return False


# ── the setting ────────────────────────────────────────────────────────
class AlwaysOn:
    def __init__(self, store: Path | None = None, keep: KeepAwake | None = None,
                 autostart: Autostart | None = None) -> None:
        self.store = store or (HERE / ".update" / "alwayson.json")
        self.keep = keep or KeepAwake()
        self.autostart = autostart or Autostart()
        self.on = False
        self.quickedit_off = False
        try:
            self.on = bool(json.loads(self.store.read_text(encoding="utf-8")).get("on"))
        except Exception:
            self.on = False

    def _save(self) -> None:
        self.store.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.store, json.dumps({"on": self.on}))

    def apply(self) -> None:
        if self.on:
            self.keep.start()
            if self.autostart.supported:
                self.autostart.install()          # rewritten each start: follows a moved folder
        else:
            self.keep.stop()
            self.autostart.remove()

    def set(self, on: bool) -> dict:
        self.on = bool(on)
        self._save()
        self.apply()
        return self.public()

    def public(self) -> dict:
        return {
            "on": self.on,
            "keep_awake": {"supported": self.keep.supported, "active": bool(self.keep.active)},
            "autostart": {"supported": self.autostart.supported, "installed": self.autostart.installed},
            "auto_restart": under_launcher(),
            "quickedit_off": self.quickedit_off,
            "note": ("Closing the lid, the power button or a nearly empty battery still put the PC "
                     "to sleep: keep it plugged in. The dashboard reconnects by itself after wake."),
        }


def battery() -> dict | None:
    """{percent, plugged, left (seconds, or None)} · None on a computer without a battery."""
    try:
        import psutil
        b = psutil.sensors_battery()
    except Exception:
        return None
    if b is None:
        return None
    return {"percent": round(b.percent), "plugged": bool(b.power_plugged), "left": b.secsleft if b.secsleft and 0 < b.secsleft < 2 * 86400 else None}


def lasting(seconds) -> str:
    """25 minutes · 2 hours 10 minutes"""
    m = round(seconds / 60)
    h = m // 60
    return " ".join(x for x in (f"{h} hour{'s' if h != 1 else ''}" if h else "", f"{m % 60} minute{'s' if m % 60 != 1 else ''}" if m % 60 or not h else "") if x)


class BatteryWatch:
    """Nobody should lose work because nobody said anything: one word at 15%, one more at 7%, then quiet until the charger was in."""
    LEVELS = (15, 7)

    def __init__(self, read=battery) -> None:
        self.read = read
        self.said: int | None = None

    def check(self) -> dict | None:
        b = self.read()
        if b is None:
            return None
        if b["plugged"] or b["percent"] > self.LEVELS[0] + 5:
            self.said = None
            return None
        step = min((x for x in self.LEVELS if b["percent"] <= x), default=None)
        if step is None or (self.said is not None and step >= self.said):
            return None
        self.said = step
        left = f", about {lasting(b['left'])} left" if b["left"] else ""
        return {"urgent": step == self.LEVELS[-1], "title": f"Battery at {b['percent']}%{left}", "say": f"Your battery is at {b['percent']} percent{left}. Please connect the charger."}

    async def tell(self, state) -> None:
        w = await asyncio.to_thread(self.check)
        if w is None:
            return
        hub, tts = state.get("hub"), state.get("tts")
        if hub is not None:
            await hub.broadcast({"type": "alert", "severity": "critical" if w["urgent"] else "warning", "title": w["title"], "source": "battery",
                                 "detail": "BUCS and everything it is doing stop when this computer goes off.", "action": "Connect the charger."})
        if tts is not None:                          # the last warning is also spoken while background voices are off
            await tts.say(w["say"], channel="conversation" if w["urgent"] else "ambient")


def get(state) -> AlwaysOn:
    ao = state.get("alwayson")
    if ao is None:
        ao = state["alwayson"] = AlwaysOn()
    return ao


class SetReq(BaseModel):
    on: bool


def build_router(ctx) -> APIRouter:
    r = APIRouter()
    st = ctx["state"]

    @r.get("/api/system/alwayson")
    async def alwayson_state():
        return {"ok": True, **get(st).public()}

    @r.post("/api/system/alwayson")
    async def alwayson_set(req: SetReq, request: Request):
        if not ctx["host_only"](request):
            return JSONResponse({"ok": False, "error": "ALWAYS ON can only be changed on this PC"}, status_code=403)
        if not ctx["commander"]():
            return JSONResponse({"ok": False, "error": "commander only"}, status_code=403)
        snap = await asyncio.to_thread(get(st).set, req.on)
        try:
            r_ = ctx["audit"]("system.alwayson", "on" if req.on else "off")
            if asyncio.iscoroutine(r_):
                await r_
        except Exception:
            pass
        hub = st.get("hub")
        if hub:
            try:
                await hub.broadcast({"type": "alwayson", **snap})
                await hub.broadcast({"type": "log", "level": "info", "msg": "[sys] ALWAYS ON " + (
                    "enabled: BUCS keeps the PC awake and starts again after a restart" if req.on else "disabled")})
            except Exception:
                pass
        return {"ok": True, **snap}

    return r


async def start(ctx) -> None:
    ao = get(ctx["state"])
    if under_launcher():
        ao.quickedit_off = disable_quickedit() or ao.quickedit_off
    await asyncio.to_thread(ao.apply)
    watch = BatteryWatch()
    try:
        while True:                              # hold until shutdown, then release the power request
            await asyncio.sleep(60)
            try:
                await watch.tell(ctx["state"])
            except Exception as e:
                print(f"[alwayson] battery watch: {type(e).__name__}: {e}")
    finally:
        ao.keep.stop()
