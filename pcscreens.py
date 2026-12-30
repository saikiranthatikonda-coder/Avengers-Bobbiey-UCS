"""THIS PC'S OWN SCREENS AND SOUND (v11): the monitors that hang on the PC BUCS runs on, with their real controls, and the exact system volume.

  screens()              → [{"id", "name", "primary", "builtin", "width", "height", "left", "top", "controls": [devdrive.control …], "note"}, …]
  order(id, key, value)  → {"ok", "error"?, "say"?, "sure"?}         one control of one screen, or of this PC itself (id "pc-desk")
  volume(), set_volume(0..100), mute(True|False)                      → {"ok", "level", "muted", "error"?, "say"?}
  windows_move(screen)   the window in front goes to that screen (an id or "next")            Windows only
  layout(mode)           "internal" | "external" | "clone" | "extend", checked afterwards     Windows only
  devices()              all of it as a list of devices: this PC (sound, layout, window), then every screen
  close()                before BUCS ends: an input that nobody confirmed goes back at once

Everything here BLOCKS (a monitor needs 50 ms to 3 s for an answer): call it through asyncio.to_thread.

How: external monitors by DDC/CI (Windows: dxva2.dll, Linux: ddcutil, Mac: m1ddc), the built-in panel by WMI / brightnessctl / brightness, the volume by Core Audio / wpctl or pactl / osascript.
The tools on Linux and Mac are used only when their owner has installed them; without them there is no button and a sentence says why.

Rules: a code is set only after this very monitor answered a read of it. Inputs are offered only when the monitor itself lists them. A new input goes back by itself after KEEP_S seconds
unless order(id, "keep") comes. EYES only reads; everything that changes something goes through HANDS, so a test can take both away.

Limits: many monitors speak DDC/CI badly or have it switched off in their own menu. A monitor that is off, or that shows another PC, may not listen any more: then only its own button helps.
Two monitors that show the same picture can't be told apart, so BUCS offers nothing for them until they show different pictures. A call into a monitor's driver can't be broken off."""

from __future__ import annotations

import atexit
import contextlib
import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from ctypes import wintypes as wt
from pathlib import Path

from devdrive import Trouble, control

KIND = {"pc": {"label": "This PC", "control": True, "icon": "monitor", "pair": None, "fields": [],
               "note": "The screens on this PC and its sound. Nothing to add: BUCS finds them by itself. If a monitor shows no controls, switch on DDC/CI in the monitor's own menu."}}
DESK = "pc-desk"
LAYOUTS = {"internal": "Only this PC's screen", "external": "Only the second screen", "clone": "Same picture on both", "extend": "One large desktop"}
ALIAS = {"this": "internal", "only": "internal", "pc": "internal", "second": "external", "duplicate": "clone", "mirror": "clone"}

# VESA MCCS 2.2a, tables 8-3, 8-9, 8-13 and 8-15: https://milek7.pl/ddcbacklight/mccs.pdf   (the same codes: https://github.com/newAM/monitorcontrol/blob/main/monitorcontrol/vcp/vcp_codes.py)
BRIGHT, CONTRAST, INPUT, SPEAKER, MUTE, POWER = 0x10, 0x12, 0x60, 0x62, 0x8D, 0xD6
CODES = (BRIGHT, CONTRAST, INPUT, SPEAKER, MUTE, POWER)
SLIDERS = {BRIGHT: ("brightness", "BRIGHTNESS", "picture"), CONTRAST: ("contrast", "CONTRAST", "picture"), SPEAKER: ("speaker", "SPEAKER VOLUME", "sound")}
INPUTS = {1: "VGA 1", 2: "VGA 2", 3: "DVI 1", 4: "DVI 2", 5: "Composite 1", 6: "Composite 2", 7: "S-Video 1", 8: "S-Video 2", 9: "Tuner 1", 10: "Tuner 2", 11: "Tuner 3", 12: "Component 1", 13: "Component 2",
          14: "Component 3", 15: "DisplayPort 1", 16: "DisplayPort 2", 17: "HDMI 1", 18: "HDMI 2",
          27: "USB-C"}      # 27 is not in the standard; makers use it: https://github.com/waydabber/m1ddc#controls
P_ON, P_OFF, P_HARD = 1, 4, 5      # 2 to 4: dark, the PC can wake it. 5: like its own button, "user intervention may be required"

KEEP_S = 15.0                       # so long a new input stays without a yes
WAITS = (0.06, 0.15, 0.3, 0.5)      # a monitor needs a moment before it tells its new value
SLOW = (0.4, 0.6, 0.8, 1.0)         # an input needs longer
AGAIN_S, QUIET_S = 600.0, 60.0      # a code that did not answer is asked again after this; a monitor that says nothing at all sooner
RUN_S = 12.0
DRM = Path("/sys/class/drm")

LOCK = threading.RLock()            # one question at a time on the monitor cable
KNOWN: dict[str, dict] = {}         # what each screen said it can do: {"max": {code: max}, "dead": {code: ask again at}, "caps": {code: [values]} | None, "caps_at"}
TRIALS: dict[str, dict] = {}        # inputs that wait for a yes
NOTES: dict[str, tuple] = {}        # what happened to a screen while nobody was looking
_sleep = time.sleep


# ── small tools ───────────────────────────────────────────────────
def _tool(name: str) -> str | None:
    """An installed program, also where a program started by the desktop does not look."""
    return shutil.which(name) or next((p for p in (f"/opt/homebrew/bin/{name}", f"/usr/local/bin/{name}", f"/usr/sbin/{name}") if os.access(p, os.X_OK)), None) if os.name != "nt" else shutil.which(name)


def _run(args: list[str], env: dict | None = None, seconds: float = RUN_S) -> tuple[int, str]:
    """One program without a window. → (its result, what it printed). Never raises."""
    try:
        r = subprocess.run(args, capture_output=True, stdin=subprocess.DEVNULL, timeout=seconds, env={**os.environ, "LC_ALL": "C", **(env or {})}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode, r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return -1, ""


def _short(*parts) -> str:
    return "scr-" + hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:12]


def _number(v, what: str = "a number from 0 to 100") -> int:
    try:
        if isinstance(v, bool) or not 0 <= float(v) <= 100:
            raise ValueError
        return round(float(v))
    except (TypeError, ValueError, OverflowError):
        raise Trouble(f"Choose {what}.") from None


def _yes(v) -> bool:
    if isinstance(v, str) and v.strip().lower() in ("on", "off", "true", "false", "1", "0"):
        return v.strip().lower() in ("on", "true", "1")
    if isinstance(v, (bool, int)) and v in (0, 1):
        return bool(v)
    raise Trouble("Say on or off.")


def codes_in(caps: str) -> dict[int, list[int]]:
    """The capabilities text of a monitor → {code: [values it takes]}. Example: "(prot(monitor)…vcp(02 10 12 60(0F 11 12) D6(01 04))…)". Monitors write it sloppily, so spaces may be missing."""
    m = re.search(r"vcp\s*\(", caps or "", re.I)
    if not m:
        return {}
    out: dict[int, list[int]] = {}
    depth, last, i, s = 1, None, m.end(), caps
    while i < len(s) and depth:
        if s[i] == "(":
            depth += 1
        elif s[i] == ")":
            depth -= 1
        elif re.fullmatch(r"[0-9A-Fa-f]{2}", s[i:i + 2]):
            n = int(s[i:i + 2], 16)
            if depth == 1:
                last = n
                out.setdefault(n, [])
            elif depth == 2 and last is not None:
                out[last].append(n)
            i += 1
        i += 1
    return out if len(out) >= 3 else {}


# ── reading and changing: the parts every system fills in ─────────
class Eyes:
    """Reads only. scan() gives raw screens: {"id", "name", "primary", "builtin", "width", "height", "left", "top", "ddc": where to ask or None, "panel": key in panels() or None, "view": screens with the same view show the same picture}."""
    NO_PANEL = "This built-in screen does not let a program set its brightness."
    NO_DDC = "This screen does not take orders from a PC now. Look in the screen's own menu for DDC/CI and switch it on."
    NO_DESK = "BUCS can do this only on Windows."

    def scan(self) -> list[dict]: return []
    def open(self, raw: dict): return raw.get("ddc")
    def close(self, link) -> None: pass
    def get(self, link, code: int) -> tuple[int, int] | None: return None
    def many(self, link, codes) -> dict: return {c: self.get(link, c) for c in codes}
    def caps(self, link) -> str: return ""
    def panels(self) -> dict[str, dict]: return {}
    def volume(self) -> dict: raise Trouble("BUCS can't read the volume of this PC.")
    def desk(self) -> dict: raise Trouble(self.NO_DESK)
    def front(self) -> dict | None: raise Trouble(self.NO_DESK)


