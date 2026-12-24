"""PERIPHERALS · what is plugged into this computer right now (v10).

Windows is asked directly (SetupAPI), which takes milliseconds. Before, every look started a PowerShell: about three seconds of
processor time every half minute, and a list that was always a little old. macOS answers through system_profiler and Linux
through /sys, both off the event loop and kept for a while by the caller. Only names, kinds and states are read; nothing is
changed, and nothing leaves this computer.
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
from pathlib import Path

KINDS = {"Camera": 0, "Image": 1, "Bluetooth": 2, "WPD": 3, "AudioEndpoint": 4, "DiskDrive": 5, "Monitor": 6}      # what an operator cares about, first things first
CLASS_IDS = {"Camera": "ca3e7ab9-b4c3-4ae6-8251-579ef933890f", "Image": "6bdd1fc6-810f-11d0-bec7-08002be2092f",
             "Bluetooth": "e0cbf06c-cd8b-4647-bb8a-263b43f0f974", "WPD": "eec5ad98-8080-425f-922a-dabf3de3f69a",
             "AudioEndpoint": "c166523c-fe0c-4a94-a586-f1a80cfbbf3e", "DiskDrive": "4d36e967-e325-11ce-bfc1-08002be10318",
             "Monitor": "4d36e96e-e325-11ce-bfc1-08002be10318"}      # Windows' own fixed numbers for these kinds
BT_ADAPTER = ("USB\\", "PCI\\", "SD\\", "ACPI\\", "UART\\")
BT_DEVICE = ("BTHENUM\\DEV_", "BTHLE\\DEV_")


def windows(classes=None) -> list[dict]:
    """Every device of these kinds that is present: {cls, name, id, ok, connected}. `connected` is known for Bluetooth devices only."""
    import ctypes
    import uuid
    from ctypes import wintypes as w

    class Guid(ctypes.Structure):
        _fields_ = [("raw", ctypes.c_ubyte * 16)]

    class Info(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("cls", ctypes.c_ulong * 4), ("inst", w.DWORD), ("reserved", ctypes.c_void_p)]

    class Key(ctypes.Structure):
        _fields_ = [("fmt", ctypes.c_ulong * 4), ("pid", w.ULONG)]

    def guid(text: str, kind):
        return kind.from_buffer_copy(uuid.UUID(text).bytes_le)

    api = ctypes.WinDLL("setupapi")
    # The many tiny questions per device keep Python's lock: giving it up each time let a busy BUCS stretch 30 ms into seconds.
    quick = ctypes.PyDLL if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.WinDLL
    ask, cfg = quick("setupapi"), quick("cfgmgr32")
    api.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    api.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, w.LPCWSTR, w.HWND, w.DWORD]
    api.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    ask.SetupDiEnumDeviceInfo.argtypes = [ctypes.c_void_p, w.DWORD, ctypes.POINTER(Info)]
    ask.SetupDiGetDeviceRegistryPropertyW.argtypes = [ctypes.c_void_p, ctypes.POINTER(Info), w.DWORD, ctypes.c_void_p, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
    ask.SetupDiGetDeviceInstanceIdW.argtypes = [ctypes.c_void_p, ctypes.POINTER(Info), w.LPWSTR, w.DWORD, ctypes.c_void_p]
    ask.SetupDiGetDevicePropertyW.argtypes = [ctypes.c_void_p, ctypes.POINTER(Info), ctypes.POINTER(Key), ctypes.POINTER(w.ULONG), ctypes.c_void_p, w.DWORD, ctypes.c_void_p, w.DWORD]
    linked = Key(guid("83da6326-97a6-4088-9453-a1923f573b29", ctypes.c_ulong * 4), 15)          # DEVPKEY_Device_IsConnected
    buf, out = ctypes.create_unicode_buffer(512), []

    def text(h, d, prop: int) -> str:
        buf.value = ""
        return buf.value.strip() if ask.SetupDiGetDeviceRegistryPropertyW(h, ctypes.byref(d), prop, None, buf, ctypes.sizeof(buf) - 2, None) else ""

    for cls in KINDS if classes is None else classes:
        h = api.SetupDiGetClassDevsW(ctypes.byref(guid(CLASS_IDS[cls], Guid)), None, None, 0x2)  # only what is present
        if not h or h == ctypes.c_void_p(-1).value:
            continue
        try:
            n = 0
            while True:
                d = Info()
                d.size = ctypes.sizeof(Info)
                if not ask.SetupDiEnumDeviceInfo(h, n, ctypes.byref(d)):
                    break
                n += 1
                name, state, problem = text(h, d, 12) or text(h, d, 0), w.ULONG(), w.ULONG()
                ok = cfg.CM_Get_DevNode_Status(ctypes.byref(state), ctypes.byref(problem), d.inst, 0) == 0 and not problem.value
                buf.value = ""
                ident = buf.value if ask.SetupDiGetDeviceInstanceIdW(h, ctypes.byref(d), buf, 511, None) else ""
                conn = None
                if ident.upper().startswith(BT_DEVICE):
                    kind, on = w.ULONG(), ctypes.c_ubyte()
                    if ask.SetupDiGetDevicePropertyW(h, ctypes.byref(d), ctypes.byref(linked), ctypes.byref(kind), ctypes.byref(on), 1, None, 0):
                        conn = bool(on.value)
                out.append({"cls": cls, "name": name, "id": ident, "ok": ok, "connected": conn})
        finally:
            api.SetupDiDestroyDeviceInfoList(h)
    return out


def _mac() -> list[dict]:
    kinds = {"SPCameraDataType": "Camera", "SPAudioDataType": "AudioEndpoint", "SPDisplaysDataType": "Monitor", "SPBluetoothDataType": "Bluetooth"}
    r = subprocess.run(["system_profiler", "-json", "-detailLevel", "mini", *kinds], capture_output=True, text=True, timeout=25)
    out = []
    for key, rows in json.loads(r.stdout or "{}").items():
        for row in rows if isinstance(rows, list) else []:
            if key == "SPBluetoothDataType":
                out += [{"cls": "Bluetooth", "name": n, "ok": True, "connected": True} for dev in row.get("device_connected") or [] for n in dev]
            else:
                for x in row.get("_items") or row.get("spdisplays_ndrvs") or [row]:
                    out.append({"cls": kinds[key], "name": str(x.get("_name") or ""), "ok": True, "connected": None})
    return out


def _linux(root: Path = Path("/")) -> list[dict]:
    def one(p: Path) -> str:
        try:
            return p.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            return ""
    out = [{"cls": "Camera", "name": one(p / "name"), "ok": True} for p in sorted(root.glob("sys/class/video4linux/*"))]
    out += [{"cls": "AudioEndpoint", "name": x.split(" - ", 1)[-1].strip(), "ok": True} for x in one(root / "proc/asound/cards").splitlines() if " - " in x]
    out += [{"cls": "DiskDrive", "name": one(p / "device/model") or p.name, "ok": True} for p in sorted(root.glob("sys/block/*")) if (p / "device").exists()]
    out += [{"cls": "Monitor", "name": p.name.split("-", 1)[-1], "ok": True} for p in sorted(root.glob("sys/class/drm/card*-*")) if one(p / "status") == "connected"]
    out += [{"cls": "Bluetooth", "name": one(p / "name") or "Bluetooth " + p.name, "ok": True} for p in sorted(root.glob("sys/class/bluetooth/hci*")) if ":" not in p.name]
    return out


def scan(limit: int = 16) -> list[dict]:
    """For the HARDWARE section: cameras, Bluetooth, phones, sound, drives, screens. Blocking: run it in a thread."""
    try:
        found = windows(set(KINDS)) if os.name == "nt" else _mac() if platform.system() == "Darwin" else _linux()
    except Exception:
        return []
    out, seen = [], set()
    for d in found:
        if not d["name"] or d["name"] in seen or (d["cls"] == "Bluetooth" and d.get("id", "").upper().startswith("BTH") and not d["connected"]):
            continue                                              # a paired headset at home is not plugged in here
        seen.add(d["name"])
        out.append({"name": d["name"][:44], "cls": d["cls"], "ok": d["ok"]})
    out.sort(key=lambda x: KINDS.get(x["cls"], 9))
    return out[:limit]


def bluetooth() -> dict:
    """Windows: the radio, how many devices are paired, and which of them are really connected now."""
    ds = windows({"Bluetooth"})
    own = [d for d in ds if d["id"].upper().startswith(BT_DEVICE)]
    names = {}
    for d in own:
        if d["connected"] and d["name"]:
            names.setdefault(d["name"], 1)                        # one headset can appear twice (classic and low energy)
    return {"adapters": [{"name": d["name"], "ok": d["ok"]} for d in ds if d["id"].upper().startswith(BT_ADAPTER)],
            "paired": len({d["name"] for d in own}), "connected": list(names)}