class Hands:
    """The only place that changes something on this PC."""
    def vcp(self, link, code: int, value: int) -> bool: return False
    def panel(self, key: str, percent: int) -> int | None: return None
    def volume(self, level: float) -> bool: return False
    def mute(self, on: bool) -> bool: return False
    def layout(self, mode: str) -> int: raise Trouble(Eyes.NO_DESK)
    def place(self, h, rect: tuple, big: bool) -> bool: raise Trouble(Eyes.NO_DESK)


# ── Windows ───────────────────────────────────────────────────────
class _Physical(ctypes.Structure):      # learn.microsoft.com/windows/win32/api/physicalmonitorenumerationapi/ns-physicalmonitorenumerationapi-physical_monitor
    _pack_ = 1
    _fields_ = [("handle", wt.HANDLE), ("text", wt.WCHAR * 128)]


class _Info(ctypes.Structure):          # MONITORINFOEXW
    _fields_ = [("size", wt.DWORD), ("all", wt.RECT), ("work", wt.RECT), ("flags", wt.DWORD), ("device", wt.WCHAR * 32)]


class _Path(ctypes.Structure):          # learn.microsoft.com/windows/win32/api/wingdi/ns-wingdi-displayconfig_path_info and its two parts, laid flat
    _fields_ = [(n, wt.DWORD) for n in ("s_lo", "s_hi", "s_id", "s_mode", "s_status", "t_lo", "t_hi", "t_id", "t_mode", "tech", "rotation", "scaling", "hz_n", "hz_d", "scan", "available", "t_status", "flags")]


class _Mode(ctypes.Structure):
    _fields_ = [("raw", ctypes.c_ulonglong * 8)]


class _Source(ctypes.Structure):        # DISPLAYCONFIG_SOURCE_DEVICE_NAME
    _fields_ = [("type", wt.DWORD), ("size", wt.DWORD), ("lo", wt.DWORD), ("hi", wt.DWORD), ("id", wt.DWORD), ("gdi", wt.WCHAR * 32)]


class _Target(ctypes.Structure):        # DISPLAYCONFIG_TARGET_DEVICE_NAME
    _fields_ = [("type", wt.DWORD), ("size", wt.DWORD), ("lo", wt.DWORD), ("hi", wt.DWORD), ("id", wt.DWORD), ("flags", wt.DWORD), ("tech", wt.DWORD), ("maker", wt.WORD), ("product", wt.WORD), ("nth", wt.DWORD),
                ("name", wt.WCHAR * 64), ("path", wt.WCHAR * 128)]


INTERNAL = {0x80000000, 6, 11, 13}      # INTERNAL, LVDS, DISPLAYPORT_EMBEDDED, UDI_EMBEDDED: learn.microsoft.com/windows/win32/api/wingdi/ne-wingdi-displayconfig_video_output_technology
ALL_PATHS, ACTIVE_PATHS = 1, 2          # learn.microsoft.com/windows/win32/api/winuser/nf-winuser-querydisplayconfig
TOPOLOGY = {"internal": 1, "clone": 2, "extend": 4, "external": 8}      # learn.microsoft.com/windows/win32/api/winuser/nf-winuser-setdisplayconfig
SDC_VALIDATE, SDC_APPLY = 0x40, 0x80
# The order of the calls in the tables of IMMDeviceEnumerator, IMMDevice and IAudioEndpointVolume: https://github.com/AndreMiras/pycaw/tree/develop/pycaw/api (MIT; facts only). Three come first in every table (IUnknown).
CLSID_ENUM, IID_ENUM, IID_VOLUME = "BCDE0395-E52F-467C-8E3D-C4579291692E", "A95664D2-9614-4F35-A746-DE8DB63617E6", "5CDF2C82-841E-4546-9722-0CF74078229A"
C_RELEASE, C_DEFAULT, C_ACTIVATE, C_SET, C_GET, C_SETMUTE, C_GETMUTE = 2, 4, 3, 7, 9, 14, 15
CHANGED_MODE, NOT_FOUND = 0x80010106, 0x80070490
_dlls: dict[str, object] = {}

PS_READ = "Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightness | Select-Object InstanceName,CurrentBrightness,Level | ConvertTo-Json -Compress -Depth 3"
# learn.microsoft.com/windows/win32/wmicoreprov/wmisetbrightness-method-in-class-wmimonitorbrightnessmethods: (uint32 Timeout in seconds, uint8 Brightness in percent). Only the whole number is put in; the name goes by the environment.
PS_SET = ("$ErrorActionPreference='Stop'; $n=$env:BUCS_PANEL; $m=Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightnessMethods | Where-Object {{$_.InstanceName -eq $n}}; if(-not $m){{exit 3}}; "
          "Invoke-CimMethod -InputObject $m -MethodName WmiSetBrightness -Arguments @{{Timeout=[uint32]1;Brightness=[byte]{0:d}}} | Out-Null; $v=-1; for($i=0;$i -lt 12;$i++){{Start-Sleep -Milliseconds 150; "
          "$v=(Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightness | Where-Object {{$_.InstanceName -eq $n}}).CurrentBrightness; if($v -eq {0:d}){{break}}}}; $v")


def _dll(name: str):
    """An own copy of the library's door, so that the argument types set here do not disturb other parts of BUCS."""
    if name not in _dlls:
        d = ctypes.WinDLL(name, use_last_error=True)
        P, B, D, H = ctypes.c_void_p, wt.BOOL, wt.DWORD, wt.HANDLE
        types = {"user32": {"GetMonitorInfoW": (B, H, P), "MonitorFromWindow": (H, H, D), "QueryDisplayConfig": (wt.LONG, D, P, P, P, P, P), "GetDisplayConfigBufferSizes": (wt.LONG, D, P, P),
                            "DisplayConfigGetDeviceInfo": (wt.LONG, P), "SetDisplayConfig": (wt.LONG, D, P, D, P, D), "GetForegroundWindow": (H,), "GetAncestor": (H, H, D), "GetWindowRect": (B, H, P), "IsZoomed": (B, H),
                            "IsWindow": (B, H), "GetClassNameW": (ctypes.c_int, H, wt.LPWSTR, ctypes.c_int), "ShowWindowAsync": (B, H, ctypes.c_int),
                            "SetWindowPos": (B, H, H, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, D), "SetThreadDpiAwarenessContext": (P, P)},
                 "dxva2": {"GetNumberOfPhysicalMonitorsFromHMONITOR": (B, H, P), "GetPhysicalMonitorsFromHMONITOR": (B, H, D, P), "DestroyPhysicalMonitor": (B, H), "GetVCPFeatureAndVCPFeatureReply": (B, H, wt.BYTE, P, P, P),
                           "SetVCPFeature": (B, H, wt.BYTE, D), "GetCapabilitiesStringLength": (B, H, P), "CapabilitiesRequestAndCapabilitiesReply": (B, H, ctypes.c_char_p, D)},
                 "ole32": {"CoInitializeEx": (wt.LONG, P, D), "CoUninitialize": (None,), "CoCreateInstance": (wt.LONG, P, P, D, P, P)}}[name]
        for fn, (res, *args) in types.items():
            f = getattr(d, fn, None)                         # SetThreadDpiAwarenessContext is missing before Windows 10 1607
            if f is not None:
                f.restype, f.argtypes = res, args
        _dlls[name] = d
    return _dlls[name]


@contextlib.contextmanager
def _sharp():
    """Real pixels for this thread only (per monitor, version 2), whatever the program itself has set."""
    f = getattr(_dll("user32"), "SetThreadDpiAwarenessContext", None)
    old = f(ctypes.c_void_p(-4)) if f else None
    try:
        yield
    finally:
        if f and old:
            f(old)


def _com(ptr, slot: int, types=(), *args) -> int:
    """Call number `slot` of a COM object."""
    table = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[slot])(ptr, *args) & 0xFFFFFFFF


@contextlib.contextmanager
def _endpoint():
    """The volume of the speaker that Windows uses now (IAudioEndpointVolume)."""
    ole, P = _dll("ole32"), ctypes.c_void_p
    guid = lambda s: (ctypes.c_ubyte * 16)(*uuid.UUID(s).bytes_le)
    hr, held = ole.CoInitializeEx(None, 0) & 0xFFFFFFFF, []
    if hr not in (0, 1, CHANGED_MODE):
        raise Trouble("The sound system of this PC does not answer.")
    try:
        def take(hr: int, p) -> ctypes.c_void_p:
            if hr or not p.value:
                raise Trouble("This PC has no speaker or headphones that are switched on." if hr == NOT_FOUND else "The sound system of this PC does not answer.")
            held.append(p)
            return p
        en, dev, vol = P(), P(), P()
        take(ole.CoCreateInstance(ctypes.byref(guid(CLSID_ENUM)), None, 1, ctypes.byref(guid(IID_ENUM)), ctypes.byref(en)) & 0xFFFFFFFF, en)
        take(_com(en, C_DEFAULT, (wt.DWORD, wt.DWORD, P), 0, 1, ctypes.byref(dev)), dev)                     # 0 = playback, 1 = music and films (eRender, eMultimedia)
        take(_com(dev, C_ACTIVATE, (P, wt.DWORD, P, P), ctypes.byref(guid(IID_VOLUME)), 1, None, ctypes.byref(vol)), vol)
        yield vol
    finally:
        for p in reversed(held):
            _com(p, C_RELEASE)
        if hr != CHANGED_MODE:
            ole.CoUninitialize()


def _powershell() -> str:
    return str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe")


def _rect(r) -> tuple[int, int, int, int]:
    return r.left, r.top, r.right, r.bottom


class WinEyes(Eyes):
    def _monitors(self) -> dict[str, dict]:
        """What the desktop is made of: {"\\\\.\\DISPLAY1": {"h", "all", "work", "primary"}}"""
        u, out = _dll("user32"), {}

        def one(h, _dc, _r, _p):
            i = _Info(size=ctypes.sizeof(_Info))
            if u.GetMonitorInfoW(h, ctypes.byref(i)):
                out[i.device] = {"h": h, "all": _rect(i.all), "work": _rect(i.work), "primary": bool(i.flags & 1)}
            return True
        cb = ctypes.WINFUNCTYPE(wt.BOOL, wt.HANDLE, wt.HANDLE, ctypes.c_void_p, wt.LPARAM)(one)
        u.EnumDisplayMonitors(None, None, cb, 0)
        return out

    def _paths(self, flags: int = ACTIVE_PATHS) -> list:
        u = _dll("user32")
        for _ in range(3):                                   # the desktop may change between the two calls
            n, m = wt.DWORD(), wt.DWORD()
            if u.GetDisplayConfigBufferSizes(flags, ctypes.byref(n), ctypes.byref(m)):
                return []
            p, q = (_Path * max(1, n.value))(), (_Mode * max(1, m.value))()
            r = u.QueryDisplayConfig(flags, ctypes.byref(n), p, ctypes.byref(m), q, None)
            if r != 122:                                     # ERROR_INSUFFICIENT_BUFFER
                return list(p[:n.value]) if r == 0 else []
        return []

    def scan(self) -> list[dict]:
        u, out = _dll("user32"), []
        with _sharp():
            mons = self._monitors()
            for p in self._paths():
                s = _Source(type=1, size=ctypes.sizeof(_Source), lo=p.s_lo, hi=p.s_hi, id=p.s_id)
                t = _Target(type=2, size=ctypes.sizeof(_Target), lo=p.t_lo, hi=p.t_hi, id=p.t_id)
                if u.DisplayConfigGetDeviceInfo(ctypes.byref(s)) or s.gdi not in mons:
                    continue
                named = u.DisplayConfigGetDeviceInfo(ctypes.byref(t)) == 0
                inside = (t.tech if named else p.tech) in INTERNAL
                parts = t.path.strip("\\?").split("#")       # \\?\DISPLAY#DEL40F4#5&1b2c&0&UID4352#{…}: the model and the socket, no serial number
                out.append({"id": _short(t.path.lower() or s.gdi), "name": t.name.strip() if named and not inside else "", "builtin": inside, "gdi": s.gdi,
                            "panel": "\\".join(parts[:3]).upper() + "_0" if inside and len(parts) > 2 else None})
            if not out:                                      # a remote session has no paths, only a desktop
                out = [{"id": _short(g), "name": "", "builtin": False, "gdi": g, "panel": None} for g in mons]
        for r in out:
            m = mons[r["gdi"]]
            a, same = m["all"], [x for x in out if x["gdi"] == r["gdi"]]
            r.update(left=a[0], top=a[1], width=a[2] - a[0], height=a[3] - a[1], primary=m["primary"], work=m["work"], view=r["gdi"], nth=int((re.search(r"\d+$", r["gdi"]) or ["0"])[0]),
                     ddc=None if r["builtin"] else (m["h"], len(same)), twins=sum(not x["builtin"] for x in same))
        return out

    def open(self, raw: dict):
        if not raw.get("ddc") or raw["twins"] > 1:
            return None
        d, (h, shared), n = _dll("dxva2"), raw["ddc"], wt.DWORD()
        if not d.GetNumberOfPhysicalMonitorsFromHMONITOR(h, ctypes.byref(n)) or not n.value:
            return None
        a = (_Physical * n.value)()
        if not d.GetPhysicalMonitorsFromHMONITOR(h, n.value, a):
            return None
        hs = [x.handle for x in a]
        good = hs if len(hs) == 1 and shared == 1 else [x for x in hs if any(self.get(x, c) for c in (BRIGHT, INPUT, POWER))]      # next to a built-in panel: the one that answers
        pick = good[0] if len(good) == 1 else None
        for x in hs:
            if x != pick:
                self.close(x)
        return pick

    def close(self, link) -> None:
        if link is not None:
            _dll("dxva2").DestroyPhysicalMonitor(link)

    def get(self, link, code: int):
        cur, top = wt.DWORD(), wt.DWORD()
        return (cur.value, top.value) if _dll("dxva2").GetVCPFeatureAndVCPFeatureReply(link, code, None, ctypes.byref(cur), ctypes.byref(top)) else None

    def caps(self, link) -> str:
        d, n = _dll("dxva2"), wt.DWORD()
        if not d.GetCapabilitiesStringLength(link, ctypes.byref(n)) or not 1 < n.value < 65536:
            return ""
        buf = ctypes.create_string_buffer(n.value + 1)
        return buf.value.decode("ascii", "replace") if d.CapabilitiesRequestAndCapabilitiesReply(link, buf, n.value) else ""

    def panels(self) -> dict[str, dict]:
        _, text = _run([_powershell(), "-NoProfile", "-NonInteractive", "-Command", PS_READ])
        try:
            j = json.loads(text or "[]")
        except ValueError:
            return {}
        return {str(x["InstanceName"]).upper(): {"value": x["CurrentBrightness"], "levels": x.get("Level") or []} for x in (j if isinstance(j, list) else [j])
                if isinstance(x, dict) and x.get("InstanceName") and isinstance(x.get("CurrentBrightness"), int)}

    def volume(self) -> dict:
        v, m = ctypes.c_float(), wt.BOOL()
        with _endpoint() as e:
            if _com(e, C_GET, (ctypes.c_void_p,), ctypes.byref(v)) or _com(e, C_GETMUTE, (ctypes.c_void_p,), ctypes.byref(m)):
                raise Trouble("The sound system of this PC does not answer.")
        return {"level": float(v.value), "muted": bool(m.value)}

    def desk(self) -> dict:
        on = [((p.s_lo, p.s_hi, p.s_id), (p.t_lo, p.t_hi, p.t_id), p.tech in INTERNAL) for p in self._paths()]
        near = {(p.t_lo, p.t_hi, p.t_id): p.tech in INTERNAL for p in self._paths(ALL_PATHS) if p.available}
        return {"active": on, "connected": len({**near, **{t: i for _, t, i in on}}), "builtin": any(near.values()) or any(i for *_, i in on)}

    def front(self) -> dict | None:
        u = _dll("user32")
        with _sharp():
            h = u.GetForegroundWindow()
            h = u.GetAncestor(h, 3) or h if h else None      # GA_ROOTOWNER: a question of a program moves with its window
            return self.window(h) if h else None

    def window(self, h) -> dict | None:
        u, r, name = _dll("user32"), wt.RECT(), ctypes.create_unicode_buffer(64)
        with _sharp():
            if not u.IsWindow(h) or not u.GetWindowRect(h, ctypes.byref(r)):
                return None
            u.GetClassNameW(h, name, 64)
            i = _Info(size=ctypes.sizeof(_Info))
            u.GetMonitorInfoW(u.MonitorFromWindow(h, 2), ctypes.byref(i))
            return {"h": h, "rect": _rect(r), "max": bool(u.IsZoomed(h)), "class": name.value, "view": i.device, "all": _rect(i.all), "work": _rect(i.work)}


class WinHands(Hands):
    def vcp(self, link, code: int, value: int) -> bool:
        return bool(_dll("dxva2").SetVCPFeature(link, code, value))

    def panel(self, key: str, percent: int) -> int | None:
        rc, text = _run([_powershell(), "-NoProfile", "-NonInteractive", "-Command", PS_SET.format(int(percent))], {"BUCS_PANEL": key}, 20)
        return int(text) if rc == 0 and text.strip().isdigit() else None

    def volume(self, level: float) -> bool:
        with _endpoint() as e:
            return _com(e, C_SET, (ctypes.c_float, ctypes.c_void_p), max(0.0, min(1.0, float(level))), None) == 0

    def mute(self, on: bool) -> bool:
        with _endpoint() as e:
            return _com(e, C_SETMUTE, (wt.BOOL, ctypes.c_void_p), int(bool(on)), None) in (0, 1)      # 1 = S_FALSE, it was so already

    def layout(self, mode: str) -> int:
        """Windows tries it first without doing it; only what passes is done. → 0 or the Windows error number"""
        f = _dll("user32").SetDisplayConfig
        return f(0, None, 0, None, SDC_VALIDATE | TOPOLOGY[mode]) or f(0, None, 0, None, SDC_APPLY | TOPOLOGY[mode])

    def place(self, h, rect: tuple, big: bool) -> bool:
        u, (a, b, c, d) = _dll("user32"), rect
        with _sharp():
            if big:                                          # a maximised window belongs to its screen: make it small, move it, make it large again
                u.ShowWindowAsync(h, 9)
                for _ in range(20):
                    if not u.IsZoomed(h):
                        break
                    _sleep(0.05)
            ok = bool(u.SetWindowPos(h, None, a, b, c - a, d - b, 0x4000 | 0x0200 | 0x0010 | 0x0004))      # ASYNCWINDOWPOS, NOOWNERZORDER, NOACTIVATE, NOZORDER: …/winuser/nf-winuser-setwindowpos
            if big:
                _sleep(0.15)
                u.ShowWindowAsync(h, 3)
        return ok


# ── macOS ─────────────────────────────────────────────────────────
class _CGRect(ctypes.Structure):
    _fields_ = [(n, ctypes.c_double) for n in ("x", "y", "w", "h")]


M1 = {BRIGHT: "luminance", CONTRAST: "contrast", SPEAKER: "volume", MUTE: "mute", POWER: "standby", INPUT: "input"}      # https://github.com/waydabber/m1ddc#controls


class MacEyes(Eyes):
    NO_PANEL = "To set the brightness of this screen, install the free tool \"brightness\" (brew install brightness) and look again."
    NO_DDC = "BUCS gets no answer from this screen. It needs the free tool m1ddc on a Mac with Apple chip (brew install m1ddc), and DDC/CI switched on in the screen's own menu."

    def _cg(self):
        g = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        g.CGDisplayBounds.restype = _CGRect
        for f in ("CGDisplayBounds", "CGDisplayIsBuiltin", "CGDisplayIsMain", "CGDisplayVendorNumber", "CGDisplayModelNumber", "CGDisplayMirrorsDisplay"):
            getattr(g, f).argtypes = [ctypes.c_uint32]
        for f in ("CGDisplayVendorNumber", "CGDisplayModelNumber", "CGDisplayMirrorsDisplay"):
            getattr(g, f).restype = ctypes.c_uint32
        return g

    def scan(self) -> list[dict]:
        g, ids, n = self._cg(), (ctypes.c_uint32 * 16)(), ctypes.c_uint32()
        if g.CGGetOnlineDisplayList(16, ids, ctypes.byref(n)):
            return []
        names, out, seen = self._names(), [], {}
        for i in ids[:n.value]:
            b, inside = g.CGDisplayBounds(i), bool(g.CGDisplayIsBuiltin(i))
            k = (g.CGDisplayVendorNumber(i), g.CGDisplayModelNumber(i))
            seen[k] = seen.get(k, 0) + 1
            out.append({"id": _short(*k, seen[k]), "name": "" if inside else names.get(i, ""), "builtin": inside, "primary": bool(g.CGDisplayIsMain(i)), "left": round(b.x), "top": round(b.y), "width": round(b.w), "height": round(b.h),
                        "view": g.CGDisplayMirrorsDisplay(i) or i, "ddc": i if not inside and _tool("m1ddc") else None, "panel": str(i) if inside else None})
        return out

    def _names(self) -> dict[int, str]:
        try:
            j = json.loads(_run(["/usr/sbin/system_profiler", "SPDisplaysDataType", "-json"])[1] or "{}")
            return {int(str(d["_spdisplays_displayID"]), 16): str(d.get("_name") or "") for c in j.get("SPDisplaysDataType", []) for d in c.get("spdisplays_ndrvs", []) if d.get("_spdisplays_displayID")}
        except (ValueError, TypeError, AttributeError):
            return {}

    def get(self, link, code: int):
        rc, a = _run([_tool("m1ddc") or "m1ddc", "display", f"id={link}", "get", M1[code]])
        if rc or not a.strip().isdigit():
            return None
        top = 0
        if code in SLIDERS:
            rc, b = _run([_tool("m1ddc") or "m1ddc", "display", f"id={link}", "max", M1[code]])
            top = int(b) if rc == 0 and b.strip().isdigit() else 0
        return int(a), top

    def panels(self) -> dict[str, dict]:
        """brightness -l: "display 0: main, active, awake, online, built-in, ID 0x1" and "display 0: brightness 0.500000" (https://github.com/nriley/brightness)"""
        t = _tool("brightness")
        text = _run([t, "-l"])[1] if t else ""
        ids = {m[1]: int(m[2], 16) for m in re.finditer(r"^display (\d+): .*\bID 0x([0-9a-f]+)", text, re.M)}
        return {str(ids[m[1]]): {"value": round(float(m[2]) * 100), "levels": []} for m in re.finditer(r"^display (\d+): brightness ([\d.]+)", text, re.M) if m[1] in ids}

    def volume(self) -> dict:
        _, a = _run(["/usr/bin/osascript", "-e", "set v to get volume settings", "-e", "(output volume of v as text) & \",\" & (output muted of v as text)"])
        m = re.fullmatch(r"(\d+),(true|false)", a.strip())
        if not m:
            raise Trouble("The speaker this Mac uses now has no volume that a program can set. Use the buttons on the speaker or the screen.")
        return {"level": int(m[1]) / 100, "muted": m[2] == "true"}


class MacHands(Hands):
    def vcp(self, link, code: int, value: int) -> bool:
        return _run([_tool("m1ddc") or "m1ddc", "display", f"id={link}", "set", M1[code], str(int(value))])[0] == 0

    def panel(self, key: str, percent: int) -> int | None:
        t = _tool("brightness") or "brightness"
        every = [(int(m[1]), int(m[2], 16)) for m in re.finditer(r"^display (\d+): .*\bID 0x([0-9a-f]+)", _run([t, "-l"])[1], re.M)]
        # -d means the ID or the place in the list, whichever fits, for every screen: the built-in one is often ID 1, and place 1 is the monitor next to it. https://github.com/nriley/brightness/blob/master/brightness.c
        one = next((n for i, d in every if d == int(key) for n in (d, i) if sum(n in x for x in every) == 1), None)
        if one is None:
            return None
        _run([t, "-d", hex(one), f"{percent / 100:.2f}"])
        return (EYES.panels().get(key) or {}).get("value")

    def volume(self, level: float) -> bool:
        return _run(["/usr/bin/osascript", "-e", f"set volume output volume {round(level * 100):d}"])[0] == 0

    def mute(self, on: bool) -> bool:
        return _run(["/usr/bin/osascript", "-e", f"set volume output muted {'true' if on else 'false'}"])[0] == 0


# ── Linux ─────────────────────────────────────────────────────────
def _edid(b: bytes) -> tuple[str, str]:
    """(maker and model number, name) from a monitor's own description. The serial number in it is left alone."""
    if len(b) < 128 or b[:8] != b"\x00\xff\xff\xff\xff\xff\xff\x00":
        return "", ""
    name = next((b[i + 5:i + 18].split(b"\n")[0].decode("ascii", "ignore").strip() for i in (54, 72, 90, 108) if b[i:i + 4] == b"\x00\x00\x00\xfc"), "")
    return b[8:12].hex(), name


class LinEyes(Eyes):
    NO_PANEL = "To set the brightness of this screen, install the free tool brightnessctl and look again."
    NO_DDC = "BUCS gets no answer from this screen. It needs the free tool ddcutil, and DDC/CI switched on in the screen's own menu."

    def __init__(self) -> None:
        self._bus: tuple[float, dict] = (0.0, {})

    def scan(self) -> list[dict]:
        out, geo = [], {}
        x = _tool("xrandr")
        for m in re.finditer(r"^(\S+) connected (primary )?(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", _run([x, "--query"])[1] if x and os.environ.get("DISPLAY") else "", re.M):
            geo[m[1].replace("-A-", "-")] = (bool(m[2]), *(int(m[i]) for i in range(3, 7)))
        text = lambda p: p.read_text("ascii", "ignore").strip() if p.is_file() else ""
        for c in sorted(DRM.glob("card*-*")) if DRM.is_dir() else []:
            try:
                if text(c / "status") != "connected" or text(c / "enabled") == "disabled":
                    continue
                model, name = _edid((c / "edid").read_bytes() if (c / "edid").is_file() else b"")
                mode = re.match(r"(\d+)x(\d+)", text(c / "modes"))
            except OSError:
                continue
            port = c.name.split("-", 1)[1]
            inside = port.startswith(("eDP", "LVDS", "DSI"))
            g = geo.get(port.replace("-A-", "-"))
            out.append({"id": _short(port, model), "name": "" if inside else name, "builtin": inside, "primary": bool(g and g[0]), "left": g[3] if g else None, "top": g[4] if g else None,
                        "width": g[1] if g else int(mode[1]) if mode else None, "height": g[2] if g else int(mode[2]) if mode else None, "view": g[1:] if g else c.name,
                        "ddc": None if inside else self._buses().get(c.name), "panel": "backlight" if inside else None})
        if len(out) == 1:
            out[0]["primary"] = True
        return out

    def _buses(self) -> dict[str, str]:
        """{"card1-HDMI-A-2": "2"} from ddcutil detect --terse (https://www.ddcutil.com/command_detect/)"""
        t = _tool("ddcutil")
        if not t:
            return {}
        if time.monotonic() - self._bus[0] > 60 or not self._bus[0]:
            got = {}
            for block in re.split(r"\n\s*\n", _run([t, "detect", "--terse"], seconds=20)[1]):
                a, b = re.search(r"/dev/i2c-(\d+)", block), re.search(r"DRM connector:\s*(\S+)", block)
                if a and b and re.match(r"\s*Display \d", block):
                    got[b[1]] = a[1]
            self._bus = (time.monotonic(), got)
        return self._bus[1]

    def get(self, link, code: int):
        return self.many(link, (code,)).get(code)

    def many(self, link, codes) -> dict:
        """getvcp --terse: "VCP 10 C 50 100", "VCP 60 SNC x0f", "VCP 8D CNC mh ml sh sl", "VCP 84 ERR" (https://www.ddcutil.com/command_getvcp/)"""
        out = {}
        for m in re.finditer(r"^VCP ([0-9A-F]{2}) (C|SNC|CNC) (.+)$", _run([_tool("ddcutil") or "ddcutil", "--bus", str(link), "getvcp", *(f"{c:02x}" for c in codes), "--terse"], seconds=20)[1], re.M | re.I):
            with contextlib.suppress(ValueError, IndexError):
                v = m[3].split()
                n = [int(x) for x in v[:2]] if m[2] == "C" else [int(x.lower().lstrip("x"), 16) for x in v]
                out[int(m[1], 16)] = (n[0], n[1]) if m[2] == "C" else (n[0], 0) if m[2] == "SNC" else (n[2] << 8 | n[3], n[0] << 8 | n[1])
        return out

    def caps(self, link) -> str:
        return _run([_tool("ddcutil") or "ddcutil", "--bus", str(link), "capabilities", "--terse"], seconds=20)[1]

    def panels(self) -> dict[str, dict]:
        """brightnessctl -m: "intel_backlight,backlight,500,50%,1000" (https://github.com/Hummer12007/brightnessctl)"""
        t = _tool("brightnessctl")
        m = re.search(r"^[^,\n]+,backlight,\d+,(\d+)%,\d+", _run([t, "-c", "backlight", "-m"])[1] if t else "", re.M)
        return {"backlight": {"value": int(m[1]), "levels": []}} if m else {}

    def volume(self) -> dict:
        """wpctl: "Volume: 0.40 [MUTED]" (https://gitlab.freedesktop.org/pipewire/wireplumber/-/blob/master/src/tools/wpctl.c), pactl: "Volume: front-left: 26214 /  40% / …" and "Mute: yes" """
        if t := _tool("wpctl"):
            if m := re.search(r"Volume: ([\d.]+)(.*MUTED)?", _run([t, "get-volume", "@DEFAULT_AUDIO_SINK@"])[1]):
                return {"level": min(1.0, float(m[1])), "muted": bool(m[2])}
        if t := _tool("pactl"):
            if m := re.search(r"/\s*(\d+)%", _run([t, "get-sink-volume", "@DEFAULT_SINK@"])[1]):
                return {"level": min(1.0, int(m[1]) / 100), "muted": "yes" in _run([t, "get-sink-mute", "@DEFAULT_SINK@"])[1]}
        raise Trouble("BUCS finds no volume control on this PC. Install wpctl (WirePlumber) or pactl (PulseAudio) and look again.")


class LinHands(Hands):
    def vcp(self, link, code: int, value: int) -> bool:
        return _run([_tool("ddcutil") or "ddcutil", "--bus", str(link), "--noverify", "setvcp", f"{code:02x}", str(int(value))], seconds=20)[0] == 0      # BUCS reads it back itself

    def panel(self, key: str, percent: int) -> int | None:
        rc, _ = _run([_tool("brightnessctl") or "brightnessctl", "-c", "backlight", "set", f"{percent:d}%"])
        return (EYES.panels().get(key) or {}).get("value") if rc == 0 else None

    def _sound(self, wp: list[str], pa: list[str]) -> bool:
        return any(t and _run([t, *a])[0] == 0 for t, a in ((_tool("wpctl"), wp), (_tool("pactl"), pa)))

    def volume(self, level: float) -> bool:
        return self._sound(["set-volume", "@DEFAULT_AUDIO_SINK@", f"{level:.2f}"], ["set-sink-volume", "@DEFAULT_SINK@", f"{round(level * 100)}%"])

    def mute(self, on: bool) -> bool:
        return self._sound(["set-mute", "@DEFAULT_AUDIO_SINK@", str(int(on))], ["set-sink-mute", "@DEFAULT_SINK@", str(int(on))])


EYES, HANDS = (WinEyes(), WinHands()) if sys.platform == "win32" else (MacEyes(), MacHands()) if sys.platform == "darwin" else (LinEyes(), LinHands())


# ── what one screen can do ────────────────────────────────────────
def _scan() -> list[dict]:
    raws = sorted(EYES.scan(), key=lambda r: (not r["primary"], r["left"] or 0, r["top"] or 0, r["id"]))
    seen: dict[str, int] = {}
    for i, r in enumerate(raws, 1):
        n = r["name"] or ("Built-in screen" if r["builtin"] else f"Screen {i}")
        seen[n] = seen.get(n, 0) + 1
        r["name"] = n if seen[n] == 1 else f"{n} ({seen[n]})"
    return raws


def _level(code: int, percent: int, top: int) -> int:
    """Percent → the monitor's own number. A speaker that counts to 255 has 0 = its fixed level and 255 = silent, so only 1 to 254 are loudness (MCCS 2.2a, 62h)."""
    return 1 + round(percent * 253 / 100) if code == SPEAKER and top == 255 else round(percent * top / 100)


def _percent(code: int, cur: int, top: int) -> int | None:
    if code == SPEAKER and top == 255:
        return None if cur == 0 else 0 if cur == 255 else round((cur - 1) * 100 / 253)
    return round(cur * 100 / top)


def _sane(code: int, r) -> bool:
    """Is this an answer, or noise on the cable?"""
    if not r:
        return False
    cur, top = r
    return 0 < top <= 0xFFFF and cur <= top if code in SLIDERS else cur & 0xFF in (1, 2) if code == MUTE else 1 <= cur & 0xFF <= 5 if code == POWER else cur & 0xFF > 0


def _ask(link, code: int, tries: int = 3):
    for i in range(tries):
        if i:
            _sleep(0.05)
        if _sane(code, r := EYES.get(link, code)):
            return r
    return None


def _look(raw: dict, link) -> dict:
    """Reads every code this monitor may have. → {code: (value, max)}"""
    k, now = KNOWN.setdefault(raw["id"], {"max": {}, "dead": {}, "caps": None, "caps_at": 0.0}), time.monotonic()
    want = [c for c in CODES if now >= k["dead"].get(c, 0)]
    got = {c: r for c, r in (EYES.many(link, want) if want else {}).items() if _sane(c, r)}
    for c in want:
        if c not in got and (got or c in k["max"]) and (r := _ask(link, c, 2)):
            got[c] = r
    for c in want:
        if c in got:
            k["max"][c] = got[c][1]
        elif c not in k["max"]:
            k["dead"][c] = now + (AGAIN_S if got or k["max"] else QUIET_S)
    if got and k["caps"] is None and now >= k["caps_at"]:
        k["caps"] = codes_in(EYES.caps(link)) or codes_in(EYES.caps(link)) or None
        k["caps_at"] = now + AGAIN_S
    return got


def _off_value(k: dict) -> int | None:
    v = (k["caps"] or {}).get(POWER)
    return P_OFF if not v or P_OFF in v else P_HARD if P_HARD in v else None


def _inputs(k: dict, cur: int | None = None) -> list[list]:
    """The inputs the monitor itself lists. Without a list BUCS does not guess."""
    v = [x for x in dict.fromkeys((k["caps"] or {}).get(INPUT) or []) if x]
    if v and cur and cur not in v:
        v.append(cur)
    return [[x, INPUTS.get(x) or f"Input {x}"] for x in v] if len(v) > 1 else []


def _controls(raw: dict, panels: dict | None) -> tuple[list[dict], str]:
    if raw["panel"]:
        p = (panels or {}).get(raw["panel"])
        return ([control("brightness", "slider", "BRIGHTNESS", p["value"], min=0, max=100, group="picture")], "") if p else ([], EYES.NO_PANEL)
    if raw.get("twins", 1) > 1:
        return [], "Two screens show the same picture, so BUCS can't tell them apart. Choose \"One large desktop\" to control each one."
    link = EYES.open(raw)
    if link is None:
        return [], EYES.NO_DDC
    try:
        got = _look(raw, link)
    finally:
        EYES.close(link)
    k, out = KNOWN[raw["id"]], []
    said = k["caps"] or {}
    for c in (BRIGHT, CONTRAST, SPEAKER):
        if c in k["max"] and (c != SPEAKER or not said or c in said):          # monitors without a speaker answer the speaker code too, but do not list it
            key, label, group = SLIDERS[c]
            out.append(control(key, "slider", label, _percent(c, *got[c]) if c in got else None, min=0, max=100, group=group))
    if MUTE in k["max"] and (not said or MUTE in said):
        out.append(control("speaker_mute", "toggle", "SPEAKER SILENT", got[MUTE][0] & 0xFF == 1 if MUTE in got else None, group="sound"))
    if INPUT in got and (o := _inputs(k, got[INPUT][0] & 0xFF)):
        out.append(control("input", "choice", "INPUT", got[INPUT][0] & 0xFF, options=o, group="input", ask=f"the picture of this PC leaves the screen. BUCS brings it back after {KEEP_S:.0f} seconds unless you press KEEP"))
    if POWER in k["max"] and (off := _off_value(k)):
        on = got[POWER][0] & 0xFF == P_ON if POWER in got else None
        why = "it switches off as if by its own button, and that button may be the only way back" if off == P_HARD else "the picture goes dark, and some screens come back only with their own button"
        out.append(control("power", "toggle", "SCREEN ON", on, group="power", ask=None if on is False else why))
    return out, "" if got else ("This screen does not answer now. It may be off or show another device. Press its own button." if out else EYES.NO_DDC)


def _trial_controls(t: dict) -> list[dict]:
    return [control("keep", "button", f"KEEP {t['new'][1]}", group="input"), control("back", "button", f"BACK TO {t['old'][1]}", group="input")]


def screens() -> list[dict]:
    with LOCK:
        raws = _scan()
        panels = EYES.panels() if any(r["panel"] for r in raws) else None
        out = []
        for r in raws:
            c, note = _controls(r, panels)
            out.append({**{k: r[k] for k in ("id", "name", "primary", "builtin", "width", "height", "left", "top")}, "controls": c, "note": note})
        for sid, t in TRIALS.items():
            s = next((s for s in out if s["id"] == sid), None)
            if s is None:                                    # it shows another device now, and this PC no longer sees it
                out.append(s := {**{k: t["raw"][k] for k in ("id", "name", "primary", "builtin", "width", "height", "left", "top")}, "controls": []})
            s["controls"] = _trial_controls(t) + s["controls"]
            s["note"] = f"Shows {t['new'][1]} now. It goes back to {t['old'][1]} unless you press KEEP."
        for s in out:
            text, until = NOTES.get(s["id"], ("", 0))
            if text and time.monotonic() < until and s["id"] not in TRIALS:
                s["note"] = text
        return out


# ── orders to a screen ────────────────────────────────────────────
def _after(link, code: int, right, waits=WAITS) -> tuple[bool | None, tuple | None]:
    """Reads back until it is right. → (True | False | None = no answer, what was read last)"""
    last = None
    for w in waits:
        _sleep(w)
        if _sane(code, r := EYES.get(link, code)):
            last = r
            if right(r):
                return True, r
    return (False if last else None), last


UNSURE = {"ok": True, "sure": False, "say": "Sent. This device does not confirm it."}


def _set_level(raw: dict, link, code: int, value) -> dict:
    name, want = raw["name"], _number(value)
    r = _ask(link, code)
    if not r:
        raise Trouble(f"{name} does not answer now. Is it switched on, and does it show this PC?")
    n = _level(code, want, r[1])
    if not HANDS.vcp(link, code, n):
        raise Trouble(f"{name} did not take the order. Try once more.")
    ok, last = _after(link, code, lambda x: x[0] == n)
    if ok is None:
        return dict(UNSURE)
    return {"ok": True} if ok else {"ok": False, "error": f"{name} stayed at {_percent(code, *last)}%. A picture mode in the screen's own menu may hold it there."}


def _set_mute(raw: dict, link, value) -> dict:
    on = _yes(value)
    if not _ask(link, MUTE):
        raise Trouble(f"{raw['name']} does not answer now. Is it switched on, and does it show this PC?")
    if not HANDS.vcp(link, MUTE, 1 if on else 2):            # 1 silent, 2 not silent (MCCS 2.2a, 8Dh)
        raise Trouble(f"{raw['name']} did not take the order. Try once more.")
    ok, _ = _after(link, MUTE, lambda x: x[0] & 0xFF == (1 if on else 2))
    return dict(UNSURE) if ok is None else {"ok": True} if ok else {"ok": False, "error": f"{raw['name']} did not change it."}


def _set_power(raw: dict, link, value) -> dict:
    on, k, name = _yes(value), KNOWN[raw["id"]], raw["name"]
    now = _ask(link, POWER)
    if not now and not on:
        raise Trouble(f"{name} does not answer now. It may be off already.")
    if now and (now[0] & 0xFF == P_ON) == on:
        return {"ok": True, "say": f"{name} is {'on' if on else 'off'} already."}
    n = P_ON if on else _off_value(k)                        # a dark monitor may be deaf for reads and still hear this; it answered this code before
    if n is None or not HANDS.vcp(link, POWER, n):
        raise Trouble(f"{name} did not take the order." + (" Press the button on the screen." if on else " Try once more."))
    ok, _ = _after(link, POWER, lambda x: (x[0] & 0xFF == P_ON) == on, SLOW)
    if ok is None:
        return {"ok": True, "sure": False, "say": f"Sent. {name} does not confirm it. " + ("If it stays dark, press its own button." if on else "If you want it back, switch it on here or press its own button.")}
    return {"ok": True} if ok else {"ok": False, "error": f"{name} stayed {'off. Press the button on the screen' if on else 'on'}."}


def _set_input(raw: dict, link, value) -> tuple[dict, bool]:
    """→ (the answer, whether the open link is still needed)"""
    name, k, t = raw["name"], KNOWN[raw["id"]], TRIALS.get(raw["id"])
    r = _ask(link, INPUT)
    if not r:
        raise Trouble(f"{name} does not answer now, so BUCS could not bring the picture back. Change the input with the button on the screen.")
    cur = r[0] & 0xFF
    names = {x: n for x, n in _inputs(k, cur)}
    try:
        new = int(str(value))
    except ValueError:
        new = next((x for x, n in names.items() if n.lower() == str(value).strip().lower()), 0)
    if new not in names:
        raise Trouble(f"{name} does not have that input.")
    if new == cur:
        return {"ok": True, "say": f"{name} shows {names[new]} already."}, False
    old = t["old"] if t else (cur, names[cur])
    if t and new == old[0]:
        return _back(raw["id"], t), False
    if not HANDS.vcp(link, INPUT, new):
        raise Trouble(f"{name} did not take the order. Try once more.")
    ok, _ = _after(link, INPUT, lambda x: x[0] & 0xFF == new, SLOW)
    if ok is False:                                          # nothing there, and the screen went on looking or never left
        HANDS.vcp(link, INPUT, cur)
        return {"ok": False, "error": f"{name} stayed on {names[cur]}. Is something connected to {names[new]} and switched on?"}, False
    if t:
        _drop(raw["id"])
    n = {"raw": raw, "old": old, "new": (new, names[new]), "link": link}
    n["timer"] = threading.Timer(KEEP_S, _late, (raw["id"], n))
    n["timer"].daemon = True
    TRIALS[raw["id"]] = n
    NOTES.pop(raw["id"], None)
    n["timer"].start()
    return {"ok": True, **({} if ok else {"sure": False}), "keep_s": KEEP_S, "say": f"{name} goes to {names[new]}. It comes back to {old[1]} in {KEEP_S:.0f} seconds unless you press KEEP."}, True


def _drop(sid: str) -> dict:
    t = TRIALS.pop(sid)
    t["timer"].cancel()
    EYES.close(t["link"])
    return t


def _back(sid: str, t: dict) -> dict:
    """The input from before. First over the connection that is still open, then, if the screen is deaf there, over a new one."""
    name, (n, word) = t["raw"]["name"], t["old"]
    sent, ok = HANDS.vcp(t["link"], INPUT, n), None
    if sent:
        ok, _ = _after(t["link"], INPUT, lambda x: x[0] & 0xFF == n, SLOW)
    if ok is not True and (raw := next((r for r in _scan() if r["id"] == sid), None)) and (link := EYES.open(raw)) is not None:
        try:
            if HANDS.vcp(link, INPUT, n):
                sent = True
                ok, _ = _after(link, INPUT, lambda x: x[0] & 0xFF == n, SLOW)
        finally:
            EYES.close(link)
    _drop(sid)
    if ok:
        return {"ok": True, "say": f"{name} is back on {word}."}
    if sent and ok is None:
        return {"ok": True, "sure": False, "say": f"Sent. {name} does not confirm it. If the picture is missing, choose {word} with the button on the screen."}
    return {"ok": False, "error": f"{name} did not go back. Choose {word} with the button on the screen."}


def _late(sid: str, t: dict) -> None:
    """Nobody pressed KEEP."""
    with LOCK:
        if TRIALS.get(sid) is not t:
            return
        try:
            r = _back(sid, t)
        except Exception:      # noqa: BLE001 - a timer has nobody to tell; the note does
            r = {"ok": False, "error": f"{t['raw']['name']} did not go back. Choose {t['old'][1]} with the button on the screen."}
            if TRIALS.get(sid) is t:
                TRIALS.pop(sid)
        NOTES[sid] = ("Nobody pressed KEEP. " + (r.get("say") or r["error"]), time.monotonic() + 300)


def close() -> None:
    with LOCK:
        for sid, t in list(TRIALS.items()):
            t["timer"].cancel()
            with contextlib.suppress(Exception):
                _back(sid, t)


atexit.register(close)


def _set_panel(raw: dict, value) -> dict:
    want, p = _number(value), EYES.panels().get(raw["panel"])
    asked = want
    if not p:
        raise Trouble(EYES.NO_PANEL)
    if p["levels"]:
        want = min(p["levels"], key=lambda x: abs(x - want))      # some panels have only a few steps
    got = HANDS.panel(raw["panel"], want)
    if got is None:
        raise Trouble("The built-in screen did not take the order. Try once more.")
    return {"ok": True, **({"say": f"The screen is at {got}% now, its closest step."} if got != asked else {})} if abs(got - want) <= 2 else {"ok": False, "error": f"The built-in screen stayed at {got}%."}


def _screen_order(sid: str, key: str, value) -> dict:
    if key in ("keep", "back"):
        t = TRIALS.get(sid)
        if not t:
            return {"ok": False, "error": "There is nothing to decide any more. The screen has already gone back or kept its input."}
        if key == "back":
            return _back(sid, t)
        _drop(sid)
        return {"ok": True, "say": f"{t['raw']['name']} stays on {t['new'][1]}."}
    raw = next((r for r in _scan() if r["id"] == sid), None)
    if not raw:
        raise Trouble("This screen is not connected now. Check its cable and its power, then look again.")
    if raw["panel"]:
        if key != "brightness":
            raise Trouble(f"{raw['name']} does not have that control.")
        return _set_panel(raw, value)
    code = {"input": INPUT, "power": POWER, "speaker_mute": MUTE, **{v[0]: c for c, v in SLIDERS.items()}}.get(key)
    if code is None:
        raise Trouble(f"{raw['name']} does not have that control.")
    if raw.get("twins", 1) > 1:
        raise Trouble("Two screens show the same picture, so BUCS can't tell them apart. Choose \"One large desktop\" first.")
    link, held = EYES.open(raw), False
    if link is None:
        raise Trouble(EYES.NO_DDC)
    try:
        if code not in (KNOWN.get(sid) or {"max": {}})["max"]:
            _look(raw, link)
        k = KNOWN[sid]
        said = k["caps"] or {}
        if code not in k["max"] or (code in (SPEAKER, MUTE) and said and code not in said) or (code == INPUT and not _inputs(k)) or (code == POWER and not _off_value(k)):
            raise Trouble(f"{raw['name']} does not have that control.")
        if code == INPUT:
            r, held = _set_input(raw, link, value)
            return r
        return _set_power(raw, link, value) if code == POWER else _set_mute(raw, link, value) if code == MUTE else _set_level(raw, link, code, value)
    finally:
        if not held:
            EYES.close(link)


def order(id: str, key: str, value=None) -> dict:      # noqa: A002 - the name the callers use
    if not LOCK.acquire(timeout=20):
        return {"ok": False, "error": "The screens are still busy with the last order. Try again in a moment."}
    try:
        if id != DESK:
            return _screen_order(str(id), str(key), value)
        f = {"volume": set_volume, "mute": mute, "layout": layout, "window": windows_move}.get(str(key))
        return f(value) if f else {"ok": False, "error": "This PC does not have that control."}
    except Trouble as e:
        return {"ok": False, "error": str(e)}
    except Exception:      # noqa: BLE001 - the driver of a graphics card may answer anything
        return {"ok": False, "error": "This PC could not carry that out. Try once more."}
    finally:
        LOCK.release()


# ── the sound of this PC ──────────────────────────────────────────
def _guard(f):
    try:
        return f()
    except Trouble as e:
        return {"ok": False, "error": str(e)}
    except Exception:      # noqa: BLE001
        return {"ok": False, "error": "The sound system of this PC does not answer."}


def volume() -> dict:
    def go():
        v = EYES.volume()
        return {"ok": True, "level": max(0, min(100, round(v["level"] * 100))), "muted": v["muted"]}
    return _guard(go)


def set_volume(level) -> dict:
    def go():
        want = _number(level)
        EYES.volume()                                        # is there a speaker at all?
        if not HANDS.volume(want / 100):
            raise Trouble("This PC did not take the new volume. Try once more.")
        for w in WAITS:
            v = volume()
            if not v["ok"] or abs(v["level"] - want) <= 1:
                break
            _sleep(w)
        if not v["ok"]:
            return v
        off = abs(v["level"] - want)
        if off > 7:                                          # a Bluetooth speaker has 16 steps, about 7% each
            return {**v, "ok": False, "error": f"The sound stayed at {v['level']}%."}
        say = " ".join(x for x in (f"The sound is at {v['level']}% now, the closest step of this speaker." if off > 1 else "", "The sound is still switched off. Press SILENT to hear it." if v["muted"] else "") if x)
        return {**v, **({"say": say} if say else {})}
    return _guard(go)


def mute(on=True) -> dict:
    def go():
        want = _yes(on)
        EYES.volume()
        if not HANDS.mute(want):
            raise Trouble("This PC did not take the order. Try once more.")
        for w in WAITS:
            v = volume()
            if not v["ok"] or v["muted"] == want:
                return v
            _sleep(w)
        return {**v, "ok": False, "error": f"The sound stayed {'on' if want else 'off'}."}
    return _guard(go)


# ── the desktop: which screens, and which window where ────────────
def _mode(d: dict) -> str | None:
    """What the screens really show. "one": a single screen on a PC without a built-in one, where "this" and "second" mean nothing."""
    a = d["active"]
    sources, targets = {s for s, _, _ in a}, {t for _, t, _ in a}
    if not a:
        return None
    if len(targets) == 1:
        return "one" if not d["builtin"] else "internal" if a[0][2] else "external"
    return "clone" if len(sources) == 1 else "extend" if len(sources) == len(targets) else "mixed"


def layout(mode=None) -> dict:
    """Without a mode: what is now. → {"ok", "mode", "connected", "say"?, "error"?}"""
    def go():
        want = ALIAS.get(str(mode or "").strip().lower(), str(mode or "").strip().lower())
        d = EYES.desk()
        now = _mode(d)
        if not want:
            return {"ok": True, "mode": now, "connected": d["connected"]}
        if want not in LAYOUTS:
            raise Trouble("Choose one of these: " + ", ".join(LAYOUTS.values()) + ".")
        if d["connected"] < 2 and want != "internal":
            raise Trouble("Only one screen is connected. Plug in a second one and switch it on first.")
        if want == now or (want == "internal" and now == "one"):
            return {"ok": True, "mode": now, "connected": d["connected"], "say": "It is so already."}
        if n := HANDS.layout(want):                          # error numbers: learn.microsoft.com/windows/win32/api/winuser/nf-winuser-setdisplayconfig#return-value
            raise Trouble({5: "Windows does not allow this from a remote session. Do it at the PC itself.", 50: "The graphics driver of this PC can't do this. Update it and try again.",
                           1610: "Windows found no picture size that fits these screens this way."}.get(n, "Windows refused this for the screens that are connected."))
        right = lambda m: m == want or (m == "one" and want in ("internal", "external"))
        for w in (0.3, 0.5, 0.7, 1.0, 1.5):
            _sleep(w)
            d = EYES.desk()
            if right(now := _mode(d)):
                break
        else:
            return {"ok": False, "mode": now, "connected": d["connected"], "error": "Windows took the order, but the screens did not change. Press the Windows key and P at the PC."}
        for k in KNOWN.values():                             # a monitor that was silent may answer now
            k["dead"].clear()
        return {"ok": True, "mode": now, "connected": d["connected"], "say": f"{LAYOUTS[want]}: done."}
    return _desk_guard(go)


def _desk_guard(f) -> dict:
    try:
        return f()
    except Trouble as e:
        return {"ok": False, "error": str(e)}
    except Exception:      # noqa: BLE001
        return {"ok": False, "error": "Windows did not carry that out. Try once more."}


def _fit(rect: tuple, a: tuple, b: tuple) -> tuple[int, int, int, int]:
    """The same place and size on another screen, never larger than it."""
    w, h = min(rect[2] - rect[0], b[2] - b[0]), min(rect[3] - rect[1], b[3] - b[1])
    place = lambda p, size, a0, a1, b0, b1: b0 + round((b1 - b0 - size) * max(0.0, min(1.0, (p - a0) / (a1 - a0 - size))) if a1 - a0 > size else 0)
    x, y = place(rect[0], w, a[0], a[2], b[0], b[2]), place(rect[1], h, a[1], a[3], b[1], b[3])
    return x, y, x + w, y + h


def _views(raws: list[dict]) -> list[dict]:
    """Screens that show the same picture are one place for a window."""
    out: dict = {}
    for r in raws:
        out.setdefault(r["view"], r)
    return list(out.values())


SHELL = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "XamlExplorerHostIslandWindow", "Windows.UI.Core.CoreWindow"}


def windows_move(target="next") -> dict:
    def go():
        w = EYES.front()
        if not w or w["class"] in SHELL:
            raise Trouble("There is no window in front that BUCS could move. Click the window first.")
        every = _scan()
        raws = _views(every)
        if len(raws) < 2:
            raise Trouble("There is only one desktop to put a window on. Connect a second screen and choose \"One large desktop\".")
        here = next((i for i, r in enumerate(raws) if r["view"] == w["view"]), 0)
        to = raws[(here + 1) % len(raws)] if target in (None, "", "next") else next((r for r in every if r["id"] == target or r["name"].lower() == str(target).strip().lower()), None)
        if not to:
            raise Trouble("That screen is not connected now. Look again and choose another one.")
        if to["view"] == w["view"]:
            return {"ok": True, "say": f"The window is on {to['name']} already."}
        whole = (to["left"], to["top"], to["left"] + to["width"], to["top"] + to["height"])
        rect = whole if w["rect"] == w["all"] and not w["max"] else _fit(w["rect"], w["work"], to["work"])      # a film that fills its screen fills the next one
        for _ in range(2):                                   # a screen with another scale makes the window resize itself on the way
            if not HANDS.place(w["h"], rect, w["max"]):
                break
            for s in WAITS:
                _sleep(s)
                n = EYES.window(w["h"])
                if not n:
                    raise Trouble("The window was closed on the way.")
                if n["view"] == to["view"]:
                    return {"ok": True, "say": f"The window is on {to['name']} now."}
        raise Trouble("Windows did not let BUCS move this window. A program that runs as administrator can be moved only by hand.")
    return _desk_guard(go)


# ── everything as devices, for the list on the page ───────────────
def desk() -> dict:
    """This PC itself: its sound, how its screens share the picture, and where the window in front goes."""
    v, l = volume(), layout()
    out, words = [], []
    if v["ok"]:
        out += [control("volume", "slider", "VOLUME", v["level"], min=0, max=100, group="sound"), control("mute", "toggle", "SILENT", v["muted"], group="sound")]
        words.append(f"Sound {'off' if v['muted'] else 'at ' + str(v['level']) + '%'}.")
    else:
        words.append(v["error"])
    if l["ok"] and l["connected"] > 1:
        with LOCK:
            views = _views(_scan())
        out.append(control("layout", "choice", "SCREENS", l["mode"], options=[[k, t] for k, t in LAYOUTS.items()], group="picture", ask="a screen may go dark. The Windows key and P bring it back"))
        if len(views) > 1:
            out.append(control("window", "choice", "MOVE THE WINDOW IN FRONT TO", None, options=[["next", "The next screen"]] + [[r["id"], r["name"]] for r in views], group="keys"))
        words.append(f"{l['connected']} screens connected.")
    return {"id": DESK, "name": "This PC", "detail": " ".join(words), "controls": out}


def devices() -> list[dict]:
    """[{"id", "name", "detail", "controls", …}] for devices.py: this PC first, then its screens."""
    out = [desk()]
    try:
        for s in screens():
            size = f"{s['width']} x {s['height']}" if s["width"] else ""
            out.append({**s, "detail": s["note"] or ", ".join(x for x in ("Built into this PC" if s["builtin"] and s["name"] != "Built-in screen" else "", size, "main screen" if s["primary"] else "") if x)})
    except Exception:      # noqa: BLE001 - without its screens this PC still has its sound
        out[0]["detail"] += " BUCS could not read the screens."
    return out
